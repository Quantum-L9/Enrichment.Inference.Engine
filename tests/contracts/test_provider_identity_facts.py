"""Only identity facts of a request are shown to an enrichment provider.

Contract: `enrichment_prompt` in docs/contracts/agents/prompt-contracts/_index.yaml.
The handler, the convergence loop, the enricher and the checked-in cartridge are
real; the provider calls are captured. Every field of the entity holds a marker
value, so a fact that leaves the service is seen by its marker.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

pytest.importorskip("perplexity", reason="app.engines.handlers needs the provider runtime")

from app.core.config import Settings
from app.engines import enrichment_orchestrator, handlers
from app.engines.domain_yaml_reader import DomainYamlReader
from app.engines.enrichment_sweep import converge_body
from app.engines.spec_types import node_properties
from app.models.schemas import EnrichRequest
from app.services.kb_resolver import KBResolver
from app.services.perplexity_client import SonarResponse
from app.services.prompt_builder import shown_to_provider
from app.services.side_effect_coordinator import get_side_effect_coordinator

pytestmark = pytest.mark.asyncio

_CONFIG = DomainYamlReader(
    Path(__file__).resolve().parents[2] / "domains", require_published=False
).load("plasticos")
_TARGETS = ("contamination_tolerance", "capacity_tons_month")
_REPLY = {"confidence": 0.5, "fields": {"contamination_tolerance": 12.0625}}

_IDENTITY = {
    **{f: f"MARK-{f}" for f in ("name", "parent_company", "website", "phone", "country")},
    **{f: f"MARK-{f}" for f in ("street", "street2", "city", "state", "zip", "zip_code")},
    "source_urls": ["https://MARK-source.example"],
}


def _marker(name: str, index: int, declared: dict[str, Any]) -> Any:
    """A value of the declared type that is recognisable in a prompt."""
    kind = declared["type"]
    if kind == "float":
        return 90000.0625 + index
    if kind == "list" and declared["items"]["type"] == "string":
        return [f"MARK-{name}"]
    if kind == "list" and declared["items"]["type"] == "map":
        return [{"code": f"MARK-{name}"}]
    return f"MARK-{name}" if kind == "string" else None


_PRIVATE = {
    **{
        prop["name"]: value
        for index, prop in enumerate(node_properties(_CONFIG.raw_spec, "Facility") or [])
        if prop["name"] not in _IDENTITY
        and (value := _marker(prop["name"], index, prop)) is not None
    },
    **{
        f: f"MARK-{f}"
        for f in ("notes", "comment", "contact_name", "first_name", "job_title", "mobile")
    },
    "email": "MARK-email",
    "id": "MARK-id",
    "material": "HDPE",
}


def _v1() -> dict[str, Any]:
    return {
        "domain_id": "plasticos",
        "entity": {**_PRIVATE, **_IDENTITY},
        "object_type": "Facility",
        "objective": "Enrich the profile",
        "schema": dict.fromkeys(_TARGETS, "float"),
    }


def _sweep() -> dict[str, Any]:
    candidate = {
        "entity_id": "MARK-id",
        "node_label": "Facility",
        "entity": {**_PRIVATE, **_IDENTITY},
    }
    return converge_body("plasticos", _CONFIG, candidate, _TARGETS, "sweep-1")


@pytest.fixture
def shown(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., list[str]]]:
    """Run nothing yet; returns what each provider kind was sent, as text."""
    settings = Settings(
        l9_environment="test",
        l9_enrichment_provider="perplexity",
        perplexity_api_key="k",
        l9_enrichment_fallback_providers=["openai"],
        openai_api_key="k",
        l9_enrichment_lookup_providers=["hunter"],
        hunter_api_key="k",
        l9_hunter_base_url="https://hunter.example",
        l9_hunter_cost_usd_per_call=0.01,
    )
    sent: dict[str, list[str]] = {"primary": [], "fallback": [], "lookup": []}
    outage = {"primary": False}

    async def primary(*, payload: dict[str, Any], **_: Any) -> SonarResponse:
        if outage["primary"]:
            raise TimeoutError
        sent["primary"].append(json.dumps(payload))
        return SonarResponse(data=_REPLY, tokens_used=10, model="sonar")

    async def fallback(_name: str, payload: dict[str, Any], *_: Any, **__: Any) -> SonarResponse:
        sent["fallback"].append(json.dumps(payload))
        return SonarResponse(data=_REPLY, tokens_used=10, provider="openai")

    async def lookup(_name: str, *, entity: dict[str, Any], **_: Any) -> None:
        sent["lookup"].append(json.dumps(entity))

    def of(kind: str) -> list[str]:
        return sent[kind]

    monkeypatch.setattr(enrichment_orchestrator, "query_perplexity", primary)
    monkeypatch.setattr(enrichment_orchestrator, "query_llm", fallback)
    monkeypatch.setattr(enrichment_orchestrator, "query_lookup", lookup)
    monkeypatch.setattr(handlers, "_kb", KBResolver(settings.kb_dir))
    monkeypatch.setattr(handlers, "_idem", None)
    monkeypatch.setattr(
        handlers, "_domain_reader", DomainYamlReader(settings.domains_dir, require_published=False)
    )
    of.outage = outage  # type: ignore[attr-defined]
    with (
        patch("app.engines.handlers.get_settings", return_value=settings),
        patch("app.services.result_store.ResultStore.persist_enrich_response"),
        patch("app.engines.packet_router.get_router") as router_factory,
        patch("app.services.event_emitter.get_emitter") as emitter_factory,
    ):
        router_factory.return_value.notify_graph_sync = AsyncMock()
        router_factory.return_value.notify_score_invalidate = AsyncMock()
        emitter_factory.return_value.emit_enrichment_completed = AsyncMock()
        get_side_effect_coordinator().reset_for_tests()
        yield of
        get_side_effect_coordinator().reset_for_tests()


def _texts(values: dict[str, Any]) -> list[str]:
    """The text each marker leaves in a prompt."""
    found = []
    for value in values.values():
        member = value[0] if isinstance(value, list) else value
        found.append(str(member["code"] if isinstance(member, dict) else member))
    return found


@pytest.mark.parametrize("body", [_v1, _sweep])
@pytest.mark.parametrize("answering", ["primary", "fallback"])
async def test_only_identity_facts_and_returned_values_leave_the_service(
    shown: Any, body: Callable[[], dict[str, Any]], answering: str
) -> None:
    shown.outage["primary"] = answering == "fallback"
    await handlers.handle_converge("plasticos", body())

    questions = shown(answering)
    later = [q for q in questions if "PRIORITY THIS PASS" in q]
    assert later and len(later) < len(questions)  # two passes ran
    for question in [*questions, *shown("lookup")]:
        assert [m for m in _texts(_PRIVATE) if m in question] == []
        assert [m for m in _texts(_IDENTITY) if m not in question] == []
    # What the provider itself returned is shown again, not the request's own value.
    assert all("contamination_tolerance: 12.0625" in q for q in later)
    assert not any("12.0625" in q for q in questions if q not in later)
    assert shown("lookup")


async def test_the_service_still_reads_the_whole_entity(shown: Any) -> None:
    """Inference reads what the provider is not shown: grade and capacity derive the tier."""
    entity = {
        "id": "rec:1",
        "name": "Acme",
        "processed_polymers": [{"code": "HDPE"}],
        "contamination_tolerance": 2.0,
        "capacity_tons_month": 900.0,
    }
    body = {**_v1(), "entity": entity, "schema": {"tier": "string"}}
    result = await handlers.handle_converge("plasticos", body)
    assert result["fields"]["tier"] == "tier_1"
    assert not any("900.0" in q or "HDPE" in q for q in shown("primary"))


async def test_a_direct_enrich_still_shows_the_entity_as_sent(shown: Any) -> None:
    request = EnrichRequest(
        entity={"name": "Acme", "industry": "MARK-industry"},
        object_type="Account",
        objective="enrich",
        schema={"website": "string"},
    )
    settings = handlers.get_settings()
    await enrichment_orchestrator.enrich_entity(request, settings, handlers._kb)
    assert all("MARK-industry" in q for q in shown("primary"))


async def test_a_nested_or_boolean_identity_value_is_not_shown() -> None:
    entity = {
        "Name": "Acme",
        "phone": {"mobile": "1"},
        "city": True,
        "source_urls": [{"notes": "x"}],
        "zip": 77002,
    }
    assert shown_to_provider(entity, {}) == {"Name": "Acme", "zip": 77002}
    assert shown_to_provider({"name": "Acme"}, {"name": "Other", "tier": "a"}) == {
        "name": "Acme",
        "tier": "a",
    }

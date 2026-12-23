"""Converge researches the requested company: replies about another one never vote.

The loop, the default enricher, the checked-in cartridge and the prompt are real;
only the provider call is scripted. Contract: the reply envelope in
docs/contracts/agents/prompt-contracts/_index.yaml (``enrichment_prompt``) and the
frozen response v2 (docs/contracts/converge/response.v2.md), whose states and
``unknown_reason`` vocabulary this check does not extend.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import yaml

from app.engines.convergence.convergence_config import ConvergenceConfig
from app.engines.convergence.field_evidence import RESPONSE_CONTRACT_V2, check_response_v2
from app.engines.convergence_controller import run_convergence_loop
from app.models.schemas import EnrichRequest, EnrichResponse
from app.services.perplexity_client import SonarResponse

pytestmark = [pytest.mark.unit, pytest.mark.enforcement]

_ROOT = Path(__file__).resolve().parents[3]
_SPEC = yaml.safe_load((_ROOT / "domains/plasticos/spec.yaml").read_text(encoding="utf-8"))
_SCHEMA = {"website": "string", "phone": "string"}
_ENTITY = {"id": "rec:1", "name": "Acme Plastics Recycling", "city": "Houston"}
_UNKNOWN_REASONS = {"no_evidence", "source_unavailable", "budget_exhausted", "not_attempted"}

_NEWARK = {
    "confidence": 0.92,
    "subject": {"name": "Acme Plastics Inc.", "city": "Newark"},
    "fields": {"website": "newark.example", "phone": "973-555-0100"},
}
_HOUSTON = {
    "confidence": 0.9,
    "subject": {"name": "Acme Plastics Recycling, LLC", "city": "Houston, TX"},
    "fields": {"website": "houston.example", "phone": "713-555-0100"},
}


async def _converge(
    *replies: Any,
    entity: dict[str, Any] | None = None,
    schema: dict[str, str] | None = None,
    contract: str | None = RESPONSE_CONTRACT_V2,
    max_passes: int = 1,
    max_variations: int = 3,
    spec: dict[str, Any] = _SPEC,
    hints: dict[str, Any] | None = None,
    rules: list[dict[str, Any]] | None = None,
) -> tuple[EnrichResponse, list[dict[str, Any]]]:
    """Run the loop; the last reply repeats. Returns the answer and the payloads sent."""
    sent: list[dict[str, Any]] = []

    async def provider(*, payload: dict[str, Any], **_: Any) -> SonarResponse:
        reply = replies[min(len(sent), len(replies) - 1)]
        sent.append(payload)
        if isinstance(reply, Exception):
            raise reply
        return SonarResponse(data=reply, tokens_used=10, citations=[], model="sonar")

    settings = MagicMock(
        perplexity_api_key="test",
        perplexity_model="sonar-reasoning",
        l9_enrichment_provider="perplexity",
        l9_enrichment_fallback_providers=[],
        l9_enrichment_lookup_providers=[],
        l9_sonar_model_clamp=None,
        l9_sonar_context_clamp=None,
        l9_observation_premises_enabled=False,
        l9_rule_field_references_enabled=False,
        default_timeout_seconds=30,
        max_concurrent_variations=3,
        max_budget_tokens=30000,
    )
    resolver = MagicMock()
    resolver.resolve.return_value = {
        "context_text": "",
        "fragment_ids": [],
        "content_hash": "",
        "kb_files": [],
    }
    request = EnrichRequest(
        entity=entity or _ENTITY,
        object_type="res.partner",
        objective="Find the contact details",
        schema=schema or _SCHEMA,
        max_variations=max_variations,
    )
    with patch(
        "app.engines.enrichment_orchestrator.query_perplexity", AsyncMock(side_effect=provider)
    ):
        response = await run_convergence_loop(
            request=request,
            settings=settings,
            kb_resolver=resolver,
            inference_rules=rules or [],
            domain_hints=hints,
            domain_spec=spec,
            convergence_config=ConvergenceConfig(max_passes=max_passes),
            node_label="Facility",
            response_contract=contract,
            subject={"type": "site", "role": "seller"} if contract else None,
        )
    return response, sent


async def test_a_reply_about_another_company_is_refused_and_kept_as_evidence() -> None:
    response, sent = await _converge(_NEWARK)

    assert response.state == "failed" and response.fields == {}
    assert "subject_mismatch" in (response.failure_reason or "")
    assert response.proposals == []
    assert len(sent) == 3  # a mismatched reply never ends the search early
    evidence = response.field_evidence or {}
    check_response_v2(response.model_dump(), list(_SCHEMA))
    website = evidence["website"]
    assert (website["state"], website["admitted"]) == ("external_claim", False)
    assert website["value"] == "newark.example"
    assert website["subject_check"] == "mismatched"
    assert website["mismatched_replies"][0]["subject"] == _NEWARK["subject"]
    assert {e["unknown_reason"] for e in evidence.values()} <= {None, *_UNKNOWN_REASONS}


async def test_v1_answer_fails_with_the_same_reason() -> None:
    response, _ = await _converge(_NEWARK, contract=None)
    assert response.state == "failed" and response.fields == {}
    assert "subject_mismatch" in (response.failure_reason or "")


async def test_a_mismatched_reply_loses_its_vote_to_the_right_company() -> None:
    response, _ = await _converge(_NEWARK, _HOUSTON, _NEWARK)

    assert response.state == "completed"
    assert response.fields == _HOUSTON["fields"]
    website = (response.field_evidence or {})["website"]
    assert website["admitted"] is True and "subject_check" not in website
    assert [r["value"] for r in website["mismatched_replies"]] == ["newark.example"] * 2


async def test_a_mismatched_reply_is_the_evidence_of_a_field_no_other_reply_gave() -> None:
    houston = {**_HOUSTON, "fields": {"website": "houston.example"}}
    response, _ = await _converge(_NEWARK, houston)

    assert response.state == "completed"
    assert response.fields == {"website": "houston.example"}
    phone = (response.field_evidence or {})["phone"]
    assert (phone["state"], phone["admitted"]) == ("external_claim", False)
    assert phone["value"] == "973-555-0100" and phone["subject_check"] == "mismatched"
    assert phone["mismatched_replies"][0]["subject"] == _NEWARK["subject"]
    check_response_v2(response.model_dump(), list(_SCHEMA))


@pytest.mark.parametrize(
    ("entity", "subject"),
    [
        ({}, {"name": "ACME Plastics Recycling, L.L.C.", "city": "houston"}),
        ({}, {"name": "Acme Plastics Recycling Inc."}),  # an equal name needs no city
        (
            {"name": "Ship Channel Yard", "parent_company": "Acme Plastics Recycling"},
            {"name": "Acme Plastics Recycling Inc", "city": "Houston"},
        ),
    ],
)
async def test_a_legitimate_variation_of_the_name_is_accepted(
    entity: dict[str, Any], subject: dict[str, str]
) -> None:
    response, sent = await _converge({**_HOUSTON, "subject": subject}, entity={**_ENTITY, **entity})
    assert response.state == "completed" and response.fields == _HOUSTON["fields"]
    assert len(sent) == 1
    assert "subject_check" not in (response.field_evidence or {})["website"]


@pytest.mark.parametrize("name", ["Acme Plastics Inc.", "Acme Plastics Recycling - Houston Plant"])
async def test_a_contained_name_in_the_same_city_is_admitted_and_flagged(name: str) -> None:
    subject = {"name": name, "city": "Houston"}
    response, _ = await _converge({**_HOUSTON, "subject": subject})
    assert response.state == "completed" and response.fields == _HOUSTON["fields"]
    entry = (response.field_evidence or {})["website"]
    assert entry["admitted"] is True and entry["subject_check"] == "partial_match"


async def test_a_contained_name_without_a_city_is_not_admitted() -> None:
    subject = {"name": "Acme Plastics Inc."}
    response, _ = await _converge({**_HOUSTON, "subject": subject})
    assert response.state == "failed" and response.fields == {}
    entry = (response.field_evidence or {})["website"]
    assert (entry["admitted"], entry["subject_check"]) == (False, "mismatched")
    assert entry["mismatched_replies"][0]["subject"] == subject


async def test_a_reply_that_states_no_subject_is_admitted_and_flagged() -> None:
    reply = {k: v for k, v in _HOUSTON.items() if k != "subject"}
    response, _ = await _converge(reply)
    assert response.state == "completed" and response.fields == _HOUSTON["fields"]
    entry = (response.field_evidence or {})["website"]
    assert entry["subject_check"] == "unconfirmed" and entry["unknown_reason"] is None


async def test_a_later_pass_still_describes_the_requested_company() -> None:
    renamed = {
        **_HOUSTON,
        "confidence": 0.5,
        "fields": {"name": "Acme Holdings", "city": "Dallas"},
    }
    _, sent = await _converge(
        renamed, schema={"name": "string", "city": "string"}, max_passes=2, max_variations=1
    )
    assert len(sent) == 2
    for payload in sent:
        prompt = payload["messages"][1]["content"]
        assert "  name: Acme Plastics Recycling\n" in prompt
        assert "  city: Houston\n" in prompt


async def test_the_prompt_asks_which_company_was_found() -> None:
    _, sent = await _converge(_HOUSTON)
    assert '"subject"' in sent[0]["messages"][0]["content"]

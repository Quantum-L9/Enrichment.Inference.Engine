"""v2 ``X_confidence`` from the consensus field score (lane L10-c3, M-XCONF).

Spec: docs/campaigns/last-mile-11-30-26/lanes/L10-c3-v2-raw-confidence.md
(M-L10-GO D10-2, M-A2, M-L10C3, M-XCONF; CEG addendum A2 (b)).

L10-c labelled v2 companions from the admitted ``field_evidence`` confidences:
the confidence tracker's value, normalised, the pass's overall confidence when
the pass held no score for the field, and present for inferred values too. On
v1, L10-c2 sends EIE's consensus field score (``feature_vector.per_field_confidence``
of the pass that produced the admitted value), with no fallback and nothing for
inferred or graph-seeded values. v2 now sends the same. The v2 answer is
unchanged.

Everything runs through the real ``run_convergence_loop`` (only the provider
pass is stubbed) behind the real ``_run_canonical_converge``.
"""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.engines import convergence_controller
from app.engines.convergence.convergence_config import ConvergenceConfig
from app.engines.convergence.field_evidence import RESPONSE_CONTRACT_V2
from app.models.schemas import EnrichRequest, EnrichResponse
from app.services.request_deadline import Deadline
from app.services.side_effect_coordinator import get_side_effect_coordinator

pytestmark = pytest.mark.unit

TENANT = "tenant-a"
ENTITY_ID = "acct:1"
ACK = {"status": "success", "entity_type": "Account", "synced_count": 1}
SCHEMA = {"city": "string", "tier": "string", "website": "string"}
WEBSITE = "https://example.test"

# ``tier`` is inferred from ``city`` by the domain's rule.
RULES = [
    {
        "rule_id": "tier-from-city",
        "conditions": [{"field": "city", "operator": "EQUALS", "value": "Austin"}],
        "outputs": [{"field": "tier", "value_expr": "t1", "derivation_type": "classification"}],
        "confidence": 0.9,
        "priority": 1,
        "rule_or_model_version": "v-test",
    }
]


def _prop(name: str) -> list[dict[str, Any]]:
    return [
        {"name": name, "type": "string"},
        {"name": f"{name}_provenance", "type": "enum", "values": ["observed", "enriched"]},
    ]


# Every field declares its provenance, so each syncs in full mode and may carry
# a companion.
SPEC: dict[str, Any] = {
    "ontology": {
        "nodes": [
            {
                "label": "Account",
                "properties": [
                    {"name": "account_id", "type": "string", "required": True},
                    *_prop("city"),
                    *_prop("tier"),
                    *_prop("website"),
                ],
            }
        ]
    },
    "sync": {
        "endpoints": [
            {"path": "/v1/sync/accounts", "targetnode": "Account", "idproperty": "account_id"}
        ]
    },
}


def _settings() -> MagicMock:
    settings = MagicMock()
    settings.perplexity_api_key = "test-key"
    settings.perplexity_model = "sonar"
    settings.max_concurrent_variations = 3
    settings.default_timeout_seconds = 30
    settings.max_budget_tokens = 30000
    return settings


def _resolver() -> MagicMock:
    resolver = MagicMock()
    resolver.resolve = MagicMock(
        return_value={"context_text": "", "content_hash": "h", "fragment_ids": [], "kb_files": []}
    )
    return resolver


def _pass(scores: dict[str, Any]) -> EnrichResponse:
    """One provider pass: ``city`` and ``website`` admitted, overall confidence 0.9."""
    return EnrichResponse(
        fields={"city": "Austin", "website": WEBSITE},
        confidence=0.9,
        tokens_used=10,
        state="completed",
        feature_vector={"per_field_confidence": dict(scores)},
    )


@pytest.fixture
def probes() -> Iterator[dict[str, Any]]:
    """The real loop behind the real handler; only the provider pass is stubbed."""
    coordinator = get_side_effect_coordinator()
    coordinator.reset_for_tests()
    state: dict[str, Any] = {"scores": {"city": 0.8}}
    real_loop = convergence_controller.run_convergence_loop

    async def enricher(pass_request, settings, kb_resolver, idem_store, sonar_config=None):
        return _pass(state["scores"])

    async def loop(**kwargs: Any) -> EnrichResponse:
        kwargs.update(
            settings=_settings(),
            kb_resolver=_resolver(),
            enricher=enricher,
            convergence_config=ConvergenceConfig(max_passes=1),
        )
        return await real_loop(**kwargs)

    with (
        patch("app.engines.handlers.run_convergence_loop", side_effect=loop),
        patch(
            "app.engines.handlers._load_domain_converge_bundle", new_callable=AsyncMock
        ) as bundle,
        patch("app.engines.handlers.attach_resolution"),
        patch("app.services.result_store.ResultStore.persist_enrich_response") as persist,
        patch("app.engines.packet_router.get_router") as router_factory,
        patch("app.services.event_emitter.get_emitter") as emitter_factory,
    ):
        bundle.return_value = ({}, RULES, SPEC, "Account")
        persist.return_value = None
        router = router_factory.return_value
        router.notify_graph_sync = AsyncMock(return_value=ACK)
        emitter_factory.return_value.emit_enrichment_completed = AsyncMock(return_value=None)
        yield {"router": router, "coordinator": coordinator, "state": state}
    coordinator.reset_for_tests()


async def _converge(probes: dict[str, Any], *, v2: bool) -> tuple[dict, dict]:
    from app.engines.handlers import _run_canonical_converge

    body: dict[str, Any] = {
        "entity": {"id": ENTITY_ID, "name": "Example"},
        "object_type": "account",
        "objective": "enrich",
        "schema": dict(SCHEMA),
        "max_variations": 1,
    }
    request = EnrichRequest.model_validate(body)
    resolved = SimpleNamespace(subject=None, observations=()) if v2 else None
    after: list[Any] = []
    # Each converge is its own graph leg (the coordinator dedupes a repeat).
    probes["coordinator"].reset_for_tests()
    probes["router"].notify_graph_sync.reset_mock()
    answer = await _run_canonical_converge(
        TENANT,
        body,
        request,
        Deadline.start(),
        ENTITY_ID,
        resolved=resolved,  # type: ignore[arg-type]
        after_completed=after,
    )
    for action in after:
        action()
    await probes["coordinator"].drain_graph_legs()
    sync = probes["router"].notify_graph_sync
    assert sync.await_count == 1, "a completed converge syncs once"
    return answer, dict(sync.await_args.kwargs["fields"])


async def test_v2_sends_the_consensus_field_score_of_an_admitted_provider_value(probes):
    answer, sent = await _converge(probes, v2=True)
    assert answer["contract_version"] == RESPONSE_CONTRACT_V2
    assert answer["state"] == "completed"
    assert sent["city"] == "Austin"
    assert sent["city_provenance"] == "enriched"
    assert sent["city_confidence"] == pytest.approx(0.8)


async def test_v2_never_sends_the_overall_confidence_for_a_field_with_no_score(probes):
    """``website`` was admitted from a pass that held no score for it."""
    answer, sent = await _converge(probes, v2=True)
    assert answer["field_evidence"]["website"]["admitted"] is True
    assert sent["website"] == WEBSITE
    assert sent["website_provenance"] == "enriched"
    assert "website_confidence" not in sent


async def test_v2_sends_no_companion_for_an_admitted_inferred_value(probes):
    answer, sent = await _converge(probes, v2=True)
    assert answer["fields"]["tier"] == "t1"
    assert answer["field_evidence"]["tier"]["admitted"] is True
    assert sent["tier"] == "t1"
    assert sent["tier_provenance"] == "enriched"
    assert "tier_confidence" not in sent


async def test_v1_and_v2_send_the_same_value_for_an_admitted_provider_value(probes):
    _, v1_sent = await _converge(probes, v2=False)
    _, v2_sent = await _converge(probes, v2=True)
    assert v1_sent["city_confidence"] == pytest.approx(0.8)
    assert v2_sent["city_confidence"] == v1_sent["city_confidence"]
    companions = {k: v for k, v in v1_sent.items() if k.endswith("_confidence")}
    assert {k: v for k, v in v2_sent.items() if k.endswith("_confidence")} == companions


@pytest.mark.parametrize("bad", [1.3, "high", float("nan")])
async def test_an_invalid_score_is_omitted_by_the_labeller_never_clamped(probes, bad):
    """The score reaches the labeller as the pass carried it; it omits an invalid one."""
    probes["state"]["scores"] = {"city": bad}
    _, sent = await _converge(probes, v2=True)
    assert sent["city"] == "Austin", "the value is still sent"
    assert "city_confidence" not in sent


# ── The v2 answer is unchanged ──────────────────────────────────────────────


async def _loop(**loop: Any) -> EnrichResponse:
    async def enricher(pass_request, settings, kb_resolver, idem_store, sonar_config=None):
        return _pass({"city": 0.8})

    request = EnrichRequest(
        entity={"id": "rec:1", "name": "Acme"},
        object_type="Account",
        objective="Fill the record",
        schema=SCHEMA,
        max_variations=1,
    )
    return await convergence_controller.run_convergence_loop(
        request=request,
        settings=_settings(),
        kb_resolver=_resolver(),
        enricher=enricher,
        inference_rules=RULES,
        convergence_config=ConvergenceConfig(max_passes=1),
        response_contract=RESPONSE_CONTRACT_V2,
        **loop,
    )


def _answer(response: EnrichResponse) -> str:
    """The answer's bytes, without the one member that measures wall time."""
    body = response.model_dump(mode="json")
    body.pop("processing_time_ms", None)
    return EnrichResponse.model_validate(body).model_dump_json(exclude={"processing_time_ms"})


async def test_the_v2_answer_is_byte_identical_with_and_without_a_capture():
    plain = await _loop()
    capture: dict[str, Any] = {}
    captured = await _loop(field_confidence_capture=capture)
    assert _answer(captured) == _answer(plain)
    assert captured.fields == plain.fields
    assert captured.field_evidence == plain.field_evidence
    assert captured.confidence == plain.confidence
    # The evidence keeps its normalised effective confidence (response.v2).
    assert captured.field_evidence is not None
    assert captured.field_evidence["city"]["confidence"] == pytest.approx(0.8)


async def test_a_completed_v2_run_captures_only_consensus_scores():
    capture: dict[str, Any] = {}
    response = await _loop(field_confidence_capture=capture)
    assert response.state == "completed"
    assert capture == {"city": pytest.approx(0.8)}


async def test_a_v2_value_the_schema_cut_removes_keeps_its_consensus_score():
    """Audit F4 of #466: v1 reads the uncut answer, so an admitted value outside
    the request schema (a graph-only value, L10-a2) gets its consensus score. On
    v2 the cut has already removed it from ``fields``; it reaches the graph leg
    through the L10-a2 capture and gets the same score, never another."""

    async def enricher(pass_request, settings, kb_resolver, idem_store, sonar_config=None):
        response = _pass({"city": 0.8, "fleet_note": 0.7})
        response.fields["fleet_note"] = "two depots"
        return response

    request = EnrichRequest(
        entity={"id": "rec:1", "name": "Acme"},
        object_type="Account",
        objective="Fill the record",
        schema=SCHEMA,
        max_variations=1,
    )
    graph_only: dict[str, Any] = {}
    capture: dict[str, Any] = {}
    response = await convergence_controller.run_convergence_loop(
        request=request,
        settings=_settings(),
        kb_resolver=_resolver(),
        enricher=enricher,
        convergence_config=ConvergenceConfig(max_passes=1),
        response_contract=RESPONSE_CONTRACT_V2,
        graph_only_capture=graph_only,
        field_confidence_capture=capture,
    )
    assert "fleet_note" not in response.fields, "the v2 answer is cut to its schema"
    assert graph_only.get("fleet_note") == "two depots"
    assert capture["fleet_note"] == pytest.approx(0.7)
    assert capture["city"] == pytest.approx(0.8)

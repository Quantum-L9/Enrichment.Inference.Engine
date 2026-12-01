"""Per-field ``X_confidence`` on converge v1 (lane L10-c2).

Spec: docs/campaigns/last-mile-11-30-26/lanes/L10-c2-v1-confidence.md
(M-L10-GO D10-2, M-A2, M-L10-A2C2; CEG addendum A2 (b)).

L10-c sends ``X_confidence`` only from the admitted ``field_evidence`` of a v2
answer, so a v1 run (the Odoo and Salesforce path) sent none. The loop now hands
its caller, for a completed v1 run only, EIE's consensus field score (ruling
M-XCONF: bounded 0-1, uncalibrated) of each admitted provider field whose
tracked value is the admitted value. That reaches
``converge_graph_fields`` as the same ``confidences`` input L10-c reads from v2
evidence. The labeller stays the only source of ``X_confidence``. The v1 answer
is unchanged and the overall ``confidence`` is never used per field.

Two layers:

- the real ``run_convergence_loop``: what is captured, and that the v1 answer is
  identical with and without a capture;
- ``_run_canonical_converge`` with the loop stubbed: the graph field set.
"""

from __future__ import annotations

import copy
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.engines.convergence.convergence_config import ConvergenceConfig
from app.engines.convergence.field_evidence import RESPONSE_CONTRACT_V2
from app.engines.convergence_controller import run_convergence_loop
from app.models.schemas import EnrichRequest, EnrichResponse
from app.services.request_deadline import Deadline
from app.services.side_effect_coordinator import get_side_effect_coordinator

pytestmark = pytest.mark.unit

TENANT = "tenant-a"
ENTITY_ID = "acct:1"
ACK = {"status": "success", "entity_type": "Account", "synced_count": 1}
SCHEMA = {"website": "string", "size": "integer"}
CRM = {"website": "https://example.test", "size": 12}

# ``website`` syncs in full mode (its provenance is declared), ``size`` in legacy.
SPEC: dict[str, Any] = {
    "ontology": {
        "nodes": [
            {
                "label": "Account",
                "properties": [
                    {"name": "account_id", "type": "string", "required": True},
                    {"name": "website", "type": "string"},
                    {
                        "name": "website_provenance",
                        "type": "enum",
                        "values": ["observed", "enriched"],
                    },
                    {"name": "size", "type": "int"},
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


# ── The loop: what is captured, the answer is unchanged ─────────────────────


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


def _pass(state: str = "completed") -> EnrichResponse:
    return EnrichResponse(
        fields=dict(CRM),
        confidence=0.9,
        tokens_used=10,
        state=state,
        failure_reason=None if state == "completed" else "no_valid_responses",
        feature_vector={"per_field_confidence": {"website": 0.8, "size": 0.6}},
    )


async def _loop(pass_response: EnrichResponse, **loop: Any) -> EnrichResponse:
    async def enricher(pass_request, settings, kb_resolver, idem_store, sonar_config=None):
        return pass_response

    request = EnrichRequest(
        entity={"id": "rec:1", "name": "Acme"},
        object_type="Account",
        objective="Fill the record",
        schema=SCHEMA,
        max_variations=1,
    )
    return await run_convergence_loop(
        request=request,
        settings=_settings(),
        kb_resolver=_resolver(),
        enricher=enricher,
        convergence_config=ConvergenceConfig(max_passes=1),
        **loop,
    )


def _answer(response: EnrichResponse) -> dict[str, Any]:
    """The answer, without the one member that measures wall time."""
    body = response.model_dump()
    body.pop("processing_time_ms", None)
    return body


async def test_v1_loop_captures_each_admitted_fields_tracked_confidence():
    capture: dict[str, Any] = {}
    response = await _loop(_pass(), field_confidence_capture=capture)

    assert response.state == "completed"
    assert response.fields == CRM
    assert capture == {"website": pytest.approx(0.8), "size": pytest.approx(0.6)}


async def test_v1_answer_is_identical_with_and_without_a_capture():
    plain = await _loop(_pass())
    captured = await _loop(_pass(), field_confidence_capture={})
    assert _answer(captured) == _answer(plain)


async def test_a_failed_v1_run_captures_nothing():
    capture: dict[str, Any] = {}
    response = await _loop(_pass(state="failed"), field_confidence_capture=capture)
    assert response.state == "failed"
    assert capture == {}


async def test_v2_is_unchanged_and_captures_nothing_here():
    """M-XCONF (lane L10-c3): v2 captures the same consensus field scores as v1."""
    capture: dict[str, Any] = {}
    response = await _loop(
        _pass(), response_contract=RESPONSE_CONTRACT_V2, field_confidence_capture=capture
    )
    assert response.field_evidence is not None, "v2 keeps its own evidence"
    assert capture == {"website": pytest.approx(0.8), "size": pytest.approx(0.6)}


# ── The handler: the graph field set on v1 ──────────────────────────────────


@pytest.fixture
def probes() -> Iterator[dict[str, Any]]:
    coordinator = get_side_effect_coordinator()
    coordinator.reset_for_tests()
    seen: dict[str, Any] = {}
    tracked: dict[str, Any] = {"website": 0.8, "size": 0.6}
    result: dict[str, Any] = {
        "response": EnrichResponse(
            fields=dict(CRM), confidence=0.9, pass_count=1, state="completed"
        )
    }

    async def loop(**kwargs: Any) -> EnrichResponse:
        seen.update(kwargs)
        sink = kwargs.get("field_confidence_capture")
        if sink is not None and result["response"].state == "completed":
            sink.update(tracked)
        return copy.deepcopy(result["response"])

    with (
        patch("app.engines.handlers.run_convergence_loop", side_effect=loop),
        patch(
            "app.engines.handlers._load_domain_converge_bundle", new_callable=AsyncMock
        ) as bundle,
        patch("app.services.result_store.ResultStore.persist_enrich_response") as persist,
        patch("app.engines.packet_router.get_router") as router_factory,
        patch("app.services.event_emitter.get_emitter") as emitter_factory,
    ):
        bundle.return_value = ({}, [], SPEC, "Account")
        persist.return_value = None
        router = router_factory.return_value
        router.notify_graph_sync = AsyncMock(return_value=ACK)
        emitter_factory.return_value.emit_enrichment_completed = AsyncMock(return_value=None)
        yield {
            "router": router,
            "coordinator": coordinator,
            "seen": seen,
            "tracked": tracked,
            "result": result,
        }
    coordinator.reset_for_tests()


async def _converge(probes: dict[str, Any], **body: Any) -> tuple[dict, dict]:
    from app.engines.handlers import _run_canonical_converge

    payload: dict[str, Any] = {
        "entity": {"id": ENTITY_ID, "name": "Example"},
        "object_type": "account",
        "objective": "enrich",
        "schema": dict(SCHEMA),
        **body,
    }
    request = EnrichRequest.model_validate(payload)
    after: list[Any] = []
    answer = await _run_canonical_converge(
        TENANT, payload, request, Deadline.start(), ENTITY_ID, after_completed=after
    )
    for action in after:
        action()
    await probes["coordinator"].drain_graph_legs()
    sync = probes["router"].notify_graph_sync
    assert sync.await_count == 1, "a completed converge syncs once"
    assert sync.await_args.kwargs["tenant_id"] == TENANT
    assert sync.await_args.kwargs["entity_id"] == ENTITY_ID
    return answer, dict(sync.await_args.kwargs["fields"])


async def test_v1_enriched_value_carries_its_tracked_confidence(probes):
    answer, sent = await _converge(probes)

    assert answer["fields"] == CRM, "the v1 answer is unchanged"
    assert answer["confidence"] == 0.9
    assert "website_confidence" not in answer["fields"]
    assert sent["website"] == CRM["website"]
    assert sent["website_provenance"] == "enriched"
    assert sent["website_confidence"] == 0.8
    # A legacy (unlabelled) field never carries a companion.
    assert "size_confidence" not in sent


async def test_no_tracked_entry_sends_no_companion(probes):
    probes["tracked"].clear()
    _, sent = await _converge(probes)
    assert "website_confidence" not in sent
    assert sent["website_provenance"] == "enriched"


async def test_the_overall_confidence_is_never_used_per_field(probes):
    probes["tracked"].clear()
    probes["result"]["response"] = EnrichResponse(
        fields=dict(CRM), confidence=0.77, pass_count=1, state="completed"
    )
    _, sent = await _converge(probes)
    assert "website_confidence" not in sent


@pytest.mark.parametrize("bad", [1.5, -0.1, float("nan")])
async def test_an_invalid_tracked_confidence_is_omitted(probes, bad):
    probes["tracked"]["website"] = bad
    _, sent = await _converge(probes)
    assert "website_confidence" not in sent
    assert sent["website"] == CRM["website"], "the value is still sent"


async def test_an_observed_value_never_carries_one(probes):
    """The request entity's own value is observed: no companion, even if tracked."""
    probes["result"]["response"] = EnrichResponse(
        fields={"size": 12}, confidence=0.9, pass_count=1, state="completed"
    )
    _, sent = await _converge(
        probes, entity={"id": ENTITY_ID, "name": "Example", "website": "https://seen.test"}
    )
    assert sent.get("website_provenance") == "observed"
    assert "website_confidence" not in sent


# ── The two rules at their source ───────────────────────────────────────────


def test_a_tracked_value_that_differs_from_the_admitted_value_passes_nothing():
    from types import SimpleNamespace

    from app.engines.convergence_controller import _capture_v1_confidences

    def tracked(value: Any) -> SimpleNamespace:
        return SimpleNamespace(
            current_value=value, confidence=0.5, pass_number=1, source_variation="consensus"
        )

    tracker = SimpleNamespace(
        fields={"website": tracked("https://other.test"), "size": tracked(12)}
    )
    state = SimpleNamespace(
        pass_results=[
            SimpleNamespace(pass_number=1, per_field_confidence={"website": 0.8, "size": 0.6})
        ]
    )
    response = EnrichResponse(fields=dict(CRM), confidence=0.9, state="completed")
    capture: dict[str, Any] = {}
    _capture_v1_confidences(capture, response, tracker, state)  # type: ignore[arg-type]
    # The pass's consensus field score (0.6), never the tracker's normalised one (0.5).
    assert capture == {"size": 0.6}, "only the field whose tracked value is the admitted one"


def test_a_value_the_provider_did_not_produce_passes_nothing():
    """An inferred or graph-seeded value has no consensus field score (M-XCONF)."""
    from types import SimpleNamespace

    from app.engines.convergence_controller import _capture_v1_confidences

    tracker = SimpleNamespace(
        fields={
            "size": SimpleNamespace(
                current_value=12, confidence=0.9, pass_number=1, source_variation="inference"
            )
        }
    )
    state = SimpleNamespace(
        pass_results=[SimpleNamespace(pass_number=1, per_field_confidence={"size": 0.6})]
    )
    response = EnrichResponse(fields={"size": 12}, confidence=0.9, state="completed")
    capture: dict[str, Any] = {}
    _capture_v1_confidences(capture, response, tracker, state)  # type: ignore[arg-type]
    assert capture == {}


def test_a_degraded_answer_passes_no_confidence():
    from app.engines.handlers import _admitted_confidences

    assert _admitted_confidences({"state": "completed"}, {"website": 0.8}) == {"website": 0.8}
    assert _admitted_confidences({"state": "degraded"}, {"website": 0.8}) == {}
    assert _admitted_confidences({"state": "failed"}, {"website": 0.8}) == {}


# ── M-XCONF: the source is the consensus field score ────────────────────────


async def test_v1_companion_is_the_consensus_field_score_and_nothing_else():
    """M-XCONF (2026-12-01): on v1, ``X_confidence`` is EIE's consensus field score.

    The source is ``feature_vector.per_field_confidence`` as the real consensus
    engine computes it (``consensus_engine._field_score``: bounded 0-1,
    uncalibrated). No provider reply states a per-field confidence, only its
    overall ``confidence``. This runs the real ``run_convergence_loop`` over the
    real ``enrich_entity`` and ``synthesize``, with only the provider call
    stubbed, and pins the no-companion cases: an inferred value, a graph-seeded
    value and a failed run.
    """
    from app.engines.convergence.confidence_tracker import ConfidenceTracker
    from app.engines.convergence_controller import (
        GRAPH_INFERENCE_SOURCE,
        INFERENCE_SOURCE,
        ConvergenceState,
        PassResult,
        _capture_v1_confidences,
    )
    from app.engines.enrichment_orchestrator import enrich_entity
    from app.services.consensus_engine import synthesize
    from app.services.perplexity_client import SonarResponse

    # Two replies agree on ``website``; only the second states ``size`` (so the
    # first does not fill the schema and the second variation is sent). Each
    # carries an overall confidence and no per-field one.
    replies = [
        {"website": CRM["website"], "confidence": 0.9},
        {"website": CRM["website"], "size": CRM["size"], "confidence": 0.6},
    ]
    returned: list[EnrichResponse] = []

    async def enricher(pass_request, settings, kb_resolver, idem_store, sonar_config=None):
        response = await enrich_entity(
            pass_request, settings, kb_resolver, idem_store, sonar_config
        )
        returned.append(response)
        return response

    async def run(sonar: list[SonarResponse], capture: dict[str, Any]) -> EnrichResponse:
        request = EnrichRequest(
            entity={"id": "rec:1", "name": "Acme"},
            object_type="Account",
            objective="Fill the record",
            schema=SCHEMA,
            max_variations=2,
            consensus_threshold=0.5,
        )
        with patch(
            "app.engines.enrichment_orchestrator.query_perplexity",
            new_callable=AsyncMock,
            side_effect=sonar,
        ):
            return await run_convergence_loop(
                request=request,
                settings=_settings(),
                kb_resolver=_resolver(),
                enricher=enricher,
                convergence_config=ConvergenceConfig(max_passes=1),
                field_confidence_capture=capture,
            )

    capture: dict[str, Any] = {}
    response = await run(
        [SonarResponse(data=dict(r), tokens_used=5, model="sonar") for r in replies], capture
    )
    assert response.state == "completed"
    assert response.fields == CRM

    # The source: the consensus engine's field score, exactly as the pass carried it.
    consensus = synthesize([dict(r) for r in replies], 0.5, total_attempted=len(replies))
    scores = consensus["per_field_confidence"]
    assert returned[0].feature_vector is not None
    assert returned[0].feature_vector["per_field_confidence"] == scores
    assert capture == scores
    assert capture == {"website": pytest.approx(0.9), "size": pytest.approx(0.6)}
    # Not the overall answer confidence (the mean of the scores, 0.75).
    assert response.confidence == pytest.approx(0.75)
    assert all(value != pytest.approx(response.confidence) for value in capture.values())

    # A failed run admits nothing, so nothing is captured.
    failed_capture: dict[str, Any] = {}
    failed = await run(
        [SonarResponse(data={"_raw": "not json"}, tokens_used=5, model="sonar")] * 2,
        failed_capture,
    )
    assert failed.state == "failed"
    assert failed_capture == {}

    # Inferred and graph-seeded values send no companion, even when the pass
    # carried a consensus score under the same field name.
    for source in (INFERENCE_SOURCE, GRAPH_INFERENCE_SOURCE):
        tracker = ConfidenceTracker()
        tracker.update_field("website", CRM["website"], 0.9, 1, "consensus")
        tracker.update_field("size", CRM["size"], 0.95, 1, source)
        state = ConvergenceState(
            pass_results=[PassResult(pass_number=1, per_field_confidence=dict(scores))]
        )
        answer = EnrichResponse(fields=dict(CRM), confidence=0.75, state="completed")
        source_capture: dict[str, Any] = {}
        _capture_v1_confidences(source_capture, answer, tracker, state)
        assert source_capture == {"website": pytest.approx(0.9)}, source

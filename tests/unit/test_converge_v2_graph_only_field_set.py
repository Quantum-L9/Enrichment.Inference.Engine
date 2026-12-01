"""Admitted graph-only fields reach CEG on converge v2 too (lane L10-a2).

Spec: docs/campaigns/last-mile-11-30-26/lanes/L10-a2-graph-only-v2.md
(M-L10-GO D10-1, D10-3, M-L10A-SCOPE).

On v2 the loop's ``_as_response_v2`` cuts ``fields`` to the request schema
before it builds the evidence, so the capture L10-a makes in
``_run_canonical_converge`` from the returned result sees nothing for a
non-target graph-only field. The loop now hands the admitted values that cut
removed to a caller-supplied ``graph_only_capture`` mapping, filled only for a
completed v2 answer. The v2 response object itself is unchanged.

Two layers:

- the real ``run_convergence_loop`` (deterministic enricher): what is captured,
  and that the v2 answer and its evidence are identical with and without a
  capture;
- ``_run_canonical_converge`` with the loop stubbed: the graph field set, under
  the same exclusions as L10-a (toggle OFF, null, graph origin, not graph-only).
"""

from __future__ import annotations

import copy
from collections.abc import Iterator
from types import SimpleNamespace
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

SPEC: dict[str, Any] = {
    "ontology": {
        "nodes": [
            {
                "label": "Account",
                "properties": [
                    {"name": "account_id", "type": "string", "required": True},
                    {"name": "website", "type": "string"},
                    {"name": "size", "type": "int"},
                    {"name": "segment_score", "type": "float", "graphonly": True},
                    {
                        "name": "segment_score_provenance",
                        "type": "enum",
                        "values": ["observed", "enriched"],
                    },
                    {"name": "peer_cluster", "type": "string", "graphonly": True},
                    {"name": "unrequested", "type": "string"},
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


# ── The loop: what the v2 cut removes is captured, the answer is unchanged ──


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


def _pass(state: str = "completed", **fields: Any) -> EnrichResponse:
    values = {**CRM, "segment_score": 0.42, "unrequested": "x", **fields}
    return EnrichResponse(
        fields=values,
        confidence=0.9,
        tokens_used=10,
        state=state,
        failure_reason=None if state == "completed" else "no_valid_responses",
        feature_vector={"per_field_confidence": dict.fromkeys(values, 0.9)},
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
        graph_only_targets=True,
    )
    return await run_convergence_loop(
        request=request,
        settings=_settings(),
        kb_resolver=_resolver(),
        enricher=enricher,
        domain_spec=SPEC,
        node_label="Account",
        convergence_config=ConvergenceConfig(max_passes=1),
        **loop,
    )


def _answer(response: EnrichResponse) -> dict[str, Any]:
    """The answer, without the one member that measures wall time."""
    body = response.model_dump()
    body.pop("processing_time_ms", None)
    return body


async def test_v2_loop_captures_the_admitted_values_its_cut_removes():
    capture: dict[str, Any] = {}
    response = await _loop(
        _pass(), response_contract=RESPONSE_CONTRACT_V2, graph_only_capture=capture
    )

    assert response.state == "completed"
    assert set(response.fields) <= set(SCHEMA), "the v2 answer stays within the schema"
    assert "segment_score" not in (response.field_evidence or {})
    # Every admitted value the schema cut removed; the caller picks graph-only names.
    assert capture == {"segment_score": 0.42, "unrequested": "x"}


async def test_v2_answer_and_evidence_are_identical_with_and_without_a_capture():
    plain = await _loop(_pass(), response_contract=RESPONSE_CONTRACT_V2)
    captured = await _loop(_pass(), response_contract=RESPONSE_CONTRACT_V2, graph_only_capture={})
    assert _answer(captured) == _answer(plain)
    assert captured.field_evidence == plain.field_evidence
    assert captured.fields == plain.fields


async def test_a_failed_v2_answer_captures_nothing():
    capture: dict[str, Any] = {}
    response = await _loop(
        _pass(state="failed"), response_contract=RESPONSE_CONTRACT_V2, graph_only_capture=capture
    )
    assert response.state == "failed"
    assert capture == {}


async def test_v1_captures_nothing_in_the_loop():
    """v1 keeps L10-a's capture from the returned result; the loop is not involved."""
    capture: dict[str, Any] = {}
    response = await _loop(_pass(), graph_only_capture=capture)
    assert response.contract_version is None
    assert capture == {}
    assert response.fields["segment_score"] == 0.42, "v1 returns the uncut fields"


async def test_an_observed_name_is_never_captured():
    capture: dict[str, Any] = {}
    observation = {
        "field": "segment_score",
        "value": 0.9,
        "source_ref": "crm:1",
        "source_kind": "crm_record",
    }
    await _loop(
        _pass(),
        response_contract=RESPONSE_CONTRACT_V2,
        observations=(observation,),
        graph_only_capture=capture,
    )
    assert "segment_score" not in capture


# ── The handler: the graph field set on v2 ──────────────────────────────────


def _v2_response(**fields: Any) -> EnrichResponse:
    """A completed v2 answer: fields within the schema, evidence for its targets."""
    return EnrichResponse(
        fields=dict(CRM),
        confidence=0.9,
        pass_count=1,
        state="completed",
        contract_version=RESPONSE_CONTRACT_V2,
        field_evidence={
            name: {"state": "external_claim", "admitted": True, "value": value}
            for name, value in CRM.items()
        },
        proposals=[],
        inferences=fields.pop("inferences", []),
    )


@pytest.fixture
def probes() -> Iterator[dict[str, Any]]:
    coordinator = get_side_effect_coordinator()
    coordinator.reset_for_tests()
    seen: dict[str, Any] = {}
    loop_capture: dict[str, Any] = {
        "segment_score": 0.42,
        "peer_cluster": "c-7",
        "unrequested": "x",
    }
    loop_result: dict[str, Any] = {"response": _v2_response()}

    async def loop(**kwargs: Any) -> EnrichResponse:
        seen.update(kwargs)
        sink = kwargs.get("graph_only_capture")
        if sink is not None:
            sink.update(loop_capture)
        return copy.deepcopy(loop_result["response"])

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
        bundle.return_value = ({}, [], SPEC, "Account")
        persist.return_value = None
        router = router_factory.return_value
        router.notify_graph_sync = AsyncMock(return_value=ACK)
        emitter_factory.return_value.emit_enrichment_completed = AsyncMock(return_value=None)
        yield {
            "router": router,
            "coordinator": coordinator,
            "seen": seen,
            "capture": loop_capture,
            "result": loop_result,
        }
    coordinator.reset_for_tests()


def _request(toggle: bool | None) -> tuple[dict[str, Any], EnrichRequest]:
    body: dict[str, Any] = {
        "entity": {"id": ENTITY_ID, "name": "Example"},
        "object_type": "account",
        "objective": "enrich",
        "schema": dict(SCHEMA),
    }
    if toggle is not None:
        body["graph_only_targets"] = toggle
    return body, EnrichRequest.model_validate(body)


async def _converge(probes: dict[str, Any], toggle: bool | None) -> tuple[dict, dict]:
    from app.engines.handlers import _run_canonical_converge

    body, request = _request(toggle)
    after: list[Any] = []
    answer = await _run_canonical_converge(
        TENANT,
        body,
        request,
        Deadline.start(),
        ENTITY_ID,
        resolved=SimpleNamespace(subject=None, observations=()),  # type: ignore[arg-type]
        after_completed=after,
    )
    for action in after:
        action()
    await probes["coordinator"].drain_graph_legs()
    sync = probes["router"].notify_graph_sync
    assert sync.await_count == 1, "a completed converge syncs once"
    return answer, dict(sync.await_args.kwargs["fields"])


async def test_on_sends_a_non_target_graph_only_value_as_enriched(probes):
    answer, sent = await _converge(probes, True)

    assert answer["fields"] == CRM, "the v2 answer is unchanged"
    assert "segment_score" not in answer["field_evidence"]
    assert sent["segment_score"] == 0.42
    assert sent["segment_score_provenance"] == "enriched"
    assert sent["peer_cluster"] == "c-7", "a legacy graph-only field is sent unlabelled"
    assert "unrequested" not in sent, "a value outside the schema that is not graph-only"
    assert {k: sent[k] for k in CRM} == CRM


@pytest.mark.parametrize("toggle", [False, None], ids=["off", "absent"])
async def test_off_sends_no_graph_only_value_and_asks_for_no_capture(probes, toggle):
    answer, sent = await _converge(probes, toggle)
    assert probes["seen"].get("graph_only_capture") is None
    assert answer["fields"] == CRM
    assert not {"segment_score", "segment_score_provenance", "peer_cluster"} & set(sent)


async def test_answer_is_identical_for_toggle_on_and_off(probes):
    on, _ = await _converge(probes, True)
    probes["coordinator"].reset_for_tests()
    probes["router"].notify_graph_sync.reset_mock()
    off, _ = await _converge(probes, False)
    assert on["fields"] == off["fields"]
    assert on["field_evidence"] == off["field_evidence"]


async def test_on_never_sends_a_null_graph_only_value(probes):
    probes["capture"].update(segment_score=None, peer_cluster=None)
    _, sent = await _converge(probes, True)
    assert not {"segment_score", "segment_score_provenance", "peer_cluster"} & set(sent)


async def test_on_never_echoes_a_graph_only_value_ceg_seeded(probes):
    probes["result"]["response"] = _v2_response(
        inferences=[{"pass": 1, "enriched": list(CRM), "graph_seeded": ["segment_score"]}]
    )
    _, sent = await _converge(probes, True)
    assert "segment_score" not in sent and "segment_score_provenance" not in sent
    assert sent["peer_cluster"] == "c-7"


async def test_on_sends_nothing_from_a_failed_v2_answer(probes):
    probes["capture"].clear()  # the loop fills nothing for a failed answer
    probes["result"]["response"] = _v2_response().model_copy(
        update={"state": "failed", "fields": {}, "failure_reason": "x"}
    )
    from app.engines.handlers import _run_canonical_converge

    body, request = _request(True)
    await _run_canonical_converge(
        TENANT,
        body,
        request,
        Deadline.start(),
        ENTITY_ID,
        resolved=SimpleNamespace(subject=None, observations=()),  # type: ignore[arg-type]
        after_completed=[],
    )
    await probes["coordinator"].drain_graph_legs()
    for call in probes["router"].notify_graph_sync.await_args_list:
        assert not {"segment_score", "peer_cluster"} & set(call.kwargs["fields"])

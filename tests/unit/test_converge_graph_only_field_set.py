"""Admitted graph-only fields reach CEG; the CRM answer is unchanged (lane L10-a).

Spec: docs/campaigns/last-mile-11-30-26/lanes/L10-a-graph-only-field-set.md
(M-L10-GO D10-1, D10-3).

A field the domain declares ``graphonly: true`` (L10-d) is never CRM-mapped, so a
CRM request's ``schema`` does not name it and the v1 cut drops it from the
answer. When the run's graph-only toggle (L10-e) is ON, the value the loop
admitted for it is captured before that cut and sent to CEG on the same row,
labelled ``enriched`` through the existing full-mode path. When the toggle is
OFF, absent included, no graph-only value reaches the field set. Unadmitted,
null and abstained values never pass. Fields without the marker, and domains
without any marker, are unchanged.
"""

from __future__ import annotations

import copy
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from app.engines.converge_contract import graph_only_admitted, graph_only_fields
from app.engines.handlers import handle_converge
from app.models.schemas import EnrichResponse
from app.services.side_effect_coordinator import get_side_effect_coordinator

pytestmark = pytest.mark.unit

TENANT = "tenant-a"
ENTITY_ID = "acct:1"
ACK = {"status": "success", "entity_type": "Account", "synced_count": 1}
_UNSET = object()

# A generic domain: two CRM-mapped fields and two graph-only ones, one of them in
# full mode (it declares its provenance property), one legacy.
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
CRM = {"website": "https://example.test", "size": 12}
#: Lane L10-b2: the cut undeclared value ``unrequested`` as the field set carries
#: it with the toggle ON (an attested A2 extension key).
_EXTENSION = {
    "unrequested": "x",
    "unrequested_provenance": "enriched",
    "eie:extension_keys": ["unrequested"],
}
GRAPH_ONLY_VALUES = {"segment_score": 0.42, "peer_cluster": "c-7"}


def _spec_without_graphonly() -> dict[str, Any]:
    spec = copy.deepcopy(SPEC)
    for prop in spec["ontology"]["nodes"][0]["properties"]:
        prop.pop("graphonly", None)
    return spec


def _request(toggle: Any = _UNSET) -> dict[str, Any]:
    body: dict[str, Any] = {
        "entity": {"id": ENTITY_ID, "name": "Example"},
        "object_type": "account",
        "objective": "enrich",
        "schema": {"website": "string", "size": "integer"},
    }
    if toggle is not _UNSET:
        body["graph_only_targets"] = toggle
    return body


def _loop_result(inferences: list[dict[str, Any]] | None = None, **fields: Any) -> EnrichResponse:
    return EnrichResponse(
        fields={**CRM, **GRAPH_ONLY_VALUES, "unrequested": "x", **fields},
        confidence=0.9,
        pass_count=1,
        state="completed",
        inferences=inferences or [],
    )


@pytest.fixture
def probes() -> Iterator[dict[str, Any]]:
    coordinator = get_side_effect_coordinator()
    coordinator.reset_for_tests()
    with (
        patch("app.engines.handlers.run_convergence_loop", new_callable=AsyncMock) as loop,
        patch(
            "app.engines.handlers._load_domain_converge_bundle", new_callable=AsyncMock
        ) as bundle,
        patch("app.services.result_store.ResultStore.persist_enrich_response") as persist,
        patch("app.engines.packet_router.get_router") as router_factory,
        patch("app.services.event_emitter.get_emitter") as emitter_factory,
    ):
        loop.return_value = _loop_result()
        bundle.return_value = ({}, [], SPEC, "Account")
        persist.return_value = None
        router = router_factory.return_value
        router.notify_graph_sync = AsyncMock(return_value=ACK)
        emitter_factory.return_value.emit_enrichment_completed = AsyncMock(return_value=None)
        yield {"loop": loop, "bundle": bundle, "router": router, "coordinator": coordinator}
    coordinator.reset_for_tests()


async def _converge(probes: dict[str, Any], body: dict[str, Any]) -> tuple[dict, dict]:
    """The answer, and the field set the graph leg sent."""
    answer = await handle_converge(TENANT, body)
    await probes["coordinator"].drain_graph_legs()
    sync = probes["router"].notify_graph_sync
    assert sync.await_count == 1, "a completed converge syncs once"
    return answer, dict(sync.await_args.kwargs["fields"])


# ── Toggle ON ───────────────────────────────────────────────────────────────


async def test_on_sends_admitted_graph_only_values_as_enriched(probes):
    answer, sent = await _converge(probes, _request(True))

    assert answer["state"] == "completed"
    assert answer["fields"] == CRM, "the CRM answer is unchanged"
    assert sent["segment_score"] == 0.42
    assert sent["segment_score_provenance"] == "enriched"
    # A legacy graph-only field is sent unlabelled, which means enriched.
    assert sent["peer_cluster"] == "c-7"
    assert "peer_cluster_provenance" not in sent
    for name, value in CRM.items():
        assert sent[name] == value
    # Lane L10-b2 (scope 2): an admitted undeclared value the cut removed travels
    # as an A2 extension key, labelled and attested; the answer is unchanged.
    assert {k: sent.get(k) for k in _EXTENSION} == _EXTENSION, "the cut undeclared value"


# ── Toggle OFF and absent ───────────────────────────────────────────────────


@pytest.mark.parametrize("toggle", [False, _UNSET], ids=["off", "absent"])
async def test_off_and_absent_send_no_graph_only_value(probes, toggle):
    answer, sent = await _converge(probes, _request(toggle))

    assert answer["fields"] == CRM
    assert not {"segment_score", "segment_score_provenance", "peer_cluster"} & set(sent)
    assert sent == CRM


@pytest.mark.parametrize("toggle", [False, _UNSET], ids=["off", "absent"])
async def test_off_drops_graph_only_values_a_schema_free_answer_carries(probes, toggle):
    """A request with no schema is never cut, so the exclusion must hold at the field set."""
    body = _request(toggle)
    del body["schema"]
    answer, sent = await _converge(probes, body)

    assert answer["fields"]["segment_score"] == 0.42, "a schema-free answer is not cut"
    assert not {"segment_score", "segment_score_provenance", "peer_cluster"} & set(sent)


@pytest.mark.parametrize("toggle", [True, False, _UNSET], ids=["on", "off", "absent"])
async def test_an_observed_graph_only_value_is_never_sent(probes, toggle):
    """Only an admitted value may pass for a graph-only field, never an observation."""
    body = _request(toggle)
    body["entity"] = {**body["entity"], "segment_score": 0.9}
    probes["loop"].return_value = EnrichResponse(
        fields=dict(CRM), confidence=0.9, pass_count=1, state="completed"
    )
    _, sent = await _converge(probes, body)
    assert "segment_score" not in sent and "segment_score_provenance" not in sent


# ── Nothing fabricated ──────────────────────────────────────────────────────


async def test_on_never_sends_an_unadmitted_observed_evidence_entry(probes):
    """v2 evidence ``observed``, ``admitted: false`` never falls back to an observed send."""
    probes["loop"].return_value = EnrichResponse(
        fields=dict(CRM),
        confidence=0.9,
        pass_count=1,
        state="completed",
        contract_version="eie.converge.response/v2",
        field_evidence={
            "website": {"state": "admitted", "admitted": True, "value": CRM["website"]},
            "size": {"state": "admitted", "admitted": True, "value": CRM["size"]},
            "segment_score": {"state": "observed", "admitted": False, "value": 0.9},
        },
    )
    _, sent = await _converge(probes, _request(True))
    assert "segment_score" not in sent and "segment_score_provenance" not in sent
    assert {k: sent[k] for k in CRM} == CRM


async def test_on_never_sends_a_null_graph_only_value(probes):
    probes["loop"].return_value = _loop_result(segment_score=None, peer_cluster=None)
    _, sent = await _converge(probes, _request(True))
    assert not {"segment_score", "segment_score_provenance", "peer_cluster"} & set(sent)


async def test_on_never_sends_a_graph_only_value_the_loop_did_not_admit(probes):
    probes["loop"].return_value = EnrichResponse(
        fields=dict(CRM), confidence=0.9, pass_count=1, state="completed"
    )
    _, sent = await _converge(probes, _request(True))
    assert not {"segment_score", "segment_score_provenance", "peer_cluster"} & set(sent)


async def test_on_never_echoes_a_graph_only_value_ceg_seeded(probes):
    """A graph-inference-result seed is graph-origin: never sent back (G4), legacy or full."""
    probes["loop"].return_value = _loop_result(
        inferences=[
            {"pass": 1, "enriched": list(CRM), "graph_seeded": ["peer_cluster", "segment_score"]}
        ]
    )
    _, sent = await _converge(probes, _request(True))
    assert not {"segment_score", "segment_score_provenance", "peer_cluster"} & set(sent)
    assert {k: sent[k] for k in CRM} == CRM


async def test_on_sends_a_value_the_run_rewrote_after_a_graph_seed(probes):
    """A later enriched or inferred write supersedes the seed: it is the run's own value."""
    probes["loop"].return_value = _loop_result(
        inferences=[
            {"pass": 1, "graph_seeded": ["peer_cluster"]},
            {"pass": 2, "inferred": ["peer_cluster"]},
        ]
    )
    _, sent = await _converge(probes, _request(True))
    assert sent["peer_cluster"] == "c-7"


@pytest.mark.parametrize("state", ["unknown", "abstained", "conflicting", "observed"])
def test_a_v2_result_never_yields_a_captured_value(state):
    """v2 admission is per field evidence; an unadmitted entry is never captured."""
    result = {
        "fields": {**CRM, "segment_score": 0.42},
        "field_evidence": {
            "segment_score": {"state": state, "admitted": False, "value": 0.42},
        },
    }
    assert graph_only_admitted(result, {"website": "string"}, frozenset({"segment_score"})) == {}


def test_capture_takes_only_unnamed_non_null_graph_only_values():
    result = {"fields": {**CRM, "segment_score": 0.42, "peer_cluster": None, "other": "y"}}
    schema = {"website": "string", "size": "integer"}
    graph_only = frozenset({"segment_score", "peer_cluster"})
    assert graph_only_admitted(result, schema, graph_only) == {"segment_score": 0.42}
    # A graph-only field the schema does name is answered, not captured.
    assert graph_only_admitted(result, {**schema, "segment_score": "number"}, graph_only) == {}
    assert graph_only_admitted(result, None, graph_only) == {}
    assert graph_only_admitted(result, schema, frozenset()) == {}


# ── Unchanged elsewhere ─────────────────────────────────────────────────────


@pytest.mark.parametrize("toggle", [True, False, _UNSET], ids=["on", "off", "absent"])
async def test_non_graph_only_fields_are_sent_exactly_as_before(probes, toggle):
    probes["bundle"].return_value = ({}, [], _spec_without_graphonly(), "Account")
    before_answer, before = await _converge(probes, _request())
    probes["router"].notify_graph_sync.reset_mock()
    probes["coordinator"].reset_for_tests()
    probes["bundle"].return_value = ({}, [], SPEC, "Account")
    answer, sent = await _converge(probes, _request(toggle))

    assert answer["fields"] == before_answer["fields"]
    assert {k: v for k, v in sent.items() if k in CRM} == {
        k: v for k, v in before.items() if k in CRM
    }


@pytest.mark.parametrize("toggle", [True, False, _UNSET], ids=["on", "off", "absent"])
async def test_a_domain_without_graphonly_is_unchanged_by_the_toggle(probes, toggle):
    probes["bundle"].return_value = ({}, [], _spec_without_graphonly(), "Account")
    _, baseline = await _converge(probes, _request())
    probes["router"].notify_graph_sync.reset_mock()
    probes["coordinator"].reset_for_tests()
    _, sent = await _converge(probes, _request(toggle))
    assert baseline == CRM
    # Lane L10-b2 (scope 2): toggle ON adds the cut undeclared value as an
    # extension key; OFF and absent send exactly the baseline.
    assert sent == ({**CRM, **_EXTENSION} if toggle is True else CRM)


def test_the_graph_only_set_comes_from_the_declarations():
    assert graph_only_fields(SPEC, "Account") == frozenset({"segment_score", "peer_cluster"})
    assert graph_only_fields(_spec_without_graphonly(), "Account") == frozenset()
    assert graph_only_fields(None, None) == frozenset()


# ── Receiving-node binding ──────────────────────────────────────────────────


async def test_another_nodes_marker_does_not_admit_a_value_into_this_row():
    """With no resolved node, eligibility is still the receiving node's own marker.

    ``Peer`` marks ``segment_score`` graph-only; the endpoint's ``Account`` declares
    it without the marker. A capture made under the union must not reach the row.
    """
    from app.engines.handlers import converge_graph_fields

    spec = copy.deepcopy(_spec_without_graphonly())
    spec["ontology"]["nodes"].append(
        {
            "label": "Peer",
            "properties": [
                {"name": "peer_id", "type": "string", "required": True},
                {"name": "segment_score", "type": "float", "graphonly": True},
            ],
        }
    )
    union = graph_only_fields(spec, None)
    assert union == frozenset({"segment_score"})
    result = {"fields": {"website": "https://a.test"}, "inferences": []}
    sent = await converge_graph_fields(
        tenant=TENANT,
        entity_id=None,
        domain="generic",
        result=result,
        request_entity=None,
        domain_spec=spec,
        node_label=None,
        shape=lambda _domain, fields: dict(fields),
        graph_only=union,
        include_graph_only=True,
        graph_only_extra={"segment_score": 0.42},
    )
    assert "segment_score" not in sent
    assert sent["website"] == "https://a.test"


async def test_receiving_node_marker_admits_with_unresolved_node_label():
    from app.engines.handlers import converge_graph_fields

    union = graph_only_fields(SPEC, None)
    result = {"fields": {"website": "https://a.test"}, "inferences": []}
    sent = await converge_graph_fields(
        tenant=TENANT,
        entity_id=None,
        domain="generic",
        result=result,
        request_entity=None,
        domain_spec=SPEC,
        node_label=None,
        shape=lambda _domain, fields: dict(fields),
        graph_only=union,
        include_graph_only=True,
        graph_only_extra={"segment_score": 0.42},
    )
    assert sent["segment_score"] == 0.42
    assert sent["segment_score_provenance"] == "enriched"


def _two_endpoint_spec() -> dict[str, Any]:
    """``Account`` and ``Peer`` each declare an endpoint and mark ``segment_score``."""
    spec = copy.deepcopy(SPEC)
    spec["ontology"]["nodes"].append(
        {
            "label": "Peer",
            "properties": [
                {"name": "peer_id", "type": "string", "required": True},
                {"name": "segment_score", "type": "float", "graphonly": True},
            ],
        }
    )
    spec["sync"]["endpoints"].append(
        {"path": "/v1/sync/peers", "targetnode": "Peer", "idproperty": "peer_id"}
    )
    return spec


async def _bound_field_set(spec: dict[str, Any], delivery_node_label: str | None) -> dict:
    from app.engines.handlers import converge_graph_fields

    return await converge_graph_fields(
        tenant=TENANT,
        entity_id=None,
        domain="generic",
        result={"fields": {"website": "https://a.test"}, "inferences": []},
        request_entity=None,
        domain_spec=spec,
        node_label="Account",
        shape=lambda _domain, fields: dict(fields),
        graph_only=graph_only_fields(spec, "Account"),
        include_graph_only=True,
        graph_only_extra={"segment_score": 0.42},
        delivery_node_label=delivery_node_label,
    )


async def test_capture_when_delivery_resolves_the_same_node():
    sent = await _bound_field_set(_two_endpoint_spec(), "Account")
    assert sent["segment_score"] == 0.42
    assert sent["segment_score_provenance"] == "enriched"


@pytest.mark.parametrize(
    "delivery_label",
    [
        pytest.param("Peer", id="delivery-resolves-another-node"),
        pytest.param("account", id="delivery-resolves-no-endpoint"),
    ],
)
async def test_no_capture_when_delivery_resolves_elsewhere(delivery_label):
    """Delivery pins the intent's contract from the request's label, not the bundle's.

    When that label names another endpoint, or none among several, the captured
    value must not ride this row: nothing graph-only is added. Other fields are
    unchanged.
    """
    sent = await _bound_field_set(_two_endpoint_spec(), delivery_label)
    assert "segment_score" not in sent
    assert sent["website"] == "https://a.test"

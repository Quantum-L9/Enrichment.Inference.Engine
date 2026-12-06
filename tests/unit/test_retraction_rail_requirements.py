"""Lane N19: the retraction_v1 rail case's verdict functions and its rail-only switches.

The case itself runs on the gate_loop rail (EIE + Gate + CEG + Neo4j), which the CTO runs at the
integrated heads. These tests pin, without the rail, what each verdict function accepts and
refuses, that EIE's internal finding identity is the rail's, and that joint retraction v1 is on
only inside the case's window: every compose default stays off, and so do the code defaults.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from app.core.config import Settings
from app.services.graph_return_channel import finding_identity
from tests.e2e.gate_loop import rail

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "tests" / "e2e" / "gate_loop" / "compose.gate_loop.yml"
S = "sn-rt-0001"
WIRE = "ceg-wire-key"
FIELD = rail.N19_DERIVED_FIELD
IDENTITY = finding_identity(WIRE, S, "region", rail.N19_RULE)


def test_the_rail_keys_findings_as_eie_does() -> None:
    assert rail.n19_finding_identity(WIRE, S, "region", rail.N19_RULE) == IDENTITY


def _target(**over: str) -> dict:
    row = {
        "field": "region",
        "rule": rail.N19_RULE,
        "producer_key": WIRE,
        "finding_key": IDENTITY,
        "state": "retained",
        "reason": "",
    }
    row.update(over)
    return row


def test_rv1_needs_the_finding_under_cegs_wire_key() -> None:
    assert rail.rv1_finding_retained([_target()], WIRE, S)
    assert not rail.rv1_finding_retained([_target()], "", S)
    assert not rail.rv1_finding_retained([_target(producer_key="other")], WIRE, S)
    assert not rail.rv1_finding_retained([_target(finding_key=WIRE)], WIRE, S)
    assert not rail.rv1_finding_retained([_target(field="band")], WIRE, S)


def _source(**over: object) -> dict:
    intent = {
        "seq": 7,
        "origin": "converge",
        "fields": {
            FIELD: "west",
            f"{FIELD}_provenance": "enriched",
            "line_provenance": "enriched",
        },
        "field_lineage": {FIELD: {"findings": [IDENTITY], "provider_evidence": False}},
    }
    intent.update(over)
    return intent


def test_rv2_needs_the_enriched_value_and_its_lineage() -> None:
    assert rail.rv2_lineage_recorded(_source(), FIELD, IDENTITY)
    assert not rail.rv2_lineage_recorded(None, FIELD, IDENTITY)
    assert not rail.rv2_lineage_recorded(_source(origin="enrich"), FIELD, IDENTITY)
    assert not rail.rv2_lineage_recorded(_source(field_lineage=None), FIELD, IDENTITY)
    observed = _source(fields={FIELD: "x", f"{FIELD}_provenance": "observed"})
    assert not rail.rv2_lineage_recorded(observed, FIELD, IDENTITY)


def test_rv3_needs_exactly_one_retraction_with_a_withdrawal_queued() -> None:
    one = {"retracts_key": IDENTITY, "state": "withdrawal_queued"}
    assert rail.rv3_retraction_recorded([one], IDENTITY)
    assert not rail.rv3_retraction_recorded([], IDENTITY)
    assert not rail.rv3_retraction_recorded([one, one], IDENTITY)
    assert not rail.rv3_retraction_recorded([{**one, "state": "no_match"}], IDENTITY)


def _withdrawal(**over: object) -> dict:
    intent = {
        "seq": 9,
        "origin": "retraction",
        "fields": {"withdrawn_fields": [FIELD], "line_provenance": "enriched"},
    }
    intent.update(over)
    return intent


def test_rv4_needs_one_named_field_no_value_and_a_higher_version() -> None:
    assert rail.rv4_withdrawal_row(_withdrawal(), 7, FIELD)
    assert not rail.rv4_withdrawal_row(_withdrawal(seq=7), 7, FIELD)
    assert not rail.rv4_withdrawal_row(None, 7, FIELD)
    with_value = {"withdrawn_fields": [FIELD], "line_provenance": "enriched", FIELD: None}
    assert not rail.rv4_withdrawal_row(_withdrawal(fields=with_value), 7, FIELD)


def test_rv5_needs_the_ack_and_the_graph_readback() -> None:
    ack = {"withdrawals": {"withdrawn": [{"id": S, "field": FIELD}], "not_applicable_observed": []}}
    assert rail.rv5_withdrawn(ack, S, FIELD, {"title": '"t"'})
    assert not rail.rv5_withdrawn(ack, S, FIELD, {FIELD: '"west"'})
    assert not rail.rv5_withdrawn({"withdrawals": {"withdrawn": []}}, S, FIELD, {})
    assert not rail.rv5_withdrawn(None, S, FIELD, {})


def test_rv6_needs_no_withdrawal_and_the_value_unchanged() -> None:
    assert rail.rv6_kept(0, '"det:band"', '"det:band"')
    assert not rail.rv6_kept(1, '"det:band"', '"det:band"')
    assert not rail.rv6_kept(0, None, None)
    assert not rail.rv6_kept(0, '"det:band"', None)


def test_rv7_needs_the_not_newer_no_op_and_an_unchanged_graph() -> None:
    row = {"id": S, "outcome": "no_op", "reason": "withdrawal_not_newer"}
    answer = {"ok": True, "payload": {"rows": [row]}}
    assert rail.rv7_not_newer(answer, S, {"a": "1"}, {"a": "1"})
    assert not rail.rv7_not_newer(answer, S, {"a": "1"}, {})
    assert not rail.rv7_not_newer({"payload": {"rows": []}}, S, {}, {})


def test_the_case_and_its_ids_are_registered() -> None:
    assert rail.CASES["retraction_v1"] is rail.c_retraction_v1
    assert rail.CASE_IDS["retraction_v1"] == tuple(f"RV-{n}" for n in range(1, 8))


def _env(service: str) -> dict:
    return yaml.safe_load(COMPOSE.read_text())["services"][service]["environment"]


def test_retraction_is_on_only_inside_the_cases_window() -> None:
    off = "${GL_RETRACTION:-false}"
    assert _env("enrichment-engine")["L9_GRAPH_RETRACTION_ENABLED"] == off
    graph = _env("graph")
    assert graph["GRAPH_INFERENCE_RETRACTION_ENABLED"] == off
    assert graph["SYNC_ENRICHED_WITHDRAWAL_ENABLED"] == off
    # CEG refuses the withdrawal flag at start-up without these two (CEG #660).
    assert graph["SYNC_PROVENANCE_PRECEDENCE_ENABLED"] == "true"
    assert graph["SYNC_WRITER_SCOPED_LINE_DELETE_ENABLED"] == "true"


def test_the_code_default_stays_off() -> None:
    assert Settings.model_fields["l9_graph_retraction_enabled"].default is False


# ── SPEC B2: the rail cartridge's derived field has no provider evidence ─────

CARTRIDGE = ROOT / "tests" / "e2e" / "gate_loop" / "cartridges" / "synthneutral" / "spec.yaml"


def _cartridge() -> dict:
    return yaml.safe_load(CARTRIDGE.read_text(encoding="utf-8"))


def test_the_committed_cartridge_is_unchanged() -> None:
    """Outside the window EIE serves the committed cartridge, which CEG's TEST_ONLY.json mirrors."""
    (station,) = [n for n in _cartridge()["ontology"]["nodes"] if n["label"] == "Station"]
    props = {p["name"]: p for p in station["properties"]}
    assert "graphonly" not in props[FIELD]
    assert _cartridge()["inference_rules"] == []


def _overlay() -> dict:
    return yaml.safe_load(rail.n19_overlay(CARTRIDGE.read_text(encoding="utf-8")))


def test_the_window_overlay_makes_the_field_graph_only_and_adds_the_rule() -> None:
    spec = _overlay()
    (station,) = [n for n in spec["ontology"]["nodes"] if n["label"] == "Station"]
    props = {p["name"]: p for p in station["properties"]}
    assert props[FIELD].get("graphonly") is True
    assert f"{FIELD}_provenance" in props
    (rule,) = spec["inference_rules"]
    assert [o["field"] for o in rule["outputs"]] == [FIELD]
    assert [c["field"] for c in rule["conditions"]] == ["region"]
    # Nothing else moves: the overlay is the committed cartridge plus these two changes.
    committed = _cartridge()
    for name in ("ontology", "inference_rules"):
        spec.pop(name)
        committed.pop(name)
    assert spec == committed


async def _converge(monkeypatch: pytest.MonkeyPatch, schema: dict[str, str]) -> dict:
    from constellation_node_sdk.transport import create_transport_packet

    from app.core.config import get_settings
    from app.engines.convergence_controller import run_convergence_loop
    from app.models.schemas import EnrichRequest
    from app.services import graph_return_channel as grc
    from app.services.kb_resolver import KBResolver

    monkeypatch.setattr(get_settings(), "l9_enrichment_provider", "deterministic")
    monkeypatch.setattr(get_settings(), "l9_environment", "test")
    monkeypatch.setattr(grc, "_durable_store", lambda: None)
    grc.GraphReturnChannel.reset_instance()
    finding = {
        "entity_id": S,
        "field": "region",
        "value": "West",
        "confidence": 0.9,
        "rule": rail.N19_RULE,
    }
    await grc.GraphReturnChannel.get_instance().submit(
        create_transport_packet(
            action="graph-inference-result",
            payload={"inference_outputs": [finding]},
            tenant="synthneutral",
            source_node="gate",
            destination_node="enrichment-engine",
            reply_to="gate",
            idempotency_key=WIRE,
        )
    )
    spec = _overlay()
    request = EnrichRequest(
        entity={"id": S, "station_id": S, "title": "TEST_ONLY", "postal_code": "94105"},
        object_type="synthneutral",
        objective="N19 B2",
        schema=schema,
        kb_context="synthneutral",
        max_variations=2,
        consensus_threshold=0.8,
        graph_only_targets=True,
    )
    try:
        response = await run_convergence_loop(
            request=request,
            settings=get_settings(),
            kb_resolver=KBResolver(get_settings().kb_dir),
            idem_store=None,
            inference_rules=spec["inference_rules"],
            domain_hints=None,
            domain_spec=spec,
            tenant_id="synthneutral",
            entity_id=S,
            node_label="Station",
        )
    finally:
        grc.GraphReturnChannel.reset_instance()
    return response.model_dump()


@pytest.mark.asyncio
async def test_b2_the_consuming_converge_derives_the_field_only_from_the_seed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """S (R3): no provider evidence for the field or for the seeded region it is derived from."""
    result = await _converge(monkeypatch, {"title": "string", "postal_code": "string"})
    enriched = {n for e in result["inferences"] for n in e["enriched"]}
    inferred = {n for e in result["inferences"] for n in e["inferred"]}
    seeded = {n for e in result["inferences"] for n in e["graph_seeded"]}
    assert FIELD in inferred and "region" in seeded
    assert FIELD not in enriched and "region" not in enriched


@pytest.mark.asyncio
async def test_b2_naming_the_field_gives_it_provider_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T (RV-6): the provider answers the field, so its value is never derived purely."""
    result = await _converge(
        monkeypatch, {"title": "string", "postal_code": "string", FIELD: "string"}
    )
    enriched = {n for e in result["inferences"] for n in e["enriched"]}
    assert FIELD in enriched

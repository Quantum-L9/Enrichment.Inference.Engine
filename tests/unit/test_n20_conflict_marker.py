"""Lane N20: joint conflict carrier v1 (operator ruling D16 A), EIE's emitter.

SPEC: docs/campaigns/eie-capability-realization-ii-12-03-26/lanes/N20_CONFLICT_MARKER.md
(frozen tests T1-T14). Shapes are synthetic; no field name, node label or
cartridge is special-cased (G6).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from app.core.config import get_settings
from app.engines import handlers
from app.engines import packet_router as pr
from app.engines import sync_field_set as fs
from app.engines.packet_router import GraphSyncContract
from app.services import pg_store

pytestmark = pytest.mark.unit

SCHEMA: dict[str, Any] = {
    "rec_id": {"name": "rec_id", "type": "string"},
    # Full-mode scalars (a provenance companion is declared).
    "grade": {"name": "grade", "type": "string"},
    "grade_provenance": {"name": "grade_provenance", "type": "enum"},
    "zone": {"name": "zone", "type": "string"},
    "zone_provenance": {"name": "zone_provenance", "type": "enum"},
    # Legacy: no provenance declared.
    "unit": {"name": "unit", "type": "string"},
    "line_provenance": {
        "name": "line_provenance",
        "type": "enum",
        "values": ["observed", "enriched"],
    },
}
CONTRACT = GraphSyncContract(
    entity_type="recs", id_property="rec_id", source="spec", row_schema=SCHEMA
)


def _candidate(value: Any, source_type: str, confidence: Any = 0.7) -> dict[str, Any]:
    return {"value": value, "confidence": confidence, "sources": [{"source_type": source_type}]}


CONFLICT: dict[str, Any] = {
    "state": "conflicting",
    "admitted": False,
    "confidence": None,
    "conflict": {
        "candidates": [_candidate("A", "provider", 0.7), _candidate("B", "graph", 0.6)],
        "resolution": None,
    },
}
UNKNOWN: dict[str, Any] = {"state": "unknown", "admitted": False, "confidence": None}
WIRE_CANDIDATES = [
    {"value": "A", "source": "claim", "confidence": 0.7},
    {"value": "B", "source": "inference", "confidence": 0.6},
]


@pytest.fixture
def carrier_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "l9_graph_conflict_marker_enabled", True)


@pytest.fixture
def carrier_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "l9_graph_conflict_marker_enabled", False)


def _state(entry: dict[str, Any], *, allowed: bool = True) -> fs.FieldState:
    state = fs.evidence_state(entry, conflict_allowed=allowed, field_name="f")
    assert state is not None
    return state


def _field_set(
    evidence_states: dict[str, fs.FieldState] | None, admitted: dict[str, Any] | None = None
) -> dict[str, Any]:
    selection = fs.select(
        admitted=admitted or {},
        observed={},
        graph_origin=(),
        row_schema=SCHEMA,
        id_property="rec_id",
        evidence_states=evidence_states,
    )
    return fs.label(selection.values, selection.provenance, SCHEMA, states=selection.states)


def _markers(fields: dict[str, Any]) -> list[str]:
    return sorted(k for k in fields if k.endswith(("_state", "_conflict")))


# ── T1 flag off ──


@pytest.mark.usefixtures("carrier_off")
def test_t1_flag_off_reads_no_state_and_the_field_set_is_unchanged() -> None:
    result = {"field_evidence": {"grade": CONFLICT, "zone": UNKNOWN}}
    assert handlers.field_states(result, {}) == {}
    off = _field_set(handlers.field_states(result, {}), admitted={"unit": "kg"})
    assert off == _field_set(None, admitted={"unit": "kg"})
    assert _markers(off) == []


@pytest.mark.usefixtures("carrier_off")
def test_t1_flag_off_projection_and_extension_names_are_unchanged() -> None:
    fields = {"grade_state": "conflicting", "unit": "kg", "line_provenance": "enriched"}
    projection = pr.project_graph_sync_row(entity_id="r1", fields=fields, contract=CONTRACT)
    assert projection.row is not None
    assert "grade_state" not in projection.row
    assert "grade_state" in projection.dropped
    assert pr.extension_key_defect("region_state", "x") is None
    kept, withheld = pr._withhold_shared({"grade_state": "unknown"}, CONTRACT)
    assert kept == {"grade_state": "unknown"} and withheld == ()


# ── T2-T4 the states ──


@pytest.mark.usefixtures("carrier_on")
def test_t2_conflicting_field_sends_state_and_candidates_never_the_value() -> None:
    fields = _field_set({"grade": _state(CONFLICT)})
    assert "grade" not in fields
    assert fields["grade_state"] == "conflicting"
    assert fields["grade_conflict"] == {"candidates": WIRE_CANDIDATES}
    assert fields["line_provenance"] == "enriched"


@pytest.mark.usefixtures("carrier_on")
def test_t3_unknown_field_sends_state_only() -> None:
    fields = _field_set({"zone": _state(UNKNOWN)})
    assert "zone" not in fields
    assert fields["zone_state"] == "unknown"
    assert "zone_conflict" not in fields


@pytest.mark.usefixtures("carrier_on")
def test_t4_known_field_sends_its_value_and_no_marker() -> None:
    fields = _field_set({"grade": _state(CONFLICT)}, admitted={"grade": "A"})
    assert fields["grade"] == "A"
    assert fields["grade_provenance"] == "enriched"
    assert _markers(fields) == []
    assert fs.evidence_state({"state": "external_claim"}, conflict_allowed=True) is None


# ── T5 non-governed field ──


@pytest.mark.usefixtures("carrier_on")
def test_t5_a_legacy_field_never_carries_a_marker() -> None:
    fields = _field_set({"unit": _state(CONFLICT)}, admitted={"unit": "kg"})
    assert fields["unit"] == "kg"
    assert _markers(fields) == []
    assert _markers(_field_set({"unit": _state(UNKNOWN)})) == []


# ── T6-T8 the conflict block's bounds ──


@pytest.mark.parametrize("count", [1, 9])
def test_t6_candidate_count_outside_two_to_eight_sends_state_only(count: int) -> None:
    entry = {
        **CONFLICT,
        "conflict": {"candidates": [_candidate(f"v{i}", "provider") for i in range(count)]},
    }
    state = _state(entry)
    assert state.state == "conflicting"
    assert state.conflict is None


def test_t6_eight_candidates_is_the_bound() -> None:
    entry = {
        **CONFLICT,
        "conflict": {"candidates": [_candidate(f"v{i}", "provider") for i in range(8)]},
    }
    assert len(_state(entry).conflict["candidates"]) == 8  # type: ignore[index]


@pytest.mark.parametrize("value", ["x" * 257, {"nested": 1}, ["a"], None, float("nan")])
def test_t7_oversized_or_non_scalar_value_sends_state_only(value: Any) -> None:
    entry = {
        **CONFLICT,
        "conflict": {"candidates": [_candidate(value, "provider"), _candidate("B", "provider")]},
    }
    assert _state(entry).conflict is None
    assert (
        _state(
            {
                **CONFLICT,
                "conflict": {
                    "candidates": [_candidate("x" * 256, "provider"), _candidate("B", "provider")]
                },
            }
        ).conflict
        is not None
    )


def test_t7_unmappable_source_or_missing_confidence_sends_state_only() -> None:
    no_source = {
        "conflict": {"candidates": [_candidate("A", "mystery"), _candidate("B", "provider")]}
    }
    no_confidence = {
        "conflict": {
            "candidates": [
                _candidate("A", "request_observation", None),
                _candidate("B", "provider"),
            ]
        }
    }
    assert _state({**CONFLICT, **no_source}).conflict is None
    # Q1 (SPEC): an observation states no confidence; until decided, the block is omitted.
    assert _state({**CONFLICT, **no_confidence}).conflict is None


@pytest.mark.usefixtures("carrier_on")
def test_t8_candidates_only_for_a_field_the_cartridge_declares_non_pii() -> None:
    result = {"field_evidence": {"grade": CONFLICT}}
    undeclared = handlers.field_states(result, {})
    assert undeclared["grade"].conflict is None  # cannot tell: state only
    pii = handlers.field_states(result, {"compliance": {"pii": {"fields": ["grade"]}}})
    assert pii["grade"].state == "conflicting"
    assert pii["grade"].conflict is None
    clear = handlers.field_states(result, {"compliance": {"pii": {"fields": []}}})
    assert clear["grade"].conflict == {"candidates": WIRE_CANDIDATES}


# ── T9 echo guard ──


@pytest.mark.usefixtures("carrier_on")
def test_t9_echo_guard_suppresses_settled_markers_and_resends_changed_ones() -> None:
    states = {"grade": _state(CONFLICT)}
    fields = _field_set(states)
    settled = {"grade": {k: fields[k] for k in ("grade_state", "grade_conflict")}}
    assert fs.apply_echo_guard(fields, {}, settled, states=states) == {}
    moved = {"grade": {"grade_state": "unknown"}}
    assert fs.apply_echo_guard(fields, {}, moved, states=states) == fields
    assert fs.apply_echo_guard(fields, {}, {}, states=states) == fields


@pytest.mark.usefixtures("carrier_on")
def test_t9_an_acknowledged_marker_settles_and_a_later_value_replaces_it() -> None:
    states = {"grade": _state(CONFLICT)}
    sent = fs.record_companion_state(_field_set(states), {}, states)
    assert sent[fs.MARKER_STATE] == {
        "grade": {"grade_state": "conflicting", "grade_conflict": {"candidates": WIRE_CANDIDATES}}
    }
    settled = pg_store.settled_graph_fields([("acknowledged", 1, sent)])
    assert settled["grade"] == sent[fs.MARKER_STATE]["grade"]
    assert "grade_state" not in settled
    valued = _field_set({}, admitted={"grade": "A"})
    later = pg_store.settled_graph_fields([("acknowledged", 1, sent), ("acknowledged", 1, valued)])
    assert later["grade"] == {"grade": "A", "grade_provenance": "enriched"}
    pending = pg_store.settled_graph_fields([("pending", 1, sent)])
    assert "grade" not in pending


# ── T10 extension spoof ──


@pytest.mark.usefixtures("carrier_on")
def test_t10_an_extension_key_never_spoofs_a_marker() -> None:
    assert pr.extension_key_defect("region_state", "conflicting") == "bad_name"
    assert pr.extension_key_defect("region_conflict", "x") == "bad_name"
    assert pr.extension_key_defect("region", "x") is None


# ── T11 L5-GUARD ──


@pytest.mark.usefixtures("carrier_on")
def test_t11_a_shared_fields_markers_are_withheld_with_it() -> None:
    fields = {**_field_set({"grade": _state(CONFLICT)}), "unit": "kg"}
    kept, withheld = pr._withhold_shared(fields, CONTRACT)
    assert _markers(kept) == []
    assert {"grade_state", "grade_conflict"} <= set(withheld)
    assert kept["unit"] == "kg"
    assert pr._shared_values_withheld({"grade_state": "unknown"}, CONTRACT)


# ── T12 projection ──


@pytest.mark.usefixtures("carrier_on")
def test_t12_projection_keeps_valid_markers_of_governed_fields_only() -> None:
    fields = {
        **_field_set({"grade": _state(CONFLICT), "zone": _state(UNKNOWN)}),
        "unit_state": "conflicting",
    }
    projection = pr.project_graph_sync_row(entity_id="r1", fields=fields, contract=CONTRACT)
    row = projection.row
    assert row is not None
    assert row["grade_state"] == "conflicting"
    assert row["grade_conflict"] == {"candidates": WIRE_CANDIDATES}
    assert row["zone_state"] == "unknown"
    assert "unit_state" not in row and "unit_state" in projection.dropped
    assert fs.MARKER_STATE not in row


@pytest.mark.usefixtures("carrier_on")
@pytest.mark.parametrize(
    ("extra", "kept_state", "kept_conflict"),
    [
        ({"grade_state": "bogus"}, False, False),
        ({"grade_state": "unknown"}, True, False),  # candidates only beside conflicting
        (
            {"grade_conflict": {"candidates": [WIRE_CANDIDATES[0]] * 9}},
            True,
            False,
        ),
        ({"grade": "A", "grade_provenance": "enriched"}, False, False),  # F present: no marker
    ],
)
def test_t12_a_malformed_marker_is_never_sent(
    extra: dict[str, Any], kept_state: bool, kept_conflict: bool
) -> None:
    fields = {**_field_set({"grade": _state(CONFLICT)}), **extra}
    row = pr.project_graph_sync_row(entity_id="r1", fields=fields, contract=CONTRACT).row
    assert row is not None
    assert ("grade_state" in row) is kept_state
    assert ("grade_conflict" in row) is kept_conflict


@pytest.mark.usefixtures("carrier_on")
def test_t12_a_marker_on_a_row_that_is_not_enriched_is_dropped() -> None:
    fields = {"grade_state": "unknown", "unit": "kg"}
    row = pr.project_graph_sync_row(entity_id="r1", fields=fields, contract=CONTRACT).row
    assert row is not None and "grade_state" not in row


# ── T13 marker-only row ──


@pytest.mark.usefixtures("carrier_on")
def test_t13_a_marker_only_row_is_content_and_enriched() -> None:
    fields = _field_set({"zone": _state(UNKNOWN)})
    assert set(fields) == {"zone_state", "line_provenance"}
    assert pr.carries_row_values(fields, CONTRACT)
    assert pr.enriched_row(fields, SCHEMA)
    projection = pr.project_graph_sync_row(entity_id="r1", fields=fields, contract=CONTRACT)
    assert projection.row == {
        "rec_id": "r1",
        "zone_state": "unknown",
        "line_provenance": "enriched",
    }
    assert projection.identity_only is False
    assert not pr.carries_row_values({fs.MARKER_STATE: {}}, CONTRACT)


# ── T14 declared-name collision ──


@pytest.mark.usefixtures("carrier_on")
def test_t14_a_declared_property_of_the_markers_name_suppresses_the_marker() -> None:
    schema = {**SCHEMA, "grade_state": {"name": "grade_state", "type": "string"}}
    selection = fs.select(
        admitted={},
        observed={},
        graph_origin=(),
        row_schema=schema,
        id_property="rec_id",
        evidence_states={"grade": _state(CONFLICT)},
    )
    assert selection.states == {}


@pytest.mark.usefixtures("carrier_on")
def test_markers_need_an_endpoint_that_declares_line_provenance() -> None:
    schema = {k: v for k, v in SCHEMA.items() if k != "line_provenance"}
    selection = fs.select(
        admitted={},
        observed={},
        graph_origin=(),
        row_schema=schema,
        id_property="rec_id",
        evidence_states={"grade": _state(CONFLICT)},
    )
    assert selection.states == {}


# ── wiring: handlers.converge_graph_fields on the TEST_ONLY synthneutral cartridge ──

# A frozen copy of the rail cartridge without a compliance.pii declaration (#549), so N20's Q2
# contract (no declaration: state only) is tested independently of the rail fixture, which now
# declares its fields non-PII for the cross-engine conflict_marker_v1 case.
SYNTH_SPEC = yaml.safe_load(
    (Path(__file__).resolve().parents[1] / "fixtures/n20_synthneutral_no_pii.spec.yaml").read_text(
        encoding="utf-8"
    )
)
assert "compliance" not in SYNTH_SPEC  # the fixture's premise; Q2's state-only path


async def _converge_fields(monkeypatch: pytest.MonkeyPatch, settled: dict[str, Any]) -> dict:
    async def _settled(*_args: Any) -> dict[str, Any]:
        return settled

    monkeypatch.setattr(handlers, "_settled_graph_fields", _settled)
    result = {
        "contract_version": "eie.converge.response/v2",
        "fields": {},
        "field_evidence": {"band": CONFLICT, "title": UNKNOWN},
    }
    return await handlers.converge_graph_fields(
        tenant="synthneutral",
        entity_id="st-1",
        domain="synthneutral",
        result=result,
        request_entity={},
        domain_spec=SYNTH_SPEC,
        node_label="Station",
        shape=lambda _domain, values: values,
    )


async def test_converge_field_set_carries_markers_only_with_the_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "l9_graph_conflict_marker_enabled", False)
    off = await _converge_fields(monkeypatch, {})
    assert _markers(off) == []
    monkeypatch.setattr(get_settings(), "l9_graph_conflict_marker_enabled", True)
    on = await _converge_fields(monkeypatch, {})
    # band is full mode on the cartridge (band_provenance); title is legacy: no marker.
    assert on["band_state"] == "conflicting"
    assert "band_conflict" not in on  # the cartridge declares no PII class: state only (Q2)
    assert "band" not in on
    assert "title_state" not in on
    assert on["line_provenance"] == "enriched"
    assert on[fs.MARKER_STATE] == {"band": {"band_state": "conflicting"}}
    # Settled and unchanged: the guard suppresses it and nothing is sent.
    assert await _converge_fields(monkeypatch, {"band": {"band_state": "conflicting"}}) == {}

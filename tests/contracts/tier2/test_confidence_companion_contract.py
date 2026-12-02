"""Tier 2: the ``X_confidence`` companion matches its data contract (lane L10-c).

Contract: docs/contracts/data/graph_sync_intents.md *Confidence companions*
(CEG addendum A2 (b)). The labeller is the only source; a companion rides only
beside a scalar value labelled ``enriched``, is a finite float in [0.0, 1.0],
is never clamped, never fabricated, never on an observed value, and the echo
guard resends a field whose confidence the graph does not hold.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L10-c (CTO answer Q2)
  pr_class: tier2_test
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest

from app.engines import sync_field_set
from app.engines.packet_router import GraphSyncContract, project_graph_sync_row

REPO = Path(__file__).resolve().parents[3]
DOC = REPO / "docs" / "contracts" / "data" / "graph_sync_intents.md"
SCHEMA: dict[str, dict[str, Any]] = {
    "site_id": {"type": "string"},
    "band": {"type": "string"},
    "band_provenance": {"type": "string"},
}
CONTRACT = GraphSyncContract(
    entity_type="sites", id_property="site_id", source="domain_spec", row_schema=SCHEMA
)
ENRICHED = {"band": "enriched"}


def _doc() -> str:
    return " ".join(DOC.read_text(encoding="utf-8").split())


def test_the_contract_states_the_companion_rule() -> None:
    doc = _doc()
    assert "### Confidence companions (`X_confidence`, CEG addendum A2 (b))" in doc
    assert "A confidence is never fabricated and never clamped." in doc
    assert "the row is still sent with its value" in doc
    assert "whether or not the domain spec declares it" in doc


def test_an_enriched_value_with_evidence_carries_a_valid_companion() -> None:
    fields = sync_field_set.label({"band": "B2"}, ENRICHED, SCHEMA, {"band": 0.5})
    assert fields == {"band": "B2", "band_provenance": "enriched", "band_confidence": 0.5}
    row = project_graph_sync_row(entity_id="s-1", fields=fields, contract=CONTRACT).row
    assert row is not None and row["band_confidence"] == 0.5


@pytest.mark.parametrize("bad", [-0.01, 1.01, math.nan, math.inf, True])
def test_an_invalid_confidence_is_never_clamped_and_the_row_is_sent(bad: Any) -> None:
    fields = sync_field_set.label({"band": "B2"}, ENRICHED, SCHEMA, {"band": bad})
    assert "band_confidence" not in fields
    row = project_graph_sync_row(entity_id="s-1", fields=fields, contract=CONTRACT).row
    assert row == {"site_id": "s-1", "band": "B2", "band_provenance": "enriched"}


def test_never_on_an_observed_value_and_never_fabricated() -> None:
    observed = sync_field_set.label({"band": "B2"}, {"band": "observed"}, SCHEMA, {"band": 0.5})
    assert "band_confidence" not in observed
    no_evidence = sync_field_set.label({"band": "B2"}, ENRICHED, SCHEMA, {})
    assert "band_confidence" not in no_evidence
    passed_in = sync_field_set.label({"band": "B2", "band_confidence": 0.9}, ENRICHED, SCHEMA, {})
    assert "band_confidence" not in passed_in


STATE = sync_field_set.COMPANION_STATE


def test_the_echo_guard_resends_a_changed_confidence() -> None:
    """Lane L10-c4: the settled companion state rides in the field's own entry."""
    fields = sync_field_set.label({"band": "B2"}, ENRICHED, SCHEMA, {"band": 0.5})
    held: dict[str, dict[str, Any]] = {"band": {"band": "B2", "band_provenance": "enriched"}}
    assert sync_field_set.apply_echo_guard(fields, ENRICHED, held) == fields, "unknown resends"
    held["band"]["band_confidence"] = 0.4
    assert sync_field_set.apply_echo_guard(fields, ENRICHED, held) == fields
    held["band"]["band_confidence"] = 0.5
    assert sync_field_set.apply_echo_guard(fields, ENRICHED, held) == {}


# ── lane L10-c4 (M-L10C4-C, M-XCONF-2): the guard compares the companion state ──


def test_the_guard_resends_when_the_settled_companion_state_differs() -> None:
    """Settled present, current absent -- and the reverse -- both resend."""
    unscored = sync_field_set.label({"band": "B2"}, ENRICHED, SCHEMA, {})
    scored = sync_field_set.label({"band": "B2"}, ENRICHED, SCHEMA, {"band": 0.8})
    present = {"band": {"band": "B2", "band_provenance": "enriched", "band_confidence": 0.8}}
    absent = {"band": {"band": "B2", "band_provenance": "enriched", "band_confidence": None}}
    assert sync_field_set.apply_echo_guard(unscored, ENRICHED, present) == unscored
    assert sync_field_set.apply_echo_guard(scored, ENRICHED, absent) == scored
    assert sync_field_set.apply_echo_guard(unscored, ENRICHED, absent) == {}
    assert sync_field_set.apply_echo_guard(scored, ENRICHED, present) == {}


def test_an_unknown_settled_companion_state_resends() -> None:
    """History with no recorded companion state (before L10-c4) never suppresses."""
    unscored = sync_field_set.label({"band": "B2"}, ENRICHED, SCHEMA, {})
    unknown = {"band": {"band": "B2", "band_provenance": "enriched"}}
    assert sync_field_set.apply_echo_guard(unscored, ENRICHED, unknown) == unscored


def test_the_guarded_field_set_records_each_enriched_scalars_companion_state() -> None:
    scored = sync_field_set.label({"band": "B2"}, ENRICHED, SCHEMA, {"band": 0.5})
    assert sync_field_set.record_companion_state(scored, ENRICHED) == {
        **scored,
        STATE: {"band": 0.5},
    }
    unscored = sync_field_set.label({"band": "B2"}, ENRICHED, SCHEMA, {})
    assert sync_field_set.record_companion_state(unscored, ENRICHED)[STATE] == {"band": None}
    observed = sync_field_set.label({"band": "B2"}, {"band": "observed"}, SCHEMA, {})
    assert STATE not in sync_field_set.record_companion_state(observed, {"band": "observed"})
    assert sync_field_set.record_companion_state({}, ENRICHED) == {}


def test_an_acknowledged_intent_settles_the_companion_state_it_recorded() -> None:
    from app.services import pg_store

    scored = {"band": "B2", "band_provenance": "enriched", "band_confidence": 0.8}
    unscored = {"band": "B2", "band_provenance": "enriched"}
    acked = pg_store.GRAPH_INTENT_ACKNOWLEDGED
    settled = pg_store.settled_graph_fields(
        [
            (acked, 1, {**scored, STATE: {"band": 0.8}}),
            (acked, 1, {**unscored, STATE: {"band": None}}),
        ]
    )
    assert settled == {"band": {**unscored, "band_confidence": None}}
    pre_lane = pg_store.settled_graph_fields([(acked, 1, scored)])
    assert pre_lane == {"band": unscored}, "no record: the companion state is unknown"


def test_the_companion_state_record_never_reaches_the_wire() -> None:
    fields = sync_field_set.record_companion_state(
        sync_field_set.label({"band": "B2"}, ENRICHED, SCHEMA, {"band": 0.5}), ENRICHED
    )
    assert fields[STATE] == {"band": 0.5}
    projection = project_graph_sync_row(entity_id="s-1", fields=fields, contract=CONTRACT)
    assert STATE not in projection.dropped, "the record is skipped, never reported as dropped"
    row = projection.row
    assert row == {
        "site_id": "s-1",
        "band": "B2",
        "band_provenance": "enriched",
        "band_confidence": 0.5,
    }


def test_converge_v1_feeds_its_tracked_confidences_to_the_same_labeller() -> None:
    """Lane L10-c2: v1 has no ``field_evidence``; the loop's tracked confidences
    are the labeller's input instead. v2 evidence, when present, still decides."""
    doc = _doc()
    assert "**Converge v1 and v2.**" in doc
    assert "The overall response `confidence` is never used per field" in doc
    pytest.importorskip("perplexity", reason="app.engines.handlers needs the provider runtime")
    from app.engines.handlers import _label_confidences

    v1 = _label_confidences({"fields": {"band": "B2"}}, {"band": 0.5})
    fields = sync_field_set.label({"band": "B2"}, ENRICHED, SCHEMA, v1)
    assert fields == {"band": "B2", "band_provenance": "enriched", "band_confidence": 0.5}
    v2 = _label_confidences(
        {"field_evidence": {"band": {"admitted": True, "confidence": 0.7}}}, {"band": 0.5}
    )
    assert v2 == {"band": 0.5}, "M-XCONF (L10-c3): v2 reads the captured score, not its evidence"
    assert _label_confidences({"fields": {"band": "B2"}}, None) == {}


def test_converge_v2_takes_the_same_consensus_score_source_as_v1() -> None:
    """Lane L10-c3, ruling M-XCONF: one source on v1 and v2. The v2 graph leg
    labels the captured consensus field score, never its ``field_evidence``
    confidence, and keeps a score only for a field whose evidence is admitted."""
    doc = _doc()
    assert "One source on both contracts (ruling M-XCONF" in doc
    assert "On v2 the graph leg does not read the `field_evidence` confidence" in doc
    pytest.importorskip("perplexity", reason="app.engines.handlers needs the provider runtime")
    from app.engines.handlers import _label_confidences

    evidence = {
        "band": {"admitted": True, "confidence": 0.7},
        "tier": {"admitted": True, "confidence": 0.9},
        "seen": {"admitted": False, "confidence": 0.9},
    }
    v2 = _label_confidences({"field_evidence": evidence}, {"band": 0.5, "seen": 0.4})
    assert v2 == {"band": 0.5}, "the consensus score, only where the evidence is admitted"
    assert _label_confidences({"field_evidence": evidence}, None) == {}, "no score, no companion"
    v1 = _label_confidences({"fields": {"band": "B2"}}, {"band": 0.5})
    assert v1 == v2, "v1 and v2 send the same value"
    fields = sync_field_set.label({"band": "B2"}, ENRICHED, SCHEMA, v2)
    assert fields == {"band": "B2", "band_provenance": "enriched", "band_confidence": 0.5}

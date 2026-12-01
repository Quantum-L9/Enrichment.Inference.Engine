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


def test_the_echo_guard_resends_a_changed_confidence() -> None:
    fields = sync_field_set.label({"band": "B2"}, ENRICHED, SCHEMA, {"band": 0.5})
    held = {"band": {"band": "B2", "band_provenance": "enriched"}}
    assert sync_field_set.apply_echo_guard(fields, ENRICHED, held) == fields
    held["band_confidence"] = {"band_confidence": 0.5}
    assert sync_field_set.apply_echo_guard(fields, ENRICHED, held) == {}

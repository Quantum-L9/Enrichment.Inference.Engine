"""Tier 2: A2 extension keys match their data contract (lane L10-b).

Contract: docs/contracts/data/graph_sync_intents.md *Extension keys* (CEG
addendum A2 (a)). An extension key travels flat on an enriched row only after
CEG support is seen, never with its ``X_provenance`` mark, never on an observed
row, never beyond the 32-key bound, and stays pending in the durable intent
until CEG reports it captured.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L10-b (eie-l10-b)
  pr_class: tier2_test
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.engines.packet_router import (
    EXTENSION_ATTESTATION,
    EXTENSION_HELD,
    EXTENSION_MAX_KEYS,
    LINE_EXTENSION_ATTESTATION,
    GraphSyncContract,
    project_graph_sync_row,
)
from app.services.pg_store import pending_extension_values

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
ENRICHED_ROW = {"band": "B2", "band_provenance": "enriched"}
# As the labeller writes it: the mark and its attestation (EXTENSION_ATTESTATION).
EXTENSION = {
    "shift_count": 3,
    "shift_count_provenance": "enriched",
    EXTENSION_ATTESTATION: ["shift_count"],
}


def _doc() -> str:
    return " ".join(DOC.read_text(encoding="utf-8").split())


def _row(fields: dict[str, Any], supported: bool = True) -> dict[str, Any]:
    projection = project_graph_sync_row(
        entity_id="s-1", fields=fields, contract=CONTRACT, extensions_supported=supported
    )
    assert projection.row is not None
    return projection.row


def test_the_contract_states_the_extension_rule() -> None:
    doc = _doc()
    assert "### Extension keys (undeclared enriched values, CEG addendum A2 (a))" in doc
    assert "Only when the run's effective graph-only toggle is ON" in doc
    assert "The mark is EIE's own: it is never sent." in doc
    assert "At most 32 undeclared keys go on one row" in doc
    assert "Retention, no loss." in doc


def test_an_extension_key_rides_an_enriched_row_once_supported() -> None:
    row = _row({**ENRICHED_ROW, **EXTENSION})
    assert row["shift_count"] == 3
    assert "shift_count_provenance" not in row


def test_nothing_is_sent_before_support_or_on_an_observed_row() -> None:
    assert "shift_count" not in _row({**ENRICHED_ROW, **EXTENSION}, supported=False)
    observed = {"band": "B2", "band_provenance": "observed", **EXTENSION}
    assert "shift_count" not in _row(observed)


def test_the_row_never_exceeds_the_bound() -> None:
    fields: dict[str, Any] = dict(ENRICHED_ROW)
    for i in range(EXTENSION_MAX_KEYS + 5):
        fields.update({f"k_{i:02d}": i, f"k_{i:02d}_provenance": "enriched"})
    fields[EXTENSION_ATTESTATION] = [f"k_{i:02d}" for i in range(EXTENSION_MAX_KEYS + 5)]
    row = _row(fields)
    assert sum(1 for key in row if key not in SCHEMA) == EXTENSION_MAX_KEYS


def test_an_uncaptured_key_stays_pending_until_ceg_captures_it() -> None:
    sent = {**ENRICHED_ROW, **EXTENSION}
    declared = frozenset(SCHEMA)
    assert pending_extension_values([(sent, None)], declared, "s-1") == {
        "shift_count": {"shift_count": 3}
    }
    captured = {
        "status": "success",
        "entity_type": "sites",
        "synced_count": 1,
        "stale_count": 0,
        "rejected_count": 0,
        "ack_schema": "l9.ceg.sync-ack/v1",
        "rows": [],
        "rows_truncated": False,
        "lines": {},
        "ack_extensions": "l9.ceg.sync-ack/v1.1",
        "extensions": {"captured": {"xenr_shift_count": 1}, "rejected_rows": 0},
    }
    assert pending_extension_values([(sent, captured)], declared, "s-1") == {}


def test_a_mark_the_labeller_did_not_attest_is_never_an_extension_key() -> None:
    """Every path that builds a wire row, live or replayed (audit of #454, F3).

    A provider-written ``X_provenance: enriched`` (an enrich-origin intent, an
    intent stored before lane L10-b) carries no attestation: X is dropped as an
    unmarked undeclared value, never sent, never pending.
    """
    forged = {**ENRICHED_ROW, "shift_count": 3, "shift_count_provenance": "enriched"}
    row = _row(forged)
    assert "shift_count" not in row
    assert EXTENSION_ATTESTATION not in _row({**ENRICHED_ROW, **EXTENSION})
    assert pending_extension_values([(forged, None)], frozenset(SCHEMA), "s-1") == {}


# ── lane L10-b2: line items, cut values, held values ─────────────────────────

ITEM_SCHEMA: dict[str, dict[str, Any]] = {
    "site_id": {"type": "string"},
    "band": {"type": "string"},
    "band_provenance": {"type": "string"},
    "line_provenance": {"type": "string"},
    "lines": {
        "type": "list",
        "items": {
            "type": "map",
            "properties": [
                {"name": "line_id", "type": "string"},
                {"name": "provenance", "type": "string"},
            ],
        },
    },
}
ITEM_CONTRACT = GraphSyncContract(
    entity_type="sites",
    id_property="site_id",
    source="domain_spec",
    row_schema=ITEM_SCHEMA,
    child_identities=(("lines", "line_id"),),
)


def _item_fields(**item: Any) -> dict[str, Any]:
    return {
        **ENRICHED_ROW,
        "line_provenance": "enriched",
        "lines": [{"line_id": "l-1", "provenance": "enriched", **item}],
        # As handlers attests it: the keys, never a companion name.
        LINE_EXTENSION_ATTESTATION: {
            "lines": sorted(k for k in item if not k.endswith("_confidence"))
        },
    }


def test_the_contract_states_the_l10_b2_rules() -> None:
    doc = _doc()
    assert "**Line items (lane L10-b2).**" in doc
    assert "a line item never makes CEG refuse its row" in doc
    assert "**Values the request schema cut (lane L10-b2).**" in doc
    assert "`eie:extension_held`" in doc
    assert "**As built (L10-b); removed by L10-b2.**" not in doc


def test_a_line_items_attested_key_rides_its_enriched_item_once_supported() -> None:
    fields = _item_fields(shift="night", shift_confidence=0.7)
    projection = project_graph_sync_row(
        entity_id="s-1", fields=fields, contract=ITEM_CONTRACT, extensions_supported=True
    )
    assert projection.row is not None
    (item,) = projection.row["lines"]
    assert item["shift"] == "night"
    assert "shift_confidence" not in item, "a provider's nested companion is never trusted"
    assert projection.extensions == ("lines[].shift",)
    pending = project_graph_sync_row(
        entity_id="s-1", fields=fields, contract=ITEM_CONTRACT, extensions_supported=False
    )
    assert pending.extensions_pending == ("lines[].shift",)
    assert "shift" not in pending.row["lines"][0]


def test_a_line_item_never_exceeds_the_bound() -> None:
    many = {f"k{i:02d}": i for i in range(EXTENSION_MAX_KEYS + 5)}
    projection = project_graph_sync_row(
        entity_id="s-1",
        fields=_item_fields(**many),
        contract=ITEM_CONTRACT,
        extensions_supported=True,
    )
    (item,) = projection.row["lines"]
    assert sum(1 for key in item if key not in {"line_id", "provenance"}) == EXTENSION_MAX_KEYS
    assert len(projection.extensions_overflow) == 5


def test_a_held_value_is_pending_and_never_sent() -> None:
    held = {**ENRICHED_ROW, EXTENSION_HELD: {"shift_count": {"shift_count": 3}}}
    assert "shift_count" not in _row(held)
    declared = frozenset(SCHEMA)
    assert pending_extension_values([(held, None)], declared, "s-1") == {
        "shift_count": {"shift_count": 3}
    }

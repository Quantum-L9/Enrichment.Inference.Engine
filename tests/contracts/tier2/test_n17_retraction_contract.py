"""Tier-2 contract pins for lane N17 (joint retraction v1, D15).

- The switch exists, defaults off and is documented (env-contract.yaml).
- Every N17 wire name is defined once, in app/engines/retraction_wire.py:
  no other module under app/ spells one, so CEG's names change in one place.
- The C-13 stamps of the two transport files N17 changes moved together.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from app.core.config import Settings
from app.engines import retraction_wire as wire

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[3]
WIRE_MODULE = REPO / "app/engines/retraction_wire.py"
NAMES = (
    wire.RETRACTS_KEY,
    wire.OP_RETRACT,
    wire.WITHDRAWN_FIELDS,
    wire.REFUSED_FIELD_NOT_GOVERNED,
    wire.REFUSED_REQUIRES_ENRICHED_ROW,
    wire.ACK_NOT_APPLICABLE_OBSERVED,
    wire.REASON_NOT_APPLICABLE_OBSERVED,
    wire.REASON_NOT_NEWER,
    # sorted: a frozenset's order depends on the hash seed (xdist collection).
    *sorted(wire.RETRACTION_REASONS),
)


def test_the_switch_defaults_off_and_is_documented() -> None:
    assert Settings.model_fields["l9_graph_retraction_enabled"].default is False
    contract = yaml.safe_load((REPO / "docs/contracts/config/env-contract.yaml").read_text())
    (entry,) = [v for v in contract["variables"] if v["name"] == "L9_GRAPH_RETRACTION_ENABLED"]
    assert entry["default"] is False and entry["type"] == "boolean"


#: The one storage spelling: `graph_retractions` names its column after the
#: member it stores (constraint and index arguments), not a wire read.
STORAGE = {"app/services/pg_store.py": {wire.RETRACTS_KEY}}


@pytest.mark.parametrize("name", NAMES)
def test_a_wire_name_is_spelled_only_in_the_wire_module(name: str) -> None:
    pattern = re.compile(rf"[\"']{re.escape(name)}[\"']")
    spelled = [
        rel
        for path in (REPO / "app").rglob("*.py")
        if path != WIRE_MODULE
        and name not in STORAGE.get(rel := str(path.relative_to(REPO)), set())
        and pattern.search(path.read_text(encoding="utf-8"))
    ]
    assert spelled == []


def test_the_c13_files_n17_changes_are_stamped_together() -> None:
    manifest = yaml.safe_load((REPO / "tools/l9_enrichment_manifest.yaml").read_text())
    stamps = {
        entry["path"]: entry["contract_version"]
        for entry in manifest["contracts"]["active_transport_runtime"]
    }
    assert stamps["app/engines/handlers.py"] == "1.1.0"
    assert stamps["app/engines/packet_router.py"] == "1.1.0"

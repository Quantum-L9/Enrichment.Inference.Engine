"""`capacity_tons_month` is US short tons per month in EIE, as in CEG and Odoo (ADR-013).

Operator decision 2026-12-19. EIE compares unit strings exactly and converts
nothing (`app/engines/observation_premises.py`), and it writes the admitted
value to CEG as it stands (`app/engines/packet_router.py`
`project_graph_sync_row`). So the unit the cartridge declares is the unit of
the graph property, and it must be the unit CEG's pack declares.

`tier-1-high-capacity` compares the same property, so its threshold is in the
same unit: 5000 short tons per year / 12.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
TENANT_DIR = ROOT / "domains" / "plasticos"
EIE_SPEC = TENANT_DIR / "spec.yaml"
CEG_SNAPSHOT = ROOT / "tests/fixtures/ceg/plasticos.spec.yaml"

CAPACITY_UNIT = "short_ton/month"
# The only CEG pack version allowed to stay silent: the revision pinned before
# CEG's ADR-113 declared the unit (pack 1.6.1). Once tests/contracts/ceg_revision.py
# moves past it, the snapshot must state the unit and it must equal EIE's.
CEG_VERSION_WITHOUT_UNIT = "1.6.0"

pytestmark = pytest.mark.unit


def _facility_property(spec: dict[str, Any], name: str) -> dict[str, Any]:
    node = next(n for n in spec["ontology"]["nodes"] if n["label"] == "Facility")
    return next(p for p in node["properties"] if p["name"] == name)


def _eie() -> dict[str, Any]:
    return yaml.safe_load(EIE_SPEC.read_text(encoding="utf-8"))


def test_cartridge_declares_short_tons_per_month() -> None:
    assert _facility_property(_eie(), "capacity_tons_month")["unit"] == CAPACITY_UNIT


def test_published_revision_carries_the_declared_unit() -> None:
    pointer = json.loads((TENANT_DIR / "current.json").read_text(encoding="utf-8"))
    revision = TENANT_DIR / "revisions" / pointer["sha256"]
    published = revision.joinpath("spec.yaml").read_bytes()
    assert hashlib.sha256(published).hexdigest() == pointer["sha256"]
    assert (
        _facility_property(yaml.safe_load(published), "capacity_tons_month")["unit"]
        == CAPACITY_UNIT
    )
    receipt = json.loads(revision.joinpath("receipt.json").read_text(encoding="utf-8"))
    assert receipt["version"] == _eie()["version"]


def test_tier_1_threshold_is_five_thousand_short_tons_a_year() -> None:
    rule = next(r for r in _eie()["inference_rules"] if r["rule_id"] == "tier-1-high-capacity")
    condition = next(c for c in rule["conditions"] if c["field"] == "capacity_tons_month")
    assert condition["operator"] == "GTE"
    assert condition["value"] == pytest.approx(5000 / 12, abs=0.005)


def test_ceg_snapshot_declares_the_same_unit_or_predates_the_decision() -> None:
    ceg = yaml.safe_load(CEG_SNAPSHOT.read_text(encoding="utf-8"))
    declared = _facility_property(ceg, "capacity_tons_month").get("unit")
    if declared is None:
        assert ceg["domain"]["version"] == CEG_VERSION_WITHOUT_UNIT, (
            "the pinned CEG pack no longer predates ADR-113; it must declare the unit of "
            "capacity_tons_month"
        )
    else:
        assert declared == CAPACITY_UNIT

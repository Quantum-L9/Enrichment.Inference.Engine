"""Lane N20 contract: joint conflict carrier v1 (D16 A) is off by default and bounded.

SPEC: docs/campaigns/eie-capability-realization-ii-12-03-26/lanes/N20_CONFLICT_MARKER.md
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from app.core.config import Settings
from app.engines import sync_field_set as fs

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[3]


def test_the_carrier_flag_is_declared_and_off_by_default() -> None:
    assert Settings.model_fields["l9_graph_conflict_marker_enabled"].default is False
    contract = yaml.safe_load(
        (ROOT / "docs/contracts/config/env-contract.yaml").read_text(encoding="utf-8")
    )
    entries = [
        e
        for section in contract.values()
        if isinstance(section, list)
        for e in section
        if isinstance(e, dict) and e.get("name") == "L9_GRAPH_CONFLICT_MARKER_ENABLED"
    ]
    assert len(entries) == 1
    assert (entries[0]["type"], entries[0]["default"]) == ("boolean", False)


def test_the_carrier_wire_names_and_bounds() -> None:
    assert (fs.state_property("f"), fs.conflict_property("f")) == ("f_state", "f_conflict")
    assert {"conflicting", "unknown"} == fs.MARKER_STATES
    assert (fs.CONFLICT_MIN_CANDIDATES, fs.CONFLICT_MAX_CANDIDATES) == (2, 8)
    assert fs.CONFLICT_MAX_VALUE_CHARS == 256
    assert set(fs._CANDIDATE_SOURCES.values()) == {"observation", "claim", "inference"}


@pytest.mark.parametrize(
    ("block", "valid"),
    [
        ({"candidates": [{"value": "a", "source": "claim", "confidence": 0.5}] * 2}, True),
        (
            {
                "candidates": [{"value": 1, "source": "inference", "confidence": 1.0}] * 8,
                "evidence_ref": "r",
            },
            True,
        ),
        ({"candidates": [{"value": "a", "source": "claim", "confidence": 0.5}]}, False),
        ({"candidates": [{"value": "a", "source": "claim", "confidence": 0.5}] * 9}, False),
        ({"candidates": [{"value": "a", "source": "vendor", "confidence": 0.5}] * 2}, False),
        ({"candidates": [{"value": "a", "source": "claim", "confidence": 1.5}] * 2}, False),
        ({"candidates": [{"value": "a" * 257, "source": "claim", "confidence": 0.5}] * 2}, False),
        ({"candidates": [{"value": "a", "source": "claim"}] * 2}, False),
        ({"candidates": [], "extra": 1}, False),
    ],
)
def test_the_wire_block_validator_matches_the_carrier(block: dict, valid: bool) -> None:
    assert fs.valid_conflict_block(block) is valid

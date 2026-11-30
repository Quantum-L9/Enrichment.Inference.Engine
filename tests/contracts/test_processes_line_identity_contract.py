"""PROCESSES line identity: the contract statement and the shaper agree.

``docs/contracts/data/graph-schema.yaml`` ``tenants.plasticos.relationships``
PROCESSES ``line_identity`` states the identity of a PlasticOS PROCESSES line.
These tests pin each statement against ``app.engines.polymer_capability``:

- ``line_id`` is the bare decimal string of ``plasticos.material.profile.id``;
- ``capability_id`` is not a line key and is never sent;
- a profile without a usable ``id`` is skipped, never keyed on a guess;
- when every profile of an Odoo profile list is skipped, ``processed_polymers``
  is omitted, never sent as ``[]``;
- an admitted ``[]`` is sent as ``[]``.

Campaign LAST-MILE-MATCHING-2026-11-30, slice L5, lane B.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 L5 (D1) CTO answer on PR 432
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from app.engines.polymer_capability import shape_graph_fields

pytestmark = pytest.mark.unit

GRAPH_SCHEMA = Path(__file__).resolve().parents[2] / "docs/contracts/data/graph-schema.yaml"


def _line_identity() -> str:
    schema = yaml.safe_load(GRAPH_SCHEMA.read_text(encoding="utf-8"))
    relationships = schema["tenants"]["plasticos"]["relationships"]
    processes = next(item for item in relationships if item["type"] == "PROCESSES")
    statement = processes["line_identity"]
    assert isinstance(statement, str)
    return " ".join(statement.split())


def _shape(polymers: Any) -> dict[str, Any]:
    return shape_graph_fields("plasticos", {"processed_polymers": polymers})


def test_contract_states_the_line_identity() -> None:
    statement = _line_identity()
    assert "bare decimal string of the Odoo plasticos.material.profile.id" in statement
    assert "capability_id (plasticos.capability) is not a line key and is never sent" in statement
    assert "A profile without a usable id is skipped" in statement
    assert "processed_polymers is omitted from the synced fields, never sent as []" in statement
    assert "an admitted [] is sent as []" in statement


@pytest.mark.parametrize(("profile_id", "line_id"), [(411, "411"), (" 0411 ", "411")])
def test_line_id_is_the_bare_decimal_profile_id(profile_id: object, line_id: str) -> None:
    shaped = _shape([{"id": profile_id, "polymer": "HDPE", "direction": "in"}])
    assert shaped["processed_polymers"] == [{"code": "HDPE", "line_id": line_id, "direction": "in"}]


def test_capability_id_is_not_a_line_key_and_is_never_sent() -> None:
    shaped = _shape([{"id": 7, "polymer": "HDPE", "capability_id": [17, "Shredder"]}])
    assert shaped["processed_polymers"] == [{"code": "HDPE", "line_id": "7"}]
    assert all("capability_id" not in line for line in shaped["processed_polymers"])


@pytest.mark.parametrize("profile_id", [None, False, True, "", "L-7", [7], {"id": 7}])
def test_profile_without_a_usable_id_is_skipped(profile_id: object) -> None:
    shaped = _shape(
        [{"id": profile_id, "polymer": "HDPE", "capability_id": 17}, {"id": 8, "polymer": "PP"}]
    )
    assert shaped["processed_polymers"] == [{"code": "PP", "line_id": "8"}]


def test_every_profile_skipped_omits_processed_polymers() -> None:
    shaped = shape_graph_fields(
        "plasticos",
        {
            "processed_polymers": [
                {"polymer": "HDPE", "capability_id": 17},
                {"id": False, "polymer": "PP"},
            ],
            "name": "Buyer",
        },
    )
    assert shaped == {"name": "Buyer"}


def test_admitted_empty_list_is_sent_as_empty_list() -> None:
    assert _shape([]) == {"processed_polymers": []}

"""Lane L10-b2: review findings on #489 at b6a85f2e (CodeRabbit).

* An item key CEG captured unchanged is not sent again, so it never takes a
  pending key's place under the 32-key bound (as an unchanged captured row
  value is not sent again).
* An item reference is never classified as an aggregate ``<field>[].<key>``
  name by a substring: an edge identity may itself contain ``[].``.

The helpers are the lane's own, from ``tests/unit/test_extension_completeness.py``.
"""

from __future__ import annotations

from typing import Any

from app.engines import handlers, packet_router
from tests.unit.test_extension_completeness import (
    LINE_EXTENSION_ATTESTATION,
    _captured_ack,
    _item_history,
    _project,
    _row_fields,
)

LINE_EXTENSION_SETTLED = "eie:line_extension_settled"
IDENTITIES = {"handled_items": "line_id"}
FULL = {f"k_{i:02d}": i for i in range(32)}


def _first() -> dict[str, Any]:
    return _row_fields(
        {"code": "PP", "line_id": "l-1", "provenance": "enriched", **FULL, "z_hint": "A"},
        attested=[*sorted(FULL), "z_hint"],
    )


def _with_settled(fields: dict[str, Any], history: Any) -> dict[str, Any]:
    line = fields[LINE_EXTENSION_ATTESTATION]
    settled = handlers._settled_item_refs(fields, IDENTITIES, history, line)
    return {**fields, LINE_EXTENSION_SETTLED: settled} if settled else dict(fields)


def test_the_record_name_is_the_routers():
    assert packet_router.LINE_EXTENSION_SETTLED == LINE_EXTENSION_SETTLED


def test_a_key_the_bound_withheld_is_sent_once_its_siblings_are_captured():
    first = _first()
    projection = _project(first)
    (item,) = projection.row["handled_items"]
    assert "z_hint" not in item, "the 33rd key is over the bound"
    ack = _captured_ack(*(f"handled_items[].{key}" for key in FULL))
    history = _item_history((first, ack))
    assert history.item_pending[("handled_items", "l-1")] == {"z_hint": "A"}
    assert history.item_captured[("handled_items", "l-1", "k_00")] == 0

    second = _with_settled(first, history)
    assert len(second[LINE_EXTENSION_SETTLED]) == 32
    projection = _project(second)
    (item,) = projection.row["handled_items"]
    assert item["z_hint"] == "A", "the budget the captured keys held is released"
    assert not set(FULL) & set(item), "a captured, unchanged key is not sent again"
    assert projection.extensions_by_item == ("handled_items[l-1].z_hint",)
    assert LINE_EXTENSION_SETTLED not in projection.row

    history = _item_history((first, ack), (second, _captured_ack("handled_items[].z_hint")))
    assert history.item_pending == {}, "nothing stays pending"
    assert ("handled_items", "l-1", "k_31") in history.item_captured, "captures stand"
    assert history.item_captured[("handled_items", "l-1", "z_hint")] == "A"


def test_a_changed_value_of_a_captured_key_is_sent_again():
    first = _first()
    history = _item_history((first, _captured_ack(*(f"handled_items[].{k}" for k in FULL))))
    changed = _row_fields(
        {"code": "PP", "line_id": "l-1", "provenance": "enriched", **FULL, "k_00": 99},
        attested=sorted(FULL),
    )
    second = _with_settled(changed, history)
    assert "handled_items[l-1].k_00" not in second[LINE_EXTENSION_SETTLED]
    (item,) = _project(second).row["handled_items"]
    assert item["k_00"] == 99 and "k_01" not in item


def test_an_identity_containing_the_aggregate_delimiter_is_still_captured():
    fields = _row_fields(
        {"code": "PP", "line_id": "a[].b", "provenance": "enriched", "grade_hint": "A"},
        attested=["grade_hint"],
    )
    assert _project(fields).extensions_by_item == ("handled_items[a[].b].grade_hint",)
    history = _item_history((fields, _captured_ack("handled_items[].grade_hint")))
    assert ("handled_items", "a[].b", "grade_hint") in history.item_captured
    assert history.item_pending == {}, "captured, never left pending"


def test_a_type_only_change_of_a_captured_key_is_sent_again():
    """CodeRabbit (321d8999): True is not 1 and 1 is not 1.0 on the wire."""
    first = _row_fields(
        {"code": "PP", "line_id": "l-1", "provenance": "enriched", "a": 1, "b": 1, "c": 2},
        attested=["a", "b", "c"],
    )
    history = _item_history(
        (first, _captured_ack("handled_items[].a", "handled_items[].b", "handled_items[].c"))
    )
    changed = _row_fields(
        {"code": "PP", "line_id": "l-1", "provenance": "enriched", "a": True, "b": 1.0, "c": 2},
        attested=["a", "b", "c"],
    )
    second = _with_settled(changed, history)
    assert second[LINE_EXTENSION_SETTLED] == ["handled_items[l-1].c"]
    (item,) = _project(second).row["handled_items"]
    assert item["a"] is True and type(item["b"]) is float and "c" not in item

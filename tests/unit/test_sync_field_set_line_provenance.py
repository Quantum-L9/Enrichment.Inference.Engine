"""Row property ``line_provenance``: the provenance of a row's line items.

FROZEN two-writer contract v1 (campaign LAST-MILE-MATCHING-2026-11-30, operator
decision D1): a row that declares ``line_provenance`` carries it on every row
EIE sends, always ``enriched``, and every item ``provenance`` of that row equals
it. Undeclared, the field set is byte-identical to before.

Contract: docs/contracts/data/graph_sync_intents.md *Field set and provenance*;
convention: docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md *Sync provenance*. Shapes
are synthetic; no field name, node label or cartridge is special-cased (G6).
"""

from __future__ import annotations

from typing import Any

import pytest

from app.engines import sync_field_set as fs

pytestmark = pytest.mark.unit

LINES = [{"ref": "L-1"}, {"ref": "L-2"}]

BASE: dict[str, Any] = {
    "rec_id": {"name": "rec_id", "type": "string"},
    # Full mode with item provenance, observed fallback on by default.
    "lines": {
        "name": "lines",
        "type": "list",
        "items": {
            "type": "map",
            "properties": [
                {"name": "ref", "type": "string"},
                {"name": "provenance", "type": "enum"},
            ],
        },
    },
    # Full mode with item provenance on a single map.
    "head": {
        "name": "head",
        "type": "map",
        "properties": [
            {"name": "ref", "type": "string"},
            {"name": "provenance", "type": "enum"},
        ],
    },
    # Full-mode scalar with a companion provenance property.
    "grade": {"name": "grade", "type": "string"},
    "grade_provenance": {"name": "grade_provenance", "type": "enum"},
    # Legacy: no provenance declared.
    "unit": {"name": "unit", "type": "string"},
}

DECLARED: dict[str, Any] = {
    **BASE,
    "line_provenance": {
        "name": "line_provenance",
        "type": "enum",
        "values": ["observed", "enriched"],
    },
}


def _fields(
    schema: dict[str, Any],
    *,
    admitted: dict[str, Any],
    observed: dict[str, Any] | None = None,
    settled: dict[str, dict[str, Any]] | None = None,
) -> tuple[fs.Selection, dict[str, Any]]:
    selection = fs.select(
        admitted=admitted,
        observed=observed or {},
        graph_origin=(),
        row_schema=schema,
        id_property="rec_id",
    )
    fields = fs.label(selection.values, selection.provenance, schema)
    if settled is not None:
        fields = fs.apply_echo_guard(fields, selection.provenance, settled)
    return selection, fields


def test_declared_row_carries_line_provenance_enriched() -> None:
    _, fields = _fields(DECLARED, admitted={"lines": LINES, "unit": "kg"})
    assert fields[fs.LINE_PROVENANCE] == fs.ENRICHED
    assert all(item["provenance"] == fields[fs.LINE_PROVENANCE] for item in fields["lines"])


def test_declared_row_without_any_list_field_still_carries_it() -> None:
    _, fields = _fields(DECLARED, admitted={"unit": "kg"})
    assert fields == {"unit": "kg", fs.LINE_PROVENANCE: fs.ENRICHED}


def test_declared_row_with_only_an_observed_scalar_carries_it() -> None:
    # Scalar companions are not changed by this lane: an observed scalar stays
    # observed, and the row still declares its lines enriched.
    _, fields = _fields(DECLARED, admitted={}, observed={"grade": "A"})
    assert fields["grade_provenance"] == fs.OBSERVED
    assert fields[fs.LINE_PROVENANCE] == fs.ENRICHED


def test_declared_empty_row_stays_empty() -> None:
    # Row metadata alone is not a row: a field set with no values sends nothing.
    _, fields = _fields(DECLARED, admitted={}, observed={"lines": LINES})
    assert fields == {}


def test_declared_observed_list_item_is_never_emitted() -> None:
    selection, fields = _fields(
        DECLARED, admitted={"unit": "kg"}, observed={"lines": LINES, "head": {"ref": "H"}}
    )
    assert "lines" not in selection.values and "head" not in selection.values
    assert "lines" not in fields and "head" not in fields
    assert fs.OBSERVED not in selection.provenance.values()


def test_declared_item_provenance_is_always_enriched() -> None:
    selection, fields = _fields(
        DECLARED,
        admitted={"lines": LINES, "head": {"ref": "H"}},
        observed={"lines": [{"ref": "X"}], "head": {"ref": "Y"}},
    )
    assert selection.provenance["lines"] == fs.ENRICHED
    assert selection.provenance["head"] == fs.ENRICHED
    assert [item["provenance"] for item in fields["lines"]] == [fs.ENRICHED, fs.ENRICHED]
    assert fields["head"]["provenance"] == fs.ENRICHED
    assert fields[fs.LINE_PROVENANCE] == fs.ENRICHED


def test_line_provenance_is_never_selected_as_a_value_field() -> None:
    selection, fields = _fields(
        DECLARED,
        admitted={"unit": "kg", fs.LINE_PROVENANCE: fs.OBSERVED},
        observed={fs.LINE_PROVENANCE: fs.OBSERVED},
    )
    assert fs.LINE_PROVENANCE not in selection.values
    assert fs.LINE_PROVENANCE not in selection.provenance
    assert fields[fs.LINE_PROVENANCE] == fs.ENRICHED


def test_label_overrides_a_shaped_value_of_that_name() -> None:
    fields = fs.label({"unit": "kg", fs.LINE_PROVENANCE: fs.OBSERVED}, {}, DECLARED)
    assert fields[fs.LINE_PROVENANCE] == fs.ENRICHED


def test_echo_guard_keeps_line_provenance_when_suppressing_a_list() -> None:
    settled = {"lines": {"lines": [{**item, "provenance": fs.ENRICHED} for item in LINES]}}
    _, fields = _fields(DECLARED, admitted={"lines": LINES, "unit": "kg"}, settled=settled)
    assert "lines" not in fields
    assert fields == {"unit": "kg", fs.LINE_PROVENANCE: fs.ENRICHED}


def test_echo_guard_keeps_line_provenance_when_suppressing_a_scalar() -> None:
    # L10-c4 (M-L10C4-C): the recorded companion state (none sent) rides in the entry.
    settled = {"grade": {"grade": "A", "grade_provenance": fs.ENRICHED, "grade_confidence": None}}
    _, fields = _fields(DECLARED, admitted={"grade": "A", "lines": LINES}, settled=settled)
    assert "grade" not in fields and "grade_provenance" not in fields
    assert fields[fs.LINE_PROVENANCE] == fs.ENRICHED
    assert "lines" in fields


def test_echo_guard_suppressing_every_value_sends_no_row() -> None:
    settled = {"lines": {"lines": [{**item, "provenance": fs.ENRICHED} for item in LINES]}}
    _, fields = _fields(DECLARED, admitted={"lines": LINES}, settled=settled)
    assert fields == {}


@pytest.mark.parametrize(
    ("admitted", "observed"),
    [
        ({"lines": LINES, "unit": "kg"}, {}),
        ({"unit": "kg"}, {"lines": LINES, "head": {"ref": "H"}, "grade": "B"}),
        ({}, {"lines": LINES}),
        ({"unit": "kg", "line_provenance": "observed"}, {}),
    ],
)
def test_undeclared_is_unchanged(admitted: dict[str, Any], observed: dict[str, Any]) -> None:
    selection, fields = _fields(BASE, admitted=admitted, observed=observed)
    assert not fs.declares_line_provenance(BASE)
    # Undeclared: observed items still fall back, and nothing is stamped.
    expected = dict(selection.values)
    for name, source in selection.provenance.items():
        if name in ("lines", "head"):
            value = expected[name]
            expected[name] = (
                [{**i, "provenance": source} for i in value]
                if isinstance(value, list)
                else {**value, "provenance": source}
            )
        else:
            expected[f"{name}_provenance"] = source
    assert fields == expected
    if "lines" in observed and "lines" not in admitted:
        assert selection.provenance["lines"] == fs.OBSERVED


def test_undeclared_legacy_value_of_that_name_still_syncs() -> None:
    # Undeclared, a legacy field of that name is an ordinary admitted value.
    selection, fields = _fields(BASE, admitted={"unit": "kg", "line_provenance": "x"})
    assert selection.values["line_provenance"] == "x"
    assert fields["line_provenance"] == "x"


def test_no_row_schema_is_unchanged() -> None:
    selection = fs.select(admitted={"a": 1}, observed={}, graph_origin=(), row_schema=None)
    assert fs.label(selection.values, selection.provenance, None) == {"a": 1}
    assert not fs.declares_line_provenance(None)


def test_scalar_whose_companion_is_line_provenance_stays_legacy() -> None:
    # A declared scalar ``line`` would take ``line_provenance`` as companion;
    # the row metadata wins, so ``line`` syncs legacy (admitted only, unlabelled)
    # and an observed ``line`` is never sent nor relabelled enriched.
    schema = {**DECLARED, "line": {"name": "line", "type": "string"}}
    assert not fs.full_mode("line", schema)
    selection, fields = _fields(schema, admitted={"unit": "kg"}, observed={"line": "obs"})
    assert "line" not in fields
    assert fields == {"unit": "kg", fs.LINE_PROVENANCE: fs.ENRICHED}
    selection, fields = _fields(schema, admitted={"line": "adm", "unit": "kg"})
    assert "line" not in selection.provenance
    assert fields == {"line": "adm", "unit": "kg", fs.LINE_PROVENANCE: fs.ENRICHED}


def test_echo_guard_never_drops_line_provenance_with_a_value_left() -> None:
    schema = {**DECLARED, "line": {"name": "line", "type": "string"}}
    # L10-c4 (M-L10C4-C): the recorded companion state (none sent) rides in the entry.
    settled = {"grade": {"grade": "A", "grade_provenance": fs.ENRICHED, "grade_confidence": None}}
    _, fields = _fields(schema, admitted={"grade": "A", "line": "adm"}, settled=settled)
    assert fields == {"line": "adm", fs.LINE_PROVENANCE: fs.ENRICHED}


ITEM_LINE: dict[str, Any] = {
    "name": "line",
    "type": "map",
    "properties": [
        {"name": "ref", "type": "string"},
        {"name": "provenance", "type": "enum"},
    ],
}


def test_echo_guard_keeps_stamp_when_suppressing_an_item_field_named_line() -> None:
    # An item-provenance field ``line`` has no row companion: the settled
    # history may still pair it with ``line_provenance``, which is ignored, and
    # the stamp stays on a row that still carries a value.
    schema = {**DECLARED, "line": ITEM_LINE}
    assert fs.full_mode("line", schema)
    settled = {
        "line": {
            "line": {"ref": "H", "provenance": fs.ENRICHED},
            fs.LINE_PROVENANCE: fs.ENRICHED,
        }
    }
    _, fields = _fields(schema, admitted={"line": {"ref": "H"}, "unit": "kg"}, settled=settled)
    assert "line" not in fields
    assert fields == {"unit": "kg", fs.LINE_PROVENANCE: fs.ENRICHED}


def test_echo_guard_suppresses_item_field_named_line_settled_without_stamp() -> None:
    schema = {**DECLARED, "line": ITEM_LINE}
    settled = {"line": {"line": {"ref": "H", "provenance": fs.ENRICHED}}}
    _, fields = _fields(schema, admitted={"line": {"ref": "H"}}, settled=settled)
    assert fields == {}


def test_row_with_only_undeclared_keys_is_not_stamped() -> None:
    # Undeclared keys never reach the wire, so a declared row drops them and a
    # row left with none is empty, not a metadata-only row.
    _, fields = _fields(DECLARED, admitted={"not_declared": 1})
    assert fields == {}
    # Transport metadata alone is not a value: a row with only ``sync_version``
    # is not stamped.
    versioned = {**DECLARED, fs.SYNC_VERSION: {"name": fs.SYNC_VERSION, "type": "integer"}}
    assert fs.label({fs.SYNC_VERSION: 3}, {}, versioned) == {fs.SYNC_VERSION: 3}


def test_echo_guard_returns_an_unsuppressed_row_unchanged() -> None:
    # Nothing suppressed: the guard never empties a row, so an undeclared legacy
    # value of that name passes through exactly as before.
    row = {fs.LINE_PROVENANCE: fs.ENRICHED}
    assert fs.apply_echo_guard(row, {"grade": fs.OBSERVED}, {}) == row
    assert fs.apply_echo_guard(row, {}, {}) == row


def test_residual_undeclared_legacy_value_alone_after_suppression_is_dropped() -> None:
    # Accepted residual (coordinator decision on #434): the echo guard has no
    # schema, so with ``line_provenance`` undeclared a legacy value of that name
    # equal to ``enriched``, left alone after every full-mode field was
    # suppressed, is dropped with the row. No shipped spec reaches this:
    # ``line_provenance`` exists only where a spec declares it as row metadata.
    # Closing it would widen into handlers.py (C-13 lockstep). Pinned so a
    # change to this behaviour is deliberate.
    # L10-c4 (M-L10C4-C): the recorded companion state (none sent) rides in the entry.
    settled = {"grade": {"grade": "A", "grade_provenance": fs.ENRICHED, "grade_confidence": None}}
    _, fields = _fields(
        BASE, admitted={"grade": "A", fs.LINE_PROVENANCE: fs.ENRICHED}, settled=settled
    )
    assert fields == {}


def test_undeclared_key_left_after_suppression_sends_no_row() -> None:
    # The undeclared key would be dropped at wire projection, leaving only the
    # stamp: the guard must see the projected row and send nothing.
    # L10-c4 (M-L10C4-C): the recorded companion state (none sent) rides in the entry.
    settled = {"grade": {"grade": "A", "grade_provenance": fs.ENRICHED, "grade_confidence": None}}
    _, fields = _fields(DECLARED, admitted={"grade": "A", "not_declared": 1}, settled=settled)
    assert fields == {}


def test_undeclared_keys_are_dropped_only_when_line_provenance_is_declared() -> None:
    _, fields = _fields(DECLARED, admitted={"unit": "kg", "not_declared": 1})
    assert fields == {"unit": "kg", fs.LINE_PROVENANCE: fs.ENRICHED}
    _, fields = _fields(BASE, admitted={"unit": "kg", "not_declared": 1})
    assert fields == {"unit": "kg", "not_declared": 1}

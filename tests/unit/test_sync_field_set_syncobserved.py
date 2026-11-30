"""``syncobserved: false``: a full-mode field EIE never re-emits from observation.

Operator decision D1 (campaign LAST-MILE-MATCHING-2026-11-30): the consumer and
EIE both write some fields to CEG, so for a field the consumer writes itself EIE
sends only an admitted value, never the consumer's own observation back.

Contract: docs/contracts/data/graph_sync_intents.md *Field set and provenance*;
convention: docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md *Sync provenance*. Shapes
are synthetic; no field name, node label or cartridge is special-cased.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.engines import sync_field_set as fs
from app.engines.domain_spec_compatibility import _shape_defects
from app.engines.spec_types import shape, validate_declaration

pytestmark = pytest.mark.unit

LINES = [{"ref": "L-1"}]

SCHEMA: dict[str, Any] = {
    "rec_id": {"name": "rec_id", "type": "string"},
    # Full mode, opted out: a childsync list<map> with item provenance.
    "lines": {
        "name": "lines",
        "type": "list",
        "syncobserved": False,
        "items": {
            "type": "map",
            "properties": [
                {"name": "ref", "type": "string"},
                {"name": "provenance", "type": "enum"},
            ],
        },
    },
    # Full mode, opted out: a row scalar with its companion provenance property.
    "score": {"name": "score", "type": "float", "syncobserved": False},
    "score_provenance": {"name": "score_provenance", "type": "enum"},
    # Full mode, not opted out (explicit true and absent behave the same).
    "grade": {"name": "grade", "type": "string", "syncobserved": True},
    "grade_provenance": {"name": "grade_provenance", "type": "enum"},
    "band": {"name": "band", "type": "string"},
    "band_provenance": {"name": "band_provenance", "type": "enum"},
    # Legacy: no provenance declared.
    "unit": {"name": "unit", "type": "string"},
}


def _select(**kwargs: Any) -> fs.Selection:
    kwargs.setdefault("graph_origin", ())
    kwargs.setdefault("observed", {})
    return fs.select(row_schema=SCHEMA, id_property="rec_id", **kwargs)


def test_opted_out_field_with_only_an_observation_is_not_sent() -> None:
    selection = _select(admitted={}, observed={"lines": LINES, "score": 0.5})
    assert "lines" not in selection.values and "score" not in selection.values
    assert "lines" not in selection.provenance and "score" not in selection.provenance
    assert selection.rejected == ()
    labelled = fs.label(selection.values, selection.provenance, SCHEMA)
    assert not {"lines", "score", "score_provenance"} & labelled.keys()


def test_opted_out_field_admitted_is_sent_enriched() -> None:
    selection = _select(admitted={"lines": LINES, "score": 0.9}, observed={"score": 0.5})
    assert selection.values["lines"] == LINES and selection.values["score"] == 0.9
    assert selection.provenance["lines"] == fs.ENRICHED
    assert selection.provenance["score"] == fs.ENRICHED
    labelled = fs.label(selection.values, selection.provenance, SCHEMA)
    assert labelled["lines"] == [{"ref": "L-1", "provenance": "enriched"}]
    assert labelled["score_provenance"] == "enriched"


def test_opted_out_graph_origin_value_is_not_sent() -> None:
    selection = _select(
        admitted={"lines": LINES, "score": 0.9},
        observed={"lines": LINES, "score": 0.5},
        graph_origin=("lines", "score"),
    )
    assert "lines" not in selection.values and "score" not in selection.values
    assert "lines" not in selection.provenance and "score" not in selection.provenance


def test_opted_out_conflict_and_malformed_observation_send_nothing() -> None:
    selection = _select(admitted={}, observed={"score": "not-a-float"}, conflicting=("lines",))
    assert "score" not in selection.values and "lines" not in selection.values
    # Opted out before the observation is inspected: nothing to reject.
    assert selection.rejected == ()


def test_non_opted_full_mode_field_keeps_the_observed_fallback() -> None:
    selection = _select(admitted={}, observed={"grade": "A", "band": "B"})
    assert selection.values == {"grade": "A", "band": "B"}
    assert selection.provenance == {"grade": fs.OBSERVED, "band": fs.OBSERVED}


def test_legacy_field_is_byte_identical() -> None:
    admitted = {"unit": "kg"}
    selection = _select(admitted=admitted, observed={"unit": "lb", "lines": LINES})
    assert selection.values == admitted and selection.provenance == {}


def test_without_a_row_schema_the_selection_is_admitted_exactly() -> None:
    admitted = {"lines": LINES, "score": 0.9, "unit": "kg"}
    selection = fs.select(
        admitted=admitted, observed={"score": 0.5}, graph_origin=(), row_schema=None
    )
    assert selection == fs.Selection(values=admitted)


def test_only_absent_or_literal_true_keeps_the_observed_fallback() -> None:
    assert fs.syncs_observed({"type": "string"}) is True
    assert fs.syncs_observed({"type": "string", "syncobserved": True}) is True
    assert fs.syncs_observed({"type": "string", "syncobserved": False}) is False


@pytest.mark.parametrize("malformed", ["false", "true", 0, 1, None, []])
def test_a_malformed_syncobserved_fails_closed(malformed: Any) -> None:
    """A mistyped opt-out never re-emits the consumer's observation (D1)."""
    schema = {**SCHEMA, "grade": {"name": "grade", "type": "string", "syncobserved": malformed}}
    selection = fs.select(
        admitted={},
        observed={"grade": "A"},
        graph_origin=(),
        row_schema=schema,
        id_property="rec_id",
    )
    assert "grade" not in selection.values and "grade" not in selection.provenance


def test_the_key_is_accepted_by_the_typed_syntax_and_not_part_of_the_shape() -> None:
    for name in ("lines", "score"):
        validate_declaration(SCHEMA[name], name)
        bare = {k: v for k, v in SCHEMA[name].items() if k != fs.SYNC_OBSERVED}
        assert shape(SCHEMA[name]) == shape(bare)
        assert _shape_defects(name, shape(SCHEMA[name]), shape(bare)) == []

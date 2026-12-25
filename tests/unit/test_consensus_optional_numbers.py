# --- L9_META ---
# l9_schema: 1
# origin: engine-specific
# engine: enrichment
# layer: [test]
# tags: [consensus, lists, optional-numbers]
# owner: engine-team
# status: active
# --- /L9_META ---
"""Agreement on a list of elements that carry optional numbers.

The names here are neutral: the engine learns which properties are optional
numbers from the declaration, never from a field name.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.engines.spec_types import optional_numbers, without_unusable_numbers
from app.services.consensus_engine import synthesize

pytestmark = pytest.mark.unit

DECLARED = {
    "type": "list",
    "items": {
        "type": "map",
        "properties": [
            {"name": "part", "type": "string", "required": True},
            {"name": "side", "type": "string"},
            {"name": "count", "type": "int", "required": True},
            {"name": "low", "type": "float"},
            {"name": "high", "type": "float"},
        ],
    },
}
NUMBERS = {"parts": optional_numbers(DECLARED)}


def _run(*values: Any, threshold: float = 0.6) -> dict[str, Any]:
    replies = [{"confidence": 0.9, "parts": value} for value in values]
    return synthesize(replies, threshold, total_attempted=len(replies), optional_numbers=NUMBERS)


def test_only_optional_numbers_qualify_an_element() -> None:
    assert NUMBERS["parts"] == {"low", "high"}
    assert optional_numbers("list") == optional_numbers({"type": "list"}) == frozenset()


def test_each_number_is_voted_on_by_itself() -> None:
    got = _run(
        [{"part": "a", "low": 1.0, "high": 5.0}],
        [{"part": "a", "low": 1, "high": 6.0}],
        [{"part": "a", "low": 1.0, "high": 7.0}],
    )
    assert got["fields"]["parts"] == [{"part": "a", "low": 1.0}]
    assert got["per_field_confidence"]["parts"] == 0.9
    assert got["disputed_properties"] == {
        "parts": [{"element": {"part": "a"}, "property": "high", "values": [5.0, 6.0, 7.0]}]
    }


def test_a_majority_settles_a_number() -> None:
    got = _run(*[[{"part": "a", "high": h}] for h in (5.0, 5.0, 6.0)])
    assert got["fields"]["parts"] == [{"part": "a", "high": 5.0}]
    assert "disputed_properties" not in got


def test_a_tie_settles_nothing() -> None:
    got = _run([{"part": "a", "high": 5.0}], [{"part": "a", "high": 6.0}], threshold=0.5)
    assert got["fields"]["parts"] == [{"part": "a"}]
    assert got["disputed_properties"]["parts"][0]["values"] == [5.0, 6.0]


def test_a_reply_outvoted_on_the_elements_has_no_say_in_their_numbers() -> None:
    got = _run(
        [{"part": "a", "high": 5.0}], [{"part": "a", "high": 5.0}], [{"part": "b", "high": 1}]
    )
    assert got["fields"]["parts"] == [{"part": "a", "high": 5.0}]
    assert "disputed_properties" not in got
    # Dissent about the elements lowers the score exactly as before.
    assert got["per_field_confidence"]["parts"] == 0.5


def test_a_required_number_is_part_of_the_element() -> None:
    assert _run(*[[{"part": "a", "count": n}] for n in (1, 2, 3)])["fields"] == {}


def test_alternative_ranges_of_one_element_are_never_mixed() -> None:
    two = [{"part": "a", "low": 1.0, "high": 2.0}, {"part": "a", "low": 8.0, "high": 9.0}]
    assert _run(two, two, two)["fields"]["parts"] == two
    got = _run(two, two, [{"part": "a", "low": 1.0, "high": 9.0}])
    assert got["fields"]["parts"] == two
    got = _run(two, [{"part": "a", "low": 1.0}], [{"part": "a", "high": 3.0}])
    assert got["fields"]["parts"] == [{"part": "a"}]
    assert {d["property"] for d in got["disputed_properties"]["parts"]} == {"low", "high"}


def test_a_list_without_optional_numbers_is_judged_whole() -> None:
    replies = [{"confidence": 0.9, "parts": [{"part": "a", "high": h}]} for h in (1, 2, 3)]
    assert synthesize(replies, 0.6, total_attempted=3)["fields"] == {}


def test_an_unusable_optional_number_leaves_its_element() -> None:
    value = [{"part": "a", "count": 1, "low": "1 kg", "high": 2.0, "note": "kept"}, "text"]
    assert without_unusable_numbers(value, DECLARED) == [
        {"part": "a", "count": 1, "high": 2.0, "note": "kept"},
        "text",
    ]
    assert without_unusable_numbers("text", DECLARED) == "text"

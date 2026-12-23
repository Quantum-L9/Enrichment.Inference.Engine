"""A placeholder is the absence of an answer; a real value that contains one is kept."""

from __future__ import annotations

from typing import Any

import pytest

from app.services.validation_engine import validate_response
from app.utils.safe_convert import is_placeholder

pytestmark = pytest.mark.unit

_ENUM = {"type": "enum", "values": ["mixed", "virgin", "unknown"]}


def _field(value: Any, declared: Any) -> dict[str, Any]:
    out = validate_response({"confidence": 0.9, "fields": {"f": value}}, {"f": declared})
    return {k: v for k, v in out.items() if k != "confidence"}


@pytest.mark.parametrize(
    "text",
    ["N/A", "n/a", "N.A.", "NA", "Unknown", " unknown. ", "NONE", "null", "Not available"]
    + [
        "not  applicable",
        "Not publicly available",
        "-",
        "--",
        "\u2014",
        "?",
        "...",
        "(unknown)",
        "",
    ],
)
def test_text_that_states_nothing_is_empty(text: str) -> None:
    assert is_placeholder(text)
    assert _field(text, "string") == _field(text, "boolean") == {}
    assert validate_response({"fields": {"f": text}}) == {"confidence": 0.0}


@pytest.mark.parametrize(
    "text",
    [
        "Unknown Road 5",
        "None Such Plastics",
        "Nana Recycling",
        "N/A Industries",
        "Not Available Ltd",
    ]
    + ["No", "0", "A-", "Nonesuch", "available"],
)
def test_a_real_value_that_contains_such_words_is_kept(text: str) -> None:
    assert not is_placeholder(text)
    assert _field(text, "string") == {"f": text}


@pytest.mark.parametrize("value", [0, 0.0, False, None, []])
def test_only_text_is_a_placeholder(value: Any) -> None:
    assert not is_placeholder(value)


def test_zero_and_false_stay_answers() -> None:
    assert _field(0, "float") == {"f": 0.0}
    assert _field(False, "boolean") == {"f": False}


def test_a_declared_enum_member_is_a_value() -> None:
    assert _field("unknown", _ENUM) == {"f": "unknown"}
    assert _field("N/A", _ENUM) == {}
    listed = {"type": "list", "items": _ENUM}
    assert _field(["mixed", "unknown", "N/A"], listed) == {"f": ["mixed", "unknown"]}
    assert _field("mixed, unknown, N/A", listed) == {"f": ["mixed", "unknown"]}


def test_a_list_drops_the_members_that_state_nothing() -> None:
    for declared in ("list", {"type": "list", "items": {"type": "string"}}):
        assert _field(["ISO 9001", "N/A", "none"], declared) == {"f": ["ISO 9001"]}
        assert _field("N/A", declared) == {"f": []}
    assert validate_response({"fields": {"f": ["ISO 9001", "N/A"]}})["f"] == ["ISO 9001"]


def test_a_line_that_states_no_required_value_refuses_the_list() -> None:
    prop = [
        {"name": "code", "type": "string", "required": True},
        {"name": "form", "type": "string"},
    ]
    lines = {"type": "list", "items": {"type": "map", "properties": prop}}
    assert _field([{"code": "HDPE", "form": "N/A"}], lines) == {"f": [{"code": "HDPE"}]}
    assert _field([{"code": "HDPE"}, {"code": "unknown"}], lines) == {}

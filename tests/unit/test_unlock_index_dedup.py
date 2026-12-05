"""build_unlock_index lists each rule once per field (regression).

Before this fix the guard compared a field name with a list of rule ids, so it
never de-duplicated: a rule with two conditions on one field (a range, for
example) was listed twice for that field and weighed double in the planner's
missing-field ranking (`rank_fields_by_unlock`, `score_unlock_potential`).
"""

from __future__ import annotations

from typing import Any

import pytest

from app.engines.inference.rule_loader import build_unlock_index, parse_rules

pytestmark = pytest.mark.unit


def _rule(rule_id: str, conditions: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "rule_id": rule_id,
        "conditions": conditions,
        "outputs": [
            {"field": f"{rule_id}_out", "value_expr": "y", "derivation_type": "classification"}
        ],
        "confidence": 0.9,
        "rule_or_model_version": "t-1",
    }


def test_two_literal_conditions_on_one_field_give_one_entry() -> None:
    ranged = _rule(
        "r1",
        [
            {"field": "a", "operator": "GT", "value": 3},
            {"field": "a", "operator": "LT", "value": 7},
        ],
    )
    assert build_unlock_index(parse_rules([ranged], strict=True)) == {"a": ["r1"]}


def test_each_field_lists_each_rule_that_reads_it() -> None:
    registry = parse_rules(
        [
            _rule(
                "r1",
                [
                    {"field": "a", "operator": "GT", "value": 3},
                    {"field": "b", "operator": "ISTRUE"},
                ],
            ),
            _rule("r2", [{"field": "a", "operator": "LT", "value": 9}]),
        ],
        strict=True,
    )
    assert build_unlock_index(registry) == {"a": ["r1", "r2"], "b": ["r1"]}

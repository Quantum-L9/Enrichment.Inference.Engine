"""E5b: rule conditions that compare two fields (`value_from`), behind L9_RULE_FIELD_REFERENCES_ENABLED.

Proposed, not yet a contract. Literal operands (`value`) and field-reference
operands (`value_from`) are distinct. A reference names another declared field of
the same node, with the same scalar type and unit. Only EQUALS, GT, LT, GTE and
LTE take one. Both operands must be present, or the condition does not hold and
the result stays unknown. Both operands count as triggers, in unlock targeting,
in provenance and in the confidence bound. A rule set without `value_from` is
unchanged. All field names here are synthetic; no domain is named.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.engines.convergence.confidence_tracker import ConfidenceTracker
from app.engines.convergence_controller import (
    ConvergenceState,
    PassResult,
    _inference_pass,
)
from app.engines.domain_spec_schema import validate_spec
from app.engines.inference.rule_engine import infer, reference_holds
from app.engines.inference.rule_loader import (
    RuleCondition,
    RuleDefinition,
    build_unlock_index,
    parse_rules,
)
from app.engines.inference_bridge_adapter import InferenceBridge, _condition_unlock_values

pytestmark = pytest.mark.unit


def _rule(operator: str = "EQUALS", **extra: Any) -> dict[str, Any]:
    return {
        "rule_id": "a-matches-b",
        "node": "N",
        "conditions": [{"field": "a", "operator": operator, "value_from": "b", **extra}],
        "outputs": [{"field": "out", "value_expr": "match", "derivation_type": "classification"}],
        "confidence": 0.9,
        "rule_or_model_version": "t-1",
    }


def _registry(rule: dict[str, Any] | None = None) -> Any:
    return parse_rules([rule or _rule()], strict=True)


# ── Model: literal and reference operands are distinct ───────────────────────


def test_a_literal_condition_is_unchanged() -> None:
    cond = RuleCondition.model_validate({"field": "a", "operator": "EQUALS", "value": 1})
    assert cond.value_from is None
    assert cond.operand_fields == ("a",)


@pytest.mark.parametrize(
    ("member", "match"),
    [
        ({"value_from": "b", "value": 1}, "not both"),
        ({"value_from": "a"}, "another field"),
        ({"value_from": ""}, "another field"),
        ({"value_from": "b", "operator": "CONTAINS"}, "does not take value_from"),
        ({"value_from": "b", "operator": "EXISTS"}, "does not take value_from"),
        ({"value_from": "b", "operator": "NOTIN"}, "does not take value_from"),
    ],
)
def test_an_ambiguous_or_unsupported_reference_is_refused(
    member: dict[str, Any], match: str
) -> None:
    with pytest.raises(ValueError, match=match):
        RuleCondition.model_validate({"field": "a", "operator": "EQUALS", **member})


def test_both_operands_are_triggers_and_unlock_the_rule() -> None:
    registry = _registry()
    (rule,) = registry.all_rules()
    assert rule.trigger_fields == {"a", "b"}
    assert {name for name, ids in registry.trigger_index.items() if ids} == {"a", "b"}
    assert build_unlock_index(registry, True) == {"a": ["a-matches-b"], "b": ["a-matches-b"]}
    # Flag off: the reference can never hold, so it unlocks nothing.
    assert build_unlock_index(registry) == {"a": ["a-matches-b"]}


# ── Evaluation ───────────────────────────────────────────────────────────────


def _derived(entity: dict[str, Any], rule: dict[str, Any] | None = None, *, on: bool = True) -> Any:
    return infer(entity, _registry(rule), field_references=on).derived_fields


def test_equal_operands_fire() -> None:
    assert _derived({"a": 5, "b": 5}) == {"out": "match"}


def test_the_flag_off_never_fires_a_reference() -> None:
    assert _derived({"a": 5, "b": 5}, on=False) == {}


@pytest.mark.parametrize(
    ("operator", "a", "b", "fires"),
    [
        ("EQUALS", 10, 5, False),
        ("GT", 10, 5, True),
        ("GT", 5, 10, False),
        ("LT", 5, 10, True),
        ("GTE", 5, 5, True),
        ("LTE", 6, 5, False),
    ],
)
def test_unequal_operands_under_a_supported_comparison(
    operator: str, a: int, b: int, fires: bool
) -> None:
    assert (_derived({"a": a, "b": b}, _rule(operator)) == {"out": "match"}) is fires


@pytest.mark.parametrize(
    "entity", [{"b": 5}, {"a": 5}, {"a": None, "b": 5}, {}], ids=["left", "right", "none", "both"]
)
def test_a_missing_operand_never_fires(entity: dict[str, Any]) -> None:
    assert _derived(entity) == {}


@pytest.mark.parametrize(
    ("a", "b", "fires"),
    [(0, 0, True), (False, False, True), (0, False, False), (True, 1, False), (0.0, 0, True)],
    ids=["zero", "false", "zero-vs-false", "true-vs-one", "float-zero"],
)
def test_zero_and_false_are_values(a: Any, b: Any, fires: bool) -> None:
    assert (_derived({"a": a, "b": b}) == {"out": "match"}) is fires


def test_ordering_compares_numbers_only() -> None:
    cond = RuleCondition.model_validate({"field": "a", "operator": "GT", "value_from": "b"})
    assert not reference_holds(cond, "z", "a")
    assert not reference_holds(cond, True, False)


def test_both_operands_are_reported_as_met() -> None:
    fired = infer({"a": 5, "b": 5}, _registry(), field_references=True).rules_fired
    assert fired[0].conditions_met == ["a", "b"]


# ── Spec validation: scope, types, units, operators ──────────────────────────


def _spec(props: list[dict[str, Any]], rule: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "name": "t-spec",
        "version": "0.1.0",
        "ontology": {
            "nodes": [
                {
                    "label": "N",
                    "properties": [*props, {"name": "out", "type": "string"}],
                },
                {"label": "M", "properties": [{"name": "c", "type": "int"}]},
            ]
        },
        "inference_rules": [rule or _rule()],
    }


INT_A, INT_B = {"name": "a", "type": "int"}, {"name": "b", "type": "int"}


def test_spec_accepts_a_same_type_same_unit_reference() -> None:
    spec = _spec([INT_A, INT_B])
    assert validate_spec(spec, "t-spec") == spec
    unit = _spec([{**INT_A, "unit": "u"}, {**INT_B, "unit": "u"}])
    assert validate_spec(unit, "t-spec") == unit


@pytest.mark.parametrize(
    ("props", "rule", "match"),
    [
        ([INT_A], None, "undeclared field b"),
        (
            [INT_A, INT_B],
            {**_rule(), "conditions": [{"field": "a", "operator": "EQUALS", "value_from": "c"}]},
            "undeclared field c",
        ),
        ([INT_A, {"name": "b", "type": "float"}], None, "not the same type"),
        ([INT_A, {"name": "b", "type": "string"}], None, "not the same type"),
        ([{**INT_A, "unit": "u"}, {**INT_B, "unit": "v"}], None, "do not share a unit"),
        ([{**INT_A, "unit": "u"}, INT_B], None, "do not share a unit"),
        (
            [
                {"name": "a", "type": "list", "items": {"type": "int"}},
                {"name": "b", "type": "list", "items": {"type": "int"}},
            ],
            None,
            "only scalar",
        ),
        ([INT_A, INT_B], _rule("CONTAINS"), "does not take value_from"),
        ([INT_A, INT_B], _rule(value=1), "not both"),
    ],
    ids=[
        "undeclared",
        "other-node",
        "int-vs-float",
        "int-vs-string",
        "unit-differs",
        "unit-one-side",
        "list",
        "operator",
        "both-operands",
    ],
)
def test_spec_refuses_an_unsound_reference(
    props: list[dict[str, Any]], rule: dict[str, Any] | None, match: str
) -> None:
    with pytest.raises(ValueError, match=match):
        validate_spec(_spec(props, rule), "t-spec")


def test_spec_refuses_an_enum_reference_with_other_values() -> None:
    a = {"name": "a", "type": "enum", "values": ["x", "y"]}
    b = {"name": "b", "type": "enum", "values": ["x", "z"]}
    with pytest.raises(ValueError, match="not the same type"):
        validate_spec(_spec([a, b]), "t-spec")


# ── Bridge: provenance, confidence, unlock targeting ─────────────────────────


def _bridge(on: bool = True) -> InferenceBridge:
    spec = _spec([INT_A, INT_B])
    return InferenceBridge(
        rules=spec["inference_rules"], domain_spec=spec, node="N", field_references=on
    )


def test_both_operands_are_in_provenance_and_the_confidence_bound() -> None:
    result = _bridge().run(entity={"a": 5, "b": 5}, confidence_map={"a": 0.8, "b": 0.6})
    record = result.provenance["out"]
    assert record["inputs"] == {"a": 5, "b": 5}
    assert record["input_confidence"] == {"a": 0.8, "b": 0.6}
    assert record["confidence"] == min(0.9, 0.8, 0.6) == 0.6


@pytest.mark.parametrize(("known", "blocker"), [({"a": 5}, "b"), ({"b": 5}, "a")])
def test_either_missing_operand_is_targeted(known: dict[str, Any], blocker: str) -> None:
    assert _condition_unlock_values(_registry(), known, True) == {blocker: 1.0}
    assert _bridge().run(entity=known).unlock_map.get(blocker) == 1.0


def test_unlock_targets_nothing_with_the_flag_off_or_a_failing_comparison() -> None:
    assert _condition_unlock_values(_registry(), {"a": 5}, False) == {}
    assert _condition_unlock_values(_registry(_rule("GT")), {"a": 1, "b": 5}, True) == {}


def test_the_planner_catalog_requires_both_operands() -> None:
    (entry,) = _bridge().get_rule_catalog()
    assert entry["requires"] == ["a", "b"]


# ── Convergence: a changed operand retracts the derivation ───────────────────


def test_a_changed_operand_retracts_an_earlier_derivation() -> None:
    bridge = _bridge()
    state = ConvergenceState()
    state.known_fields = {"a": 5, "b": 5}
    tracker = ConfidenceTracker(confidence_threshold=0.7)
    _inference_pass(PassResult(pass_number=1), state, tracker, bridge, 1)
    assert state.inferred_fields == {"out": "match"}

    state.known_fields["b"] = 6  # a later pass moves the right operand
    second = PassResult(pass_number=2)
    _inference_pass(second, state, tracker, bridge, 2)
    assert "out" not in state.inferred_fields
    assert "out" not in state.known_fields
    assert second.inferred_fields == {}


# ── Literal rules: identical with the flag on ────────────────────────────────


def test_a_literal_rule_set_is_identical_with_the_flag_on() -> None:
    literal = {
        "rule_id": "a-big",
        "node": "N",
        "conditions": [{"field": "a", "operator": "GT", "value": 3}],
        "outputs": [{"field": "out", "value_expr": "big", "derivation_type": "classification"}],
        "confidence": 0.9,
        "rule_or_model_version": "t-1",
    }
    registry = parse_rules([literal], strict=True)
    off = infer({"a": 5}, registry).model_dump()
    on = infer({"a": 5}, registry, field_references=True).model_dump()
    assert on == off
    assert RuleDefinition.model_validate(literal).trigger_fields == {"a"}

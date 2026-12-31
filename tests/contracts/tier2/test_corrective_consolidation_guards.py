"""L2 corrective consolidation guards: C02, C03, C04, C06 (and the planner input).

The signal is an input to ``MetaPromptPlanner.plan_pass``. It names only fields
that are already eligible, and it can start nothing: no pass, no provider call,
no converge, no sweep. The paired comparison is in
``test_corrective_paired_baseline.py`` (C01).
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from app.engines import convergence_controller as controller
from app.engines.convergence import corrective_retrieval
from app.engines.convergence.corrective_retrieval import planner_unlock_inputs
from app.engines.meta_prompt_planner import MetaPromptPlanner
from app.models.loop_schemas import PassContext
from tests.unit.test_corrective_paired_baseline import (
    CASES,
    Case,
    _run,
    _spec,
    paired,
)

DECLARED = frozenset({"name", "region", "grade", "tier"})


@dataclass
class _Live:
    """The adapter's live result shape: blocked_fields, rule_trace, unlock_map."""

    blocked_fields: dict[str, str]
    rule_trace: list[dict[str, Any]] = field(default_factory=list)
    unlock_map: dict[str, float] = field(default_factory=dict)


def _blocked_tier(missing: list[str], status: str = "inputs_missing") -> _Live:
    return _Live(
        blocked_fields={"tier": status},
        rule_trace=[{"status": status, "field": "tier", "missing": missing}],
        unlock_map={"grade": 1.0, "region": 0.5},
    )


def test_live_shape_names_the_missing_input_with_its_unlock_score() -> None:
    got = planner_unlock_inputs(_blocked_tier(["grade"]), declared=DECLARED)
    assert got == {"grade": 1.0}


def test_no_declarations_means_no_signal() -> None:
    assert planner_unlock_inputs(_blocked_tier(["grade"]), declared=None) == {}
    assert planner_unlock_inputs(_blocked_tier(["grade"]), declared=frozenset()) == {}


def test_c02_an_undeclared_input_is_never_a_target() -> None:
    got = planner_unlock_inputs(_blocked_tier(["grade", "phantom"]), declared=DECLARED)
    assert "phantom" not in got and got == {"grade": 1.0}


def test_c02_withheld_excluded_and_refused_inputs_are_never_targets() -> None:
    result = _blocked_tier(["grade"])
    assert planner_unlock_inputs(result, declared=DECLARED, withheld=frozenset({"grade"})) == {}
    assert planner_unlock_inputs(result, declared=DECLARED, excluded=frozenset({"grade"})) == {}


def test_c03_a_refused_input_and_its_descendants_are_absent() -> None:
    # tier needs grade (refused) and region (still missing): neither is offered,
    # because tier is a descendant of a refused input.
    result = _blocked_tier(["grade", "region"])
    assert planner_unlock_inputs(result, declared=DECLARED, refused=frozenset({"grade"})) == {}


def test_only_missing_or_below_threshold_derivations_contribute() -> None:
    for status in ("type_refused", "no_rule", "cycle", "derived"):
        assert planner_unlock_inputs(_blocked_tier(["grade"], status), declared=DECLARED) == {}
    below = planner_unlock_inputs(_blocked_tier(["grade"], "below_threshold"), declared=DECLARED)
    assert below == {"grade": 1.0}


def test_the_signal_is_deterministic() -> None:
    result = _blocked_tier(["grade"])
    assert planner_unlock_inputs(result, declared=DECLARED) == planner_unlock_inputs(
        result, declared=DECLARED
    )


def _planner() -> MetaPromptPlanner:
    return MetaPromptPlanner(domain_spec=_spec(), confidence_threshold=0.85)


def _plan(planner: MetaPromptPlanner, unlock_inputs: dict[str, float] | None) -> Any:
    return planner.plan_pass(
        entity_state={"name": "Acme", "region": "EU"},
        pass_context=PassContext(pass_number=2, budget_remaining=20000, previous_uncertainty=1.0),
        field_confidences={"name": 1.0, "region": 0.5},
        uncertainty_score=1.0,
        unlock_inputs=unlock_inputs,
    )


def test_the_planner_input_adds_a_gap_and_nothing_else() -> None:
    planner = _planner()
    without, none_given = _plan(planner, {}), _plan(planner, None)
    with_signal = _plan(planner, {"grade": 1.0})
    shape = ("mode", "priority_fields", "variation_count", "pass_number", "kb_fragment_ids")
    assert [getattr(without, a) for a in shape] == [getattr(none_given, a) for a in shape]
    assert "grade" not in without.priority_fields and "grade" in with_signal.priority_fields
    # No mode, budget, variation or pass change: it is a candidate gap only.
    for attr in ("mode", "variation_count", "pass_number", "kb_fragment_ids"):
        assert getattr(with_signal, attr) == getattr(without, attr)


def test_c04_the_signal_module_can_start_no_provider_converge_or_sweep() -> None:
    tree = ast.parse(Path(corrective_retrieval.__file__).read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
            imported |= {f"{node.module or ''}.{alias.name}" for alias in node.names}
    for forbidden in ("enrichment_orchestrator", "sweep", "handlers", "graph_return_channel"):
        assert not any(forbidden in name for name in imported), (forbidden, imported)


@pytest.mark.asyncio
async def test_c04_a_submitted_graph_return_target_alone_starts_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Receiving a graph-inference-result queues the target; it launches no converge,
    sweep or provider call. Only a converge request consumes it."""
    from constellation_node_sdk.transport import create_transport_packet

    from app.engines import sweep_handlers
    from app.services.graph_return_channel import (
        GraphReturnChannel,
        handle_graph_inference_result,
    )

    launched: list[str] = []

    def _forbid(name: str) -> Any:
        async def _boom(*_a: Any, **_k: Any) -> None:
            launched.append(name)
            raise AssertionError(f"a graph-return target started {name}")

        return _boom

    monkeypatch.setattr(controller, "run_convergence_loop", _forbid("converge"))
    monkeypatch.setattr(sweep_handlers, "handle_enrichment_sweep", _forbid("sweep"))
    monkeypatch.setattr("app.engines.enrichment_orchestrator.enrich_entity", _forbid("provider"))
    GraphReturnChannel.reset_instance()
    packet = create_transport_packet(
        action="graph-inference-result",
        payload={
            "inference_outputs": [
                {
                    "entity_id": "d-1",
                    "field": "grade",
                    "value": "A",
                    "confidence": 0.9,
                    "rule": "r1",
                }
            ]
        },
        tenant="synthco",
        source_node="gate",
        destination_node="enrichment-engine",
        reply_to="gate",
        idempotency_key="c04-1",
    )
    reply = await handle_graph_inference_result("synthco", packet.payload, packet)
    assert reply["status"] == "accepted" and launched == []
    # The target waits for a converge request; nothing consumed it.
    claim = await GraphReturnChannel.get_instance().claim_for_entity("synthco", "d-1")
    assert [t.field_name for t in claim.targets] == ["grade"] and launched == []
    GraphReturnChannel.reset_instance()


def test_c02_loop_never_asks_for_withheld_or_off_schema_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for case, banned in (
        (next(c for c in CASES if c.name == "withheld_field"), "grade"),
        (next(c for c in CASES if c.name == "off_schema_target"), "phantom"),
    ):
        _main, candidate = paired(case, monkeypatch)
        assert all(banned not in asked for asked in candidate.asked), candidate.asked


def test_c03_loop_never_retargets_a_refused_input(monkeypatch: pytest.MonkeyPatch) -> None:
    # grade is declared an integer; the provider answers it with text, which the
    # admission boundary refuses. The next pass must not ask for it again.
    refused = Case(
        "refused_input",
        {
            1: {"region": ("EU", 0.5)},
            2: {"region": ("EU", 0.6), "grade": ("not-a-number", 0.95)},
            3: {"region": ("EU", 0.95), "grade": ("not-a-number", 0.95)},
        },
        spec=_spec(grade_type="integer"),
    )
    with monkeypatch.context() as scoped:
        arm = _run(refused, signal=True, monkeypatch=scoped)
    asked_grade = [("grade" in asked) for asked in arm.asked]
    assert len(arm.asked) == 3, arm.asked  # pass 3 must run for the check below to mean anything
    assert asked_grade[:2] == [False, True], arm.asked  # asked once, on pass 2
    assert not any(asked_grade[2:]), arm.asked


@pytest.mark.parametrize(
    "limits",
    [{"max_passes": 1}, {"max_budget_tokens": 100}],
    ids=["max_passes", "budget_exhausted"],
)
def test_c06_exhausted_budget_or_passes_add_no_pass_and_no_tokens(
    limits: dict[str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    base = next(c for c in CASES if c.name == "low_confidence")
    case = Case(base.name, base.script, base.spec, base.schema, **limits)
    main, candidate = paired(case, monkeypatch)
    assert candidate.provider_calls == main.provider_calls == 1
    assert candidate.tokens == main.tokens == 100


def test_a_derivation_target_is_never_offered_as_a_provider_input() -> None:
    # raw -> mid -> final: mid is blocked (missing raw) and final names mid as a
    # missing input. Only the searchable leaf, raw, may be offered.
    result = _Live(
        blocked_fields={"mid": "inputs_missing", "final": "inputs_missing"},
        rule_trace=[
            {"status": "inputs_missing", "field": "mid", "missing": ["raw"]},
            {"status": "inputs_missing", "field": "final", "missing": ["mid"]},
        ],
        unlock_map={"raw": 1.0, "mid": 1.0},
    )
    declared = frozenset({"raw", "mid", "final"})
    assert planner_unlock_inputs(result, declared=declared) == {"raw": 1.0}
    # A declared-computed field is barred even when it is not itself blocked.
    only_final = _Live(
        blocked_fields={"final": "inputs_missing"},
        rule_trace=[{"status": "inputs_missing", "field": "final", "missing": ["mid"]}],
        unlock_map={"mid": 1.0},
    )
    assert planner_unlock_inputs(only_final, declared=declared, derived=frozenset({"mid"})) == {}


def test_a_prerequisite_outside_the_callers_schema_never_reaches_the_planner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The caller's schema is the output contract: it also bounds the planner signal."""
    seen: list[dict[str, float]] = []
    original = MetaPromptPlanner.plan_pass

    def _spy(self: MetaPromptPlanner, *args: Any, **kwargs: Any) -> Any:
        seen.append(dict(kwargs.get("unlock_inputs") or {}))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(MetaPromptPlanner, "plan_pass", _spy)
    base = next(c for c in CASES if c.name == "unresolved_required")
    # A weak first answer is what buys the second pass; `tier` alone would not.
    base = Case(
        base.name, {1: {"region": ("EU", 0.5)}, 2: {"region": ("EU", 0.95)}}, base.spec, base.schema
    )
    with monkeypatch.context() as scoped:
        arm = _run(base, signal=True, monkeypatch=scoped)
    assert arm.provider_calls >= 2 and len(seen) >= 2
    assert all("grade" not in inputs for inputs in seen), seen

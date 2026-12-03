"""C01 — paired, deterministic comparison of corrective consolidation (EIE capability 4).

Each of the five baseline cases runs the real ``run_convergence_loop`` twice over
the same scripted provider double: once with the incremental planner signal
withheld (``main``: the planner sees what it saw before this lane) and once with
it on (``candidate``). Per arm it records valid-field completion, provider calls
and cost (the provider's reported tokens). The double answers only the fields the
pass request asks for, so a field the planner never targets is never returned.

This is a fixture proof over a scripted provider, not a live measurement. The
committed delta table is in
``docs/campaigns/eie-capability-realization-12-02-26/lanes/L2_CORRECTIVE_CONSOLIDATION.md``.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import MagicMock

import pytest

from app.engines import convergence_controller as controller
from app.engines.convergence.convergence_config import ConvergenceConfig
from app.engines.inference_bridge_v2 import register_rule
from app.models.schemas import EnrichRequest, EnrichResponse

TOKENS_PER_CALL = 100
_DECLARED = ("region", "grade", "tier")  # the targets the entity does not seed


def _join(inputs: dict[str, Any], _edge: Any) -> tuple[Any, float]:
    return "|".join(str(inputs[k]) for k in sorted(inputs)), 0.9


register_rule("c01_join", _join)


def _spec(
    tier_inputs: tuple[str, ...] = ("region", "grade"), grade_type: str = "string"
) -> dict[str, Any]:
    return {
        "domain": "c01",
        "ontology": {
            "nodes": {
                "Co": {
                    "properties": {
                        "name": {"type": "string"},
                        "region": {"type": "string"},
                        "grade": {"type": grade_type},
                        "tier": {
                            "type": "string",
                            "managed_by": "computed",
                            "derived_from": list(tier_inputs),
                            "inference_rule": "c01_join",
                        },
                    }
                }
            }
        },
    }


@dataclass(frozen=True)
class Case:
    name: str
    # pass number -> {field: (value, confidence)} the provider can answer
    script: dict[int, dict[str, tuple[Any, float]]]
    spec: dict[str, Any] = field(default_factory=_spec)
    schema: dict[str, str] | None = None
    withheld_on_pass_1: tuple[str, ...] = ()
    max_passes: int = 3
    max_budget_tokens: int | None = None


def _later(reply: dict[str, tuple[Any, float]]) -> dict[int, dict[str, tuple[Any, float]]]:
    return {1: {"region": ("EU", 0.5)}, 2: reply, 3: reply}


CASES: tuple[Case, ...] = (
    # A required field (tier) whose input is outside the caller's schema: the
    # provider is asked for the schema only, so no planner signal can change it.
    Case(
        "unresolved_required",
        {n: {"region": ("EU", 0.95), "grade": ("A", 0.95)} for n in (1, 2, 3)},
        schema={"region": "string", "tier": "string"},
    ),
    # Low confidence: pass 1 finds region weakly; pass 2 can raise it and, if
    # asked, answer the missing input of the blocked derivation.
    Case("low_confidence", _later({"region": ("EU", 0.95), "grade": ("A", 0.95)})),
    # Contradictory evidence: region changes value across passes.
    Case(
        "contradictory_evidence",
        {
            1: {"region": ("EU", 0.5)},
            2: {"region": ("US", 0.6), "grade": ("A", 0.95)},
            3: {"region": ("US", 0.95), "grade": ("A", 0.95)},
        },
    ),
    # The provider withheld grade on pass 1: it must not be corrected into a target.
    Case(
        "withheld_field",
        _later({"region": ("EU", 0.95), "grade": ("A", 0.95)}),
        withheld_on_pass_1=("grade",),
    ),
    # tier derives from an input the spec never declares: it is never a target.
    Case(
        "off_schema_target",
        _later({"region": ("EU", 0.95), "phantom": ("X", 0.95)}),
        spec=_spec(("region", "phantom")),
    ),
)


class _Provider:
    """Answers only the fields the pass request asks for; counts calls and tokens."""

    def __init__(self, case: Case) -> None:
        self.case = case
        self.asked: list[list[str]] = []
        self.calls = 0
        self.tokens = 0

    async def __call__(self, request: EnrichRequest, *_a: Any, **_k: Any) -> EnrichResponse:
        self.calls += 1
        self.tokens += TOKENS_PER_CALL
        asked = sorted(request.schema_ or {})
        self.asked.append(asked)
        reply = self.case.script.get(self.calls, {})
        fields = {k: v for k, (v, _c) in reply.items() if k in asked}
        confidences = {k: c for k, (_v, c) in reply.items() if k in asked}
        vector: dict[str, Any] = {"per_field_confidence": confidences}
        if self.calls == 1 and self.case.withheld_on_pass_1:
            vector["withheld_fields"] = {
                n: {"reason": "withheld"} for n in self.case.withheld_on_pass_1
            }
        return EnrichResponse(
            fields=fields,
            confidence=max(confidences.values(), default=0.0),
            tokens_used=TOKENS_PER_CALL,
            state="completed",
            feature_vector=vector,
        )


@dataclass(frozen=True)
class Arm:
    completed: int
    provider_calls: int
    tokens: int
    asked: tuple[tuple[str, ...], ...]


def _settings() -> MagicMock:
    settings = MagicMock()
    settings.max_budget_tokens = 30000
    settings.default_timeout_seconds = 30
    settings.max_concurrent_variations = 3
    return settings


def _run(
    case: Case,
    *,
    signal: bool,
    monkeypatch: pytest.MonkeyPatch,
    tenant_id: str | None = None,
    entity_id: str | None = None,
) -> Arm:
    if not signal:
        # main: the planner receives no corrective signal.
        monkeypatch.setattr(controller, "_planner_unlock_inputs", lambda *a, **k: {}, raising=False)
    controller._classification_cache.clear()
    provider = _Provider(case)
    request = EnrichRequest(
        entity={"name": "Acme", "region": None},
        object_type="Account",
        objective="c01",
        schema=case.schema,
    )
    response = asyncio.run(
        controller.run_convergence_loop(
            request,
            _settings(),
            MagicMock(),
            None,
            enricher=provider,
            domain_spec=case.spec,
            node_label="Co",
            convergence_config=ConvergenceConfig(
                max_passes=case.max_passes, max_budget_tokens=case.max_budget_tokens
            ),
            tenant_id=tenant_id,
            entity_id=entity_id,
        )
    )
    declared = {n for n in _DECLARED if n in case.spec["ontology"]["nodes"]["Co"]["properties"]}
    completed = sum(1 for n in declared if response.fields.get(n) not in (None, ""))
    return Arm(completed, provider.calls, provider.tokens, tuple(tuple(a) for a in provider.asked))


def paired(case: Case, monkeypatch: pytest.MonkeyPatch) -> tuple[Arm, Arm]:
    with monkeypatch.context() as scoped:
        main = _run(case, signal=False, monkeypatch=scoped)
    with monkeypatch.context() as scoped:
        candidate = _run(case, signal=True, monkeypatch=scoped)
    return main, candidate


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_c01_candidate_never_costs_more_or_completes_less(
    case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    main, candidate = paired(case, monkeypatch)
    assert candidate.completed >= main.completed, (main, candidate)
    assert candidate.provider_calls <= main.provider_calls, (main, candidate)
    assert candidate.tokens <= main.tokens, (main, candidate)


def test_c01_strictly_positive_gain_where_the_signal_applies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gains = {}
    for case in CASES:
        main, candidate = paired(case, monkeypatch)
        gains[case.name] = candidate.completed - main.completed
    assert gains["low_confidence"] > 0, gains
    assert gains["contradictory_evidence"] > 0, gains
    # Where the signal must not apply, the arms are identical.
    for name in ("unresolved_required", "withheld_field", "off_schema_target"):
        assert gains[name] == 0, gains

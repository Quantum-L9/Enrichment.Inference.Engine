"""C-K1 (Realization II): provider requests are counted and exposed.

`CostTracker` sums each pass's provider requests (the enricher's variation
calls). `feature_vector.cost_summary` gains `provider_calls`, additively: every
existing key keeps its value. Transport retries inside the provider client are
not counted here (lanes/C_PROVIDER_INTELLIGENCE.md §7, C-K1).
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from app.engines.convergence.convergence_config import ConvergenceConfig
from app.engines.convergence.cost_tracker import CostSummary, CostTracker
from app.engines.convergence_controller import run_convergence_loop
from app.models.schemas import EnrichRequest, EnrichResponse


def test_record_pass_sums_provider_calls() -> None:
    tracker = CostTracker(max_budget_tokens=10_000)
    tracker.record_pass(1, 400, provider_calls=1)
    tracker.record_pass(2, 900, provider_calls=3)
    assert tracker.provider_calls == 4
    summary = tracker.to_summary()
    assert summary.provider_calls == 4
    assert summary.total_tokens == 1300
    assert summary.tokens_per_pass == [400, 900]


def test_provider_calls_default_to_zero_for_existing_callers() -> None:
    tracker = CostTracker(max_budget_tokens=10_000)
    tracker.record_pass(1, 400)
    assert tracker.provider_calls == 0
    assert CostSummary().provider_calls == 0


def test_negative_provider_calls_are_refused() -> None:
    with pytest.raises(ValueError, match="provider_calls"):
        CostTracker(max_budget_tokens=10_000).record_pass(1, 0, provider_calls=-1)


def test_summary_is_additive() -> None:
    """Every key the summary had before C-K1 is still there, with its value."""
    tracker = CostTracker(max_budget_tokens=1000, rate_per_1k=0.005)
    tracker.record_pass(1, 500, provider_calls=2)
    dumped = tracker.to_summary(total_fields_discovered=2).model_dump()
    assert dumped == {
        "total_tokens": 500,
        "total_cost_usd": 0.0025,
        "tokens_per_pass": [500],
        "cost_per_field": 0.00125,
        "budget_utilization_pct": 50.0,
        "provider_calls": 2,
    }


@pytest.mark.asyncio
async def test_converge_reports_provider_calls_in_cost_summary() -> None:
    """The loop records each pass's variation calls; the answer exposes the sum."""
    calls: list[int] = []

    async def enricher(request: EnrichRequest, *_: Any, **__: Any) -> EnrichResponse:
        calls.append(2)
        return EnrichResponse(
            fields={"name": "Acme"},
            confidence=0.95,
            variation_count=2,
            tokens_used=300,
            state="completed",
        )

    request = EnrichRequest(
        entity={"id": "e-1"},
        object_type="company",
        objective="test",
        schema={"name": "string"},
    )
    settings = MagicMock()
    settings.perplexity_api_key = "test-key"
    settings.perplexity_model = "sonar"
    settings.max_concurrent_variations = 3
    settings.default_timeout_seconds = 30
    settings.max_budget_tokens = 30_000
    response = await run_convergence_loop(
        request=request,
        settings=settings,
        kb_resolver=MagicMock(),
        enricher=enricher,
        convergence_config=ConvergenceConfig(max_passes=2, max_budget_tokens=10_000),
    )
    summary = (response.feature_vector or {})["cost_summary"]
    assert summary["provider_calls"] == sum(calls)
    assert summary["total_tokens"] == 300 * len(calls)

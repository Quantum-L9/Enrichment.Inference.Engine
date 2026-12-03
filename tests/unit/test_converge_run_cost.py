"""C-K2 (Realization II): an HTTP converge run keeps the loop's cost summary.

`GET /v1/converge/{run_id}` reports `state.cost_summary`. Before C-K2 nothing
wrote it, so every finished run reported zero tokens and zero cost
(lanes/C_PROVIDER_INTELLIGENCE.md §7, C-K2). `POST /v1/converge` now copies
the loop's `feature_vector.cost_summary` onto the run it saves.

The route function is called directly: API-key auth is a router dependency
and is not what this test is about.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from unittest.mock import patch

import pytest

import app.api.v1.converge as cm
from app.api.v1.converge import ConvergeRequestBody, _record_cost, converge_single
from app.core.config import get_settings
from app.engines.convergence.loop_state import LoopState, LoopStateStore
from app.models.loop_schemas import CostSummary
from app.models.schemas import EnrichResponse
from app.services.enrichment_profile import ProfileRegistry

_SUMMARY = {
    "total_tokens": 800,
    "total_cost_usd": 0.004,
    "tokens_per_pass": [500, 300],
    "cost_per_field": 0.002,
    "budget_utilization_pct": 2.67,
    "undeclared_metric": 3,
}
# The run's schema (T5, unchanged) keeps every key it declares and drops the rest.
_RUN_COST = {k: v for k, v in _SUMMARY.items() if k != "undeclared_metric"}


class _Store(LoopStateStore):
    def __init__(self) -> None:
        self.states: dict[str, LoopState] = {}

    async def save(self, state: LoopState) -> None:
        self.states[state.run_id] = state

    async def load(self, run_id: str) -> LoopState | None:
        return self.states.get(run_id)

    async def list_active(self, domain: str | None = None) -> list[LoopState]:
        return []


@pytest.fixture
def store() -> Iterator[_Store]:
    original = cm._state_store
    fresh = _Store()
    cm.configure(
        state_store=fresh,
        profile_registry=ProfileRegistry(),
        domain_specs={},
        kb_resolver=None,
        idem_store=None,
    )
    try:
        yield fresh
    finally:
        cm._state_store = original


def _response(feature_vector: dict[str, Any] | None) -> EnrichResponse:
    return EnrichResponse(
        fields={"name": "Acme"},
        confidence=0.9,
        state="completed",
        tokens_used=800,
        pass_count=2,
        feature_vector=feature_vector,
    )


def test_record_cost_copies_the_loop_summary() -> None:
    state = LoopState(entity_id="e-1", domain="")
    _record_cost(state, _response({"cost_summary": _SUMMARY}))
    assert state.cost_summary.model_dump() == _RUN_COST


def test_record_cost_without_a_summary_leaves_the_field_untouched() -> None:
    state = LoopState(entity_id="e-1", domain="")
    _record_cost(state, _response(None))
    assert state.cost_summary == CostSummary()


@pytest.mark.asyncio
async def test_converge_single_saves_the_cost_summary(store: _Store) -> None:
    async def run_loop(*_: Any, **__: Any) -> EnrichResponse:
        return _response({"cost_summary": _SUMMARY})

    body = ConvergeRequestBody.model_validate(
        {"entity": {"id": "e-1", "Name": "Acme"}, "object_type": "Account", "objective": "cost"}
    )
    with patch("app.engines.convergence_controller.run_convergence_loop", side_effect=run_loop):
        answer = await converge_single(body, settings=get_settings())

    assert store.states[answer.run_id].cost_summary.model_dump() == _RUN_COST

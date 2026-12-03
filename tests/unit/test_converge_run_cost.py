"""C-K2 (Realization II): an HTTP converge run keeps the loop's cost summary.

`GET /v1/converge/{run_id}` reports `state.cost_summary`. Before C-K2 nothing
wrote it, so every finished run reported zero tokens and zero cost
(lanes/C_PROVIDER_INTELLIGENCE.md §7, C-K2). `POST /v1/converge` now copies
the loop's `feature_vector.cost_summary` onto the run it saves.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any
from unittest.mock import patch

import pytest

from app.api.v1.converge import _record_cost
from app.core.config import get_settings
from app.engines.convergence.loop_state import LoopState, LoopStateStore
from app.models.loop_schemas import CostSummary
from app.models.schemas import EnrichResponse

# sha256("pass"): the literal digest tests/test_pr22_converge_endpoint.py uses.
_TEST_API_KEY_HASH = "d74ff0ee8da3b9806b18c877dbf29bbde50b5bd8e4dad7a3a725000feb82e8f1"
_SUMMARY = {
    "total_tokens": 800,
    "total_cost_usd": 0.004,
    "tokens_per_pass": [500, 300],
    "cost_per_field": 0.002,
    "budget_utilization_pct": 2.67,
    "provider_calls": 3,
}
# The run's schema (T5, unchanged) keeps every key it declares.
_RUN_COST = {k: v for k, v in _SUMMARY.items() if k != "provider_calls"}


@pytest.fixture(autouse=True)
def _api_key_env() -> Iterator[None]:
    with patch.dict(os.environ, {"API_KEY_HASH": _TEST_API_KEY_HASH}):
        get_settings.cache_clear()
        try:
            yield
        finally:
            get_settings.cache_clear()


class _Store(LoopStateStore):
    def __init__(self) -> None:
        self.states: dict[str, LoopState] = {}

    async def save(self, state: LoopState) -> None:
        self.states[state.run_id] = state

    async def load(self, run_id: str) -> LoopState | None:
        return self.states.get(run_id)

    async def list_active(self, domain: str | None = None) -> list[LoopState]:
        return []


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
async def test_post_converge_saves_the_cost_summary() -> None:
    from httpx import ASGITransport, AsyncClient

    import app.api.v1.converge as cm
    from app.main import app
    from app.services.enrichment_profile import ProfileRegistry

    async def run_loop(*_: Any, **__: Any) -> EnrichResponse:
        return _response({"cost_summary": _SUMMARY})

    store = _Store()
    original = cm._state_store
    try:
        with patch("app.engines.convergence_controller.run_convergence_loop", side_effect=run_loop):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="https://test"
            ) as client:
                cm.configure(
                    state_store=store,
                    profile_registry=ProfileRegistry(),
                    domain_specs={},
                    kb_resolver=None,
                    idem_store=None,
                )
                resp = await client.post(
                    "/v1/converge",
                    json={
                        "entity": {"id": "e-1", "Name": "Acme"},
                        "object_type": "Account",
                        "objective": "cost",
                    },
                    headers={"X-API-Key": "pass"},
                )
    finally:
        cm._state_store = original

    assert resp.status_code == 200
    run = store.states[resp.json()["run_id"]]
    assert run.cost_summary.model_dump() == _RUN_COST

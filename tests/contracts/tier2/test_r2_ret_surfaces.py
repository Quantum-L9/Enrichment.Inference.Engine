"""Tier-2 contract pins for the Realization II R2-RET changes.

The review signal classes `app/api/v1/converge.py` as the `api` surface and
`app/agents/` as the `mcp` surface. R2-RET touches both. This module pins what
each surface's consumers rely on after the change.

- api, C-K2: `GET /v1/converge/{run_id}` reports the cost the converge run
  recorded, not the zero it reported when nothing wrote `state.cost_summary`.
  The response keys are unchanged.
- mcp, D-1: retiring the unreachable `DataHygieneAgent` class leaves the MCP
  tool named `data_hygiene` exactly as contracted (schema, chassis action
  `enrich`). No agent runtime is activated (X04).
"""

from __future__ import annotations

import importlib.util
from collections.abc import Iterator
from typing import Any
from unittest.mock import patch

import pytest

import app.api.v1.converge as converge
from app.agents.mcp_server import TOOL_REGISTRY, MCPServer
from app.core.config import get_settings
from app.engines.convergence.loop_state import LoopState, LoopStateStore
from app.models.schemas import EnrichResponse
from app.services.enrichment_profile import ProfileRegistry

_LOOP_COST = {
    "total_tokens": 1200,
    "total_cost_usd": 0.006,
    "tokens_per_pass": [700, 500],
    "cost_per_field": 0.003,
    "budget_utilization_pct": 4.0,
}
_STATUS_KEYS = {
    "run_id",
    "entity_id",
    "domain",
    "node_label",
    "discovery_spec_sha256",
    "ownership_contract_version",
    "status",
    "current_pass",
    "fields_accumulated",
    "cost",
    "created_at",
    "updated_at",
}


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
def store(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Store]:
    original = converge._state_store
    fresh = _Store()
    converge.configure(
        state_store=fresh,
        profile_registry=ProfileRegistry(),
        domain_specs={},
        kb_resolver=None,
        idem_store=None,
    )
    # The status route is direct access only (EIE-SEC-03); the gate itself is
    # pinned elsewhere, so it is lifted here to read the response contract.
    monkeypatch.setattr(converge, "require_direct_domain_access", lambda: None)
    try:
        yield fresh
    finally:
        converge._state_store = original


@pytest.mark.asyncio
async def test_status_reports_the_cost_the_run_recorded(store: _Store) -> None:
    async def run_loop(*_: Any, **__: Any) -> EnrichResponse:
        return EnrichResponse(
            fields={"name": "Acme"},
            confidence=0.9,
            state="completed",
            tokens_used=1200,
            pass_count=2,
            feature_vector={"cost_summary": _LOOP_COST},
        )

    body = converge.ConvergeRequestBody.model_validate(
        {"entity": {"id": "e-1", "Name": "Acme"}, "object_type": "Account", "objective": "c"}
    )
    with patch("app.engines.convergence_controller.run_convergence_loop", side_effect=run_loop):
        answer = await converge.converge_single(body, settings=get_settings())

    status = await converge.get_convergence_status(answer.run_id)
    assert set(status) == _STATUS_KEYS
    assert status["cost"] == _LOOP_COST


def test_mcp_data_hygiene_tool_is_unchanged_by_the_class_retirement() -> None:
    assert importlib.util.find_spec("app.agents.data_hygiene") is None
    tool = TOOL_REGISTRY["data_hygiene"]
    assert {p.name for p in tool.parameters} == {"records", "domain"}

    calls: list[tuple[str, str, dict[str, Any]]] = []

    def dispatch(action: str, tenant: str, arguments: dict[str, Any]) -> dict[str, Any]:
        calls.append((action, tenant, arguments))
        return {"ok": True}

    result = MCPServer(chassis_dispatch=dispatch).handle_request(
        "tools/call",
        {"name": "data_hygiene", "arguments": {"records": [{"id": "1"}], "domain": "company"}},
    )
    assert "error" not in result
    assert [c[0] for c in calls] == ["enrich"]

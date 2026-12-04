"""Tier-2 contract pins for the Realization III-IV lane IV rows 23-25 retirement.

The review signal classes `app/agents/` as the `mcp` surface. Rows 23-25 retire
three unreachable agent classes from it. This module pins what the surface's
consumers rely on after the change.

- mcp, rows 23-25: `LeadRouterAgent` (`app/agents/lead_router.py`),
  `DealRiskAgent` (`app/agents/deal_risk.py`) and `HandoffAgent`
  (`app/agents/handoff.py`) no longer exist, and none of them is carried in the
  shrink-only `UNREACHABLE_BASELINE`. The MCP tools named `lead_router` and
  `deal_risk` stay exactly as contracted (parameters, chassis action
  `enrich`). No agent runtime is activated.
"""

from __future__ import annotations

import importlib.util
from typing import Any

import pytest

from app.agents.mcp_server import TOOL_REGISTRY, MCPServer
from tests.compliance.test_module_reachability import UNREACHABLE_BASELINE

_RETIRED = ("app.agents.lead_router", "app.agents.deal_risk", "app.agents.handoff")


@pytest.mark.parametrize("module", _RETIRED)
def test_retired_agent_module_is_gone(module: str) -> None:
    assert importlib.util.find_spec(module) is None


@pytest.mark.parametrize("module", _RETIRED)
def test_retired_agent_module_is_not_in_the_unreachable_baseline(module: str) -> None:
    assert module not in UNREACHABLE_BASELINE


@pytest.mark.parametrize(
    ("tool_name", "params", "arguments"),
    [
        ("lead_router", {"lead_data", "team_config"}, {"lead_data": {"id": "1"}}),
        ("deal_risk", {"deal_data", "historical_context"}, {"deal_data": {"id": "1"}}),
    ],
)
def test_mcp_tool_is_unchanged_by_the_class_retirement(
    tool_name: str, params: set[str], arguments: dict[str, Any]
) -> None:
    tool = TOOL_REGISTRY[tool_name]
    assert {p.name for p in tool.parameters} == params

    calls: list[tuple[str, str, dict[str, Any]]] = []

    def dispatch(action: str, tenant: str, call_arguments: dict[str, Any]) -> dict[str, Any]:
        calls.append((action, tenant, call_arguments))
        return {"ok": True}

    server = MCPServer(chassis_dispatch=dispatch)
    listed = {t["name"] for t in server.handle_request("tools/list")["tools"]}
    assert tool_name in listed

    result = server.handle_request("tools/call", {"name": tool_name, "arguments": arguments})
    assert "error" not in result
    assert "isError" not in result
    assert [c[0] for c in calls] == ["enrich"]

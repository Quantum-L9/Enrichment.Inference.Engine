"""
Tests for agent modules.

Validates the MCP server.
"""

from __future__ import annotations

import json

from app.agents.mcp_server import MCPServer

# ---------------------------------------------------------------------------
# MCP Server Tests
# ---------------------------------------------------------------------------


class TestMCPServer:
    """MCP protocol handler tests."""

    def test_list_tools(self) -> None:
        server = MCPServer()
        result = server.handle_request("tools/list")
        assert "tools" in result
        tool_names = {t["name"] for t in result["tools"]}
        assert "enrich_contact" in tool_names
        assert "writeback" in tool_names
        assert "lead_router" in tool_names
        assert "deal_risk" in tool_names
        assert "data_hygiene" in tool_names

    def test_list_resources(self) -> None:
        server = MCPServer()
        result = server.handle_request("resources/list")
        assert "resources" in result
        uris = {r["uri"] for r in result["resources"]}
        assert "crm://contacts" in uris
        assert "enrichment://status" in uris

    def test_unknown_method(self) -> None:
        server = MCPServer()
        result = server.handle_request("unknown/method")
        assert "error" in result
        assert result["error"]["code"] == -32601

    def test_call_unknown_tool(self) -> None:
        server = MCPServer()
        result = server.handle_request("tools/call", {"name": "nonexistent"})
        assert "error" in result
        assert result["error"]["code"] == -32602

    def test_call_tool_without_dispatch(self) -> None:
        server = MCPServer()
        result = server.handle_request("tools/call", {"name": "enrich_contact"})
        assert "error" in result
        assert "dispatch" in result["error"]["message"].lower()

    def test_call_tool_with_dispatch(self) -> None:
        def mock_dispatch(action: str, tenant: str, payload: dict) -> dict:
            return {"action": action, "tenant": tenant, "status": "ok"}

        server = MCPServer(chassis_dispatch=mock_dispatch)
        result = server.handle_request(
            "tools/call",
            {
                "name": "enrich_contact",
                "arguments": {"domain": "company", "entity_name": "Test"},
            },
        )
        assert "content" in result
        data = json.loads(result["content"][0]["text"])
        assert data["action"] == "enrich"
        assert data["status"] == "ok"

    def test_read_known_resource(self) -> None:
        server = MCPServer()
        result = server.handle_request("resources/read", {"uri": "crm://contacts"})
        assert "contents" in result
        assert result["contents"][0]["uri"] == "crm://contacts"

    def test_read_unknown_resource(self) -> None:
        server = MCPServer()
        result = server.handle_request("resources/read", {"uri": "unknown://x"})
        assert "error" in result

    def test_tool_schemas_have_required_fields(self) -> None:
        server = MCPServer()
        result = server.handle_request("tools/list")
        for tool in result["tools"]:
            schema = tool["inputSchema"]
            assert schema["type"] == "object"
            assert "properties" in schema
            assert "required" in schema

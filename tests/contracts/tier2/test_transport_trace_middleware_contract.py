"""Tier 2: the transport-trace middleware matches the packet envelope contract.

Contract: ``docs/contracts/agents/protocols/packet-envelope.yaml`` *Ingress
(TransportPacket request)*. ``chassis/middleware.py`` traces ``action``,
``tenant`` and ``packet_id`` for ``POST /v1/execute``; a body that is not a
JSON object (non-JSON, non-UTF-8, JSON array, JSON scalar) traces
``parse_error`` and is re-injected byte-for-byte to the downstream handler; any
other path is not parsed. The handler must catch exactly
``ValueError`` (which covers ``json.JSONDecodeError``), ``RecursionError``,
``UnicodeDecodeError`` and ``AttributeError`` — widening back to ``Exception``
fails the AST check.

L9_META:
  tier: 2
  domain: packet
  authority: SCAN-72 L9-PYTHON-BROAD-EXCEPT narrowing (TASK-001 auditor red test)
  pr_class: tier2_test
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from starlette.requests import Request
from starlette.responses import Response
from structlog.testing import capture_logs

from chassis import middleware as chassis_middleware

pytestmark = pytest.mark.unit

MIDDLEWARE = Path(chassis_middleware.__file__).resolve()


def _scope(path: str) -> dict[str, Any]:
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [],
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
    }


def _request(body: bytes, path: str) -> Request:
    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": body, "more_body": False}

    return Request(_scope(path), receive)


async def _dispatch(
    body: bytes, path: str = "/v1/execute"
) -> tuple[list[dict[str, Any]], Response, dict[str, Any]]:
    middleware = chassis_middleware.PacketTracingMiddleware(app=None)
    seen: dict[str, Any] = {}

    async def call_next(request: Request) -> Response:
        seen["path"] = request.url.path
        seen["body"] = await request.body()
        return Response(status_code=200)

    with capture_logs() as logs:
        response = await middleware.dispatch(_request(body, path), call_next)
    return logs, response, seen


def _traced(logs: list[dict[str, Any]]) -> dict[str, Any]:
    return next(entry for entry in logs if entry.get("event") == "chassis.packet_traced")


async def test_valid_json_object_traces_action_tenant_and_packet_id() -> None:
    body = json.dumps({"action": "enrich", "tenant": "acme", "packet_id": "p-42"}).encode()
    logs, response, seen = await _dispatch(body)
    entry = _traced(logs)
    assert entry["action"] == "enrich"
    assert entry["tenant"] == "acme"
    assert entry["packet_id"] == "p-42"
    assert response.headers["X-Packet-Id"] == "p-42"
    assert seen["body"] == body


@pytest.mark.parametrize(
    "body",
    [b"not json", b"\xff\xfe\xfd", b"[1, 2, 3]", b"42"],
    ids=["non-json", "non-utf8", "json-array", "json-scalar"],
)
async def test_malformed_body_traces_parse_error_and_passes_original_body(body: bytes) -> None:
    logs, response, seen = await _dispatch(body)
    entry = _traced(logs)
    assert (entry["action"], entry["tenant"], entry["packet_id"]) == (
        "parse_error",
        "parse_error",
        "parse_error",
    )
    assert response.headers["X-Packet-Id"] == "parse_error"
    assert seen["body"] == body


@pytest.mark.parametrize(
    "body",
    [
        b"9" * 4301,
        b'{"value": ' + b"9" * 4301 + b"}",
        b"[" * (sys.getrecursionlimit() + 10) + b"]" * (sys.getrecursionlimit() + 10),
    ],
    ids=["oversized-int", "oversized-int-in-object", "deep-nesting"],
)
async def test_rem_oversized_int_and_deep_nesting_trace_parse_error(body: bytes) -> None:
    logs, response, seen = await _dispatch(body)
    entry = _traced(logs)
    assert (entry["action"], entry["tenant"], entry["packet_id"]) == (
        "parse_error",
        "parse_error",
        "parse_error",
    )
    assert response.headers["X-Packet-Id"] == "parse_error"
    assert seen["body"] == body


async def test_non_execute_path_is_not_parsed() -> None:
    body = b'{"action": "enrich", "tenant": "acme", "packet_id": "p-42"}'
    logs, response, seen = await _dispatch(body, path="/health")
    assert seen["path"] == "/health"
    assert seen["body"] == body
    assert not any(entry.get("event") == "chassis.packet_traced" for entry in logs)
    assert response.headers.get("X-Packet-Id") is None
    assert response.headers.get("X-Trace-Latency-Ms") is None


def _exception_names(handler: ast.ExceptHandler) -> set[str]:
    names: set[str] = set()
    nodes = [*handler.type.elts] if isinstance(handler.type, ast.Tuple) else [handler.type]
    for node in nodes:
        if node is None:
            continue
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(f"{_qualname(node.value)}.{node.attr}")
        else:
            raise AssertionError(f"unexpected exception type node: {node!r}")
    return names


def _qualname(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_qualname(node.value)}.{node.attr}"
    raise AssertionError(f"unexpected exception qualname node: {node!r}")


def test_except_clause_handles_exactly_the_three_parse_error_types() -> None:
    module = ast.parse(MIDDLEWARE.read_text(encoding="utf-8"))
    handlers = [node for node in ast.walk(module) if isinstance(node, ast.ExceptHandler)]
    assert len(handlers) == 1, "chassis/middleware.py must keep exactly one except clause"
    assert _exception_names(handlers[0]) == {
        "ValueError",
        "RecursionError",
        "UnicodeDecodeError",
        "AttributeError",
    }

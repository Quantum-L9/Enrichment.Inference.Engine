"""TASK-001: narrow two broad ``except`` handlers without changing behaviour.

* ``tools/audit_engine.py`` Rule 5 catches ``yaml.YAMLError``, ``OSError`` and
  ``UnicodeDecodeError`` and records an audit finding naming the unreadable
  file through the audit's result mechanism instead of a bare ``continue``.
* ``chassis/middleware.py`` catches ``json.JSONDecodeError``,
  ``UnicodeDecodeError`` and ``AttributeError``, keeping the ``parse_error``
  labels and identical behaviour for every malformed body handled before.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from starlette.requests import Request
from starlette.responses import Response
from structlog.testing import capture_logs

from chassis import middleware as chassis_middleware
from tools import audit_engine

pytestmark = pytest.mark.unit


# ── audit engine: unreadable YAML is recorded, not silently skipped ───────────


def test_malformed_yaml_records_a_finding_naming_the_file(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    broken = kb_dir / "broken.yaml"
    broken.write_text("a: [1, 2")
    monkeypatch.setattr(audit_engine, "REPO_ROOT", tmp_path)

    result = audit_engine.AuditResult()
    audit_engine.check_naming([], result)

    findings = [f for f in result.findings if f.rule == 5]
    assert findings
    assert any("broken.yaml" in f.message and "broken.yaml" in f.file for f in findings)


# ── chassis middleware: parse_error keeps its labels and behaviour ─────────────


def _scope() -> dict[str, Any]:
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/v1/execute",
        "raw_path": b"/v1/execute",
        "query_string": b"",
        "root_path": "",
        "headers": [],
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
    }


def _request(body: bytes) -> Request:
    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": body, "more_body": False}

    return Request(_scope(), receive)


async def _trace(body: bytes) -> tuple[list[dict[str, Any]], Response]:
    middleware = chassis_middleware.PacketTracingMiddleware(app=None)

    async def call_next(request: Request) -> Response:
        return Response(status_code=200)

    with capture_logs() as logs:
        response = await middleware.dispatch(_request(body), call_next)
    return logs, response


def _traced(logs: list[dict[str, Any]]) -> dict[str, Any]:
    return next(entry for entry in logs if entry["event"] == "chassis.packet_traced")


async def test_non_json_body_traces_parse_error() -> None:
    logs, response = await _trace(b"not json")
    entry = _traced(logs)
    assert response.headers["X-Packet-Id"] == "parse_error"
    assert (entry["action"], entry["tenant"], entry["packet_id"]) == (
        "parse_error",
        "parse_error",
        "parse_error",
    )


async def test_non_utf8_body_traces_parse_error() -> None:
    logs, _ = await _trace(b"\xff\xfe\xfd")
    entry = _traced(logs)
    assert (entry["action"], entry["tenant"], entry["packet_id"]) == (
        "parse_error",
        "parse_error",
        "parse_error",
    )


async def test_json_array_body_traces_parse_error() -> None:
    logs, _ = await _trace(b"[1, 2, 3]")
    entry = _traced(logs)
    assert (entry["action"], entry["tenant"], entry["packet_id"]) == (
        "parse_error",
        "parse_error",
        "parse_error",
    )


async def test_valid_body_traces_action_tenant_packet_id() -> None:
    body = json.dumps({"action": "enrich", "tenant": "acme", "packet_id": "p-42"}).encode()
    logs, response = await _trace(body)
    entry = _traced(logs)
    assert entry["action"] == "enrich"
    assert entry["tenant"] == "acme"
    assert entry["packet_id"] == "p-42"
    assert response.headers["X-Packet-Id"] == "p-42"

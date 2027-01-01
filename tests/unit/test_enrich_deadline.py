"""`enrich` ends inside the time its caller waits, as `converge` does.

The caller's own timer is the packet's ``header.timeout_ms``. A provider call that is
still running when it fires is paid for and its answer reaches nobody. The provider here
is a stand-in behind the real HTTP transport: it takes as long as a case says, and gives
up when the client's read timeout is over, as a socket would.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from constellation_node_sdk import NodeRuntimeConfig, create_node_app
from constellation_node_sdk.runtime.handlers import clear_handlers, register_handler
from constellation_node_sdk.transport import create_transport_packet
from constellation_node_sdk.transport.provenance import RoutingProvenance
from fastapi.testclient import TestClient
from structlog.testing import capture_logs

from app.core.config import Settings
from app.engines import enrichment_orchestrator as orch
from app.engines import handlers
from app.models.schemas import EnrichRequest, EnrichResponse
from app.services.perplexity_client import RequestDeadlineError
from app.services.providers import transport
from app.services.request_deadline import (
    PROVIDER_ATTEMPT_CAP_SECONDS,
    Deadline,
    deadline_scope,
)

pytestmark = [pytest.mark.unit]

NODE = "enrichment-engine"
PRIMARY = "api.openai.com"
FALLBACK = "api.deepseek.com"
PAYLOAD: dict[str, Any] = {
    "entity": {"id": "res.partner:7", "name": "Acme Plastics"},
    "object_type": "Account",
    "objective": "enrich",
    "schema": {"industry": "string", "employee_count": "integer"},
    "max_variations": 3,
}
COMPLETE = {"confidence": 0.9, "industry": "Recycling", "employee_count": 120}
PARTIAL = {"confidence": 0.9, "industry": "Recycling"}


class SlowProvider:
    """Answers after `seconds`, or times out the way a socket read does."""

    def __init__(self, seconds: float, reply: dict[str, Any]) -> None:
        self.seconds = seconds
        self.reply = reply
        self.hosts: list[str] = []
        self.timeouts: list[float] = []
        self.running = 0
        self._lock = threading.Lock()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        allowed = request.extensions["timeout"]["read"]
        with self._lock:
            self.hosts.append(request.url.host)
            self.timeouts.append(allowed)
            self.running += 1
        try:
            time.sleep(min(self.seconds, allowed))
            if self.seconds > allowed:
                raise httpx.ReadTimeout("no answer yet", request=request)
        finally:
            with self._lock:
                self.running -= 1
        return httpx.Response(
            200,
            json={
                "model": json.loads(request.content)["model"],
                "choices": [{"message": {"content": json.dumps(self.reply)}}],
                "usage": {"prompt_tokens": 300, "completion_tokens": 100, "total_tokens": 400},
            },
        )


class _KB:
    def resolve(self, **_: Any) -> dict[str, Any]:
        return {"context_text": "", "content_hash": "h", "fragment_ids": [], "kb_files": []}


@pytest.fixture
def saved(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """The live handler and transport; only the side effects are replaced."""
    settings = Settings(
        _env_file=None,
        l9_environment="test",
        l9_enrichment_provider="openai",
        l9_enrichment_fallback_providers=["deepseek_flash"],
        openai_api_key="oa-test",
        deepseek_api_key="ds-test",
    )
    results: list[dict[str, Any]] = []

    async def persist(_tenant: str, _payload: Any, result: dict[str, Any], *_: Any, **__: Any):
        results.append(result)

    transport.reset_breakers()
    monkeypatch.setattr(handlers, "_kb", _KB())
    monkeypatch.setattr(handlers, "_idem", None)
    monkeypatch.setattr(handlers, "get_settings", lambda: settings)
    monkeypatch.setattr(handlers, "_persist_and_sync", persist)
    return results


def _provider(monkeypatch: pytest.MonkeyPatch, seconds: float, reply: dict[str, Any]):
    provider = SlowProvider(seconds, reply)
    monkeypatch.setattr(transport, "HTTP_TRANSPORT", httpx.MockTransport(provider))
    return provider


def _packet(timeout_ms: int | None) -> Any:
    return SimpleNamespace(header=SimpleNamespace(timeout_ms=timeout_ms))


async def _timed(timeout_ms: int | None) -> tuple[dict[str, Any], float]:
    start = time.monotonic()
    answer = await handlers.handle_enrich("acme", dict(PAYLOAD), _packet(timeout_ms))
    return answer, time.monotonic() - start


async def test_a_slow_provider_is_dropped_in_time_and_nothing_else_is_started(
    monkeypatch: pytest.MonkeyPatch, saved: list[dict[str, Any]]
) -> None:
    """One call was sent. Its retry, the fallback and two more variations were not."""
    provider = _provider(monkeypatch, 30.0, COMPLETE)
    answer, took = await _timed(4_000)
    assert took < 4.0
    assert provider.hosts == [PRIMARY]
    assert provider.running == 0, "no provider call outlives the answer"
    assert (answer["state"], answer["status"]) == ("failed", "failed")
    assert answer["failure_reason"].startswith("request_deadline_exhausted: ")
    assert saved == []
    await asyncio.sleep(1.5)
    assert provider.hosts == [PRIMARY], "nothing starts after the answer either"


async def test_a_usable_first_reply_is_kept_and_the_missing_calls_are_named(
    monkeypatch: pytest.MonkeyPatch, saved: list[dict[str, Any]]
) -> None:
    provider = _provider(monkeypatch, 1.3, PARTIAL)
    answer, took = await _timed(4_000)
    assert took < 4.0
    assert provider.hosts == [PRIMARY]
    assert (answer["state"], answer["fields"]) == ("completed", {"industry": "Recycling"})
    assert answer["feature_vector"]["deadline_cut_calls"] == 2
    assert saved == [answer]


async def test_without_room_for_one_call_none_is_sent(
    monkeypatch: pytest.MonkeyPatch, saved: list[dict[str, Any]]
) -> None:
    provider = _provider(monkeypatch, 0.0, COMPLETE)
    answer, _ = await _timed(2_500)
    assert provider.hosts == []
    assert answer["failure_reason"] == "request_deadline_exhausted_before_provider_call"


@pytest.mark.parametrize("timeout_ms", [None, 60_000])
async def test_a_longer_or_absent_limit_leaves_the_ceiling(
    monkeypatch: pytest.MonkeyPatch, saved: list[dict[str, Any]], timeout_ms: int | None
) -> None:
    provider = _provider(monkeypatch, 0.0, COMPLETE)
    answer, _ = await _timed(timeout_ms)
    assert provider.timeouts == [PROVIDER_ATTEMPT_CAP_SECONDS]
    assert answer["state"] == "completed"
    assert "deadline_cut_calls" not in answer["feature_vector"]


async def test_work_that_ignores_the_deadline_is_cut_before_the_callers_timer(
    monkeypatch: pytest.MonkeyPatch, saved: list[dict[str, Any]]
) -> None:
    async def stuck(*_: Any, **__: Any) -> EnrichResponse:
        await asyncio.sleep(30)
        raise AssertionError("not reached")

    monkeypatch.setattr(handlers, "enrich_entity", stuck)
    answer, took = await _timed(1_000)
    assert took < 0.9
    assert answer["failure_reason"].startswith("request_deadline_exhausted: the run was stopped")
    assert saved == []


async def test_slow_side_effects_neither_hold_the_answer_nor_are_lost(
    monkeypatch: pytest.MonkeyPatch, saved: list[dict[str, Any]]
) -> None:
    _provider(monkeypatch, 0.0, COMPLETE)
    finished = asyncio.Event()

    async def slow_persist(*_: Any, **__: Any) -> None:
        await asyncio.sleep(4.0)
        finished.set()

    monkeypatch.setattr(handlers, "_persist_and_sync", slow_persist)
    answer, took = await _timed(3_500)
    assert took < 3.5
    assert answer["state"] == "completed"
    assert not finished.is_set()
    await asyncio.wait_for(finished.wait(), timeout=3)


async def test_a_side_effect_that_fails_late_is_logged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def failing() -> Any:
        await asyncio.sleep(0.05)
        raise RuntimeError("store refused")

    with capture_logs() as logs:
        await handlers._within_deadline(failing(), Deadline.start(0.0), tenant="acme")
        await asyncio.sleep(0.2)
    events = {entry["event"]: entry for entry in logs}
    assert "handlers.enrich_side_effects_late" in events
    assert events["handlers.enrich_side_effects_failed_late"]["error"] == "store refused"


async def test_a_side_effect_that_fails_in_time_still_fails_the_request(
    monkeypatch: pytest.MonkeyPatch, saved: list[dict[str, Any]]
) -> None:
    _provider(monkeypatch, 0.0, COMPLETE)

    async def refusing(*_: Any, **__: Any) -> None:
        raise ValueError("entity identity required")

    monkeypatch.setattr(handlers, "_persist_and_sync", refusing)
    with pytest.raises(ValueError, match="entity identity required"):
        await _timed(10_000)


async def test_a_lookup_without_time_is_counted_as_cut(saved: list[dict[str, Any]]) -> None:
    settings = Settings(
        _env_file=None,
        l9_environment="test",
        l9_enrichment_lookup_providers=["apollo"],
        l9_apollo_base_url="https://apollo.example",
        l9_apollo_cost_usd_per_call=0.02,
        l9_lookup_asserted_confidence=0.9,
        apollo_api_key="k",
    )
    replies = await orch._collect_lookups(
        EnrichRequest(**PAYLOAD), {}, PAYLOAD["schema"], settings, None, orch.RequestCounter()
    )
    assert [type(reply) for reply in replies] == [RequestDeadlineError]
    with deadline_scope(Deadline.start(1.0)):
        assert orch._deadline_cut_calls(replies) == 1


def test_the_caller_gets_this_answer_and_not_its_own_timeout(
    monkeypatch: pytest.MonkeyPatch, saved: list[dict[str, Any]]
) -> None:
    """Through the real SDK worker, whose own timer runs on the same `timeout_ms`."""
    provider = _provider(monkeypatch, 30.0, COMPLETE)
    config = NodeRuntimeConfig(
        environment="test",
        node_name=NODE,
        service_name=NODE,
        service_version="test",
        dev_mode=True,
        allowed_actions=("enrich",),
    )
    packet = create_transport_packet(
        action="enrich",
        payload=dict(PAYLOAD),
        tenant="acme",
        source_node="gate",
        destination_node=NODE,
        reply_to="gate",
        timeout_ms=4_000,
        provenance=RoutingProvenance(
            origin_kind="gate",
            requested_action="enrich",
            resolved_by_gate=True,
            route_kind="external_ingress",
            original_source_node="client",
        ),
    )
    clear_handlers()
    register_handler("enrich", handlers.handle_enrich)
    try:
        client = TestClient(create_node_app(config=config, auto_register_with_gate=False))
        reply = client.post("/v1/execute", json=packet.model_dump_json_dict())
    finally:
        clear_handlers()
    assert reply.status_code == 200, reply.text
    answer = reply.json()
    assert answer["header"]["packet_type"] == "response"
    assert answer["payload"]["failure_reason"].startswith("request_deadline_exhausted: ")
    assert provider.hosts == [PRIMARY]


async def test_discover_is_bounded_the_same_way(
    monkeypatch: pytest.MonkeyPatch, saved: list[dict[str, Any]]
) -> None:
    provider = _provider(monkeypatch, 30.0, COMPLETE)
    start = time.monotonic()
    answer = await handlers.handle_discover("acme", dict(PAYLOAD), _packet(4_000))
    assert time.monotonic() - start < 4.0
    assert provider.hosts == [PRIMARY]
    assert provider.running == 0
    assert answer["enrichment"]["failure_reason"].startswith("request_deadline_exhausted: ")
    assert answer["schema_proposal"]["new_properties"] == []


async def test_discover_in_time_still_proposes(
    monkeypatch: pytest.MonkeyPatch, saved: list[dict[str, Any]]
) -> None:
    _provider(monkeypatch, 0.0, COMPLETE)
    answer = await handlers.handle_discover("acme", dict(PAYLOAD), _packet(10_000))
    assert answer["enrichment"]["state"] == "completed"
    names = {entry["name"] for entry in answer["schema_proposal"]["new_properties"]}
    assert names == {"industry", "employee_count"}


async def test_a_stopping_service_waits_for_late_side_effects() -> None:
    finished = []

    async def slow(seconds: float) -> Any:
        await asyncio.sleep(seconds)
        finished.append(seconds)

    await handlers._within_deadline(slow(0.2), Deadline.start(0.0), tenant="acme")
    await handlers.drain_late_side_effects()
    assert finished == [0.2]

    await handlers._within_deadline(slow(0.5), Deadline.start(0.0), tenant="acme")
    with capture_logs() as logs:
        await handlers.drain_late_side_effects(0.05)
    assert [entry["count"] for entry in logs] == [1]
    await handlers.drain_late_side_effects()

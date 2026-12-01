"""SCAN-72 L9-PYTHON-BROAD-EXCEPT (#1259, #1261, #1262, #1266, #1268, #1269).

docs/campaigns/last-mile-11-30-26/lanes/SCAN-72-app-alerts.md rule 4: a broad
``except`` stays only where its failure is logged, and no behaviour change hides
an error. Each flagged handler is exercised on its failure path:

* real defects (failure was silent): the loop-state fallback in ``app.main``
  and the availability probes of the Anthropic and OpenAI clients now log;
* non-defects (failure already re-raised or logged): the descriptor tracker,
  the Perplexity breaker wrapper and the inference-rule runner keep exactly
  their behaviour, pinned here.
"""

from __future__ import annotations

import os
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from structlog.testing import capture_logs

pytestmark = pytest.mark.unit


class _BoomError(RuntimeError):
    pass


def _events(logs: list[dict[str, Any]]) -> list[str]:
    return [entry["event"] for entry in logs]


# --- real defects: the failure is now logged --------------------------------


def test_loop_state_fallback_logs_why_redis_state_is_not_used() -> None:
    from app import main

    class _Idem:
        client = object()

    with (
        patch(
            "app.engines.convergence.loop_state.RedisLoopStateStore",
            side_effect=_BoomError("redis store refused"),
        ),
        capture_logs() as logs,
    ):
        store = main._build_loop_state_store(_Idem())
    assert store is not None
    entry = next(e for e in logs if e["event"] == "loop_state_store_fallback")
    assert entry["log_level"] == "warning"
    assert "redis store refused" in entry["error"]


def test_loop_state_without_redis_uses_the_fallback_silently() -> None:
    from app import main

    with capture_logs() as logs:
        store = main._build_loop_state_store(None)
    assert store is not None
    assert "loop_state_store_fallback" not in _events(logs)


class _RaisingClient:
    def __init__(self, *_: Any, **__: Any) -> None:
        pass

    async def __aenter__(self) -> _RaisingClient:
        return self

    async def __aexit__(self, *_: Any) -> None:
        return None

    async def post(self, *_: Any, **__: Any) -> Any:
        raise httpx.ConnectError("provider unreachable")

    async def get(self, *_: Any, **__: Any) -> Any:
        raise httpx.ConnectError("provider unreachable")


@pytest.mark.parametrize(
    ("module", "cls", "event"),
    [
        ("app.services.anthropic_client", "AnthropicClient", "anthropic_availability_check_failed"),
        ("app.services.openai_client", "OpenAIClient", "openai_availability_check_failed"),
    ],
)
async def test_availability_probe_failure_is_logged_and_reports_unavailable(
    module: str, cls: str, event: str
) -> None:
    import importlib

    mod = importlib.import_module(module)
    client = mod.__dict__[cls].__new__(mod.__dict__[cls])
    client._availability_cache = None
    client._model = "test-model"
    with (
        patch.object(mod.httpx, "AsyncClient", _RaisingClient),
        patch.object(mod.__dict__[cls], "_client_kwargs", lambda self: {}),
        capture_logs() as logs,
    ):
        assert await client.is_available() is False
    entry = next(e for e in logs if e["event"] == event)
    assert entry["log_level"] == "warning"
    assert entry["error_type"] == "ConnectError"


# --- non-defects: behaviour pinned -------------------------------------------


def test_descriptor_tracker_closes_and_reraises_when_tracking_fails() -> None:
    from app.services import domain_spec_workflow as workflow

    class _Refusing(list[int]):
        def append(self, value: int) -> None:
            raise _BoomError("cannot track")

    read_fd, write_fd = os.pipe()
    try:
        with pytest.raises(_BoomError):
            workflow._track_descriptor(_Refusing(), read_fd)
        with pytest.raises(OSError):
            os.fstat(read_fd)  # closed by the tracker, not leaked
    finally:
        os.close(write_fd)


def test_descriptor_tracker_registers_on_success() -> None:
    from app.services import domain_spec_workflow as workflow

    tracked: list[int] = []
    read_fd, write_fd = os.pipe()
    try:
        assert workflow._track_descriptor(tracked, read_fd) == read_fd
        assert tracked == [read_fd]
    finally:
        os.close(read_fd)
        os.close(write_fd)


async def test_perplexity_wrapper_counts_logs_and_reraises_a_provider_error() -> None:
    from app.services import perplexity_client

    class _Breaker:
        failures = 0
        successes = 0

        def allow(self) -> bool:
            return True

        def record_failure(self) -> None:
            self.failures += 1

        def record_success(self) -> None:
            self.successes += 1

    breaker = _Breaker()
    with (
        patch.object(perplexity_client, "_sync_call", side_effect=_BoomError("provider down")),
        capture_logs() as logs,
        pytest.raises(_BoomError),
    ):
        await perplexity_client.query_perplexity(
            {"model": "m"}, "key", breaker=breaker, timeout=1.0
        )
    assert (breaker.failures, breaker.successes) == (1, 0)
    entry = next(e for e in logs if e["event"] == "perplexity_call_failed")
    assert entry["error_type"] == "_BoomError"


def test_a_raising_inference_rule_is_logged_and_yields_no_result(
    caplog: pytest.LogCaptureFixture,
) -> None:
    from app.services import inference_rule_registry as registry

    def _raising(entity: Any, context: Any) -> Any:
        raise _BoomError("rule bug")

    with (
        patch.object(registry, "get_rule", return_value=_raising),
        caplog.at_level("ERROR", logger=registry.logger.name),
    ):
        assert registry.execute_rule("scan72-rule", {}, object()) is None
    assert any("scan72-rule" in r.getMessage() for r in caplog.records)
    assert any(r.exc_info for r in caplog.records)

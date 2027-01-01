"""WU-20 / F-023: the provider circuit breaker is fed, configurable, and probes once."""

from __future__ import annotations

import asyncio
import contextlib
from types import SimpleNamespace
from typing import Any

import httpx
import perplexity
import pytest

from app.services import circuit_breaker as cb_module
from app.services import perplexity_client
from app.services.circuit_breaker import CircuitBreaker
from app.services.request_deadline import Deadline, deadline_scope


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> _Clock:
    c = _Clock()
    monkeypatch.setattr(cb_module.time, "monotonic", c)
    return c


def _trip(breaker: CircuitBreaker) -> None:
    for _ in range(breaker.failure_threshold):
        breaker.record_failure()


def test_opens_after_threshold_consecutive_failures(clock: _Clock) -> None:
    breaker = CircuitBreaker(failure_threshold=3, cooldown=10)
    breaker.record_failure()
    breaker.record_failure()
    assert breaker.allow() is True
    breaker.record_failure()
    assert breaker.state == "open"
    assert breaker.allow() is False


def test_success_resets_the_consecutive_count(clock: _Clock) -> None:
    breaker = CircuitBreaker(failure_threshold=3, cooldown=10)
    breaker.record_failure()
    breaker.record_failure()
    breaker.record_success()
    breaker.record_failure()
    breaker.record_failure()
    assert breaker.state == "closed"


def test_stays_closed_to_traffic_until_cooldown(clock: _Clock) -> None:
    breaker = CircuitBreaker(failure_threshold=2, cooldown=10)
    _trip(breaker)
    clock.now += 9
    assert breaker.allow() is False
    clock.now += 2
    assert breaker.allow() is True
    assert breaker.state == "half_open"


def test_half_open_admits_exactly_one_probe(clock: _Clock) -> None:
    breaker = CircuitBreaker(failure_threshold=2, cooldown=10)
    _trip(breaker)
    clock.now += 11
    admitted = [breaker.allow() for _ in range(5)]
    assert admitted == [True, False, False, False, False]


def test_probe_success_closes(clock: _Clock) -> None:
    breaker = CircuitBreaker(failure_threshold=2, cooldown=10)
    _trip(breaker)
    clock.now += 11
    assert breaker.allow() is True
    breaker.record_success()
    assert breaker.state == "closed"
    assert all(breaker.allow() for _ in range(3))


def test_probe_failure_reopens_for_a_fresh_cooldown(clock: _Clock) -> None:
    breaker = CircuitBreaker(failure_threshold=2, cooldown=10)
    _trip(breaker)
    clock.now += 11
    assert breaker.allow() is True
    breaker.record_failure()
    assert breaker.state == "open"
    clock.now += 5
    assert breaker.allow() is False


def test_unreported_probe_does_not_wedge_half_open(clock: _Clock) -> None:
    breaker = CircuitBreaker(failure_threshold=2, cooldown=10)
    _trip(breaker)
    clock.now += 11
    assert breaker.allow() is True
    clock.now += 5
    assert breaker.allow() is False
    clock.now += 6
    assert breaker.allow() is True
    assert breaker.allow() is False


def test_from_settings_reads_cb_configuration() -> None:
    breaker = CircuitBreaker.from_settings(
        SimpleNamespace(cb_failure_threshold=7, cb_cooldown_seconds=42)
    )
    assert breaker.failure_threshold == 7
    assert breaker.cooldown == 42


def test_orchestrator_breaker_uses_cb_env(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import Settings

    monkeypatch.setenv("CB_FAILURE_THRESHOLD", "3")
    monkeypatch.setenv("CB_COOLDOWN_SECONDS", "9")
    breaker = CircuitBreaker.from_settings(Settings())
    assert (breaker.failure_threshold, breaker.cooldown) == (3, 9)


def _sonar() -> perplexity_client.SonarResponse:
    return perplexity_client.SonarResponse(data={}, tokens_used=1, citations=[], model="sonar")


def test_provider_failures_feed_the_breaker(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_: Any) -> perplexity_client.SonarResponse:
        raise ConnectionError("provider down")

    monkeypatch.setattr(perplexity_client, "_sync_call", boom)
    breaker = CircuitBreaker(failure_threshold=2, cooldown=60)

    for _ in range(2):
        with pytest.raises(ConnectionError):
            asyncio.run(perplexity_client.query_perplexity({}, "k", breaker=breaker))

    assert breaker.state == "open"
    with pytest.raises(RuntimeError, match="circuit_open"):
        asyncio.run(perplexity_client.query_perplexity({}, "k", breaker=breaker))


def test_provider_success_feeds_the_breaker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(perplexity_client, "_sync_call", lambda *_: _sonar())
    breaker = CircuitBreaker(failure_threshold=2, cooldown=60)
    breaker.record_failure()

    asyncio.run(perplexity_client.query_perplexity({}, "k", breaker=breaker))

    assert breaker.failures == 0
    assert breaker.state == "closed"


def test_cancellation_is_not_a_provider_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """A request deadline cancelling sibling variations says nothing about the provider."""

    def slow(*_: Any) -> perplexity_client.SonarResponse:
        import time

        time.sleep(0.2)
        return _sonar()

    monkeypatch.setattr(perplexity_client, "_sync_call", slow)
    breaker = CircuitBreaker(failure_threshold=1, cooldown=60)

    async def cancel_it() -> None:
        task = asyncio.ensure_future(perplexity_client.query_perplexity({}, "k", breaker=breaker))
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancel_it())
    assert breaker.failures == 0
    assert breaker.state == "closed"


# ── EIE's own request deadline is not a provider failure ─────────────────────

_REQUEST = httpx.Request("POST", "https://provider.test/chat/completions")


class _ScriptedSDK:
    """Stands in for the Perplexity client; each call raises the next error."""

    def __init__(self, *errors: Exception) -> None:
        self.errors = list(errors)
        self.timeouts: list[float] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def with_options(self, *, timeout: float, max_retries: int) -> _ScriptedSDK:
        self.timeouts.append(timeout)
        return self

    def _create(self, **_: Any) -> Any:
        raise self.errors.pop(0)


def _timed_out() -> perplexity.APITimeoutError:
    return perplexity.APITimeoutError(request=_REQUEST)


def _http_503() -> perplexity.APIStatusError:
    response = httpx.Response(503, request=_REQUEST)
    return perplexity.InternalServerError("unavailable", response=response, body=None)


def _failures_after(
    monkeypatch: pytest.MonkeyPatch, sdk: _ScriptedSDK, budget: float | None
) -> int:
    """The breaker's failure count after one call that produced no answer."""
    monkeypatch.setattr(perplexity_client, "_get_client", lambda _key: sdk)
    monkeypatch.setattr(perplexity_client, "_sleep_within_deadline", lambda _backoff: True)
    breaker = CircuitBreaker(failure_threshold=5, cooldown=60)
    scope = deadline_scope(Deadline.start(budget)) if budget else contextlib.nullcontext()
    with scope, pytest.raises((TimeoutError, perplexity.PerplexityError)):
        asyncio.run(perplexity_client.query_perplexity({}, "k", breaker=breaker))
    return breaker.failures


def test_an_attempt_cut_short_by_the_deadline_is_not_counted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sdk = _ScriptedSDK(_timed_out())
    assert _failures_after(monkeypatch, sdk, budget=8.0) == 0
    assert sdk.timeouts[0] < perplexity_client.FULL_PROVIDER_ATTEMPT_SECONDS


def test_an_attempt_the_deadline_left_no_room_for_is_not_counted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sdk = _ScriptedSDK()
    assert _failures_after(monkeypatch, sdk, budget=2.5) == 0
    assert sdk.timeouts == [], "no request was sent"


@pytest.mark.parametrize("budget", [None, 60.0])
def test_a_provider_that_used_its_whole_attempt_is_counted(
    monkeypatch: pytest.MonkeyPatch, budget: float | None
) -> None:
    assert _failures_after(monkeypatch, _ScriptedSDK(_timed_out()), budget) == 1


@pytest.mark.parametrize("budget", [None, 8.0])
def test_a_5xx_is_counted_whatever_the_deadline(
    monkeypatch: pytest.MonkeyPatch, budget: float | None
) -> None:
    sdk = _ScriptedSDK(_http_503(), _http_503(), _http_503())
    assert _failures_after(monkeypatch, sdk, budget) == 1


def test_a_5xx_before_the_deadline_cut_the_retry_is_counted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _failures_after(monkeypatch, _ScriptedSDK(_http_503(), _timed_out()), 8.0) == 1


def test_overlapping_healthy_runs_do_not_open_the_breaker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Many runs whose last variations started late must not lock out the next user."""
    monkeypatch.setattr(perplexity_client, "_get_client", lambda _key: _ScriptedSDK(_timed_out()))
    breaker = CircuitBreaker(failure_threshold=5, cooldown=60)
    for _ in range(6):
        with deadline_scope(Deadline.start(5.0)), pytest.raises(TimeoutError):
            asyncio.run(perplexity_client.query_perplexity({}, "k", breaker=breaker))
    assert breaker.state == "closed"

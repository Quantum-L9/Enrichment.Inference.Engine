"""
Perplexity Client v2.0 — SDK-backed async adapter.

Replaces raw httpx calls with the official Perplexity SDK while
preserving the exact SonarResponse / query_perplexity interface
consumed by enrichment_orchestrator.py.

Changes from v1:
  - httpx.AsyncClient → perplexity.Perplexity SDK
  - Typed access to citations, search_results, usage
  - asyncio.to_thread() bridge for async compatibility
  - Singleton client with lazy init (connection pooling)
  - Retry with backoff built into _sync_call

Retry ownership
---------------
EIE is the sole retry owner. The SDK ships `max_retries=2`, so an unconfigured
client turns each EIE attempt into three HTTP requests; every call here is made
through `with_options(max_retries=0)` to collapse that hidden tree.

Timeout ownership
-----------------
The SDK default is `Timeout(connect=5.0, read=900, ...)` — fifteen minutes, far
past any caller budget. The `timeout` argument is applied to the actual
`chat.completions.create()` request, and both it and the retry loop are bounded
by the shared request deadline when one is installed.

Dependencies: pip install perplexityai
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NoReturn

import structlog
from perplexity import APITimeoutError, Perplexity, PerplexityError

from ..core.config import get_settings
from ..core.sonar_clamp import clamp_from, clamp_payload
from .providers.spend import count_request
from .request_deadline import (
    PROVIDER_ATTEMPT_CAP_SECONDS,
    current_deadline,
    provider_attempt_timeout,
)

logger = structlog.get_logger("perplexity_client")

# ── Response contract (unchanged from v1) ──────────────────


@dataclass
class SonarResponse:
    """Immutable response from a single Sonar API call."""

    data: dict[str, Any]
    tokens_used: int
    citations: list[str] = field(default_factory=list)
    search_results: list[dict] = field(default_factory=list)
    model: str = ""
    latency_ms: int = 0
    # P1 (app/services/providers): which provider answered and, where the vendor
    # reports it, the input/output split and list-price cost. Perplexity replies
    # keep the defaults; their cost stays with the converge tracker and the sweep
    # ledger's flat rate.
    provider: str = "perplexity"
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cost_usd: float | None = None


# ── Singleton client ───────────────────────────────────────

_clients: dict[str, Perplexity] = {}


def _capture_provider_exchange(payload: dict[str, Any], response: SonarResponse) -> None:
    """Write the provider request and reply when a test capture directory is set.

    The API key is not part of the chat payload and is never written. Unset
    ``L9_PROVIDER_CAPTURE_DIR`` leaves the call with no extra file.
    """
    directory = os.environ.get("L9_PROVIDER_CAPTURE_DIR", "").strip()
    if not directory:
        return
    try:
        path = Path(directory)
        path.mkdir(parents=True, exist_ok=True)
        safe_payload = {
            key: value
            for key, value in payload.items()
            if key.lower() not in {"api_key", "authorization"}
        }
        record = {
            "captured_at": datetime.now(tz=UTC).isoformat(),
            "request": safe_payload,
            "response": {
                "model": response.model,
                "tokens_used": response.tokens_used,
                "latency_ms": response.latency_ms,
                "data": response.data,
                "citations": response.citations,
            },
        }
        stamp = f"{time.time_ns()}"
        target = path / f"{stamp}.json"
        target.write_text(json.dumps(record, indent=2, default=str) + "\n", encoding="utf-8")
    except OSError as exc:
        # Capture is optional. A full or unwritable directory must not look
        # like a failed provider call, or the retry loop will pay for it again.
        logger.warning("provider_capture_failed", error_type=type(exc).__name__)


def _get_client(api_key: str) -> Perplexity:
    """Pooled client with SDK auto-retry disabled — EIE owns retries."""
    if api_key not in _clients:
        _clients[api_key] = Perplexity(api_key=api_key, max_retries=0)
        logger.info("client_initialized", sdk_max_retries=0)
    return _clients[api_key]


# ── Sync core (runs in thread) ─────────────────────────────

_RETRY_STATUS = {429, 500, 502, 503}
_MAX_RETRIES = 3


_THINK_CLOSE = "</think>"
_FENCE = re.compile(r"^(`{3,}|~{3,})")


def _json_text(content: Any) -> Any:
    """The JSON part of a Sonar reply sent with response_format "text".

    A reasoning model may lead with a <think>...</think> section, and any model
    may wrap the JSON in a Markdown code fence. Both are removed; anything else
    is returned unchanged for json.loads to accept or reject.
    """
    if not isinstance(content, str):
        return content
    text = content.strip()
    if text.startswith("<think>") and _THINK_CLOSE in text:
        text = text.split(_THINK_CLOSE, 1)[1].strip()
    lines = text.splitlines()
    if len(lines) >= 2:
        opening = _FENCE.match(lines[0])
        closing = lines[-1].strip()
        if opening:
            fence = opening.group(1)
            # CommonMark: the closing fence uses the same character, at least as long.
            if closing and set(closing) == {fence[0]} and len(closing) >= len(fence):
                text = "\n".join(lines[1:-1]).strip()
    return text


def _parse_completion(completion: Any, payload: dict[str, Any], start: float) -> SonarResponse:
    """Build a SonarResponse from a successful SDK completion object."""
    latency = int((time.monotonic() - start) * 1000)
    tokens = completion.usage.total_tokens if completion.usage else 0
    content = completion.choices[0].message.content
    try:
        data = json.loads(_json_text(content))
    except (json.JSONDecodeError, TypeError):
        data = {"_raw": content}
    return SonarResponse(
        data=data,
        tokens_used=tokens,
        citations=getattr(completion, "citations", []) or [],
        search_results=getattr(completion, "search_results", []) or [],
        model=completion.model or payload.get("model", ""),
        latency_ms=latency,
    )


def _should_retry_perplexity(exc: PerplexityError, attempt: int, backoff: float) -> bool:
    """Return True and log if the PerplexityError is retryable and attempts remain."""
    status = getattr(exc, "status_code", 0)
    if status in _RETRY_STATUS and attempt < _MAX_RETRIES - 1:
        logger.warning("retrying", status=status, attempt=attempt + 1, backoff=backoff)
        return True
    return False


class RequestDeadlineError(TimeoutError):
    """EIE's own request deadline ended the call; it says nothing about the provider.

    A circuit breaker must not count it: overlapping runs with a healthy
    provider would otherwise open the breaker for every other user.
    """


def _raise_if_out_of_time(error: Exception, attempt_timeout: float, *, first: bool) -> None:
    """Raise when a timed-out attempt ended because the request's time was over.

    An attempt that got less than a full one says nothing about the provider
    (`RequestDeadlineError`). Where a call may use the whole time, a longer one that
    timed out also ended the run, and the breaker still counts it (`TimeoutError`).
    """
    deadline = current_deadline()
    if deadline is None:
        return
    if first and attempt_timeout < PROVIDER_ATTEMPT_CAP_SECONDS:
        raise RequestDeadlineError("provider attempt cut short by the request deadline") from error
    if deadline.whole_time:
        raise TimeoutError("no provider answer in the time the request had left") from error


def _raise_without_retry(error: Exception) -> NoReturn:
    """A retry was due and there is no time for it: say so where the run reports it."""
    deadline = current_deadline()
    if deadline is not None and deadline.whole_time:
        raise TimeoutError(f"no time left for a retry after: {error}") from error
    raise error


def _next_attempt_timeout(fallback: float, *, further: bool = False) -> float | None:
    """Timeout for the next attempt, or None when the deadline leaves no room."""
    return provider_attempt_timeout(fallback, further=further)


def _sleep_within_deadline(backoff: float) -> bool:
    """Sleep before a retry only if the shared deadline can still absorb it.

    Returns False when the wait would consume the response reserve, in which
    case the caller must stop retrying rather than sleep into the caller's
    timeout.
    """
    deadline = current_deadline()
    if deadline is None:
        time.sleep(backoff)
        return True
    usable = deadline.remaining_for_work() - deadline.further_minimum
    if usable <= 0 or (deadline.whole_time and usable < backoff):
        return False
    time.sleep(min(backoff, usable))
    return not deadline.expired()


def _sync_call(payload: dict[str, Any], api_key: str, timeout: float) -> SonarResponse:
    """Blocking SDK call with retry. Executed via asyncio.to_thread().

    `timeout` is the effective transport timeout for one attempt, already
    derived from the shared request deadline by the caller. It is applied to
    the real `chat.completions.create()` request; `max_retries=0` keeps this
    loop the only retry owner.
    """
    client = _get_client(api_key)
    start = time.monotonic()
    last_err: Exception | None = None
    backoff = 1.0

    for attempt in range(_MAX_RETRIES):
        # E5: never start an attempt the remaining budget cannot accommodate.
        attempt_timeout = _next_attempt_timeout(timeout, further=attempt > 0)
        if attempt_timeout is None:
            logger.warning(
                "provider_attempt_skipped_deadline",
                attempt=attempt,
                elapsed_ms=int((time.monotonic() - start) * 1000),
            )
            # After a real provider failure the breaker still counts this call.
            error = RequestDeadlineError if last_err is None else TimeoutError
            raise error(
                "provider attempt skipped: remaining request budget below reserve"
            ) from last_err

        # C-K1: one count per request sent, retries included.
        count_request("perplexity")
        try:
            completion = client.with_options(
                timeout=attempt_timeout,
                max_retries=0,
            ).chat.completions.create(**payload)
            parsed = _parse_completion(completion, payload, start)
            _capture_provider_exchange(payload, parsed)
            return parsed

        except PerplexityError as e:
            if isinstance(e, APITimeoutError):
                _raise_if_out_of_time(e, attempt_timeout, first=last_err is None)
            last_err = e
            if not _should_retry_perplexity(e, attempt, backoff):
                raise
            if not _sleep_within_deadline(backoff):
                _raise_without_retry(e)
            backoff *= 2

        except Exception as e:
            last_err = e
            if attempt >= _MAX_RETRIES - 1:
                raise
            if not _sleep_within_deadline(backoff):
                _raise_without_retry(e)
            backoff *= 2

    if last_err is None:  # only reachable when _MAX_RETRIES < 1
        raise RuntimeError("perplexity call made no attempt")
    raise last_err


# ── Async interface (unchanged signature from v1) ──────────


async def query_perplexity(
    payload: dict[str, Any],
    api_key: str,
    breaker=None,
    timeout: float = 60,
) -> SonarResponse:
    """
    Async Sonar API call — drop-in replacement for v1.

    Parameters match enrichment_orchestrator.py expectations exactly:
      payload : dict ready for chat.completions.create(**payload)
      api_key : Perplexity API key
      breaker : CircuitBreaker instance (optional)
      timeout : seconds — applied to the real SDK request, and further
                narrowed by the shared request deadline when one is installed

    The blocking SDK call runs on a worker thread, so an outer asyncio timeout
    can always fire. A cancelled `to_thread` does not stop the thread's network
    work, which is why the transport timeout above is mandatory rather than
    merely defensive.
    """
    if breaker and not breaker.allow():
        raise RuntimeError("circuit_open")

    # D11: the one place every Perplexity request passes. The operator's spend
    # clamp pins model and search context here, whatever built the payload.
    clamp = clamp_from(get_settings())
    if clamp.active:
        payload = clamp_payload(payload, clamp)
    logger.info(
        "perplexity_request_effective",
        model=payload.get("model"),
        search_context_size=(payload.get("web_search_options") or {}).get("search_context_size"),
        clamped=clamp.active,
    )

    if breaker is None:
        return await asyncio.to_thread(_sync_call, payload, api_key, timeout)
    try:
        result = await asyncio.to_thread(_sync_call, payload, api_key, timeout)
    except RequestDeadlineError:
        # Not a provider failure: EIE ran out of its own time.
        logger.warning("perplexity_call_ended_by_deadline")
        raise
    except Exception as exc:
        # Provider errors, including a transport timeout after a full attempt.
        # Cancellation (asyncio.CancelledError, a BaseException) is NOT counted:
        # one request's deadline cancelling its sibling variations says nothing
        # about provider health, and counting it let a single slow request open
        # the breaker for the whole worker.
        logger.warning("perplexity_call_failed", error_type=type(exc).__name__)
        breaker.record_failure()
        raise
    breaker.record_success()
    return result

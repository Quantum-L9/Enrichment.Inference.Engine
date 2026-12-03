"""Egress for every non-Perplexity llm provider (P1, D14).

Perplexity keeps its own egress (``perplexity_client.query_perplexity``: its SDK, its
retry loop and the D11 Sonar clamp). Every other chat provider goes through
:func:`query_llm`, which keeps the same contract:

* EIE is the only retry owner: up to ``_MAX_RETRIES`` attempts, retrying on
  429/500/502/503 and on transport errors, with backoff bounded by the shared
  request deadline (``request_deadline``). Other 4xx answers are not retried.
* Each attempt's timeout is taken from what remains of that deadline.
* Each provider has its own circuit breaker, so one vendor's outage never opens
  another's.
* The operator's generic model clamp (``L9_PROVIDER_MODEL_CLAMPS``) is applied
  here, the one place these requests pass.
* A reply that is not JSON is kept as ``{"_raw": text}``: a failed variation, the
  same as a non-JSON Perplexity reply, never a fallback trigger.

Request bodies are translated from the Perplexity-shaped payload ``build_prompt``
returns. Perplexity-only keys (search options, filters, ``disable_search``,
Sonar's ``response_format``) are dropped, and each vendor's JSON mode is set
instead.

The API key is sent in a header and never logged or captured.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import httpx
import structlog

from ..circuit_breaker import CircuitBreaker
from ..perplexity_client import (
    SonarResponse,
    _json_text,
    _next_attempt_timeout,
    _sleep_within_deadline,
)
from .catalog import (
    ANTHROPIC,
    DEEPSEEK_FLASH,
    DEEPSEEK_PRO,
    OPENAI,
    PROVIDERS,
    provider_model,
    reply_cost_usd,
)

logger = structlog.get_logger("provider_transport")

OPENAI_BASE = "https://api.openai.com/v1"
DEEPSEEK_BASE = "https://api.deepseek.com"
ANTHROPIC_BASE = "https://api.anthropic.com"
# The version the retired app/services/anthropic_client.py sent (P1).
ANTHROPIC_VERSION = "2023-06-01"

_RETRY_STATUS = frozenset({429, 500, 502, 503})
_MAX_RETRIES = 3

# Test seam: an httpx transport (httpx.MockTransport) used instead of the network.
HTTP_TRANSPORT: httpx.BaseTransport | None = None

_breakers: dict[str, CircuitBreaker] = {}


class ProviderError(Exception):
    """A provider call that produced no reply."""

    def __init__(self, provider: str, message: str, status_code: int = 0) -> None:
        super().__init__(f"{provider}: {message}")
        self.provider = provider
        self.status_code = status_code


def breaker_for(name: str, settings: Any) -> CircuitBreaker:
    """The provider's own breaker, built once per process."""
    if name not in _breakers:
        _breakers[name] = CircuitBreaker.from_settings(settings)
    return _breakers[name]


def reset_breakers() -> None:
    """Forget every provider breaker (tests)."""
    _breakers.clear()


def _vendor_messages(payload: dict[str, Any]) -> list[dict[str, str]]:
    return [
        {"role": str(m.get("role", "user")), "content": str(m.get("content", ""))}
        for m in payload.get("messages", [])
        if isinstance(m, dict)
    ]


def build_request(
    name: str, payload: dict[str, Any], model: str, api_key: str, settings: Any
) -> tuple[str, dict[str, str], dict[str, Any]]:
    """(url, headers, body) for one chat request to `name`."""
    max_tokens = int(payload.get("max_tokens") or 4000)
    messages = _vendor_messages(payload)
    if name == ANTHROPIC:
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        turns = [m for m in messages if m["role"] != "system"]
        # A trailing assistant turn would be read as a prefill of the answer;
        # fold any assistant context into the user turn instead.
        context = [m["content"] for m in turns if m["role"] == "assistant"]
        user = "\n\n".join(m["content"] for m in turns if m["role"] == "user")
        if context:
            user = f"{user}\n\nCONTEXT:\n" + "\n\n".join(context)
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": user}],
        }
        if system:
            body["system"] = system
        headers = {
            "x-api-key": api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }
        return f"{ANTHROPIC_BASE}/v1/messages", headers, body
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    body = {"model": model, "messages": messages, "response_format": {"type": "json_object"}}
    if name == OPENAI:
        # Current OpenAI models take max_completion_tokens; temperature is left at
        # the model default because reasoning models refuse a non-default value.
        body["max_completion_tokens"] = max_tokens
        return f"{OPENAI_BASE}/chat/completions", headers, body
    if name in (DEEPSEEK_PRO, DEEPSEEK_FLASH):
        body["max_tokens"] = max_tokens
        # Thinking is on by default at DeepSeek and bills its reasoning tokens.
        # It stays off unless the operator turns it on.
        if not bool(getattr(settings, "l9_deepseek_thinking", False)):
            body["thinking"] = {"type": "disabled"}
        return f"{DEEPSEEK_BASE}/chat/completions", headers, body
    msg = f"no transport for provider {name!r}"
    raise ValueError(msg)


def _parse(name: str, model: str, reply: dict[str, Any], start: float) -> SonarResponse:
    """A SonarResponse from a vendor reply body."""
    latency = int((time.monotonic() - start) * 1000)
    if name == ANTHROPIC:
        blocks = reply.get("content") or []
        content = "".join(
            str(b.get("text", ""))
            for b in blocks
            if isinstance(b, dict) and b.get("type") == "text"
        )
        usage = reply.get("usage") or {}
        prompt = usage.get("input_tokens")
        completion = usage.get("output_tokens")
    else:
        try:
            content = reply["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            content = None
        usage = reply.get("usage") or {}
        prompt = usage.get("prompt_tokens")
        completion = usage.get("completion_tokens")
    prompt = prompt if isinstance(prompt, int) and not isinstance(prompt, bool) else None
    completion = (
        completion if isinstance(completion, int) and not isinstance(completion, bool) else None
    )
    total = usage.get("total_tokens") if isinstance(usage, dict) else None
    if not isinstance(total, int) or isinstance(total, bool):
        total = (prompt or 0) + (completion or 0)
    try:
        data = json.loads(_json_text(content))
    except (json.JSONDecodeError, TypeError):
        data = {"_raw": content if isinstance(content, str) else ""}
    if not isinstance(data, dict):
        data = {"_raw": content if isinstance(content, str) else ""}
    answered_model = str(reply.get("model") or model)
    priced_model = model if model in PROVIDERS[name].prices else answered_model
    return SonarResponse(
        data=data,
        tokens_used=total,
        model=answered_model,
        latency_ms=latency,
        provider=name,
        prompt_tokens=prompt,
        completion_tokens=completion,
        cost_usd=reply_cost_usd(
            name,
            priced_model,
            prompt_tokens=prompt,
            completion_tokens=completion,
            total_tokens=total,
        ),
    )


def _sync_chat(
    name: str, url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
) -> SonarResponse:
    """Blocking request with EIE's retry policy. Runs in a worker thread."""
    start = time.monotonic()
    backoff = 1.0
    last: Exception | None = None
    for attempt in range(_MAX_RETRIES):
        attempt_timeout = _next_attempt_timeout(timeout)
        if attempt_timeout is None:
            logger.warning("provider_attempt_skipped_deadline", provider=name, attempt=attempt)
            raise TimeoutError(
                "provider attempt skipped: remaining request budget below reserve"
            ) from last
        logger.info("provider_attempt", provider=name, model=body.get("model"), attempt=attempt)
        try:
            # httpx documents `transport=` for a mock transport; it is passed only
            # when the test seam set one, so production uses the default transport.
            client_cm = (
                httpx.Client(timeout=attempt_timeout)
                if HTTP_TRANSPORT is None
                else httpx.Client(timeout=attempt_timeout, transport=HTTP_TRANSPORT)
            )
            with client_cm as client:
                resp = client.post(url, headers=headers, json=body)
        except httpx.HTTPError as exc:
            last = exc
            if attempt < _MAX_RETRIES - 1 and _sleep_within_deadline(backoff):
                backoff *= 2
                continue
            raise ProviderError(name, f"transport error: {type(exc).__name__}") from exc
        if resp.status_code in _RETRY_STATUS:
            last = ProviderError(name, f"HTTP {resp.status_code}", resp.status_code)
            if attempt < _MAX_RETRIES - 1 and _sleep_within_deadline(backoff):
                logger.warning(
                    "retrying", provider=name, status=resp.status_code, attempt=attempt + 1
                )
                backoff *= 2
                continue
            raise last
        if resp.status_code >= 400:
            raise ProviderError(name, f"HTTP {resp.status_code}", resp.status_code)
        try:
            reply = resp.json()
        except ValueError as exc:
            raise ProviderError(name, "reply body is not JSON", resp.status_code) from exc
        if not isinstance(reply, dict):
            raise ProviderError(name, "reply body is not an object", resp.status_code)
        return _parse(name, str(body.get("model", "")), reply, start)
    raise ProviderError(name, "no attempt made") from last


async def query_llm(
    name: str, payload: dict[str, Any], settings: Any, *, timeout: float
) -> SonarResponse:
    """One chat request to a non-Perplexity llm provider."""
    spec = PROVIDERS[name]
    breaker = breaker_for(name, settings)
    if not breaker.allow():
        raise RuntimeError(f"circuit_open: {name}")
    model = provider_model(name, settings)
    api_key = str(getattr(settings, spec.key_setting, "") or "")
    url, headers, body = build_request(name, payload, model, api_key, settings)
    logger.info("provider_request_effective", provider=name, model=model)
    try:
        result = await asyncio.to_thread(_sync_chat, name, url, headers, body, timeout)
    except Exception as exc:
        logger.warning("provider_call_failed", provider=name, error_type=type(exc).__name__)
        breaker.record_failure()
        raise
    breaker.record_success()
    return result

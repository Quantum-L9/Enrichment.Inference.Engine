"""
Sliding-window rate limiter — chassis layer only.

In-memory for single worker; swap to Redis ZRANGEBYSCORE for multi-worker.

L9 Architecture Note:
This module is CHASSIS. It is the only correct location for FastAPI
middleware imports (INV-ARCH-03). Do not replicate this pattern in
engine modules.

# L9-fix: ARCH-001
# L9-file: app/middleware/rate_limiter.py
# L9-violation: Missing chassis-layer metadata tag — ARCH-001 scanner fired on FastAPI imports
# L9-fix-summary: Added # L9-layer: chassis header and architecture note per INV-ARCH-03
# L9-layer: chassis
# L9-node: enrichment-inference-engine
# L9-contract-version: 1.0.0
"""

from __future__ import annotations

import functools
import inspect
import math
import time
from collections import defaultdict
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

# Starlette imports are PERMITTED here — this module lives in the chassis layer,
# which owns HTTP middleware (§2.1, INV-ARCH-03).
from constellation_node_sdk.runtime.handlers import (
    get_handler,
    register_handler,
    registered_actions,
)
from starlette import status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from .gate_ingress import EXECUTE_PATH

#: Liveness and readiness, EIE's own and the SDK's. A probe is never refused and
#: never uses up the limit of the caller that shares its address.
PROBE_PATHS = frozenset({"/api/v1/health", "/api/v1/ready", "/v1/health", "/v1/ready"})

# The current /v1/execute call's note that a handler ran. One list per request:
# the middleware reads what the handler, in a copy of its context, appended.
_handler_runs: ContextVar[list[str] | None] = ContextVar("eie_handler_runs", default=None)


def _marked(action: str, handler: Callable[..., Any]) -> Callable[..., Any]:
    """``handler``, noting that it ran. ``wraps`` keeps the signature the SDK reads."""

    @functools.wraps(handler)
    async def run(*args: Any) -> Any:
        runs = _handler_runs.get()
        if runs is not None:
            runs.append(action)
        result = handler(*args)
        return await result if inspect.isawaitable(result) else result

    return run


def mark_handler_runs() -> None:
    """Let the rate limiter tell an accepted packet from a refused one.

    Call once every handler is registered. The SDK runs a handler only after the
    packet passed its validation, signature included. The answer cannot tell:
    a forged signature and a handler's own failure are both HTTP 200 with a
    failure packet, and a handler can fail with the same error the SDK refuses
    with. An unmarked handler's calls count as refusals, the stricter reading.
    """
    for action in registered_actions():
        handler = get_handler(action)
        if handler is not None:
            register_handler(action, _marked(action, handler))


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Sliding-window per-API-key rate limiter.

    Chassis responsibility: enforces request-rate governance before the
    request reaches any engine handler.

    ``POST /v1/execute`` is limited by refusals, not by calls: every
    broker's work arrives from the one Gate, so counting accepted packets made
    the whole constellation share one caller's limit. It carries no API key, so
    its window belongs to the client address and an invented ``X-API-Key``
    opens no new one.
    """

    def __init__(self, app, requests_per_minute: int = 120) -> None:
        """Bind the middleware to ``app`` with a per-key request ceiling."""
        super().__init__(app)
        self.rpm = requests_per_minute
        self.windows: dict[str, list[float]] = defaultdict(list)

    async def dispatch(self, request: Request, call_next):  # type: ignore[override]
        """Enforce the per-key sliding window, returning a 429 when exceeded."""
        if request.url.path in PROBE_PATHS:
            return await call_next(request)

        host = request.client.host if request.client else "unknown"
        execute = request.url.path == EXECUTE_PATH
        key = f"{EXECUTE_PATH} {host}" if execute else request.headers.get("X-API-Key", host)

        now = time.time()
        cutoff = now - 60
        # Prune expired timestamps; evict the key entirely when its window
        # empties. Without eviction, self.windows accumulates one entry per
        # distinct X-API-Key / client IP for the life of the process — an
        # unbounded-growth vector under high key cardinality or rotating /
        # spoofed keys. `window` is used for all reads below so the evicted
        # key is not immediately re-created by defaultdict access.
        window = [t for t in self.windows[key] if t > cutoff]
        if window:
            self.windows[key] = window
        else:
            self.windows.pop(key, None)

        if len(window) >= self.rpm:
            # Return the response directly. Raising HTTPException inside a
            # BaseHTTPMiddleware.dispatch does NOT pass through FastAPI's
            # exception handlers — it propagates to ServerErrorMiddleware and
            # surfaces as a 500. JSONResponse gives the client the real 429.
            #
            # Per RFC 6585/9110, advertise Retry-After so clients know when
            # the sliding window will admit them again: the oldest in-window
            # timestamp + 60s, rounded up (ceil) so clients never retry early,
            # floored at 1s.
            retry_after = max(1, math.ceil(window[0] + 60 - now)) if window else 60
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"detail": f"Rate limit: {self.rpm} requests/minute"},
                headers={"Retry-After": str(retry_after)},
            )

        if not execute:
            self.windows[key].append(now)
            return await call_next(request)

        runs: list[str] = []
        token = _handler_runs.set(runs)
        try:
            return await call_next(request)
        finally:
            _handler_runs.reset(token)
            if not runs:
                self.windows[key].append(now)

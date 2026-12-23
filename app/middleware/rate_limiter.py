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

import json
import math
import time
from collections import defaultdict

# Starlette imports are PERMITTED here — this module lives in the chassis layer,
# which owns HTTP middleware (§2.1, INV-ARCH-03).
from constellation_node_sdk.transport import errors as transport_errors
from starlette import status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from .gate_ingress import EXECUTE_PATH

#: Liveness and readiness, EIE's own and the SDK's. A probe is never refused and
#: never uses up the limit of the caller that shares its address.
PROBE_PATHS = frozenset({"/api/v1/health", "/api/v1/ready", "/v1/health", "/v1/ready"})

# The SDK validates a packet (signature, expiry, size, action) before it calls a
# handler, and names the refusal by exception class in the failure packet.
_REFUSAL_ERRORS = frozenset(
    name
    for name, value in vars(transport_errors).items()
    if isinstance(value, type) and issubclass(value, transport_errors.TransportError)
)


def _is_refusal(status_code: int, body: bytes) -> bool:
    """Whether ``/v1/execute`` refused the packet instead of running it.

    The Gate-only boundary refuses with 403 and the SDK refuses an unreadable
    body with 400. A packet that parses but fails the SDK's validation, a forged
    signature included, is answered HTTP 200 with a failure packet, so the
    status alone would leave that caller uncounted. A handler that ran and
    failed is an accepted call.
    """
    if 400 <= status_code < 500:
        return True
    if b'"failure"' not in body:
        return False
    packet = json.loads(body)
    return (
        packet["header"]["packet_type"] == "failure"
        and packet["payload"].get("error") in _REFUSAL_ERRORS
    )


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

        response = await call_next(request)
        body = b"".join([chunk async for chunk in response.body_iterator])
        if _is_refusal(response.status_code, body):
            self.windows[key].append(now)
        return Response(body, response.status_code, dict(response.headers))

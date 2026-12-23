"""What ``GET /api/v1/ready`` checks beyond routing and the domain registry.

A node whose PostgreSQL is down, or whose selected provider has no key, cannot
finish a single enrichment, so it is not ready. Redis is optional to this node:
an unreachable one is logged and withholds nothing.

The probe is unauthenticated and not rate limited, so its answer is kept for
``CACHE_SECONDS`` and concurrent probes share one check: a burst of probes costs
the database one query. The response schema is closed; the reasons are logged.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable
from typing import TYPE_CHECKING, Any

import structlog
from sqlalchemy import text

from . import pg_store
from .deterministic_provider import PROVIDER_NAME as DETERMINISTIC_PROVIDER
from .providers.catalog import unconfigured_reason

if TYPE_CHECKING:
    from ..core.config import Settings
    from .idempotency import IdempotencyStore

logger = structlog.get_logger("readiness")

# Under the Kubernetes readinessProbe timeout of 3 s, so a hung database is a
# 503 from this node rather than a probe that never got its answer.
CHECK_TIMEOUT_SECONDS = 2.0
CACHE_SECONDS = 5.0

DATABASE_UNREACHABLE = "database_unreachable"
PROVIDER_KEY_MISSING = "provider_key_missing"

_lock = asyncio.Lock()
_checked: tuple[float, bool] | None = None


async def _query_database() -> None:
    async with pg_store.get_session() as session:
        await session.execute(text("SELECT 1"))


async def _reachable(dependency: str, check: Awaitable[Any]) -> bool:
    """Whether `check` finished in time; a failure is logged, never raised."""
    task = asyncio.ensure_future(check)
    # Not asyncio.timeout: that also waits for the cancelled check to close its
    # connection, which a hung server can hold well past the limit.
    done, _ = await asyncio.wait({task}, timeout=CHECK_TIMEOUT_SECONDS)
    if not done:
        task.cancel()
        error_type = "TimeoutError"
    elif (error := task.exception()) is not None:
        error_type = type(error).__name__
    else:
        return True
    logger.warning("readiness_dependency_unreachable", dependency=dependency, error_type=error_type)
    return False


async def database_reachable(idem: IdempotencyStore | None) -> bool:
    """Whether PostgreSQL answers, checked at most once per ``CACHE_SECONDS``.

    The same round pings Redis when it is configured, for the log only.
    """
    global _checked

    async with _lock:
        if _checked is None or time.monotonic() - _checked[0] >= CACHE_SECONDS:
            checks = [_reachable("postgres", _query_database())]
            if idem is not None:
                checks.append(_reachable("redis", idem.client.ping()))
            database, *_ = await asyncio.gather(*checks)
            _checked = (time.monotonic(), database)
        return _checked[1]


async def unready_reasons(settings: Settings, idem: IdempotencyStore | None) -> list[str]:
    """Why this node cannot do its work now; empty when it can."""
    reasons = []
    if not await database_reachable(idem):
        reasons.append(DATABASE_UNREACHABLE)
    provider = settings.l9_enrichment_provider
    if provider != DETERMINISTIC_PROVIDER and unconfigured_reason(provider, settings) is not None:
        reasons.append(PROVIDER_KEY_MISSING)
    return reasons

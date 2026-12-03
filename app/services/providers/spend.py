"""Per-call provider spend, scoped by the caller (P1).

``enrich_entity`` records what each call spent at non-Perplexity providers (tokens
and list-price USD) and how many calls each provider took. It records this here
rather than on the response, so the response contract, and the equality of a
replayed response with the original, are unchanged. A caller that wants the
numbers (the converge loop, for its cost tracker) opens a scope around the call.
Outside a scope nothing is kept.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field


@dataclass
class ProviderSpend:
    priced_tokens: int = 0
    cost_usd: float = 0.0
    calls: dict[str, int] = field(default_factory=dict)

    def add(self, priced_tokens: int, cost_usd: float, calls: dict[str, int]) -> None:
        self.priced_tokens += priced_tokens
        self.cost_usd += cost_usd
        for name, count in calls.items():
            self.calls[name] = self.calls.get(name, 0) + count


_current: ContextVar[ProviderSpend | None] = ContextVar("eie_provider_spend", default=None)


@contextmanager
def spend_scope() -> Iterator[ProviderSpend]:
    """Collect the provider spend of every enrich call made inside the block."""
    spend = ProviderSpend()
    token = _current.set(spend)
    try:
        yield spend
    finally:
        _current.reset(token)


def record_spend(priced_tokens: int, cost_usd: float, calls: dict[str, int]) -> None:
    """Add one call's spend to the open scope, if any."""
    spend = _current.get()
    if spend is not None:
        spend.add(priced_tokens, cost_usd, calls)


class RequestCounter:
    """Requests sent per provider during one enrich call (C-K1).

    A transport counts each request it sends, retries included, so the count is
    the provider's request count, not the orchestrator's call count. Transports
    run on worker threads (``asyncio.to_thread``), hence the lock.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.counts: dict[str, int] = {}

    def add(self, provider: str) -> None:
        with self._lock:
            self.counts[provider] = self.counts.get(provider, 0) + 1


_requests: ContextVar[RequestCounter | None] = ContextVar("eie_provider_requests", default=None)


@contextmanager
def counting_requests(counter: RequestCounter) -> Iterator[RequestCounter]:
    """Count into `counter` every request a transport sends inside the block.

    ``asyncio.to_thread`` copies the context, so a transport on a worker thread
    sees the counter bound here.
    """
    token = _requests.set(counter)
    try:
        yield counter
    finally:
        _requests.reset(token)


def count_request(provider: str) -> None:
    """Called by a transport just before it sends a request; no-op outside a block."""
    counter = _requests.get()
    if counter is not None:
        counter.add(provider)

"""Per-call provider spend, scoped by the caller (P1).

``enrich_entity`` records what each call spent at non-Perplexity providers (tokens
and list-price USD) and how many calls each provider took. It records this here
rather than on the response, so the response contract, and the equality of a
replayed response with the original, are unchanged. A caller that wants the
numbers (the converge loop, for its cost tracker) opens a scope around the call.
Outside a scope nothing is kept.
"""

from __future__ import annotations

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

"""Monotonic end-to-end request deadline for `converge`, `enrich` and `discover`.

Odoo calls Gate with a 30 s budget. EIE must finish the *complete* convergence
request — preprocessing, provider work, retries, convergence logic, persistence
and response assembly — inside a smaller budget, leaving enough time to return
cleanly to Gate/Odoo.

One deadline is shared by the whole request. Every provider attempt derives its
transport timeout from what is left of that single deadline, so a retry loop can
never multiply a fixed per-attempt timeout past the caller's budget.

The deadline lives in a ContextVar rather than in every function signature:
`asyncio.gather` and `asyncio.to_thread` both copy the current context, so a
deadline installed by the canonical handler is visible to the variation tasks
and to the blocking SDK worker thread without threading a parameter through the
convergence controller's public API.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import Context, ContextVar, copy_context
from dataclasses import dataclass, replace

# Odoo caller budget is 30 s. EIE keeps 25 s so Gate hop + error propagation fit.
CANONICAL_CONVERGE_BUDGET_SECONDS = 25.0

# Held back from provider work so a timing-out request can still assemble and
# return a structured response/error to Gate instead of being killed mid-write.
RESPONSE_RESERVE_SECONDS = 2.0

# The last part of the reserve. Work still running then is cut, so the answer
# leaves before the caller's own timer, which started a moment earlier, fires.
ANSWER_MARGIN_SECONDS = 0.5

# Hard ceiling on a single provider attempt, independent of remaining budget.
PROVIDER_ATTEMPT_CAP_SECONDS = 20.0

# An attempt shorter than this cannot plausibly complete; do not start one.
MIN_PROVIDER_ATTEMPT_SECONDS = 1.0

# What a retry, a fallback or a further variation needs in a `whole_time` run. Such a
# call searches the web and writes an answer, which takes seconds, and it is billed
# whether or not its answer arrives. The first call may try with less, because without
# it there is no answer at all. 5 s is a judgement: no run times were measured for it.
MIN_FURTHER_CALL_SECONDS = 5.0


@dataclass(frozen=True)
class Deadline:
    """A monotonic end-to-end deadline with a reserved tail for the response.

    `whole_time` is the rule of `enrich` and `discover`, which make one pass: a call
    may use all the time that is left, and a further call starts only with a real
    chance to finish. `converge` makes several passes and keeps the fixed cap.
    """

    expires_at: float
    reserve: float
    whole_time: bool = False
    minimum: float = MIN_PROVIDER_ATTEMPT_SECONDS
    further_minimum: float = MIN_PROVIDER_ATTEMPT_SECONDS

    @classmethod
    def start(
        cls,
        budget_seconds: float = CANONICAL_CONVERGE_BUDGET_SECONDS,
        reserve_seconds: float = RESPONSE_RESERVE_SECONDS,
        *,
        whole_time: bool = False,
    ) -> Deadline:
        """Open a deadline `budget_seconds` from now, measured monotonically."""
        return cls(
            expires_at=time.monotonic() + budget_seconds,
            reserve=reserve_seconds,
            whole_time=whole_time,
            further_minimum=(
                MIN_FURTHER_CALL_SECONDS if whole_time else MIN_PROVIDER_ATTEMPT_SECONDS
            ),
        )

    def for_further_call(self, took_seconds: float = 0.0) -> Deadline:
        """This deadline for a call after the first one.

        `took_seconds` is how long the same question took to answer before: with
        less than that left, the next answer would most likely come too late.
        """
        if not self.whole_time:
            return self
        needed = max(self.further_minimum, took_seconds)
        return replace(self, minimum=needed, further_minimum=needed)

    def remaining(self) -> float:
        """Seconds until the deadline itself. May be negative."""
        return self.expires_at - time.monotonic()

    def remaining_for_work(self) -> float:
        """Seconds usable for work, excluding the response/error reserve."""
        return self.remaining() - self.reserve

    def remaining_until_answer(self) -> float:
        """Seconds until the answer must leave. Never negative."""
        return max(self.remaining() - ANSWER_MARGIN_SECONDS, 0.0)

    def expired(self) -> bool:
        """True once no usable work time is left."""
        return self.remaining_for_work() <= 0.0

    def attempt_timeout(self, *, further: bool = False) -> float | None:
        """Transport timeout for the next attempt, or None when there is no room.

        Returning None is the E5 guard: a new provider attempt must not start if
        the remaining budget cannot accommodate it plus the response reserve.
        `further` marks an attempt that repeats an earlier one.
        """
        budget = self.remaining_for_work()
        if not self.whole_time:
            budget = min(PROVIDER_ATTEMPT_CAP_SECONDS, budget)
        if budget < (self.further_minimum if further else self.minimum):
            return None
        return budget


def effective_budget_seconds(
    packet_timeout_ms: int | None,
    ceiling_seconds: float = CANONICAL_CONVERGE_BUDGET_SECONDS,
) -> float:
    """The budget for one complete operation: min(EIE ceiling, packet budget).

    Gate hands a worker the *bounded remaining* budget of the operation in the
    dispatch packet's ``header.timeout_ms`` — not a fresh full timeout — and the
    SDK worker runtime bounds the handler with that same number. So there is one
    budget hierarchy, and EIE's ceiling is a cap within it, never a floor beneath
    it: starting a fresh 25 s operation on a packet that says 2 s remain would
    promise Gate work it has already stopped waiting for.

    ``None`` (no packet, e.g. a direct in-process call) means no upstream bound,
    so the ceiling stands alone.
    """
    if packet_timeout_ms is None:
        return ceiling_seconds
    packet_seconds = packet_timeout_ms / 1000.0
    if packet_seconds <= 0.0:
        return 0.0
    return min(ceiling_seconds, packet_seconds)


def packet_timeout_ms(packet: object | None) -> int | None:
    """Read ``header.timeout_ms`` off a transport packet, tolerating absence.

    The SDK hands the packet to a three-parameter handler; a direct caller passes
    None. Reading it defensively keeps the domain free of a transport import.
    """
    if packet is None:
        return None
    header = getattr(packet, "header", None)
    value = getattr(header, "timeout_ms", None)
    if isinstance(value, int) and value > 0:
        return value
    return None


_deadline: ContextVar[Deadline | None] = ContextVar("eie_request_deadline", default=None)


def current_deadline() -> Deadline | None:
    """The deadline governing the in-flight request, if one was installed."""
    return _deadline.get()


@contextmanager
def deadline_scope(deadline: Deadline) -> Iterator[Deadline]:
    """Install `deadline` for the duration of the block.

    Tasks created inside the block inherit it, because asyncio copies the
    current context when it creates a task.
    """
    token = _deadline.set(deadline)
    try:
        yield deadline
    finally:
        _deadline.reset(token)


def detached_context() -> Context:
    """A copy of the current context with no request deadline installed.

    For work that must outlive the request that scheduled it (a detached graph
    sync): a task created in this context is bounded by its own timeouts, never
    by what is left of a caller's budget.
    """
    ctx = copy_context()
    ctx.run(_deadline.set, None)
    return ctx


@contextmanager
def further_call_scope(took_seconds: float = 0.0) -> Iterator[None]:
    """Hold the calls made in the block to what a further call needs."""
    deadline = current_deadline()
    if deadline is None:
        yield
        return
    with deadline_scope(deadline.for_further_call(took_seconds)):
        yield


def provider_attempt_timeout(fallback_seconds: float, *, further: bool = False) -> float | None:
    """Transport timeout for the next provider attempt; `further` marks a retry.

    With a deadline installed, the value is derived from what is left of it.
    Without one (non-canonical callers), fall back to the configured ceiling —
    still a real bound, where the SDK default would otherwise be 900 s.
    """
    deadline = current_deadline()
    if deadline is None:
        return max(fallback_seconds, MIN_PROVIDER_ATTEMPT_SECONDS)
    return deadline.attempt_timeout(further=further)

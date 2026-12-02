"""Q9: an interrupted sweep leaves `running` deterministically, in a state the contract allows.

docs/contracts/enrichment-sweep.md: a sweep is `running` or `completed`, and an
unexpected runner error skips every candidate not yet handled `sweep_failed`
(section 5). A worker that died (restart, crash) is that error. This module
pins, without a database, the closure rule (`interrupted_progress`), that the
writer action and an in-process poll close stale sweeps without any request
or operator, that a sweep this process runs is never closed, and that a closed
sweep's late worker stops before reserving. PostgreSQL proves the staleness
query and the ledger in tests/integration/test_sweep_interrupted_pg.py.
"""

from __future__ import annotations

import asyncio
import os
import threading
from collections.abc import Iterator
from dataclasses import replace
from typing import Any
from unittest.mock import patch

import pytest

from app.core.config import get_settings
from app.engines import sweep_handlers
from app.services.sweep_store import (
    COMPLETED,
    RUNNING,
    SWEEP_FAILED,
    SweepRecord,
    interrupted_progress,
)
from tests.unit.test_enrichment_sweep import (
    _ENV,
    NOW,
    READER,
    TENANT,
    Converge,
    Graph,
    MemoryStore,
    candidates,
    fetch_all,
)


@pytest.fixture(autouse=True)
def _env() -> Iterator[None]:
    with patch.dict(os.environ, _ENV):
        get_settings.cache_clear()
        try:
            yield
        finally:
            get_settings.cache_clear()


def _wire(store: MemoryStore, converge: Any = None) -> None:
    sweep_handlers.init_sweep(
        reader=READER,
        store=store,
        assess=Graph(),
        converge=converge or Converge(),
        clock=lambda: NOW,
    )


async def _start(n: int, key: str) -> dict[str, Any]:
    return await sweep_handlers.handle_enrichment_sweep(
        TENANT, {"candidates": candidates(n), "daily_budget_usd": 10.0, "idempotency_key": key}
    )


def test_interrupted_progress_keeps_outcomes_and_fails_the_rest() -> None:
    record = SweepRecord(
        sweep_id="sw",
        tenant_id=TENANT,
        idempotency_key="k",
        day=NOW.date(),
        effective_budget_usd=sweep_handlers.money(1),
        candidates=tuple({"entity_id": f"rec-{i}"} for i in range(4)),
        skipped=({"entity_id": "rec-1", "reason": "readiness_absent"},),
        stats={"enriched": 1, "readiness_absent": 1},
    )
    skipped, stats = interrupted_progress(record, handled={"rec-0"})
    assert skipped == [
        {"entity_id": "rec-1", "reason": "readiness_absent"},
        {"entity_id": "rec-2", "reason": SWEEP_FAILED},
        {"entity_id": "rec-3", "reason": SWEEP_FAILED},
    ]
    assert stats == {"enriched": 1, "readiness_absent": 1, SWEEP_FAILED: 2}
    # Nothing left to fail: closing again changes nothing.
    again = replace(record, skipped=tuple(skipped), stats=stats)
    assert interrupted_progress(again, handled={"rec-0"}) == (skipped, stats)


@pytest.mark.asyncio
async def test_the_sweep_action_closes_a_stale_sweep_before_its_own_work() -> None:
    store = MemoryStore()
    # A sweep left running by a worker that is gone (it never runs here).
    first = await _start_without_running(store, "k-dead")
    store.stale.add(first)
    _wire(store)
    second = await _start(2, "k-new")
    await sweep_handlers.wait_for_background_sweeps()
    dead = store.sweeps[first]
    assert dead.state == COMPLETED
    assert {s["reason"] for s in dead.skipped} == {SWEEP_FAILED}
    page = await fetch_all(first)
    assert page["state"] == "completed" and page["next_cursor"] is None
    assert store.sweeps[second["sweep_id"]].state == COMPLETED


async def _start_without_running(store: MemoryStore, key: str) -> str:
    """Record a running sweep the way a dead process left it: accepted, never run."""
    _wire(store)
    with patch.object(sweep_handlers, "_start", lambda *a, **k: None):
        reply = await _start(3, key)
    record = store.sweeps[reply["sweep_id"]]
    assert record.state == RUNNING
    return str(reply["sweep_id"])


@pytest.mark.asyncio
async def test_a_sweep_this_process_runs_is_never_closed() -> None:
    store = MemoryStore()
    release = asyncio.Event()

    class _Slow(Converge):
        async def __call__(self, tenant: str, body: dict[str, Any]) -> dict[str, Any]:
            await release.wait()
            return await super().__call__(tenant, body)

    _wire(store, _Slow())
    reply = await _start(1, "k-live")
    await asyncio.sleep(0)
    store.stale.add(reply["sweep_id"])  # it looks stale, but its worker is here
    assert await sweep_handlers.close_stale_sweeps() == []
    release.set()
    await sweep_handlers.wait_for_background_sweeps()
    assert store.sweeps[reply["sweep_id"]].stats["enriched"] == 1


@pytest.mark.asyncio
async def test_a_closed_sweeps_late_worker_stops_before_reserving() -> None:
    store, converge = MemoryStore(), Converge()
    sweep_id = await _start_without_running(store, "k-late")
    store.stale.add(sweep_id)
    _wire(store, converge)
    assert await sweep_handlers.close_stale_sweeps() == [sweep_id]
    closed = store.sweeps[sweep_id]
    # The "dead" worker was only slow: it runs on with its old record.
    runner = sweep_handlers.SweepRunner(
        store=store,
        assess=Graph(),
        converge=converge,
        load_cartridge=sweep_handlers._load_cartridge,
        settings=get_settings(),
        clock=lambda: NOW,
    )
    await runner.run(replace(closed, state=RUNNING, skipped=(), stats={}))
    assert converge.bodies == []
    assert store.ledgers == {}


@pytest.mark.asyncio
async def test_a_failing_store_never_fails_the_sweep_action() -> None:
    store = MemoryStore()

    async def _down(*args: Any, **kwargs: Any) -> list[str]:
        raise ConnectionError("store down")

    store.close_stale_sweeps = _down  # type: ignore[method-assign]
    _wire(store)
    reply = await _start(1, "k-ok")
    await sweep_handlers.wait_for_background_sweeps()
    assert store.sweeps[reply["sweep_id"]].state == COMPLETED
    assert await sweep_handlers.close_stale_sweeps() == []


@pytest.mark.asyncio
async def test_the_poll_closes_stale_sweeps_with_no_request() -> None:
    store = MemoryStore()
    sweep_id = await _start_without_running(store, "k-poll")
    store.stale.add(sweep_id)
    assert sweep_handlers.start_stale_sweep_poll(interval_seconds=0.01)
    assert not sweep_handlers.start_stale_sweep_poll(interval_seconds=0.01)  # already runs
    try:
        for _ in range(100):
            if store.sweeps[sweep_id].state == COMPLETED:
                break
            await asyncio.sleep(0.01)
    finally:
        await sweep_handlers.stop_stale_sweep_poll()
    assert store.sweeps[sweep_id].state == COMPLETED
    await sweep_handlers.stop_stale_sweep_poll()  # stopping twice is harmless


def test_the_poll_starts_only_inside_a_running_loop() -> None:
    assert sweep_handlers.start_stale_sweep_poll() is False


@pytest.mark.asyncio
async def test_production_wiring_starts_the_poll_and_an_injected_store_does_not() -> None:
    try:
        sweep_handlers.init_sweep(reader=READER, store=MemoryStore())
        assert sweep_handlers._stale_poll is None
        sweep_handlers.init_sweep(reader=READER)
        assert sweep_handlers._stale_poll is not None
    finally:
        await sweep_handlers.stop_stale_sweep_poll()
        sweep_handlers.init_sweep(reader=READER, store=MemoryStore())


@pytest.mark.asyncio
async def test_rewiring_to_an_injected_store_ends_a_running_production_poll() -> None:
    try:
        sweep_handlers.init_sweep(reader=READER)
        poll = sweep_handlers._stale_poll
        assert poll is not None and not poll.done()
        sweep_handlers.init_sweep(reader=READER, store=MemoryStore())
        assert sweep_handlers._stale_poll is None
        # The stop routine still awaits the detached poll until it has unwound.
        await sweep_handlers.stop_stale_sweep_poll()
        assert poll.cancelled()
        assert not sweep_handlers._detached_polls
    finally:
        await sweep_handlers.stop_stale_sweep_poll()
        sweep_handlers.init_sweep(reader=READER, store=MemoryStore())


def test_the_stale_bound_is_far_above_a_live_sweeps_longest_gap() -> None:
    from app.engines.enrichment_sweep import ASSESS_BATCH_LIMIT
    from app.engines.handlers import DEFAULT_CONVERGE_TIMEOUT_SECONDS

    settings = get_settings()
    batches = -(-settings.l9_sweep_max_candidates_per_request // ASSESS_BATCH_LIMIT)
    readiness = batches * settings.default_timeout_seconds
    assert sweep_handlers.SWEEP_STALE_AFTER.total_seconds() > readiness
    assert sweep_handlers.SWEEP_STALE_AFTER.total_seconds() > 10 * DEFAULT_CONVERGE_TIMEOUT_SECONDS


class _InFlightStore(MemoryStore):
    """A store whose close is in flight until cancelled, then cleans up."""

    def __init__(self) -> None:
        super().__init__()
        self.closing = asyncio.Event()
        self.cleaned_up = False

    async def close_stale_sweeps(self, now: Any, stale_after: Any, exclude: Any = ()) -> list[str]:
        self.closing.set()
        try:
            await asyncio.Event().wait()  # an in-flight close: never finishes alone
        finally:
            await asyncio.sleep(0)  # cleanup that itself needs the loop
            self.cleaned_up = True
        return []


@pytest.mark.asyncio
@pytest.mark.parametrize("cleanup_started", [False, True], ids=["at-once", "cleanup-started"])
async def test_stopping_waits_for_a_detached_poll_to_finish_its_in_flight_close(
    cleanup_started: bool,
) -> None:
    store = _InFlightStore()
    try:
        sweep_handlers.init_sweep(reader=READER, store=store)
        assert sweep_handlers.start_stale_sweep_poll(interval_seconds=0)
        await asyncio.wait_for(store.closing.wait(), timeout=5)
        # Rewiring detaches the poll mid-close; stopping must outlast its cleanup.
        sweep_handlers.init_sweep(reader=READER, store=store)
        if cleanup_started:
            # The cancelled poll enters its cleanup before stop runs; stop must
            # not cancel it a second time and cut that cleanup short.
            await asyncio.sleep(0)
        assert not store.cleaned_up
        await sweep_handlers.stop_stale_sweep_poll()
        assert store.cleaned_up
    finally:
        await sweep_handlers.stop_stale_sweep_poll()
        sweep_handlers.init_sweep(reader=READER, store=MemoryStore())


@pytest.mark.asyncio
async def test_cancelling_a_stop_never_cuts_a_detached_polls_cleanup_short() -> None:
    store = _InFlightStore()
    try:
        sweep_handlers.init_sweep(reader=READER, store=store)
        assert sweep_handlers.start_stale_sweep_poll(interval_seconds=0)
        await asyncio.wait_for(store.closing.wait(), timeout=5)
        sweep_handlers.init_sweep(reader=READER, store=store)
        stopping = asyncio.create_task(sweep_handlers.stop_stale_sweep_poll())
        await asyncio.sleep(0)
        stopping.cancel()
        await asyncio.gather(stopping, return_exceptions=True)
        await sweep_handlers.stop_stale_sweep_poll()
        assert store.cleaned_up
    finally:
        await sweep_handlers.stop_stale_sweep_poll()
        sweep_handlers.init_sweep(reader=READER, store=MemoryStore())


class _ThreadedInFlightStore(MemoryStore):
    """An in-flight close on another thread's loop, observed across threads."""

    def __init__(self) -> None:
        super().__init__()
        self.closing = threading.Event()
        self.cleaned_up = threading.Event()

    async def close_stale_sweeps(self, now: Any, stale_after: Any, exclude: Any = ()) -> list[str]:
        self.closing.set()
        try:
            await asyncio.Event().wait()
        finally:
            await asyncio.sleep(0)  # cleanup that itself needs the loop, twice
            await asyncio.sleep(0)
            self.cleaned_up.set()
        return []


@pytest.mark.asyncio
async def test_a_poll_on_another_live_loop_is_cancelled_once_on_its_own_loop() -> None:
    store = _ThreadedInFlightStore()
    other = asyncio.new_event_loop()
    other.set_debug(True)  # a call from the wrong thread raises here
    thread = threading.Thread(target=other.run_forever, daemon=True)
    thread.start()

    async def start_there() -> bool:
        return sweep_handlers.start_stale_sweep_poll(interval_seconds=0)

    try:
        sweep_handlers.init_sweep(reader=READER, store=store)
        assert asyncio.run_coroutine_threadsafe(start_there(), other).result(timeout=5)
        assert await asyncio.to_thread(store.closing.wait, 5)
        # Rewire and stop from this loop: both requests go to the poll's own loop,
        # and the second never interrupts the cleanup the first started.
        sweep_handlers.init_sweep(reader=READER, store=store)
        await sweep_handlers.stop_stale_sweep_poll()
        await sweep_handlers.stop_stale_sweep_poll()
        assert await asyncio.to_thread(store.cleaned_up.wait, 5)
    finally:
        other.call_soon_threadsafe(other.stop)
        thread.join(timeout=5)
        other.close()
        await sweep_handlers.stop_stale_sweep_poll()
        sweep_handlers.init_sweep(reader=READER, store=MemoryStore())


@pytest.mark.asyncio
async def test_a_poll_finishing_on_another_thread_mid_stop_never_breaks_the_stop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Forces the interleaving: a detached poll of another thread's loop finishes,
    and its done callback runs there, while stop is walking the detached polls."""
    other = asyncio.new_event_loop()
    other.set_debug(True)  # a call from the wrong thread raises here
    thread = threading.Thread(target=other.run_forever, daemon=True)
    thread.start()
    release = threading.Event()
    finished = threading.Event()

    async def remote_poll() -> None:
        try:
            await asyncio.Event().wait()
        finally:
            # Unwinding the detach's cancellation until the test releases it.
            await asyncio.to_thread(release.wait, 5)

    async def start_remote() -> asyncio.Task[None]:
        task = asyncio.get_running_loop().create_task(remote_poll())
        await asyncio.sleep(0)  # let it start, so its cancellation unwinds
        sweep_handlers._stale_poll = task
        sweep_handlers.init_sweep(reader=READER, store=MemoryStore())  # detaches it
        task.add_done_callback(lambda _: finished.set())  # after the module's own
        return task

    async def local_poll() -> None:
        await asyncio.Event().wait()

    real_cancel = sweep_handlers._cancel_on_owner
    calls = 0

    def cancel_while_the_remote_poll_finishes(task: asyncio.Task[None]) -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            release.set()  # the remote poll ends now, mid-iteration ...
            assert finished.wait(5)  # ... and its done callbacks have run there
        real_cancel(task)

    try:
        remote = asyncio.run_coroutine_threadsafe(start_remote(), other).result(timeout=5)
        sweep_handlers._stale_poll = asyncio.get_running_loop().create_task(local_poll())
        assert len(sweep_handlers._detached_polls) == 1
        monkeypatch.setattr(
            sweep_handlers, "_cancel_on_owner", cancel_while_the_remote_poll_finishes
        )
        await sweep_handlers.stop_stale_sweep_poll()
        assert calls >= 1
        assert remote.done()
        assert not sweep_handlers._detached_polls
    finally:
        release.set()
        other.call_soon_threadsafe(other.stop)
        thread.join(timeout=5)
        other.close()
        monkeypatch.undo()
        await sweep_handlers.stop_stale_sweep_poll()
        sweep_handlers.init_sweep(reader=READER, store=MemoryStore())


@pytest.mark.asyncio
async def test_stop_forgets_a_pending_poll_of_a_closed_loop_without_raising() -> None:
    """Audit #481: a poll whose loop closed while it was still pending is forgotten.

    Nothing may be scheduled on a closed loop: ``call_soon_threadsafe`` raises
    ``RuntimeError('Event loop is closed')``, which would escape shutdown.
    """
    dead = asyncio.new_event_loop()
    started: list[asyncio.Task[None]] = []

    async def poll() -> None:
        await asyncio.Event().wait()

    def run_then_close() -> None:
        # Another thread's loop: the poll starts and waits, then the loop closes.
        started.append(dead.create_task(poll()))
        dead.run_until_complete(asyncio.sleep(0))
        dead.close()

    runner = threading.Thread(target=run_then_close)
    runner.start()
    runner.join(timeout=5)
    (task,) = started
    assert dead.is_closed() and not task.done()
    try:
        sweep_handlers._stale_poll = task
        await sweep_handlers.stop_stale_sweep_poll()
        assert sweep_handlers._stale_poll is None
        assert task not in sweep_handlers._detached_polls
    finally:
        sweep_handlers._stale_poll = None
        sweep_handlers._detached_polls.discard(task)
        sweep_handlers.init_sweep(reader=READER, store=MemoryStore())


class _ClosingLoop:
    """A loop stand-in that closes between `is_closed()` and the scheduling call."""

    def __init__(self, *, closes: bool = True) -> None:
        self.closed = False
        self.closes = closes

    def is_closed(self) -> bool:
        return self.closed

    def call_soon_threadsafe(self, callback: Any, *args: Any) -> None:
        self.closed = self.closes
        raise RuntimeError("Event loop is closed" if self.closes else "not a closed loop")


class _PendingPoll:
    """A pending poll stand-in owned by `loop`."""

    def __init__(self, loop: Any) -> None:
        self.loop = loop

    def get_loop(self) -> Any:
        return self.loop

    def done(self) -> bool:
        return False

    def cancelling(self) -> int:
        return 0

    def add_done_callback(self, callback: Any) -> None:
        raise AssertionError("never registered: its loop closed")

    def cancel(self) -> bool:
        raise AssertionError("never cancelled: its loop closed")


def test_scheduling_on_another_loop_reports_a_closed_loop_and_raises_anything_else() -> None:
    closed = asyncio.new_event_loop()
    closed.close()
    assert sweep_handlers._schedule_on_owner(closed, print) is False
    assert sweep_handlers._schedule_on_owner(_ClosingLoop(), print) is False  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="not a closed loop"):
        sweep_handlers._schedule_on_owner(_ClosingLoop(closes=False), print)  # type: ignore[arg-type]


def test_a_poll_whose_loop_closes_while_tracked_or_cancelled_is_forgotten() -> None:
    # No running loop here: both helpers take the other-loop path.
    tracked = _PendingPoll(_ClosingLoop())
    sweep_handlers._track_detached(tracked)  # type: ignore[arg-type]
    assert tracked not in sweep_handlers._detached_polls

    cancelled = _PendingPoll(_ClosingLoop())
    with sweep_handlers._detached_lock:
        sweep_handlers._detached_polls.add(cancelled)  # type: ignore[arg-type]
    sweep_handlers._cancel_on_owner(cancelled)  # type: ignore[arg-type]
    assert cancelled not in sweep_handlers._detached_polls


@pytest.mark.asyncio
async def test_stop_forgets_closed_loop_polls_and_skips_finished_ones() -> None:
    dead = asyncio.new_event_loop()

    async def idle() -> None:
        await asyncio.Event().wait()

    orphan = dead.create_task(idle())  # never run: pending on a loop that closes
    dead.close()

    async def nothing() -> None:
        return None

    finished = asyncio.get_running_loop().create_task(nothing())
    await finished
    with sweep_handlers._detached_lock:
        sweep_handlers._detached_polls.update({orphan, finished})
    try:
        await sweep_handlers.stop_stale_sweep_poll()
        assert orphan not in sweep_handlers._detached_polls
        assert finished.done()
    finally:
        sweep_handlers._detached_polls.difference_update({orphan, finished})
        sweep_handlers.init_sweep(reader=READER, store=MemoryStore())

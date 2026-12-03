"""L1 sweep activation on PostgreSQL: acceptance S05, S06, S08 and S09.

Lane spec: docs/campaigns/eie-capability-realization-12-02-26/lanes/L1_SWEEP_ACTIVATION.md.
Contract: docs/contracts/enrichment-sweep.md, ledger schema migration 004.

Needs a PostgreSQL the test may own: `EIE_TEST_DATABASE_URL`
(`postgresql+asyncpg://...`). Every test drops and recreates the schema.
Without it the module skips -- or fails under `EIE_REQUIRE_INTEGRATION=1`.

The store is the production `PgSweepStore`; the handlers are the production
ones. CEG and converge are the in-process doubles of the unit suite, so no
provider is ever called.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import patch

import pytest
import pytest_asyncio
from sqlalchemy import func, select

from app.core.config import get_settings
from app.engines import sweep_handlers
from app.engines.enrichment_sweep import SweepRefusedError
from app.services import pg_store
from app.services.pg_models import EnrichmentSweepRecord, EnrichmentSweepResult
from app.services.sweep_store import COMPLETED, RUNNING, PgSweepStore, SweepRecord
from tests.conftest import skip_or_fail_unavailable
from tests.unit.test_enrichment_sweep import (
    READER,
    TENANT,
    Converge,
    Graph,
    _env,  # noqa: F401 -- the autouse settings fixture (flag on, $1.00 per converge)
    candidates,
)

pytestmark = pytest.mark.integration

DB_URL = os.environ.get("EIE_TEST_DATABASE_URL", "")
OTHER = "othertenant"
DAY_1, DAY_2 = date(2026, 11, 22), date(2026, 11, 23)


@pytest_asyncio.fixture
async def store() -> AsyncIterator[PgSweepStore]:
    if not DB_URL:
        skip_or_fail_unavailable("EIE_TEST_DATABASE_URL not set")
    pg_store.init_engine(DB_URL, pool_size=10, max_overflow=10)
    engine = pg_store._engine
    assert engine is not None
    try:
        async with engine.begin() as conn:
            await conn.run_sync(pg_store.Base.metadata.drop_all)
            await conn.run_sync(pg_store.Base.metadata.create_all)
    except OSError as exc:
        await pg_store.close_engine()
        skip_or_fail_unavailable(f"PostgreSQL unreachable: {exc}")
    yield PgSweepStore()
    await sweep_handlers.wait_for_background_sweeps()
    await pg_store.close_engine()


class _Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Iterator[_Clock]:
    yield _Clock(datetime.now(UTC))


def _wire(store: PgSweepStore, clock: _Clock, converge: Converge | None = None) -> Converge:
    converge = converge or Converge()
    sweep_handlers.init_sweep(
        reader=READER, store=store, assess=Graph(), converge=converge, clock=clock
    )
    return converge


async def _sweep(n: int, key: str, budget: float = 50) -> dict[str, Any]:
    reply = await sweep_handlers.handle_enrichment_sweep(
        TENANT, {"candidates": candidates(n), "daily_budget_usd": budget, "idempotency_key": key}
    )
    await sweep_handlers.wait_for_background_sweeps()
    return reply


async def _count(model: Any) -> int:
    async with pg_store.get_session() as session:
        return int((await session.execute(select(func.count()).select_from(model))).scalar_one())


# ── S05: the cap holds under concurrency, per tenant and UTC day ───────────


@pytest.mark.asyncio
async def test_s05_concurrent_reservations_near_the_cap_never_overspend(
    store: PgSweepStore,
) -> None:
    cap = Decimal("5")
    cells = [(t, d) for t in (TENANT, OTHER) for d in (DAY_1, DAY_2)]
    # Bring every (tenant, day) near its cap first: $4.40 of $5.00 used.
    for tenant, day in cells:
        assert await store.reserve(tenant, day, Decimal("4"), cap)
        await store.settle(tenant, day, Decimal("4"), Decimal("4.40"))
    # Then 25 concurrent $0.30 reservations per cell, all cells interleaved:
    # exactly two fit ($5.00), a third would be $5.30.
    calls = [(t, d) for _ in range(25) for t, d in cells]
    granted = await asyncio.gather(*(store.reserve(t, d, Decimal("0.30"), cap) for t, d in calls))
    by_cell = dict.fromkeys(cells, 0)
    for cell, ok in zip(calls, granted, strict=True):
        by_cell[cell] += int(ok)
    assert by_cell == dict.fromkeys(cells, 2)
    for tenant, day in cells:
        ledger = await store.ledger(tenant, day)
        assert ledger.spent_usd + ledger.reserved_usd == cap
        assert (ledger.spent_usd, ledger.reserved_usd) == (Decimal("4.40"), Decimal("0.60"))


@pytest.mark.asyncio
async def test_s05_one_tenant_day_at_its_cap_never_blocks_another(store: PgSweepStore) -> None:
    cap = Decimal("1")
    assert await store.reserve(TENANT, DAY_1, cap, cap)
    others = await asyncio.gather(
        store.reserve(TENANT, DAY_2, cap, cap),
        store.reserve(OTHER, DAY_1, cap, cap),
        store.reserve(OTHER, DAY_2, cap, cap),
        store.reserve(TENANT, DAY_1, Decimal("0.000001"), cap),
    )
    assert others == [True, True, True, False]


# ── S06: replay on the durable store ───────────────────────────────────────


@pytest.mark.asyncio
async def test_s06_a_replay_returns_the_original_answer_and_reserves_nothing(
    store: PgSweepStore, clock: _Clock
) -> None:
    converge = _wire(store, clock)
    first = await _sweep(3, key="s06")
    ledger = await store.ledger(TENANT, clock().date())
    rows = await _count(EnrichmentSweepResult)
    replay = await sweep_handlers.handle_enrichment_sweep(
        TENANT, {"candidates": candidates(6), "daily_budget_usd": 1, "idempotency_key": "s06"}
    )
    await sweep_handlers.wait_for_background_sweeps()
    assert replay == first
    assert await store.ledger(TENANT, clock().date()) == ledger
    assert await _count(EnrichmentSweepResult) == rows == 3
    assert await _count(EnrichmentSweepRecord) == 1
    assert len(converge.bodies) == 3


# ── S08: a stale worker is closed; partial failure is not `completed` ──────


@pytest.mark.asyncio
async def test_s08_close_stale_sweeps_closes_a_dead_worker_and_counts_only_completed(
    store: PgSweepStore, clock: _Clock
) -> None:
    _wire(store, clock)
    record = SweepRecord(
        sweep_id="s08-dead",
        tenant_id=TENANT,
        idempotency_key="s08-dead",
        day=clock().date(),
        effective_budget_usd=Decimal("5"),
        candidates=tuple(candidates(4)),
        state=RUNNING,
    )
    await store.create_sweep(record)
    # The dead worker stored one completed and one failed reply, then died.
    await store.add_result(record.sweep_id, 1, "rec-0000", {"state": "completed"}, Decimal("0.1"))
    await store.add_result(record.sweep_id, 2, "rec-0001", {"state": "failed"}, Decimal("0.1"))

    assert await sweep_handlers.close_stale_sweeps() == []  # not stale yet
    clock.now = clock.now + sweep_handlers.SWEEP_STALE_AFTER + timedelta(minutes=1)
    assert await sweep_handlers.close_stale_sweeps() == [record.sweep_id]

    page = await sweep_handlers.handle_enrichment_sweep_results(
        TENANT, {"sweep_id": record.sweep_id}
    )
    assert page["state"] == COMPLETED
    assert page["stats"]["enriched"] == 1
    assert page["stats"]["converge_state_failed"] == 1
    assert page["stats"]["sweep_failed"] == 2
    assert {s["entity_id"]: s["reason"] for s in page["skipped"]} == {
        "rec-0002": "sweep_failed",
        "rec-0003": "sweep_failed",
    }
    assert await sweep_handlers.close_stale_sweeps() == []  # closing twice is a no-op


# ── S09: paging, cursor, TTL purge, tenant isolation ───────────────────────


@pytest.mark.asyncio
async def test_s09_results_page_by_the_configured_size_and_cursor(
    store: PgSweepStore, clock: _Clock
) -> None:
    with patch.dict(os.environ, {"L9_SWEEP_RESULTS_PAGE_SIZE": "2"}):
        get_settings.cache_clear()
        _wire(store, clock)
        out = await _sweep(5, key="s09-pages")
        pages, cursor = [], None
        while True:
            request = {"sweep_id": out["sweep_id"]}
            if cursor is not None:
                request["cursor"] = cursor
            page = await sweep_handlers.handle_enrichment_sweep_results(TENANT, request)
            again = await sweep_handlers.handle_enrichment_sweep_results(TENANT, request)
            assert again == page, "the same request returns the same page"
            pages.append(page)
            cursor = page["next_cursor"]
            if cursor is None:
                break
    assert [len(p["results"]) for p in pages] == [2, 2, 1]
    assert [p["next_cursor"] for p in pages] == ["2", "4", None]
    entity_ids = [r["entity_id"] for p in pages for r in p["results"]]
    assert entity_ids == sorted(set(entity_ids)) and len(entity_ids) == 5
    with pytest.raises(SweepRefusedError) as refused:
        await sweep_handlers.handle_enrichment_sweep_results(
            TENANT, {"sweep_id": out["sweep_id"], "cursor": "not-a-cursor"}
        )
    assert refused.value.code == "invalid_request"


@pytest.mark.asyncio
async def test_s09_an_expired_sweep_is_not_found_then_purged_by_the_sweep_action(
    store: PgSweepStore, clock: _Clock
) -> None:
    _wire(store, clock)
    old = await _sweep(2, key="s09-old")
    clock.now = clock.now + timedelta(hours=get_settings().l9_sweep_result_ttl_hours + 1)
    with pytest.raises(SweepRefusedError) as refused:
        await sweep_handlers.handle_enrichment_sweep_results(TENANT, {"sweep_id": old["sweep_id"]})
    assert refused.value.code == "sweep_not_found"
    # The results action is read-only: the rows are still there.
    assert await store.get_sweep(TENANT, old["sweep_id"]) is not None
    assert await _count(EnrichmentSweepResult) == 2
    # The next sweep purges the expired one and its results.
    new = await _sweep(1, key="s09-new")
    assert await store.get_sweep(TENANT, old["sweep_id"]) is None
    assert await _count(EnrichmentSweepRecord) == 1
    assert [r.entity_id for r in await store.results_page(new["sweep_id"], 0, 10)] == ["rec-0000"]


@pytest.mark.asyncio
async def test_s09_another_tenant_gets_sweep_not_found(store: PgSweepStore, clock: _Clock) -> None:
    _wire(store, clock)
    out = await _sweep(1, key="s09-tenant")
    for cursor in (None, "0"):
        request = {"sweep_id": out["sweep_id"]}
        if cursor is not None:
            request["cursor"] = cursor
        with pytest.raises(SweepRefusedError) as refused:
            await sweep_handlers.handle_enrichment_sweep_results(OTHER, request)
        assert refused.value.code == "sweep_not_found"
    # The owner still reads it.
    page = await sweep_handlers.handle_enrichment_sweep_results(
        TENANT, {"sweep_id": out["sweep_id"]}
    )
    assert page["state"] == COMPLETED and len(page["results"]) == 1

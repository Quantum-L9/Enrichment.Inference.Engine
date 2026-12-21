"""Sweep `focus_fields` end to end on PostgreSQL (contract section 8, ADR-014).

Contract: docs/contracts/enrichment-sweep.md section 8 (revision 1).

The sweep is driven through its public entry point, `handle_enrichment_sweep`,
into the production `PgSweepStore` (sweep record, results and the per tenant,
per UTC day budget ledger are real PostgreSQL rows) and on into the canonical
`handle_converge` and the real convergence loop. The doubles are exactly the
ones `tests/unit/test_sweep_closed_loop.py` uses, and nothing the sweep decides:

* CEG's `health-assess` answer (`Graph`): the readiness the graph engine reports;
* the provider call (`enrich_entity`): the external LLM/web research;
* converge's KB/graph side effects (`_persist_and_sync`): recorded, not run.

Proved here, against the durable store:

(a) with the flag on, only the targets a candidate's focus names reach converge
    and the provider, and a candidate without a focus is researched as before;
(b) a candidate whose focus names no readiness target is skipped
    `no_focus_targets`: no converge, no provider call, no result row, and the
    budget ledger has no reservation and no spend;
(c) with the flag off, a candidate carrying `focus_fields` is rejected
    `invalid_candidate` and the rest of the sweep runs unfocused.

Needs a PostgreSQL the test may own: `EIE_TEST_DATABASE_URL`
(`postgresql+asyncpg://...`). Every test drops and recreates the schema.
Without it the module skips -- or fails under `EIE_REQUIRE_INTEGRATION=1`.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator
from decimal import Decimal
from typing import Any
from unittest.mock import patch

import pytest
import pytest_asyncio
from sqlalchemy import func, select

from app.core.config import get_settings
from app.engines import handlers as eie_handlers
from app.engines import sweep_handlers
from app.models.schemas import EnrichRequest, EnrichResponse
from app.services import pg_store
from app.services.graph_return_channel import GraphReturnChannel
from app.services.pg_models import EnrichmentSweepResult, SweepBudgetLedger
from app.services.side_effect_coordinator import SideEffectReport
from app.services.sweep_store import COMPLETED, LedgerState, PgSweepStore
from tests.conftest import skip_or_fail_unavailable
from tests.unit.test_enrichment_sweep import (
    FIELDS,
    NOW,
    READER,
    TENANT,
    Graph,
    _env,  # noqa: F401 -- the autouse settings fixture (flag on, $1.00 per converge)
    candidates,
    fetch_all,
    healthy,
)

pytestmark = pytest.mark.integration

DB_URL = os.environ.get("EIE_TEST_DATABASE_URL", "")
FOCUS_FLAG = "L9_ENRICHMENT_SWEEP_FOCUS_FIELDS_ENABLED"
# CEG reports three gaps: two the cartridge declares, one it does not.
DECLARED, OTHER = FIELDS[0], FIELDS[1]
NOT_REPORTED = FIELDS[2]  # declared, but never a readiness target below
UNDECLARED = "not_a_declared_field"
ZERO = LedgerState(Decimal(0), Decimal(0))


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


class _Provider:
    """Stands in for the provider call only; records every request it is given."""

    def __init__(self) -> None:
        self.requests: list[EnrichRequest] = []

    async def __call__(self, request: EnrichRequest, *args: Any, **kwargs: Any) -> EnrichResponse:
        self.requests.append(request)
        return EnrichResponse(fields={}, confidence=0.5, tokens_used=10, state="completed")

    def researched(self) -> dict[str, set[str]]:
        """Per entity, every field the provider was asked to research."""
        asked: dict[str, set[str]] = {}
        for request in self.requests:
            entity_id = request.entity_id or str(request.entity.get("id"))
            names = {name for name in (request.schema_ or {}) if name != "confidence"}
            asked.setdefault(entity_id, set()).update(names)
        return asked


class _Live:
    """The real converge path with only the provider and its side effects doubled."""

    def __init__(self) -> None:
        self.provider = _Provider()
        self.bodies: list[dict[str, Any]] = []
        self.persisted: list[dict[str, Any]] = []

    def targets(self) -> dict[str, list[str]]:
        """Per entity, the targets the sweep sent to converge."""
        return {b["entity_id"]: [t["field"] for t in b["targets"]] for b in self.bodies}


@pytest.fixture
def live() -> Iterator[_Live]:
    saved = (eie_handlers._kb, eie_handlers._idem, eie_handlers._domain_reader)
    state = _Live()
    real_converge = eie_handlers.handle_converge

    async def _spy(tenant: str, body: dict[str, Any]) -> dict[str, Any]:
        state.bodies.append(body)
        return await real_converge(tenant, body)

    async def _persist(*args: Any, **kwargs: Any) -> SideEffectReport:
        state.persisted.append(kwargs)
        return SideEffectReport(key="no-persist")

    GraphReturnChannel.reset_instance()
    eie_handlers.init_handlers(kb=None, idem=None, domain_reader=READER)
    try:
        with (
            patch("app.engines.enrichment_orchestrator.enrich_entity", state.provider),
            patch("app.engines.handlers._persist_and_sync", _persist),
            patch("app.engines.handlers.handle_converge", _spy),
        ):
            yield state
    finally:
        GraphReturnChannel.reset_instance()
        eie_handlers._kb, eie_handlers._idem, eie_handlers._domain_reader = saved


@pytest.fixture
def focus_on() -> Iterator[None]:
    with patch.dict(os.environ, {FOCUS_FLAG: "true"}):
        get_settings.cache_clear()
        try:
            yield
        finally:
            get_settings.cache_clear()


def _wire(store: PgSweepStore) -> None:
    # converge is left unset: the sweep runs the canonical converge handler.
    graph = Graph(
        lambda payload: {
            "entities": [
                healthy(e["entity_id"], gaps=[DECLARED, OTHER, UNDECLARED], targets=[], score=0.3)
                for e in payload["entities"]
            ]
        }
    )
    sweep_handlers.init_sweep(reader=READER, store=store, assess=graph, clock=lambda: NOW)


async def _sweep(rows: list[dict[str, Any]], key: str, budget: float = 10.0) -> dict[str, Any]:
    reply = await sweep_handlers.handle_enrichment_sweep(
        TENANT, {"candidates": rows, "daily_budget_usd": budget, "idempotency_key": key}
    )
    await sweep_handlers.wait_for_background_sweeps()
    return reply


async def _count(model: Any) -> int:
    async with pg_store.get_session() as session:
        return int((await session.execute(select(func.count()).select_from(model))).scalar_one())


# ── (a) only the focused targets are researched ────────────────────────────


@pytest.mark.asyncio
@pytest.mark.usefixtures("focus_on")
async def test_only_the_focused_targets_reach_converge_and_the_provider(
    store: PgSweepStore, live: _Live
) -> None:
    _wire(store)
    rows = candidates(2)
    rows[0]["focus_fields"] = [DECLARED, UNDECLARED, NOT_REPORTED]
    reply = await _sweep(rows, "focus-a")
    assert reply["accepted"] == ["rec-0000", "rec-0001"]
    assert reply["rejected"] == []

    # Converge gets the focus intersected with CEG's declared readiness targets;
    # the candidate without a focus gets every declared readiness target.
    assert live.targets() == {"rec-0000": [DECLARED], "rec-0001": [DECLARED, OTHER]}
    # And so does the provider: nothing outside a candidate's targets is researched.
    researched = live.provider.researched()
    assert set(researched) == {"rec-0000", "rec-0001"}
    assert researched["rec-0000"] == {DECLARED}
    assert researched["rec-0001"] <= {DECLARED, OTHER}

    page = await fetch_all(reply["sweep_id"])
    assert page["state"] == COMPLETED
    assert [r["entity_id"] for r in page["results"]] == ["rec-0000", "rec-0001"]
    assert page["skipped"] == []
    assert page["stats"]["enriched"] == 2
    assert page["stats"]["targets_dropped_unfocused"] == 1  # OTHER, for rec-0000
    assert page["stats"]["targets_dropped_undeclared"] == 2
    assert len(live.persisted) == 2

    # The focus is durable with the sweep record, as received.
    record = await store.get_sweep(TENANT, reply["sweep_id"])
    assert record is not None
    assert record.candidates[0]["focus_fields"] == [DECLARED, UNDECLARED, NOT_REPORTED]
    assert "focus_fields" not in record.candidates[1]
    ledger = await store.ledger(TENANT, NOW.date())
    assert ledger.reserved_usd == Decimal(0)
    assert Decimal(0) < ledger.spent_usd <= Decimal(2)


# ── (b) no focus target: skipped, nothing reserved or spent ────────────────


@pytest.mark.asyncio
@pytest.mark.usefixtures("focus_on")
async def test_a_member_without_focus_targets_is_skipped_and_reserves_and_spends_nothing(
    store: PgSweepStore, live: _Live
) -> None:
    _wire(store)
    # Neither focus names a declared readiness target: there is nothing to research.
    rows = candidates(2)
    rows[0]["focus_fields"] = [NOT_REPORTED]
    rows[1]["focus_fields"] = [UNDECLARED]
    reply = await _sweep(rows, "focus-b")
    assert reply["accepted"] == ["rec-0000", "rec-0001"]

    page = await fetch_all(reply["sweep_id"])
    assert page["state"] == COMPLETED
    assert page["results"] == []
    assert page["skipped"] == [
        {"entity_id": "rec-0000", "reason": "no_focus_targets"},
        {"entity_id": "rec-0001", "reason": "no_focus_targets"},
    ]
    assert page["stats"]["no_focus_targets"] == 2
    assert page["stats"]["targets_dropped_unfocused"] == 4
    assert page["budget"]["spent_usd"] == 0
    assert page["budget"]["remaining_usd"] == page["budget"]["effective_usd"]

    # Nothing was researched, reserved or spent -- in the durable ledger too.
    assert live.bodies == []
    assert live.provider.requests == []
    assert live.persisted == []
    assert await store.ledger(TENANT, NOW.date()) == ZERO
    assert await _count(SweepBudgetLedger) == 0
    assert await _count(EnrichmentSweepResult) == 0


@pytest.mark.asyncio
@pytest.mark.usefixtures("focus_on")
async def test_a_skipped_member_adds_nothing_to_its_researched_neighbours_spend(
    store: PgSweepStore, live: _Live
) -> None:
    """The skip costs nothing next to a candidate that is researched in the same sweep."""
    _wire(store)
    alone = candidates(1)
    alone[0]["focus_fields"] = [DECLARED]
    await _sweep(alone, "focus-b-alone")
    spent_alone = await store.ledger(TENANT, NOW.date())
    calls_alone = len(live.provider.requests)
    assert spent_alone.spent_usd > 0 and calls_alone > 0

    rows = candidates(2)
    rows[0]["focus_fields"] = [DECLARED]
    rows[1]["focus_fields"] = [UNDECLARED]
    reply = await _sweep(rows, "focus-b-mixed")
    page = await fetch_all(reply["sweep_id"])
    assert page["skipped"] == [{"entity_id": "rec-0001", "reason": "no_focus_targets"}]
    assert [r["entity_id"] for r in page["results"]] == ["rec-0000"]
    assert live.targets() == {"rec-0000": [DECLARED]}
    assert "rec-0001" not in live.provider.researched()
    # The second sweep spent exactly what the first did: one converge, not two.
    both = await store.ledger(TENANT, NOW.date())
    assert both.reserved_usd == Decimal(0)
    assert both.spent_usd == spent_alone.spent_usd * 2
    assert len(live.provider.requests) == calls_alone * 2


# ── (c) flag off: `focus_fields` is an unknown member ──────────────────────


@pytest.mark.asyncio
async def test_with_the_flag_off_a_member_carrying_focus_fields_is_invalid_candidate(
    store: PgSweepStore, live: _Live
) -> None:
    assert get_settings().l9_enrichment_sweep_focus_fields_enabled is False
    _wire(store)
    rows = candidates(2)
    rows[0]["focus_fields"] = [DECLARED]
    reply = await _sweep(rows, "focus-c")
    assert reply["accepted"] == ["rec-0001"]
    assert reply["rejected"] == [{"entity_id": "rec-0000", "reason": "invalid_candidate"}]

    # The rejected candidate is neither stored, researched nor charged; the one
    # that went on is researched on every declared readiness target, as before.
    record = await store.get_sweep(TENANT, reply["sweep_id"])
    assert record is not None
    assert [c["entity_id"] for c in record.candidates] == ["rec-0001"]
    assert all("focus_fields" not in c for c in record.candidates)
    assert live.targets() == {"rec-0001": [DECLARED, OTHER]}
    assert set(live.provider.researched()) == {"rec-0001"}
    page = await fetch_all(reply["sweep_id"])
    assert [r["entity_id"] for r in page["results"]] == ["rec-0001"]
    assert "targets_dropped_unfocused" not in page["stats"]
    assert "no_focus_targets" not in page["stats"]
    assert await _count(EnrichmentSweepResult) == 1

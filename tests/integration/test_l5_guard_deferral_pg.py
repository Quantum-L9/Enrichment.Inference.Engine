"""Lane L5-GUARD, master condition 2: deferred intents are durable, bounded, observable, replayed in order.

Red tests written by the auditor before the build (CTO AUDIT-8, GATE L5-GUARD).
Run against a real PostgreSQL (``EIE_TEST_DATABASE_URL``); without one the
module skips, and fails under ``EIE_REQUIRE_INTEGRATION=1``, like
``tests/integration/test_graph_intent_store_pg.py``, whose fixtures it reuses.

A row the guard holds back (tenant not live) settles its intent ``deferred``
with reason ``contract_unproven``: it spends no attempt, is never claimed while
deferred, survives a restart, is visible per tenant with its reason in the
operator view (``graph_intent_status_counts`` and ``last_error``), is bounded by
count and by age (the oldest dropped first, logged, counted, never silently),
and once the tenant is live every deferred intent is released and claimed in
its original order: never an older intent after a newer one for the same entity
(CTO answer 4: no collapse).

Interface the tests fix (a builder who needs another name raises a
CTO-QUESTION, never edits this file):

* ``settle_graph_intent(..., outcome="deferred", error="contract_unproven")``;
* ``release_deferred_graph_intents(tenant_id) -> int``;
* ``bound_deferred_graph_intents(tenant_id, *, max_count, max_age, now=None)``
  returning the dropped intents, each left ``failed_terminal`` with
  ``last_error`` ``"deferral_bound:count"`` or ``"deferral_bound:age"`` and
  logged as ``graph_intent_deferred_dropped``.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L5-GUARD (auditor red tests, AUDIT-8)
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch

import pytest

from app.services import pg_store
from tests.integration.test_graph_intent_store_pg import DB_URL, TENANT, _save, _spec, db

pytestmark = pytest.mark.integration

__all__ = ["db"]  # the shared PostgreSQL fixture


async def _park_behind_deferred(key: str, *, now: datetime | None = None) -> bool:
    """Park ``key`` deferred when an older version of its subject is deferred; whether it did.

    Decision L5-GUARD-C (store-level hold): a deferred version holds every newer
    version of its subject, so the newer one can no longer be claimed to be
    deferred. Fixture setup only: it constructs the state a never-sent deferral
    leaves (``settle_graph_intent(outcome="deferred")`` after a refunded first
    claim: ``deferred``, ``contract_unproven``, no attempt, no lease, no
    ``resolved_at``), the state several deferred versions of one subject are in
    whatever made them so. It never claims the newer version.
    """
    from sqlalchemy import select, update

    row = pg_store.GraphSyncIntent
    async with pg_store.get_session() as session:
        intent = (
            await session.execute(select(row).where(row.tenant_id == TENANT, row.effect_key == key))
        ).scalar_one()
        older_deferred = (
            await session.execute(
                select(row.id).where(
                    row.tenant_id == TENANT,
                    row.entity_id == intent.entity_id,
                    row.endpoint == intent.endpoint,
                    row.seq < intent.seq,
                    row.state == pg_store.GRAPH_INTENT_DEFERRED,
                )
            )
        ).first()
        if older_deferred is None:
            return False
        parked = await session.execute(
            update(row)
            .where(row.id == intent.id, row.state == pg_store.GRAPH_INTENT_PENDING)
            .values(
                state=pg_store.GRAPH_INTENT_DEFERRED,
                last_error="contract_unproven",
                updated_at=now or datetime.now(UTC),
            )
            .returning(row.id)
        )
        if parked.first() is None:
            raise RuntimeError(f"fixture could not park {key!r} deferred")
    return True


async def _defer(key: str, *, entity_id: str = "d-1", now: datetime | None = None) -> None:
    """Commit an intent, claim it and settle it ``deferred`` as the guard does.

    A version behind a deferred older one is held (decision L5-GUARD-C), so it
    is parked deferred without a claim (``_park_behind_deferred``).
    """
    await _save(_spec(key, entity_id=entity_id), entity_id=entity_id)
    if await _park_behind_deferred(key, now=now):
        return
    (claimed,) = await pg_store.claim_graph_intents(
        owner="w1", lease_seconds=30, tenant_id=TENANT, effect_key=key, now=now
    )
    state = await pg_store.settle_graph_intent(
        claimed.id, owner=claimed.lease_owner, outcome="deferred", error="contract_unproven"
    )
    assert state == "deferred"


async def drain(*, now: datetime) -> list[Any]:
    """Claim and acknowledge until nothing is claimable; returns the claims in order.

    The queue hands out one version per subject at a time (``claimable`` waits
    on an older pending or dispatching version), so one claim call never shows a
    whole replay.
    """
    order: list[Any] = []
    for _ in range(50):
        claimed = await pg_store.claim_graph_intents(
            owner="w9", lease_seconds=30, limit=10, now=now
        )
        if not claimed:
            return order
        for record in claimed:
            order.append(record)
            state = await pg_store.settle_graph_intent(
                record.id,
                owner=record.lease_owner,
                outcome="acknowledged",
                ack={"status": "success"},
                now=now,
            )
            assert state == "acknowledged"
    raise AssertionError("the replay never drained")


async def test_a_deferred_intent_spends_no_attempt_and_is_never_claimed(db: None) -> None:
    await _defer("op-1")
    intent = await pg_store.get_graph_intent(TENANT, "op-1")
    assert intent is not None
    assert intent.state == "deferred" and intent.last_error == "contract_unproven"
    assert intent.attempts == 0, "a deferral is not a failed attempt"
    far = datetime.now(UTC) + timedelta(days=30)
    assert await pg_store.claim_graph_intents(owner="w2", lease_seconds=30, now=far) == []


async def test_repeated_deferrals_never_accumulate_attempts(db: None) -> None:
    """A tenant that stays unproven must not exhaust ``max_attempts`` by deferring."""
    await _defer("op-1")
    far = datetime.now(UTC) + timedelta(days=1)
    for _ in range(2):
        assert await pg_store.release_deferred_graph_intents(TENANT) == 1
        (claimed,) = await pg_store.claim_graph_intents(
            owner="w2", lease_seconds=30, tenant_id=TENANT, effect_key="op-1", now=far
        )
        state = await pg_store.settle_graph_intent(
            claimed.id, owner=claimed.lease_owner, outcome="deferred", error="contract_unproven"
        )
        assert state == "deferred"
        intent = await pg_store.get_graph_intent(TENANT, "op-1")
        assert intent is not None
        assert (intent.state, intent.attempts) == ("deferred", 0)


async def test_deferred_intents_survive_restart(db: None) -> None:
    await _defer("op-1")
    await pg_store.close_engine()
    pg_store.init_engine(DB_URL, pool_size=5, max_overflow=5)
    intent = await pg_store.get_graph_intent(TENANT, "op-1")
    assert intent is not None and intent.state == "deferred"


async def test_deferred_count_is_observable_per_tenant_with_reason(db: None) -> None:
    for n in range(3):
        await _defer(f"op-{n}", entity_id=f"d-{n}")
    counts = await pg_store.graph_intent_status_counts(TENANT)
    assert counts.get("deferred") == 3
    for n in range(3):
        intent = await pg_store.get_graph_intent(TENANT, f"op-{n}")
        assert intent is not None and intent.last_error == "contract_unproven"
    assert (await pg_store.graph_intent_status_counts("another-tenant")).get("deferred", 0) == 0


async def test_deferral_is_bounded_by_count_dropping_the_oldest(db: None) -> None:
    for n in range(4):
        await _defer(f"op-{n}", entity_id=f"d-{n}")
    with patch.object(pg_store, "logger") as log:
        dropped = await pg_store.bound_deferred_graph_intents(
            TENANT, max_count=3, max_age=timedelta(days=7)
        )
    assert [d.effect_key for d in dropped] == ["op-0"], "the oldest is dropped first"
    oldest = await pg_store.get_graph_intent(TENANT, "op-0")
    assert oldest is not None
    assert (oldest.state, oldest.last_error) == ("failed_terminal", "deferral_bound:count")
    events = [c.args[0] for c in log.warning.call_args_list + log.error.call_args_list]
    assert "graph_intent_deferred_dropped" in events, "a drop is never silent"
    counts = await pg_store.graph_intent_status_counts(TENANT)
    assert counts.get("deferred") == 3 and counts.get("failed_terminal") == 1


async def test_deferral_is_bounded_by_age(db: None) -> None:
    await _defer("op-old")
    later = datetime.now(UTC) + timedelta(days=8)
    with patch.object(pg_store, "logger") as log:
        dropped = await pg_store.bound_deferred_graph_intents(
            TENANT, max_count=100, max_age=timedelta(days=7), now=later
        )
    assert [d.effect_key for d in dropped] == ["op-old"]
    intent = await pg_store.get_graph_intent(TENANT, "op-old")
    assert intent is not None
    assert (intent.state, intent.last_error) == ("failed_terminal", "deferral_bound:age")
    events = [c.args[0] for c in log.warning.call_args_list + log.error.call_args_list]
    assert "graph_intent_deferred_dropped" in events


async def test_no_deferred_intent_is_dropped_silently(db: None) -> None:
    for n in range(5):
        await _defer(f"op-{n}", entity_id=f"d-{n}")
    before = (await pg_store.graph_intent_status_counts(TENANT)).get("deferred", 0)
    with patch.object(pg_store, "logger") as log:
        dropped = await pg_store.bound_deferred_graph_intents(
            TENANT, max_count=2, max_age=timedelta(days=7)
        )
    after = await pg_store.graph_intent_status_counts(TENANT)
    assert before - len(dropped) == after.get("deferred", 0) == 2
    assert after.get("failed_terminal", 0) == len(dropped) == 3
    logged = [
        c
        for c in log.warning.call_args_list + log.error.call_args_list
        if c.args[0] == "graph_intent_deferred_dropped"
    ]
    assert len(logged) == len(dropped), "every drop is logged with its reason"


async def test_deferred_intents_replay_in_original_order_once_live(db: None) -> None:
    """CTO answer 4: all deferred intents, original order per entity, no collapse."""
    for key, entity in (("op-a1", "a"), ("op-b1", "b"), ("op-a2", "a"), ("op-a3", "a")):
        await _defer(key, entity_id=entity)
    released = await pg_store.release_deferred_graph_intents(TENANT)
    assert released == 4
    claimed = await drain(now=datetime.now(UTC) + timedelta(days=1))
    assert sorted(c.effect_key for c in claimed) == ["op-a1", "op-a2", "op-a3", "op-b1"], (
        "every deferred intent replays exactly once; none is collapsed away"
    )
    order = [c.effect_key for c in claimed if c.entity_id == "a"]
    assert order == ["op-a1", "op-a2", "op-a3"], "never an older intent after a newer one"

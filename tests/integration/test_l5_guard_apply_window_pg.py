"""Lane L5-GUARD: a deferred version whose earlier request may still land holds newer versions.

#473 review (CodeRabbit, pg_store deferred settle): claim 1 of v1 times out,
claim 2 of v1 settles ``deferred``. The timed-out request may still land, so
v1 stays uncertain and its max-apply window (graph_sync_intents.md, rule 5) must
hold v2 of the same subject. A deferral of a version never sent before holds
nothing. Real PostgreSQL (``EIE_TEST_DATABASE_URL``), fixtures shared with
``tests/integration/test_graph_intent_store_pg.py``.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L5-GUARD (#473 review)
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.services import pg_store
from tests.integration.test_graph_intent_store_pg import TENANT, _save, _spec, db

pytestmark = pytest.mark.integration

__all__ = ["db"]  # the shared PostgreSQL fixture

WINDOW = 120.0


async def _claim_one(key: str, now: datetime) -> pg_store.GraphIntentRecord:
    (claimed,) = await pg_store.claim_graph_intents(
        owner="w1", lease_seconds=30, tenant_id=TENANT, effect_key=key, now=now
    )
    return claimed


async def _newer_claimable(now: datetime) -> list[str]:
    claimed = await pg_store.claim_graph_intents(
        owner="w2", lease_seconds=30, limit=10, now=now, max_apply_seconds=WINDOW
    )
    return [record.effect_key for record in claimed]


async def test_a_deferral_after_a_timed_out_send_holds_the_newer_version(db: None) -> None:
    await _save(_spec("v1", entity_id="e-1"), entity_id="e-1")
    t0 = datetime.now(UTC) + timedelta(seconds=1)
    first = await _claim_one("v1", t0)
    # Claim 1 times out: its request may still land.
    assert (
        await pg_store.settle_graph_intent(
            first.id, owner=first.lease_owner, outcome="retry", error="timeout", now=t0
        )
        == "pending"
    )
    second = await _claim_one("v1", t0 + timedelta(seconds=5))
    assert (
        await pg_store.settle_graph_intent(
            second.id,
            owner=second.lease_owner,
            outcome="deferred",
            error="contract_unproven",
            now=t0 + timedelta(seconds=5),
        )
        == "deferred"
    )
    await _save(_spec("v2", entity_id="e-1"), entity_id="e-1")
    inside = t0 + timedelta(seconds=60)
    assert await _newer_claimable(inside) == [], "v2 must wait out v1's apply window"
    after = t0 + timedelta(seconds=5 + WINDOW + 1)
    assert await _newer_claimable(after) == [], (
        "past the window v2 is still held: v1 is deferred (decision L5-GUARD-C)"
    )


async def test_a_first_send_deferral_holds_by_deferral_not_by_window(db: None) -> None:
    """Decision L5-GUARD-C: a deferred version holds v2 until released, then no window holds.

    Corrected test defect (was ``test_a_first_send_deferral_holds_nothing``,
    which asserted v2 claimable while v1 was still deferred: the Case A order).
    A first-send deferral opens no max-apply window, so once v1 is released and
    acknowledged v2 is claimable at once.
    """
    await _save(_spec("v1", entity_id="e-1"), entity_id="e-1")
    t0 = datetime.now(UTC) + timedelta(seconds=1)
    first = await _claim_one("v1", t0)
    await pg_store.settle_graph_intent(
        first.id, owner=first.lease_owner, outcome="deferred", error="contract_unproven", now=t0
    )
    await _save(_spec("v2", entity_id="e-1"), entity_id="e-1")
    assert await _newer_claimable(t0 + timedelta(seconds=1)) == [], "a deferred v1 holds v2"
    assert await pg_store.release_deferred_graph_intents(TENANT, now=t0) == 1
    replay = await _claim_one("v1", t0 + timedelta(seconds=2))
    await pg_store.settle_graph_intent(
        replay.id,
        owner=replay.lease_owner,
        outcome="acknowledged",
        ack={"status": "success"},
        now=t0 + timedelta(seconds=2),
    )
    assert await _newer_claimable(t0 + timedelta(seconds=3)) == ["v2"]


async def _defer_after_retry_in_claim(key: str, now: datetime) -> pg_store.GraphIntentRecord:
    """Claim ``key`` once; the transport retried inside the claim, then it settles deferred."""
    claimed = await _claim_one(key, now)
    error = f"contract_unproven;{pg_store.GRAPH_RETRIED_IN_CLAIM}"
    assert (
        await pg_store.settle_graph_intent(
            claimed.id, owner=claimed.lease_owner, outcome="deferred", error=error, now=now
        )
        == "deferred"
    )
    return claimed


async def test_a_first_claim_deferral_retried_in_claim_holds_the_newer_version(db: None) -> None:
    """#473 review (pg_store.py:1479): the refund must not drop the retried request's hold."""
    await _save(_spec("v1", entity_id="e-1"), entity_id="e-1")
    t0 = datetime.now(UTC) + timedelta(seconds=1)
    await _defer_after_retry_in_claim("v1", t0)
    v1 = await pg_store.get_graph_intent(TENANT, "v1")
    assert v1 is not None
    assert v1.attempts == 0, "a deferral spends no attempt"
    await _save(_spec("v2", entity_id="e-1"), entity_id="e-1")
    assert await _newer_claimable(t0 + timedelta(seconds=60)) == [], (
        "v2 must wait out the window of v1's request retried inside its claim"
    )


async def test_a_retried_in_claim_deferral_holds_while_deferred(db: None) -> None:
    await _save(_spec("v1", entity_id="e-1"), entity_id="e-1")
    t0 = datetime.now(UTC) + timedelta(seconds=1)
    await _defer_after_retry_in_claim("v1", t0)
    await pg_store.bound_deferred_graph_intents(
        TENANT, max_count=0, max_age=timedelta(days=30), now=t0 + timedelta(seconds=1)
    )
    dropped = await pg_store.get_graph_intent(TENANT, "v1")
    assert dropped is not None
    assert dropped.state == "failed_terminal"
    assert dropped.last_error == f"deferral_bound:count;{pg_store.GRAPH_RETRIED_IN_CLAIM}"
    await _save(_spec("v2", entity_id="e-1"), entity_id="e-1")
    inside = t0 + timedelta(seconds=60)
    assert await _newer_claimable(inside) == [], "a dropped retried version still holds v2"
    after = t0 + timedelta(seconds=1 + WINDOW + 1)
    assert await _newer_claimable(after) == ["v2"]


async def test_a_dropped_deferral_after_a_timed_out_send_keeps_holding(db: None) -> None:
    """CodeRabbit advisory (review of 8ee0a828): the bound must not end the window early."""
    await _save(_spec("v1", entity_id="e-1"), entity_id="e-1")
    t0 = datetime.now(UTC) + timedelta(seconds=1)
    first = await _claim_one("v1", t0)
    await pg_store.settle_graph_intent(
        first.id, owner=first.lease_owner, outcome="retry", error="timeout", now=t0
    )
    second = await _claim_one("v1", t0 + timedelta(seconds=5))
    await pg_store.settle_graph_intent(
        second.id,
        owner=second.lease_owner,
        outcome="deferred",
        error="contract_unproven",
        now=t0 + timedelta(seconds=5),
    )
    await pg_store.bound_deferred_graph_intents(
        TENANT, max_count=0, max_age=timedelta(days=30), now=t0 + timedelta(seconds=6)
    )
    await _save(_spec("v2", entity_id="e-1"), entity_id="e-1")
    assert await _newer_claimable(t0 + timedelta(seconds=60)) == []
    assert await _newer_claimable(t0 + timedelta(seconds=6 + WINDOW + 1)) == ["v2"]


async def test_dropping_the_deferred_version_at_the_bound_releases_the_hold(db: None) -> None:
    """Decision L5-GUARD-C (a): the bound ends the hold, so a subject never deadlocks."""
    await _save(_spec("v1", entity_id="e-1"), entity_id="e-1")
    t0 = datetime.now(UTC) + timedelta(seconds=1)
    first = await _claim_one("v1", t0)
    await pg_store.settle_graph_intent(
        first.id, owner=first.lease_owner, outcome="deferred", error="contract_unproven", now=t0
    )
    await _save(_spec("v2", entity_id="e-1"), entity_id="e-1")
    assert await _newer_claimable(t0 + timedelta(seconds=1)) == []
    dropped = await pg_store.bound_deferred_graph_intents(
        TENANT, max_count=0, max_age=timedelta(days=30), now=t0 + timedelta(seconds=2)
    )
    assert [record.effect_key for record in dropped] == ["v1"]
    assert await _newer_claimable(t0 + timedelta(seconds=3)) == ["v2"]


async def test_versions_held_behind_a_deferred_one_are_counted(
    db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Decision L5-GUARD-C (b): held versions show in ``graph_intent_deferred_count``."""
    t0 = datetime.now(UTC) + timedelta(seconds=1)
    for entity in ("e-1", "e-2"):
        await _save(_spec(f"{entity}-v1", entity_id=entity), entity_id=entity)
        first = await _claim_one(f"{entity}-v1", t0)
        await pg_store.settle_graph_intent(
            first.id,
            owner=first.lease_owner,
            outcome="deferred",
            error="contract_unproven",
            now=t0,
        )
    await _save(_spec("e-1-v2", entity_id="e-1"), entity_id="e-1")
    await _save(_spec("e-1-v3", entity_id="e-1"), entity_id="e-1")
    await _save(_spec("e-3-v1", entity_id="e-3"), entity_id="e-3")  # not held
    lines: list[dict[str, object]] = []

    def info(event: str, **fields: object) -> None:
        if event == "graph_intent_deferred_count":
            lines.append(fields)

    monkeypatch.setattr(pg_store.logger, "info", info)
    await pg_store.bound_deferred_graph_intents(
        TENANT, max_count=100, max_age=timedelta(days=30), now=t0
    )
    assert [(line["deferred"], line["held_behind_deferred"]) for line in lines] == [(2, 2)]

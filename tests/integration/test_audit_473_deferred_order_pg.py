"""Audit finding on #473 (lane L5-GUARD): a deferred version still orders its subject.

``claim_graph_intents`` holds a newer version back only while an older version
of the same subject is ``pending`` or ``dispatching`` (``claimable``). A
``deferred`` older version does not hold it. So when a tenant turns live
through ordinary traffic, a newer intent for the same entity is claimed and sent
while the older one is still deferred. When the older one is released, the
supersede rule (``newer_sent``) marks it ``superseded`` and it is never sent.
That breaks lane design 3 and CTO answer 4: every deferred intent replays in
original order per entity, never an older one after a newer one, no collapse
(an older intent may carry fields a newer one lacks).

Observed at #473 head ``1ff43d18`` on a real PostgreSQL: ``op-a2`` claimed while
``op-a1`` deferred; after release ``op-a1`` is ``superseded``
(``superseded_by_newer_version``).

Runs against a real PostgreSQL (``EIE_TEST_DATABASE_URL``), like
``tests/integration/test_l5_guard_deferral_pg.py``, whose helpers it reuses.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L5-GUARD (auditor finding on #473)
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.services import pg_store
from tests.integration.test_graph_intent_store_pg import TENANT, _save, _spec, db
from tests.integration.test_l5_guard_deferral_pg import _defer, drain

pytestmark = pytest.mark.integration

__all__ = ["db"]  # the shared PostgreSQL fixture


async def test_a_newer_version_waits_behind_a_deferred_older_one(db: None) -> None:
    await _defer("op-a1", entity_id="a")
    await _save(_spec("op-a2", entity_id="a"), entity_id="a")
    far = datetime.now(UTC) + timedelta(days=1)
    claimed = await pg_store.claim_graph_intents(owner="w2", lease_seconds=30, limit=10, now=far)
    assert [c.effect_key for c in claimed] == [], (
        "a newer version was claimed while an older one of the same subject is deferred"
    )


async def test_a_released_deferred_version_is_never_superseded_by_a_newer_one(db: None) -> None:
    """Released, the older version replays first and the newer one after it; nothing collapses."""
    await _defer("op-a1", entity_id="a")
    await _save(_spec("op-a2", entity_id="a"), entity_id="a")
    far = datetime.now(UTC) + timedelta(days=1)
    first = await drain(now=far)  # the tenant turned live through ordinary traffic
    assert await pg_store.release_deferred_graph_intents(TENANT) >= 0
    rest = await drain(now=far)
    order = [c.effect_key for c in first + rest if c.entity_id == "a"]
    assert order == ["op-a1", "op-a2"], f"replay order per entity: {order}"
    older = await pg_store.get_graph_intent(TENANT, "op-a1")
    assert older is not None
    assert older.state != "superseded", f"the deferred version collapsed: {older.last_error}"

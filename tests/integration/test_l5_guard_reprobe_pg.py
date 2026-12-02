"""Lane L5-GUARD, re-probe trigger: an unproven tenant with deferred intents is probed on a backoff.

Red tests written by the auditor before the build (CTO DIRECTIVE #470
addendum; pack #472 at ``b84c687``, design 3). Run against a real PostgreSQL
(``EIE_TEST_DATABASE_URL``); without one the module skips, and fails under
``EIE_REQUIRE_INTEGRATION=1``, like ``tests/integration/test_graph_intent_store_pg.py``.

A tenant becomes live only through an answer, so an unproven tenant whose
intents are deferred is probed without waiting for new traffic: once at
process start (``tests/unit/test_l5_guard.py`` pins that), then on the
graph-intent dispatch cycle with the retry backoff (``graph_intent_backoff``,
2 s doubling to a 300 s cap), reset to 2 s by any demotion. Nothing deferred,
no probe. A probe answer that makes the tenant live starts the ordered replay.

A not-live answer to the probe itself keeps the tenant unproven and grows the
backoff: were it a reset, the delay could never double. A demotion is the move
from live to unproven.

Time is a fake clock passed as ``now``; no test sleeps.

Interface the tests fix (a builder who needs another name raises a
CTO-QUESTION, never edits this file):
``SideEffectCoordinator.reprobe_deferred_tenants(settings, *, now) -> list[str]``,
the tenants it probed.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L5-GUARD (auditor red tests, CTO #470 addendum)
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from app.engines.packet_router import PacketRouter
from app.services import pg_store
from app.services.side_effect_coordinator import SideEffectCoordinator
from tests.integration.test_graph_intent_store_pg import TENANT, _save, _spec, db
from tests.integration.test_l5_guard_deferral_pg import _park_behind_deferred, drain
from tests.unit.test_l5_guard import (
    GATE,
    PROBE_FLAGS_OFF,
    PROBE_LIVE,
    ROW_V1,
    _depot_router,
    _packet,
    _v1,
)

pytestmark = pytest.mark.integration

__all__ = ["db"]  # the shared PostgreSQL fixture

SETTINGS = SimpleNamespace(gate_url=GATE)
EPSILON = timedelta(milliseconds=1)


def _backoff(failed_probes: int) -> timedelta:
    return timedelta(
        seconds=pg_store.graph_intent_backoff(failed_probes, base_seconds=2.0, cap_seconds=300.0)
    )


async def _defer(
    router: PacketRouter, key: str, *, entity_id: str = "d-1", capacity: float = 2.5
) -> None:
    """Commit an intent pinned to the router's contract, claim it, settle it deferred."""
    pin = router.graph_sync_pin(TENANT, node_label="Depot")
    assert pin is not None
    spec = _spec(
        key,
        entity_id=entity_id,
        fields={"capacity": capacity},
        endpoint=pin.entity_type,
        contract_digest=pin.contract_digest,
    )
    await _save(spec, entity_id=entity_id)
    # Decision L5-GUARD-C: a version behind a deferred older one is held, never
    # claimed; setup parks it deferred without a claim.
    if await _park_behind_deferred(key):
        return
    (claimed,) = await pg_store.claim_graph_intents(
        owner="w1", lease_seconds=30, tenant_id=TENANT, effect_key=key
    )
    state = await pg_store.settle_graph_intent(
        claimed.id, owner=claimed.lease_owner, outcome="deferred", error="contract_unproven"
    )
    assert state == "deferred"


async def _reprobe(
    coordinator: SideEffectCoordinator, router: PacketRouter, answers: list[Any], *, now: datetime
) -> list[list[dict[str, Any]]]:
    """One re-probe step at ``now``; returns the batches Gate received."""
    assert hasattr(coordinator, "reprobe_deferred_tenants"), (
        "the coordinator has no re-probe step for unproven tenants with deferred intents"
    )
    execute = AsyncMock(side_effect=list(answers))
    with (
        patch.object(router._client, "execute", new=execute),
        patch("app.engines.packet_router.get_router", return_value=router),
    ):
        await coordinator.reprobe_deferred_tenants(SETTINGS, now=now)
    return [list(call.kwargs["payload"]["batch"]) for call in execute.await_args_list]


async def test_no_probe_is_sent_when_nothing_is_deferred(db: None, tmp_path: Path) -> None:
    router = _depot_router(tmp_path)
    await _save(_spec("op-pending"))  # pending, never deferred
    t0 = datetime.now(UTC)
    for offset in (0, 2, 300, 3600):
        batches = await _reprobe(
            SideEffectCoordinator(), router, [PROBE_LIVE()], now=t0 + timedelta(seconds=offset)
        )
        assert batches == [], "an unproven tenant with nothing deferred is never probed"


async def test_deferred_tenant_is_probed_on_the_retry_backoff_up_to_its_cap(
    db: None, tmp_path: Path
) -> None:
    router = _depot_router(tmp_path)
    await _defer(router, "op-1")
    coordinator = SideEffectCoordinator()
    at = datetime.now(UTC)
    assert await _reprobe(coordinator, router, [PROBE_FLAGS_OFF()], now=at) == [[{}]], (
        "the first step probes at once"
    )
    delays = [_backoff(failed) for failed in range(1, 11)]
    assert delays[0] == timedelta(seconds=2) and delays[-1] == timedelta(seconds=300)
    for number, delay in enumerate(delays, start=2):
        early = await _reprobe(coordinator, router, [PROBE_FLAGS_OFF()], now=at + delay - EPSILON)
        assert early == [], f"probe {number} was sent before its {delay} backoff"
        at += delay
        due = await _reprobe(coordinator, router, [PROBE_FLAGS_OFF()], now=at)
        assert due == [[{}]], f"probe {number} was not sent once its {delay} backoff elapsed"


async def test_a_demotion_resets_the_probe_backoff_to_two_seconds(db: None, tmp_path: Path) -> None:
    router = _depot_router(tmp_path)
    await _defer(router, "op-1")
    coordinator = SideEffectCoordinator()
    at = datetime.now(UTC)
    for delay in (timedelta(0), _backoff(1), _backoff(2)):  # three not-live probes: next is 8 s
        at += delay
        assert await _reprobe(coordinator, router, [PROBE_FLAGS_OFF()], now=at) == [[{}]]
    at += _backoff(3)
    live = await _reprobe(coordinator, router, [PROBE_LIVE(), *[ROW_V1()] * 4], now=at)
    assert live[:1] == [[{}]], "the due probe was sent"
    unmapped = _packet(_v1({"id": "d-9", "outcome": "refused", "reason": "writer_node_unmapped"}))
    with patch.object(router._client, "execute", new=AsyncMock(return_value=unmapped)):
        await router.notify_graph_sync(  # the demotion: live to unproven
            tenant_id=TENANT,
            entity_id="d-9",
            fields={"capacity": 1.0},
            domain=TENANT,
            node_label="Depot",
            on_outcome=lambda _outcome: None,
        )
    await _defer(router, "op-2", entity_id="d-2")
    later = at + timedelta(hours=1)
    assert await _reprobe(coordinator, router, [PROBE_FLAGS_OFF()], now=later) == [[{}]]
    early = await _reprobe(
        coordinator, router, [PROBE_FLAGS_OFF()], now=later + _backoff(1) - EPSILON
    )
    assert early == [], "probed before the reset 2 s backoff"
    due = await _reprobe(coordinator, router, [PROBE_FLAGS_OFF()], now=later + _backoff(1))
    assert due == [[{}]], "after a demotion the backoff restarts at 2 s, not where it stood"


async def test_a_live_probe_answer_starts_the_ordered_replay(db: None, tmp_path: Path) -> None:
    router = _depot_router(tmp_path)
    plan = (("op-a1", "a", 1.0), ("op-b1", "b", 2.0), ("op-a2", "a", 3.0), ("op-a3", "a", 4.0))
    for key, entity, capacity in plan:
        await _defer(router, key, entity_id=entity, capacity=capacity)
    batches = await _reprobe(
        SideEffectCoordinator(), router, [PROBE_LIVE(), *[ROW_V1()] * 8], now=datetime.now(UTC)
    )
    assert batches[:1] == [[{}]], "the replay starts from a probe answer"
    counts = await pg_store.graph_intent_status_counts(TENANT)
    assert counts.get("deferred", 0) == 0, f"a live answer releases every deferred intent: {counts}"
    assert counts.get("failed_terminal", 0) == 0, f"no released intent is lost: {counts}"
    sent = [row for batch in batches[1:] for row in batch]
    waiting = await drain(now=datetime.now(UTC) + timedelta(days=1))
    replayed = [row["capacity"] for row in sent if row.get("depot_id") == "a"] + [
        record.fields["capacity"] for record in waiting if record.entity_id == "a"
    ]
    assert replayed == [1.0, 3.0, 4.0], (
        "every deferred intent of the entity replays, never an older one after a newer one"
    )
    delivered = sorted(
        [(row.get("depot_id"), row["capacity"]) for row in sent]
        + [(record.entity_id, record.fields["capacity"]) for record in waiting]
    )
    assert delivered == [("a", 1.0), ("a", 3.0), ("a", 4.0), ("b", 2.0)], (
        "every released intent of every entity is sent or queued exactly once"
    )

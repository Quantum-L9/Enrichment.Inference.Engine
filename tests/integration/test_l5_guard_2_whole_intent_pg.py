"""Lane L5-GUARD-2: while unproven, a row that would lose a shared field defers the whole intent.

Spec: docs/campaigns/last-mile-11-30-26/lanes/L5-GUARD-2-defer-whole-intent.md,
acceptance (b), decision X-CEG-ROWREFUSE option 1. Real PostgreSQL
(``EIE_TEST_DATABASE_URL``); Gate is stubbed at the router's client, as in
``tests/integration/test_l5_guard_reprobe_pg.py``, whose helpers this reuses.

* (b1) a subject CEG has never seen: only the probe reaches Gate, the whole
  intent is deferred (``contract_unproven``) with its full field set, nothing
  ends ``failed_terminal``, and once the tenant is live it replays whole and in
  order;
* (b2) the same for a subject EIE already synced and CEG acknowledged.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L5-GUARD-2 (X-CEG-ROWREFUSE option 1)
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from app.engines.packet_router import PacketRouter
from app.services import pg_store
from app.services.side_effect_coordinator import SideEffectCoordinator
from tests.integration.test_graph_intent_store_pg import TENANT, _save, _spec, db
from tests.integration.test_l5_guard_reprobe_pg import SETTINGS, _reprobe
from tests.unit.test_l5_guard import (
    DEPOT_FIELDS,
    PROBE_FLAGS_OFF,
    PROBE_LIVE,
    ROW_V1,
    SHARED_DEPOT,
    _depot_router,
)

pytestmark = pytest.mark.integration

__all__ = ["db"]  # the shared PostgreSQL fixture


async def _commit(router: PacketRouter, key: str, *, entity_id: str, city: str) -> None:
    """Commit a pending intent pinned to the router's contract, carrying a shared field."""
    pin = router.graph_sync_pin(TENANT, node_label="Depot")
    assert pin is not None
    fields = {**DEPOT_FIELDS, "city": city}
    spec = _spec(
        key,
        entity_id=entity_id,
        fields=fields,
        endpoint=pin.entity_type,
        contract_digest=pin.contract_digest,
    )
    await _save(spec, entity_id=entity_id)


async def _dispatch(router: PacketRouter, answers: list[Any]) -> list[list[dict[str, Any]]]:
    """One recovery pass of the real coordinator; the batches Gate received."""
    execute = AsyncMock(side_effect=list(answers))
    with (
        patch.object(router._client, "execute", new=execute),
        patch("app.engines.packet_router.get_router", return_value=router),
    ):
        await SideEffectCoordinator()._dispatch_due(SETTINGS, limit=10, held=frozenset())
    return [list(call.kwargs["payload"]["batch"]) for call in execute.await_args_list]


async def _assert_deferred_whole(key: str, city: str) -> None:
    intent = await pg_store.get_graph_intent(TENANT, key)
    assert intent is not None
    assert (intent.state, intent.last_error) == ("deferred", "contract_unproven"), intent
    assert intent.attempts == 0, "a deferral spends no attempt"
    assert intent.fields["city"] == city, "the deferred intent keeps its full field set"
    for name in SHARED_DEPOT:
        assert name in intent.fields


async def _replay_live(router: PacketRouter) -> list[dict[str, Any]]:
    batches = await _reprobe(
        SideEffectCoordinator(), router, [PROBE_LIVE(), *[ROW_V1()] * 6], now=datetime.now(UTC)
    )
    assert batches[:1] == [[{}]], "the replay starts from a probe answer"
    return [row for batch in batches[1:] for row in batch]


async def test_b1_an_unseen_subject_defers_the_whole_intent_and_replays_whole(
    db: None, tmp_path: Any
) -> None:
    router = _depot_router(tmp_path)
    await _commit(router, "op-new", entity_id="d-new", city="Austin")
    batches = await _dispatch(router, [PROBE_FLAGS_OFF()])
    assert batches == [[{}]], f"only the probe may reach Gate while unproven: {batches}"
    await _assert_deferred_whole("op-new", "Austin")
    counts = await pg_store.graph_intent_status_counts(TENANT)
    assert counts.get("failed_terminal", 0) == 0, counts

    sent = await _replay_live(router)
    rows = [row for row in sent if row.get("depot_id") == "d-new"]
    assert [row.get("city") for row in rows] == ["Austin"], f"replayed rows: {sent}"
    intent = await pg_store.get_graph_intent(TENANT, "op-new")
    assert intent is not None and intent.state == "acknowledged", intent


async def test_b2_an_acknowledged_subject_defers_the_whole_intent_and_replays_in_order(
    db: None, tmp_path: Any
) -> None:
    router = _depot_router(tmp_path)
    # Live first: CEG acknowledges the subject's first version.
    await _commit(router, "op-1", entity_id="d-seen", city="Austin")
    live = await _dispatch(router, [PROBE_LIVE(), ROW_V1()])
    assert live[0] == [{}] and live[-1][0].get("city") == "Austin"
    first = await pg_store.get_graph_intent(TENANT, "op-1")
    assert first is not None and first.state == "acknowledged", first
    # A restart: every tenant starts unproven; CEG's flags are off.
    restarted = _depot_router(tmp_path)
    await _commit(restarted, "op-2", entity_id="d-seen", city="Dallas")
    await _commit(restarted, "op-3", entity_id="d-seen", city="Houston")
    batches = await _dispatch(restarted, [PROBE_FLAGS_OFF(), PROBE_FLAGS_OFF()])
    assert all(batch == [{}] for batch in batches), f"a data row was sent while unproven: {batches}"
    await _assert_deferred_whole("op-2", "Dallas")
    op3 = await pg_store.get_graph_intent(TENANT, "op-3")
    assert op3 is not None and op3.state == "pending" and op3.attempts == 0, (
        "the newer version waits behind the deferred one (L5-GUARD-C hold), never sent"
    )

    sent = await _replay_live(restarted)
    order = [row.get("city") for row in sent if row.get("depot_id") == "d-seen"]
    assert order == ["Dallas", "Houston"], f"replay order per subject: {order}"

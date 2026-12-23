"""Lane L5-GUARD: the deferred-intent store functions and the recovery error paths.

The store functions' SQL runs against a real PostgreSQL in
``tests/integration/test_l5_guard_deferral_pg.py`` and
``tests/integration/test_l5_guard_reprobe_pg.py``. This module pins, without a
database, the logic around that SQL -- which deferred rows the bound drops and
why, what it logs and returns, the attempt refund of a deferral -- and every
failure path of the recovery pass: each one is logged and leaves the intents
deferred for the next pass, never raises.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L5-GUARD (#473 coverage)
"""

from __future__ import annotations

import asyncio
import math
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from app.services import pg_store
from app.services.side_effect_coordinator import (
    PgGraphIntents,
    SideEffectCoordinator,
    _deferral_bounds,
)

pytestmark = pytest.mark.unit

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
TENANT = "synthco"


# ── a session double for the store functions ─────────────────────────────────


class _Result:
    def __init__(self, rows: list[Any], one: Any = None) -> None:
        self._rows = rows
        self._one = one

    def all(self) -> list[Any]:
        return list(self._rows)

    def scalars(self) -> _Result:
        return self

    def scalar_one_or_none(self) -> Any:
        return self._one

    def scalar_one(self) -> Any:
        # The held-behind-deferred count of the bound (decision L5-GUARD-C).
        return 0


class _Session:
    def __init__(self, result: _Result) -> None:
        self.result = result
        self.statements: list[Any] = []

    async def execute(self, statement: Any) -> _Result:
        self.statements.append(statement)
        return self.result


def _session(result: _Result) -> tuple[Any, _Session]:
    session = _Session(result)

    @asynccontextmanager
    async def get_session() -> AsyncIterator[_Session]:
        yield session

    return get_session, session


def _intent(seq: int, *, created: datetime, state: str = "deferred", attempts: int = 0) -> Any:
    return pg_store.GraphSyncIntent(
        id=uuid.uuid4(),
        seq=seq,
        tenant_id=TENANT,
        effect_key=f"op-{seq}",
        entity_id=f"d-{seq}",
        node_label="Depot",
        domain=TENANT,
        endpoint="depots",
        contract_digest="c" * 64,
        origin="enrich",
        fields={"capacity": float(seq)},
        state=state,
        attempts=attempts,
        max_attempts=8,
        next_attempt_at=created,
        lease_owner="w1#token" if state == "dispatching" else None,
        last_error="contract_unproven" if state == "deferred" else None,
        created_at=created,
        updated_at=created,
    )


# ── pg_store ─────────────────────────────────────────────────────────────────


def test_the_subjects_query_returns_each_tenant_and_node_label_pair() -> None:
    get_session, session = _session(_Result([(TENANT, "Depot"), ("other", None)]))
    with patch.object(pg_store, "get_session", get_session):
        subjects = asyncio.run(pg_store.deferred_graph_intent_subjects())
    assert subjects == [(TENANT, "Depot"), ("other", None)]
    assert len(session.statements) == 1


def test_release_returns_how_many_were_released_and_logs_it() -> None:
    get_session, _ = _session(_Result([(uuid.uuid4(),), (uuid.uuid4(),)]))
    with (
        patch.object(pg_store, "get_session", get_session),
        patch.object(pg_store, "logger") as log,
    ):
        released = asyncio.run(pg_store.release_deferred_graph_intents(TENANT, now=T0))
    assert released == 2
    (call,) = log.info.call_args_list
    assert call.args[0] == "graph_intents_deferred_released"
    assert call.kwargs == {"tenant_id": TENANT, "count": 2}


def test_release_of_nothing_logs_nothing() -> None:
    get_session, _ = _session(_Result([]))
    with (
        patch.object(pg_store, "get_session", get_session),
        patch.object(pg_store, "logger") as log,
    ):
        assert asyncio.run(pg_store.release_deferred_graph_intents(TENANT)) == 0
    log.info.assert_not_called()


def test_the_bound_drops_aged_intents_then_the_oldest_over_the_count() -> None:
    rows = [
        _intent(1, created=T0 - timedelta(days=40)),  # past the age bound
        _intent(2, created=T0 - timedelta(days=3)),
        _intent(3, created=T0 - timedelta(days=2)),
        _intent(4, created=T0 - timedelta(days=1)),
    ]
    get_session, _ = _session(_Result(rows))
    with (
        patch.object(pg_store, "get_session", get_session),
        patch.object(pg_store, "logger") as log,
    ):
        dropped = asyncio.run(
            pg_store.bound_deferred_graph_intents(
                TENANT, max_count=2, max_age=timedelta(days=30), now=T0
            )
        )
    assert [(d.seq, d.state, d.last_error) for d in dropped] == [
        (1, "failed_terminal", "deferral_bound:age"),
        (2, "failed_terminal", "deferral_bound:count"),
    ]
    assert [r.state for r in rows] == ["failed_terminal", "failed_terminal", "deferred", "deferred"]
    (count,) = [c for c in log.info.call_args_list if c.args[0] == "graph_intent_deferred_count"]
    assert count.kwargs["deferred"] == 2 and count.kwargs["dropped"] == 2
    assert count.kwargs["held_behind_deferred"] == 0
    assert count.kwargs["oldest_seq"] == 3
    assert count.kwargs["oldest_age_seconds"] == timedelta(days=2).total_seconds()
    drops = [c for c in log.warning.call_args_list if c.args[0] == "graph_intent_deferred_dropped"]
    assert [c.kwargs["reason"] for c in drops] == ["deferral_bound:age", "deferral_bound:count"]


def test_the_bound_with_nothing_left_reports_an_empty_tenant() -> None:
    rows = [_intent(1, created=T0 - timedelta(days=40))]
    get_session, _ = _session(_Result(rows))
    with (
        patch.object(pg_store, "get_session", get_session),
        patch.object(pg_store, "logger") as log,
    ):
        dropped = asyncio.run(
            pg_store.bound_deferred_graph_intents(
                TENANT, max_count=10, max_age=timedelta(days=30), now=T0
            )
        )
    assert len(dropped) == 1
    (count,) = [c for c in log.info.call_args_list if c.args[0] == "graph_intent_deferred_count"]
    assert count.kwargs["deferred"] == 0
    assert count.kwargs["oldest_seq"] is None and count.kwargs["oldest_age_seconds"] is None


def test_a_deferral_settles_the_claim_and_refunds_its_attempt() -> None:
    row = _intent(1, created=T0, state="dispatching", attempts=1)
    get_session, _ = _session(_Result([], one=row))
    with patch.object(pg_store, "get_session", get_session):
        state = asyncio.run(
            pg_store.settle_graph_intent(
                row.id,
                owner="w1#token",
                outcome="deferred",
                error="contract_unproven",
                now=T0,
            )
        )
    assert state == "deferred"
    assert (row.state, row.last_error, row.attempts) == ("deferred", "contract_unproven", 0)
    assert row.lease_owner is None and row.resolved_at is None


def test_a_deferral_after_an_uncertain_send_anchors_the_apply_window() -> None:
    """Claim 1 may still land, so the deferred version keeps holding newer ones (#473 review)."""
    row = _intent(1, created=T0, state="dispatching", attempts=2)
    get_session, _ = _session(_Result([], one=row))
    with patch.object(pg_store, "get_session", get_session):
        state = asyncio.run(
            pg_store.settle_graph_intent(
                row.id,
                owner="w1#token",
                outcome="deferred",
                error="contract_unproven",
                now=T0,
            )
        )
    assert state == "deferred"
    assert row.attempts == 1 and row.resolved_at == T0


# ── the coordinator's store adapter ──────────────────────────────────────────


def test_the_store_adapter_forwards_to_pg_store() -> None:
    dropped = [SimpleNamespace(seq=1), SimpleNamespace(seq=2)]
    with (
        patch.object(
            pg_store, "deferred_graph_intent_subjects", AsyncMock(return_value=[(TENANT, None)])
        ),
        patch.object(
            pg_store, "bound_deferred_graph_intents", AsyncMock(return_value=dropped)
        ) as bound,
        patch.object(pg_store, "release_deferred_graph_intents", AsyncMock(return_value=3)),
    ):
        store = PgGraphIntents()
        assert asyncio.run(store.deferred_subjects()) == [(TENANT, None)]
        assert asyncio.run(store.bound_deferred(TENANT, max_count=5, max_age=timedelta(1))) == 2
        assert asyncio.run(store.release_deferred(TENANT)) == 3
    bound.assert_awaited_once_with(TENANT, max_count=5, max_age=timedelta(1))


# ── the deferral bounds read from settings ───────────────────────────────────


@pytest.mark.parametrize(
    ("count", "days"),
    [
        ("many", 30),
        (10, "a month"),
        (None, 30),
        (0, 30),
        (-5, 30),
        (10, 0),
        (10, -1),
        (10, math.nan),
        (10, math.inf),
        (10, 1e20),
    ],
    ids=[
        "count-text",
        "days-text",
        "count-none",
        "count-zero",
        "count-negative",
        "days-zero",
        "days-negative",
        "days-nan",
        "days-infinite",
        "days-past-timedelta",
    ],
)
def test_an_unusable_bound_falls_back_to_the_defaults_and_is_logged(count: Any, days: Any) -> None:
    settings = SimpleNamespace(
        l9_graph_sync_deferred_max_count=count, l9_graph_sync_deferred_max_age_days=days
    )
    with patch("app.services.side_effect_coordinator.logger") as log:
        assert _deferral_bounds(settings) == (10_000, timedelta(days=30))
    assert log.warning.call_args.args[0] == "side_effects_graph_deferral_bounds_invalid"


def test_usable_bounds_are_taken_as_configured() -> None:
    settings = SimpleNamespace(
        l9_graph_sync_deferred_max_count="25", l9_graph_sync_deferred_max_age_days=1.5
    )
    assert _deferral_bounds(settings) == (25, timedelta(days=1.5))
    assert _deferral_bounds(SimpleNamespace()) == (10_000, timedelta(days=30))


# ── every recovery failure is logged and never raises ────────────────────────


class _Intents:
    def __init__(self, subjects: Any = None) -> None:
        self.subjects = subjects if subjects is not None else [(TENANT, "Depot")]
        self.bound = AsyncMock(return_value=0)
        self.release = AsyncMock(return_value=0)

    def configured(self) -> bool:
        return True

    async def deferred_subjects(self) -> Any:
        if isinstance(self.subjects, Exception):
            raise self.subjects
        return self.subjects

    async def bound_deferred(self, tenant_id: str, **kwargs: Any) -> int:
        return int(await self.bound(tenant_id, **kwargs))

    async def release_deferred(self, tenant_id: str) -> int:
        return int(await self.release(tenant_id))

    async def claim_due(self, **_: Any) -> list[Any]:
        return []


class _Router:
    def __init__(self, *, live: bool = False, probe: Any = False) -> None:
        self.live = live
        self.probe = probe

    def contract_live(self, tenant_id: str) -> bool:
        return self.live

    def gate_admits(self, tenant_id: str) -> bool:
        return False

    def contract_demotions(self, tenant_id: str) -> int:
        return 0

    async def probe_graph_sync_contract(self, tenant_id: str, *, node_label: str | None) -> bool:
        if isinstance(self.probe, Exception):
            raise self.probe
        return bool(self.probe)


SETTINGS = SimpleNamespace()


def _events(log: Any) -> list[str]:
    return [c.args[0] for c in log.warning.call_args_list]


def _run(coordinator: SideEffectCoordinator, router: Any, coro: Any) -> Any:
    with (
        patch("app.engines.packet_router.get_router", router),
        patch("app.services.side_effect_coordinator.logger") as log,
    ):
        result = asyncio.run(coro(coordinator))
    return result, log


def test_an_unreadable_deferred_scan_is_logged_and_probes_nothing() -> None:
    intents = _Intents(RuntimeError("db down"))
    result, log = _run(
        SideEffectCoordinator(intents=intents),
        lambda _s: _Router(),
        lambda c: c.reprobe_deferred_tenants(SETTINGS, now=T0),
    )
    assert result == []
    assert "side_effects_graph_deferred_scan_failed" in _events(log)


def test_a_failing_bound_is_logged_and_the_pass_continues() -> None:
    intents = _Intents()
    intents.bound.side_effect = RuntimeError("lock timeout")
    result, log = _run(
        SideEffectCoordinator(intents=intents),
        lambda _s: _Router(),
        lambda c: c.recover_graph_intents(SETTINGS),
    )
    assert result == 0
    assert "side_effects_graph_deferred_bound_failed" in _events(log)


def test_an_unavailable_router_is_logged_and_probes_nothing() -> None:
    def broken(_settings: Any) -> Any:
        raise RuntimeError("no gate url")

    result, log = _run(
        SideEffectCoordinator(intents=_Intents()),
        broken,
        lambda c: c.reprobe_deferred_tenants(SETTINGS, now=T0),
    )
    assert result == []
    assert "side_effects_graph_reprobe_unavailable" in _events(log)


def test_a_failing_release_is_logged_and_the_intents_stay_deferred() -> None:
    intents = _Intents()
    intents.release.side_effect = RuntimeError("db down")
    result, log = _run(
        SideEffectCoordinator(intents=intents),
        lambda _s: _Router(live=True),
        lambda c: c.reprobe_deferred_tenants(SETTINGS, now=T0),
    )
    assert result == []
    assert "side_effects_graph_reprobe_failed" in _events(log)


def test_a_probe_that_raises_is_a_not_live_answer_and_moves_the_backoff_on() -> None:
    coordinator = SideEffectCoordinator(intents=_Intents())
    result, log = _run(
        coordinator,
        lambda _s: _Router(probe=RuntimeError("gate reset")),
        lambda c: c.reprobe_deferred_tenants(SETTINGS, now=T0),
    )
    assert result == [TENANT]
    assert "side_effects_graph_reprobe_failed" in _events(log)
    state = coordinator._reprobe[TENANT]
    assert state.failed == 1 and state.due_at == T0 + timedelta(seconds=2)


def test_a_store_without_a_bound_is_released_unbounded() -> None:
    class _NoBound(_Intents):
        bound_deferred = None  # type: ignore[assignment]

    intents = _NoBound()
    intents.release.return_value = 0
    _run(
        SideEffectCoordinator(intents=intents),
        lambda _s: _Router(live=True),
        lambda c: c.reprobe_deferred_tenants(SETTINGS, now=T0),
    )
    intents.release.assert_awaited_once_with(TENANT)


@pytest.mark.asyncio
async def test_a_failing_start_reprobe_is_logged_and_the_loop_keeps_running() -> None:
    coordinator = SideEffectCoordinator(intents=_Intents())
    reprobe = AsyncMock(side_effect=RuntimeError("first pass"))
    with (
        patch.object(SideEffectCoordinator, "reprobe_deferred_tenants", new=reprobe),
        patch("app.services.side_effect_coordinator.logger") as log,
    ):
        assert coordinator.start_graph_recovery(SETTINGS, interval_seconds=3600)
        for _ in range(50):
            if reprobe.await_count:
                break
            await asyncio.sleep(0)
        await asyncio.sleep(0)
        task = coordinator._recovery_task
        assert task is not None and not task.done(), "the loop survives the failed first pass"
        await coordinator.stop_graph_recovery()
    assert "side_effects_graph_start_reprobe_failed" in _events(log)


# ── the router's liveness backstop ───────────────────────────────────────────


def test_a_reader_that_raises_is_read_as_not_live_and_logged() -> None:
    from app.engines.packet_router import _reads_true

    def broken(_ack: Any) -> bool:
        raise KeyError("rows")

    with patch("app.engines.packet_router.logger") as log:
        assert _reads_true(broken, {}) is False
    call = log.warning.call_args
    assert call.args[0] == "graph_sync_contract_answer_unreadable"
    assert call.kwargs["check"] == "broken" and "KeyError" in call.kwargs["error"]


def test_a_probe_without_a_contract_is_unproven_and_sends_nothing(tmp_path: Path) -> None:
    from app.engines.domain_yaml_reader import DomainYamlReader
    from app.engines.packet_router import PacketRouter

    (tmp_path / "domains").mkdir()
    router = PacketRouter(
        gate_url="https://gate-node:8080", domain_reader=DomainYamlReader(tmp_path / "domains")
    )
    with patch.object(router._client, "execute", new=AsyncMock()) as execute:
        live = asyncio.run(router.probe_graph_sync_contract("no-such-tenant"))
    assert live is False
    execute.assert_not_awaited()
    assert router.contract_epoch("no-such-tenant") == 1, "no contract is a demoting answer"

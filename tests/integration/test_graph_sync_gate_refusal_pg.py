"""A graph write Gate refused for want of a permission is delivered once it returns.

Runs against a real PostgreSQL (``EIE_TEST_DATABASE_URL``), like
``tests/integration/test_graph_intent_store_pg.py``. Gate is a stub that answers
403 ``action_not_permitted`` until the permission is restored, then relays CEG's
answer: either a two-writer CEG (the tenant becomes live) or a flags-off one (it
never does).

Contract: ``docs/contracts/data/graph_sync_intents.md`` *Gate refusals*.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from constellation_node_sdk.gate.errors import gate_http_error

from app.engines.packet_router import PacketRouter
from app.services import pg_store
from app.services.side_effect_coordinator import SideEffectCoordinator
from tests.integration.test_graph_intent_store_pg import TENANT, _save, _spec, db
from tests.unit.test_l5_guard import (
    DEPOT_FIELDS,
    GATE,
    PROBE_FLAGS_OFF,
    PROBE_LIVE,
    ROW_LEGACY,
    ROW_V1,
    _depot_router,
    _make_live,
)

pytestmark = pytest.mark.integration

__all__ = ["db"]  # the shared PostgreSQL fixture

SETTINGS = SimpleNamespace(gate_url=GATE)
HELD = "gate_refused:403:action_not_permitted"
#: ``capacity`` declares no provenance: the one row an unproven tenant still sends.
UNSHARED = {"capacity": 2.5}


class _Gate:
    """Gate and the CEG behind it: refuses every ``sync`` until ``permitted``."""

    def __init__(self, *, two_writer: bool) -> None:
        self.permitted = False
        self.two_writer = two_writer
        self.sent: list[dict[str, Any]] = []

    async def execute(self, **call: Any) -> Any:
        self.sent.append(call)
        if not self.permitted:
            raise gate_http_error(
                "refused",
                status_code=403,
                response_text='{"detail": {"code": "action_not_permitted"}}',
            )
        if call["payload"]["batch"] == [{}]:
            return PROBE_LIVE() if self.two_writer else PROBE_FLAGS_OFF()
        return ROW_V1() if self.two_writer else ROW_LEGACY()

    def rows(self) -> list[dict[str, Any]]:
        return [c["payload"]["batch"][0] for c in self.sent if c["payload"]["batch"] != [{}]]


async def _commit(router: PacketRouter, key: str, fields: dict[str, Any], **spec: Any) -> None:
    pin = router.graph_sync_pin(TENANT, node_label="Depot")
    assert pin is not None
    await _save(
        _spec(
            key,
            fields=fields,
            endpoint=pin.entity_type,
            contract_digest=pin.contract_digest,
            **spec,
        ),
        entity_id=spec.get("entity_id", "d-1"),
    )


async def _state(key: str) -> tuple[str, int, str | None]:
    intent = await pg_store.get_graph_intent(TENANT, key)
    assert intent is not None
    return intent.state, intent.attempts, intent.last_error


@pytest.mark.parametrize(
    ("two_writer", "fields"),
    [(True, dict(DEPOT_FIELDS)), (False, UNSHARED)],
    ids=["two-writer-ceg", "flags-off-ceg"],
)
async def test_a_write_refused_403_is_delivered_when_the_permission_returns(
    db: None, tmp_path: Path, two_writer: bool, fields: dict[str, Any]
) -> None:
    router = _depot_router(tmp_path)
    if two_writer:
        await _make_live(router)
    await _commit(router, "op-1", fields)
    gate = _Gate(two_writer=two_writer)
    coordinator = SideEffectCoordinator()
    with (
        patch.object(router._client, "execute", new=gate.execute),
        patch("app.engines.packet_router.get_router", return_value=router),
    ):
        await coordinator.recover_graph_intents(SETTINGS)
        assert await _state("op-1") == ("deferred", 0, HELD), "held, no attempt spent"

        # Still refused: the re-probe keeps it held and spends nothing.
        refused_rows = len(gate.rows())
        await coordinator.reprobe_deferred_tenants(
            SETTINGS, now=datetime.now(UTC) + timedelta(minutes=10)
        )
        assert await _state("op-1") == ("deferred", 0, HELD)
        assert len(gate.rows()) == refused_rows, "a held row is not re-sent while refused"

        gate.permitted = True
        await coordinator.reprobe_deferred_tenants(
            SETTINGS, now=datetime.now(UTC) + timedelta(minutes=20)
        )
    state, attempts, error = await _state("op-1")
    assert (state, attempts, error) == ("acknowledged", 1, None)
    assert gate.rows()[-1]["capacity"] == 2.5


async def test_a_restored_permission_does_not_release_a_contract_unproven_intent(
    db: None, tmp_path: Path
) -> None:
    """Gate admitting the tenant proves nothing about CEG's two-writer contract."""
    router = _depot_router(tmp_path)
    await _commit(router, "op-shared", dict(DEPOT_FIELDS), entity_id="d-1")
    await _commit(router, "op-unshared", UNSHARED, entity_id="d-2")
    gate = _Gate(two_writer=False)
    coordinator = SideEffectCoordinator()
    with (
        patch.object(router._client, "execute", new=gate.execute),
        patch("app.engines.packet_router.get_router", return_value=router),
    ):
        await coordinator.recover_graph_intents(SETTINGS)
        assert (await _state("op-unshared"))[2] == HELD
        gate.permitted = True
        await coordinator.reprobe_deferred_tenants(
            SETTINGS, now=datetime.now(UTC) + timedelta(minutes=10)
        )
    assert await _state("op-shared") == ("deferred", 0, "contract_unproven")
    assert (await _state("op-unshared"))[0] == "acknowledged"
    assert all("city" not in row for row in gate.rows()), "no shared field left EIE"


async def test_the_correlation_id_survives_the_store_and_a_restart(
    db: None, tmp_path: Path
) -> None:
    router = _depot_router(tmp_path)
    await _commit(router, "op-1", UNSHARED, correlation_id="corr-1")
    await _commit(router, "op-old", UNSHARED, entity_id="d-2")  # as written before migration 010
    gate = _Gate(two_writer=False)
    gate.permitted = True
    with (
        patch.object(router._client, "execute", new=gate.execute),
        patch("app.engines.packet_router.get_router", return_value=router),
    ):
        # A fresh coordinator: nothing but the row carries the id.
        assert await SideEffectCoordinator().recover_graph_intents(SETTINGS) == 2
    ids = {
        call["payload"]["batch"][0]["depot_id"]: call["correlation_id"]
        for call in gate.sent
        if call["payload"]["batch"] != [{}]
    }
    assert ids == {"d-1": "corr-1", "d-2": None}

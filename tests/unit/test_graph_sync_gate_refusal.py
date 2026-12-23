"""What a Gate HTTP refusal of a graph ``sync`` becomes, and what releases a held one.

Contract: ``docs/contracts/data/graph_sync_intents.md`` *Gate refusals*. The
end-to-end replay runs against PostgreSQL in
``tests/integration/test_graph_sync_gate_refusal_pg.py``.

L9_META:
  tier: 2
  domain: graph-sync
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from constellation_node_sdk.gate.errors import GateTimeoutError, gate_http_error

from app.engines.packet_router import GraphSyncOutcome, GraphSyncOutcomeKind, PacketRouter
from app.services.side_effect_coordinator import SideEffectCoordinator
from tests.unit.test_l5_guard import (
    PROBE_FLAGS_OFF,
    TENANT,
    _depot_router,
    _make_live,
    _sync,
)

pytestmark = pytest.mark.unit

SETTINGS = SimpleNamespace()


def _refusal(status: int, code: str | None = None) -> Exception:
    body = f'{{"detail": {{"code": "{code}"}}}}' if code else None
    return gate_http_error("refused", status_code=status, response_text=body)


async def _refused_row(tmp_path: Path, error: Exception) -> tuple[GraphSyncOutcome, int]:
    """The outcome of a live tenant's row Gate answered with ``error``, and its sends."""
    router = _depot_router(tmp_path)
    await _make_live(router)
    with patch("app.engines.packet_router.asyncio.sleep", new_callable=AsyncMock):
        batches, outcomes, _ = await _sync(router, [error, error])
    return outcomes[-1], len(batches)


@pytest.mark.parametrize(
    ("status", "code", "kind", "reason"),
    [
        (429, "node_busy", GraphSyncOutcomeKind.RETRYABLE, "gate_refused:429:node_busy"),
        (408, None, GraphSyncOutcomeKind.RETRYABLE, "gate_refused:408"),
        (401, "bad_key", GraphSyncOutcomeKind.DEFERRED, "gate_refused:401:bad_key"),
        (
            403,
            "action_not_permitted",
            GraphSyncOutcomeKind.DEFERRED,
            "gate_refused:403:action_not_permitted",
        ),
        (404, "no_route", GraphSyncOutcomeKind.DEFERRED, "gate_refused:404:no_route"),
        (400, "bad_packet", GraphSyncOutcomeKind.REFUSED, "gate_refused:400:bad_packet"),
        (413, None, GraphSyncOutcomeKind.REFUSED, "gate_refused:413"),
        (503, None, GraphSyncOutcomeKind.RETRYABLE, "route:NodeUnreachableError"),
        (501, None, GraphSyncOutcomeKind.RETRYABLE, "route:NodeUnreachableError"),
    ],
)
@pytest.mark.asyncio
async def test_a_gate_status_decides_the_outcome_and_is_named(
    tmp_path: Path, status: int, code: str | None, kind: GraphSyncOutcomeKind, reason: str
) -> None:
    outcome, sends = await _refused_row(tmp_path, _refusal(status, code))
    assert (outcome.kind, outcome.reason) == (kind, reason)
    # No 4xx is retried inside the claim: the durable backoff owns the retry.
    assert sends == (2 if status >= 500 else 1)
    assert outcome.retried is (status >= 500)


@pytest.mark.asyncio
async def test_a_control_character_in_gates_code_is_escaped(tmp_path: Path) -> None:
    """The reason is stored as PostgreSQL text, which rejects NUL."""
    outcome, _ = await _refused_row(tmp_path, _refusal(400, r"a\u0000b"))
    assert outcome.reason == r"gate_refused:400:a\u0000b"


@pytest.mark.asyncio
async def test_only_a_request_that_reached_ceg_admits_the_tenant(tmp_path: Path) -> None:
    router = _depot_router(tmp_path)
    assert not router.gate_admits(TENANT), "unknown is not admitted"

    async def probe(answer: Any) -> bool:
        with (
            patch.object(router._client, "execute", new=AsyncMock(side_effect=[answer, answer])),
            patch("app.engines.packet_router.asyncio.sleep", new_callable=AsyncMock),
        ):
            await router.probe_graph_sync_contract(TENANT, node_label="Depot")
        return router.gate_admits(TENANT)

    assert await probe(PROBE_FLAGS_OFF()), "CEG's own refusal reached CEG"
    assert not router.contract_live(TENANT)
    assert not await probe(_refusal(403, "action_not_permitted"))
    assert await probe(PROBE_FLAGS_OFF())
    assert not await probe(GateTimeoutError("slow")), "an unknown answer is not an admission"


class _Intents:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def configured(self) -> bool:
        return True

    async def deferred_subjects(self) -> list[tuple[str, str | None]]:
        return [(TENANT, "Depot")]

    async def bound_deferred(self, tenant_id: str, **_: Any) -> int:
        return 0

    async def release_deferred(self, tenant_id: str) -> int:
        self.calls.append("all")
        return 1

    async def release_gate_refused(self, tenant_id: str) -> int:
        self.calls.append("gate_refused")
        return 1

    async def claim_due(self, **_: Any) -> list[Any]:
        return []


@pytest.mark.parametrize(
    ("answer", "released"),
    [(PROBE_FLAGS_OFF(), ["gate_refused"]), (_refusal(403), [])],
    ids=["admitted-but-unproven", "still-refused"],
)
def test_the_reprobe_releases_only_what_gate_refused(
    tmp_path: Path, answer: Any, released: list[str]
) -> None:
    router = _depot_router(tmp_path)
    intents = _Intents()
    with (
        patch.object(router._client, "execute", new=AsyncMock(side_effect=[answer])),
        patch("app.engines.packet_router.get_router", return_value=router),
    ):
        asyncio.run(
            SideEffectCoordinator(intents=intents).reprobe_deferred_tenants(
                SETTINGS, now=datetime.now(UTC)
            )
        )
    assert intents.calls == released


# ── correlation id ───────────────────────────────────────────────────────────


def _spy_router() -> tuple[PacketRouter, AsyncMock]:
    router = AsyncMock(spec=PacketRouter)
    router.notify_graph_sync.return_value = None
    return router, router.notify_graph_sync


def test_a_replayed_intent_sends_and_logs_its_own_correlation_id() -> None:
    import structlog

    router, notify = _spy_router()
    bound: list[Any] = []

    async def record_context(**_: Any) -> None:
        bound.append(structlog.contextvars.get_contextvars().get("correlation_id"))

    notify.side_effect = record_context
    intent = SimpleNamespace(
        id="i-1",
        seq=1,
        tenant_id=TENANT,
        effect_key="k",
        entity_id="d-1",
        node_label="Depot",
        domain=TENANT,
        contract_digest="c" * 64,
        fields={"capacity": 2.5},
        lease_owner="w#1",
        lease_expires_at=None,
        last_error=None,
        correlation_id="corr-1",
    )
    intents = AsyncMock()
    intents.configured = lambda: True
    intents.claim_due.side_effect = [[intent], []]
    intents.deferred_subjects.return_value = []
    with patch("app.engines.packet_router.get_router", return_value=router):
        asyncio.run(SideEffectCoordinator(intents=intents).recover_graph_intents(SETTINGS))
    assert notify.await_args.kwargs["correlation_id"] == "corr-1"
    assert bound == ["corr-1"], "every log of the send carries the id"
    assert "correlation_id" not in structlog.contextvars.get_contextvars()


@pytest.mark.parametrize("action", ["enrich", "converge"])
def test_a_handler_hands_the_packets_correlation_id_to_the_graph_leg(action: str) -> None:
    from constellation_node_sdk.transport import create_transport_packet

    from app.engines import handlers
    from app.models.schemas import EnrichResponse

    payload = {
        "entity": {"id": "d-1", "name": "Plant A"},
        "entity_id": "d-1",
        "object_type": "Depot",
        "objective": "Fill the record",
        "schema": {"city": "string"},
    }
    packet = create_transport_packet(
        action=action,
        payload=payload,
        tenant=TENANT,
        source_node="gate",
        destination_node="enrichment-engine",
        reply_to="gate",
        correlation_id="corr-1",
    )
    answer = EnrichResponse(fields={"city": "Austin"}, confidence=0.9, state="completed")
    coordinator = AsyncMock(spec=SideEffectCoordinator)
    coordinator.commit_after_enrich.return_value = SimpleNamespace(graph_deferred=False)
    with (
        patch.object(handlers, "enrich_entity", new=AsyncMock(return_value=answer)),
        patch.object(handlers, "run_convergence_loop", new=AsyncMock(return_value=answer)),
        patch(
            "app.services.side_effect_coordinator.get_side_effect_coordinator",
            return_value=coordinator,
        ),
    ):
        result = asyncio.run(getattr(handlers, f"handle_{action}")(TENANT, payload, packet))
    assert result["state"] == "completed"
    assert coordinator.commit_after_enrich.await_args.kwargs["correlation_id"] == "corr-1"


def test_a_process_without_a_store_keeps_the_id_for_the_retry() -> None:
    router, notify = _spy_router()
    router.graph_sync_pin.return_value = None
    coordinator = SideEffectCoordinator(intents=SimpleNamespace(configured=lambda: False))

    async def commit(correlation_id: str) -> None:
        with (
            patch("app.engines.packet_router.get_router", return_value=router),
            patch("app.services.result_store.ResultStore.persist_enrich_response"),
            patch("app.services.event_emitter.get_emitter"),
        ):
            await coordinator.commit_after_enrich(
                tenant=TENANT,
                entity_id="d-1",
                object_type="Depot",
                domain=TENANT,
                response_dict={"state": "completed", "fields": {"capacity": 2.5}},
                settings=SETTINGS,
                idempotency_key="op-1",
                correlation_id=correlation_id,
            )

    asyncio.run(commit("corr-1"))
    asyncio.run(commit("corr-2"))  # a retry of the same operation sends its pinned input
    assert [c.kwargs["correlation_id"] for c in notify.await_args_list] == ["corr-1", "corr-1"]

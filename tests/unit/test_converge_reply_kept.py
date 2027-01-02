"""What `converge` owes its caller for a reply that arrived inside the limit.

Two promises of the deadline rule, each at the edge where it is easiest to break: a usable
partial reply stays an answer, and a finished answer leaves before the caller's own timer.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from constellation_node_sdk import NodeRuntimeConfig, create_node_app
from constellation_node_sdk.runtime.handlers import clear_handlers, register_handler
from constellation_node_sdk.transport import create_transport_packet
from constellation_node_sdk.transport.provenance import RoutingProvenance
from fastapi.testclient import TestClient

from app.engines import handlers
from app.models.schemas import EnrichResponse
from tests.contracts.test_converge_request_v2_dispatch import _v2
from tests.contracts.test_failed_answer_status import V1
from tests.unit.test_converge_deadline import (  # noqa: F401 (fixtures)
    HALF,
    FakeClock,
    _provider,
    clock,
    persisted,
    saved,
)
from tests.unit.test_enrich_deadline import _packet

pytestmark = [pytest.mark.unit]

NODE = "enrichment-engine"


@pytest.mark.parametrize("v2", [False, True])
@pytest.mark.parametrize("seconds", [18.5, 19.5])
async def test_a_partial_reply_that_was_an_answer_stays_one(
    monkeypatch: pytest.MonkeyPatch,
    persisted: list[dict[str, Any]],  # noqa: F811
    clock: FakeClock,  # noqa: F811
    seconds: float,
    v2: bool,
) -> None:
    """One of two requested values, 5 s before the limit: `completed` and saved, as in 3.3.0.

    A later pass that cannot start must not cost the caller what the first one found: a
    `degraded` answer is not saved, and in response v2 it carries no value at all.
    """
    provider = _provider(monkeypatch, seconds, HALF, clock=clock)
    found: dict[str, Any] = {"zip": "28202"}
    body = {**V1, "max_variations": 1}
    if v2:
        found = {"capacity_tons_month": 400.0}
        provider.reply = {"confidence": 0.95, **found}
        targets = [{"field": "capacity_tons_month"}, {"field": "contamination_tolerance"}]
        body = _v2(targets=targets, max_variations=1)
    answer = await handlers.handle_converge("plasticos", body, _packet(25_000))
    assert ("contract_version" in answer) is v2
    assert (answer["state"], answer["fields"], len(persisted)) == ("completed", found, 1)


def test_a_slow_answer_store_does_not_cost_the_caller_the_answer(
    monkeypatch: pytest.MonkeyPatch,
    persisted: list[dict[str, Any]],  # noqa: F811
) -> None:
    """Through the real SDK worker, whose own timer runs on the same `timeout_ms`.

    The result is complete and saved. Keeping it for a repeat is an extra, so a store that
    hangs may not hold it until the caller gets a bare timeout instead.
    """

    async def complete(**_: Any) -> EnrichResponse:
        await asyncio.sleep(1.2)
        return EnrichResponse(state="completed", fields={"zip": "28202"}, confidence=0.9)

    class HangingStore:
        async def get(self, *_: Any) -> None:
            return None

        async def set(self, *_: Any) -> None:
            await asyncio.sleep(30)

    monkeypatch.setattr(handlers, "run_convergence_loop", complete)
    monkeypatch.setattr(handlers, "_idem", HangingStore())
    config = NodeRuntimeConfig(
        environment="test",
        node_name=NODE,
        service_name=NODE,
        service_version="test",
        dev_mode=True,
        allowed_actions=("converge",),
    )
    packet = create_transport_packet(
        action="converge",
        payload={**V1, "idempotency_key": "one-operation"},
        tenant="plasticos",
        source_node="gate",
        destination_node=NODE,
        reply_to="gate",
        timeout_ms=2_000,
        provenance=RoutingProvenance(
            origin_kind="gate",
            requested_action="converge",
            resolved_by_gate=True,
            route_kind="external_ingress",
            original_source_node="client",
        ),
    )
    clear_handlers()
    register_handler("converge", handlers.handle_converge)
    try:
        client = TestClient(create_node_app(config=config, auto_register_with_gate=False))
        reply = client.post("/v1/execute", json=packet.model_dump_json_dict()).json()
    finally:
        clear_handlers()
    assert len(persisted) == 1
    assert reply["header"]["packet_type"] == "response", reply["payload"]
    assert reply["payload"]["state"] == "completed"

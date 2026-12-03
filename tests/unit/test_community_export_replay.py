"""A02, community-export arm (Realization II A-5): a replayed export is accepted once.

`handle_community_export` wraps community labels in a `graph-inference-result`
envelope. Before A-5 the envelope carried no idempotency key, so each delivery
of one outer packet got a fresh producer key and the in-process fallback queued
every replay again. The envelope now carries the outer packet's producer key.

Frozen threshold (lanes/A_OUTCOME_FEEDBACK.md §6, A02): one outer packet
delivered 3 times leaves exactly 1 queued target, every answer reports
`targets_queued == 1`, and the next take for the entity yields no duplicate.
The durable arm is in tests/integration/test_graph_return_store_pg.py.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from constellation_node_sdk.runtime.handlers import get_handler
from constellation_node_sdk.transport import TransportPacket, create_transport_packet

from app.services import graph_return_channel as grc
from app.services.chassis_handlers import handle_community_export, register_all_handlers
from app.services.graph_return_channel import GraphReturnChannel, producer_key

TENANT = "acme"
PAYLOAD = {"communities": [{"entity_id": "e-1", "community_id": 7}]}


@pytest.fixture(autouse=True)
def in_process_channel(monkeypatch: pytest.MonkeyPatch) -> Iterator[GraphReturnChannel]:
    """The in-process arm: no durable store backs the channel."""
    monkeypatch.setattr(grc, "_durable_store", lambda: None)
    GraphReturnChannel.reset_instance()
    yield GraphReturnChannel.get_instance()
    GraphReturnChannel.reset_instance()


def _outer(key: str | None = "export-1") -> TransportPacket:
    return create_transport_packet(
        action="community-export",
        payload=PAYLOAD,
        tenant=TENANT,
        source_node="gate",
        destination_node="enrichment-engine",
        reply_to="gate",
        idempotency_key=key,
    )


@pytest.mark.asyncio
async def test_replayed_export_is_queued_once(in_process_channel: GraphReturnChannel) -> None:
    outer = _outer()
    answers = [await handle_community_export(TENANT, outer.payload, outer) for _ in range(3)]

    assert [a["targets_queued"] for a in answers] == [1, 1, 1]
    taken = in_process_channel.take_for_entity(TENANT, "e-1")
    assert [(t.field_name, t.seed_value) for t in taken] == [("community_id", 7)]
    assert in_process_channel.take_for_entity(TENANT, "e-1") == []
    assert in_process_channel.stats()["duplicates"] == 2


@pytest.mark.asyncio
async def test_replay_without_outer_key_uses_the_packet_id(
    in_process_channel: GraphReturnChannel,
) -> None:
    """A Gate retransmit is the same packet, so its packet id is stable too."""
    outer = _outer(key=None)
    for _ in range(3):
        await handle_community_export(TENANT, outer.payload, outer)
    assert len(in_process_channel.take_for_entity(TENANT, "e-1")) == 1


@pytest.mark.asyncio
async def test_distinct_exports_are_distinct_deliveries(
    in_process_channel: GraphReturnChannel,
) -> None:
    for key in ("export-1", "export-2"):
        outer = _outer(key)
        await handle_community_export(TENANT, outer.payload, outer)
    assert len(in_process_channel.take_for_entity(TENANT, "e-1")) == 2


@pytest.mark.asyncio
async def test_envelope_carries_the_outer_producer_key(
    in_process_channel: GraphReturnChannel, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[TransportPacket] = []
    original = in_process_channel.submit

    async def capture(packet: TransportPacket) -> int:
        seen.append(packet)
        return await original(packet)

    monkeypatch.setattr(in_process_channel, "submit", capture)
    outer = _outer()
    await handle_community_export(TENANT, outer.payload, outer)
    assert [producer_key(p) for p in seen] == [f"community-export:{producer_key(outer)}"]


def test_sdk_runtime_passes_the_outer_packet() -> None:
    """The SDK calls a three-parameter handler with the packet (A-5 depends on it)."""
    import inspect

    register_all_handlers()
    handler = get_handler("community-export")
    assert handler is handle_community_export
    assert len(inspect.signature(handler).parameters) == 3

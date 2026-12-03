"""Sweep refusals reach the consumer with their contract code (contract section 7).

docs/contracts/enrichment-sweep.md section 7: both actions raise and "the SDK
answers a `failure` packet with a message that begins with the code". The SDK
(`create_error_transport_packet`) reveals an exception's own text only when the
node exposes internal errors, which EIE does not; otherwise it sends just the
class name, unless the exception carries a declared `problem` mapping.

The rail run of S03 (lane L1b) observed exactly that: a cross-tenant
`enrichment-sweep-results` was refused, but the consumer saw `SweepRefusedError`
instead of `sweep_not_found`, so the refusal could not be told apart from any
other failure. These tests run the real SDK error path over the real handlers.
"""

from __future__ import annotations

from typing import Any

import pytest
from constellation_node_sdk.runtime.execution import create_error_transport_packet
from constellation_node_sdk.transport import create_transport_packet

from app.engines import sweep_handlers
from app.engines.enrichment_sweep import SweepRefusedError
from tests.unit.test_enrichment_sweep import (
    TENANT,
    Converge,
    Graph,
    MemoryStore,
    _env,  # noqa: F401 -- the autouse settings fixture (flag on)
    sweep,
    wire,
)

OTHER = "othertenant"


def _failure(error: Exception, action: str, tenant: str) -> dict[str, Any]:
    """The failure packet payload the SDK sends the caller for `error` (internals hidden)."""
    request = create_transport_packet(
        action=action,
        payload={},
        tenant=tenant,
        destination_node="enrichment-engine",
        source_node="gate",
        reply_to="gate",
    )
    packet = create_error_transport_packet(
        request, error, node_name="enrichment-engine", expose_internal_errors=False
    )
    assert packet.header.packet_type == "failure"
    return dict(packet.payload)


async def test_a_cross_tenant_results_read_reaches_the_caller_as_sweep_not_found() -> None:
    wire(MemoryStore(), Graph(), Converge())
    owned = await sweep(1, budget=50, key="isolation")
    with pytest.raises(SweepRefusedError) as refused:
        await sweep_handlers.handle_enrichment_sweep_results(OTHER, {"sweep_id": owned["sweep_id"]})
    payload = _failure(refused.value, "enrichment-sweep-results", OTHER)
    assert payload["error"] == "sweep_not_found"
    assert str(payload["message"]).startswith("sweep_not_found")


@pytest.mark.parametrize(
    ("code", "detail"),
    [
        ("disabled", "enrichment sweep is disabled"),
        ("invalid_request", "payload must be {sweep_id, cursor?}"),
        ("sweep_not_found", "abc123"),
    ],
)
def test_every_caller_facing_refusal_keeps_its_code_and_message(code: str, detail: str) -> None:
    payload = _failure(SweepRefusedError(code, detail), "enrichment-sweep", TENANT)
    assert payload["error"] == code
    assert payload["message"] == f"{code}: {detail}"


@pytest.mark.parametrize("code", ["sweep_store_unavailable", "cartridge_unavailable"])
def test_internal_failure_detail_never_reaches_the_caller(code: str) -> None:
    secret = "internal loader trace: sentinel-7f3a connection refused"
    payload = _failure(SweepRefusedError(code, secret), "enrichment-sweep", TENANT)
    assert payload["error"] == code
    assert payload["message"] == code
    assert "sentinel-7f3a" not in str(payload)

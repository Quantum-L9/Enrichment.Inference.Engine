"""Audit of PR #454 (lane L10-b) at head 0c8471fcf1be (re-audit after the F2 fix).

Governed by: lane spec docs/campaigns/last-mile-11-30-26/lanes/L10-b-extension-capture.md
(*Scope*: extension keys "only when the run's effective graph-only toggle (L10-e)
is ON"; *Acceptance*: "Toggle OFF: none sent"), M-L10B-SCOPE (b), M-L10C-SCOPE,
and CTO AUDIT-4: every caller of the router projection, not only the producers.

FINDING F3 (red at 0c8471f): 0c8471f filters input-written companions where a
field set is *produced* (``converge_graph_fields`` and ``_persist_and_sync``'s
``_unlabelled_graph_fields``). The router still recognises an extension key by
the ``X_provenance: enriched`` mark on whatever it is handed, and the durable
recovery loop (``SideEffectCoordinator.recover_graph_intents``) replays a stored
intent's ``fields`` as they were written. An ``enrich``-origin intent written
before #454 (``main`` stored the provider's raw fields as the intent; nothing
filtered them, since nothing read a mark) that is still due after the deploy is
replayed unfiltered, so a provider-written ``fleet_size_provenance: "enriched"``
sends ``fleet_size`` to CEG as an extension key: no labeller, no graph-only
toggle, no refusal history, no bounds. An extension key is only ever the
labeller's, so a replayed field set no labeller wrote (origin other than
``converge``) must carry none.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.engines.packet_router import graph_sync_contract_digest
from app.services import pg_store
from app.services.pg_store import GraphIntentRecord
from tests.unit.test_extension_capture_send import ROW_ID, TENANT, _answer, _router, _v11_ack

pytestmark = pytest.mark.unit


def _legacy_enrich_intent(contract_digest: str) -> GraphIntentRecord:
    """A due intent as ``main``'s enrich path stored it: the provider's raw fields,
    pinned to the contract that admitted them (as every committed intent is)."""
    return GraphIntentRecord(
        id=uuid.uuid4(),
        seq=1,
        tenant_id=TENANT,
        effect_key="enrich:legacy-1",
        entity_id=ROW_ID,
        node_label="Depot",
        domain=TENANT,
        endpoint="depots",
        contract_digest=contract_digest,
        cartridge_revision=None,
        origin="enrich",
        fields={
            "city": "Austin",
            "city_provenance": "enriched",
            "fleet_size": 12,
            "fleet_size_provenance": "enriched",
        },
        enrichment_result_id=None,
        state="pending",
        attempts=0,
        max_attempts=5,
        next_attempt_at=datetime.now(UTC),
        lease_owner="audit",
        lease_expires_at=None,
        last_error=None,
        last_ack=None,
    )


@pytest.mark.asyncio
async def test_finding_a_replayed_unlabelled_intent_never_sends_an_extension_key(
    tmp_path: Path,
) -> None:
    from app.services.side_effect_coordinator import SideEffectCoordinator

    router = _router(tmp_path)
    router._extension_support.add(TENANT)  # CEG already acknowledged A2 for this tenant
    contract = router.graph_sync_contract(TENANT, node_label="Depot")
    assert contract is not None
    intents = MagicMock()
    intents.configured = True
    intents.claim_due = AsyncMock(
        side_effect=[[_legacy_enrich_intent(graph_sync_contract_digest(contract))], []]
    )
    intents.settle = AsyncMock(return_value="acknowledged")
    coordinator = SideEffectCoordinator(intents=intents)
    execute = AsyncMock(return_value=_answer(_v11_ack({})))
    with (
        patch("app.engines.packet_router.get_router", return_value=router),
        patch.object(router._client, "execute", new=execute),
        patch.object(pg_store, "_engine", None),
    ):
        await coordinator.recover_graph_intents(MagicMock(), limit=1)
    assert execute.await_count >= 1, "the replay sent nothing; the probe proves nothing"
    rows: list[dict[str, Any]] = [
        dict(row) for call in execute.await_args_list for row in call.kwargs["payload"]["batch"]
    ]
    assert rows, "no row reached the transport"
    for row in rows:
        assert "fleet_size" not in row, (
            "a replayed enrich intent sent an extension key marked by the provider's own "
            "fleet_size_provenance value, not by the labeller"
        )

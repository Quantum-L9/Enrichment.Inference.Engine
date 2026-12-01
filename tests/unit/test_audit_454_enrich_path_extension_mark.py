"""Audit of PR #454 (lane L10-b) at head 8e260b800497 (re-audit after 84f1fbd).

Governed by: lane spec docs/campaigns/last-mile-11-30-26/lanes/L10-b-extension-capture.md
(*Scope*: extension keys "only when the run's effective graph-only toggle (L10-e)
is ON"; *Acceptance*: "Toggle OFF: none sent"), decision M-L10B-SCOPE (b), and
M-L10C-SCOPE (the labeller is the only source of EIE's companion names); CTO
AUDIT-3: the finding must be closed for every ``*_provenance`` /
``*_confidence`` pass-through, not only the named case.

FINDING (red at 8e260b8): 84f1fbd closes the pass-through inside
``handlers.converge_graph_fields`` only. The router recognises an extension key
by its ``X_provenance: enriched`` mark on *any* field set it is handed
(``packet_router.extension_keys``). The SDK action ``enrich``
(``handlers.handle_enrich``) calls ``_persist_and_sync`` without
``graph_fields``, so the coordinator's graph leg syncs the raw
``result["fields"]``: no labeller, no graph-only toggle (``enrich`` has none),
no ``_without_companion_values``. A provider answer carrying ``fleet_size`` and
``fleet_size_provenance: "enriched"`` (beside a declared enriched value) then
reaches CEG as an extension key once CEG has acknowledged A2 support.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from app.models.schemas import EnrichResponse
from app.services import pg_store
from tests.unit.test_extension_capture_send import ROW_ID, TENANT, _answer, _router, _v11_ack

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_finding_the_enrich_action_never_sends_an_extension_key(tmp_path: Path) -> None:
    """No field set the labeller did not write carries an extension key to CEG."""
    from app.engines import handlers
    from app.services import side_effect_coordinator

    router = _router(tmp_path)
    router._extension_support.add(TENANT)  # CEG already acknowledged A2 for this tenant
    answer = EnrichResponse(
        fields={
            "city": "Austin",
            "city_provenance": "enriched",
            "fleet_size": 12,
            "fleet_size_provenance": "enriched",
        },
        confidence=0.9,
        state="completed",
    )
    execute = AsyncMock(return_value=_answer(_v11_ack({})))
    with (
        patch.object(handlers, "enrich_entity", new=AsyncMock(return_value=answer)),
        patch("app.engines.packet_router.get_router", return_value=router),
        patch.object(router._client, "execute", new=execute),
        patch.object(pg_store, "_engine", None),
        patch.object(
            side_effect_coordinator,
            "_coordinator",
            side_effect_coordinator.SideEffectCoordinator(),
        ),
    ):
        await handlers.handle_enrich(
            TENANT,
            {
                "entity_id": ROW_ID,
                "entity": {"id": ROW_ID, "name": "Depot one"},
                "object_type": "Depot",
                "objective": "Fill the depot record",
                "domain": TENANT,
            },
        )
    assert execute.await_count >= 1, "the graph leg did not run; the probe proves nothing"
    rows: list[dict[str, Any]] = [
        dict(row) for call in execute.await_args_list for row in call.kwargs["payload"]["batch"]
    ]
    assert rows, "no row reached the transport"
    for row in rows:
        assert "fleet_size" not in row, (
            "action 'enrich' sent an extension key marked by the provider's own "
            "fleet_size_provenance value, not by the labeller, with no graph-only toggle"
        )

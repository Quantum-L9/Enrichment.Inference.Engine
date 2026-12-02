"""EB-DESIGN: the `enrichbatch` action has no graph leg and records no result row.

Governed by docs/contracts/data/graph_sync_intents.md *Not covered* and master
ruling EB-DESIGN (docs/campaigns/last-mile-11-30-26/DECISIONS.md). Since #23
(09d12d0, GAP-5/GAP-6, ``app/engines/handlers.py:15-16``) persistence and graph
sync run after ``handle_enrich`` and ``handle_converge`` only;
``handlers.handle_enrichbatch`` returns the per-entity results and counts and
commits nothing.

Every way a leg could be added is watched: the post-enrich helper
(``handlers._persist_and_sync``), the single side-effect coordinator
(``commit_after_enrich``), the result row (``ResultStore.persist_enrich_response``),
the intent row (``pg_store.GraphIntentSpec``) and the graph egress
(``packet_router.get_router``). A positive control runs ``handle_enrich`` through
the same harness to prove the harness sees a leg when there is one.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.engines import handlers
from app.models.schemas import EnrichResponse

pytestmark = pytest.mark.unit

TENANT = "acme"

ANSWER = EnrichResponse(
    fields={"name": "Plant A", "city": "Austin"},
    confidence=0.9,
    state="completed",
)


def _entity(entity_id: str) -> dict[str, Any]:
    return {
        "entity_id": entity_id,
        "entity": {"id": entity_id, "name": "Plant A"},
        "object_type": "Facility",
        "objective": "Fill the record",
        "idempotency_key": f"key-{entity_id}",
    }


class _Coordinator:
    """Records every commit the side-effect coordinator is asked for."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def commit_after_enrich(self, **kwargs: Any) -> MagicMock:
        self.calls.append(kwargs)
        return MagicMock(graph_deferred=False, graph_skipped=not kwargs["graph_sync"])


class _Router:
    """Stand-in for ``packet_router.get_router(settings)``; counts every use."""

    def __init__(self) -> None:
        self.calls = 0

    def graph_sync_contract(self, tenant: str, *, node_label: str | None = None) -> Any:
        self.calls += 1
        return None

    def __getattr__(self, name: str) -> Any:
        self.calls += 1
        return MagicMock()


async def _run(action: str) -> dict[str, Any]:
    """Run one handler with every side-effect seam replaced by a recorder."""
    coordinator = _Coordinator()
    router = _Router()
    get_router = MagicMock(return_value=router)
    persist_spy = AsyncMock(wraps=handlers._persist_and_sync)
    with (
        patch.object(handlers, "enrich_entity", new=AsyncMock(return_value=ANSWER)),
        patch.object(
            handlers,
            "enrich_batch",
            new=AsyncMock(side_effect=lambda entities, *a, **k: [ANSWER for _ in entities]),
        ),
        patch.object(handlers, "_persist_and_sync", new=persist_spy),
        patch(
            "app.services.side_effect_coordinator.get_side_effect_coordinator",
            return_value=coordinator,
        ),
        patch(
            "app.services.result_store.ResultStore.persist_enrich_response",
            new=AsyncMock(),
        ) as result_row,
        patch("app.services.pg_store.GraphIntentSpec") as intent_row,
        patch("app.engines.packet_router.get_router", new=get_router),
    ):
        if action == "enrichbatch":
            payload = {"entities": [_entity("F-1"), _entity("F-2")]}
            result = await handlers.handle_enrichbatch(TENANT, payload)
        else:
            result = await handlers.handle_enrich(TENANT, _entity("F-1"))
    return {
        "result": result,
        "persist_calls": persist_spy.await_count,
        "commits": coordinator.calls,
        "result_rows": result_row.await_count,
        "intent_rows": intent_row.call_count,
        "router_uses": get_router.call_count + router.calls,
    }


@pytest.mark.asyncio
async def test_enrichbatch_creates_no_graph_sync_intent_and_no_result_row() -> None:
    seen = await _run("enrichbatch")

    assert seen["persist_calls"] == 0, "enrichbatch reached _persist_and_sync (a graph leg)"
    assert seen["commits"] == [], "enrichbatch committed post-enrich side effects"
    assert seen["result_rows"] == 0, "enrichbatch recorded an enrichment_results row"
    assert seen["intent_rows"] == 0, "enrichbatch recorded a graph_sync_intents row"
    assert seen["router_uses"] == 0, "enrichbatch consulted the graph egress"


@pytest.mark.asyncio
async def test_enrichbatch_answer_is_results_and_counts_only() -> None:
    seen = await _run("enrichbatch")

    assert seen["result"] == {
        "results": [ANSWER.model_dump(), ANSWER.model_dump()],
        "total": 2,
        "succeeded": 2,
        "failed": 0,
    }


@pytest.mark.asyncio
async def test_harness_sees_the_enrich_graph_leg() -> None:
    """Positive control: the same recorders observe `enrich`'s graph leg."""
    seen = await _run("enrich")

    assert seen["persist_calls"] == 1
    assert len(seen["commits"]) == 1
    commit = seen["commits"][0]
    assert commit["graph_sync"] is True
    assert commit["graph_origin"] == "enrich"
    assert seen["router_uses"] > 0

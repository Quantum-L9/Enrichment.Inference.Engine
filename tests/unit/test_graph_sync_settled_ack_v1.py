"""Echo guard G4 history excludes rows CEG refused or found stale (sync-ack/v1, L5 D1).

``pg_store.graph_sync_settled_fields`` feeds the echo guard: a field it calls
settled is not resent. An intent recorded ``acknowledged`` whose versioned
answer lists the entity's row refused or stale -- or refuses the sync for
``writer_node_unmapped``, or is truncated -- did not store the row, so it must
read as not acknowledged and suppress nothing. A pre-v1 ack reads as before.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L5 (eie-l5-D)
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from app.services import pg_store

pytestmark = pytest.mark.unit

ENTITY = "d-1"
OK_LEGACY = {"status": "success", "entity_type": "depots", "synced_count": 1}


def _v1(*rows: dict[str, Any], truncated: bool = False) -> dict[str, Any]:
    return {
        "status": "success",
        "entity_type": "depots",
        "synced_count": 1 - len(rows),
        "stale_count": 0,
        "rejected_count": 0,
        "ack_schema": "l9.ceg.sync-ack/v1",
        "rows": list(rows),
        "rows_truncated": truncated,
        "lines": {},
    }


def _row(outcome: str, reason: str, row_id: str = ENTITY) -> dict[str, Any]:
    return {
        "id": row_id,
        "outcome": outcome,
        "reason": reason,
        "stored_version": None,
        "incoming_version": None,
    }


@pytest.mark.parametrize(
    ("ack", "state"),
    [
        (None, pg_store.GRAPH_INTENT_ACKNOWLEDGED),
        (OK_LEGACY, pg_store.GRAPH_INTENT_ACKNOWLEDGED),
        (_v1(), pg_store.GRAPH_INTENT_ACKNOWLEDGED),
        (_v1(_row("refused", "line_id_absent")), pg_store.GRAPH_INTENT_FAILED_TERMINAL),
        (_v1(_row("stale", "stale_sync_version")), pg_store.GRAPH_INTENT_FAILED_TERMINAL),
        (_v1(truncated=True), pg_store.GRAPH_INTENT_FAILED_TERMINAL),
        (
            _v1(_row("refused", "writer_node_unmapped", "other")),
            pg_store.GRAPH_INTENT_FAILED_TERMINAL,
        ),
    ],
)
def test_settled_intent_state(ack: Any, state: str) -> None:
    assert pg_store.settled_intent_state(pg_store.GRAPH_INTENT_ACKNOWLEDGED, ack, ENTITY) == state


def test_non_acknowledged_states_are_never_rewritten() -> None:
    refused = _v1(_row("refused", "line_id_absent"))
    for state in (
        pg_store.GRAPH_INTENT_PENDING,
        pg_store.GRAPH_INTENT_FAILED_TERMINAL,
        pg_store.GRAPH_INTENT_SUPERSEDED,
    ):
        assert pg_store.settled_intent_state(state, refused, ENTITY) == state


def _session_returning(rows: list[tuple[Any, ...]]) -> Any:
    result = MagicMock()
    result.all.return_value = rows

    class _Session:
        async def execute(self, _stmt: Any) -> Any:
            return result

    @asynccontextmanager
    async def _get_session() -> Any:
        yield _Session()

    return _get_session


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "rejecting_ack",
    [
        _v1(_row("refused", "line_provenance_mismatch")),
        _v1(_row("stale", "stale_sync_version")),
    ],
    ids=["refused", "stale"],
)
async def test_settled_history_excludes_a_refused_or_stale_row(rejecting_ack: Any) -> None:
    acked = pg_store.GRAPH_INTENT_ACKNOWLEDGED
    rows = [
        (acked, 1, {"city": "Austin"}, OK_LEGACY),
        (acked, 1, {"city": "Dallas"}, rejecting_ack),
        (acked, 1, {"name": "Depot One"}, _v1()),
    ]
    with patch.object(pg_store, "get_session", _session_returning(rows)):
        settled = await pg_store.graph_sync_settled_fields("synthco", ENTITY, "depots")
    # city's latest intent was not stored: no city value is settled, so it is resent.
    assert "city" not in settled
    assert settled == {"name": {"name": "Depot One"}}


@pytest.mark.asyncio
async def test_settled_history_without_ack_schema_is_unchanged() -> None:
    acked = pg_store.GRAPH_INTENT_ACKNOWLEDGED
    rows = [(acked, 1, {"city": "Austin"}, OK_LEGACY), (acked, 1, {"name": "N"}, None)]
    with patch.object(pg_store, "get_session", _session_returning(rows)):
        settled = await pg_store.graph_sync_settled_fields("synthco", ENTITY, "depots")
    expected = pg_store.settled_graph_fields(
        [(acked, 1, {"city": "Austin"}), (acked, 1, {"name": "N"})]
    )
    assert settled == expected == {"city": {"city": "Austin"}, "name": {"name": "N"}}

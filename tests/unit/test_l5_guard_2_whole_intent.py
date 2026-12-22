"""Lane L5-GUARD-2: an unproven tenant's row that would lose a shared field is never sent.

Spec: docs/campaigns/last-mile-11-30-26/lanes/L5-GUARD-2-defer-whole-intent.md,
acceptance (c), decision X-CEG-ROWREFUSE option 1. While the tenant's two-writer
contract is unproven, a row whose projection cut would withhold any shared field
is not built for the wire: only the probe ``[{}]`` reaches Gate, and the whole
intent is deferred (``contract_unproven``). The shared set is the spec-derived
one (``packet_router.shared_fields``), never a literal list.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L5-GUARD-2 (X-CEG-ROWREFUSE option 1)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.engines.packet_router import GraphSyncOutcomeKind, shared_fields
from tests.unit.test_l5_guard import (
    PROBE_FLAGS_OFF,
    PROBE_LIVE,
    ROW_ID,
    ROW_V1,
    _depot_router,
    _facility_fields,
    _plasticos_router,
    _plasticos_spec,
    _sync,
)

pytestmark = pytest.mark.unit


def _only_the_probe(batches: list[list[dict[str, Any]]]) -> None:
    assert batches == [[{}]], f"something besides the probe [{{}}] was sent: {batches}"


@pytest.mark.asyncio
async def test_a_plasticos_row_that_would_lose_a_shared_field_is_never_sent() -> None:
    """Legacy PlasticOS: every declared value is shared, so the cut row would be identity-only."""
    governed = shared_fields(_plasticos_spec(), node_label="Facility")
    fields = _facility_fields([{"code": "HDPE", "line_id": "l-1"}])
    assert set(fields) & governed, "the fixture carries no shared field"
    batches, outcomes, _ = await _sync(
        _plasticos_router(),
        [PROBE_FLAGS_OFF("plasticos")],
        tenant="plasticos",
        fields=fields,
        node_label="Facility",
        # A PlasticOS Facility id is the graph ref its endpoint's refnamespace declares.
        entity_id="res.partner:1",
    )
    _only_the_probe(batches)
    assert not any("facility_id" in row for batch in batches for row in batch), (
        "an identity-only row was built for the wire"
    )
    (outcome,) = outcomes
    assert (outcome.kind, outcome.reason) == (GraphSyncOutcomeKind.DEFERRED, "contract_unproven")


@pytest.mark.asyncio
async def test_a_full_mode_row_that_would_lose_a_shared_field_is_never_sent(
    tmp_path: Path,
) -> None:
    """Full mode (Depot): the cut would keep the identity and the non-shared fields; nothing is sent."""
    batches, outcomes, _ = await _sync(_depot_router(tmp_path), [PROBE_FLAGS_OFF()])
    _only_the_probe(batches)
    (outcome,) = outcomes
    assert (outcome.kind, outcome.reason) == (GraphSyncOutcomeKind.DEFERRED, "contract_unproven")


@pytest.mark.asyncio
async def test_a_live_tenant_still_sends_the_whole_row(tmp_path: Path) -> None:
    """The rule binds only while unproven: once the probe proves the tenant, the row is sent."""
    batches, outcomes, _ = await _sync(_depot_router(tmp_path), [PROBE_LIVE(), ROW_V1()])
    assert batches[0] == [{}]
    (row,) = batches[-1]
    assert row.get("depot_id") == ROW_ID
    assert outcomes[-1].kind is GraphSyncOutcomeKind.ACKNOWLEDGED

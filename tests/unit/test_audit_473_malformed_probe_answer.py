"""Audit finding on #473 (lane L5-GUARD): a malformed probe answer must read as not live.

``probe_answer_proves_contract`` checks each refused entry's ``outcome`` with
``entry["outcome"] not in {"refused", "stale"}``. A list or a mapping there is
unhashable, so the set membership raises ``TypeError`` and the whole
``notify_graph_sync`` call fails instead of the tenant staying unproven. The
lane's own rule (L9-UNKNOWN-001, lane design 1): a malformed v1 ack is never
live and never an error; the row is sent reduced and deferred
``contract_unproven``.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L5-GUARD (auditor finding on #473)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.unit.test_l5_guard import (
    ROW_LEGACY,
    SHARED_DEPOT,
    _assert_deferred,
    _assert_probe_first,
    _assert_reduced,
    _depot_router,
    _packet,
    _probe_row,
    _sync,
    _v1,
)

pytestmark = pytest.mark.unit


def _probe_answer_with_outcome(outcome: Any) -> Any:
    answer = _v1(_probe_row("line_provenance_absent"))
    answer["rows"][0]["outcome"] = outcome
    return _packet(answer)


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", [[], {}, ["refused"]], ids=["list", "map", "list-of-str"])
async def test_an_unhashable_probe_outcome_is_not_live_and_never_raises(
    tmp_path: Path, outcome: Any
) -> None:
    router = _depot_router(tmp_path)
    batches, outcomes, _ = await _sync(router, [_probe_answer_with_outcome(outcome), ROW_LEGACY()])
    _assert_probe_first(batches)
    _assert_reduced(batches[-1][0], SHARED_DEPOT)
    _assert_deferred(outcomes)

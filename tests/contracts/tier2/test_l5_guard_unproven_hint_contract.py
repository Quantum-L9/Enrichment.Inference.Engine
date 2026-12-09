"""The ``graph_sync_contract_unproven`` hint names the right fix for its cause.

N12 (``docs/campaigns/eie-capability-realization-12-02-26/lanes/N12_SYNTHNEUTRAL_SYNC.md``)
found that the hint blamed CEG's two-writer flags and writer map for every
demotion, including a ``route:`` failure that was a Neo4j constraint violation.
That sent the P05 investigation at the wrong cause. Only an answer CEG gave
points at the writer map; a failed request points at the logged failure.

L9_META:
  tier: 2
  domain: graph-sync
  authority: EIE N12 finding (EIE hint), lane L5-GUARD log contract
"""

from __future__ import annotations

import pytest
from structlog.testing import capture_logs

from app.engines.packet_router import PacketRouter, contract_unproven_fix

pytestmark = pytest.mark.unit

TENANT = "hint-tenant"


def _demote(cause: str) -> dict[str, object]:
    router = PacketRouter(gate_url="http://gate.invalid")
    router._note_contract_answer(TENANT, True, cause="probe", epoch=0)
    with capture_logs() as logs:
        router._note_contract_answer(
            TENANT, False, cause=cause, epoch=router.contract_epoch(TENANT)
        )
    [event] = [e for e in logs if e["event"] == "graph_sync_contract_unproven"]
    return event


@pytest.mark.parametrize("cause", ["probe", "sync_answer"])
def test_an_answer_that_is_not_live_points_at_the_writer_map(cause: str) -> None:
    event = _demote(cause)
    assert "writer map" in str(event["fix"])
    assert event["cause"] == cause


@pytest.mark.parametrize("cause", ["route:NodeOperationFailedError", "probe_failed"])
def test_a_failed_request_does_not_claim_the_writer_map_is_the_cause(cause: str) -> None:
    event = _demote(cause)
    fix = str(event["fix"])
    assert "set CEG's two-writer flags" not in fix
    assert "graph_sync_failed" in fix


def test_the_effect_is_logged_apart_from_the_fix() -> None:
    event = _demote("route:NodeUnreachableError")
    assert "held back" in str(event["effect"])
    assert "held back" not in str(event["fix"])


def test_no_contract_and_unknown_causes_have_their_own_hint() -> None:
    assert "no graph sync contract" in contract_unproven_fix("no_contract")
    assert "unrecognised cause" in contract_unproven_fix("something_new")

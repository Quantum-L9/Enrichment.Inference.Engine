"""Test fixture: a tenant whose CEG two-writer contract is live (lane L5-GUARD).

Before L5-GUARD every graph-sync test sent its row straight to CEG. Under the
guard a fresh router starts every tenant unproven: it probes first and holds
the shared fields back until an answer proves the contract live
(``docs/contracts/data/graph_sync_intents.md`` *Two-writer guard*). Tests whose
subject is the send path itself -- row projection, typed values, versions,
idempotency keys, ack classification -- construct that precondition with
:func:`make_contract_live`, exactly as a live v1 answer would, so they keep
proving the row that reaches CEG. The guard's own behaviour is tested in
``tests/unit/test_l5_guard.py`` and ``tests/contracts/tier2/test_l5_guard_contract.py``.
"""

from __future__ import annotations

from app.engines.packet_router import PacketRouter


def make_contract_live(router: PacketRouter, tenant_id: str) -> PacketRouter:
    """Record ``tenant_id`` as live on ``router`` as a current-epoch v1 answer would."""
    router._note_contract_answer(  # noqa: SLF001 — the router's own liveness record
        tenant_id, True, cause="test_fixture", epoch=router.contract_epoch(tenant_id)
    )
    assert router.contract_live(tenant_id)
    return router

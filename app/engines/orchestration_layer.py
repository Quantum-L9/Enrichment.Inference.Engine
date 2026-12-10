"""
app/engines/orchestration_layer.py
Orchestration Layer — wires the full L9 enrichment constellation.

Integration fixes applied (PR#21 merge pass + TASK-021):
    Side effects (persist / graph-sync / score-invalidate / event) converge through
    SideEffectCoordinator. enrich-and-sync calls handle_enrich once; duplicates removed.
"""

from __future__ import annotations

from typing import Any

import structlog
from constellation_node_sdk.runtime.handlers import register_handler

from app.core.config import get_settings
from app.engines.handlers import (
    handle_converge,
    handle_discover,
    handle_enrich,
    handle_enrichbatch,
    handle_writeback,
    init_handlers,
)
from app.engines.observed_association_ingest import handle_observed_association_ingest
from app.engines.sweep_handlers import (
    handle_enrichment_sweep,
    handle_enrichment_sweep_results,
    init_sweep,
)

# PREVIEW-01: `simulate` is not registered. Its demo driver (handle_simulate over
# app/services/simulation_bridge.py) was retired after N14; it is absent from
# app.main.RUNTIME_ALLOWED_ACTIONS, from get_handler_map() and from this
# registry, so the SDK runtime holds no handler for it and Gate holds no route
# (C-13 lockstep across main, handlers and here).

logger = structlog.get_logger(__name__)


def register(kb, idem_store=None, domain_reader=None) -> None:
    settings = get_settings()

    init_handlers(kb=kb, idem=idem_store, domain_reader=domain_reader)
    # The sweep reads the same cartridge reader converge resolves against, so
    # the revision a sweep pins is the one converge checks the pin with.
    init_sweep(reader=domain_reader)

    register_handler("enrich", handle_enrich)
    register_handler("enrichbatch", handle_enrichbatch)
    register_handler("converge", handle_converge)
    register_handler("discover", handle_discover)
    register_handler("writeback", handle_writeback)
    register_handler("enrich-and-sync", _make_enrich_and_sync_handler(kb, idem_store))
    register_handler("enrichment-sweep", handle_enrichment_sweep)
    register_handler("enrichment-sweep-results", handle_enrichment_sweep_results)
    # Registered unconditionally like the sweep; the handler answers
    # refused/DISABLED and app.main withholds the advertisement while its flag is off.
    register_handler("observed-association-ingest", handle_observed_association_ingest)

    logger.info(
        "orchestration.registered",
        handlers=[
            "enrich",
            "enrichbatch",
            "converge",
            "discover",
            "writeback",
            "enrich-and-sync",
            "enrichment-sweep",
            "enrichment-sweep-results",
            "observed-association-ingest",
        ],
        gate_url=settings.gate_url,
    )


def _make_enrich_and_sync_handler(kb, idem_store):
    """Composite: enrich -> persist -> graph sync -> score invalidate -> event emit."""

    async def handle_enrich_and_sync(
        tenant: str,
        payload: dict[str, Any],
        packet: Any | None = None,
    ) -> dict[str, Any]:
        # The transport packet carries the operation identity (D-7): side effects
        # key on `packet.header.packet_id` exactly as a direct `enrich` call does.
        # Side effects are committed once inside handle_enrich via the
        # SideEffectCoordinator, and the answer is exactly `EnrichResponse`
        # (closed schema, docs/contracts/api/openapi.yaml): no undeclared key.
        return await handle_enrich(tenant, payload, packet)

    handle_enrich_and_sync.__name__ = "handle_enrich_and_sync"
    return handle_enrich_and_sync


# EIE-006: `run_outcome_feedback` lived here, built on a module-level
# GraphSyncClient constructed in register(). Neither had a caller: the client was
# instantiated at startup and none of its methods was reachable, while the live
# EIE -> CEG egress is app/engines/packet_router.py. Keeping a second outbound
# client wired but unused is worse than having none — CLAUDE.md listed it as part
# of the active transport bundle, so a reader tracing egress landed on the module
# that never sends anything. The construction is gone; graph_sync_client.py itself
# stays as a declared staged artifact (tests/compliance/test_module_reachability.py).

"""C05 on disposable PostgreSQL: corrective consolidation leaves graph-return untouched.

A graph-return target is leased by the real convergence loop, settled once and
never re-leased, whether or not the planner receives the corrective signal; the
provider is called the same number of times in both arms. Lease expiry and the
fencing of a dead converge are proven on the same store in
``test_graph_return_store_pg.py``; this file proves the loop, with the signal on,
does not change them.

Needs a PostgreSQL the test may own: ``EIE_TEST_DATABASE_URL``. Without it the
module skips -- or fails under ``EIE_REQUIRE_INTEGRATION=1``.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from typing import Any

import pytest
import pytest_asyncio
from constellation_node_sdk.transport import create_transport_packet
from sqlalchemy import select

from app.engines import convergence_controller as controller
from app.engines.convergence.convergence_config import ConvergenceConfig
from app.models.schemas import EnrichRequest
from app.services import pg_store
from app.services.graph_return_channel import GraphReturnChannel
from tests.conftest import skip_or_fail_unavailable
from tests.unit.test_corrective_paired_baseline import CASES, _Provider, _settings

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

DB_URL = os.environ.get("EIE_TEST_DATABASE_URL", "")
TENANT, ENTITY = "synthco", "d-1"


@pytest_asyncio.fixture
async def db() -> AsyncIterator[None]:
    if not DB_URL:
        skip_or_fail_unavailable("EIE_TEST_DATABASE_URL not set")
    pg_store.init_engine(DB_URL, pool_size=5, max_overflow=5)
    try:
        yield
    finally:
        GraphReturnChannel.reset_instance()
        await pg_store.close_engine()


async def _fresh_store() -> None:
    engine = pg_store._engine
    assert engine is not None
    try:
        async with engine.begin() as conn:
            await conn.run_sync(pg_store.Base.metadata.drop_all)
            await conn.run_sync(pg_store.Base.metadata.create_all)
    except OSError as exc:
        skip_or_fail_unavailable(f"PostgreSQL unreachable: {exc}")
    GraphReturnChannel.reset_instance()


async def _rows() -> list[Any]:
    stmt = select(pg_store.GraphReturnTarget).order_by(pg_store.GraphReturnTarget.seq)
    async with pg_store.get_session() as session:
        return list((await session.execute(stmt)).scalars())


async def _converge_with_one_graph_target(
    signal: bool, monkeypatch: pytest.MonkeyPatch
) -> tuple[int, list[Any]]:
    """Run the low-confidence case with one graph-return target for `grade`."""
    case = next(c for c in CASES if c.name == "low_confidence")
    await _fresh_store()
    packet = create_transport_packet(
        action="graph-inference-result",
        payload={
            "inference_outputs": [
                {
                    "entity_id": ENTITY,
                    "field": "grade",
                    "value": "A",
                    "confidence": 0.9,
                    "rule": "r1",
                }
            ]
        },
        tenant=TENANT,
        source_node="gate",
        destination_node="enrichment-engine",
        reply_to="gate",
        idempotency_key="c05-1",
    )
    await GraphReturnChannel.get_instance().submit(packet)
    if not signal:
        monkeypatch.setattr(controller, "_planner_unlock_inputs", lambda *a, **k: {}, raising=False)
    controller._classification_cache.clear()
    provider = _Provider(case)
    await controller.run_convergence_loop(
        EnrichRequest(
            entity={"name": "Acme", "region": None},
            object_type="Account",
            objective="c05",
        ),
        _settings(),
        None,
        None,
        enricher=provider,
        domain_spec=case.spec,
        node_label="Co",
        convergence_config=ConvergenceConfig(max_passes=case.max_passes),
        tenant_id=TENANT,
        entity_id=ENTITY,
    )
    return provider.calls, await _rows()


async def test_c05_a_graph_target_leases_settles_once_and_is_never_reapplied(
    db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as scoped:
        main_calls, main_rows = await _converge_with_one_graph_target(False, scoped)
    with monkeypatch.context() as scoped:
        calls, rows = await _converge_with_one_graph_target(True, scoped)
    for row_set in (main_rows, rows):
        (row,) = row_set
        assert (row.state, row.outcome, row.attempts) == ("consumed", "seeded", 1)
    assert calls == main_calls  # the signal costs no provider call
    # Consumed once: a second claim offers nothing.
    assert (await GraphReturnChannel.get_instance().claim_for_entity(TENANT, ENTITY)).targets == []


async def test_c05_concurrent_leases_stay_exclusive_with_the_signal_on(db: None) -> None:
    await _fresh_store()
    outputs = [
        {"entity_id": ENTITY, "field": f"f{i}", "value": i, "confidence": 0.9, "rule": "r1"}
        for i in range(8)
    ]
    packet = create_transport_packet(
        action="graph-inference-result",
        payload={"inference_outputs": outputs},
        tenant=TENANT,
        source_node="gate",
        destination_node="enrichment-engine",
        reply_to="gate",
        idempotency_key="c05-2",
    )
    await GraphReturnChannel.get_instance().submit(packet)
    a, b = GraphReturnChannel(), GraphReturnChannel()
    claims = await asyncio.gather(
        a.claim_for_entity(TENANT, ENTITY, max_targets=5),
        b.claim_for_entity(TENANT, ENTITY, max_targets=5),
    )
    ids = [t.intake_id for c in claims for t in c.targets]
    assert len(ids) == len(set(ids)) == 8

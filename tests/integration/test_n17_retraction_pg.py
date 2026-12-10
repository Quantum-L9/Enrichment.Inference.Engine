"""Lane N17 on PostgreSQL: a retraction rejects, records and withdraws exactly once.

SPEC: docs/campaigns/eie-capability-realization-ii-12-03-26/lanes/N17_RETRACTION_EMITTER.md
§6 (T2, T4-T6, T8, T9) and the CTO's Q1 ruling: with L9_GRAPH_RETRACTION_ENABLED
off, `graph_return_targets.finding_key` and `graph_sync_intents.field_lineage`
stay NULL and `graph_retractions` stays empty after a converge commit and a
retraction ingress. Q2: migration 007 is additive and reverses.

Needs a PostgreSQL the test may own: `EIE_TEST_DATABASE_URL`
(`postgresql+asyncpg://...`). Every test drops and recreates the schema.
Without it the module skips -- or fails under `EIE_REQUIRE_INTEGRATION=1`.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
import yaml
from constellation_node_sdk.transport import TransportPacket, create_transport_packet
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.engines import retraction_wire as wire
from app.engines.domain_yaml_reader import DomainYamlReader
from app.engines.handlers import field_lineage
from app.engines.packet_router import PacketRouter, graph_sync_contract_digest
from app.services import pg_store
from app.services.graph_return_channel import (
    GraphReturnChannel,
    SeedLineage,
    finding_identity,
    seed_lineage_scope,
)
from app.services.side_effect_coordinator import SideEffectCoordinator
from tests.conftest import skip_or_fail_unavailable
from tests.unit.l5_guard_live import make_contract_live
from tests.unit.test_n17_retraction_emitter import SPEC

pytestmark = pytest.mark.integration

TENANT = "synthco"
OTHER = "othertenant"
#: CEG's wire key for the asserting emission: the assert packet's idempotency
#: key, which every assert below is sent under (N17b).
K = "assert-1"
#: The finding of the assert of `a` under K, as EIE keys it internally (N17b).
KA = finding_identity(K, "d-1", "a", "r1")
DB_URL = os.environ.get("EIE_TEST_DATABASE_URL", "")
REPO = Path(__file__).resolve().parents[2]

SENT = {
    "line_provenance": "enriched",
    "region": "north",
    "region_provenance": "enriched",
}


@pytest_asyncio.fixture
async def db(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    if not DB_URL:
        skip_or_fail_unavailable("EIE_TEST_DATABASE_URL not set")
    pg_store.init_engine(DB_URL, pool_size=5, max_overflow=5)
    engine = pg_store._engine
    assert engine is not None
    try:
        async with engine.begin() as conn:
            await conn.run_sync(pg_store.Base.metadata.drop_all)
            await conn.run_sync(pg_store.Base.metadata.create_all)
    except OSError as exc:
        await pg_store.close_engine()
        skip_or_fail_unavailable(f"PostgreSQL unreachable: {exc}")
    monkeypatch.setattr(get_settings(), "l9_graph_retraction_enabled", True)
    GraphReturnChannel.reset_instance()
    yield
    GraphReturnChannel.reset_instance()
    await pg_store.close_engine()


def _packet(outputs: list[dict[str, Any]], key: str, tenant: str = TENANT) -> TransportPacket:
    return create_transport_packet(
        action="graph-inference-result",
        payload={"inference_outputs": outputs},
        tenant=tenant,
        source_node="gate",
        destination_node="enrichment-engine",
        reply_to="gate",
        idempotency_key=key,
    )


def _assert(field: str = "a", value: Any = 1.0) -> dict[str, Any]:
    """An assert output; its finding key is its packet's idempotency key (N17b)."""
    return {
        "entity_id": "d-1",
        "field": field,
        "value": value,
        "confidence": 0.9,
        "rule": "r1",
    }


def _retract(key: str = K, field: str = "a", **extra: Any) -> dict[str, Any]:
    return {
        "entity_id": "d-1",
        "field": field,
        "rule": "r1",
        wire.OP: wire.OP_RETRACT,
        "value": None,
        wire.RETRACTS_KEY: key,
        wire.REASON: "premise_superseded",
        "confidence": 1.0,
        "provenance": "inference",
        **extra,
    }


async def _scalar(sql: str) -> Any:
    async with pg_store.get_session() as session:
        return (await session.execute(text(sql))).scalar_one()


async def _rows(sql: str) -> list[Any]:
    async with pg_store.get_session() as session:
        return list((await session.execute(text(sql))).all())


def _router(tmp_path: Path) -> PacketRouter:
    root = tmp_path / "domains"
    (root / TENANT).mkdir(parents=True)
    (root / TENANT / "spec.yaml").write_text(yaml.safe_dump(SPEC), encoding="utf-8")
    return make_contract_live(
        PacketRouter(gate_url="https://gate-node:8080", domain_reader=DomainYamlReader(root)),
        TENANT,
    )


async def _converge(seeded: dict[str, str], lineage: dict[str, Any] | None) -> None:
    """The converge's graph-return lease and settle, then its commit, as handlers runs them."""
    channel = GraphReturnChannel.get_instance()
    claim = await channel.claim_for_entity(TENANT, "d-1")
    await channel.settle(
        claim,
        outcomes={t.intake_id: "seeded" for t in claim.targets if t.field_name in seeded},
        rejections={},
        consumed_by="converge:op-1",
    )
    router = MagicMock()
    router.graph_sync_pin = MagicMock(
        return_value=MagicMock(entity_type="depots", contract_digest="c" * 64)
    )
    emitter = MagicMock()
    emitter.emit_enrichment_completed = AsyncMock()
    with (
        patch("app.engines.packet_router.get_router", return_value=router),
        patch("app.services.event_emitter.get_emitter", return_value=emitter),
    ):
        await SideEffectCoordinator().commit_after_enrich(
            tenant=TENANT,
            entity_id="d-1",
            object_type="Depot",
            domain=TENANT,
            response_dict={"state": "completed", "fields": {"region": "north"}, "confidence": 0.9},
            settings=get_settings(),
            idempotency_key="op-1",
            node_label="Depot",
            graph_sync=False,
            defer_graph_sync=True,
            require_persistence=True,
            graph_fields=dict(SENT),
            graph_origin="converge",
            **({"field_lineage": lineage} if lineage is not None else {}),
        )


RESULT = {
    "inferences": [
        {"graph_seeded": ["a"], "enriched": [], "inferred": [], "inference_provenance": {}},
        {
            "graph_seeded": [],
            "enriched": [],
            "inferred": ["region"],
            "inference_provenance": {"region": {"rule_id": "r9", "inputs": {"a": 1.0}}},
        },
    ]
}


async def _converged_on_k() -> None:
    """CEG asserts `a` (finding K); a converge seeds it and derives `region` from it."""
    channel = GraphReturnChannel.get_instance()
    assert await channel.submit(_packet([_assert()], K)) == 1
    lineage = SeedLineage()
    with seed_lineage_scope(lineage):
        claim = await channel.claim_for_entity(TENANT, "d-1")
        await channel.settle(
            claim,
            outcomes={t.intake_id: "seeded" for t in claim.targets},
            rejections={},
            consumed_by="converge:op-1",
        )
    assert lineage.finding_keys() == {"a": KA}
    await _converge({}, field_lineage(RESULT, lineage.finding_keys(), SENT, None))


# ── N17-T2: purely derived ───────────────────────────────────────────────────


async def test_t2_a_purely_derived_value_is_withdrawn_once(db: None, tmp_path: Path) -> None:
    await _converged_on_k()
    channel = GraphReturnChannel.get_instance()
    await channel.submit(_packet([_retract()], "retract-1"))

    assert await _rows("SELECT state, reason FROM graph_return_targets") == [
        ("rejected", "retracted")
    ]
    assert await _rows("SELECT state, withdrawals FROM graph_retractions") == [
        ("withdrawal_queued", 1)
    ]
    source_seq, withdrawal_seq = await _rows("SELECT seq FROM graph_sync_intents ORDER BY seq")
    withdrawal = await pg_store.get_graph_intent(
        TENANT,
        (await _rows("SELECT effect_key FROM graph_sync_intents WHERE origin='retraction'"))[0][0],
    )
    assert withdrawal is not None and withdrawal.origin == "retraction"
    assert withdrawal.fields == {wire.WITHDRAWN_FIELDS: ["region"], "line_provenance": "enriched"}

    # Sent after its source, with a strictly greater version (W4).
    router = _router(tmp_path)
    contract = router.graph_sync_contract(TENANT, node_label="Depot")
    assert contract is not None
    await _sql(
        "UPDATE graph_sync_intents SET contract_digest = :d, state = 'acknowledged' "
        "WHERE origin = 'converge'",
        d=graph_sync_contract_digest(contract),
    )
    await _sql(
        "UPDATE graph_sync_intents SET contract_digest = :d WHERE origin = 'retraction'",
        d=graph_sync_contract_digest(contract),
    )
    ok = {"status": "success", "entity_type": "depots", "synced_count": 1}
    execute = AsyncMock(return_value=_answer(ok))
    with (
        patch.object(router._client, "execute", execute),
        patch("app.engines.packet_router.get_router", return_value=router),
    ):
        assert await SideEffectCoordinator().recover_graph_intents(get_settings()) == 1
    (row,) = [c.kwargs["payload"]["batch"][0] for c in execute.await_args_list]
    assert row == {
        "depot_id": "d-1",
        "line_provenance": "enriched",
        "sync_version": withdrawal_seq[0],
        wire.WITHDRAWN_FIELDS: ["region"],
    }
    assert withdrawal_seq[0] > source_seq[0]
    # N17-T7: no member is null.
    assert all(v is not None for v in row.values())
    assert await _rows("SELECT state FROM graph_sync_intents WHERE origin='retraction'") == [
        ("acknowledged",)
    ]


def _answer(payload: dict[str, Any]) -> Any:
    return create_transport_packet(
        action="sync",
        payload=payload,
        tenant=TENANT,
        source_node="gate",
        destination_node="enrichment-engine",
        reply_to="gate",
    )


async def _sql(sql: str, **params: Any) -> None:
    async with pg_store.get_session() as session:
        await session.execute(text(sql), params)


# ── N17-T3: independent evidence (durable half) ──────────────────────────────


async def test_t3_a_value_with_provider_evidence_is_never_withdrawn(db: None) -> None:
    channel = GraphReturnChannel.get_instance()
    await channel.submit(_packet([_assert()], K))
    lineage = SeedLineage()
    with seed_lineage_scope(lineage):
        claim = await channel.claim_for_entity(TENANT, "d-1")
        await channel.settle(
            claim,
            outcomes={t.intake_id: "seeded" for t in claim.targets},
            rejections={},
            consumed_by="c",
        )
    evidenced = {"inferences": [*RESULT["inferences"], {"enriched": ["region"]}]}
    await _converge({}, field_lineage(evidenced, lineage.finding_keys(), SENT, None))
    await channel.submit(_packet([_retract()], "retract-1"))
    assert await _scalar("SELECT count(*) FROM graph_sync_intents WHERE origin='retraction'") == 0
    assert await _rows("SELECT state FROM graph_retractions") == [("recorded",)]


# ── N17-T4: a stale withdrawal settles as today's stale path ─────────────────


async def test_t4_a_stale_withdrawal_is_dropped_not_retried(db: None, tmp_path: Path) -> None:
    await _converged_on_k()
    await GraphReturnChannel.get_instance().submit(_packet([_retract()], "retract-1"))
    router = _router(tmp_path)
    contract = router.graph_sync_contract(TENANT, node_label="Depot")
    assert contract is not None
    await _sql(
        "UPDATE graph_sync_intents SET contract_digest = :d, "
        "state = CASE WHEN origin = 'converge' THEN 'acknowledged' ELSE state END",
        d=graph_sync_contract_digest(contract),
    )
    stale = {
        "ack_schema": "l9.ceg.sync-ack/v1",
        "rows": [
            {
                "id": "d-1",
                "outcome": "stale",
                "reason": "stale_sync_version",
                "stored_version": 99,
                "incoming_version": 2,
            }
        ],
        "rows_truncated": False,
        "lines": {},
        "status": "success",
        "entity_type": "depots",
        "synced_count": 0,
    }
    execute = AsyncMock(return_value=_answer(stale))
    with (
        patch.object(router._client, "execute", execute),
        patch("app.engines.packet_router.get_router", return_value=router),
    ):
        await SideEffectCoordinator().recover_graph_intents(get_settings())
        await SideEffectCoordinator().recover_graph_intents(get_settings())
    assert execute.await_count == 1
    assert await _rows(
        "SELECT state, last_error FROM graph_sync_intents WHERE origin='retraction'"
    ) == [("failed_terminal", "refused:stale:stale_sync_version")]


# ── N17-T5, T6, T8, T9 ───────────────────────────────────────────────────────


async def test_t5_an_unknown_retracts_key_is_recorded_no_match(db: None) -> None:
    await _converged_on_k()
    await GraphReturnChannel.get_instance().submit(_packet([_retract(key="nobody")], "r-1"))
    assert await _rows("SELECT state FROM graph_retractions") == [("no_match",)]
    assert await _rows("SELECT state FROM graph_return_targets") == [("consumed",)]
    assert await _scalar("SELECT count(*) FROM graph_sync_intents WHERE origin='retraction'") == 0


async def test_t6_a_replayed_retraction_records_and_withdraws_once(db: None) -> None:
    await _converged_on_k()
    channel = GraphReturnChannel.get_instance()
    for _ in range(3):
        await channel.submit(_packet([_retract()], "retract-1"))
    assert await _scalar("SELECT count(*) FROM graph_retractions") == 1
    assert await _scalar("SELECT count(*) FROM graph_sync_intents WHERE origin='retraction'") == 1


async def test_t8_another_tenants_retraction_changes_nothing(db: None) -> None:
    await _converged_on_k()
    before = await _rows("SELECT id, state FROM graph_return_targets ORDER BY seq")
    await GraphReturnChannel.get_instance().submit(
        _packet([_retract(tenant_id=OTHER)], "retract-1")
    )
    await GraphReturnChannel.get_instance().submit(_packet([_retract()], "retract-2", tenant=OTHER))
    assert await _rows("SELECT id, state FROM graph_return_targets ORDER BY seq") == before
    assert await _rows("SELECT tenant_id, state FROM graph_retractions") == [(OTHER, "no_match")]
    assert await _scalar("SELECT count(*) FROM graph_sync_intents WHERE origin='retraction'") == 0


async def test_t9_a_pending_target_is_retracted_and_never_seeded(db: None) -> None:
    channel = GraphReturnChannel.get_instance()
    await channel.submit(_packet([_assert(), _assert("b")], K))
    await channel.submit(_packet([_retract()], "retract-1"))
    claim = await channel.claim_for_entity(TENANT, "d-1")
    assert [t.field_name for t in claim.targets] == ["b"]
    assert await _rows(
        "SELECT field_name, state, reason FROM graph_return_targets ORDER BY field_name"
    ) == [("a", "rejected", "retracted"), ("b", "consuming", None)]
    assert await _rows("SELECT state FROM graph_retractions") == [("recorded",)]
    assert await _scalar("SELECT count(*) FROM graph_sync_intents") == 0


# ── Q1: flag off, the new columns and table are never written ────────────────


async def test_flag_off_the_new_columns_stay_null(
    db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "l9_graph_retraction_enabled", False)
    channel = GraphReturnChannel.get_instance()
    await channel.submit(_packet([_assert()], K))
    with seed_lineage_scope(None):
        claim = await channel.claim_for_entity(TENANT, "d-1")
        assert all(t.finding_key is None for t in claim.targets)
        await channel.settle(
            claim,
            outcomes={t.intake_id: "seeded" for t in claim.targets},
            rejections={},
            consumed_by="c",
        )
    await _converge({}, None)
    await channel.submit(_packet([_retract()], "retract-1"))

    assert await _scalar("SELECT count(*) FROM graph_sync_intents") == 1
    assert (
        await _scalar("SELECT count(*) FROM graph_sync_intents WHERE field_lineage IS NOT NULL")
        == 0
    )
    assert (
        await _scalar("SELECT count(*) FROM graph_return_targets WHERE finding_key IS NOT NULL")
        == 0
    )
    assert await _scalar("SELECT count(*) FROM graph_retractions") == 0
    # The retract output was classified as before: an ordinary output (value None).
    assert await _scalar("SELECT count(*) FROM graph_return_targets") == 2


# ── Q2: migration 007 is additive and reverses ───────────────────────────────


def _alembic(url: str, *args: str) -> None:
    env = {**os.environ, "DATABASE_URL": url}
    env.pop("PYTEST_ADDOPTS", None)
    subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=REPO,
        env=env,
        check=True,
        capture_output=True,
    )


async def test_migration_007_adds_and_removes_only_its_own_objects(db: None) -> None:
    base = make_url(DB_URL)
    admin = create_async_engine(base, isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        await conn.execute(text("DROP DATABASE IF EXISTS eie_n17_migration"))
        await conn.execute(text("CREATE DATABASE eie_n17_migration"))
    await admin.dispose()
    url = base.set(database="eie_n17_migration").render_as_string(hide_password=False)
    probe = create_async_engine(url)

    async def objects() -> tuple[set[str], set[str]]:
        async with probe.connect() as conn:
            cols = await conn.execute(
                text(
                    "SELECT table_name || '.' || column_name FROM information_schema.columns "
                    "WHERE (table_name, column_name) IN "
                    "(('graph_return_targets','finding_key'),('graph_sync_intents','field_lineage'))"
                )
            )
            tables = await conn.execute(
                text("SELECT tablename FROM pg_tables WHERE tablename = 'graph_retractions'")
            )
            return {r[0] for r in cols}, {r[0] for r in tables}

    try:
        _alembic(url, "upgrade", "006")
        assert await objects() == (set(), set())
        _alembic(url, "upgrade", "007")
        assert await objects() == (
            {"graph_return_targets.finding_key", "graph_sync_intents.field_lineage"},
            {"graph_retractions"},
        )
        _alembic(url, "downgrade", "006")
        assert await objects() == (set(), set())
    finally:
        await probe.dispose()


# ── Codex review on #541: in-flight converge, per-field lineage, echo guard ──


async def test_a_retraction_during_an_in_flight_converge_is_reconciled_at_commit(
    db: None,
) -> None:
    """P1: the retraction lands after the converge seeded K but before its intent commits."""
    channel = GraphReturnChannel.get_instance()
    await channel.submit(_packet([_assert()], K))
    lineage = SeedLineage()
    with seed_lineage_scope(lineage):
        claim = await channel.claim_for_entity(TENANT, "d-1")
        # The retraction arrives while the converge holds the target.
        await channel.submit(_packet([_retract()], "retract-1"))
        await channel.settle(
            claim,
            outcomes={t.intake_id: "seeded" for t in claim.targets},
            rejections={},
            consumed_by="converge:op-1",
        )
    assert await _rows("SELECT state FROM graph_retractions") == [("recorded",)]
    await _converge({}, field_lineage(RESULT, lineage.finding_keys(), SENT, None))

    rows = await _rows("SELECT origin, fields FROM graph_sync_intents ORDER BY seq")
    assert [r[0] for r in rows] == ["converge", "retraction"]
    assert rows[1][1] == {wire.WITHDRAWN_FIELDS: ["region"], "line_provenance": "enriched"}
    assert await _rows("SELECT state, withdrawals FROM graph_retractions") == [
        ("withdrawal_queued", 1)
    ]


async def _intent(key: str, fields: dict[str, Any], lineage: dict[str, Any] | None) -> None:
    spec = pg_store.GraphIntentSpec(
        tenant_id=TENANT,
        effect_key=key,
        entity_id="d-1",
        fields=fields,
        domain=TENANT,
        node_label="Depot",
        endpoint="depots",
        contract_digest="c" * 64,
        origin="converge",
        field_lineage=lineage,
    )
    async with pg_store.get_session() as session:
        await pg_store._insert_graph_intent(session, spec, None)
    await _sql("UPDATE graph_sync_intents SET state = 'acknowledged' WHERE effect_key = :k", k=key)


NEEDS_K = {"region": {"findings": [KA], "provider_evidence": False}}


async def _consumed_k() -> None:
    channel = GraphReturnChannel.get_instance()
    await channel.submit(_packet([_assert()], K))
    claim = await channel.claim_for_entity(TENANT, "d-1")
    await channel.settle(
        claim,
        outcomes={t.intake_id: "seeded" for t in claim.targets},
        rejections={},
        consumed_by="c",
    )


async def test_a_later_intent_without_the_field_does_not_hide_its_lineage(db: None) -> None:
    """P2: the field's own latest write decides it, not the endpoint's latest intent."""
    await _consumed_k()
    await _intent("op-1", dict(SENT), NEEDS_K)
    await _intent("op-2", {"line_provenance": "enriched", "capacity": 3.0}, {})
    await GraphReturnChannel.get_instance().submit(_packet([_retract()], "retract-1"))
    rows = await _rows("SELECT fields FROM graph_sync_intents WHERE origin='retraction'")
    assert rows == [({wire.WITHDRAWN_FIELDS: ["region"], "line_provenance": "enriched"},)]


async def test_a_later_write_of_the_field_without_the_finding_keeps_it(db: None) -> None:
    await _consumed_k()
    await _intent("op-1", dict(SENT), NEEDS_K)
    await _intent("op-2", dict(SENT), {})  # region re-derived without K
    await GraphReturnChannel.get_instance().submit(_packet([_retract()], "retract-1"))
    assert await _scalar("SELECT count(*) FROM graph_sync_intents WHERE origin='retraction'") == 0


async def test_an_acknowledged_withdrawal_leaves_nothing_settled_for_the_echo_guard(
    db: None,
) -> None:
    """P2: a valid value derived again after its withdrawal is sent, never suppressed."""
    await _consumed_k()
    await _intent("op-1", dict(SENT), NEEDS_K)
    await GraphReturnChannel.get_instance().submit(_packet([_retract()], "retract-1"))
    await _sql("UPDATE graph_sync_intents SET state = 'acknowledged', attempts = 1")
    settled = await pg_store.graph_sync_settled_fields(TENANT, "d-1", "depots")
    assert "region" not in settled
    assert wire.WITHDRAWN_FIELDS not in settled


# ── Codex review on #545: one wire key, several outputs ──────────────────────


async def test_two_retractions_in_one_delivery_are_each_recorded(db: None) -> None:
    """P2: a delivery retracting two outputs of one assert packet records both."""
    channel = GraphReturnChannel.get_instance()
    await channel.submit(_packet([_assert(), _assert("b")], K))
    await channel.submit(_packet([_retract(), _retract(field="b")], "retract-1"))
    assert await _rows("SELECT field_name, state FROM graph_retractions ORDER BY field_name") == [
        ("a", "recorded"),
        ("b", "recorded"),
    ]
    assert await _rows(
        "SELECT field_name, reason FROM graph_return_targets ORDER BY field_name"
    ) == [("a", "retracted"), ("b", "retracted")]


async def test_retracting_one_output_withdraws_only_what_needed_it(db: None) -> None:
    """P1: a value derived from field b of the same packet survives the retraction of a."""
    channel = GraphReturnChannel.get_instance()
    await channel.submit(_packet([_assert(), _assert("b")], K))
    claim = await channel.claim_for_entity(TENANT, "d-1")
    await channel.settle(
        claim,
        outcomes={t.intake_id: "seeded" for t in claim.targets},
        rejections={},
        consumed_by="c",
    )
    kb = finding_identity(K, "d-1", "b", "r1")
    sent = {
        **SENT,
        "max_load": 9.0,
        "max_load_provenance": "enriched",
    }
    lineage = {
        "region": {"findings": [KA], "provider_evidence": False},
        "max_load": {"findings": [kb], "provider_evidence": False},
    }
    await _intent("op-1", sent, lineage)
    await channel.submit(_packet([_retract()], "retract-1"))
    rows = await _rows("SELECT fields FROM graph_sync_intents WHERE origin='retraction'")
    assert rows == [({wire.WITHDRAWN_FIELDS: ["region"], "line_provenance": "enriched"},)]

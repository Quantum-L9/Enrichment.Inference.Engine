"""Tier 2: `graph_sync_intents` matches its data contract.

Contract: docs/contracts/data/graph_sync_intents.md. The model, the migration
and the documented columns, constraints, indexes and states must agree; no
column may leak into a public payload.
"""

from __future__ import annotations

import re
from pathlib import Path

from sqlalchemy import UniqueConstraint

from app.services import pg_store
from app.services.pg_store import GraphSyncIntent

REPO = Path(__file__).resolve().parents[3]
DOC = REPO / "docs" / "contracts" / "data" / "graph_sync_intents.md"
MIGRATION = REPO / "migrations" / "versions" / "005_graph_sync_intents.py"

COLUMNS = {
    "id",
    "seq",
    "tenant_id",
    "effect_key",
    "entity_id",
    "node_label",
    "domain",
    "endpoint",
    "contract_digest",
    "cartridge_revision",
    "origin",
    "fields",
    "enrichment_result_id",
    "state",
    "attempts",
    "max_attempts",
    "next_attempt_at",
    "lease_owner",
    "lease_expires_at",
    "last_error",
    "last_ack",
    "created_at",
    "updated_at",
    "resolved_at",
}


#: Added by migration 007 (lane N17), nullable; written only while
#: L9_GRAPH_RETRACTION_ENABLED is on (graph_sync_intents.md *Withdrawal*).
N17_COLUMNS = {"field_lineage"}
N17_MIGRATION = REPO / "migrations" / "versions" / "007_graph_retraction.py"


#: Added by migration 010, nullable: rows written before it stay NULL.
CORRELATION_COLUMNS = {"correlation_id"}
CORRELATION_MIGRATION = REPO / "migrations" / "versions" / "010_graph_intent_correlation_id.py"


def test_model_columns_are_the_documented_columns() -> None:
    documented = COLUMNS | N17_COLUMNS | CORRELATION_COLUMNS
    assert set(GraphSyncIntent.__table__.columns.keys()) == documented
    doc = DOC.read_text(encoding="utf-8")
    for column in documented:
        assert f"`{column}`" in doc, column


def test_migration_010_adds_the_correlation_id_nullable() -> None:
    source = CORRELATION_MIGRATION.read_text(encoding="utf-8")
    assert re.search(r'^down_revision = "009"$', source, re.M)
    assert (
        'op.add_column("graph_sync_intents", sa.Column("correlation_id", sa.Text(), nullable=True))'
        in source
    )
    assert 'op.drop_column("graph_sync_intents", "correlation_id")' in source
    assert GraphSyncIntent.__table__.columns["correlation_id"].nullable


def test_the_gate_refusal_prefix_the_store_releases_is_the_routers() -> None:
    from app.engines.packet_router import GRAPH_SYNC_CONTRACT_UNPROVEN, GRAPH_SYNC_GATE_REFUSED
    from app.services.side_effect_coordinator import _DEFERRAL_REASONS

    assert pg_store.GRAPH_GATE_REFUSED == GRAPH_SYNC_GATE_REFUSED
    prefixes = (GRAPH_SYNC_CONTRACT_UNPROVEN, f"{GRAPH_SYNC_GATE_REFUSED}:")
    assert prefixes == _DEFERRAL_REASONS


def test_migration_007_adds_the_n17_column_nullable() -> None:
    source = N17_MIGRATION.read_text(encoding="utf-8")
    assert re.search(r'^down_revision = "006"$', source, re.M)
    assert re.search(
        r'op\.add_column\("graph_sync_intents", sa\.Column\("field_lineage", JSONB\(\), '
        r"nullable=True\)\)",
        source,
    )
    assert 'op.drop_column("graph_sync_intents", "field_lineage")' in source
    assert all(GraphSyncIntent.__table__.columns[c].nullable for c in N17_COLUMNS)


def test_migration_creates_every_model_column_after_004() -> None:
    source = MIGRATION.read_text(encoding="utf-8")
    assert re.search(r'^down_revision = "004"$', source, re.M)
    assert re.search(r'^revision = "005"$', source, re.M)
    created = set(re.findall(r'sa\.Column\(\s*"([a-z_]+)"', source))
    assert created == COLUMNS


def test_operation_key_is_unique_per_tenant() -> None:
    uniques = {
        c.name: tuple(col.name for col in c.columns)
        for c in GraphSyncIntent.__table__.constraints
        if isinstance(c, UniqueConstraint)
    }
    assert uniques["uq_graph_sync_intents_tenant_key"] == ("tenant_id", "effect_key")
    assert "uq_graph_sync_intents_tenant_key" in MIGRATION.read_text(encoding="utf-8")


def test_due_and_subject_indexes_match_the_migration() -> None:
    indexes = {i.name: tuple(c.name for c in i.columns) for i in GraphSyncIntent.__table__.indexes}
    assert indexes["ix_graph_sync_intents_due"] == ("state", "next_attempt_at")
    assert indexes["ix_graph_sync_intents_subject"] == (
        "tenant_id",
        "entity_id",
        "endpoint",
        "seq",
    )
    source = MIGRATION.read_text(encoding="utf-8")
    for name in indexes:
        assert name in source


def test_states_are_the_documented_states() -> None:
    states = {
        pg_store.GRAPH_INTENT_PENDING,
        pg_store.GRAPH_INTENT_DISPATCHING,
        pg_store.GRAPH_INTENT_ACKNOWLEDGED,
        pg_store.GRAPH_INTENT_FAILED_TERMINAL,
        pg_store.GRAPH_INTENT_SUPERSEDED,
    }
    assert states == {"pending", "dispatching", "acknowledged", "failed_terminal", "superseded"}
    assert {
        "acknowledged",
        "failed_terminal",
        "superseded",
    } == pg_store.GRAPH_INTENT_TERMINAL_STATES
    doc = DOC.read_text(encoding="utf-8")
    for state in states:
        assert f"`{state}`" in doc, state


def test_no_intent_column_reaches_a_public_payload_contract() -> None:
    """Internal state only: no payload schema under docs/contracts names an intent column."""
    internal = {"effect_key", "lease_owner", "lease_expires_at", "next_attempt_at"}
    for schema in (REPO / "docs" / "contracts").rglob("*.json"):
        text = schema.read_text(encoding="utf-8")
        for column in internal:
            assert f'"{column}"' not in text, (schema, column)

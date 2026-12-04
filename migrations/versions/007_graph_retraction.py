"""Joint retraction v1 (lane N17, D15): retractions and the lineage they read.

Additive only, every new column nullable:

* ``graph_retractions`` -- one row per (tenant_id, producer_key, retracts_key):
  a Half A retraction CEG sent, and what it changed.
* ``graph_return_targets.finding_key`` -- the finding an asserted output names,
  so a later retraction finds the targets EIE retained or consumed.
* ``graph_sync_intents.field_lineage`` -- per sent field, the findings its value
  needed; read only by a retraction.

The columns stay NULL, and the table empty, while L9_GRAPH_RETRACTION_ENABLED
is off. ``downgrade`` removes exactly what ``upgrade`` adds.

Revision ID: 007
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "007"
down_revision = "006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("graph_return_targets", sa.Column("finding_key", sa.String(256), nullable=True))
    op.add_column("graph_sync_intents", sa.Column("field_lineage", JSONB(), nullable=True))
    op.create_table(
        "graph_retractions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("retracts_key", sa.String(256), nullable=False),
        sa.Column("entity_id", sa.String(256), nullable=False),
        sa.Column("field_name", sa.String(128), nullable=False),
        sa.Column("rule", sa.String(128), nullable=True),
        sa.Column("origin_packet_id", sa.String(128), nullable=False),
        sa.Column("producer_key", sa.String(256), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("targets_rejected", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("withdrawals", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "tenant_id", "producer_key", "retracts_key", name="uq_graph_retractions_delivery"
        ),
    )
    op.create_index("ix_graph_retractions_key", "graph_retractions", ["tenant_id", "retracts_key"])
    op.create_index(
        "ix_graph_return_targets_finding",
        "graph_return_targets",
        ["tenant_id", "finding_key"],
    )


def downgrade() -> None:
    op.drop_index("ix_graph_return_targets_finding", table_name="graph_return_targets")
    op.drop_index("ix_graph_retractions_key", table_name="graph_retractions")
    op.drop_table("graph_retractions")
    op.drop_column("graph_sync_intents", "field_lineage")
    op.drop_column("graph_return_targets", "finding_key")

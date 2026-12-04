"""Relationship-evidence withdrawal v1 (lane N21, D19 A): the evidence EIE carried.

Additive only:

* ``relationship_evidence_ledger`` -- one row per (tenant_id, evidence_ref): the
  provider and attested source node that first carried it, the endpoint it went
  to, the last ``evidence_version`` recorded, its state (``carried`` /
  ``withdrawn``) and CEG's last answer to a withdrawal.

The table stays empty while L9_RELATIONSHIP_WITHDRAWAL_ENABLED is off.
``downgrade`` removes exactly what ``upgrade`` adds.

Revision ID: 008
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "008"
down_revision = "007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "relationship_evidence_ledger",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("evidence_ref", sa.String(256), nullable=False),
        sa.Column("provider", sa.String(128), nullable=False),
        sa.Column("source_node", sa.String(128), nullable=False),
        sa.Column("relation_type", sa.String(128), nullable=False),
        sa.Column("entity_type", sa.String(128), nullable=False),
        sa.Column("evidence_version", sa.BigInteger(), nullable=True),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("last_withdrawal_status", sa.String(64), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("tenant_id", "evidence_ref", name="uq_relationship_evidence_ref"),
    )


def downgrade() -> None:
    op.drop_table("relationship_evidence_ledger")

"""Relationship-evidence withdrawal v1: key the ledger per relationship type.

N21 contract v1 acceptance, decision D-4
(docs/campaigns/eie-capability-realization-ii-12-03-26/lanes/N21_CONTRACT_V1_ACCEPTANCE.md):
CEG's evidence identity is ``(tenant, relationship_type, evidence_ref)``, so
``relationship_evidence_ledger`` is keyed on ``(tenant_id, relation_type,
evidence_ref)`` instead of ``(tenant_id, evidence_ref)``. No column is added or
removed and no row is changed: only the unique constraint is replaced.

``downgrade`` restores the 008 constraint. It fails, changing nothing, if two
rows already share a ``(tenant_id, evidence_ref)`` under different relationship
types; those rows are never merged or deleted to make it pass.

Revision ID: 009
"""

from __future__ import annotations

from alembic import op

revision = "009"
down_revision = "008"
branch_labels = None
depends_on = None

TABLE = "relationship_evidence_ledger"
OLD = "uq_relationship_evidence_ref"
NEW = "uq_relationship_evidence_type_ref"


def upgrade() -> None:
    op.drop_constraint(OLD, TABLE, type_="unique")
    op.create_unique_constraint(NEW, TABLE, ["tenant_id", "relation_type", "evidence_ref"])


def downgrade() -> None:
    op.drop_constraint(NEW, TABLE, type_="unique")
    op.create_unique_constraint(OLD, TABLE, ["tenant_id", "evidence_ref"])

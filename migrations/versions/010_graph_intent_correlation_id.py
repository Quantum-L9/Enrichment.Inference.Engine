"""Graph-sync intents carry the correlation id of the request that produced them.

Additive only: ``graph_sync_intents.correlation_id``, nullable. A row written
before this revision keeps NULL and is sent without a caller's id, as before.

Apply this revision BEFORE rolling out the code that reads the column: that code
names it on every intent read, claim and insert, and fails on a database that
lacks it. The earlier code never names the column, so it runs unchanged against
the migrated table. Roll back in the opposite order: code first, then
``downgrade``, which removes exactly what ``upgrade`` adds.

Revision ID: 010
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "010"
down_revision = "009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("graph_sync_intents", sa.Column("correlation_id", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("graph_sync_intents", "correlation_id")

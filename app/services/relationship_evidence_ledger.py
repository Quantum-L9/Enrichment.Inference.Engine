"""The relationship evidence EIE carried, so it withdraws only what it carried (lane N21).

N21 contract v1 acceptance (docs/campaigns/eie-capability-realization-ii-12-03-26/
lanes/N21_CONTRACT_V1_ACCEPTANCE.md); CTO ruling N21 Q3/Q4: EIE may withdraw only
evidence it previously sent for the same tenant and provider, from the same
attested source, and only at an ``evidence_version`` strictly greater than the
last one it recorded for that evidence. Unknown evidence, or evidence with no
recorded version, is refused locally rather than guessed. CEG's own
``withdrawal_not_owner`` stays as the second check.

One row per ``(tenant_id, relation_type, evidence_ref)``: CEG's evidence identity
is per relationship type, so the same ``evidence_ref`` under two relationship
types is two independent rows with two independent versions (contract v1 D-4,
migration 009):

* ``record_carried`` -- after CEG acknowledged an assert. The first carrier's
  provider and source node are kept; the version only ever rises (PostgreSQL
  ``GREATEST`` ignores NULL), and a re-assert marks the row ``carried`` again.
* ``record_withdrawal_answer`` -- every CEG answer to a withdraw row; only
  ``withdrawn`` moves the row to ``withdrawn`` at that version.

Nothing is read or written while ``L9_RELATIONSHIP_WITHDRAWAL_ENABLED`` is off.

L9_META:
  tier: 2
  domain: graph-evidence
  authority: N21 contract v1 acceptance; CTO ANSWER N21 Q3/Q4
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from sqlalchemy import BigInteger, DateTime, String, UniqueConstraint, func, select, update
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, mapped_column

from app.engines import relationship_withdrawal_wire as relwire

from . import pg_store
from .pg_models import Base

STATE_CARRIED = "carried"
STATE_WITHDRAWN = "withdrawn"


class RelationshipEvidenceRecord(Base):
    """One relationship evidence row EIE carried to CEG (migrations 008, 009)."""

    __tablename__ = "relationship_evidence_ledger"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False)
    evidence_ref: Mapped[str] = mapped_column(String(256), nullable=False)
    provider: Mapped[str] = mapped_column(String(128), nullable=False)
    source_node: Mapped[str] = mapped_column(String(128), nullable=False)
    relation_type: Mapped[str] = mapped_column(String(128), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(128), nullable=False)
    # BIGINT: a version is a signed 64-bit integer (relwire.EVIDENCE_VERSION_MAX).
    evidence_version: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    last_withdrawal_status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "relation_type",
            "evidence_ref",
            name="uq_relationship_evidence_type_ref",
        ),
    )


@dataclass(frozen=True, slots=True)
class CarriedEvidence:
    """What EIE recorded about one relationship evidence row."""

    tenant_id: str
    evidence_ref: str
    provider: str
    source_node: str
    relation_type: str
    entity_type: str
    evidence_version: int | None
    state: str
    last_withdrawal_status: str | None = None


class RelationshipEvidenceLedger(Protocol):
    """What withdrawal needs from persistence. Every method may raise."""

    async def get(
        self, tenant_id: str, relation_type: str, evidence_ref: str
    ) -> CarriedEvidence | None:
        """The tenant's record of ``evidence_ref`` under ``relation_type``, or None."""

    async def record_carried(self, evidence: CarriedEvidence) -> None:
        """Record an acknowledged assert: keep the first carrier, only raise the version."""

    async def record_withdrawal_answer(
        self,
        tenant_id: str,
        relation_type: str,
        evidence_ref: str,
        evidence_version: int,
        status: str,
    ) -> None:
        """Record CEG's outcome for a withdraw row; only ``withdrawn`` moves the state."""


class PgRelationshipEvidenceLedger:
    """The ledger on EIE's PostgreSQL store (``pg_store.get_session``)."""

    async def get(
        self, tenant_id: str, relation_type: str, evidence_ref: str
    ) -> CarriedEvidence | None:
        async with pg_store.get_session() as session:
            row = (
                await session.execute(
                    select(RelationshipEvidenceRecord).where(
                        RelationshipEvidenceRecord.tenant_id == tenant_id,
                        RelationshipEvidenceRecord.relation_type == relation_type,
                        RelationshipEvidenceRecord.evidence_ref == evidence_ref,
                    )
                )
            ).scalar_one_or_none()
        if row is None:
            return None
        return CarriedEvidence(
            tenant_id=row.tenant_id,
            evidence_ref=row.evidence_ref,
            provider=row.provider,
            source_node=row.source_node,
            relation_type=row.relation_type,
            entity_type=row.entity_type,
            evidence_version=row.evidence_version,
            state=row.state,
            last_withdrawal_status=row.last_withdrawal_status,
        )

    async def record_carried(self, evidence: CarriedEvidence) -> None:
        statement = insert(RelationshipEvidenceRecord).values(
            id=uuid.uuid4(),
            tenant_id=evidence.tenant_id,
            evidence_ref=evidence.evidence_ref,
            provider=evidence.provider,
            source_node=evidence.source_node,
            relation_type=evidence.relation_type,
            entity_type=evidence.entity_type,
            evidence_version=evidence.evidence_version,
            state=STATE_CARRIED,
        )
        statement = statement.on_conflict_do_update(
            index_elements=["tenant_id", "relation_type", "evidence_ref"],
            set_={
                RelationshipEvidenceRecord.evidence_version.key: func.greatest(
                    RelationshipEvidenceRecord.evidence_version,
                    statement.excluded.evidence_version,
                ),
                "state": STATE_CARRIED,
                "updated_at": func.now(),
            },
        )
        async with pg_store.get_session() as session:
            await session.execute(statement)

    async def record_withdrawal_answer(
        self,
        tenant_id: str,
        relation_type: str,
        evidence_ref: str,
        evidence_version: int,
        status: str,
    ) -> None:
        values: dict[str, object] = {"last_withdrawal_status": status, "updated_at": func.now()}
        if status == relwire.ACK_WITHDRAWN:
            values.update(state=STATE_WITHDRAWN, evidence_version=evidence_version)
        async with pg_store.get_session() as session:
            await session.execute(
                update(RelationshipEvidenceRecord)
                .where(
                    RelationshipEvidenceRecord.tenant_id == tenant_id,
                    RelationshipEvidenceRecord.relation_type == relation_type,
                    RelationshipEvidenceRecord.evidence_ref == evidence_ref,
                )
                .values(**values)
            )

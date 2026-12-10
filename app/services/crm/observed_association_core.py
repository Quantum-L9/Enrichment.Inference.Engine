"""
Observed association -> graph relationship evidence: the provider-neutral core.

One observed association between two provider records becomes one
``RelationshipAssertion`` proposed through the existing
``PacketRouter.notify_relationship_sync`` (Gate ``sync`` -> CEG). This module
holds the part of that path that does not depend on where the association came
from: key and tenant checks, resolution of the tenant-declared mapping
(``observedfrom`` / ``refnamespace``, QM.POC0.TENANT_ASSOCIATION_MAPPING.004),
the deterministic evidence identity, the assertion build and the mapping of the
router's typed answer onto ``ProducerStatus``.

It names no provider, reads no provider and holds no relationship vocabulary.
A provider adapter supplies an ``ObservedAssociationFact`` and a ``source_ref``;
the tenant's spec decides what the association means. Callers that must refuse
before any provider I/O resolve first (``resolve_observed_contract``) and assert
afterwards (``assert_resolved_association``); a caller that already holds the
fact uses ``assert_observed_association``, which does both in order.

Mirror, not approval: a ``SYNCED`` result whose row carried the association is
``MAPPING_VERIFIED_BY_CEG``; every other result after resolution is
``MAPPING_UNVERIFIED_MIRROR`` (D-9). ``confidence=1.0`` states certainty that
the association is present in the source, never relevance.

Withdrawal (lane N21, contract v1 acceptance; only while the caller passes a ledger, which the
ingest handler does only with ``L9_RELATIONSHIP_WITHDRAWAL_ENABLED`` on): an
acknowledged assert is recorded in the ``RelationshipEvidenceLedger``, and
``withdraw_observed_association`` withdraws only evidence that ledger shows this
provider and source carried, at a version strictly above the recorded one.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any

import structlog

from app.engines import relationship_withdrawal_wire as relwire
from app.engines.observed_association_contract import (
    MAPPING_VERIFIED_BY_CEG,
    ObservedRelationshipContract,
)
from app.engines.packet_router import (
    CEG_OBSERVED_ASSOCIATION_REJECTED,
    PacketRouter,
    RelationshipAssertion,
    RelationshipSyncOutcome,
    RelationshipSyncResult,
    is_evidence_version,
    is_withdraw_reason,
    relationship_assertion_defects,
)

if TYPE_CHECKING:
    from app.services.relationship_evidence_ledger import (
        CarriedEvidence,
        RelationshipEvidenceLedger,
    )

logger = structlog.get_logger("observed_association_core")

# Certainty that the association is present in the source -- never relevance.
OBSERVED_MEMBERSHIP_CONFIDENCE = 1.0


class ProducerStatus(StrEnum):
    SYNCED = "SYNCED"
    INVALID_INPUT = "INVALID_INPUT"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    SOURCE_NOT_AVAILABLE = "SOURCE_NOT_AVAILABLE"
    CONTRACT_NOT_DECLARED = "CONTRACT_NOT_DECLARED"
    TRANSPORT_UNAVAILABLE = "TRANSPORT_UNAVAILABLE"
    NOT_ACKNOWLEDGED = "NOT_ACKNOWLEDGED"
    # D-9: CEG refused the provider association this mirror mapped, because CEG's
    # own tenant spec does not declare it -- the mirror has drifted from CEG.
    MAPPING_REJECTED_BY_CEG = "MAPPING_REJECTED_BY_CEG"
    # Lane N21 (contract v1 acceptance): withdrawal answers. WITHDRAWN is the only success.
    WITHDRAWN = "WITHDRAWN"
    WITHDRAWAL_NOT_NEWER = "WITHDRAWAL_NOT_NEWER"
    STALE_EVIDENCE_VERSION = "STALE_EVIDENCE_VERSION"
    WITHDRAWAL_EVIDENCE_NOT_FOUND = "WITHDRAWAL_EVIDENCE_NOT_FOUND"
    WITHDRAWAL_NOT_OWNER = "WITHDRAWAL_NOT_OWNER"
    WITHDRAWAL_ROW_INVALID = "WITHDRAWAL_ROW_INVALID"
    # A re-assert of evidence CEG had withdrawn: a success.
    REINSTATED = "REINSTATED"
    # A strictly newer assert of live evidence: a success (the edge's version moved).
    VERSION_ADVANCED = "VERSION_ADVANCED"
    # An equal-or-lower assert of withdrawn evidence: nothing changed; a refusal.
    ASSERTION_NOT_NEWER = "ASSERTION_NOT_NEWER"
    # Refused locally: EIE recorded no version for this evidence, so it cannot
    # tell whether the withdrawal is newer, and does not guess (CTO ruling Q4).
    EVIDENCE_VERSION_NOT_RECORDED = "EVIDENCE_VERSION_NOT_RECORDED"
    # Refused locally, nothing sent: an assert without evidence_version of
    # evidence the ledger holds a version for (contract v1 D-3). CEG would
    # refuse the whole batch; EIE never sends it and never invents a version.
    EVIDENCE_VERSION_REQUIRED = "EVIDENCE_VERSION_REQUIRED"
    # The ledger could not be read or written; retry.
    LEDGER_UNAVAILABLE = "LEDGER_UNAVAILABLE"


#: CEG's withdrawal statuses, as the result statuses that report them.
WITHDRAWAL_STATUS_BY_ACK: dict[str, ProducerStatus] = {
    relwire.ACK_WITHDRAWN: ProducerStatus.WITHDRAWN,
    relwire.ACK_NOT_NEWER: ProducerStatus.WITHDRAWAL_NOT_NEWER,
    relwire.ACK_STALE: ProducerStatus.STALE_EVIDENCE_VERSION,
    relwire.ACK_NOT_FOUND: ProducerStatus.WITHDRAWAL_EVIDENCE_NOT_FOUND,
    relwire.ACK_NOT_OWNER: ProducerStatus.WITHDRAWAL_NOT_OWNER,
    relwire.ACK_ROW_INVALID: ProducerStatus.WITHDRAWAL_ROW_INVALID,
    relwire.ACK_REINSTATED: ProducerStatus.REINSTATED,
    relwire.ACK_VERSION_ADVANCED: ProducerStatus.VERSION_ADVANCED,
    relwire.ACK_ASSERTION_NOT_NEWER: ProducerStatus.ASSERTION_NOT_NEWER,
}


@dataclass(frozen=True, slots=True)
class ObservedRelationshipResult:
    status: ProducerStatus
    detail: str
    evidence_ref: str | None = None
    source_ref: str | None = None
    ceg_ack: dict[str, Any] | None = None
    # Set once a mapping was resolved: which spec mirror decided it, and whether
    # CEG cross-checked it (D-9): MAPPING_VERIFIED_BY_CEG only on SYNCED with the
    # association on the row, MAPPING_UNVERIFIED_MIRROR otherwise.
    mapping_fingerprint: str | None = None
    mapping_verification: str | None = None


@dataclass(frozen=True, slots=True)
class ObservedAssociationFact:
    """One association a provider reports between two of its records.

    Object types are in the form the tenant spec's ``observedfrom`` declares;
    record ids are the provider's ids as strings. It names no tenant edge.
    """

    provider: str
    from_object_type: str
    from_record_id: str
    to_object_type: str
    to_record_id: str
    category: str
    type_id: int
    # Lane N21: the source owner's version, carried unchanged; None unless the
    # caller supplied one with L9_RELATIONSHIP_WITHDRAWAL_ENABLED on.
    evidence_version: int | None = None


@dataclass(frozen=True, slots=True)
class CarrierRecord:
    """Who carried an assertion, for the withdrawal ledger (lane N21)."""

    ledger: RelationshipEvidenceLedger
    source_node: str


def association_key_defects(
    from_object_type: Any,
    to_object_type: Any,
    association_category: Any,
    association_type_id: Any,
) -> list[str]:
    """Defects of the association key a caller asks about (no provider grammar)."""
    defects = [
        f"{name} missing"
        for name, value in (
            ("from_object_type", from_object_type),
            ("to_object_type", to_object_type),
            ("association_category", association_category),
        )
        if not isinstance(value, str) or not value.strip()
    ]
    type_id = association_type_id
    if isinstance(type_id, bool) or not isinstance(type_id, int) or type_id < 1:
        defects.append("association_type_id must be a positive integer")
    return defects


def tenant_defects(tenant_id: Any) -> list[str]:
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        return ["tenant_id missing"]
    return []


def record_id_defects(from_record_id: Any, to_record_id: Any) -> list[str]:
    """Provider-neutral record-id check: each id is a non-blank string."""
    return [
        f"{name} missing"
        for name, value in (("from_record_id", from_record_id), ("to_record_id", to_record_id))
        if not isinstance(value, str) or not value.strip()
    ]


def observed_evidence_ref(
    tenant_id: str, contract: ObservedRelationshipContract, fact: ObservedAssociationFact
) -> str:
    """Deterministic identity of one observed association for one tenant.

    Hashes tenant, provider, the ordered (from, to) object types and record ids,
    the association category/typeId and the endpoint ref namespaces. No
    timestamp, randomness or label: the same association always yields the
    same ref; a different direction, type or endpoint identity a different one.
    """
    identity = {
        "tenant": tenant_id,
        "provider": fact.provider,
        "from": [fact.from_object_type, fact.from_record_id],
        "to": [fact.to_object_type, fact.to_record_id],
        "category": contract.association_category,
        "type_id": contract.association_type_id,
        "ref_namespaces": [contract.subject_ref_namespace, contract.object_ref_namespace],
    }
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode("utf-8")).hexdigest()
    return f"evidence:{fact.provider}:association:{digest[:24]}"


def resolved_result(
    contract: ObservedRelationshipContract,
    status: ProducerStatus,
    detail: str,
    evidence_ref: str | None = None,
    source_ref: str | None = None,
    ceg_ack: dict[str, Any] | None = None,
    mapping_verification: str | None = None,
) -> ObservedRelationshipResult:
    """A result after resolution: it always names the mirror mapping that decided it."""
    return ObservedRelationshipResult(
        status,
        detail,
        evidence_ref,
        source_ref,
        ceg_ack,
        mapping_fingerprint=contract.mapping_fingerprint,
        mapping_verification=mapping_verification or contract.mapping_verification,
    )


def resolve_observed_contract(
    *,
    tenant_id: str,
    provider: str,
    from_object_type: str,
    to_object_type: str,
    association_category: str,
    association_type_id: int,
    router: PacketRouter,
) -> ObservedRelationshipContract | ObservedRelationshipResult:
    """The tenant-declared mapping for one association, else ``CONTRACT_NOT_DECLARED``.

    Performs no provider I/O and sends nothing.
    """
    contract = router.observed_association_contract(
        tenant_id,
        provider=provider,
        from_object_type=from_object_type,
        to_object_type=to_object_type,
        association_category=association_category,
        association_type_id=association_type_id,
    )
    if contract is None:
        return ObservedRelationshipResult(
            ProducerStatus.CONTRACT_NOT_DECLARED,
            f"tenant {tenant_id!r} declares no relationship for the {provider} association "
            f"{from_object_type}->{to_object_type} {association_category}:{association_type_id} "
            "(one observedfrom entry on a valid relationship endpoint, refnamespace on both nodes)",
        )
    logger.info(
        "observed_association_mapping_resolved",
        tenant_id=tenant_id,
        relation_type=contract.sync.relation_type,
        entity_type=contract.sync.entity_type,
        mapping_fingerprint=contract.mapping_fingerprint,
        mapping_verification=contract.mapping_verification,
    )
    return contract


async def assert_resolved_association(
    *,
    tenant_id: str,
    contract: ObservedRelationshipContract,
    fact: ObservedAssociationFact,
    source_ref: str,
    router: PacketRouter,
    correlation_id: str | None,
    send_observed_association: bool,
    carrier: CarrierRecord | None = None,
) -> ObservedRelationshipResult:
    """Build the assertion for a resolved mapping, propose it, and type the answer.

    With a ``carrier`` (lane N21), an acknowledged row is recorded in its ledger
    before the answer is ``SYNCED``; a ledger failure answers NOT_ACKNOWLEDGED,
    so the caller's retry replays in CEG and records it.
    """
    evidence_ref = observed_evidence_ref(tenant_id, contract, fact)
    if carrier is not None and fact.evidence_version is None:
        unversioned = await _unversioned_assert_refusal(carrier, tenant_id, contract, evidence_ref)
        if unversioned is not None:
            return resolved_result(
                contract, unversioned[0], unversioned[1], evidence_ref, source_ref
            )
    assertion = RelationshipAssertion(
        subject_label=contract.sync.from_label,
        subject_id=f"{contract.subject_ref_namespace}:{fact.from_record_id}",
        relation_type=contract.sync.relation_type,
        object_label=contract.sync.to_label,
        object_id=f"{contract.object_ref_namespace}:{fact.to_record_id}",
        evidence_ref=evidence_ref,
        source_ref=source_ref,
        confidence=OBSERVED_MEMBERSHIP_CONFIDENCE,
        assertion_status="observed",
        polarity="positive",
        observed_association=(
            (
                contract.provider,
                contract.from_object_type,
                contract.to_object_type,
                contract.association_category,
                contract.association_type_id,
            )
            if send_observed_association
            else None
        ),
        evidence_version=fact.evidence_version,
        # With the flag on (a carrier) the row names its op, so CEG answers it
        # per row (relwire.ACK_ROWS); with it off no op is sent, as before.
        op=relwire.OP_ASSERT if carrier is not None else None,
    )
    assertion_defects = relationship_assertion_defects(assertion)
    if assertion_defects:
        return resolved_result(
            contract,
            ProducerStatus.INVALID_INPUT,
            "; ".join(assertion_defects),
            evidence_ref,
            source_ref,
        )

    # notify_relationship_sync re-resolves the endpoint by labels from the same
    # spec; that second resolution must agree (defence in depth).
    sync = await router.notify_relationship_sync(tenant_id, assertion, correlation_id)
    if sync.outcome is RelationshipSyncOutcome.ACKNOWLEDGED and sync.ack is not None:
        return await _acknowledged_result(
            sync, assertion, contract, fact, tenant_id, source_ref, carrier
        )
    refused = WITHDRAWAL_STATUS_BY_ACK.get(sync.row_outcome or "")
    if refused is not None:  # a recognised CEG refusal of a versioned assert row
        return resolved_result(contract, refused, sync.detail, evidence_ref, source_ref)
    if sync.outcome is RelationshipSyncOutcome.TRANSPORT_UNAVAILABLE:
        return resolved_result(
            contract,
            ProducerStatus.TRANSPORT_UNAVAILABLE,
            f"Gate could not carry the relationship after retries: {sync.detail}",
            evidence_ref,
            source_ref,
        )
    if (
        assertion.observed_association is not None
        and CEG_OBSERVED_ASSOCIATION_REJECTED in sync.detail
    ):
        logger.warning(
            "observed_association_mirror_drift",
            tenant_id=tenant_id,
            relation_type=contract.sync.relation_type,
            entity_type=contract.sync.entity_type,
            mapping_fingerprint=contract.mapping_fingerprint,
            detail=sync.detail,
        )
        return resolved_result(
            contract,
            ProducerStatus.MAPPING_REJECTED_BY_CEG,
            "CEG refused the association this node's spec mirror mapped; the mirror has "
            f"drifted from CEG's tenant spec: {sync.detail}",
            evidence_ref,
            source_ref,
        )
    return resolved_result(
        contract,
        ProducerStatus.NOT_ACKNOWLEDGED,
        f"CEG did not acknowledge the relationship: {sync.detail}",
        evidence_ref,
        source_ref,
    )


async def _acknowledged_result(
    sync: RelationshipSyncResult,
    assertion: RelationshipAssertion,
    contract: ObservedRelationshipContract,
    fact: ObservedAssociationFact,
    tenant_id: str,
    source_ref: str,
    carrier: CarrierRecord | None,
) -> ObservedRelationshipResult:
    """An acknowledged assert: recorded as carried when withdrawal is on, then typed."""
    evidence_ref = assertion.evidence_ref
    if carrier is not None and not await _record_carried(
        carrier, tenant_id, contract, fact, evidence_ref
    ):
        return resolved_result(
            contract,
            ProducerStatus.NOT_ACKNOWLEDGED,
            "CEG acknowledged the row but EIE could not record that it carried it; "
            "resend: CEG replays it",
            evidence_ref,
            source_ref,
        )
    # D-9: CEG refuses a row whose association its own observedfrom does not
    # declare, so its acknowledgment of a row carrying one is a cross-check.
    # reinstated / version_advanced are named; created, replayed or no row
    # outcome are SYNCED, decided by the counts as before.
    status = {
        relwire.ACK_REINSTATED: ProducerStatus.REINSTATED,
        relwire.ACK_VERSION_ADVANCED: ProducerStatus.VERSION_ADVANCED,
    }.get(sync.row_outcome or "", ProducerStatus.SYNCED)
    return resolved_result(
        contract,
        status,
        "acknowledged by CEG",
        evidence_ref,
        source_ref,
        sync.ack,
        mapping_verification=(
            MAPPING_VERIFIED_BY_CEG if assertion.observed_association is not None else None
        ),
    )


async def assert_observed_association(
    *,
    tenant_id: str,
    fact: ObservedAssociationFact,
    source_ref: str,
    router: PacketRouter,
    correlation_id: str | None,
    send_observed_association: bool,
    carrier: CarrierRecord | None = None,
) -> ObservedRelationshipResult:
    """Check, resolve, assert and propose one association a caller already holds.

    Never raises for a refusal. Nothing is sent unless the key, the tenant and
    the record ids are well formed and the tenant's spec declares the mapping.
    """
    defects = association_key_defects(
        fact.from_object_type, fact.to_object_type, fact.category, fact.type_id
    )
    defects.extend(record_id_defects(fact.from_record_id, fact.to_record_id))
    defects.extend(tenant_defects(tenant_id))
    if not isinstance(fact.provider, str) or not fact.provider.strip():
        defects.append("provider missing")
    if defects:
        return ObservedRelationshipResult(ProducerStatus.INVALID_INPUT, "; ".join(defects))

    resolved = resolve_observed_contract(
        tenant_id=tenant_id,
        provider=fact.provider,
        from_object_type=fact.from_object_type,
        to_object_type=fact.to_object_type,
        association_category=fact.category,
        association_type_id=fact.type_id,
        router=router,
    )
    if isinstance(resolved, ObservedRelationshipResult):
        return resolved
    return await assert_resolved_association(
        tenant_id=tenant_id,
        contract=resolved,
        fact=fact,
        source_ref=source_ref,
        router=router,
        correlation_id=correlation_id,
        send_observed_association=send_observed_association,
        carrier=carrier,
    )


# ── Lane N21 (contract v1 acceptance): relationship-evidence withdrawal ──


async def _record_carried(
    carrier: CarrierRecord,
    tenant_id: str,
    contract: ObservedRelationshipContract,
    fact: ObservedAssociationFact,
    evidence_ref: str,
) -> bool:
    from app.services.relationship_evidence_ledger import STATE_CARRIED, CarriedEvidence

    try:
        await carrier.ledger.record_carried(
            CarriedEvidence(
                tenant_id=tenant_id,
                evidence_ref=evidence_ref,
                provider=fact.provider,
                source_node=carrier.source_node,
                relation_type=contract.sync.relation_type,
                entity_type=contract.sync.entity_type,
                evidence_version=fact.evidence_version,
                state=STATE_CARRIED,
            )
        )
    except Exception as exc:  # any store failure: the row is not recorded
        logger.error(
            "relationship_evidence_record_failed",
            tenant_id=tenant_id,
            evidence_ref=evidence_ref,
            error=str(exc),
        )
        return False
    return True


async def _unversioned_assert_refusal(
    carrier: CarrierRecord,
    tenant_id: str,
    contract: ObservedRelationshipContract,
    evidence_ref: str,
) -> tuple[ProducerStatus, str] | None:
    """Contract v1 D-3: never send an unversioned assert of evidence with a recorded version."""
    try:
        carried = await carrier.ledger.get(tenant_id, contract.sync.relation_type, evidence_ref)
    except Exception as exc:  # any store failure: nothing is sent
        logger.error(
            "relationship_evidence_read_failed",
            tenant_id=tenant_id,
            evidence_ref=evidence_ref,
            error=str(exc),
        )
        return (
            ProducerStatus.LEDGER_UNAVAILABLE,
            "EIE could not read the evidence it carried; retry",
        )
    if carried is None or carried.evidence_version is None:
        return None
    logger.info(
        "relationship_assert_refused_locally",
        tenant_id=tenant_id,
        evidence_ref=evidence_ref,
        status=ProducerStatus.EVIDENCE_VERSION_REQUIRED.value,
    )
    return (
        ProducerStatus.EVIDENCE_VERSION_REQUIRED,
        f"EIE recorded evidence_version {carried.evidence_version} for this evidence; "
        "an assert of it must carry evidence_version",
    )


def _local_withdrawal_refusal(
    carried: CarriedEvidence | None,
    *,
    provider: str,
    source_node: str,
    evidence_version: int,
) -> tuple[ProducerStatus, str] | None:
    """Why EIE refuses this withdrawal without sending it, else None (CTO ruling Q3/Q4)."""
    if carried is None:
        return (
            ProducerStatus.WITHDRAWAL_EVIDENCE_NOT_FOUND,
            "EIE has no record of carrying this evidence",
        )
    if carried.provider != provider or carried.source_node != source_node:
        return (
            ProducerStatus.WITHDRAWAL_NOT_OWNER,
            "this evidence was carried for another provider or source",
        )
    if carried.evidence_version is None:
        return (
            ProducerStatus.EVIDENCE_VERSION_NOT_RECORDED,
            "EIE recorded no evidence_version for this evidence; a withdrawal cannot "
            "be ordered against it",
        )
    if evidence_version == carried.evidence_version:
        return (
            ProducerStatus.WITHDRAWAL_NOT_NEWER,
            f"evidence_version {evidence_version} is the recorded version",
        )
    if evidence_version < carried.evidence_version:
        return (
            ProducerStatus.STALE_EVIDENCE_VERSION,
            f"evidence_version {evidence_version} is below the recorded {carried.evidence_version}",
        )
    return None


def withdrawal_input_defects(fact: ObservedAssociationFact, reason: Any) -> list[str]:
    defects = association_key_defects(
        fact.from_object_type, fact.to_object_type, fact.category, fact.type_id
    )
    defects.extend(record_id_defects(fact.from_record_id, fact.to_record_id))
    version = fact.evidence_version
    if not is_evidence_version(version):
        defects.append("a withdrawal requires evidence_version, an integer in [0, 2**63 - 1]")
    if not is_withdraw_reason(reason):
        defects.append(f"reason must be one of {sorted(relwire.WITHDRAW_REASONS)}")
    return defects


async def withdraw_resolved_association(
    *,
    tenant_id: str,
    contract: ObservedRelationshipContract,
    fact: ObservedAssociationFact,
    reason: str,
    source_ref: str,
    router: PacketRouter,
    correlation_id: str | None,
    carrier: CarrierRecord,
) -> ObservedRelationshipResult:
    """Withdraw one association EIE carried, after the ledger's local checks.

    Sends nothing unless the ledger shows this provider and source carried the
    evidence at a lower recorded version. CEG's answer is recorded whatever it
    is; only ``withdrawn`` answers ``WITHDRAWN``.
    """
    evidence_ref = observed_evidence_ref(tenant_id, contract, fact)
    version = fact.evidence_version
    if version is None:  # withdrawal_input_defects ran first; kept for the type checker
        return resolved_result(
            contract, ProducerStatus.INVALID_INPUT, "evidence_version missing", evidence_ref
        )
    try:
        carried = await carrier.ledger.get(tenant_id, contract.sync.relation_type, evidence_ref)
    except Exception as exc:  # any store failure: nothing is sent
        logger.error(
            "relationship_evidence_read_failed",
            tenant_id=tenant_id,
            evidence_ref=evidence_ref,
            error=str(exc),
        )
        return resolved_result(
            contract,
            ProducerStatus.LEDGER_UNAVAILABLE,
            "EIE could not read the evidence it carried; retry",
            evidence_ref,
            source_ref,
        )
    refusal = _local_withdrawal_refusal(
        carried, provider=fact.provider, source_node=carrier.source_node, evidence_version=version
    )
    if refusal is not None:
        logger.info(
            "relationship_withdrawal_refused_locally",
            tenant_id=tenant_id,
            evidence_ref=evidence_ref,
            status=refusal[0].value,
        )
        return resolved_result(contract, refusal[0], refusal[1], evidence_ref, source_ref)

    withdrawal = RelationshipAssertion(
        subject_label=contract.sync.from_label,
        subject_id=f"{contract.subject_ref_namespace}:{fact.from_record_id}",
        relation_type=contract.sync.relation_type,
        object_label=contract.sync.to_label,
        object_id=f"{contract.object_ref_namespace}:{fact.to_record_id}",
        evidence_ref=evidence_ref,
        source_ref=source_ref,
        confidence=OBSERVED_MEMBERSHIP_CONFIDENCE,
        assertion_status="observed",
        polarity="positive",
        evidence_version=version,
        op=relwire.OP_WITHDRAW,
        withdraw_reason=reason,
    )
    sync = await router.notify_relationship_sync(tenant_id, withdrawal, correlation_id)
    if sync.outcome is RelationshipSyncOutcome.TRANSPORT_UNAVAILABLE:
        return resolved_result(
            contract,
            ProducerStatus.TRANSPORT_UNAVAILABLE,
            f"Gate could not carry the withdrawal after retries: {sync.detail}",
            evidence_ref,
            source_ref,
        )
    status = WITHDRAWAL_STATUS_BY_ACK.get(sync.row_outcome or "")
    if sync.outcome is not RelationshipSyncOutcome.ACKNOWLEDGED or status is None:
        return resolved_result(
            contract,
            ProducerStatus.NOT_ACKNOWLEDGED,
            f"CEG did not answer the withdrawal: {sync.detail}",
            evidence_ref,
            source_ref,
        )
    try:
        await carrier.ledger.record_withdrawal_answer(
            tenant_id, contract.sync.relation_type, evidence_ref, version, sync.row_outcome or ""
        )
    except Exception as exc:  # CEG's answer stands; the ledger lags and is logged
        logger.error(
            "relationship_withdrawal_record_failed",
            tenant_id=tenant_id,
            evidence_ref=evidence_ref,
            outcome=sync.row_outcome,
            error=str(exc),
        )
    return resolved_result(contract, status, sync.detail, evidence_ref, source_ref, sync.ack)


async def withdraw_observed_association(
    *,
    tenant_id: str,
    fact: ObservedAssociationFact,
    reason: str,
    source_ref: str,
    router: PacketRouter,
    correlation_id: str | None,
    carrier: CarrierRecord,
) -> ObservedRelationshipResult:
    """Check, resolve and withdraw one association. Never raises for a refusal."""
    defects = withdrawal_input_defects(fact, reason)
    defects.extend(tenant_defects(tenant_id))
    if not isinstance(fact.provider, str) or not fact.provider.strip():
        defects.append("provider missing")
    if defects:
        return ObservedRelationshipResult(ProducerStatus.INVALID_INPUT, "; ".join(defects))
    resolved = resolve_observed_contract(
        tenant_id=tenant_id,
        provider=fact.provider,
        from_object_type=fact.from_object_type,
        to_object_type=fact.to_object_type,
        association_category=fact.category,
        association_type_id=fact.type_id,
        router=router,
    )
    if isinstance(resolved, ObservedRelationshipResult):
        return resolved
    return await withdraw_resolved_association(
        tenant_id=tenant_id,
        contract=resolved,
        fact=fact,
        reason=reason,
        source_ref=source_ref,
        router=router,
        correlation_id=correlation_id,
        carrier=carrier,
    )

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
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import structlog

from app.engines.observed_association_contract import (
    MAPPING_VERIFIED_BY_CEG,
    ObservedRelationshipContract,
)
from app.engines.packet_router import (
    CEG_OBSERVED_ASSOCIATION_REJECTED,
    PacketRouter,
    RelationshipAssertion,
    RelationshipSyncOutcome,
    relationship_assertion_defects,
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
) -> ObservedRelationshipResult:
    """Build the assertion for a resolved mapping, propose it, and type the answer."""
    evidence_ref = observed_evidence_ref(tenant_id, contract, fact)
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
        # D-9: CEG refuses a row whose association its own observedfrom does not
        # declare, so its acknowledgment of a row carrying one is a cross-check.
        return resolved_result(
            contract,
            ProducerStatus.SYNCED,
            "acknowledged by CEG",
            evidence_ref,
            source_ref,
            sync.ack,
            mapping_verification=(
                MAPPING_VERIFIED_BY_CEG if assertion.observed_association is not None else None
            ),
        )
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


async def assert_observed_association(
    *,
    tenant_id: str,
    fact: ObservedAssociationFact,
    source_ref: str,
    router: PacketRouter,
    correlation_id: str | None,
    send_observed_association: bool,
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
    )

"""
Observed CRM association -> graph relationship evidence (QM.POC0.EIE.OBSERVED_RELATIONSHIP_PRODUCER.003).

One explicit, operator-invoked producer: it reads ONE association that
HubSpot actually reports between two records, turns it into a
``RelationshipAssertion`` and proposes it through the existing
``PacketRouter.notify_relationship_sync`` (Gate ``sync`` -> CEG). It is not
wired into enrichment, schedules nothing and writes nothing to the CRM.

Tenant-declared mapping (QM.POC0.TENANT_ASSOCIATION_MAPPING.004). The operator
names only WHICH provider association to read (``ObservedAssociationKey``:
object-type pair, association category and typeId) and the two record ids. The
tenant's spec decides what that association means: the one relationship
endpoint whose ``observedfrom`` declares it gives the relation type, direction
and endpoint labels, and the node endpoints' ``refnamespace`` turn each record
id into the node's graph ref. The producer holds no relationship vocabulary and
the caller cannot supply one. The mapping is resolved BEFORE the provider is
read: an undeclared, ambiguous, malformed or reversed mapping costs no HubSpot
call and sends nothing.

Mirror, not approval. EIE resolves the mapping from its lockstep mirror of the
tenant spec, and every result after resolution carries ``mapping_verification``
and the mirror's ``mapping_fingerprint``; ``mirror_drift`` compares the mirror
with CEG's spec. CEG cross-checks an observed row against its own copy only
when the row carries the association (D-9, Cognitive.Engine.Graphs#422;
``Settings.observed_association_send_enabled``, default off). So a ``SYNCED``
result whose row carried it is ``MAPPING_VERIFIED_BY_CEG``; every other result
is ``MAPPING_UNVERIFIED_MIRROR``.

What "observed" means here. The association exists in the authenticated
source at read time: ``assertion_status="observed"``, ``polarity="positive"``
and ``confidence=1.0`` state certainty of that membership only. They are not
purchase intent or commercial relevance; relevance is CEG's tenant-approved
``evidencerelevance``. HubSpot reports no revision for an association, so
``source_revision`` is None.

Endpoint identity. The producer cannot read the graph; CEG refuses a row whose
endpoints do not already exist under the tenant with exactly those graph refs,
and that refusal is reported as ``NOT_ACKNOWLEDGED``. No node is created here.

Every outcome is a typed ``ObservedRelationshipResult``; only ``SYNCED`` means
CEG acknowledged the edge. The router's typed answer decides the rest on
transport signals only (GAR A5): Gate unreachable, timed out or 5xx after the
retries are spent is ``TRANSPORT_UNAVAILABLE`` (the same invocation may be
repeated; it reuses the evidence ref and Gate key); a worker ``failure``
packet, a Gate 4xx or an unconfirming answer is ``NOT_ACKNOWLEDGED``.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

import structlog

from app.engines.observed_association_contract import ObservedRelationshipContract
from app.engines.packet_router import PacketRouter

from .hubspot_client import (
    HubSpotAssociation,
    HubSpotAssociationReadError,
    HubSpotClient,
    is_canonical_record_id,
    native_object_type,
)

# The provider-neutral half lives in observed_association_core; these names are
# re-exported so every existing import of them from this module keeps working.
from .observed_association_core import (
    OBSERVED_MEMBERSHIP_CONFIDENCE,
    ObservedAssociationFact,
    ObservedRelationshipResult,
    ProducerStatus,
    assert_resolved_association,
    association_key_defects,
    resolved_result,
    tenant_defects,
)
from .observed_association_core import observed_evidence_ref as _core_evidence_ref
from .observed_association_core import resolve_observed_contract as _resolve

__all__ = [
    "OBSERVED_MEMBERSHIP_CONFIDENCE",
    "PROVIDER",
    "ObservedAssociationKey",
    "ObservedRelationshipResult",
    "ProducerStatus",
    "observed_evidence_ref",
    "observed_source_ref",
    "produce_observed_relationship",
]

logger = structlog.get_logger("observed_relationship_producer")

PROVIDER = "hubspot"


@dataclass(frozen=True, slots=True)
class ObservedAssociationKey:
    """The provider association the operator asks about. It names no tenant edge.

    ``from_object_type`` records are read; ``to_object_type`` records are their
    associated targets. Object types may be provider-native names or EIE aliases
    (``company``); the tenant spec declares the provider-native form.
    """

    from_object_type: str
    to_object_type: str
    association_category: str
    association_type_id: int


def _fact(association: HubSpotAssociation) -> ObservedAssociationFact:
    return ObservedAssociationFact(
        provider=PROVIDER,
        from_object_type=association.from_object_type,
        from_record_id=association.from_record_id,
        to_object_type=association.to_object_type,
        to_record_id=association.to_record_id,
        category=association.category,
        type_id=association.type_id,
    )


def observed_evidence_ref(
    tenant_id: str, contract: ObservedRelationshipContract, association: HubSpotAssociation
) -> str:
    """Deterministic identity of one observed association for one tenant.

    Hashes tenant, provider, the ordered (from, to) object types and record ids,
    the association category/typeId and the endpoint ref namespaces. No
    timestamp, randomness or label: the same association always yields the
    same ref; a different direction, type or endpoint identity a different one.
    """
    return _core_evidence_ref(tenant_id, contract, _fact(association))


def observed_source_ref(association: HubSpotAssociation) -> str:
    """The provider association the evidence was read from (record ids only, no PII)."""
    return (
        f"{PROVIDER}:crm/associations/"
        f"{association.from_object_type}/{association.from_record_id}->"
        f"{association.to_object_type}/{association.to_record_id}"
        f"#{association.category}:{association.type_id}"
    )


def _matching_association(
    associations: list[HubSpotAssociation],
    contract: ObservedRelationshipContract,
    to_record_id: str,
) -> HubSpotAssociation | None:
    for association in associations:
        if (
            association.to_record_id == to_record_id
            and association.category == contract.association_category
            and association.type_id == contract.association_type_id
        ):
            return association
    return None


async def produce_observed_relationship(
    *,
    tenant_id: str,
    key: ObservedAssociationKey,
    from_record_id: str,
    to_record_id: str,
    hubspot: HubSpotClient,
    router: PacketRouter,
    correlation_id: str | None = None,
    send_observed_association: bool | None = None,
) -> ObservedRelationshipResult:
    """Read one observed association and propose it as graph evidence. Never raises for a refusal.

    ``send_observed_association`` (default: ``Settings.observed_association_send_enabled``)
    sends the association on the row so CEG cross-checks it against its own spec (D-9).
    """
    if send_observed_association is None:
        from app.core.config import get_settings

        send_observed_association = get_settings().observed_association_send_enabled
    defects = association_key_defects(
        key.from_object_type,
        key.to_object_type,
        key.association_category,
        key.association_type_id,
    )
    for name, value in (("from_record_id", from_record_id), ("to_record_id", to_record_id)):
        if not is_canonical_record_id(value):
            defects.append(f"{name} must be a canonical numeric HubSpot record id")
    defects.extend(tenant_defects(tenant_id))
    if defects:
        return ObservedRelationshipResult(ProducerStatus.INVALID_INPUT, "; ".join(defects))

    from_type = native_object_type(key.from_object_type)
    to_type = native_object_type(key.to_object_type)
    # Resolve-before-read: an undeclared mapping costs no HubSpot call.
    resolved = _resolve(
        tenant_id=tenant_id,
        provider=PROVIDER,
        from_object_type=from_type,
        to_object_type=to_type,
        association_category=key.association_category,
        association_type_id=key.association_type_id,
        router=router,
    )
    if isinstance(resolved, ObservedRelationshipResult):
        return resolved
    contract = resolved

    try:
        associations = await asyncio.to_thread(
            hubspot.read_associations, from_type, from_record_id, to_type
        )
    except HubSpotAssociationReadError as exc:
        logger.warning(
            "observed_relationship_provider_unavailable",
            tenant_id=tenant_id,
            status_code=exc.status_code,
            reason=exc.reason,
        )
        return resolved_result(contract, ProducerStatus.PROVIDER_UNAVAILABLE, exc.reason)

    association = _matching_association(associations, contract, to_record_id)
    if association is None:
        return resolved_result(
            contract,
            ProducerStatus.SOURCE_NOT_AVAILABLE,
            f"HubSpot reports no {contract.association_category}:{contract.association_type_id} "
            f"association from {from_type}/{from_record_id} to {to_type}/{to_record_id}",
        )

    return await assert_resolved_association(
        tenant_id=tenant_id,
        contract=contract,
        fact=_fact(association),
        source_ref=observed_source_ref(association),
        router=router,
        correlation_id=correlation_id,
        send_observed_association=send_observed_association,
    )

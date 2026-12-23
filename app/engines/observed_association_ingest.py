"""
--- L9_META ---
l9_schema: 1
origin: engine-specific
engine: enrichment
layer: [engines]
tags: [observed-association-ingest, handlers]
owner: engine-team
status: active
--- /L9_META ---

SDK handler for the Gate action ``observed-association-ingest``
(docs/contracts/observed-association-ingest.md).

A CRM pushes one observed association through Gate; this handler binds the
claimed provider to the Gate-attested caller, translates the request
structurally and hands the fact to the provider-neutral core, which resolves
the tenant-declared mapping and proposes the relationship through the one
``PacketRouter.notify_relationship_sync`` (Gate ``sync`` -> CEG). It adds no
client, no relationship vocabulary and no egress of its own.

Order, each step refusing before the next runs:

1. ``DISABLED`` unless ``l9_observed_association_ingest_enabled`` and
   ``observed_association_send_enabled`` are both on.
2. ``INVALID_INPUT`` when ``provider`` cannot be read as a string.
3. ``PROVIDER_NOT_BOUND`` unless ``packet.provenance.original_source_node`` is
   one of the nodes ``observed_association_ingest_sources`` lists for that
   provider (empty by default: no provider is bound).
4. ``INVALID_INPUT`` when the adapter refuses the request shape.
5. The core: ``CONTRACT_NOT_DECLARED`` before any send, else the router's typed
   answer. The tenant is the packet's (the ``tenant`` argument), never the
   payload's.

Withdrawal (lane N21, N21 contract v1 acceptance), only with ``l9_relationship_withdrawal_enabled``
on: a request may carry ``op: withdraw``, ``evidence_version`` and ``reason``.
An acknowledged assert is recorded in the relationship evidence ledger; a
withdrawal is sent only for evidence that ledger shows this provider and
attested source carried, above the recorded version. With the flag off those
keys are refused as unknown, nothing is recorded, and the answers are
byte-identical to before.

Every answer is the result contract ``l9.observed_association_ingest.result/v1``;
refusals are answers, not failure packets, so the caller can act on ``outcome``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import structlog

from ..core.config import get_settings
from .observed_association_contract import MAPPING_UNVERIFIED_MIRROR, MAPPING_VERIFIED_BY_CEG

if TYPE_CHECKING:
    from ..services.crm.observed_association_core import ObservedRelationshipResult
    from ..services.relationship_evidence_ledger import RelationshipEvidenceLedger
    from .packet_router import PacketRouter

logger = structlog.get_logger("observed_association_ingest")

ACTION = "observed-association-ingest"
RESULT_CONTRACT = "l9.observed_association_ingest.result/v1"

# Result statuses: DISABLED and PROVIDER_NOT_BOUND are the two ingress refusals
# this action adds; the rest are the core's ProducerStatus values.
DISABLED = "DISABLED"
PROVIDER_NOT_BOUND = "PROVIDER_NOT_BOUND"
INVALID_INPUT = "INVALID_INPUT"
CONTRACT_NOT_DECLARED = "CONTRACT_NOT_DECLARED"
MAPPING_REJECTED_BY_CEG = "MAPPING_REJECTED_BY_CEG"
TRANSPORT_UNAVAILABLE = "TRANSPORT_UNAVAILABLE"
NOT_ACKNOWLEDGED = "NOT_ACKNOWLEDGED"
SYNCED = "SYNCED"
# Lane N21: withdrawal answers. WITHDRAWN is the only success.
WITHDRAWN = "WITHDRAWN"
REINSTATED = "REINSTATED"
VERSION_ADVANCED = "VERSION_ADVANCED"
LEDGER_UNAVAILABLE = "LEDGER_UNAVAILABLE"
_WITHDRAWAL_REFUSALS = (
    "WITHDRAWAL_NOT_NEWER",
    "STALE_EVIDENCE_VERSION",
    "WITHDRAWAL_EVIDENCE_NOT_FOUND",
    "WITHDRAWAL_NOT_OWNER",
    "WITHDRAWAL_ROW_INVALID",
    "ASSERTION_NOT_NEWER",
    "EVIDENCE_VERSION_NOT_RECORDED",
    "EVIDENCE_VERSION_REQUIRED",
)

SYNCED_OUTCOME = "synced"
REFUSED_OUTCOME = "refused"
RETRYABLE_OUTCOME = "retryable"

_OUTCOME_BY_STATUS: dict[str, str] = {
    DISABLED: REFUSED_OUTCOME,
    PROVIDER_NOT_BOUND: REFUSED_OUTCOME,
    INVALID_INPUT: REFUSED_OUTCOME,
    CONTRACT_NOT_DECLARED: REFUSED_OUTCOME,
    MAPPING_REJECTED_BY_CEG: REFUSED_OUTCOME,
    TRANSPORT_UNAVAILABLE: RETRYABLE_OUTCOME,
    NOT_ACKNOWLEDGED: RETRYABLE_OUTCOME,
    LEDGER_UNAVAILABLE: RETRYABLE_OUTCOME,
    WITHDRAWN: SYNCED_OUTCOME,
    REINSTATED: SYNCED_OUTCOME,
    VERSION_ADVANCED: SYNCED_OUTCOME,
    **dict.fromkeys(_WITHDRAWAL_REFUSALS, REFUSED_OUTCOME),
}

# The result contract names the verification by its symbol, not its log value.
_VERIFICATION_TOKENS: dict[str, str] = {
    MAPPING_VERIFIED_BY_CEG: "MAPPING_VERIFIED_BY_CEG",
    MAPPING_UNVERIFIED_MIRROR: "MAPPING_UNVERIFIED_MIRROR",
}


class ObservedAssociationIngestRefusedError(ValueError):
    """One request refused before the core runs. ``code`` is the result ``status``."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def _router() -> PacketRouter:
    """The process's one PacketRouter; tests replace this function."""
    from .packet_router import get_router

    return get_router(get_settings())


def _ledger() -> RelationshipEvidenceLedger:
    """The process's relationship evidence ledger; tests replace this function."""
    from ..services.relationship_evidence_ledger import PgRelationshipEvidenceLedger

    return PgRelationshipEvidenceLedger()


def _result(
    status: str,
    detail: str,
    *,
    evidence_ref: str | None = None,
    source_ref: str | None = None,
    mapping_verification: str | None = None,
    created: bool = False,
    replayed: bool = False,
    outcome: str | None = None,
) -> dict[str, Any]:
    return {
        "contract": RESULT_CONTRACT,
        "outcome": outcome or _OUTCOME_BY_STATUS.get(status, REFUSED_OUTCOME),
        "status": status,
        "evidence_ref": evidence_ref,
        "source_ref": source_ref,
        "mapping_verification": mapping_verification,
        "created": created,
        "replayed": replayed,
        "detail": detail,
    }


def _count(ack: dict[str, Any] | None, name: str) -> int:
    value = (ack or {}).get(name)
    if isinstance(value, bool) or not isinstance(value, int):
        return -1
    return value


def _from_core(core: ObservedRelationshipResult, source_ref: str) -> dict[str, Any]:
    verification = _VERIFICATION_TOKENS.get(core.mapping_verification or "")
    common: dict[str, Any] = {
        "evidence_ref": core.evidence_ref,
        "source_ref": core.source_ref or source_ref,
        "mapping_verification": verification,
    }
    if core.status.value in (WITHDRAWN, REINSTATED, VERSION_ADVANCED):
        return _result(core.status.value, "", outcome=SYNCED_OUTCOME, **common)
    if core.status.value != SYNCED:
        return _result(core.status.value, core.detail, **common)
    created = _count(core.ceg_ack, "created_count") == 1
    replayed = _count(core.ceg_ack, "replayed_count") == 1
    if verification == "MAPPING_VERIFIED_BY_CEG" and created != replayed:
        return _result(
            SYNCED,
            "",
            created=created,
            replayed=replayed,
            outcome=SYNCED_OUTCOME,
            **common,
        )
    # Never reported as delivered without CEG's cross-check of exactly one row.
    return _result(
        NOT_ACKNOWLEDGED,
        "CEG's acknowledgment did not confirm exactly one cross-checked row",
        **common,
    )


def _require_enabled() -> None:
    settings = get_settings()
    if not settings.l9_observed_association_ingest_enabled:
        raise ObservedAssociationIngestRefusedError(
            DISABLED, "observed-association ingest is disabled on this node"
        )
    if not settings.observed_association_send_enabled:
        raise ObservedAssociationIngestRefusedError(
            DISABLED,
            "observed-association ingest needs observed_association_send_enabled "
            "(CEG must cross-check every row)",
        )


def _claimed_provider(payload: Any) -> str:
    provider = payload.get("provider") if isinstance(payload, dict) else None
    if not isinstance(provider, str) or not provider:
        raise ObservedAssociationIngestRefusedError(
            INVALID_INPUT, "request.provider missing or not a string"
        )
    return provider


def _require_bound(provider: str, packet: Any) -> str:
    provenance = getattr(packet, "provenance", None) if packet is not None else None
    attested = getattr(provenance, "original_source_node", None)
    allowed = get_settings().observed_association_ingest_sources.get(provider, [])
    if not isinstance(attested, str) or attested not in allowed:
        logger.warning(
            "observed_association_ingest_provider_not_bound",
            provider=provider,
            attested_source=attested,
        )
        raise ObservedAssociationIngestRefusedError(
            PROVIDER_NOT_BOUND,
            f"provider {provider!r} is not bound to the attested caller {attested!r}",
        )
    return attested


def _correlation_id(packet: Any) -> str | None:
    """The caller's correlation id: the packet id is new on every hop and joins nothing."""
    value = getattr(getattr(packet, "header", None), "correlation_id", None)
    return str(value) if value else None


async def handle_observed_association_ingest(
    tenant: str,
    payload: dict[str, Any],
    packet: Any = None,
) -> dict[str, Any]:
    """Ingest one observed association pushed through Gate. Never raises for a refusal."""
    # Lazy: loading the node must not load the CRM package (it holds the
    # disabled writeback clients); only a call to this action does.
    from ..services.crm.observed_association_core import (
        CarrierRecord,
        assert_observed_association,
        withdraw_observed_association,
    )
    from ..services.crm.odoo_ingress import OdooIngressRefusedError, translate_request
    from .relationship_withdrawal_wire import OP_WITHDRAW

    correlation_id = _correlation_id(packet)
    withdrawal_enabled = get_settings().l9_relationship_withdrawal_enabled
    try:
        _require_enabled()
        provider = _claimed_provider(payload)
        attested = _require_bound(provider, packet)
        try:
            request = translate_request(payload, withdrawal_enabled=withdrawal_enabled)
        except OdooIngressRefusedError as exc:
            raise ObservedAssociationIngestRefusedError(exc.code, exc.detail) from exc
    except ObservedAssociationIngestRefusedError as refused:
        logger.info(
            "observed_association_ingest_refused",
            tenant=tenant,
            status=refused.code,
            correlation_id=correlation_id,
        )
        return _result(refused.code, refused.detail)

    carrier = CarrierRecord(_ledger(), attested) if withdrawal_enabled else None
    if carrier is not None and request.op == OP_WITHDRAW:
        core = await withdraw_observed_association(
            tenant_id=tenant,
            fact=request.fact,
            reason=request.reason or "",
            source_ref=request.source_ref,
            router=_router(),
            correlation_id=correlation_id,
            carrier=carrier,
        )
    else:
        core = await assert_observed_association(
            tenant_id=tenant,
            fact=request.fact,
            source_ref=request.source_ref,
            router=_router(),
            correlation_id=correlation_id,
            send_observed_association=True,
            carrier=carrier,
        )
    source_ref = request.source_ref
    answer = _from_core(core, source_ref)
    logger.info(
        "observed_association_ingest_answered",
        tenant=tenant,
        outcome=answer["outcome"],
        status=answer["status"],
        correlation_id=correlation_id,
    )
    return answer

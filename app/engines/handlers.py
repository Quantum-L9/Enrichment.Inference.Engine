"""
app/engines/handlers.py
Chassis Handlers — register_handler("enrich", ...) bridge.

Handler signature (L9 contract):
    async def handle_<action>(tenant: str, payload: dict) -> dict

handle_converge serves the canonical converge contract: an EnrichRequest in,
an EnrichResponse out, with no translation. That is what the live Odoo producer
emits (IB-Odoo_19 build_converge_request) and what its mapper reads. The
pre-canonical `entity_snapshot` / top-level `entity_id` dialect is retired: such
a payload is not a valid EnrichRequest and fails closed as an invalid request.

Integration fixes applied (PR#21/PR#22 merge pass):
    GAP-5: ResultStore.persist_enrich_response called after handle_enrich and handle_converge
    GAP-6: packet_router.notify_graph_sync called after handle_enrich and handle_converge
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine, Mapping
from typing import TYPE_CHECKING, Any

import aiofiles
import structlog
import yaml
from opentelemetry import metrics

if TYPE_CHECKING:
    from ..services.pg_store import ExtensionHistory
    from .packet_router import GraphSyncContract

from ..core.config import get_settings
from ..engines.converge_contract import (
    COMPLETED_STATE,
    degraded_response,
    graph_only_admitted,
    graph_only_fields,
    mark_deadline_degraded,
    restrict_fields_to_schema,
)
from ..engines.converge_request_v2 import (
    ConvergeRequestRefusedError,
    ResolvedConvergeRequest,
    attach_resolution,
    resolution_echo,
    resolve_converge_request_v2,
)
from ..engines.convergence.convergence_config import ConvergenceConfig
from ..engines.convergence.field_evidence import RESPONSE_CONTRACT_V2
from ..engines.convergence_controller import deadline_response_v2, run_convergence_loop
from ..engines.domain_yaml_reader import (
    DomainEnrichmentConfig,
    DomainPublicationError,
    DomainYamlReader,
    default_node_label,
    enrichment_hints_for,
    resolve_cartridge_id,
)
from ..engines.enrichment_orchestrator import (
    REQUEST_DEADLINE_EXHAUSTED,
    enrich_batch,
    enrich_entity,
)
from ..engines.native_yaml import parse_native_yaml
from ..engines.schema_discovery import SchemaDiscoveryEngine
from ..models.schemas import (
    ENTITY_IDENTITY_ORDER,
    BatchEnrichRequest,
    EnrichRequest,
    EnrichResponse,
    mark_failed_answer,
    resolve_converge_identity,
    resolve_entity_identity,
)
from ..services.idempotency import (
    IdempotencyConflictError,
    IdempotencyStore,
    request_fingerprint,
    tenant_scope,
)
from ..services.kb_resolver import KBResolver
from ..services.request_deadline import (
    CANONICAL_CONVERGE_BUDGET_SECONDS,
    Deadline,
    deadline_scope,
    detached_context,
    effective_budget_seconds,
    packet_timeout_ms,
)
from ..services.side_effect_coordinator import PersistenceRequiredError, SideEffectReport

logger = structlog.get_logger("handlers")

#: ENRICH-GRAPH-SKIP: the reason the `enrich` action's graph leg is not run for
#: a two-writer endpoint (docs/contracts/data/graph_sync_intents.md
#: *Enrich graph leg on a two-writer endpoint*). Only `converge` labels a row.
GRAPH_WRITE_REQUIRES_CONVERGE = "graph_write_requires_converge"

#: EMPTY-CONVERGE: the reason a converge records no graph intent: its final
#: field set carries no value (graph_sync_intents.md *Empty field set*).
NO_FIELDS_TO_WRITE = "no_fields_to_write"

#: ENRICH-GRAPH-SKIP and EMPTY-CONVERGE: graph writes not attempted, per tenant
#: and reason (no-op without a meter provider).
_GRAPH_WRITE_SKIPPED = metrics.get_meter("eie.graph_sync").create_counter(
    "eie_graph_write_skipped_total",
    unit="1",
    description="Graph writes not attempted, per tenant and reason",
)

# One operation budget for converge: Odoo waits 30 s on the Gate hop.
DEFAULT_CONVERGE_TIMEOUT_SECONDS = CANONICAL_CONVERGE_BUDGET_SECONDS
_COMPLETED_STATE = COMPLETED_STATE
#: The longest one read or write of the answer store may hold up a converge.
_ANSWER_STORE_SECONDS = 1.0

_kb: KBResolver | None = None
_idem: IdempotencyStore | None = None
_domain_reader: DomainYamlReader | None = None


def init_handlers(
    kb: KBResolver,
    idem: IdempotencyStore | None = None,
    domain_reader: DomainYamlReader | None = None,
) -> None:
    global _kb, _idem, _domain_reader
    _kb = kb
    _idem = idem
    _domain_reader = domain_reader


async def _persist_and_sync(
    tenant: str,
    payload: dict[str, Any],
    response_dict: dict[str, Any],
    object_type: str,
    *,
    graph_sync: bool = True,
    require_persistence: bool = False,
    operation_id: str | None = None,
    defer_graph_sync: bool = False,
    graph_fields: Mapping[str, Any] | None = None,
    graph_origin: str = "enrich",
    field_lineage: Mapping[str, Any] | None = None,
    correlation_id: str | None = None,
) -> SideEffectReport:
    """
    Delegate post-enrich side effects to the single SideEffectCoordinator (TASK-021).

    `operation_id` is the transport packet id (`packet.header.packet_id`, D-7),
    read by the SDK handler from the immutable, signed header. It is never read
    from the payload: a `payload.packet_id` is caller data and cannot name the
    operation (WU-01 / F-001).

    Fire-and-forward by default — failures are logged inside the coordinator.
    With `require_persistence=True` a persist failure raises
    PersistenceRequiredError instead, so a caller about to answer `completed`
    can refuse to. Nothing is recorded for the key in that case, leaving the
    same logical operation retryable.

    `graph_sync=False` keeps the Gate->GRAPH round trip off a latency-bounded
    caller's path. Persistence still happens synchronously; only the awaited
    Graph leg is excluded. Score invalidation is NOT excluded — it is
    fire-and-forget to SCORE and costs the caller nothing, so a bounded path
    still leaves no stale score behind (EIE-004; see
    app/services/side_effect_coordinator.py for the full reasoning).

    `defer_graph_sync=True` keeps the Graph leg off the caller's path WITHOUT
    dropping it: the key is left pending for its graph leg (with `graph_fields`
    pinned), and the caller starts it detached via the returned report's key
    once its answer is decided.

    `correlation_id` is the caller's, read from the packet header like
    `operation_id`; the graph leg sends it on.
    """
    settings = get_settings()
    # SEAM-02: identity resolves top-level entity_id, then entity.id, then
    # entity.entity_id. There is no literal fallback — persisting under a
    # placeholder would collapse every unidentified entity of a tenant into one
    # row, so an unidentified payload is refused here instead.
    entity_id = resolve_entity_identity(payload)
    if entity_id is None:
        msg = f"entity identity required: one of {', '.join(ENTITY_IDENTITY_ORDER)}"
        raise ValueError(msg)
    domain = resolve_cartridge_id(
        tenant, requested=payload.get("domain"), configured_default=settings.default_domain
    )
    from app.services.side_effect_coordinator import get_side_effect_coordinator

    node_label = payload.get("node_label") or object_type
    if graph_fields is None and (graph_sync or defer_graph_sync):
        if _enrich_graph_skip_reason(tenant, entity_id, node_label, settings) is not None:
            # No intent is recorded and nothing is sent; persistence, the event
            # and score invalidation run exactly as before. Until API 3.0.0 the
            # skip is visible in logs and metrics only.
            graph_sync = False
            defer_graph_sync = False
        else:
            graph_fields = _unlabelled_graph_fields(
                tenant, response_dict.get("fields") or {}, node_label, settings
            )
    return await get_side_effect_coordinator().commit_after_enrich(
        tenant=tenant,
        entity_id=entity_id,
        object_type=object_type,
        domain=domain,
        response_dict=response_dict,
        settings=settings,
        packet_id=operation_id,
        idempotency_key=payload.get("idempotency_key"),
        emit_event=True,
        graph_sync=graph_sync,
        require_persistence=require_persistence,
        node_label=node_label,
        defer_graph_sync=defer_graph_sync,
        graph_fields=graph_fields,
        graph_origin=graph_origin,
        correlation_id=correlation_id,
        **({"field_lineage": field_lineage} if field_lineage is not None else {}),
    )


def _enrich_graph_skip_reason(
    tenant: str, entity_id: str, node_label: str, settings: Any
) -> str | None:
    """Why the unlabelled (``enrich``) graph leg must not run, or None to run it.

    A two-writer endpoint (its row declares ``line_provenance``) takes a row only
    from a writer that names itself; only ``converge`` labels one
    (``converge_graph_fields``). The unlabelled field set carries no
    ``line_provenance`` (``_unlabelled_graph_fields``), so CEG would refuse the
    row (``line_provenance_absent``) and the intent would settle terminal. The
    leg is not attempted instead: ``GRAPH_WRITE_REQUIRES_CONVERGE``.

    An unresolved contract (the router raises or returns None) is Unknown, not
    two-writer: the leg runs as before. Under a two-writer CEG that row is
    refused terminal and logged, never silently lost.
    """
    from app.engines.packet_router import get_router
    from app.engines.sync_field_set import declares_line_provenance

    try:
        contract = get_router(settings).graph_sync_contract(tenant, node_label=node_label)
    except Exception as exc:  # noqa: BLE001 — unresolved: the leg runs as before
        logger.warning(
            "graph_write_skip_check_unresolved", tenant=tenant, entity_id=entity_id, error=str(exc)
        )
        return None
    if contract is None or not declares_line_provenance(contract.row_schema):
        return None
    _GRAPH_WRITE_SKIPPED.add(1, {"tenant": tenant, "reason": GRAPH_WRITE_REQUIRES_CONVERGE})
    logger.info(
        GRAPH_WRITE_REQUIRES_CONVERGE,
        tenant=tenant,
        entity_id=entity_id,
        node_label=node_label,
        entity_type=contract.entity_type,
        fix="this endpoint declares line_provenance (two writers): its graph rows are "
        "written by the converge action, which labels them; the enrich result is persisted",
    )
    return GRAPH_WRITE_REQUIRES_CONVERGE


def _unlabelled_graph_fields(
    tenant: str, fields: Mapping[str, Any], node_label: str, settings: Any
) -> dict[str, Any]:
    """The graph leg's field set for a result no labeller saw: no EIE companion.

    Only ``converge_graph_fields`` labels a field set. A caller passing no
    ``graph_fields`` (the ``enrich`` action) syncs the provider's raw
    ``fields``, where a value named ``X_provenance`` or ``X_confidence`` would
    reach CEG as EIE's own label: ``X_provenance: enriched`` beside an
    undeclared X even reads as the labeller's extension mark
    (``packet_router.extension_keys``). The labeller is the only source of
    both (lane L10-b; M-L10C-SCOPE), so each is dropped here, with
    ``line_provenance``, by :func:`_without_companion_values` against the
    contract the router resolves for the same tenant and label. Every other
    value is unchanged; with no labeller its row carries no provenance.
    """
    from app.engines.packet_router import get_router

    try:
        contract = get_router(settings).graph_sync_contract(tenant, node_label=node_label)
    except Exception as exc:  # noqa: BLE001 — unresolved: only present names are bases
        logger.warning("graph_sync_contract_unresolved_for_marks", tenant=tenant, error=str(exc))
        contract = None
    declared = (contract.row_schema or {}) if contract is not None else {}
    return _without_companion_values(fields, bases=frozenset(fields) | frozenset(declared))


def admitted_fields(result: Mapping[str, Any]) -> dict[str, Any]:
    """The fields a converge result admits — the only ones that may reach CEG.

    A v2 body (docs/contracts/converge/response.v2.md) names admission per
    field: exactly the `field_evidence` entries with `admitted: true`, with
    their values. A v1 body admits its `fields`, already cut to the request's
    schema (`restrict_fields_to_schema`). Observed, unknown, conflicting or
    otherwise unadmitted entries are never returned.

    A `None` value is never returned either. CEG writes `SET n += row.node`
    and keeps a declared key even when null, so a key sent as null DELETES
    that property on the graph node, while an omitted key leaves it untouched.
    A converge that has no value for a field has learned nothing about it and
    must not clear what the graph holds. This is the converge sync path's own
    rule: `project_graph_sync_row` still sends a `None` as a clear for its
    other callers.
    """
    evidence = result.get("field_evidence")
    if isinstance(evidence, Mapping):
        fields = {
            name: entry["value"]
            for name, entry in evidence.items()
            if isinstance(entry, Mapping)
            and entry.get("admitted") is True
            and entry.get("value") is not None
        }
    else:
        fields = {
            name: value for name, value in (result.get("fields") or {}).items() if value is not None
        }
    return fields


def observed_values(
    request_entity: Mapping[str, Any] | None, result: Mapping[str, Any]
) -> tuple[dict[str, Any], frozenset[str]]:
    """The consumer's observed values and the fields whose observations conflict.

    The request entity's non-null values, overridden by a v2 response's
    ``observed`` evidence (request entity or observation). A field whose v2
    evidence is ``conflicting`` is returned in the second element: no observed
    value is sent for it (G2).
    """
    observed = {name: value for name, value in (request_entity or {}).items() if value is not None}
    conflicting: set[str] = set()
    evidence = result.get("field_evidence")
    if isinstance(evidence, Mapping):
        for name, entry in evidence.items():
            if not isinstance(entry, Mapping):
                continue
            if entry.get("state") == "observed" and entry.get("value") is not None:
                observed[name] = entry["value"]
            elif entry.get("state") == "conflicting":
                conflicting.add(name)
                observed.pop(name, None)
    return observed, frozenset(conflicting)


def _pii_fields(domain_spec: Mapping[str, Any] | None) -> frozenset[str] | None:
    """The fields the cartridge declares PII-class (``compliance.pii.fields``), or None.

    None means EIE cannot tell: joint conflict carrier v1 then sends a field's
    state alone, never its candidates (lane N20, Q2).
    """
    compliance = (domain_spec or {}).get("compliance")
    pii = compliance.get("pii") if isinstance(compliance, Mapping) else None
    declared = pii.get("fields") if isinstance(pii, Mapping) else None
    if not isinstance(declared, list):
        return None
    return frozenset(str(name) for name in declared)


def field_states(
    result: Mapping[str, Any], domain_spec: Mapping[str, Any] | None
) -> dict[str, Any]:
    """Each field's conflict-carrier state from the converge's ``field_evidence`` (lane N20).

    Only with ``L9_GRAPH_CONFLICT_MARKER_ENABLED``; otherwise empty, so nothing
    downstream changes. ``conflicting`` and ``unknown`` entries yield a state
    (:func:`sync_field_set.evidence_state`); every other entry is known. The
    candidates travel only for a field the cartridge declares non-PII.
    """
    from app.engines import sync_field_set

    if not getattr(get_settings(), "l9_graph_conflict_marker_enabled", False):
        return {}
    evidence = result.get("field_evidence")
    if not isinstance(evidence, Mapping):
        return {}
    pii = _pii_fields(domain_spec)
    states: dict[str, Any] = {}
    for name, entry in evidence.items():
        if not isinstance(entry, Mapping):
            continue
        state = sync_field_set.evidence_state(
            entry, conflict_allowed=pii is not None and name not in pii, field_name=str(name)
        )
        if state is not None:
            states[str(name)] = state
    return states


def graph_origin_fields(result: Mapping[str, Any]) -> frozenset[str]:
    """Fields whose final value was last written by a graph-inference-result seed.

    Read from the per-pass ``inferences`` in pass order: a later enriched or
    inferred write supersedes an earlier graph seed of the same field (G4).
    """
    last: dict[str, str] = {}
    for entry in result.get("inferences") or []:
        if not isinstance(entry, Mapping):
            continue
        for name in entry.get("graph_seeded") or []:
            last[str(name)] = "graph"
        for key in ("enriched", "inferred"):
            for name in entry.get(key) or []:
                last[str(name)] = "run"
    return frozenset(name for name, source in last.items() if source == "graph")


def field_lineage(
    result: Mapping[str, Any],
    seed_keys: Mapping[str, str],
    graph_fields: Mapping[str, Any],
    request_entity: Mapping[str, Any] | None,
) -> dict[str, dict[str, Any]]:
    """What each value the converge row sends was derived from (lane N17, SPEC §4.3).

    For every sent field ``F`` labelled ``F_provenance: enriched`` on an enriched
    writer's row (``line_provenance: enriched``) and derived by a rule, the
    entry is ``{"findings": [...], "provider_evidence": False}``. ``findings``
    holds the keys of the CEG findings whose retraction leaves ``F`` with no
    derivation: the keys every derivation of ``F`` needed. A rule needs all of
    its inputs, so one derivation needs every finding any input needs; a field
    derived more than once, or seeded as well as derived, needs only the keys
    common to all of them. A field with provider evidence (a pass enriched it,
    or the request observed it) has none, and neither has an input with such
    evidence or of unknown origin: an unknown is kept, never withdrawn. Fields
    that no retraction could withdraw are omitted.

    ``seed_keys`` maps each field the converge seeded from a durable graph
    target to that target's finding key
    (:meth:`graph_return_channel.SeedLineage.finding_keys`).
    """
    from app.engines.sync_field_set import ENRICHED, LINE_PROVENANCE, provenance_property

    if graph_fields.get(LINE_PROVENANCE) != ENRICHED:
        return {}
    passes = [e for e in result.get("inferences") or [] if isinstance(e, Mapping)]
    observed, _ = observed_values(request_entity, result)
    evidence = set(observed)
    seeded: set[str] = set()
    derivations: dict[str, list[frozenset[str]]] = {}
    for entry in passes:
        evidence.update(str(n) for n in entry.get("enriched") or [])
        seeded.update(str(n) for n in entry.get("graph_seeded") or [])
        provenance = entry.get("inference_provenance")
        if not isinstance(provenance, Mapping):
            continue
        for name, record in provenance.items():
            inputs = record.get("inputs") if isinstance(record, Mapping) else None
            if isinstance(inputs, Mapping):
                derivations.setdefault(str(name), []).append(frozenset(str(i) for i in inputs))

    memo: dict[str, frozenset[str]] = {}

    def needed(name: str, path: frozenset[str]) -> frozenset[str]:
        if name in memo:
            return memo[name]
        if name in evidence or name in path:
            return frozenset()
        supports: list[frozenset[str]] = []
        if name in seeded:
            key = seed_keys.get(name)
            supports.append(frozenset({key}) if key else frozenset())
        for inputs in derivations.get(name, []):
            support: frozenset[str] = frozenset()
            for item in inputs:
                support |= needed(item, path | {name})
            supports.append(support)
        found = frozenset.intersection(*supports) if supports else frozenset()
        memo[name] = found
        return found

    lineage: dict[str, dict[str, Any]] = {}
    for name in sorted(graph_fields):
        if name not in derivations or name in evidence:
            continue
        if graph_fields.get(provenance_property(name)) != ENRICHED:
            continue
        findings = needed(name, frozenset())
        if findings:
            lineage[name] = {"findings": sorted(findings), "provider_evidence": False}
    return lineage


async def converge_graph_fields(
    *,
    tenant: str,
    entity_id: str | None,
    domain: str,
    result: Mapping[str, Any],
    request_entity: Mapping[str, Any] | None,
    domain_spec: Mapping[str, Any] | None,
    node_label: str | None,
    shape: Callable[[str, dict[str, Any]], dict[str, Any]],
    graph_only: frozenset[str] = frozenset(),
    include_graph_only: bool = False,
    graph_only_extra: Mapping[str, Any] | None = None,
    delivery_node_label: str | None = None,
    confidences: Mapping[str, Any] | None = None,
    undeclared_extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The converge graph leg's field set (graph_sync_intents.md *Field set and provenance*).

    Legacy fields (provenance undeclared) are ``admitted_fields(result)`` exactly
    as before. Full-mode fields carry observed or enriched values, labelled. The
    one single writer ``shape`` runs once over the selected values, before
    labelling, so a childsync collection is one list per sync.

    Lane L10-a: ``graph_only`` names the node's ``graphonly: true`` properties
    and ``include_graph_only`` is the run's effective toggle
    (``EnrichRequest.graph_only_targets_enabled``). ON adds
    ``graph_only_extra`` (admitted values the answer's schema cut dropped,
    ``converge_contract.graph_only_admitted``) to the admitted input, so they
    are selected and labelled like any admitted value; only names the resolved
    endpoint's own target node marks graph-only qualify, and only when the
    label delivery pins the intent with (``delivery_node_label``) resolves the
    same target node: otherwise nothing is captured. OFF removes every
    graph-only name from the admitted input. In both modes a graph-only name is
    removed from the observed input: only an admitted value may be sent for it,
    never an observation. With no graph-only property the field set is exactly
    as before.

    Lane L10-b2: ``undeclared_extra`` (admitted values the answer's schema cut
    dropped, :func:`_undeclared_cut`) joins only the extension candidates, and
    only with the toggle ON: never the selection, so never a declared value.
    """
    from app.engines import sync_field_set
    from app.engines.packet_router import resolve_graph_sync_contract

    contract = (
        resolve_graph_sync_contract(dict(domain_spec), node_label=node_label)
        if domain_spec
        else None
    )
    row_schema = contract.row_schema if contract is not None else None
    observed, conflicting = observed_values(request_entity, result)
    admitted = admitted_fields(result)
    # A graph-only field is never CRM-mapped and only an admitted value may reach
    # CEG for it (D10-3): an observation never falls back for it, in either mode.
    observed = {name: value for name, value in observed.items() if name not in graph_only}
    if include_graph_only:
        receiving = _receiving_graph_only(domain_spec, contract, delivery_node_label)
        admitted = {
            **admitted,
            **_graph_only_capture(
                graph_only_extra, graph_only & receiving, admitted, graph_origin_fields(result)
            ),
        }
    else:
        admitted = {name: value for name, value in admitted.items() if name not in graph_only}
    bases = frozenset(admitted) | frozenset(observed) | frozenset(row_schema or {})
    admitted = _without_companion_values(admitted, bases=bases)
    observed = _without_companion_values(observed, bases=bases)
    selection = sync_field_set.select(
        admitted=admitted,
        observed=observed,
        graph_origin=graph_origin_fields(result),
        conflicting=conflicting,
        row_schema=row_schema,
        id_property=contract.id_property if contract is not None else None,
        evidence_states=field_states(result, domain_spec),
    )
    if selection.rejected:
        logger.warning(
            "converge_graph_sync_observation_rejected",
            tenant=tenant,
            entity_id=entity_id,
            fields=list(selection.rejected),
            fix="the request entity's value does not match the endpoint's declared type; "
            "it is not synced, the other fields are",
        )
    label_confidences = _label_confidences(result, confidences)
    shaped = shape(domain, selection.values)
    if contract is not None:
        shaped = _without_echoed_lines(
            shaped,
            request_entity=request_entity,
            contract=contract,
            provenance=selection.provenance,
            shape=lambda values: shape(domain, values),
        )
    fields = sync_field_set.label(
        shaped,
        selection.provenance,
        row_schema,
        label_confidences,
        states=selection.states,
    )
    unguarded = fields
    guarded = bool(
        (selection.provenance or selection.states) and entity_id and contract is not None
    )
    if guarded and contract is not None and entity_id:
        settled = await _settled_graph_fields(tenant, entity_id, contract.entity_type)
        fields = sync_field_set.apply_echo_guard(
            fields, selection.provenance, settled, states=selection.states
        )
    if include_graph_only and contract is not None and row_schema:
        fields = await _with_extension_keys(
            fields,
            unguarded=unguarded,
            tenant=tenant,
            entity_id=entity_id,
            contract=contract,
            admitted=admitted,
            from_graph=graph_origin_fields(result),
            confidences=label_confidences,
            extension_extra=_undeclared_candidates(
                undeclared_extra,
                declared=frozenset(row_schema) | {contract.id_property},
                admitted=admitted,
                from_graph=graph_origin_fields(result),
            ),
        )
    if guarded:
        # L10-c4 (M-L10C4-C): the intent records each enriched value's companion
        # state, so an acknowledged write settles it for the next guard. Recorded
        # on the final field set: the extension step may restore the unguarded one.
        fields = sync_field_set.record_companion_state(
            fields, selection.provenance, selection.states
        )
    return fields


def _undeclared_candidates(
    extra: Mapping[str, Any] | None,
    *,
    declared: frozenset[str],
    admitted: Mapping[str, Any],
    from_graph: frozenset[str],
) -> dict[str, Any]:
    """The cut undeclared values that may become extension candidates (lane L10-b2).

    A non-null scalar of a name the endpoint does not declare, not already
    admitted, never a value CEG seeded (G4), and never a name shaped like an EIE
    companion or record (:func:`_without_companion_values`).
    """
    from app.engines.packet_router import EXTENSION_ATTESTATION

    names = frozenset(extra or {}) | frozenset(admitted) | declared
    kept = {
        name: value
        for name, value in (extra or {}).items()
        if name not in declared
        and name not in admitted
        and name not in from_graph
        and name != EXTENSION_ATTESTATION
        and value is not None
        and not isinstance(value, Mapping | list | tuple | set)
    }
    return _without_companion_values(kept, bases=names)


def _without_echoed_lines(
    shaped: Mapping[str, Any],
    *,
    request_entity: Mapping[str, Any] | None,
    contract: GraphSyncContract,
    provenance: Mapping[str, str],
    shape: Callable[[dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    """``shaped`` without the lines the request entity itself carried (lane L5-C-F1).

    On a two-writer row (it declares ``line_provenance``) a line field with a
    CEG ``edgeidentity`` (``contract.child_identities``; ``processed_polymers``
    / ``line_id`` on PlasticOS 0.6.3) is sent as EIE's own ``enriched`` lines.
    The request entity's lines are the consumer's ``observed`` contribution: a
    provider that returns them (an echo) must not have them sent back as EIE's.
    A line is an echo when the request entity, shaped the same way, carries a
    line with the same edge identity and the same value; a line with an echoed
    identity but another value is EIE's own claim and is sent. When every line
    is an echo the field is omitted, never sent as ``[]`` (Q-L5-1); a field
    whose admitted value was already ``[]`` (no echo removed) is sent as ``[]``.
    Any other row, field or domain is returned unchanged.
    """
    from app.engines import sync_field_set

    row_schema = contract.row_schema or {}
    if not sync_field_set.declares_line_provenance(row_schema) or not request_entity:
        return dict(shaped)
    out = dict(shaped)
    for name, identity in contract.child_identities:
        lines = out.get(name)
        carried = request_entity.get(name)
        if provenance.get(name) != sync_field_set.ENRICHED or carried is None:
            continue
        if not isinstance(lines, list) or not lines:
            continue  # an admitted `[]` stays `[]`: it says EIE has no lines
        echoed = shape({name: carried}).get(name)
        # Every keyed request line, duplicates included; membership is by equality,
        # so no identity is ever hashed (a non-scalar identity is just unequal).
        keyed = [
            line
            for line in (echoed if isinstance(echoed, list) else [])
            if isinstance(line, Mapping) and line.get(identity) not in (None, "")
        ]
        kept = [line for line in lines if line not in keyed]
        if len(kept) == len(lines):
            continue
        if kept:
            out[name] = kept
        else:
            del out[name]
    return out


def _without_companion_values(
    values: Mapping[str, Any], *, bases: frozenset[str] | None = None
) -> dict[str, Any]:
    """``values`` without a value named like an EIE companion.

    ``X_provenance``, ``X_confidence`` and ``line_provenance`` are written only
    by the labeller (``sync_field_set.label``): it is the only source of the
    ``X_provenance: enriched`` mark that makes an undeclared X an extension key
    (lane L10-b), as it is of ``X_confidence`` (M-L10C-SCOPE). An input value
    of such a name (a request schema may name it, a provider may fill it, a
    consumer may send it) would otherwise pass through ``sync_field_set.select``
    verbatim and forge the label: X would then be sent with the graph-only
    toggle OFF, with an unreadable extension history, or after CEG refused it.
    It is dropped instead. A name is a companion when its base X is in
    ``bases`` (default: the names in ``values``); a property merely ending in
    one of the suffixes, with no such base, is an ordinary value.
    """
    from app.engines.packet_router import (
        EXTENSION_ATTESTATION,
        EXTENSION_HELD,
        LINE_EXTENSION_ATTESTATION,
        LINE_EXTENSION_HELD,
        LINE_EXTENSION_SETTLED,
    )
    from app.engines.sync_field_set import (
        CONFIDENCE_SUFFIX,
        LINE_PROVENANCE,
        ROW_PROVENANCE_SUFFIX,
    )

    records = (
        LINE_PROVENANCE,
        EXTENSION_ATTESTATION,
        LINE_EXTENSION_ATTESTATION,
        LINE_EXTENSION_HELD,
        LINE_EXTENSION_SETTLED,
        EXTENSION_HELD,
    )

    present = frozenset(values) if bases is None else bases

    def companion(name: str) -> bool:
        return name in records or any(
            name.endswith(suffix) and name[: -len(suffix)] in present
            for suffix in (ROW_PROVENANCE_SUFFIX, CONFIDENCE_SUFFIX)
        )

    return {name: value for name, value in values.items() if not companion(name)}


async def _with_extension_keys(
    fields: dict[str, Any],
    *,
    unguarded: dict[str, Any],
    tenant: str,
    entity_id: str | None,
    contract: GraphSyncContract,
    admitted: Mapping[str, Any],
    from_graph: frozenset[str],
    confidences: Mapping[str, Any],
    extension_extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """``fields`` plus the run's A2 extension keys, labelled (lanes L10-b, L10-b2).

    Called only when the run's graph-only toggle is ON. An extension key is an
    admitted, non-null value of a name the endpoint does not declare (nor its
    ``X_provenance`` / ``X_confidence``), never a value CEG seeded (G4). Lane
    L10-b2: ``extension_extra`` adds the admitted undeclared scalars the request
    schema cut from the answer (:func:`_undeclared_cut`). Keys a previous sync
    of this subject left pending (not yet captured by CEG,
    ``pg_store.pending_extension_values``) join them; the current run's value
    wins, and its confidence moves with it. Each is checked against A2's
    bounds here (``packet_router.extension_key_defect``): one outside them is
    logged and never recorded. A key CEG refused a row for
    (``extension_property_rejected``) is not sent again. The labeller marks the
    rest ``X_provenance: enriched`` and is their only ``X_confidence`` source.

    CEG captures an extension key only on an enriched row (A2 (a)). When the
    echo guard suppressed every declared enriched value, the row would carry
    none, so the extension keys would never leave pending: the unguarded field
    set (``unguarded``) is sent instead, a resend of values the graph already
    holds. Whether and when the keys are sent is the projection's decision.

    Lane L10-b2: the undeclared keys of the field set's enriched line items are
    attested per line field (:func:`_line_extension_attestation`), except those
    on a row CEG refused. When the history cannot be read, no extension key is
    sent (nothing is attested) and the run's extension values are held in the
    same field set (``packet_router.EXTENSION_HELD``), so the durable intent
    keeps them and the next sync that can read the history sends them.
    """
    from app.engines import sync_field_set
    from app.engines.packet_router import (
        EXTENSION_ATTESTATION,
        EXTENSION_HELD,
        LINE_EXTENSION_ATTESTATION,
        LINE_EXTENSION_HELD,
        LINE_EXTENSION_SETTLED,
        enriched_row,
        extension_key_defect,
    )

    schema = contract.row_schema or {}
    declared = frozenset(schema) | {contract.id_property}
    admitted = {**(extension_extra or {}), **admitted}
    history = (
        await _pending_graph_extensions(tenant, entity_id, contract, declared)
        if entity_id
        else _no_extension_history()
    )
    if history is None:
        # A key CEG refused could be sent again and refuse the whole row, losing its
        # declared values, so none is sent. The values are held in the intent's own
        # field set (one durable write), pending for the next readable sync.
        held = _held_extensions(admitted, confidences, declared | from_graph)
        # Lane L10-b2: read item keys from the unguarded field set, and keep a line
        # field the echo guard suppressed whose items carry one, so the held
        # values stay in this intent (never attested, never sent as extensions).
        held_lines = _line_extension_attestation(unguarded, schema, frozenset())
        fields = _with_held_lines(fields, unguarded, held_lines)
        if held or held_lines:
            logger.info(
                "graph_sync_extension_values_held",
                tenant=tenant,
                entity_id=entity_id,
                keys=sorted(held),
                line_keys=dict(sorted(held_lines.items())),
                reason="extension_history_unavailable",
            )
        kept_out = dict(fields)
        if held:
            kept_out[EXTENSION_HELD] = held
        if held_lines:
            kept_out[LINE_EXTENSION_HELD] = held_lines
        return kept_out
    values, evidence = _extension_candidates(history, admitted, confidences, declared | from_graph)
    kept: dict[str, Any] = {}
    for name in sorted(values):
        defect = (
            "refused_by_ceg"
            if name in history.refused
            else extension_key_defect(name, values[name])
        )
        if defect is None:
            kept[name] = values[name]
            continue
        logger.info(
            "graph_sync_extension_key_rejected",
            tenant=tenant,
            entity_id=entity_id,
            field=name,
            reason=defect,
            fix="CEG addendum A2 bounds: scalar, at most 4 KiB, a lower snake case "
            "name, and not on a row CEG refused with extension_property_rejected; "
            "the value is not sent as an extension key",
        )
    # Lane L10-b2: a line field the echo guard suppressed is restored while one of
    # its items carries an extension key CEG has not captured; pending item values
    # rejoin the items they were admitted on (matched by edge identity).
    identities = dict(contract.child_identities)
    fields = _restore_uncaptured_lines(fields, unguarded, schema, identities, history)
    fields = _with_pending_item_values(fields, identities, history, schema)
    line = _line_extension_attestation(fields, schema, history.refused)
    if not kept and not line:
        return fields
    if not enriched_row(fields, schema) and enriched_row(unguarded, schema):
        fields = _with_pending_item_values(
            _restore_uncaptured_lines(unguarded, unguarded, schema, identities, history),
            identities,
            history,
            schema,
        )
        line = _line_extension_attestation(fields, schema, history.refused)
    settled = _settled_item_refs(fields, identities, history, line)
    out: dict[str, Any] = dict(fields)
    if kept:
        labelled = sync_field_set.label(
            kept,
            dict.fromkeys(kept, sync_field_set.ENRICHED),
            {},  # no declaration: the labeller's own convention, X_provenance beside X
            {name: evidence[name] for name in kept if evidence.get(name) is not None},
        )
        # The attestation: only marks named here are extension keys, on every path
        # that projects this field set, live or replayed (packet_router.extension_keys).
        out.update(labelled)
        out[EXTENSION_ATTESTATION] = sorted(kept)
    if line:
        out[LINE_EXTENSION_ATTESTATION] = line
    if settled:
        out[LINE_EXTENSION_SETTLED] = settled
    return out


def _with_held_lines(
    fields: dict[str, Any], unguarded: Mapping[str, Any], held_lines: Mapping[str, list[str]]
) -> dict[str, Any]:
    """``fields`` with each guard-suppressed line field whose item keys are held (L10-b2)."""
    from app.engines.sync_field_set import LINE_PROVENANCE

    missing = [name for name in held_lines if name not in fields and name in unguarded]
    if not missing:
        return fields
    restored = dict(fields)
    for name in missing:
        restored[name] = unguarded[name]
    if LINE_PROVENANCE in unguarded:
        restored[LINE_PROVENANCE] = unguarded[LINE_PROVENANCE]
    return restored


def _restore_uncaptured_lines(
    fields: dict[str, Any],
    unguarded: Mapping[str, Any],
    schema: Mapping[str, Any],
    identities: Mapping[str, str],
    history: ExtensionHistory,
) -> dict[str, Any]:
    """``fields`` with each guard-suppressed line field whose item keys CEG lacks (L10-b2).

    The echo guard suppresses a line field the graph holds unchanged, but a
    line-item extension key sent before CEG support was seen never reached it:
    while any attestable key of an enriched, keyed item is not in
    ``history.item_captured``, or the item has a pending value for a key it no
    longer carries (``history.item_pending``), the field (and
    ``line_provenance``) is restored from the unguarded field set. No item is
    ever added to the list.
    """
    from app.engines.packet_router import extension_key_defect
    from app.engines.sync_field_set import LINE_PROVENANCE

    attestable = _line_extension_attestation(unguarded, schema, history.refused)
    declared = _item_declarations(schema)
    restored = dict(fields)
    for name, identity in identities.items():
        keys = attestable.get(name, [])
        if name in fields or not isinstance(unguarded.get(name), list):
            continue
        for item in unguarded[name]:
            ref = item.get(identity) if isinstance(item, Mapping) else None
            if ref is None or item.get("provenance") != "enriched":
                continue
            pending = _eligible_pending(history, name, str(ref), declared.get(name))
            uncaptured = any(
                key in item
                and extension_key_defect(key, item[key]) is None
                and not _captured_unchanged(history, name, str(ref), key, item[key])
                for key in keys
            )
            if uncaptured or any(key not in item for key in pending):
                restored[name] = unguarded[name]
                if LINE_PROVENANCE in unguarded:
                    restored[LINE_PROVENANCE] = unguarded[LINE_PROVENANCE]
                break
    return restored


def _captured_unchanged(
    history: ExtensionHistory, name: str, ref: str, key: str, value: Any
) -> bool:
    """CEG reported this item's key captured, with the value the item still carries."""
    captured = history.item_captured
    if (name, ref, key) not in captured:
        return False
    held = captured[(name, ref, key)]
    # Compare as the wire sees it (as _already_captured does for rows): True is
    # not 1, and 1 is not 1.0, so a type-only change is sent.
    return type(held) is type(value) and held == value


def _settled_item_refs(
    fields: Mapping[str, Any],
    identities: Mapping[str, str],
    history: ExtensionHistory,
    line: Mapping[str, list[str]],
) -> list[str]:
    """``<field>[<identity>].<key>`` of each attested item key CEG captured unchanged (L10-b2).

    Recorded as ``packet_router.LINE_EXTENSION_SETTLED`` so the projection does
    not send it again and it never takes a pending key's place under the 32-key
    bound; a changed value is not settled and is sent.
    """
    from app.engines.packet_router import item_extension_ref
    from app.engines.sync_field_set import ENRICHED, ITEM_PROVENANCE

    refs: list[str] = []
    for name, keys in line.items():
        identity, items = identities.get(name), fields.get(name)
        if identity is None or not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, Mapping) or item.get(ITEM_PROVENANCE) != ENRICHED:
                continue
            ref = item.get(identity)
            if ref is None:
                continue
            refs.extend(
                item_extension_ref(name, str(ref), key)
                for key in keys
                if key in item and _captured_unchanged(history, name, str(ref), key, item[key])
            )
    return sorted(refs)


def _item_declarations(schema: Mapping[str, Any]) -> dict[str, frozenset[str]]:
    """The item properties each declared line field gives its items (lane L10-b2)."""
    from app.engines.packet_router import item_declared_keys

    found: dict[str, frozenset[str]] = {}
    for name, declaration in schema.items():
        keys = item_declared_keys(declaration) if isinstance(declaration, Mapping) else None
        if keys is not None:
            found[name] = keys
    return found


def _eligible_pending(
    history: ExtensionHistory, name: str, ref: str, declared: frozenset[str] | None
) -> dict[str, Any]:
    """One item's pending values still eligible: not now declared, within A2's bounds."""
    from app.engines.packet_router import extension_key_defect

    pending = history.item_pending.get((name, ref)) or {}
    return {
        key: value
        for key, value in pending.items()
        if key not in (declared or frozenset()) and extension_key_defect(key, value) is None
    }


def _with_pending_item_values(
    fields: Mapping[str, Any],
    identities: Mapping[str, str],
    history: ExtensionHistory,
    schema: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """``fields`` with pending line-item extension values rejoined to their items (L10-b2).

    A pending value is carried by the item of the same field and edge identity
    value in this run's list, when this run's item does not carry the key itself
    (the current value wins). An item absent from this run's list keeps its
    values pending: a line list is never extended here, since a writer-scoped
    list removes the writer's other lines.
    """
    out = dict(fields)
    declared = _item_declarations(schema or {})
    for name, identity in identities.items():
        items = out.get(name)
        if not isinstance(items, list):
            continue
        merged = []
        for item in items:
            ref = item.get(identity) if isinstance(item, Mapping) else None
            pending = (
                _eligible_pending(history, name, str(ref), declared.get(name))
                if ref is not None
                else None
            )
            if pending and item.get("provenance") == "enriched":
                item = {**{k: v for k, v in pending.items() if k not in item}, **item}
            merged.append(item)
        out[name] = merged
    return out


def _held_extensions(
    admitted: Mapping[str, Any], confidences: Mapping[str, Any], excluded: frozenset[str]
) -> dict[str, dict[str, Any]]:
    """The run's extension values to hold when the history is unreadable (lane L10-b2).

    The candidates of an empty history (:func:`_extension_candidates`) within
    A2's bounds, each as ``{X: value}`` plus a valid ``X_confidence``.
    """
    from app.engines.packet_router import extension_key_defect
    from app.engines.sync_field_set import as_confidence, confidence_property

    values, evidence = _extension_candidates(
        _no_extension_history(), admitted, confidences, excluded
    )
    held: dict[str, dict[str, Any]] = {}
    for name in sorted(values):
        if extension_key_defect(name, values[name]) is not None:
            continue
        entry: dict[str, Any] = {name: values[name]}
        confidence = as_confidence(evidence.get(name))
        if confidence is not None:
            entry[confidence_property(name)] = confidence
        held[name] = entry
    return held


def _line_extension_attestation(
    fields: Mapping[str, Any], schema: Mapping[str, Any], refused: frozenset[str]
) -> dict[str, list[str]]:
    """The undeclared keys of each declared line field's enriched items (lane L10-b2).

    Only an item labelled ``enriched`` counts (an observed item never carries
    one), never a name the item declares, a provenance or confidence companion,
    a null value, or a key last sent on a row CEG refused
    (``<field>[].<key>`` in ``refused``). Bounds and keyed-ness are the
    projection's (``packet_router._keep_line_extension_keys``).
    """
    from app.engines.packet_router import (
        extension_key_defect,
        item_declared_keys,
        item_extension_name,
    )
    from app.engines.sync_field_set import (
        CONFIDENCE_SUFFIX,
        ENRICHED,
        ITEM_PROVENANCE,
        ROW_PROVENANCE_SUFFIX,
    )

    attested: dict[str, list[str]] = {}
    for name, value in fields.items():
        declared = item_declared_keys(schema[name]) if name in schema else None
        if declared is None or not isinstance(value, list):
            continue
        keys = {
            key
            for item in value
            if isinstance(item, Mapping) and item.get(ITEM_PROVENANCE) == ENRICHED
            for key, item_value in item.items()
            if isinstance(key, str)
            and key not in declared
            and key != ITEM_PROVENANCE
            and not key.endswith((ROW_PROVENANCE_SUFFIX, CONFIDENCE_SUFFIX))
            and item_value is not None
            and extension_key_defect(key, item_value) is None
            and item_extension_name(name, key) not in refused
        }
        if keys:
            attested[name] = sorted(keys)
    return attested


def _extension_candidates(
    history: ExtensionHistory,
    admitted: Mapping[str, Any],
    confidences: Mapping[str, Any],
    excluded: frozenset[str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """``(values, evidence)`` of the run's extension candidates (lane L10-b).

    A candidate's name is not in ``excluded`` (declared names and values CEG
    seeded), and neither is its ``X_provenance`` or ``X_confidence``. Pending
    values come first; an admitted non-null value of the same name replaces
    one, with its own confidence (confidence moves with its value).
    """
    from app.engines.sync_field_set import confidence_property, provenance_property

    def eligible(name: str) -> bool:
        return not ({name, provenance_property(name), confidence_property(name)} & excluded)

    values: dict[str, Any] = {}
    evidence: dict[str, Any] = {}
    for name, entry in history.pending.items():
        if eligible(name) and name not in admitted:
            values[name] = entry.get(name)
            evidence[name] = entry.get(confidence_property(name))
    for name, value in admitted.items():
        if not eligible(name) or value is None:
            continue
        if _already_captured(history.captured.get(name), name, value, confidences.get(name)):
            # A2 Omission: an unchanged captured value is left as CEG holds it,
            # so it never takes a pending key's place under the 32-key bound.
            continue
        values[name] = value
        evidence[name] = confidences.get(name)
    return values, evidence


def _already_captured(
    captured: Mapping[str, Any] | None, name: str, value: Any, confidence: Any
) -> bool:
    """Whether CEG last captured exactly this value and confidence for ``name``."""
    from app.engines.sync_field_set import as_confidence, confidence_property

    if captured is None or name not in captured:
        return False
    held = captured[name]
    # Compare as the wire sees it: True is not 1, and 1 is not 1.0.
    if type(held) is not type(value) or held != value:
        return False
    return as_confidence(captured.get(confidence_property(name))) == as_confidence(confidence)


def _no_extension_history() -> ExtensionHistory:
    from app.services.pg_store import ExtensionHistory

    return ExtensionHistory(pending={}, refused=frozenset())


async def _pending_graph_extensions(
    tenant: str, entity_id: str, contract: GraphSyncContract, declared: frozenset[str]
) -> ExtensionHistory | None:
    """Extension keys previous syncs left uncaptured or refused; empty without a store.

    A refused row quarantines only the keys it carried, which the row projection
    decides (it holds back keys over the 32-key bound), so each refused intent's
    field set is projected again against ``contract``.

    None when a configured store cannot be read: which keys CEG refused is then
    unknown, never "none" (L9-UNKNOWN-001), and the caller sends no extension key.
    """
    from app.engines.packet_router import project_graph_sync_row

    def sent_keys(fields: Mapping[str, Any]) -> tuple[str, ...]:
        projection = project_graph_sync_row(
            entity_id=entity_id, fields=dict(fields), contract=contract, extensions_supported=True
        )
        # Row and line-item names, plus each item's own sent key (lane L10-b2).
        return projection.extensions + projection.extensions_by_item

    try:
        from app.services import pg_store

        if pg_store._engine is None:
            return _no_extension_history()
        return await pg_store.graph_sync_extension_history(
            tenant,
            entity_id,
            contract.entity_type,
            declared,
            sent_keys,
            dict(contract.child_identities),
            _item_declarations(contract.row_schema or {}),
        )
    # Unknown refusal history is not an empty one: fail closed (see the caller).
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "handlers.graph_extension_history_unavailable",
            tenant=tenant,
            entity_id=entity_id,
            error=str(exc),
            fix="no extension key is sent while CEG's refusals cannot be read; the declared "
            "values are sent. This run's extension values are held in its durable intent "
            "(eie:extension_held) and the next sync that can read the history sends them",
        )
        return None


def _receiving_graph_only(
    domain_spec: Mapping[str, Any] | None,
    contract: GraphSyncContract | None,
    delivery_node_label: str | None,
) -> frozenset[str]:
    """The ``graphonly`` names of the node this row is delivered to (lane L10-a).

    Only the receiving endpoint's own node counts: with no resolved node the
    caller's set is every node's union, and another node's marker must not admit
    a value into this row. Delivery pins the intent's contract from the request's
    label (``delivery_node_label``), which may differ from the bundle's, so both
    must resolve the same target node; otherwise nothing qualifies.
    """
    from app.engines.packet_router import resolve_graph_sync_contract

    target = contract.target_node if contract is not None else None
    if not target or not domain_spec:
        return frozenset()
    if delivery_node_label is not None:
        delivery = resolve_graph_sync_contract(dict(domain_spec), node_label=delivery_node_label)
        if delivery is None or delivery.target_node != target:
            return frozenset()
    return graph_only_fields(domain_spec, target)


def _graph_only_capture(
    extra: Mapping[str, Any] | None,
    eligible: frozenset[str],
    admitted: Mapping[str, Any],
    from_graph: frozenset[str],
) -> dict[str, Any]:
    """The captured graph-only values that may join the admitted input (lane L10-a).

    A value CEG itself seeded (graph-inference-result) is never echoed back (G4):
    the cut dropped it from the answer and legacy selection does not check graph
    origin, so it is excluded here. Null values and names already admitted are
    skipped.
    """
    return {
        name: value
        for name, value in (extra or {}).items()
        if name in eligible
        and value is not None
        and name not in admitted
        and name not in from_graph
    }


def _label_confidences(
    result: Mapping[str, Any], confidences: Mapping[str, Any] | None
) -> dict[str, Any]:
    """The per-field confidences the labeller may turn into ``X_confidence``.

    CEG addendum A2 (b), ruling M-XCONF, one source on v1 (lane L10-c2) and v2
    (lane L10-c3): EIE's consensus field score (bounded 0-1, uncalibrated) of
    each admitted provider field whose tracked value is the admitted value
    (``convergence_controller._capture_v1_confidences``), as the pass carried
    it. A v2 answer's ``field_evidence`` confidence is never read here: it is
    the tracker's normalised value, falls back to the pass's overall
    confidence and is present for inferred values. On v2 a score is dropped
    for a field whose evidence is present and not admitted; an admitted
    graph-only value the schema cut removed from the evidence (lane L10-a2)
    keeps its score, as on v1. A field with no score has none here, so no
    companion is sent; the overall ``confidence`` is never used per field.
    """
    scores = dict(confidences or {})
    evidence = result.get("field_evidence")
    if isinstance(evidence, Mapping):
        return {
            name: score
            for name, score in scores.items()
            if not isinstance(evidence.get(name), Mapping) or evidence[name].get("admitted") is True
        }
    return scores


async def _settled_graph_fields(
    tenant: str, entity_id: str, endpoint: str
) -> dict[str, dict[str, Any]]:
    """The echo guard's history; empty (suppress nothing) without a durable store."""
    try:
        from app.services import pg_store

        if pg_store._engine is None:
            return {}
        return await pg_store.graph_sync_settled_fields(tenant, entity_id, endpoint)
    # No history means resend, never drop: any failure suppresses nothing.
    except Exception as exc:  # noqa: BLE001
        logger.warning("handlers.graph_echo_guard_unavailable", error=str(exc))
        return {}


def _operation_id(packet: Any) -> str | None:
    """The operation identity: the transport header's packet id (D-7), if any."""
    packet_id = getattr(getattr(packet, "header", None), "packet_id", None)
    return str(packet_id) if packet_id else None


def _correlation_id(packet: Any) -> str | None:
    """The caller's correlation id (``header.correlation_id``), None without one."""
    value = getattr(getattr(packet, "header", None), "correlation_id", None)
    return str(value) if value else None


def _log_context(correlation_id: str | None) -> dict[str, str]:
    """What every log line of one request carries."""
    return {"correlation_id": correlation_id} if correlation_id else {}


async def handle_enrich(
    tenant: str,
    payload: dict[str, Any],
    packet: Any = None,
) -> dict[str, Any]:
    """SDK handler for action='enrich' (SEAM-02 consumer).

    Declaring a third parameter makes the SDK call it as
    `(tenant, payload, packet)`; the packet is read for `header.packet_id`, the
    operation identity side effects key on (D-7), the correlation id, and
    `header.timeout_ms`, the time the caller waits.

    That time bounds the action (`_bounded_enrich`): a provider call may use all
    that is left of it, and a further call starts only with a real chance to finish.

    The producer's EnrichRequest body carries identity at the top level
    (`entity_id`) and in `entity.id`; `entity.entity_id` is the last accepted
    fallback. A body that names none of them is rejected before any provider
    call — identity is what persistence, graph sync and score invalidation key
    on, and `'unknown'` is not an identity.
    """
    if resolve_entity_identity(payload) is None:
        msg = f"enrich: entity identity required: one of {', '.join(ENTITY_IDENTITY_ORDER)}"
        raise ValueError(msg)
    deadline = Deadline.start(effective_budget_seconds(packet_timeout_ms(packet)))
    settings = get_settings()
    request = EnrichRequest.model_validate(payload)
    correlation_id = _correlation_id(packet)
    with structlog.contextvars.bound_contextvars(**_log_context(correlation_id)):
        response = await _bounded_enrich(tenant, request, settings, deadline)
        result = response.model_dump()

        if response.state == "completed":
            await _within_deadline(
                _persist_and_sync(
                    tenant,
                    payload,
                    result,
                    request.object_type,
                    operation_id=_operation_id(packet),
                    correlation_id=correlation_id,
                ),
                deadline,
                tenant=tenant,
            )

    return result


async def _bounded_enrich(
    tenant: str, request: EnrichRequest, settings: Any, deadline: Deadline
) -> EnrichResponse:
    """One enrichment of `enrich` or `discover` in its time; a run that is stopped says so.

    The deadline gives each provider attempt its transport timeout, and that is
    what ends a provider call: a call runs on a worker thread, which cancelling
    does not stop. `wait_for` only makes sure that an answer leaves in time.
    """
    try:
        with deadline_scope(deadline):
            return await asyncio.wait_for(
                enrich_entity(
                    request, settings, _kb, _idem, idempotency_scope=tenant_scope(tenant)
                ),
                timeout=deadline.remaining_until_answer(),
            )
    except TimeoutError:
        logger.warning("handlers.enrich_timeout", tenant=tenant)
        return EnrichResponse(
            state="failed",
            failure_reason=f"{REQUEST_DEADLINE_EXHAUSTED}: the run was stopped; "
            "provider calls it had sent may be billed",
        )


# Side effects still running after their `enrich` was answered; the event loop
# itself holds a task only weakly.
_late_side_effects: set[asyncio.Task[SideEffectReport]] = set()


async def _within_deadline(
    side_effects: Coroutine[Any, Any, SideEffectReport], deadline: Deadline, *, tenant: str
) -> None:
    """Wait for the side effects while there is time; never cancel them.

    The result is paid for by now. Losing it because saving it or writing it to
    the graph is slow would mean paying again, so the answer leaves in time and
    the side effects end by their own timeouts (`detached_context`).
    """
    task = asyncio.create_task(side_effects, context=detached_context())
    _late_side_effects.add(task)
    task.add_done_callback(_late_side_effects.discard)
    done, _ = await asyncio.wait({task}, timeout=deadline.remaining_until_answer())
    if done:
        task.result()
        return
    logger.warning("handlers.enrich_side_effects_late", tenant=tenant)
    task.add_done_callback(_log_late_failure)


async def drain_late_side_effects(timeout_seconds: float = 5.0) -> None:
    """Give late side effects a last chance before the stores close (shutdown)."""
    if not _late_side_effects:
        return
    _, unfinished = await asyncio.wait(set(_late_side_effects), timeout=timeout_seconds)
    if unfinished:
        logger.error("handlers.enrich_side_effects_unfinished", count=len(unfinished))


def _log_late_failure(task: asyncio.Task[SideEffectReport]) -> None:
    if not task.cancelled() and (error := task.exception()) is not None:
        logger.error("handlers.enrich_side_effects_failed_late", error=str(error))


async def handle_enrichbatch(tenant: str, payload: dict[str, Any]) -> dict[str, Any]:
    settings = get_settings()
    batch_req = BatchEnrichRequest.model_validate(payload)
    results = await enrich_batch(
        batch_req.entities, settings, _kb, _idem, idempotency_scope=tenant_scope(tenant)
    )
    succeeded = sum(1 for r in results if r.state == "completed")
    failed = sum(1 for r in results if r.state == "failed")
    answers = [r.model_dump() for r in results]
    answer = {
        "results": answers,
        "total": len(results),
        "succeeded": succeeded,
        "failed": failed,
    }
    if answers and all(entry.get("status") == "failed" for entry in answers):
        answer["status"] = "failed"
    return answer


async def handle_converge(
    tenant: str,
    payload: dict[str, Any],
    packet: Any = None,
) -> dict[str, Any]:
    """SDK handler for action='converge'.

    The canonical contract is EnrichRequest in, EnrichResponse out — the shape
    the live Odoo producer emits and its mapper reads, carried untranslated.
    The pre-canonical `entity_snapshot` / top-level `entity_id` dialect is
    retired; such a payload fails EnrichRequest validation and is answered as
    an invalid request (state="failed"), never translated.

    The third parameter is the SDK's own invocation contract, not a transport
    surface EIE implements: a handler declaring more than two parameters is
    called as `(tenant, payload, packet)`. EIE reads only header fields off it —
    the operation budget Gate bounded, the packet id and the correlation id —
    and never decodes, validates or signs it. A direct in-process caller passes
    nothing and gets the ceiling.
    """
    budget = effective_budget_seconds(
        packet_timeout_ms(packet),
        ceiling_seconds=DEFAULT_CONVERGE_TIMEOUT_SECONDS,
    )
    operation_id = _operation_id(packet)
    correlation_id = _correlation_id(packet)
    with structlog.contextvars.bound_contextvars(**_log_context(correlation_id)):
        return await _handle_canonical_converge(
            tenant, payload, budget, operation_id, correlation_id
        )


async def _handle_canonical_converge(
    tenant: str,
    payload: dict[str, Any],
    budget_seconds: float | None = None,
    operation_id: str | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    """Canonical converge — EnrichRequest in, EnrichResponse out, bounded.

    Odoo waits 30 s on the Gate hop. One deadline of
    DEFAULT_CONVERGE_TIMEOUT_SECONDS governs the *complete* operation —
    validation, domain context, convergence, provider attempts and their retry
    sleeps, persistence, and response assembly — not just the convergence loop.
    Every provider attempt underneath derives its transport timeout from what
    is left of it, via the deadline installed here.
    """
    # Resolved here, not as a default argument: a default binds at import time,
    # which would freeze the module constant and silently ignore any later
    # reassignment of it.
    if budget_seconds is None:
        budget_seconds = DEFAULT_CONVERGE_TIMEOUT_SECONDS
    deadline = Deadline.start(budget_seconds)

    # Request v2 (docs/contracts/converge/request.v2.md) resolves completely
    # against the cartridge it names, or is refused whole: nothing runs, and
    # nothing falls back to v1 resolution. A v1 body resolves to None here and
    # continues exactly as before.
    cartridge: DomainEnrichmentConfig | None = None
    try:
        resolved = resolve_converge_request_v2(tenant, payload, _domain_reader)
    except ConvergeRequestRefusedError as exc:
        logger.warning("handlers.converge_v2_refused", tenant=tenant, code=exc.code)
        return _canonical_failure(str(exc))
    if resolved is not None:
        payload, cartridge = resolved.body, resolved.config

    try:
        request = EnrichRequest.model_validate(payload)
    except Exception as exc:
        logger.warning("handlers.converge_parse_failed", tenant=tenant, error=str(exc))
        return _canonical_failure(f"invalid converge request: {exc}")

    # Identity is resolved exactly once, here, and handed down: it is what the
    # convergence loop gives GraphReturnChannel and what persistence keys on, so
    # nothing downstream re-derives it from `entity`. There is no placeholder id
    # — `'unknown'` would collapse every unidentified entity of a tenant into
    # one row; a body that names no identity is refused by `_persist_and_sync`.
    entity_id = resolve_converge_identity(payload)

    fingerprint = _answer_fingerprint(tenant, payload, request, entity_id, resolved)
    stored = await _stored_answer(tenant, request, fingerprint, deadline)
    if stored is not None:
        return stored

    # Work that runs only once the answer is decided `completed`, outside the
    # deadline (the detached graph leg). A timeout or failure discards it.
    after_completed: list[Callable[[], None]] = []
    try:
        with deadline_scope(deadline):
            result = await asyncio.wait_for(
                _run_canonical_converge(
                    tenant,
                    payload,
                    request,
                    deadline,
                    entity_id,
                    operation_id,
                    cartridge,
                    resolved,
                    after_completed=after_completed,
                    correlation_id=correlation_id,
                ),
                # Before the node runtime's own timer, which runs on the same
                # number and started earlier: it would answer with a bare error.
                timeout=deadline.remaining_until_answer(),
            )
    except TimeoutError:
        logger.warning(
            "handlers.converge_timeout",
            tenant=tenant,
            entity_id=entity_id,
            timeout_s=budget_seconds,
        )
        # The response reserve exists so a timing-out request still answers in
        # EnrichResponse semantics. Odoo's mapper derives status from `state`,
        # so a non-completed state routes it to its own degraded handling —
        # no Odoo-specific error envelope is invented here. Contract v1 names
        # the state: `degraded`, with no partial result attached.
        reason = f"converge exceeded {budget_seconds:.0f}s budget for {entity_id}"
        if resolved is None:
            return degraded_response(reason)
        # A v2 request is answered in v2 even here (response.v2 section 6).
        body = deadline_response_v2(
            request, resolved.subject, entity_id, resolved.observations, reason
        ).model_dump()
        attach_resolution(body, resolved)
        return body
    except Exception as exc:
        logger.exception(
            "handlers.converge_failed",
            tenant=tenant,
            entity_id=entity_id,
            error=str(exc),
        )
        raise
    if result.get("state") == _COMPLETED_STATE:
        for action in after_completed:
            action()
        await _stored_answer(tenant, request, fingerprint, deadline, answer=result)
    return result


def _requested_cartridge(payload: Mapping[str, Any], request: EnrichRequest) -> str:
    """The cartridge a body asks for, in contract v1's order.

    `object_type` is where the live Odoo builder carries the domain
    (`object_type=str(domain)`), so it is the last fallback.
    """
    requested: str = (
        payload.get("domain_id")
        or payload.get("domain")
        or request.kb_context
        or request.object_type
    )
    return requested


def _answer_fingerprint(
    tenant: str,
    payload: Mapping[str, Any],
    request: EnrichRequest,
    entity_id: str | None,
    resolved: ResolvedConvergeRequest | None,
) -> str:
    """What a repeated key must agree on: the record, the cartridge, the target fields.

    Nothing else of the body counts (docs/contracts/converge/v1.md rule 4): the
    key names the operation, and a caller retrying it sends the record as it
    reads by then.
    """
    cartridge: Any = (
        resolution_echo(resolved)
        if resolved is not None
        else [
            resolve_cartridge_id(
                tenant,
                requested=_requested_cartridge(payload, request),
                configured_default=get_settings().default_domain,
            ),
            payload.get("node_label"),
        ]
    )
    return request_fingerprint(
        {
            "contract": RESPONSE_CONTRACT_V2 if resolved is not None else None,
            "record": entity_id,
            "cartridge": cartridge,
            "targets": request.schema_,
            "graph_only_targets": request.graph_only_targets_enabled(),
        }
    )


async def _stored_answer(
    tenant: str,
    request: EnrichRequest,
    fingerprint: str,
    deadline: Deadline,
    *,
    answer: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """The completed answer this operation is bound to, after binding `answer` if given.

    None without a key or a store, and when the key belongs to another request
    or the store fails: the operation then runs exactly as it does without one.
    """
    if _idem is None or not request.idempotency_key:
        return None
    scope, key = tenant_scope(tenant), f"converge:{request.idempotency_key}"
    try:
        async with asyncio.timeout(min(_ANSWER_STORE_SECONDS, deadline.remaining_until_answer())):
            if answer is not None:
                return await _idem.set(scope, key, fingerprint, answer)
            stored = await _idem.get(scope, key, fingerprint)
    except IdempotencyConflictError:
        logger.warning("handlers.converge_key_reused_for_another_request", tenant=tenant)
        return None
    except Exception as exc:  # the store saves a repeat; it never fails a request
        logger.warning("handlers.converge_answer_store_unavailable", tenant=tenant, error=repr(exc))
        return None
    if stored is not None:
        logger.info("handlers.converge_answered_from_store", tenant=tenant)
    return stored


def _request_v2_cut(
    loop_kwargs: dict[str, Any], *, is_v2: bool, enabled: bool
) -> dict[str, Any] | None:
    """Ask the loop for what its v2 cut removes, when the graph leg may use it (L10-a2).

    Only a v2 run with the effective graph-only toggle ON asks. The returned
    mapping is filled by the loop (``convergence_controller._capture_cut``);
    None means nothing was asked.
    """
    if not (is_v2 and enabled):
        return None
    v2_cut: dict[str, Any] = {}
    loop_kwargs["graph_only_capture"] = v2_cut
    return v2_cut


def _graph_only_extra(
    result: Mapping[str, Any],
    v2_cut: Mapping[str, Any] | None,
    schema: Mapping[str, Any] | None,
    graph_only: frozenset[str],
    *,
    enabled: bool,
) -> dict[str, Any]:
    """Admitted graph-only values outside the schema, for the graph leg only (L10-a, L10-a2).

    v1 captures from the uncut result; v2 from what the loop's own cut removed.
    Nothing when the run's toggle is OFF.
    """
    if not enabled:
        return {}
    uncut = result if v2_cut is None else {"fields": v2_cut}
    return graph_only_admitted(uncut, schema, graph_only)


def _undeclared_cut(
    result: Mapping[str, Any],
    v2_cut: Mapping[str, Any] | None,
    schema: Mapping[str, Any] | None,
    *,
    enabled: bool,
) -> dict[str, Any]:
    """Admitted values outside the request schema, for the graph leg only (lane L10-b2).

    v1 captures from the uncut result (only a completed answer admits), v2 from
    what the loop's own cut removed (``convergence_controller._capture_cut``:
    no observed name, no null). Nothing when the run's toggle is OFF or the
    request names no schema (nothing is cut). Which of them are undeclared
    scalars is ``converge_graph_fields``'s decision.
    """
    if not enabled or schema is None:
        return {}
    if v2_cut is not None:
        return dict(v2_cut)
    if result.get("state") != _COMPLETED_STATE or result.get("field_evidence") is not None:
        return {}
    fields = result.get("fields") or {}
    return {
        name: value for name, value in fields.items() if name not in schema and value is not None
    }


def _request_confidences(loop_kwargs: dict[str, Any]) -> dict[str, Any]:
    """Ask the loop for each admitted field's consensus field score (L10-c2, L10-c3, M-XCONF).

    v1 and v2 alike. The mapping is filled by
    ``convergence_controller._capture_v1_confidences``.
    """
    confidences: dict[str, Any] = {}
    loop_kwargs["field_confidence_capture"] = confidences
    return confidences


def _admitted_confidences(
    result: Mapping[str, Any], confidences: Mapping[str, Any] | None
) -> dict[str, Any]:
    """The captured confidences, only for an answer that is still ``completed``.

    A failed or deadline-degraded answer admits nothing, so nothing is passed.
    """
    if result.get("state") != _COMPLETED_STATE:
        return {}
    return dict(confidences or {})


async def _run_canonical_converge(
    tenant: str,
    payload: dict[str, Any],
    request: EnrichRequest,
    deadline: Deadline,
    entity_id: str | None,
    operation_id: str | None = None,
    cartridge: DomainEnrichmentConfig | None = None,
    resolved: ResolvedConvergeRequest | None = None,
    *,
    after_completed: list[Callable[[], None]] | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    """The complete canonical operation, run under the outer deadline.

    `after_completed` collects what the caller runs once the answer is decided
    `completed`, outside the deadline: here, the detached graph leg.

    `cartridge` is the revision a v2 request was resolved and pinned against;
    hints, rules and spec are then taken from it, never from a second read.

    `entity_id` is the identity the caller resolved once from the body
    (`resolve_converge_identity`; None when the body names none); it is not
    re-derived here. The loop, the GraphReturnChannel lookups it performs, and
    persistence all key on it.
    """
    settings = get_settings()

    # A non-domain object_type simply misses; the loader fails soft.
    domain_id = _requested_cartridge(payload, request)
    domain_hints, inference_rules, domain_spec, node_label = await _load_domain_converge_bundle(
        domain_id=domain_id,
        node_label=payload.get("node_label"),
        config=cartridge,
    )

    loop_kwargs: dict[str, Any] = {}
    max_passes = payload.get("max_passes")
    if max_passes is not None:
        loop_kwargs["convergence_config"] = ConvergenceConfig(max_passes=int(max_passes))
    if resolved is not None:
        # A v2 request is answered in v2: per-field evidence for its subject,
        # with its observations folded in as evidence only.
        loop_kwargs.update(
            response_contract=RESPONSE_CONTRACT_V2,
            subject=resolved.subject,
            observations=resolved.observations,
        )
    # Lane L10-a2: a v2 answer is cut to its schema inside the loop, so the
    # admitted values that cut removes are handed back here, for the graph leg
    # only, and only when the run's toggle is ON (read through its one resolver).
    include_graph_only = request.graph_only_targets_enabled()
    v2_cut = _request_v2_cut(loop_kwargs, is_v2=resolved is not None, enabled=include_graph_only)
    # Lanes L10-c2 (v1) and L10-c3 (v2), ruling M-XCONF: the loop hands back
    # each admitted field's consensus field score, the graph leg's only source
    # of X_confidence. The answer (v2 `field_evidence` included) is unchanged.
    field_confidences = _request_confidences(loop_kwargs)

    # Lane N17: with L9_GRAPH_RETRACTION_ENABLED on, the finding each seeded
    # field came from is recorded for the graph leg's lineage; off, nothing is.
    from app.services.graph_return_channel import SeedLineage, seed_lineage_scope

    seed_lineage = (
        SeedLineage() if getattr(settings, "l9_graph_retraction_enabled", False) else None
    )
    # EIE-POST-F001: identity lets each pass consume this entity's
    # graph-inference-result targets from GraphReturnChannel.
    with seed_lineage_scope(seed_lineage):
        response = await run_convergence_loop(
            request=request,
            settings=settings,
            kb_resolver=_kb,
            idem_store=_idem,
            inference_rules=inference_rules,
            domain_hints=domain_hints,
            # The effective revision's full spec, from the same single read as the
            # hints and rules, so field classification and planning see the domain.
            domain_spec=domain_spec,
            tenant_id=tenant,
            entity_id=entity_id,
            # F06: inference is bound to the node this request addresses -- the
            # resolved node of a v2 request (its body carries it), else the v1
            # body's `node_label`, else the spec's only node. None runs every rule.
            node_label=node_label,
            **loop_kwargs,
        )
    result = response.model_dump()
    # Lane L10-a: admitted graph-only values the request schema does not name
    # reach CEG, never the answer. Captured before the cut below drops them, and
    # used only by the graph leg, only when the run's toggle is ON (read through
    # its one resolver, never defaulted here).
    graph_only = graph_only_fields(domain_spec, node_label)
    graph_only_extra = _graph_only_extra(
        result, v2_cut, request.schema_, graph_only, enabled=include_graph_only
    )
    # Lane L10-b2: every admitted value the cut removes, for the graph leg's
    # extension candidates only (converge_graph_fields keeps the undeclared
    # scalars); the answer is cut exactly as before.
    undeclared_extra = _undeclared_cut(result, v2_cut, request.schema_, enabled=include_graph_only)
    # Contract v1, applied before persistence so the durable record and the
    # answer are the same object: fields ⊆ request.schema, and a deadline stop
    # that found nothing is `degraded`, never `completed`.
    dropped = restrict_fields_to_schema(result, request.schema_)
    if dropped:
        logger.info("handlers.converge_fields_outside_schema_dropped", dropped=dropped)
    mark_deadline_degraded(result)
    # Both rules above can change what the mark depends on: the state, and whether a value is left.
    mark_failed_answer(result)
    if resolved is not None:
        attach_resolution(result, resolved)

    if response.state == _COMPLETED_STATE:
        # The top-level `entity_id` is the first key of the SEAM-02 order that
        # `_persist_and_sync` applies, so writing the once-resolved id there is
        # what makes persistence key on the same id the loop used, rather than
        # re-deriving one from `entity` (which may carry only the Odoo alias).
        persist_payload = {
            **payload,
            "entity_id": entity_id,
            "domain": resolve_cartridge_id(
                tenant, requested=domain_id, configured_default=settings.default_domain
            ),
        }
        # E14: zero AWAITED Graph calls on the canonical path. Graph sync
        # awaits up to two Gate attempts at 10 s each with a 1 s backoff
        # between them (packet_router._MAX_ATTEMPTS / _ROUTE_TIMEOUT) — 21 s in
        # the worst case, most of a caller's 30 s budget. Persistence stays
        # synchronous because the response depends on it; Graph does not.
        #
        # Converge results still reach CEG (converge_graph_sync_enabled): the
        # graph leg is deferred — the key is left pending for it with only the
        # admitted fields pinned — and started detached by the caller after the
        # answer is decided `completed`, outside the deadline. Its failure
        # leaves the key pending for the graph leg; the answer never changes.
        #
        # require_persistence=True is what makes `completed` mean durable. The
        # producer treats a completed EnrichResponse as the authoritative record
        # of this operation and does not ask again, so answering `completed` on
        # a result no store holds loses the work silently — the enrichment is
        # gone, and the once-per-key guard suppresses the retry that would have
        # recovered it.
        defer_graph = settings.converge_graph_sync_enabled
        graph_fields = None
        lineage: dict[str, Any] | None = None
        if defer_graph:
            from app.engines.polymer_capability import shape_graph_fields
            from app.engines.sourcemap import bind_shaper

            labelled = await converge_graph_fields(
                tenant=tenant,
                entity_id=entity_id,
                domain=resolve_cartridge_id(
                    tenant, requested=domain_id, configured_default=settings.default_domain
                ),
                result=result,
                request_entity=payload.get("entity"),
                domain_spec=domain_spec,
                node_label=node_label,
                shape=bind_shaper(domain_spec, node_label, fallback=shape_graph_fields),
                graph_only=graph_only,
                include_graph_only=include_graph_only,
                graph_only_extra=graph_only_extra,
                undeclared_extra=undeclared_extra,
                # The label `_persist_and_sync` pins the intent's contract with.
                delivery_node_label=persist_payload.get("node_label") or request.object_type,
                confidences=_admitted_confidences(result, field_confidences),
            )
            # EMPTY-CONVERGE: a field set without a value records no intent and
            # sends nothing; the result is persisted and answered exactly as before.
            graph_fields = _writable_graph_fields(
                tenant, entity_id, labelled, domain_spec, node_label
            )
            defer_graph = graph_fields is not None
            if seed_lineage is not None and graph_fields is not None:
                lineage = field_lineage(
                    result, seed_lineage.finding_keys(), graph_fields, payload.get("entity")
                )
        try:
            report = await _persist_and_sync(
                tenant,
                persist_payload,
                result,
                request.object_type,
                graph_sync=False,
                require_persistence=True,
                operation_id=operation_id,
                defer_graph_sync=defer_graph,
                graph_fields=graph_fields,
                graph_origin="converge",
                correlation_id=correlation_id,
                **({"field_lineage": lineage} if lineage is not None else {}),
            )
        except PersistenceRequiredError as exc:
            logger.error(
                "handlers.converge_persistence_failed",
                tenant=tenant,
                entity_id=entity_id,
                error=str(exc),
            )
            # Reported in EnrichResponse semantics: the producer's mapper reads
            # state != "completed" and routes the run to its own degraded
            # handling, leaving the logical operation retryable.
            return _canonical_failure(f"result not durable: {exc}")
        if report.graph_deferred and after_completed is not None:
            after_completed.append(_graph_leg_starter(report.key, settings))

    logger.info(
        "handlers.converge_ok",
        tenant=tenant,
        entity_id=entity_id,
        fields=sorted(result.get("fields", {}).keys()),
        pass_count=result.get("pass_count"),
        state=result.get("state"),
        remaining_s=round(deadline.remaining(), 3),
    )
    return result


def _writable_graph_fields(
    tenant: str,
    entity_id: str | None,
    graph_fields: dict[str, Any],
    domain_spec: Mapping[str, Any] | None,
    node_label: str | None,
) -> dict[str, Any] | None:
    """``graph_fields``, or None when they carry no value (EMPTY-CONVERGE).

    None means the converge records no graph intent; see :func:`_no_fields_to_write`.
    """
    if _no_fields_to_write(tenant, entity_id, graph_fields, domain_spec, node_label):
        return None
    return graph_fields


def _no_fields_to_write(
    tenant: str,
    entity_id: str | None,
    graph_fields: Mapping[str, Any],
    domain_spec: Mapping[str, Any] | None,
    node_label: str | None,
) -> bool:
    """Whether the converge graph leg's final field set carries no value (EMPTY-CONVERGE).

    Empty is :func:`packet_router.carries_row_values` false against the
    endpoint the field set was built for: no declared value, line list or
    extension key, only metadata (``line_provenance``, ``sync_version``,
    companions) and EIE's marks, e.g. after the echo guard suppressed every
    value. Such a field set records no intent: its row would be the identity
    alone. Logged and counted as ``no_fields_to_write``. Not empty: a field set
    holding extension values (``eie:extension_held``, ``eie:line_extension_held``),
    whose intent is their only record.
    """
    from app.engines.packet_router import (
        EXTENSION_HELD,
        LINE_EXTENSION_HELD,
        carries_row_values,
        resolve_graph_sync_contract,
    )

    if graph_fields.get(EXTENSION_HELD) or graph_fields.get(LINE_EXTENSION_HELD):
        # Extension values held while their history was unreadable live only in
        # this intent; pg_store.extension_history reads them back as pending for
        # the next sync, whatever this intent's outcome. The intent is recorded;
        # its row, the identity alone, is refused at the send (identity_only_row).
        return False
    contract = (
        resolve_graph_sync_contract(dict(domain_spec), node_label=node_label)
        if domain_spec
        else None
    )
    if carries_row_values(graph_fields, contract):
        return False
    _GRAPH_WRITE_SKIPPED.add(1, {"tenant": tenant, "reason": NO_FIELDS_TO_WRITE})
    logger.info(
        "converge_graph_write_skipped",
        tenant=tenant,
        entity_id=entity_id,
        node_label=node_label,
        reason=NO_FIELDS_TO_WRITE,
        fix="the converge's final field set carries no value (every value already "
        "settled, or none admitted); no intent is recorded and nothing is sent",
    )
    return True


def _graph_leg_starter(key: str, settings: Any) -> Callable[[], None]:
    """Start the deferred graph leg of `key`, detached; see `schedule_graph_leg`."""

    def start() -> None:
        from app.services.side_effect_coordinator import get_side_effect_coordinator

        get_side_effect_coordinator().schedule_graph_leg(key, settings=settings)

    return start


def _canonical_failure(reason: str) -> dict[str, Any]:
    """A non-completed EnrichResponse — the canonical way to report failure."""
    return EnrichResponse(state="failed", failure_reason=reason).model_dump()


async def _load_domain_convergence_context(
    *,
    domain_id: str | None,
    node_label: str | None,
) -> tuple[dict[str, Any], Any]:
    """Domain hints + inference rules; see `_load_domain_converge_bundle`."""
    hints, rules, _spec, _node = await _load_domain_converge_bundle(
        domain_id=domain_id, node_label=node_label
    )
    return hints, rules


async def _load_domain_converge_bundle(
    *,
    domain_id: str | None,
    node_label: str | None,
    config: DomainEnrichmentConfig | None = None,
) -> tuple[dict[str, Any], Any, dict[str, Any] | None, str | None]:
    """Load optional domain hints + inference rules + the full spec + the node for converge.

    The third element is the effective revision's raw spec, or None when no
    domain resolved; all three come from one `DomainYamlReader.load`. The
    fourth is the node the request addresses (F06): `node_label` when given,
    else the spec's only node; None when a multi-node spec names none or no
    domain resolved. It is the same label the hints were read for.

    An unknown domain converges without inference. A loaded domain's rules come
    from `inference_rules_path`, else the spec's own `inference_rules`; they are
    returned unvalidated — InferenceBridge accepts the set whole or reports it refused.

    The enrichment hints are the named node's. With no `node_label`, they are
    the spec's only node's; a multi-node spec with no named node yields no hints
    (logged), never a hard-coded label the spec may not define (#238).

    A relative `inference_rules_path` resolves against the directory of the
    spec file that declared it, so a spec loads the same rules whatever the
    process working directory is (#242); an absolute path is unambiguous. A
    referenced file that is missing or unreadable is returned as its error text:
    InferenceBridge refuses any non-list rule set, so the response reports
    `invalid_rules`, and the warning logged here names the path and the cause. A
    declared rule set that failed to load must not read like a domain that
    declared none.
    """
    domain_hints: dict[str, Any] = {}
    inference_rules: Any = []
    if not domain_id or not _domain_reader:
        return domain_hints, inference_rules, None, None

    # Resolve once: pointer publication between two reads must never pair old
    # enrichment hints with a different revision's rules.
    # A v2 request hands in the revision it was pinned against: no second read.
    try:
        config = config if config is not None else _domain_reader.load(domain_id)
    except DomainPublicationError:
        raise
    except (FileNotFoundError, ValueError, OSError, yaml.YAMLError) as exc:
        if _domain_reader.require_published:
            raise
        logger.warning(
            "handlers.converge_domain_load_failed",
            domain_id=domain_id,
            error=str(exc),
        )
        return domain_hints, inference_rules, None, None
    node = node_label or default_node_label(config)
    domain_hints = _node_hints(config, domain_id, node)
    logger.info(
        "handlers.converge_effective_revision",
        domain_id=domain_id,
        version=config.version,
        source_sha256=config.source_sha256,
        approval_ref=config.approval_ref,
    )

    if config.inference_rules_path:
        inference_rules = await _load_referenced_rules(config, domain_id)
    else:
        inference_rules = config.raw_spec.get("inference_rules") or []

    return domain_hints, inference_rules, config.raw_spec or None, node


def _node_hints(
    config: DomainEnrichmentConfig, domain_id: str, node_label: str | None
) -> dict[str, Any]:
    """The named node's hints; with no name, the spec's only node's (#238)."""
    label = node_label or default_node_label(config)
    if label is None:
        logger.warning(
            "handlers.converge_node_label_ambiguous",
            domain_id=domain_id,
            nodes=sorted(config.node_schemas),
        )
        return {}
    return enrichment_hints_for(config, label)


async def _load_referenced_rules(config: DomainEnrichmentConfig, domain_id: str) -> Any:
    """Read a spec's `inference_rules_path`, resolved against the spec's directory (#242).

    A file that cannot be read or parsed is returned as its error text, so
    InferenceBridge reports `invalid_rules` naming the path.
    """
    from pathlib import Path

    rules_path = Path(str(config.inference_rules_path))
    if not rules_path.is_absolute() and config.source_dir:
        rules_path = Path(config.source_dir) / rules_path
    try:
        async with aiofiles.open(rules_path) as f:
            content = await f.read()
        return _rules_section(parse_native_yaml(content))
    except (OSError, yaml.YAMLError) as exc:
        logger.warning(
            "handlers.converge_inference_rules_unreadable",
            domain_id=domain_id,
            path=str(rules_path.resolve()),
            error=str(exc),
        )
        return f"inference_rules_path {rules_path.resolve()} could not be loaded: {exc}"


def _rules_section(document: Any) -> Any:
    """A referenced rules file is a YAML document with an `inference_rules` section.

    That is `rule_loader.load_rules`'s contract. A bare list is also accepted.
    Anything else is passed through so InferenceBridge reports it refused.
    """
    if isinstance(document, dict) and "inference_rules" in document:
        return document["inference_rules"]
    return document or []


async def handle_discover(
    tenant: str, payload: dict[str, Any], packet: Any = None
) -> dict[str, Any]:
    """SDK handler for action='discover'; its one enrichment is bounded as `enrich` is.

    `POST /api/v1/discover` calls it without a packet. No caller's timer is known
    there, so that route has no limit, like the other HTTP routes.
    """
    settings = get_settings()
    request = EnrichRequest.model_validate(payload)
    if packet is None:
        response = await enrich_entity(
            request, settings, _kb, _idem, idempotency_scope=tenant_scope(tenant)
        )
    else:
        budget = effective_budget_seconds(packet_timeout_ms(packet))
        response = await _bounded_enrich(tenant, request, settings, Deadline.start(budget))

    current_schema = payload.get("current_schema", {})
    version = payload.get("schema_version", "0.1.0-seed")
    engine = SchemaDiscoveryEngine(current_schema=current_schema, version=version)
    proposal = engine.analyze(
        enriched_fields=response.fields or {},
        inferred_fields={},
        confidence_map=dict.fromkeys(response.fields or {}, response.confidence),
    )
    return {
        "enrichment": response.model_dump(),
        "schema_proposal": {
            "current_version": proposal.current_version,
            "proposed_version": proposal.proposed_version,
            "stage": proposal.stage,
            "new_properties": [
                {
                    "name": p.name,
                    "type": p.field_type,
                    "discovered_by": p.discovered_by,
                    "confidence": p.discovery_confidence,
                }
                for p in proposal.new_properties
            ],
            "proposed_gates": proposal.proposed_gates,
        },
    }


async def handle_writeback(
    tenant: str,
    payload: dict[str, Any],
    packet: Any | None = None,
) -> dict[str, Any]:
    """Refuse CRM mutation until the protected trusted-context seam is installed.

    U00 established that this revision has no authoritative tenant-to-connector
    binding, record/field-bound human approval source, or durable CRM operation
    journal. The SDK supplies ``tenant`` and may supply ``packet``, but neither
    may be treated as a source for any missing approval or credential context.
    In particular, this handler deliberately ignores caller-supplied CRM type,
    credentials, mapping path, tenant, policy flags, and approval references.
    """
    del tenant, payload, packet
    logger.warning("writeback_refused_trusted_context_unavailable")
    return {
        "success": False,
        "status": "disabled",
        "record_id": "",
        "attempted_fields": [],
        "fields_written": [],
        "skipped_fields": [],
        "error": "writeback_disabled_pending_trusted_context_and_durable_journal",
        "provider_ack": None,
        "reconciliation_state": None,
    }


def get_handler_map() -> dict[str, Any]:
    # PREVIEW-01: `simulate` is not an action. The demo fixture that served it
    # (app/services/simulation_bridge.py, handle_simulate) was retired after N14.
    # The sweep handlers import this module lazily, so this import stays local.
    from .observed_association_ingest import handle_observed_association_ingest
    from .sweep_handlers import handle_enrichment_sweep, handle_enrichment_sweep_results

    return {
        "enrich": handle_enrich,
        "enrichbatch": handle_enrichbatch,
        "converge": handle_converge,
        "discover": handle_discover,
        "writeback": handle_writeback,
        "enrichment-sweep": handle_enrichment_sweep,
        "enrichment-sweep-results": handle_enrichment_sweep_results,
        "observed-association-ingest": handle_observed_association_ingest,
    }

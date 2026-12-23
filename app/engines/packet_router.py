"""
app/engines/packet_router.py

Gate-routed transport router for inter-node constellation communication.

Every packet leaves through the one EIE Gate client
(``app.services.gate_client``) and is addressed to Gate; Gate resolves the
destination by action. EIE never names a peer.

Seam contract (seam audit 2026-09-02):

* ``notify_graph_sync`` speaks Cognitive.Engine.Graphs' executable ``sync``
  contract -- ``{"entity_type": <sync endpoint>, "batch": [row, ...]}`` where
  each row carries the endpoint's id property -- instead of the retired
  ``graph-sync`` dialect that no node owned and no Gate route resolved.
  ``score-invalidate`` is not dispatched: Gate does not own that action
  (non-canonical; no node is registered), so there is no acknowledgment to
  record and this router does not send it.
* Typed rows (owner decision 2026-11-11): the row schema an endpoint accepts is
  the tenant spec's declared types -- the target node's properties that are not
  ``evidenceonly``, its childsync fields included (``app.engines.spec_types``).
  :func:`project_graph_sync_row` builds every row from that declaration and
  encodes each value by its declared type (a ``list<map>`` is a list of maps,
  never a JSON string); a value that does not match its declaration refuses the
  row before anything is sent; an undeclared field is dropped and counted. CEG
  validates the same rows against its own tenant spec at ingress.
* Ref namespace: an endpoint that declares ``refnamespace`` writes only ids that
  are graph refs ``<namespace>:<id>`` (:func:`graph_ref_defect`, CEG's rule). A
  row whose id is not one is refused at the one send, never sent: CEG refuses
  it every time. An endpoint that declares none is unconstrained.
* GRAPH-IDENT-02: the endpoint and its id property are read per tenant from
  the tenant's own spec (tenant id == domain spec id: ``domains/<tenant>/spec.yaml``
  ``sync.endpoints[]``, CEG's owner-native ``path`` / ``targetnode`` /
  ``idproperty`` keys) -- the spec CEG loads to validate the same sync --
  never from a process-global constant or the payload's ``domain``. A tenant
  whose spec declares no resolvable endpoint falls back to the clearly labeled
  ``Settings.graph_sync_*`` pair when it is set (empty by default), and is
  otherwise skipped (fail closed: nothing is sent, a warning names it).
* Retry ownership for EIE-originated side effects lives HERE, once. Gate
  attempts every seam action exactly once (Gate replay_safety), so a retry
  below is the only retry. A retry is only taken when it cannot multiply a
  domain effect: Gate unreachable (nothing executed), or a timeout / 5xx on a
  packet that carries a stable idempotency key (Gate answers the duplicate from
  its keyed cache once the first attempt completed).
* One deadline per attempt; an operation is at most ``_MAX_ATTEMPTS`` attempts.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import TYPE_CHECKING, Any

import structlog
import yaml
from constellation_node_sdk.gate import (
    GateClientError,
    GateConnectionError,
    GateHTTPError,
    GateTimeoutError,
)
from opentelemetry import metrics

from app.engines import relationship_withdrawal_wire as relwire
from app.engines import retraction_wire as wire
from app.engines.domain_yaml_reader import DomainPublicationError, DomainYamlReader
from app.engines.spec_types import (
    TypeDefect,
    encode_value,
    is_container,
    row_properties,
    value_defects,
)
from app.engines.sync_field_set import (
    COMPANION_STATE,
    CONFIDENCE_SUFFIX,
    CONFLICT_SUFFIX,
    ENRICHED,
    LINE_PROVENANCE,
    MARKER_STATE,
    MARKER_STATES,
    ROW_PROVENANCE_SUFFIX,
    STATE_SUFFIX,
    SYNC_VERSION,
    as_confidence,
    conflict_property,
    full_mode,
    provenance_properties,
    provenance_property,
    state_property,
    valid_conflict_block,
)

if TYPE_CHECKING:
    from app.engines.observed_association_contract import ObservedRelationshipContract
from app.services.gate_client import build_gate_client

logger = structlog.get_logger("packet_router")

#: Lane L5-GUARD: rows deferred because their tenant's two-writer contract is
#: not proven live, per tenant with the reason (no-op without a meter provider).
_GRAPH_SYNC_DEFERRED = metrics.get_meter("eie.graph_sync").create_counter(
    "eie_graph_sync_deferred_total",
    unit="1",
    description="Graph-sync rows deferred, per tenant, reason and cause",
)

# Per-attempt operation budget. Graph sync runs inside EIE's own inbound budget
# when triggered by a Gate-dispatched `enrich`, so it must stay well under the
# node cap EIE advertises (25 s): two attempts plus backoff fit inside it.
_ROUTE_TIMEOUT = 10.0
_MAX_ATTEMPTS = 2
_BACKOFF_BASE_SECONDS = 1.0

# Where a resolved graph-sync contract came from. Logged on every resolution so
# a fallback never passes for a spec-declared endpoint.
GRAPH_SYNC_SOURCE_DOMAIN_SPEC = "domain_spec"
GRAPH_SYNC_SOURCE_SETTINGS_FALLBACK = "settings_fallback"
_NO_CONTRACT_FIX = (
    "declare sync.endpoints[] in the domain spec, or set GRAPH_SYNC_ENTITY_TYPE "
    "and GRAPH_SYNC_ID_PROPERTY as the labeled fallback"
)


@dataclass(frozen=True, slots=True)
class GraphSyncContract:
    """The CEG ``sync`` endpoint one domain's enriched rows are addressed to.

    ``entity_type`` is the endpoint's path suffix (what CEG's sync handler keys
    on) and ``id_property`` the row key that endpoint merges on. ``row_schema``
    is the endpoint's typed row contract read from the tenant spec: the target
    node's declarations that ride a sync row (``spec_types.row_properties``).
    None means the spec declares no row for this endpoint -- the settings
    fallback, or a target node the spec's ontology does not declare -- and no
    row can be sent to it.
    """

    entity_type: str
    id_property: str
    source: str
    row_schema: dict[str, dict[str, Any]] | None = field(default=None, compare=False, repr=False)
    # The ontology node the endpoint writes (``targetnode``); None for the
    # settings fallback. Part of the pinned contract digest (A2).
    target_node: str | None = field(default=None, compare=False)
    # ``(field, edgeidentity)`` of each childsync entry that declares the key
    # its line items carry their edge identity in. Empty when none declares it
    # (every shipped spec today): the projection is then unchanged. In the
    # pinned contract digest only when non-empty, so existing pins stay valid.
    child_identities: tuple[tuple[str, str], ...] = field(default=(), compare=False)
    # The endpoint's declared ``refnamespace``; None when it declares none (the
    # id is then unconstrained, as in CEG). Not in the pinned contract digest:
    # the id is checked at every send against the namespace declared then
    # (:func:`graph_ref_defect`), so existing pins stay valid.
    ref_namespace: str | None = field(default=None, compare=False)


@dataclass(frozen=True, slots=True)
class GraphSyncRowProjection:
    """One enriched entity projected onto its endpoint's typed row contract.

    ``row`` is None when the row is refused; ``defects`` then names every field,
    its declared type and the actual type. ``dropped`` lists the fields that are
    not declared for the row (never sent).
    """

    row: dict[str, Any] | None
    defects: tuple[TypeDefect, ...] = ()
    dropped: tuple[str, ...] = ()
    unkeyed: tuple[tuple[str, int], ...] = ()
    """``(field, count)`` of line items dropped for lacking their declared edge identity."""
    extensions: tuple[str, ...] = ()
    """A2 extension keys sent flat on the row (lane L10-b)."""
    extensions_pending: tuple[str, ...] = ()
    """Extension keys not sent because CEG support is not yet seen or the row is not enriched.

    They stay in the durable intent and a later sync carries them.
    """
    extensions_overflow: tuple[str, ...] = ()
    """Extension keys over the 32-key bound, in name order (not sent)."""
    extensions_rejected: tuple[tuple[str, str], ...] = ()
    """``(key, defect)`` of extension keys outside A2's bounds (never sent)."""
    extensions_by_item: tuple[str, ...] = ()
    """Lane L10-b2: each line-item key sent, per item: ``<field>[<identity>].<key>``."""
    identity_only: bool = False
    """Lane EMPTY-CONVERGE: ``row`` carries nothing but the identity (and its metadata).

    The projection still returns it (L5-GUARD's projection contract is
    unchanged); :meth:`PacketRouter.notify_graph_sync`, the one send of an
    entity row, refuses it before any probe or send.
    """
    withheld: tuple[str, ...] = ()
    """Shared fields (and their companions) held back by the two-writer guard (L5-GUARD).

    Not sent while the tenant's contract is unproven; the durable intent keeps them.
    """


def _ontology_labels(domain_spec: dict[str, Any]) -> set[str]:
    """Node labels the domain's own ontology declares, in either spec shape."""
    ontology = domain_spec.get("ontology")
    if not isinstance(ontology, dict):
        return set()
    nodes = ontology.get("nodes", ontology.get("entities", []))
    if isinstance(nodes, dict):
        return {str(k) for k in nodes}
    if isinstance(nodes, list):
        return {
            str(n["label"])
            for n in nodes
            if isinstance(n, dict) and isinstance(n.get("label"), str)
        }
    return set()


def _usable_sync_endpoints(domain_spec: dict[str, Any]) -> list[tuple[str, str, str | None]]:
    """``(entity_type, id_property, targetnode)`` for each endpoint that has both keys."""
    sync = domain_spec.get("sync")
    endpoints = sync.get("endpoints") if isinstance(sync, dict) else None
    if not isinstance(endpoints, list):
        return []
    usable: list[tuple[str, str, str | None]] = []
    for endpoint in endpoints:
        if not isinstance(endpoint, dict):
            continue
        path = endpoint.get("path")
        id_property = endpoint.get("idproperty")
        if not isinstance(path, str) or not isinstance(id_property, str):
            continue
        entity_type = path.rstrip("/").rsplit("/", 1)[-1]
        if not entity_type or not id_property:
            continue
        target = endpoint.get("targetnode")
        usable.append((entity_type, id_property, target if isinstance(target, str) else None))
    return usable


def _chosen_endpoint(
    domain_spec: dict[str, Any], entity_type: str, id_property: str, target: str | None
) -> dict[str, Any] | None:
    """The first ``sync.endpoints[]`` entry with this entity type, id property and target node."""
    sync = domain_spec.get("sync")
    endpoints = sync.get("endpoints") if isinstance(sync, dict) else None
    for endpoint in endpoints if isinstance(endpoints, list) else []:
        if not isinstance(endpoint, dict) or endpoint.get("idproperty") != id_property:
            continue
        path = endpoint.get("path")
        if not isinstance(path, str) or path.rstrip("/").rsplit("/", 1)[-1] != entity_type:
            continue
        if (
            endpoint.get("targetnode") if isinstance(endpoint.get("targetnode"), str) else None
        ) != target:
            continue
        return endpoint
    return None


def _child_identities(
    domain_spec: dict[str, Any], entity_type: str, id_property: str, target: str | None
) -> tuple[tuple[str, str], ...]:
    """``(field, edgeidentity)`` of the chosen endpoint's childsync entries that declare one."""
    endpoint = _chosen_endpoint(domain_spec, entity_type, id_property, target)
    children = endpoint.get("childsync") if endpoint is not None else None
    return tuple(
        (child["field"], child["edgeidentity"])
        for child in (children if isinstance(children, list) else [])
        if isinstance(child, dict)
        and isinstance(child.get("field"), str)
        and isinstance(child.get("edgeidentity"), str)
        and child["edgeidentity"].strip()
    )


def _ref_namespace(
    domain_spec: dict[str, Any], entity_type: str, id_property: str, target: str | None
) -> str | None:
    """The chosen endpoint's declared ``refnamespace``; None when it declares none.

    Only a non-empty string is a declaration. Publication refuses any other
    value (``domain_spec_schema._sync_mapping``), as CEG's spec loader does.
    """
    endpoint = _chosen_endpoint(domain_spec, entity_type, id_property, target)
    namespace = endpoint.get("refnamespace") if endpoint is not None else None
    return namespace if isinstance(namespace, str) and namespace else None


def resolve_graph_sync_contract(
    domain_spec: dict[str, Any],
    *,
    node_label: str | None = None,
) -> GraphSyncContract | None:
    """Pick the CEG sync endpoint a domain's enriched entity rows belong to.

    Reads ``sync.endpoints[]`` exactly as CEG's ``SyncEndpointSpec`` declares it
    (``path``, ``targetnode``, ``idproperty``); CEG resolves ``entity_type`` as
    the last path segment, so that is what is returned. Selection, in order:

    1. ``node_label`` given and exactly one endpoint's ``targetnode`` is that
       label -> that endpoint;
    2. exactly one usable endpoint -> that endpoint (a single declared
       endpoint is the domain's sync target whatever the caller's label is:
       an `object_type` such as ``Account`` is a CRM object, not a node label);
    3. NO ``node_label`` given and exactly one endpoint whose ``targetnode``
       is a label of this domain's own ontology -> that endpoint.

    Anything else -- no ``sync`` section, no endpoint with both a path and an
    id property, several candidates none of which the label or the ontology
    singles out, or an explicit ``node_label`` that no endpoint among several
    targets -- is ``None``. Rule 3 does not override a label the caller
    supplied: that label names an entity type the spec does not declare, and
    the ontology's endpoint belongs to another one. The caller distinguishes
    "declares none" from "declares several, ambiguous" with
    :func:`_usable_sync_endpoints`; this function never guesses.
    """
    usable = _usable_sync_endpoints(domain_spec)
    if not usable:
        return None
    chosen = [c for c in usable if node_label and c[2] == node_label]
    if len(chosen) != 1:
        if len(usable) == 1:
            chosen = usable
        elif not node_label:
            labels = _ontology_labels(domain_spec)
            chosen = [c for c in usable if c[2] in labels]
    if len(chosen) != 1:
        return None
    entity_type, id_property, target = chosen[0]
    return GraphSyncContract(
        entity_type=entity_type,
        id_property=id_property,
        source=GRAPH_SYNC_SOURCE_DOMAIN_SPEC,
        row_schema=row_properties(domain_spec, target) if target else None,
        target_node=target,
        child_identities=_child_identities(domain_spec, entity_type, id_property, target),
        ref_namespace=_ref_namespace(domain_spec, entity_type, id_property, target),
    )


class NodeTarget(StrEnum):
    """Logical target names kept for call-site readability and logs only.

    Routing authority is Gate's: the *action* selects the destination. A target
    here never becomes a URL.
    """

    GRAPH = "graph"
    SCORE = "score"
    ROUTE = "route"
    SIGNAL = "signal"
    FORECAST = "forecast"
    HANDOFF = "handoff"


class NodeUnreachableError(Exception):
    """Raised when the Gate-routed operation could not be completed."""


class NodeOperationFailedError(NodeUnreachableError):
    """Gate completed the round trip, but the owning node answered a ``failure`` packet.

    The SDK runtime turns a handler exception into a ``failure`` packet (Gate_SDK
    ``create_error_transport_packet``) and Gate relays it with HTTP 200, so the
    client never sees a transport error. Gate itself refuses to cache such an
    answer (``_is_terminal_success``, SEAM-013); EIE applies the same reading.
    Subclasses ``NodeUnreachableError`` so every existing "could not be
    completed" handler keeps working.

    ``error`` is the failure packet's payload ``error`` exactly as relayed (Gate
    SDK ``create_error_transport_packet``), or None when it carries none. Entity
    sync reads it in one place only: :func:`graph_sync_failure_kind`.
    """

    def __init__(self, message: str, *, error: Any = None) -> None:
        super().__init__(message)
        self.error = error


class GraphSyncOutcomeKind(StrEnum):
    """How one entity ``sync`` attempt ended, for the caller's retry decision.

    * ``ACKNOWLEDGED`` -- CEG confirmed this row at this endpoint.
    * ``RETRYABLE`` -- not confirmed, and the same pinned input may be sent
      again: Gate unavailable, a timeout or 5xx, a worker ``failure`` packet,
      an answer that does not confirm this row (wrong count or endpoint,
      malformed). The graph may or may not hold the row; a replay of
      the same row is a ``MERGE`` on the same id with the same idempotency key.
    * ``REFUSED`` -- the same input can never succeed: no endpoint resolves,
      the endpoint's row contract changed since the input was pinned, a value
      does not match its declared type, the id is not a graph ref in the
      endpoint's declared namespace, CEG rejected the batch in full, or Gate
      refused the packet itself (a 4xx other than those below). Terminal:
      sending the same input again cannot succeed.
    * ``DEFERRED`` -- lane L5-GUARD: the tenant's CEG two-writer contract is not
      proven live (reason ``contract_unproven``), so the row's shared fields
      were held back or CEG refused it as not live; or Gate refused EIE's
      permission or route (401, 403, 404; reason ``gate_refused:*``), which an
      operator can restore. Neither a failed attempt nor terminal: the durable
      intent keeps the full field set and is replayed once the tenant is live,
      or once Gate admits the tenant's sync again (graph_sync_intents.md
      *Two-writer guard*, *Gate refusals*).
    """

    ACKNOWLEDGED = "acknowledged"
    RETRYABLE = "retryable"
    REFUSED = "refused"
    DEFERRED = "deferred"


#: Lane L5-GUARD: the outcome reason of a row held back because its tenant's
#: two-writer contract is not proven live.
GRAPH_SYNC_CONTRACT_UNPROVEN = "contract_unproven"
#: The outcome reason of a row Gate refused with an HTTP 4xx:
#: ``gate_refused:<status>`` plus ``:<code>`` when Gate named one.
GRAPH_SYNC_GATE_REFUSED = "gate_refused"
#: Gate statuses that refuse EIE's authority or route, never the row: an operator
#: restores them, so the row is held (DEFERRED) without spending an attempt.
_GATE_RESTORABLE_STATUSES = frozenset({401, 403, 404})
#: Lane EMPTY-CONVERGE: the outcome reason of a row refused because it would
#: carry nothing but the identity (graph_sync_intents.md *Empty field set*). On a
#: flags-off CEG such a row creates a stub node; on Enterprise it fails the
#: required-property constraints for a subject CEG has not seen.
GRAPH_SYNC_IDENTITY_ONLY_ROW = "identity_only_row"
#: The outcome reason of a row refused because its id is not a graph ref in the
#: namespace its endpoint declares (``sync.endpoints[].refnamespace``). The row
#: is never sent: CEG refuses such an id on that endpoint every time.
GRAPH_SYNC_ID_OUTSIDE_REF_NAMESPACE = "id_outside_ref_namespace"
#: CEG's bound on a graph ref (Cognitive.Engine.Graphs
#: ``engine/sync/generator.py`` ``MAX_GRAPH_REF_LENGTH``).
GRAPH_REF_MAX_LENGTH = 256
#: CEG's refusal of an enriched batch while its two-writer contract is not live
#: (CEG guard, default on): the failure packet's payload ``error``, frozen. The
#: one worker class name entity sync reads (GAR A5 carve-out, see
#: :func:`graph_sync_failure_kind`).
TWO_WRITER_CONTRACT_NOT_LIVE = "TwoWriterContractNotLiveError"


def graph_ref_defect(value: Any, namespace: str) -> str | None:
    """Why ``value`` is not a graph ref ``<namespace>:<id>``, else None.

    CEG's rule for a node id on an endpoint that declares ``refnamespace``
    (Cognitive.Engine.Graphs ``engine/sync/generator.py`` ``_ref_defect``): a
    string of at most :data:`GRAPH_REF_MAX_LENGTH` characters that starts with
    ``<namespace>:``, has a non-empty remainder and holds no whitespace. The
    defect names the namespace and the rule, never the value.
    """
    if (
        not isinstance(value, str)
        or len(value) > GRAPH_REF_MAX_LENGTH
        or not value.startswith(f"{namespace}:")
        or not value[len(namespace) + 1 :]
        or any(char.isspace() for char in value)
    ):
        return (
            f"not a graph ref {namespace}:<id> "
            f"(a string, max {GRAPH_REF_MAX_LENGTH} chars, no whitespace)"
        )
    return None


@dataclass(frozen=True, slots=True)
class GraphSyncOutcome:
    """Typed outcome of one ``notify_graph_sync`` attempt; ``ack`` only when acknowledged."""

    kind: GraphSyncOutcomeKind
    reason: str
    ack: dict[str, Any] | None = None
    retried: bool = False
    """True when the transport retried within this attempt: an earlier request may still land."""
    captured_keys: tuple[str, ...] = ()
    """Keys CEG reported captured (``l9.ceg.sync-ack/v1.1`` ``extensions.captured``), sorted.

    Exposed as evidence that CEG supports extension capture; nothing in this
    module acts on them. Empty without a well-formed v1.1 extensions block.
    """


@dataclass(frozen=True, slots=True)
class GraphSyncPin:
    """The endpoint a graph intent is pinned to when its result commits."""

    entity_type: str
    contract_digest: str
    cartridge_revision: str | None = None


def graph_sync_contract_digest(contract: GraphSyncContract) -> str:
    """Digest of an endpoint contract: entity type, id property, target node, row schema."""
    material = json.dumps(
        {
            "entity_type": contract.entity_type,
            "id_property": contract.id_property,
            "target_node": contract.target_node,
            "row_schema": contract.row_schema,
            # Only when declared: a contract without line identities keeps its digest.
            **(
                {"child_identities": [list(c) for c in contract.child_identities]}
                if contract.child_identities
                else {}
            ),
        },
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(material.encode()).hexdigest()


def _rejected_in_full(ack: Any, entity_type: str) -> bool:
    """CEG refused this batch at this endpoint and wrote none of it.

    Only then is the same row refused again. A rejection naming another
    endpoint, or any count other than an integer 0, is not this request's
    answer and stays retryable.
    """
    synced = ack.get("synced_count") if isinstance(ack, dict) else None
    return (
        isinstance(ack, dict)
        and ack.get("status") == "all_rejected"
        and ack.get("entity_type") == entity_type
        and isinstance(synced, int)
        and not isinstance(synced, bool)
        and synced == 0
    )


def _unconfirmed_outcome(ack: Any, entity_type: str) -> tuple[GraphSyncOutcomeKind, str]:
    """Classify an answer that did not acknowledge the row: refused or retryable."""
    if _rejected_in_full(ack, entity_type):
        return GraphSyncOutcomeKind.REFUSED, "all_rejected"
    if _rows_rejected(ack, entity_type):
        return GraphSyncOutcomeKind.REFUSED, "rows_rejected"
    return GraphSyncOutcomeKind.RETRYABLE, "unacknowledged"


def graph_sync_failure_kind(exc: NodeUnreachableError) -> GraphSyncOutcomeKind:
    """Classify a failed entity ``sync`` route on Gate-client transport signals only.

    Unreachable, timed out, 5xx, any other status the SDK marks ``retryable``
    (408, 429), a worker ``failure`` packet: retryable (bounded by the caller).
    A Gate 401, 403 or 404 refuses EIE's authority or route, not the row:
    deferred until Gate admits the tenant's sync again. Any other Gate 4xx or
    client error: refused -- the same packet would be refused the same way. The
    worker's own error vocabulary is never read (GAR A5), with one exception.

    The exception (lane L5-GUARD): a failure packet whose payload ``error`` is
    exactly ``"TwoWriterContractNotLiveError"`` (:data:`TWO_WRITER_CONTRACT_NOT_LIVE`)
    is deferred, never retried: CEG refused an enriched batch because its
    two-writer contract is not live, and the same row would be refused again
    until it is. Only ``error`` is compared, by equality; the ``message`` and
    any substring are never read. It is the only worker class name entity sync
    reads; its precedent is the relationship path's observed-association class
    name (:data:`CEG_OBSERVED_ASSOCIATION_REJECTED`).
    """
    if isinstance(exc, NodeOperationFailedError):
        if exc.error == TWO_WRITER_CONTRACT_NOT_LIVE:
            return GraphSyncOutcomeKind.DEFERRED
        return GraphSyncOutcomeKind.RETRYABLE
    cause = exc.__cause__
    if isinstance(cause, GateConnectionError | GateTimeoutError):
        return GraphSyncOutcomeKind.RETRYABLE
    if isinstance(cause, GateHTTPError):
        if cause.retryable or cause.is_server_error:
            return GraphSyncOutcomeKind.RETRYABLE
        if cause.status_code in _GATE_RESTORABLE_STATUSES:
            return GraphSyncOutcomeKind.DEFERRED
    return GraphSyncOutcomeKind.REFUSED


def _route_failure_reason(exc: NodeUnreachableError) -> str:
    """The outcome reason of a failed route: Gate's own status and code for a 4xx."""
    cause = exc.__cause__
    if isinstance(cause, GateHTTPError) and cause.is_client_error:
        code = f":{escape_ack_reason(cause.code)}" if cause.code else ""
        return f"{GRAPH_SYNC_GATE_REFUSED}:{cause.status_code}{code}"
    return f"route:{type(exc).__name__}"


def _is_failure_packet(packet: Any) -> bool:
    """Gate's terminal-success predicate, read from transport-level signals only.

    A ``failure`` packet type, or a response hop whose status is ``failed``,
    means the operation did not complete — whatever the payload says.
    """
    if getattr(packet.header, "packet_type", None) == "failure":
        return True
    for hop in reversed(getattr(packet, "hop_trace", ()) or ()):
        if getattr(hop, "direction", None) == "response":
            return bool(getattr(hop, "status", None) == "failed")
    return False


def graph_sync_acknowledged(
    ack: Any,
    *,
    entity_type: str | None = None,
    expected_count: int | None = None,
) -> bool:
    """Whether ``ack`` is CEG's confirmation of the intended ``sync`` operation.

    Authoritative contract (Cognitive.Engine.Graphs ``engine/handlers.py``
    ``handle_sync``): success is ``{"status": "success", "entity_type": <endpoint>,
    "synced_count": len(batch)}``; a batch rejected in full answers
    ``{"status": "all_rejected", "synced_count": 0, ...}``; a handler exception
    never reaches the payload as a status — it becomes a ``failure`` packet.

    Anything else — ``None``, a non-mapping, a missing or non-success status, a
    non-positive ``synced_count``, a ``synced_count`` other than
    ``expected_count`` when the caller knows its batch size, a
    ``rejected_count`` that is present and not 0 (A1 matrix F-A1-01: a node ack
    carries no created/replayed counts, and a row CEG rejected is never read as
    synchronized), or an acknowledgment for a different endpoint — is NOT a
    synchronization. The graph may or may not hold the row; the caller must not
    record it as synced.
    """
    if not isinstance(ack, dict):
        return False
    if ack.get("status") != "success":
        return False
    synced = ack.get("synced_count")
    if isinstance(synced, bool) or not isinstance(synced, int) or synced < 1:
        return False
    if expected_count is not None and synced != expected_count:
        return False
    if "rejected_count" in ack and not _is_int(ack["rejected_count"], 0):
        return False
    return not (entity_type is not None and ack.get("entity_type") != entity_type)


def _is_int(value: Any, expected: int | None = None) -> bool:
    """An int (never a bool), equal to ``expected`` when one is given."""
    if isinstance(value, bool) or not isinstance(value, int):
        return False
    return expected is None or value == expected


def _rows_rejected(ack: Any, entity_type: str) -> bool:
    """A success answer for this endpoint that names rows CEG rejected (F-A1-01).

    CEG validated those rows against its own tenant spec and refused them; the
    same pinned input is refused again, so it is terminal, never retried.
    """
    return (
        isinstance(ack, dict)
        and ack.get("status") == "success"
        and ack.get("entity_type") == entity_type
        and _is_int(ack.get("rejected_count"))
        and ack["rejected_count"] > 0
    )


# ── CEG sync result rows (l9.ceg.sync-ack/v1, FROZEN two-writer contract v1) ──
#
# With ``ack_schema`` present, CEG's sync result names, per row that is not a
# plain success, whether it was refused (must be fixed and resent, never a blind
# retry) or stale (a newer own write already holds the node: drop it). An ack
# without ``ack_schema`` is classified exactly as before (CEG flag
# ``sync_writer_scoped_line_delete_enabled`` defaults False).

SYNC_ACK_SCHEMA_V1 = "l9.ceg.sync-ack/v1"
SYNC_ACK_MAX_ROWS = 100
#: The v1 ``refused`` reasons (FROZEN two-writer contract v1). A refused row
#: with any other non-empty reason is still refused (A2: "v1 consumers must
#: treat an unknown reason as a refusal"); these are the reasons EIE names.
SYNC_ACK_REFUSED_REASONS = frozenset(
    {
        "line_provenance_absent",
        "line_provenance_invalid",
        "line_provenance_mismatch",
        "item_provenance_absent",
        "line_id_absent",
        "node_provenance_not_observed",
        "line_provenance_not_permitted_for_node",
        "writer_node_unmapped",
    }
)
#: Addendum A2 (``l9.ceg.sync-ack/v1.1``) refusal reasons.
SYNC_ACK_EXTENSION_PROPERTY_REJECTED = "extension_property_rejected"
SYNC_ACK_CONFIDENCE_INVALID = "confidence_invalid"
SYNC_ACK_V1_1_REFUSED_REASONS = frozenset(
    {SYNC_ACK_EXTENSION_PROPERTY_REJECTED, SYNC_ACK_CONFIDENCE_INVALID}
)
#: Every refusal reason EIE knows by name; any other is refused and logged verbatim.
SYNC_ACK_KNOWN_REFUSED_REASONS = SYNC_ACK_REFUSED_REASONS | SYNC_ACK_V1_1_REFUSED_REASONS
SYNC_ACK_EXTENSIONS_V1_1 = "l9.ceg.sync-ack/v1.1"
SYNC_ACK_STALE_REASON = "stale_sync_version"
SYNC_ACK_WRITER_NODE_UNMAPPED = "writer_node_unmapped"
_SYNC_ACK_ROW_KEYS = frozenset({"id", "outcome", "reason", "stored_version", "incoming_version"})
#: Addendum A3 (M-A3): the exact top-level member set of a v1 / v1.1 ack. These
#: sets decide only which members are permitted; row classification is unchanged.
#: The v1 block members.
SYNC_ACK_CORE_MEMBERS = frozenset({"ack_schema", "rows", "rows_truncated", "lines"})
#: Legacy summary members an ack may also carry; the parser permits them. Row
#: classification is unchanged: ``sync_ack_row_outcome`` still reads
#: ``entity_type`` and, for a row the ack does not list, the success summary
#: (``status``, ``synced_count``, ``rejected_count``) exactly as before.
SYNC_ACK_LEGACY_SUMMARY_MEMBERS = frozenset(
    {
        "status",
        "entity_type",
        "synced_count",
        "stale_count",
        "undeclared_properties",
        "unmatched_count",
        "rejected_count",
    }
)
#: A2 member names, permitted whatever their values: an unknown ``ack_extensions``
#: version or a malformed ``extensions`` block is logged and ignored (L5-D2).
SYNC_ACK_EXTENSION_MEMBERS = frozenset({"ack_extensions", "extensions"})
#: Not a CEG member: :meth:`PacketRouter.route` annotates every answer with the
#: transport header's ``packet_id`` (overwriting any member of that name), so
#: the A3 check never sees a CEG-sent ``packet_id`` and must not refuse EIE's own.
_SYNC_ACK_LOCAL_ANNOTATIONS = frozenset({"packet_id"})
_SYNC_ACK_PERMITTED_MEMBERS = (
    SYNC_ACK_CORE_MEMBERS
    | SYNC_ACK_LEGACY_SUMMARY_MEMBERS
    | SYNC_ACK_EXTENSION_MEMBERS
    | _SYNC_ACK_LOCAL_ANNOTATIONS
)
_WRITER_NODE_UNMAPPED_FIX = (
    "CEG has no node mapping for this writer: add EIE's writer node to CEG's "
    "deployment configuration (two-writer contract v1); every row of this sync is refused "
    "until it is mapped"
)


@dataclass(frozen=True, slots=True)
class SyncAckRow:
    """One row CEG listed as not a plain success."""

    id: str
    outcome: str  # "refused" | "stale"
    reason: str
    stored_version: int | None
    incoming_version: int | None


@dataclass(frozen=True, slots=True)
class SyncAckExtensions:
    """Addendum A2 ``extensions`` block: per-key capture counts and refused-row count."""

    captured: dict[str, int]
    rejected_rows: int


@dataclass(frozen=True, slots=True)
class SyncAckV1:
    """A well-formed ``l9.ceg.sync-ack/v1`` result block."""

    rows: dict[str, SyncAckRow]
    rows_truncated: bool
    lines: dict[str, Any]
    extensions: SyncAckExtensions | None = None
    """The well-formed ``l9.ceg.sync-ack/v1.1`` extensions block, if any."""
    extensions_malformed: bool = False
    """``ack_extensions`` was present but its block was not well formed (logged, not acted on)."""
    not_applicable: tuple[SyncAckRow, ...] = ()
    """Lane N17 (W3): ``not_applicable`` entries, one per field a withdrawal left untouched."""
    withdrawals: dict[str, Any] | None = None
    """Lane N17 (W3): the ack's per-field ``withdrawals`` block, as CEG sent it."""

    @property
    def writer_node_unmapped(self) -> bool:
        return any(r.reason == SYNC_ACK_WRITER_NODE_UNMAPPED for r in self.rows.values())


def _optional_version(value: Any) -> bool:
    return value is None or _is_int(value)


def conflict_marker_enabled() -> bool:
    """Whether joint conflict carrier v1 is on (``L9_GRAPH_CONFLICT_MARKER_ENABLED``), per call."""
    from app.core.config import get_settings

    return bool(getattr(get_settings(), "l9_graph_conflict_marker_enabled", False))


def retraction_enabled() -> bool:
    """Whether joint retraction v1 is on (``L9_GRAPH_RETRACTION_ENABLED``), read per call."""
    from app.core.config import get_settings

    return bool(get_settings().l9_graph_retraction_enabled)


#: Lane N17 (W3, W4): the reasons a ``not_applicable`` row entry may carry.
_NOT_APPLICABLE_REASONS = frozenset({wire.REASON_NOT_APPLICABLE_OBSERVED, wire.REASON_NOT_NEWER})


def _parse_ack_row(entry: Any, *, withdrawal: bool = False) -> SyncAckRow | None:
    if not isinstance(entry, dict) or not entry.keys() >= _SYNC_ACK_ROW_KEYS:
        return None
    row_id, outcome, reason = entry["id"], entry["outcome"], entry["reason"]
    if not isinstance(row_id, str) or not row_id or not isinstance(reason, str):
        return None  # a non-string reason (e.g. [] or {}) is malformed, never a TypeError
    if withdrawal and reason in _NOT_APPLICABLE_REASONS:
        # W3/W4: a per-field no-op (an observed value, or an equal version) is
        # known by its reason; CEG lists one entry per field, so an id may repeat.
        if not isinstance(outcome, str) or not outcome:
            return None
    elif outcome == "refused":
        if not reason:
            return None  # a refusal must say why; an empty reason is malformed
    elif outcome == "stale":
        if reason != SYNC_ACK_STALE_REASON:
            return None
    else:
        return None
    if not (
        _optional_version(entry["stored_version"]) and _optional_version(entry["incoming_version"])
    ):
        return None
    return SyncAckRow(row_id, outcome, reason, entry["stored_version"], entry["incoming_version"])


def escape_ack_reason(reason: str) -> str:
    """``reason`` with every control character written as ``\\uXXXX`` (deterministic).

    A2 makes a refusal reason free text from CEG. It reaches the outcome string,
    the durable ``last_error`` (PostgreSQL ``text`` rejects NUL) and the logs,
    so a control character -- NUL above all -- is escaped before it gets there.
    A backslash is escaped too, so the escaped form is unambiguous. Known v1 and
    A2 reasons contain neither and pass through unchanged.
    """
    return "".join(
        f"\\u{ord(ch):04x}" if ch == "\\" or unicodedata.category(ch) == "Cc" else ch
        for ch in reason
    )


def has_sync_ack_schema(ack: Any) -> bool:
    """Whether ``ack`` claims a versioned result block (``ack_schema`` present at all)."""
    return isinstance(ack, dict) and "ack_schema" in ack


def _parse_ack_extensions(ack: dict[str, Any]) -> tuple[SyncAckExtensions | None, bool]:
    """``(extensions, malformed)`` for the optional A2 ``ack_extensions`` block.

    Absent -> ``(None, False)``. Present and well formed (``ack_extensions`` is
    ``l9.ceg.sync-ack/v1.1``; ``extensions.captured`` maps non-empty string keys
    to non-negative ints; ``extensions.rejected_rows`` is a non-negative int)
    -> ``(block, False)``. Anything else -> ``(None, True)``: the caller logs it,
    and it never changes the v1 row classification.
    """
    if "ack_extensions" not in ack:
        return None, False
    body = ack.get("extensions")
    if ack.get("ack_extensions") != SYNC_ACK_EXTENSIONS_V1_1 or not isinstance(body, dict):
        return None, True
    captured, rejected = body.get("captured"), body.get("rejected_rows")
    if (
        not isinstance(captured, dict)
        or not isinstance(rejected, int)
        or isinstance(rejected, bool)
    ):
        return None, True
    if rejected < 0:
        return None, True
    if not all(
        isinstance(key, str) and key and _is_int(count) and count >= 0
        for key, count in captured.items()
    ):
        return None, True
    return SyncAckExtensions(captured=dict(captured), rejected_rows=rejected), False


def _ack_members_permitted(ack: dict[str, Any]) -> bool:
    """Whether every top-level member of a versioned ack is one A3 permits.

    The core, legacy summary and A2 extension member names, whatever their
    values. Any other member makes the block malformed. ``packet_id`` is EIE's
    own transport annotation (:data:`_SYNC_ACK_LOCAL_ANNOTATIONS`), not a CEG
    member.
    """
    if ack.keys() <= _SYNC_ACK_PERMITTED_MEMBERS:
        return True
    # Lane N17 (W3): the per-field withdrawals block, only while retraction is on.
    return (
        ack.keys() <= _SYNC_ACK_PERMITTED_MEMBERS | {wire.ACK_WITHDRAWALS} and retraction_enabled()
    )


def _parse_ack_withdrawals(ack: dict[str, Any]) -> dict[str, Any] | None | bool:
    """The ack's ``withdrawals`` block; None when absent, False when malformed (W3).

    Each of ``withdrawn`` and ``not_applicable_observed`` is a list of
    ``{"id", "field"}`` entries with non-empty string values.
    """
    if wire.ACK_WITHDRAWALS not in ack:
        return None
    block = ack[wire.ACK_WITHDRAWALS]
    if not isinstance(block, dict) or not block.keys() <= {
        wire.ACK_WITHDRAWN,
        wire.ACK_NOT_APPLICABLE_OBSERVED,
    }:
        return False
    for entries in block.values():
        if not isinstance(entries, list):
            return False
        for entry in entries:
            if not (
                isinstance(entry, dict)
                and entry.keys() == {"id", "field"}
                and all(isinstance(v, str) and v for v in entry.values())
            ):
                return False
    return block


def parse_sync_ack_v1(ack: Any) -> SyncAckV1 | None:
    """The ``l9.ceg.sync-ack/v1`` block of ``ack``, or None when it is not well formed.

    Fails closed: another schema, ``rows`` not a list of at most 100 well-formed
    entries (outcome ``refused`` with a non-empty string reason, or ``stale``
    with ``stale_sync_version``; int-or-null versions), a duplicated row id, a
    non-bool ``rows_truncated``, a non-mapping ``lines`` or a top-level member A3
    does not permit (:func:`_ack_members_permitted`) is malformed, and a
    malformed block never confirms. A refused reason EIE does not know is still
    a refusal (A2). The optional A2 extensions block is parsed separately: a
    malformed one is flagged, never a reason to reject the rows.
    """
    if not isinstance(ack, dict) or ack.get("ack_schema") != SYNC_ACK_SCHEMA_V1:
        return None
    if not _ack_members_permitted(ack):
        return None
    entries, truncated, lines = ack.get("rows"), ack.get("rows_truncated"), ack.get("lines")
    if not isinstance(entries, list) or len(entries) > SYNC_ACK_MAX_ROWS:
        return None
    if not isinstance(truncated, bool) or not isinstance(lines, dict):
        return None
    rows: dict[str, SyncAckRow] = {}
    withdrawal = retraction_enabled()
    not_applicable: list[SyncAckRow] = []
    for entry in entries:
        parsed = _parse_ack_row(entry, withdrawal=withdrawal)
        if parsed is not None and withdrawal and parsed.reason in _NOT_APPLICABLE_REASONS:
            not_applicable.append(parsed)  # one entry per field: an id may repeat
            continue
        if parsed is None or parsed.id in rows:
            return None
        rows[parsed.id] = parsed
    extensions, extensions_malformed = _parse_ack_extensions(ack)
    if not withdrawal:
        return SyncAckV1(
            rows=rows,
            rows_truncated=truncated,
            lines=dict(lines),
            extensions=extensions,
            extensions_malformed=extensions_malformed,
        )
    withdrawals = _parse_ack_withdrawals(ack)
    if withdrawals is False:
        return None
    return SyncAckV1(
        rows=rows,
        rows_truncated=truncated,
        lines=dict(lines),
        extensions=extensions,
        extensions_malformed=extensions_malformed,
        not_applicable=tuple(not_applicable),
        withdrawals=withdrawals if isinstance(withdrawals, dict) else None,
    )


def sync_ack_captured_keys(ack: Any) -> tuple[str, ...]:
    """Sorted keys CEG reported captured in a well-formed v1.1 extensions block, else ``()``."""
    block = parse_sync_ack_v1(ack)
    if block is None or block.extensions is None:
        return ()
    return tuple(sorted(block.extensions.captured))


def sync_ack_row_outcome(
    ack: Any, row_id: str, *, entity_type: str, expected_count: int
) -> tuple[GraphSyncOutcomeKind, str]:
    """Classify one sent row against a versioned (``ack_schema``) sync result.

    * malformed block, or an answer for another endpoint -> retryable, never confirmed;
    * any row refused ``writer_node_unmapped`` -> every row refused (CEG config);
    * row listed ``refused`` -> refused (fix and resend, not a blind retry),
      whatever the reason, known or not (A2);
    * row listed ``stale`` -> refused as ``stale`` (terminal: a newer own write
      exists; dropped, never retried, never a confirmation);
    * row not listed and ``rows_truncated`` -> retryable (its outcome is unknown);
    * row not listed, list complete -> acknowledged only when the ack confirms
      ``expected_count`` plainly synced rows (:func:`graph_sync_acknowledged`).
    """
    block = parse_sync_ack_v1(ack)
    if block is None:
        return GraphSyncOutcomeKind.RETRYABLE, "ack_malformed"
    if ack.get("entity_type") != entity_type:
        return GraphSyncOutcomeKind.RETRYABLE, "unacknowledged"
    if block.writer_node_unmapped:
        return GraphSyncOutcomeKind.REFUSED, f"refused:{SYNC_ACK_WRITER_NODE_UNMAPPED}"
    untouched = _withdrawal_untouched(block, row_id)
    if untouched is not None:
        return GraphSyncOutcomeKind.REFUSED, untouched
    listed = block.rows.get(row_id)
    if listed is not None:
        return GraphSyncOutcomeKind.REFUSED, f"{listed.outcome}:{escape_ack_reason(listed.reason)}"
    if block.rows_truncated:
        return GraphSyncOutcomeKind.RETRYABLE, "ack_rows_truncated"
    plain = expected_count - len(block.rows)
    if plain >= 1 and graph_sync_acknowledged(ack, entity_type=entity_type, expected_count=plain):
        return GraphSyncOutcomeKind.ACKNOWLEDGED, "acknowledged"
    return GraphSyncOutcomeKind.RETRYABLE, "unacknowledged"


def _withdrawal_untouched(block: SyncAckV1, row_id: str) -> str | None:
    """Lane N17: why a withdrawal row removed nothing, or None when it did (or is no withdrawal).

    A row CEG lists only as ``not_applicable`` (an observed value, or an
    equal-version replay: W3, W4) withdrew no field. That is recorded as the
    row's outcome, never taken for a success; a row with any field in
    ``withdrawals.withdrawn`` is classified as any other row.
    """
    mine = [r for r in block.not_applicable if r.id == row_id]
    if not mine:
        return None
    withdrawn = (block.withdrawals or {}).get(wire.ACK_WITHDRAWN) or []
    if any(entry.get("id") == row_id for entry in withdrawn):
        return None
    reasons = sorted({r.reason for r in mine})
    return f"{wire.ROW_OUTCOME_NOT_APPLICABLE}:{','.join(reasons)}"


def sync_ack_settles_row(ack: Any, row_id: str) -> bool:
    """Whether a recorded acknowledgment may count ``row_id`` as stored (echo guard G4).

    An ack without ``ack_schema`` settles as before. A versioned one settles the
    row only when it is well formed, complete (not truncated), refuses no row
    for ``writer_node_unmapped`` and does not list the row as refused or stale.
    """
    if not has_sync_ack_schema(ack):
        return True
    block = parse_sync_ack_v1(ack)
    return (
        block is not None
        and not block.rows_truncated
        and not block.writer_node_unmapped
        and row_id not in block.rows
    )


def sync_answer_proves_contract(ack: Any) -> bool:
    """Whether one sync answer proves the tenant's two-writer contract live (L5-GUARD).

    Live only on a well-formed ``l9.ceg.sync-ack/v1`` block (v1.1 extensions
    included) that refuses no row ``writer_node_unmapped``. Anything else -- an
    answer without ``ack_schema`` (a legacy ack), a malformed v1 block, an
    unmapped writer -- is not live: an unknown answer never proves it
    (L9-UNKNOWN-001).
    """
    block = parse_sync_ack_v1(ack)
    return block is not None and not block.writer_node_unmapped


def contract_unproven_fix(cause: str) -> str:
    """The operator hint ``graph_sync_contract_unproven`` logs for ``cause`` (N12 finding).

    Only an answer CEG actually gave (``probe`` or ``sync_answer``) that is not
    a live v1 ack points at CEG's two-writer flags and writer map. A ``route:``
    failure is a failure packet or an unreachable node: that can be a flags-off
    refusal, but it can equally be any other failed write (N12: a Neo4j
    constraint on a required property surfaced as ``ExecutionError``), so the
    hint names the logged failure as the evidence and does not claim a cause.
    """
    if cause in {"probe", "sync_answer"}:
        return (
            "CEG answered without a live l9.ceg.sync-ack/v1 (or refused writer_node_unmapped): "
            "set CEG's two-writer flags and writer map for this tenant"
        )
    if cause == "no_contract":
        return "no graph sync contract resolves for this tenant's domain spec and node label"
    if cause == "probe_failed" or cause.startswith("route:"):
        return (
            "the sync request failed before CEG answered with an ack; the cause is the "
            "error of the graph_sync_failed or graph_sync_contract_probe log before this "
            "one (a flags-off refusal, or any other failed write CEG reports)"
        )
    return "unrecognised cause; read the graph sync logs before this one"


#: The members every entry of a probe answer's ``rows`` carries (lane L5-GUARD).
_PROBE_ROW_REASON_KEYS = frozenset({"id", "outcome", "reason"})


def probe_answer_proves_contract(ack: Any) -> bool:
    """Whether CEG's answer to the liveness probe ``[{}]`` proves the contract live.

    The probe row has no id, so CEG lists its refusal with an empty ``id`` and
    no versions; :func:`parse_sync_ack_v1` (which requires a row id) cannot
    read it. This check keeps every other v1 rule: the schema is exactly
    ``l9.ceg.sync-ack/v1``, every top-level member is one A3 permits, ``rows``
    is a list of at most 100 entries, each a mapping with a string ``id``, an
    outcome ``refused`` or ``stale`` and a non-empty string ``reason``;
    ``rows_truncated`` is a bool and ``lines`` a mapping. Live only when no
    entry is refused ``writer_node_unmapped``. Anything else is not live.
    """
    if not isinstance(ack, dict) or ack.get("ack_schema") != SYNC_ACK_SCHEMA_V1:
        return False
    if not _ack_members_permitted(ack):
        return False
    entries = ack.get("rows")
    if not isinstance(entries, list) or len(entries) > SYNC_ACK_MAX_ROWS:
        return False
    if not isinstance(ack.get("rows_truncated"), bool) or not isinstance(ack.get("lines"), dict):
        return False
    return all(_probe_entry_permits_live(entry) for entry in entries)


def _probe_entry_permits_live(entry: Any) -> bool:
    """Whether one entry of a probe answer's ``rows`` is well formed and not unmapped."""
    if not isinstance(entry, dict) or not entry.keys() >= _PROBE_ROW_REASON_KEYS:
        return False
    reason = entry["reason"]
    if not isinstance(entry["id"], str) or not isinstance(reason, str) or not reason:
        return False
    outcome = entry["outcome"]
    # A non-string outcome (a list or a mapping is unhashable) is malformed:
    # not live, never an exception (L9-UNKNOWN-001).
    if not isinstance(outcome, str) or outcome not in {"refused", "stale"}:
        return False
    # v1 permits `stale` only with `stale_sync_version`; a refusal keeps any
    # non-empty reason.
    if outcome == "stale" and reason != SYNC_ACK_STALE_REASON:
        return False
    return reason != SYNC_ACK_WRITER_NODE_UNMAPPED


def _reads_true(check: Callable[[Any], bool], ack: Any) -> bool:
    """``check(ack)``, with any exception read as False and logged (lane L5-GUARD).

    The liveness readers check every type they rely on; this is the backstop
    so that no malformed, unexpected-type or partial answer can raise out of
    the guard. An answer that cannot be read is not live (L9-UNKNOWN-001).
    """
    try:
        return check(ack) is True
    except Exception as exc:  # unreadable is unknown, never an error
        logger.warning(
            "graph_sync_contract_answer_unreadable",
            check=getattr(check, "__name__", str(check)),
            error=f"{type(exc).__name__}: {exc}",
        )
        return False


def _names_writer_node_unmapped(ack: Any) -> bool:
    """Whether a versioned answer lists any row refused ``writer_node_unmapped`` (L5-GUARD).

    Read even when the block is otherwise malformed: CEG has then said its
    writer map is not set, and the fail-closed outcome is to defer the row (no
    attempt spent, nothing retried as-is), not to retry it as ``ack_malformed``.
    A well-formed block reaches the same answer through
    :func:`sync_ack_row_outcome`.
    """
    if not isinstance(ack, dict) or ack.get("ack_schema") != SYNC_ACK_SCHEMA_V1:
        return False
    entries = ack.get("rows")
    return isinstance(entries, list) and any(
        isinstance(entry, dict) and entry.get("reason") == SYNC_ACK_WRITER_NODE_UNMAPPED
        for entry in entries
    )


def _shared_fields_of(contract: GraphSyncContract) -> frozenset[str]:
    """The endpoint's shared (two-writer governed) value fields; see :func:`shared_fields`."""
    schema = contract.row_schema
    if not schema:
        return frozenset()
    meta = provenance_properties(schema) | {LINE_PROVENANCE, SYNC_VERSION, contract.id_property}
    values = {
        name
        for name in schema
        if name not in meta
        and not (name.endswith(CONFIDENCE_SUFFIX) and name[: -len(CONFIDENCE_SUFFIX)] in schema)
    }
    governed = {name for name in values if full_mode(name, schema)}
    if governed or LINE_PROVENANCE in schema:
        return frozenset(governed)
    # Legacy endpoint: it declares no provenance at all, so CEG cannot tell the
    # writers apart and every declared value field is one both may write.
    return frozenset(values)


def _shared_values_withheld(
    fields: Mapping[str, Any], contract: GraphSyncContract
) -> tuple[str, ...]:
    """The names the unproven cut would withhold, when it would withhold a shared value.

    Lane L5-GUARD-2: decided from ``fields`` and the endpoint's shared-field set
    (:func:`_shared_fields_of`, the accessor the cut itself uses), never from a
    literal list, and before any cut row is built. Empty when ``fields`` carry
    no shared value (only ``line_provenance``, or nothing shared): such a row
    loses no shared field and is still sent.
    """
    shared = _shared_fields_of(contract)
    # Lane N20: a marker of a shared field is shared too (it says the field has
    # no value to send and why), so a marker-only row is withheld like a value.
    markers = (
        {state_property(n) for n in shared} | {conflict_property(n) for n in shared}
        if conflict_marker_enabled()
        else set()
    )
    if not set(fields) & (shared | markers):
        return ()
    _, withheld = _withhold_shared(fields, contract)
    return withheld


def shared_fields(
    domain_spec: Mapping[str, Any], *, node_label: str | None = None
) -> frozenset[str]:
    """Property names of the domain's sync row that both writers own (lane L5-GUARD).

    Read from the domain spec as the app loads it, never from a literal list:
    the sync endpoint :func:`resolve_graph_sync_contract` selects for
    ``node_label``, and its row declaration. On an endpoint that declares
    provenance (full mode: ``X_provenance``, an item ``provenance`` or
    ``line_provenance``), the shared fields are exactly the provenance-declared
    value fields. On a legacy endpoint, which declares none, CEG cannot tell
    the writers apart, so every declared value field is shared (on PlasticOS
    0.6.2: ``processed_polymers`` and the Facility scalars). Never the id
    property, a provenance or confidence companion, ``line_provenance`` or
    ``sync_version``. Empty when no endpoint resolves.
    """
    contract = resolve_graph_sync_contract(dict(domain_spec), node_label=node_label)
    if contract is None:
        return frozenset()
    return _shared_fields_of(contract)


def _withhold_shared(
    fields: Mapping[str, Any], contract: GraphSyncContract
) -> tuple[dict[str, Any], tuple[str, ...]]:
    """``fields`` without the shared fields and their companions, and what was removed.

    Each shared field ``X`` goes with ``X_provenance`` and ``X_confidence``;
    ``line_provenance`` goes too (it labels the lines, a shared value). The
    names are omitted, never sent as null or ``[]``.
    """
    shared = _shared_fields_of(contract)
    if not shared:
        return dict(fields), ()
    held = (
        set(shared)
        | {provenance_property(name) for name in shared}
        | {name + CONFIDENCE_SUFFIX for name in shared}
        | {LINE_PROVENANCE}
    )
    if conflict_marker_enabled():
        # Lane N20: a shared field's conflict-carrier markers go with it.
        held |= {state_property(name) for name in shared}
        held |= {conflict_property(name) for name in shared}
    kept = {k: v for k, v in fields.items() if k not in held}
    return kept, tuple(sorted(k for k in fields if k in held))


def _retry_allowed(exc: BaseException, *, has_idempotency_key: bool) -> bool:
    """Whether a second attempt cannot duplicate a domain effect.

    * Gate unreachable: nothing was executed anywhere -> safe.
    * Timeout or Gate 5xx: the worker may have executed -> safe only under a
      stable idempotency key, which Gate answers from its keyed cache.
    * Any 4xx (unknown route, rejected packet, policy): never -- the same packet
      would be rejected the same way.
    """
    if isinstance(exc, GateConnectionError):
        return True
    if isinstance(exc, GateTimeoutError):
        return has_idempotency_key
    if isinstance(exc, GateHTTPError):
        return exc.is_server_error and has_idempotency_key
    return False


#: CEG addendum A2 (a) bounds (D21): an enriched row carrying more undeclared
#: keys, a longer value, a bad name or a non-scalar is refused whole with
#: ``extension_property_rejected``, so EIE never sends one (lane L10-b).
EXTENSION_MAX_KEYS = 32
EXTENSION_MAX_VALUE_BYTES = 4096
#: The extension names EIE sends: lower snake case, at most 64 characters. A2
#: freezes "valid name" without publishing the pattern, so EIE sends the
#: narrowest form any CEG property name takes; anything else is logged, not sent.
_EXTENSION_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")
_EXTENSION_RESERVED_SUFFIXES = (ROW_PROVENANCE_SUFFIX, CONFIDENCE_SUFFIX)
#: Lane N20: ``_state`` and ``_conflict`` are the conflict carrier's companions;
#: while the carrier is on, an extension key of such a name could spoof one, so
#: none is sent. Off, extension names are judged exactly as before.
_EXTENSION_MARKER_SUFFIXES = (STATE_SUFFIX, CONFLICT_SUFFIX)
_EXTENSION_RESERVED_NAMES = frozenset({SYNC_VERSION, LINE_PROVENANCE})
#: CEG's storage prefix for a captured key: never a name EIE sends.
EXTENSION_CAPTURE_PREFIX = "xenr_"


def extension_key_defect(name: str, value: Any) -> str | None:
    """Why ``name: value`` may not travel as an A2 extension key, or None (lane L10-b).

    ``non_scalar`` -- a value that is not a string, a bool, an int or a finite
    float (``None`` included: an explicit null never clears a captured value);
    ``value_too_large`` -- a value whose UTF-8 JSON form exceeds 4 KiB;
    ``bad_name`` -- a name outside :data:`_EXTENSION_NAME`, CEG's capture prefix,
    a provenance or confidence companion name, or row metadata.
    """
    if (
        not _EXTENSION_NAME.fullmatch(name)
        or name.startswith(EXTENSION_CAPTURE_PREFIX)
        or name.endswith(_EXTENSION_RESERVED_SUFFIXES)
        or (name.endswith(_EXTENSION_MARKER_SUFFIXES) and conflict_marker_enabled())
        or name in _EXTENSION_RESERVED_NAMES
    ):
        return "bad_name"
    if isinstance(value, float):
        if not math.isfinite(value):
            return "non_scalar"
    elif not isinstance(value, str | bool | int):
        return "non_scalar"
    encoded = value if isinstance(value, str) else json.dumps(value)
    if len(encoded.encode("utf-8")) > EXTENSION_MAX_VALUE_BYTES:
        return "value_too_large"
    return None


#: The labeller's attestation in a durable field set: the sorted extension
#: names it marked (``handlers._with_extension_keys``). Not a lower snake case
#: name, so never an A2 extension key nor a declared value; never on the wire;
#: stripped from every input (``handlers._without_companion_values``).
EXTENSION_ATTESTATION = "eie:extension_keys"


#: Lane L10-b2: the labeller's attestation of line-item extension keys, per
#: declared keyed line field (``{field: [names]}``), written by
#: ``handlers.converge_graph_fields`` only when the run's graph-only toggle is
#: ON. Never on the wire.
LINE_EXTENSION_ATTESTATION = "eie:line_extension_keys"
#: Lane L10-b2: line-item extension keys held while the extension history could
#: not be read (same shape as :data:`LINE_EXTENSION_ATTESTATION`). Never sent;
#: ``pg_store.extension_history`` reads them as pending. Never on the wire.
LINE_EXTENSION_HELD = "eie:line_extension_held"
#: Lane L10-b2: extension values held while the extension history could not be
#: read (``{name: {name: value, name_confidence: c}}``). Never sent by the
#: intent that holds them; ``pg_store.extension_history`` reads them as pending,
#: so the next sync that can read the history sends them. Never on the wire.
EXTENSION_HELD = "eie:extension_held"
#: Lane L10-b2: the item keys CEG already captured with the value the item
#: still carries (``[<field>[<identity>].<key>, ...]``). The projection does not
#: send them again, so they never take a pending key's place under the 32-key
#: bound, as an unchanged captured row value is not sent again. CEG merges line
#: edge properties (``SET rel +=``), so the captured value stays. Never on the wire.
LINE_EXTENSION_SETTLED = "eie:line_extension_settled"

#: Keys of a field set or row that are never a value of their own: the row's
#: metadata and EIE's own marks (lane EMPTY-CONVERGE).
_ROW_METADATA = frozenset(
    {
        LINE_PROVENANCE,
        SYNC_VERSION,
        COMPANION_STATE,
        MARKER_STATE,
        EXTENSION_ATTESTATION,
        LINE_EXTENSION_ATTESTATION,
        LINE_EXTENSION_HELD,
        LINE_EXTENSION_SETTLED,
        EXTENSION_HELD,
    }
)


def carries_row_values(fields: Mapping[str, Any], contract: GraphSyncContract | None) -> bool:
    """Whether ``fields`` (a field set or a projected row) carries a value beyond the identity.

    Lane EMPTY-CONVERGE. Not a value: the id property, ``line_provenance``,
    ``sync_version``, a declared ``X_provenance``, the ``X_confidence``
    companion of a value named in the schema or in ``fields``, and EIE's own
    marks (never on the wire). Anything else is a value: a declared field
    (a ``None`` clear included), a line list (an empty one included: it is a
    write), and an A2 extension key. With no contract, only the metadata and
    the marks are excluded.
    """
    schema = (contract.row_schema or {}) if contract is not None else {}
    meta = set(_ROW_METADATA) | set(provenance_properties(schema))
    if contract is not None:
        meta.add(contract.id_property)
    withdrawing = wire.WITHDRAWN_FIELDS in fields and retraction_enabled()
    for key in fields:
        if key in meta:
            continue
        if withdrawing and key == wire.WITHDRAWN_FIELDS:
            # Lane N17: a withdrawal is a write when it names a field (W2).
            if fields[key]:
                return True
            continue
        if key.endswith(CONFIDENCE_SUFFIX):
            base = key[: -len(CONFIDENCE_SUFFIX)]
            if base in schema or base in fields:
                continue
        return True
    return False


def settled_line_extensions(fields: Mapping[str, Any]) -> frozenset[str]:
    """The item refs :data:`LINE_EXTENSION_SETTLED` names; empty when it names none.

    Anything but a list of strings is no record (L9-UNKNOWN-001).
    """
    settled = fields.get(LINE_EXTENSION_SETTLED)
    if not isinstance(settled, list | tuple) or not all(isinstance(r, str) for r in settled):
        return frozenset()
    return frozenset(settled)


def item_extension_name(field_name: str, key: str) -> str:
    """The name a line-item extension key is reported under: ``<field>[].<key>`` (A2 ack)."""
    return f"{field_name}[].{key}"


def attested_line_extensions(
    fields: Mapping[str, Any], record: str = LINE_EXTENSION_ATTESTATION
) -> dict[str, frozenset[str]]:
    """The line-item extension names the labeller attested, per line field; empty when none.

    ``record`` is :data:`LINE_EXTENSION_ATTESTATION` (sent) or
    :data:`LINE_EXTENSION_HELD` (held). Anything but a mapping of field name to
    a list of strings is no attestation (L9-UNKNOWN-001).
    """
    attested = fields.get(record)
    if not isinstance(attested, Mapping):
        return {}
    found: dict[str, frozenset[str]] = {}
    for name, keys in attested.items():
        if (
            isinstance(name, str)
            and isinstance(keys, list | tuple)
            and all(isinstance(k, str) for k in keys)
        ):
            found[name] = frozenset(keys)
    return found


def item_declared_keys(declaration: Mapping[str, Any]) -> frozenset[str] | None:
    """The property names a ``list<map>`` / ``map`` declaration gives its items, else None."""
    if declaration.get("type") == "map":
        props = declaration.get("properties")
    elif declaration.get("type") == "list" and isinstance(declaration.get("items"), Mapping):
        items = declaration["items"]
        if items.get("type") != "map":
            return None
        props = items.get("properties")
    else:
        return None
    return frozenset(
        str(p["name"])
        for p in (props if isinstance(props, list) else [])
        if isinstance(p, Mapping) and isinstance(p.get("name"), str)
    )


def item_extension_ref(field_name: str, identity: str, key: str) -> str:
    """One item's sent key: ``<field>[<identity value>].<key>`` (lane L10-b2)."""
    return f"{field_name}[{identity}].{key}"


@dataclass(frozen=True, slots=True)
class _ItemExtensions:
    sent: tuple[str, ...] = ()
    pending: tuple[str, ...] = ()
    overflow: tuple[str, ...] = ()
    rejected: tuple[tuple[str, str], ...] = ()
    by_item: tuple[str, ...] = ()


def _keep_line_extension_keys(
    row: dict[str, Any],
    fields: Mapping[str, Any],
    schema: Mapping[str, Any],
    child_identities: tuple[tuple[str, str], ...],
    *,
    supported: bool,
) -> _ItemExtensions:
    """Add, in place, the attested extension keys of enriched line items (A2 (a), lane L10-b2).

    CEG captures an undeclared key on a keyed line item of an enriched row
    (``line_provenance: enriched``), and refuses the whole row when one item
    breaks the bounds. So a key goes on its item only when CEG support was seen,
    the row is enriched, the item is labelled ``enriched``, the name is not one
    the item declares, the attestation names it, and it passes
    :func:`extension_key_defect`; each item's undeclared keys stay within 32
    (name order), not counting a key CEG captured unchanged
    (:data:`LINE_EXTENSION_SETTLED`), which is not sent again. An offending key
    is dropped and reported, never the item. An
    item without its edge identity is dropped whole by :func:`_drop_unkeyed_items`,
    so none of its keys is sent or reported. A line-item key carries no
    ``X_confidence``: the labeller labels none. Reported as ``<field>[].<key>``.
    """
    attested = attested_line_extensions(fields)
    settled = settled_line_extensions(fields)
    identities = dict(child_identities)
    keyed = set(identities)
    if not attested:
        return _ItemExtensions()
    names = sorted(
        item_extension_name(f, k) for f, keys in attested.items() if f in keyed for k in keys
    )
    if not supported or row.get(LINE_PROVENANCE) != ENRICHED:
        return _ItemExtensions(pending=tuple(names))
    sent: set[str] = set()
    by_item: set[str] = set()
    overflow: set[str] = set()
    rejected: dict[str, str] = {}
    for field_name in sorted(attested):
        declared = item_declared_keys(schema.get(field_name, {}))
        source, encoded = fields.get(field_name), row.get(field_name)
        if (
            field_name not in keyed
            or declared is None
            or not isinstance(source, list)
            or not isinstance(encoded, list)
            or len(source) != len(encoded)
        ):
            continue
        identity = identities[field_name]
        for item, out in zip(source, encoded, strict=True):
            if not isinstance(item, Mapping) or not isinstance(out, dict):
                continue
            if item.get("provenance") != ENRICHED:
                continue  # an observed item never carries one (A2: dropped and counted)
            if not _has_identity(out, identity):
                continue  # dropped whole by _drop_unkeyed_items: nothing of it is sent
            budget = EXTENSION_MAX_KEYS - sum(1 for key in out if key not in declared)
            for key in sorted(attested[field_name] & set(item)):
                reported = item_extension_name(field_name, key)
                if key in declared:
                    continue
                if item_extension_ref(field_name, str(out[identity]), key) in settled:
                    continue  # captured unchanged: not sent again, no budget spent
                defect = extension_key_defect(key, item[key])
                if defect is not None:
                    rejected[reported] = defect
                    continue
                # No companion: the labeller is the only X_confidence source, and it
                # labels no line-item extension key (a provider's nested
                # `<key>_confidence` is never trusted).
                if budget < 1:
                    overflow.add(reported)
                    continue
                out[key] = item[key]
                budget -= 1
                sent.add(reported)
                by_item.add(item_extension_ref(field_name, str(out[identity]), key))
    return _ItemExtensions(
        sent=tuple(sorted(sent)),
        overflow=tuple(sorted(overflow - sent)),
        rejected=tuple(sorted(rejected.items())),
        by_item=tuple(sorted(by_item)),
    )


def attested_extensions(fields: Mapping[str, Any]) -> frozenset[str]:
    """The extension names the labeller attested in ``fields``; empty when it did not.

    Anything but a list of strings is no attestation (L9-UNKNOWN-001: never
    read as one).
    """
    attested = fields.get(EXTENSION_ATTESTATION)
    if not isinstance(attested, list | tuple) or not all(isinstance(n, str) for n in attested):
        return frozenset()
    return frozenset(attested)


def extension_keys(fields: Mapping[str, Any], schema: Mapping[str, Any]) -> frozenset[str]:
    """The extension keys of a field set: undeclared names the labeller marked enriched.

    The mark (``X_provenance: enriched`` beside an undeclared X) counts only for
    a name the labeller also attested (:data:`EXTENSION_ATTESTATION`), which
    only ``handlers.converge_graph_fields`` writes, when the run's graph-only
    toggle is ON. A mark no labeller attested (a provider's own value in a live
    or replayed field set, an intent stored before lane L10-b) is not one: X is
    an unmarked undeclared key, dropped exactly as before, on every path that
    builds a wire row.
    """
    attested = attested_extensions(fields)
    return frozenset(
        name
        for name in fields
        if name in attested
        and name not in schema
        and not name.endswith(_EXTENSION_RESERVED_SUFFIXES)
        and fields.get(provenance_property(name)) == ENRICHED
        and provenance_property(name) not in schema
    )


SYNC_VERSION_PROPERTY = "sync_version"


def _with_sync_version(
    fields: dict[str, Any], version: int | None, contract: GraphSyncContract
) -> dict[str, Any]:
    """``fields`` with the transport version set when the endpoint declares it (rule 6).

    A value of that name in ``fields`` is never sent as data: it is replaced by
    the durable version, or dropped when there is none or none is declared.
    """
    row = {k: v for k, v in fields.items() if k != SYNC_VERSION_PROPERTY}
    declared = contract.row_schema is not None and SYNC_VERSION_PROPERTY in contract.row_schema
    if declared and version is not None:
        row[SYNC_VERSION_PROPERTY] = version
    return row


#: Lane N17: why EIE does not send a withdrawal (never emitted; CEG's own codes, W3).
WITHDRAWAL_MALFORMED = "withdrawal_malformed"
WITHDRAWAL_REQUIRES_SYNC_VERSION = "withdrawal_requires_sync_version"


def _split_withdrawal(
    fields: dict[str, Any], contract: GraphSyncContract
) -> tuple[dict[str, Any], list[str] | None, str | None]:
    """``(fields without the list, withdrawn names, refusal)`` of a withdrawal field set.

    A withdrawal is sent only when every name is provenance-governed (the row
    declares ``<field>_provenance``), the row is the enriched writer's on a
    two-writer endpoint (``line_provenance: enriched`` declared and set), and
    the row carries the durable ``sync_version`` (W4: strictly above the source
    row's, since an intent's version is its ``seq``). Anything else is refused
    here and never emitted.
    """
    names = fields.get(wire.WITHDRAWN_FIELDS)
    rest = {k: v for k, v in fields.items() if k != wire.WITHDRAWN_FIELDS}
    if (
        not isinstance(names, list)
        or not names
        or not all(isinstance(n, str) and n for n in names)
        or len(set(names)) != len(names)
    ):
        return rest, None, WITHDRAWAL_MALFORMED
    schema = contract.row_schema or {}
    if LINE_PROVENANCE not in schema or rest.get(LINE_PROVENANCE) != ENRICHED:
        return rest, None, wire.REFUSED_REQUIRES_ENRICHED_ROW
    if any(provenance_property(n) not in schema or n == contract.id_property for n in names):
        return rest, None, wire.REFUSED_FIELD_NOT_GOVERNED
    if not isinstance(rest.get(SYNC_VERSION_PROPERTY), int):
        return rest, None, WITHDRAWAL_REQUIRES_SYNC_VERSION
    return rest, list(names), None


def _with_withdrawal(
    projection: GraphSyncRowProjection, withdrawal: list[str] | None
) -> GraphSyncRowProjection:
    """Lane N17: a row that withdraws fields carries content, even with no value (W2).

    Without a withdrawal the projection is returned as it is.
    """
    if withdrawal is None or projection.row is None:
        return projection
    return replace(projection, identity_only=False)


def project_graph_sync_row(
    *,
    entity_id: str,
    fields: dict[str, Any],
    contract: GraphSyncContract,
    extensions_supported: bool = False,
    withhold_shared: bool = False,
) -> GraphSyncRowProjection:
    """Project enriched fields onto one CEG sync row, by the endpoint's declared types.

    The row is the endpoint's id property (the entity id) plus every declared
    row property present in ``fields``, each encoded by its declaration
    (``spec_types.encode_value``): a ``list<map>`` is a list of mappings that
    keep only their declared keys, never a JSON string. Fails closed:

    * a contract with no ``row_schema`` refuses every row (nothing typed can be
      built for an endpoint the spec does not declare);
    * any value that does not match its declaration -- a JSON string or a list
      of strings for a ``list<map>``, ``"high"`` for a ``float`` -- refuses the
      whole row, with one defect per field naming the declared and actual type.

    A field the declaration does not name is dropped and listed in ``dropped``;
    so are EIE's own ``evidenceonly`` properties. A ``None`` value of a
    non-required property is sent as a clear (CEG applies ``SET n += row``).
    Presence of other required properties is not enforced here: a row is a
    partial ``MERGE`` update and CEG's ingress validation owns presence.

    Lane L10-b: an extension key (:func:`extension_keys`) is sent flat on the
    row, without its ``X_provenance`` mark, only when ``extensions_supported``
    (CEG answered with A2 ``ack_extensions`` for this tenant) and the row carries
    a declared enriched value; see :func:`_keep_extension_keys`.

    Lane L5-GUARD: with ``withhold_shared`` (the tenant's two-writer contract
    is not proven live) the shared fields (:func:`shared_fields`) and their
    companions are cut before anything else is projected, so the row carries
    the identity and the non-shared declared fields only. This is the single
    place a wire row is built, so no other path can send them.
    """
    withheld: tuple[str, ...] = ()
    if withhold_shared:
        fields, withheld = _withhold_shared(fields, contract)
    schema = contract.row_schema
    if schema is None:
        return GraphSyncRowProjection(
            row=None,
            defects=(
                TypeDefect(
                    contract.id_property,
                    "declared row schema",
                    "none",
                    f"endpoint {contract.entity_type!r} has no row declared in the tenant spec",
                ),
            ),
        )
    defects: list[TypeDefect] = []
    id_decl = schema.get(contract.id_property, {"type": "string"})
    defects.extend(value_defects(entity_id, id_decl, contract.id_property))
    row: dict[str, Any] = {contract.id_property: entity_id}
    dropped: list[str] = []
    companions: dict[str, Any] = {}
    extensions = extension_keys(fields, schema)
    # Not projected here: the id (set below), each extension's mark (EIE's own
    # label, never on the wire), and the extension keys and their companions
    # (decided once the row's declared values are known).
    deferred = (
        {
            contract.id_property,
            EXTENSION_ATTESTATION,
            LINE_EXTENSION_ATTESTATION,
            LINE_EXTENSION_HELD,
            LINE_EXTENSION_SETTLED,
            EXTENSION_HELD,
            COMPANION_STATE,
            MARKER_STATE,
        }
        | set(extensions)
        | {provenance_property(name) for name in extensions}
        | {name + CONFIDENCE_SUFFIX for name in extensions}
    )
    # Lane N20: a conflict-carrier companion of a full-mode field is decided once
    # the row's values are known (_keep_conflict_markers).
    markers = {
        key: value
        for key, value in fields.items()
        if key not in schema and key not in deferred and _marker_base(key, schema) is not None
    }
    deferred |= set(markers)
    for key, value in fields.items():
        if key in deferred:
            continue
        decl = schema.get(key)
        if key.endswith(CONFIDENCE_SUFFIX) and key[: -len(CONFIDENCE_SUFFIX)] in schema:
            # A companion of a declared value, declared itself or not: decided
            # once the row's values are known (A2 (b), lane L10-c).
            companions[key] = value
            continue
        if decl is None:
            dropped.append(key)
            continue
        found = value_defects(value, decl, key)
        if found:
            defects.extend(found)
            continue
        row[key] = encode_value(value, decl)
    if defects:
        return GraphSyncRowProjection(
            row=None, defects=tuple(defects), dropped=tuple(dropped), withheld=withheld
        )
    row[contract.id_property] = encode_value(entity_id, id_decl)
    # Line items first: the encoded items still line up with the field set's.
    items = _keep_line_extension_keys(
        row, fields, schema, contract.child_identities, supported=extensions_supported
    )
    unkeyed = _drop_unkeyed_items(row, contract.child_identities)
    _keep_confidence_companions(row, fields, companions, dropped, schema)
    _keep_conflict_markers(row, markers, dropped)
    sent, pending, overflow, rejected = _keep_extension_keys(
        row, fields, extensions, schema, supported=extensions_supported
    )
    return GraphSyncRowProjection(
        row=row,
        dropped=tuple(dropped),
        unkeyed=unkeyed,
        extensions=sent + items.sent,
        extensions_pending=pending + items.pending,
        extensions_overflow=overflow + items.overflow,
        extensions_rejected=rejected + items.rejected,
        extensions_by_item=items.by_item,
        withheld=withheld,
        identity_only=not carries_row_values(row, contract),
    )


def enriched_row(row: Mapping[str, Any], schema: Mapping[str, Any]) -> bool:
    """Whether ``row`` (or a field set) is one CEG classifies as enriched (A2 (a)).

    It declares ``line_provenance: enriched``, or it carries a declared value
    labelled ``enriched`` (a declared ``X_provenance``). A row of observed or
    unlabelled values is not one: CEG drops undeclared keys there.
    """
    if row.get(LINE_PROVENANCE) == ENRICHED:
        return True
    return any(
        key in schema
        and key.endswith(ROW_PROVENANCE_SUFFIX)
        and key[: -len(ROW_PROVENANCE_SUFFIX)] in row
        and value == ENRICHED
        for key, value in row.items()
    )


def _keep_extension_keys(
    row: dict[str, Any],
    fields: Mapping[str, Any],
    extensions: frozenset[str],
    schema: Mapping[str, Any],
    *,
    supported: bool,
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...], tuple[tuple[str, str], ...]]:
    """Add, in place, the extension keys CEG can capture (A2 (a), lane L10-b).

    Returns ``(sent, pending, overflow, rejected)``. Nothing is added before CEG
    support is seen or on a row that is not enriched: those keys are
    ``pending`` (the durable intent keeps them). A key outside the bounds is
    ``rejected`` (:func:`extension_key_defect`). The rest go in name order while
    the row's undeclared keys -- L10-c companions of declared values included,
    and each key's own ``X_confidence`` -- stay within 32; the remainder is
    ``overflow``. A key's companion follows the L10-c rule: kept only when it is
    a finite number in [0.0, 1.0].
    """
    if not extensions:
        return (), (), (), ()
    names = sorted(extensions)
    if not supported or not enriched_row(row, schema):
        return (), tuple(names), (), ()
    budget = EXTENSION_MAX_KEYS - sum(1 for key in row if key not in schema)
    sent: list[str] = []
    overflow: list[str] = []
    rejected: list[tuple[str, str]] = []
    for name in names:
        value = fields[name]
        defect = extension_key_defect(name, value)
        if defect is not None:
            rejected.append((name, defect))
            continue
        companion = as_confidence(fields.get(name + CONFIDENCE_SUFFIX))
        cost = 1 if companion is None else 2
        if overflow or cost > budget:
            # The cut is a prefix in name order: once one key does not fit, no
            # later key is sent, so the same keys overflow on every resend.
            overflow.append(name)
            continue
        row[name] = value
        if companion is not None:
            row[name + CONFIDENCE_SUFFIX] = companion
        budget -= cost
        sent.append(name)
    return tuple(sent), (), tuple(overflow), tuple(rejected)


def _marker_base(key: str, schema: Mapping[str, Any]) -> str | None:
    """The full-mode field a conflict-carrier companion names, or None (lane N20).

    None whenever the carrier is off: such a key is then an undeclared key, as before.
    """
    if not conflict_marker_enabled():
        return None
    for suffix in (STATE_SUFFIX, CONFLICT_SUFFIX):
        if key.endswith(suffix):
            base = key[: -len(suffix)]
            if base and full_mode(base, schema):
                return base
    return None


def _keep_conflict_markers(
    row: dict[str, Any], markers: Mapping[str, Any], dropped: list[str]
) -> None:
    """Keep ``F_state`` / ``F_conflict`` in ``row`` only as joint conflict carrier v1 allows.

    Lane N20 (D16 A). Kept only on an enriched row (``line_provenance:
    enriched``) that does not carry F itself (a marker stands for a value EIE
    has not got), with ``F_state`` one of ``conflicting`` / ``unknown`` and
    ``F_conflict`` beside ``F_state: conflicting`` only, in the carrier's bounds
    (:func:`sync_field_set.valid_conflict_block`). Anything else is dropped; a
    bad ``F_conflict`` leaves the state to travel alone.
    """
    enriched = row.get(LINE_PROVENANCE) == ENRICHED
    for key, value in markers.items():
        if not key.endswith(STATE_SUFFIX):
            continue
        base = key[: -len(STATE_SUFFIX)]
        if not enriched or base in row or value not in MARKER_STATES:
            dropped.append(key)
            continue
        row[key] = value
    for key, value in markers.items():
        if not key.endswith(CONFLICT_SUFFIX):
            continue
        base = key[: -len(CONFLICT_SUFFIX)]
        if row.get(state_property(base)) == "conflicting" and valid_conflict_block(value):
            row[key] = value
        else:
            dropped.append(key)


def _keep_confidence_companions(
    row: dict[str, Any],
    fields: Mapping[str, Any],
    companions: Mapping[str, Any],
    dropped: list[str],
    schema: Mapping[str, Mapping[str, Any]],
) -> None:
    """Keep ``X_confidence`` in ``row`` only beside an enriched scalar value X (A2 (b)).

    CEG addendum A2 defines the companion for every enriched X, declared or not,
    so the projection keeps it whether or not the spec declares it -- but only
    when X is in the row as a non-null scalar (never a container by value or by
    declaration, checked after the unkeyed-item drop; never a ``None`` clear), X
    is labelled ``enriched`` (``X_provenance``, which only the labeller sets)
    and the companion is a finite number in [0.0, 1.0].
    Anything else is dropped (a companion is never clamped or invented).
    """
    for key, value in companions.items():
        base = key[: -len(CONFIDENCE_SUFFIX)]
        enriched = fields.get(provenance_property(base)) == ENRICHED
        scalar = (
            base in row
            and row[base] is not None
            and not isinstance(row[base], Mapping | list)
            and not is_container(schema.get(base, {}))
        )
        confidence = as_confidence(value)
        if scalar and enriched and confidence is not None:
            row[key] = confidence
        else:
            dropped.append(key)


def _has_identity(item: Any, identity: str) -> bool:
    value = item.get(identity) if isinstance(item, dict) else None
    return value is not None and not (isinstance(value, str) and not value.strip())


def _drop_unkeyed_items(
    row: dict[str, Any], child_identities: tuple[tuple[str, str], ...]
) -> tuple[tuple[str, int], ...]:
    """Drop, in place, line items lacking their declared edge identity (sync-ack/v1).

    CEG refuses a whole row whose declared lines field carries an item without
    its edge identity (``line_id_absent``). Such items are dropped from the
    encoded row; a field left with none is omitted rather than sent as ``[]``,
    which would tell CEG "this writer has no lines" and remove its stored ones.
    A field that was ``[]`` before the drop is kept as sent.
    """
    counts: list[tuple[str, int]] = []
    for name, identity in child_identities:
        value = row.get(name)
        if isinstance(value, list):
            kept = [item for item in value if _has_identity(item, identity)]
            if len(kept) == len(value):
                continue
            counts.append((name, len(value) - len(kept)))
            if kept:
                row[name] = kept
            else:
                del row[name]
        elif isinstance(value, dict) and not _has_identity(value, identity):
            counts.append((name, 1))
            del row[name]
    return tuple(counts)


def _sync_idempotency_key(
    tenant_id: str, entity_id: str, row: dict[str, Any], operation_key: str | None = None
) -> str:
    """Gate key of one sync send.

    With ``operation_key`` (the durable operation identity, A2) the key binds
    that operation as well as the row: retries of one committed version reuse
    it, while two versions that happen to produce the same row -- 1 -> 2 -> 1 --
    never share it, so Gate's cache cannot answer the third with the first's
    acknowledgment while the graph still holds 2.
    """
    material = json.dumps(row, sort_keys=True, default=str)
    if operation_key is not None:
        material = f"{operation_key}\n{material}"
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]
    return f"eie:sync:{tenant_id}:{entity_id}:{digest}"


# ── Relationship evidence sync (QM.POC0.EIE.GRAPH_EVIDENCE.002B) ───────────────
#
# EIE proposes one sourced, typed relationship; CEG validates and materialises
# it through the same Gate ``sync`` action, at an endpoint the tenant's spec
# declares with ``targetedge`` / ``fromnode`` / ``tonode`` (CEG
# QM.POC0.CEG.GRAPH_EVIDENCE.002A). Nothing here infers a relationship: the
# caller hands over an explicit assertion, and an incomplete one is skipped
# with its reasons, never repaired. Relevance and admission are CEG's.

RELATIONSHIP_ASSERTION_STATUSES = frozenset({"observed", "reported", "inferred"})
RELATIONSHIP_POLARITIES = frozenset({"positive", "negative"})
# CEG's row key for D-9 provenance (Cognitive.Engine.Graphs engine/sync/generator.py).
OBSERVED_ASSOCIATION_KEY = "observed_association"
# The error class CEG answers when its own tenant spec does not declare the
# association a row claims (engine/handlers.py). A failure packet carries the
# class name, not the message.
CEG_OBSERVED_ASSOCIATION_REJECTED = "ObservedAssociationRejectedError"
OBSERVED_ASSOCIATION_FIELDS = (
    "provider",
    "fromobjecttype",
    "toobjecttype",
    "associationcategory",
    "associationtypeid",
)


@dataclass(frozen=True, slots=True)
class RelationshipAssertion:
    """One directed, typed relationship and the evidence for it.

    ``subject_*`` is the relationship's source node, ``object_*`` its target;
    the ids are the nodes' declared stable ids in the tenant graph. Every
    evidence field is supplied by the producer -- confidence, status and
    polarity are never defaulted.
    """

    subject_label: str
    subject_id: str | int
    relation_type: str
    object_label: str
    object_id: str | int
    evidence_ref: str
    source_ref: str
    confidence: float
    assertion_status: str
    polarity: str
    source_revision: str | None = None
    expires_at: str | None = None
    # D-9: the provider association an observed row was read from, as
    # (provider, fromobjecttype, toobjecttype, associationcategory,
    # associationtypeid). CEG checks it against its own ``observedfrom``.
    observed_association: tuple[str, str, str, str, int] | None = None
    # Lane N21 (contract v1 acceptance), only while L9_RELATIONSHIP_WITHDRAWAL_ENABLED is on: the
    # source owner's version, carried unchanged (never synthesized); and, for a
    # withdrawal, ``op = relwire.OP_WITHDRAW`` and one of relwire.WITHDRAW_REASONS.
    # All three default None, so every other row is byte-identical.
    evidence_version: int | None = None
    op: str | None = None
    withdraw_reason: str | None = None

    @property
    def withdraws(self) -> bool:
        return self.op == relwire.OP_WITHDRAW


@dataclass(frozen=True, slots=True)
class RelationshipSyncContract:
    """The CEG ``sync`` endpoint that materialises one declared relationship."""

    entity_type: str
    relation_type: str
    from_label: str
    to_label: str


def _non_empty_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def relationship_assertion_defects(assertion: RelationshipAssertion) -> list[str]:
    """Why ``assertion`` cannot be proposed as evidence; empty when it can."""
    defects: list[str] = []
    for name in ("subject_label", "relation_type", "object_label", "evidence_ref", "source_ref"):
        if not _non_empty_text(getattr(assertion, name)):
            defects.append(f"{name} missing")
    for name in ("subject_id", "object_id"):
        value = getattr(assertion, name)
        if isinstance(value, bool) or not (isinstance(value, int) or _non_empty_text(value)):
            defects.append(f"{name} missing")
    confidence = assertion.confidence
    if (
        isinstance(confidence, bool)
        or not isinstance(confidence, int | float)
        or not 0.0 <= confidence <= 1.0
    ):
        defects.append("confidence must be an explicit number in [0, 1]")
    if assertion.assertion_status not in RELATIONSHIP_ASSERTION_STATUSES:
        defects.append(f"assertion_status must be one of {sorted(RELATIONSHIP_ASSERTION_STATUSES)}")
    if assertion.polarity not in RELATIONSHIP_POLARITIES:
        defects.append(f"polarity must be one of {sorted(RELATIONSHIP_POLARITIES)}")
    for name in ("source_revision", "expires_at"):
        value = getattr(assertion, name)
        if value is not None and not _non_empty_text(value):
            defects.append(f"{name} must be a non-empty string when present")
    defects.extend(_withdrawal_defects(assertion))
    association = assertion.observed_association
    if association is not None:
        if assertion.assertion_status != "observed":
            defects.append("observed_association is sent only with assertion_status observed")
        if not _is_association_key(association):
            defects.append(
                "observed_association must be (provider, fromobjecttype, toobjecttype, "
                "associationcategory, associationtypeid)"
            )
    return defects


def is_evidence_version(value: Any) -> bool:
    """CEG M2-L9: an int >= 0, never a bool, within ``relwire.EVIDENCE_VERSION_MAX``."""
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and 0 <= value <= relwire.EVIDENCE_VERSION_MAX
    )


def is_withdraw_reason(value: Any) -> bool:
    """One of ``relwire.WITHDRAW_REASONS``; any non-string (a list, a dict) is not."""
    return isinstance(value, str) and value in relwire.WITHDRAW_REASONS


def _withdrawal_defects(assertion: RelationshipAssertion) -> list[str]:
    """Lane N21: the version, op and reason rules; empty for a plain assertion."""
    defects: list[str] = []
    if assertion.evidence_version is not None and not is_evidence_version(
        assertion.evidence_version
    ):
        defects.append("evidence_version must be an integer in [0, 2**63 - 1] when present")
    if assertion.op is not None and not (
        isinstance(assertion.op, str) and assertion.op in relwire.OPS
    ):
        defects.append(f"op must be one of {sorted(relwire.OPS)}")
    if assertion.withdraws:
        if assertion.evidence_version is None:
            defects.append("a withdrawal requires evidence_version")
        if not is_withdraw_reason(assertion.withdraw_reason):
            defects.append(f"withdraw_reason must be one of {sorted(relwire.WITHDRAW_REASONS)}")
    elif assertion.withdraw_reason is not None:
        defects.append("withdraw_reason is sent only with a withdrawal")
    return defects


def _is_association_key(value: Any) -> bool:
    if not isinstance(value, tuple) or len(value) != len(OBSERVED_ASSOCIATION_FIELDS):
        return False
    *texts, type_id = value
    return (
        all(_non_empty_text(text) for text in texts)
        and isinstance(type_id, int)
        and not isinstance(type_id, bool)
        and type_id >= 1
    )


def _declares_sync_edge(domain_spec: dict[str, Any], contract: RelationshipSyncContract) -> bool:
    """Whether the ontology declares exactly this DIRECTED, sync-managed edge."""
    ontology = domain_spec.get("ontology")
    edges = ontology.get("edges") if isinstance(ontology, dict) else None
    if not isinstance(edges, list):
        return False
    matches = [
        edge
        for edge in edges
        if isinstance(edge, dict)
        and edge.get("type") == contract.relation_type
        and edge.get("from") == contract.from_label
        and edge.get("to") == contract.to_label
    ]
    return (
        len(matches) == 1
        and matches[0].get("direction") == "DIRECTED"
        and matches[0].get("managedby") == "sync"
    )


def resolve_relationship_sync_contract(
    domain_spec: dict[str, Any],
    *,
    relation_type: str,
    from_label: str,
    to_label: str,
) -> RelationshipSyncContract | None:
    """The tenant's declared endpoint for exactly this directed relationship, else None.

    Requires one ``sync.endpoints[]`` entry with this ``targetedge`` /
    ``fromnode`` / ``tonode`` and no ``targetnode``, and the matching
    DIRECTED, sync-managed edge in ``ontology.edges`` -- the same declaration
    CEG validates the row against. A reversed direction, an undeclared type,
    or two candidate endpoints resolve to None; nothing is guessed.
    """
    sync = domain_spec.get("sync")
    endpoints = sync.get("endpoints") if isinstance(sync, dict) else None
    if not isinstance(endpoints, list):
        return None
    candidates = [
        endpoint
        for endpoint in endpoints
        if isinstance(endpoint, dict)
        and endpoint.get("targetedge") == relation_type
        and endpoint.get("fromnode") == from_label
        and endpoint.get("tonode") == to_label
        and not endpoint.get("targetnode")
        and isinstance(endpoint.get("path"), str)
    ]
    if len(candidates) != 1:
        return None
    entity_type = candidates[0]["path"].rstrip("/").rsplit("/", 1)[-1]
    if not entity_type:
        return None
    contract = RelationshipSyncContract(
        entity_type=entity_type,
        relation_type=relation_type,
        from_label=from_label,
        to_label=to_label,
    )
    return contract if _declares_sync_edge(domain_spec, contract) else None


def _relationship_withdraw_row(assertion: RelationshipAssertion) -> dict[str, Any]:
    """Lane N21: the withdraw row, members in relwire.WITHDRAW_ROW_KEYS order."""
    values = (
        assertion.relation_type,
        assertion.evidence_ref,
        assertion.subject_id,
        assertion.object_id,
        assertion.evidence_version,
        relwire.OP_WITHDRAW,
        assertion.withdraw_reason,
    )
    return dict(zip(relwire.WITHDRAW_ROW_KEYS, values, strict=True))


def _relationship_sync_row(assertion: RelationshipAssertion) -> dict[str, Any]:
    """CEG's relationship sync row: endpoint ids and evidence, nothing structural."""
    if assertion.withdraws:
        return _relationship_withdraw_row(assertion)
    row: dict[str, Any] = {
        "from_id": assertion.subject_id,
        "to_id": assertion.object_id,
        "evidence_ref": assertion.evidence_ref,
        "source_ref": assertion.source_ref,
        "confidence": assertion.confidence,
        "assertion_status": assertion.assertion_status,
        "polarity": assertion.polarity,
    }
    if assertion.source_revision is not None:
        row["source_revision"] = assertion.source_revision
    if assertion.expires_at is not None:
        row["expires_at"] = assertion.expires_at
    if assertion.observed_association is not None:
        row[OBSERVED_ASSOCIATION_KEY] = dict(
            zip(OBSERVED_ASSOCIATION_FIELDS, assertion.observed_association, strict=True)
        )
    if assertion.evidence_version is not None:
        row[relwire.EVIDENCE_VERSION] = assertion.evidence_version
    if assertion.op is not None:
        row[relwire.OP] = assertion.op
    return row


def _relationship_idempotency_key(
    tenant_id: str, contract: RelationshipSyncContract, row: dict[str, Any]
) -> str:
    """Pinned to the exact assertion: a retry resends this assertion, never another.

    The row carries only endpoint ids and evidence; the structural identity
    (endpoint, relationship type, endpoint labels) comes from the resolved
    contract. All of it is hashed with the tenant, so one ``evidence_ref``
    proposed for a different relationship or endpoint is a different request
    and can never be answered from Gate's keyed cache for the first one.
    """
    identity = {
        "tenant": tenant_id,
        "entity_type": contract.entity_type,
        "relation_type": contract.relation_type,
        "from_label": contract.from_label,
        "to_label": contract.to_label,
        "row": row,
    }
    digest = hashlib.sha256(
        json.dumps(identity, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()[:16]
    prefix = "eie:relwithdraw" if row.get(relwire.OP) == relwire.OP_WITHDRAW else "eie:relsync"
    return f"{prefix}:{tenant_id}:{row['evidence_ref']}:{digest}"


def relationship_row_outcome(ack: Any, *, entity_type: str, row: dict[str, Any]) -> str | None:
    """Lane N21: CEG's outcome for the one row EIE sent, else None.

    CEG M2-L9 (``relwire.ACK_SCHEMA``): the ack must answer this endpoint, name
    the schema, and list in ``relwire.ACK_ROWS`` exactly one entry for batch
    index 0 whose ``evidence_ref`` and ``op`` are the row's and whose outcome is
    one of ``relwire.ACK_OUTCOMES``. Anything else is None: not an answer EIE
    can record.
    """
    if not isinstance(ack, dict) or ack.get("entity_type") != entity_type:
        return None
    if ack.get(relwire.ACK_SCHEMA_KEY) != relwire.ACK_SCHEMA:
        return None
    entries = ack.get(relwire.ACK_ROWS)
    if not isinstance(entries, list):
        return None
    matches = [
        entry
        for entry in entries
        if isinstance(entry, dict)
        and type(entry.get(relwire.ACK_INDEX)) is int
        and entry.get(relwire.ACK_INDEX) == 0
    ]
    if len(matches) != 1:
        return None
    entry = matches[0]
    if (entry.get(relwire.ACK_EVIDENCE_REF), entry.get(relwire.ACK_OP)) != (
        row.get("evidence_ref"),
        row.get(relwire.OP),
    ):
        return None
    outcome = entry.get(relwire.ACK_OUTCOME)
    return outcome if isinstance(outcome, str) and outcome in relwire.ACK_OUTCOMES else None


def relationship_sync_acknowledged(
    ack: Any,
    *,
    entity_type: str,
    expected_count: int,
) -> bool:
    """Whether ``ack`` is CEG's relationship endpoint confirming this batch.

    A node ``sync`` acknowledgment is not enough: CEG's relationship path also
    answers ``created_count`` + ``replayed_count`` == the rows it recorded, so an
    answer from a node endpoint can never mark a relationship synced.
    """
    if not graph_sync_acknowledged(ack, entity_type=entity_type, expected_count=expected_count):
        return False
    created = ack.get("created_count")
    replayed = ack.get("replayed_count")
    counts = (created, replayed)
    if any(isinstance(c, bool) or not isinstance(c, int) or c < 0 for c in counts):
        return False
    return bool(created + replayed == expected_count)


class RelationshipSyncOutcome(StrEnum):
    """What became of one proposed relationship, read from transport signals only.

    * ``ACKNOWLEDGED`` -- CEG's relationship endpoint confirmed this row.
    * ``NOT_PROPOSED`` -- nothing was sent: the assertion is incomplete or the
      tenant declares no endpoint for it.
    * ``TRANSPORT_UNAVAILABLE`` -- Gate could not carry the row: unreachable, a
      timeout, or a Gate 5xx, after the retries the pinned idempotency key
      allows were spent. The graph may or may not hold the row; a later retry of
      the same assertion reuses the same key.
    * ``NOT_ACKNOWLEDGED`` -- Gate carried it and the answer is not a
      confirmation: a ``failure`` packet, a Gate 4xx, an answer that does not
      confirm this row on this endpoint, or any other client failure.

    The worker's own error vocabulary (its exception name inside a ``failure``
    packet) is never read: telling a refusal apart from an outage by a peer's
    class names would couple EIE to that peer (GAR A5).
    """

    ACKNOWLEDGED = "acknowledged"
    NOT_PROPOSED = "not_proposed"
    TRANSPORT_UNAVAILABLE = "transport_unavailable"
    NOT_ACKNOWLEDGED = "not_acknowledged"


@dataclass(frozen=True, slots=True)
class RelationshipSyncResult:
    """Typed answer of ``PacketRouter.notify_relationship_sync``; ``ack`` only when acknowledged."""

    outcome: RelationshipSyncOutcome
    detail: str
    ack: dict[str, Any] | None = None
    # Lane N21: CEG's outcome for the row (relwire.ACK_OUTCOMES), read only for
    # a row that carries ``op`` (L9_RELATIONSHIP_WITHDRAWAL_ENABLED on). Only
    # relwire.ACK_WITHDRAWN and relwire.ACK_REINSTATED are successes.
    row_outcome: str | None = None

    @property
    def acknowledged(self) -> bool:
        return self.outcome is RelationshipSyncOutcome.ACKNOWLEDGED


def _withdrawal_result(
    ack: Any, contract: RelationshipSyncContract, assertion: RelationshipAssertion
) -> RelationshipSyncResult:
    """Lane N21: classify CEG's answer to one withdraw row.

    Any recognised outcome is ACKNOWLEDGED with that outcome (EIE records each);
    only ``relwire.ACK_WITHDRAWN`` is a success, which the caller decides.
    """
    outcome = relationship_row_outcome(
        ack, entity_type=contract.entity_type, row=_relationship_sync_row(assertion)
    )
    logger.info(
        "relationship_withdrawal_answered",
        evidence_ref=assertion.evidence_ref,
        evidence_version=assertion.evidence_version,
        reason=assertion.withdraw_reason,
        outcome=outcome,
    )
    if outcome is None or outcome not in relwire.WITHDRAW_OUTCOMES:
        return RelationshipSyncResult(
            RelationshipSyncOutcome.NOT_ACKNOWLEDGED,
            f"answer does not report this withdrawal on endpoint {contract.entity_type!r}",
        )
    return RelationshipSyncResult(
        RelationshipSyncOutcome.ACKNOWLEDGED, f"CEG answered {outcome}", ack, outcome
    )


def _versioned_assert_result(
    ack: Any, contract: RelationshipSyncContract, assertion: RelationshipAssertion
) -> RelationshipSyncResult | None:
    """Lane N21: an assert row carrying ``op`` -- CEG's row outcome, when it names one.

    ``version_advanced`` (a newer assert of live evidence) and ``reinstated``
    (withdrawn evidence asserted again) are successes the created/replayed counts
    do not show; ``created`` and ``replayed`` are left to those counts; a
    recognised refusal (``assertion_not_newer``, ``stale_evidence_version``,
    ``withdrawal_row_invalid``, ``withdrawal_not_owner``) is reported with its
    outcome, so its reason is recorded rather than lost to the counts. None leaves the
    classification to the counts, as before.
    """
    outcome = relationship_row_outcome(
        ack, entity_type=contract.entity_type, row=_relationship_sync_row(assertion)
    )
    if outcome not in relwire.ASSERT_OUTCOMES or outcome in (
        relwire.ACK_CREATED,
        relwire.ACK_REPLAYED,
    ):
        return None
    if outcome in relwire.ASSERT_SUCCESS_OUTCOMES:
        return RelationshipSyncResult(
            RelationshipSyncOutcome.ACKNOWLEDGED, f"CEG answered {outcome}", ack, outcome
        )
    logger.warning(
        "relationship_assert_refused", evidence_ref=assertion.evidence_ref, outcome=outcome
    )
    return RelationshipSyncResult(
        RelationshipSyncOutcome.NOT_ACKNOWLEDGED, f"CEG answered {outcome}", None, outcome
    )


def relationship_failure_outcome(exc: NodeUnreachableError) -> RelationshipSyncOutcome:
    """Classify a failed relationship route on Gate-client transport signals only.

    ``route`` raises ``NodeOperationFailedError`` for a ``failure`` packet and
    ``NodeUnreachableError`` chained (``from``) to the last ``GateClientError``
    once its retries are spent. Unreachable, timed out and Gate 5xx mean the
    transport was unavailable; everything else -- a failure packet, a 4xx, any
    other client error -- is a refusal or an unconfirmed answer.
    """
    if isinstance(exc, NodeOperationFailedError):
        return RelationshipSyncOutcome.NOT_ACKNOWLEDGED
    cause = exc.__cause__
    if isinstance(cause, GateConnectionError | GateTimeoutError):
        return RelationshipSyncOutcome.TRANSPORT_UNAVAILABLE
    if isinstance(cause, GateHTTPError) and cause.is_server_error:
        return RelationshipSyncOutcome.TRANSPORT_UNAVAILABLE
    return RelationshipSyncOutcome.NOT_ACKNOWLEDGED


class PacketRouter:
    """
    Dispatches transport work through Gate.

    The `target` argument is retained for call-site compatibility and logging,
    but routing authority lives in Gate rather than in ENRICH peer URLs.
    """

    def __init__(
        self,
        gate_url: str,
        timeout: float = _ROUTE_TIMEOUT,
        *,
        domain_reader: DomainYamlReader | None = None,
        fallback_entity_type: str = "",
        fallback_id_property: str = "",
    ) -> None:
        """
        ``domain_reader`` resolves a domain's sync contract from its own spec
        (GRAPH-IDENT-02). The ``fallback_*`` pair is the clearly labeled
        stand-in for a domain whose spec declares none; both empty means fail
        closed for such a domain. A router built with neither can route
        anything except a graph sync.
        """
        self._client = build_gate_client(gate_url, timeout_seconds=timeout)
        self._gate_url = self._client.gate_url
        self._timeout_ms = int(timeout * 1000)
        self._domain_reader = domain_reader
        self._fallback_contract: GraphSyncContract | None = None
        if fallback_entity_type and fallback_id_property:
            self._fallback_contract = GraphSyncContract(
                entity_type=fallback_entity_type,
                id_property=fallback_id_property,
                source=GRAPH_SYNC_SOURCE_SETTINGS_FALLBACK,
            )
        self._background_tasks: set[asyncio.Task[Any]] = set()
        # Tenants whose CEG answered a sync with A2 ``ack_extensions`` (lane L10-b).
        # Only a positive answer is remembered: support is never assumed.
        self._extension_support: set[str] = set()
        # Bumped by every answer that decides support, so a durable lookup that
        # started before a newer answer cannot overwrite it (lane L10-b).
        self._extension_support_generation: dict[str, int] = {}
        # Lane L5-GUARD: tenants whose latest sync answer proved CEG's two-writer
        # contract live. Process memory only: a restart starts every tenant
        # unproven, and every answer re-decides (unknown is never live).
        self._contract_live: set[str] = set()
        # Ordering (pack #472, design 1): every demoting answer bumps the
        # tenant's epoch; a promoting answer applies only when the epoch its
        # request recorded at send time is still current.
        self._demotion_epoch: dict[str, int] = {}
        # Live -> unproven transitions per tenant; the re-probe backoff restarts
        # at 2 s whenever this moves (design 3).
        self._demotions: dict[str, int] = {}
        # Tenants whose latest contract probe reached CEG, whatever CEG answered.
        # Process memory only: unknown is never admitted.
        self._gate_admitted: set[str] = set()

    def gate_admits(self, tenant_id: str) -> bool:
        """Whether Gate let ``tenant_id``'s latest contract probe through to CEG.

        What releases a row held on a Gate refusal: unlike :meth:`contract_live`
        it says nothing about CEG's two-writer contract, only that EIE's
        permission and the route exist again.
        """
        return tenant_id in self._gate_admitted

    def contract_live(self, tenant_id: str) -> bool:
        """Whether ``tenant_id``'s latest sync answer proved the two-writer contract live."""
        return tenant_id in self._contract_live

    def contract_epoch(self, tenant_id: str) -> int:
        """``tenant_id``'s demotion epoch: what a request records when it is sent."""
        return self._demotion_epoch.get(tenant_id, 0)

    def contract_demotions(self, tenant_id: str) -> int:
        """How many times ``tenant_id`` moved from live to unproven in this process."""
        return self._demotions.get(tenant_id, 0)

    def _note_contract_answer(self, tenant_id: str, live: bool, *, cause: str, epoch: int) -> None:
        """Record what one answer (or its absence) says about ``tenant_id`` (L5-GUARD).

        ``epoch`` is :meth:`contract_epoch` as recorded when the request was
        sent. A demoting answer (anything but ``live``) always applies: the
        tenant is unproven at once and its epoch moves on. A promoting answer
        applies only when its request's epoch is still the tenant's current
        one, so an answer to a request sent before a refusal or an unproven
        state never restores live, however answers interleave. Each transition
        is logged with its cause.
        """
        was = tenant_id in self._contract_live
        if live:
            if epoch != self.contract_epoch(tenant_id):
                logger.info(
                    "graph_sync_contract_promotion_stale",
                    tenant_id=tenant_id,
                    cause=cause,
                    sent_epoch=epoch,
                    current_epoch=self.contract_epoch(tenant_id),
                )
                return
            self._contract_live.add(tenant_id)
        else:
            self._demotion_epoch[tenant_id] = self.contract_epoch(tenant_id) + 1
            self._contract_live.discard(tenant_id)
            if was:
                self._demotions[tenant_id] = self.contract_demotions(tenant_id) + 1
        if live and not was:
            logger.info("graph_sync_contract_live", tenant_id=tenant_id, cause=cause)
        elif was and not live:
            logger.warning(
                "graph_sync_contract_unproven",
                tenant_id=tenant_id,
                cause=cause,
                effect="shared fields are held back and their intents deferred "
                "until an answer proves the contract live again",
                fix=contract_unproven_fix(cause),
            )

    async def probe_graph_sync_contract(
        self,
        tenant_id: str,
        *,
        node_label: str | None = None,
        correlation_id: str | None = None,
        contract: GraphSyncContract | None = None,
    ) -> bool:
        """Ask CEG whether ``tenant_id``'s two-writer contract is live (lane L5-GUARD).

        Sends one batch ``[{}]`` (no id, no field) to the tenant's sync
        endpoint. A flags-off CEG refuses it as a row without its id (a failure
        packet) before any Cypher: unproven. A writer-scoped CEG refuses it at
        admission with a v1 ack: live, unless the refusal is
        ``writer_node_unmapped``. CEG writes nothing either way. Sent without an
        idempotency key, so the transport never repeats it after a timeout.
        Returns whether the tenant is live; no contract resolving is unproven.
        """
        resolved = contract or self.graph_sync_contract(tenant_id, node_label=node_label)
        contract = resolved
        epoch = self.contract_epoch(tenant_id)
        if contract is None:
            self._note_contract_answer(tenant_id, False, cause="no_contract", epoch=epoch)
            return False
        try:
            ack = await self.route(
                NodeTarget.GRAPH,
                "sync",
                tenant_id,
                {"entity_type": contract.entity_type, "batch": [{}]},
                correlation_id,
            )
        except NodeUnreachableError as exc:
            if isinstance(exc, NodeOperationFailedError):
                self._gate_admitted.add(tenant_id)  # CEG answered, with a failure packet
            else:
                self._gate_admitted.discard(tenant_id)
            logger.info(
                "graph_sync_contract_probe",
                tenant_id=tenant_id,
                entity_type=contract.entity_type,
                live=False,
                answer=_route_failure_reason(exc),
            )
            self._note_contract_answer(tenant_id, False, cause="probe_failed", epoch=epoch)
            return False
        self._gate_admitted.add(tenant_id)
        live = _reads_true(probe_answer_proves_contract, ack)
        logger.info(
            "graph_sync_contract_probe",
            tenant_id=tenant_id,
            entity_type=contract.entity_type,
            live=live,
            ack_schema=ack.get("ack_schema") if isinstance(ack, dict) else None,
        )
        self._note_contract_answer(tenant_id, live, cause="probe", epoch=epoch)
        return self.contract_live(tenant_id)

    async def _extensions_supported(self, tenant_id: str) -> bool:
        """Whether EIE has seen CEG's A2 ``ack_extensions`` for ``tenant_id`` (L5-D2).

        Learnt from this process's own sync answers, else from the latest
        versioned answer in the durable intent history
        (``pg_store.graph_sync_extension_support_seen``), read until it says yes. Without a store, or when the read
        fails, the answer is no: extension keys then stay pending, never lost.
        """
        if tenant_id in self._extension_support:
            return True
        generation = self._extension_support_generation.get(tenant_id, 0)
        if generation:
            # A live answer in this process decided; an older durable record
            # (only acknowledged answers are stored) must not overturn it.
            return False
        try:
            from app.services import pg_store

            if pg_store._engine is None:
                return False
            seen = await pg_store.graph_sync_extension_support_seen(tenant_id)
        # Unknown support is no support: the keys stay pending in the intent.
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "graph_sync_extension_support_unknown", tenant_id=tenant_id, error=str(exc)
            )
            return False
        if self._extension_support_generation.get(tenant_id, 0) != generation:
            # A newer answer decided while the store was read: it wins.
            return tenant_id in self._extension_support
        if seen:
            self._extension_support.add(tenant_id)
        return seen

    def _note_extension_support(self, tenant_id: str, ack: Any) -> None:
        """Track CEG's A2 support from the latest well-formed versioned answer (L5-D2).

        A well-formed block with ``ack_extensions`` turns support on; one
        without it turns support off again (a CEG rolled back to v1), so EIE
        stops sending extension keys; they stay pending. A malformed block
        changes nothing, and so does a well-formed v1 answer whose extension
        block is malformed or of an unknown version (L5-D2: logged, ignored).
        """
        block = parse_sync_ack_v1(ack)
        if block is None or block.extensions_malformed:
            return
        self._extension_support_generation[tenant_id] = (
            self._extension_support_generation.get(tenant_id, 0) + 1
        )
        if block.extensions is not None:
            self._extension_support.add(tenant_id)
        else:
            self._extension_support.discard(tenant_id)

    def graph_sync_contract(
        self,
        domain: str | None,
        *,
        node_label: str | None = None,
    ) -> GraphSyncContract | None:
        """Resolve the CEG sync endpoint for ``domain``: spec first, then fallback.

        ``domain`` is the spec id. :meth:`notify_graph_sync` passes the tenant
        id (tenant id == domain spec id), the key CEG resolves the sync by.

        Three outcomes, in order:

        * the spec declares endpoints and one is selected -> that contract;
        * the spec declares endpoints but none can be selected (several
          endpoints, no label or ontology singles one out) -> ``None`` and
          ``graph_sync_skipped_ambiguous_contract`` names the domain and the
          candidates. The fallback is NOT consulted: a row of an entity whose
          type the spec could not name must not land on the fallback's
          endpoint, which belongs to another entity type;
        * the spec declares no endpoint at all -- no ``sync`` section, an
          unknown domain, an illegal id, an unreadable, malformed or
          wrong-shaped file -> the labeled settings fallback when configured,
          else ``None`` (fail closed). Spec problems are logged and never
          raised: a sync is a side effect, and the enrichment it follows
          already completed.

        An illegal id never reaches the filesystem: ``DomainYamlReader.load``
        refuses any id outside the one tenant grammar (``is_legal_tenant_id``)
        with ``ValueError`` before it builds a path, so ``../x`` cannot select a
        spec outside the domains root.
        """
        contract: GraphSyncContract | None = None
        spec = self._load_domain_spec(domain) if domain else None
        if spec is not None:
            contract = resolve_graph_sync_contract(spec, node_label=node_label)
            declared = _usable_sync_endpoints(spec) if contract is None else []
            if declared:
                logger.warning(
                    "graph_sync_skipped_ambiguous_contract",
                    domain=domain,
                    node_label=node_label,
                    candidates=[
                        {"entity_type": e, "id_property": i, "targetnode": t}
                        for e, i, t in declared
                    ],
                    fix="pass the entity's node label, or declare one endpoint per "
                    "ontology node so the label selects it",
                )
                return None
        if contract is None:
            if (
                self._domain_reader is not None
                and getattr(self._domain_reader, "require_published", False) is True
            ):
                return None
            contract = self._fallback_contract
        if contract is None:
            return None
        logger.info(
            "graph_sync_contract_resolved",
            domain=domain,
            entity_type=contract.entity_type,
            id_property=contract.id_property,
            source=contract.source,
        )
        return contract

    def _load_domain_spec(self, domain: str) -> dict[str, Any] | None:
        """The raw spec for ``domain``, ``{}`` for a non-mapping root, None when unreadable.

        None ("declares no endpoint") covers a missing reader, an unknown or
        illegal id, and an unreadable or malformed file; each is logged, never
        raised. AttributeError / TypeError / KeyError: an empty file (YAML
        `None`) or a list root makes DomainYamlReader._parse raise before any
        spec exists.
        """
        if self._domain_reader is None:
            return None
        try:
            config = self._domain_reader.load(domain)
            spec = config.raw_spec
        except (
            ValueError,
            OSError,
            yaml.YAMLError,
            AttributeError,
            TypeError,
            KeyError,
        ) as exc:
            if getattr(self._domain_reader, "require_published", False) is True or isinstance(
                exc, DomainPublicationError
            ):
                raise
            logger.warning(
                "graph_sync_domain_spec_unavailable",
                domain=domain,
                error=f"{type(exc).__name__}: {exc}",
            )
            return None
        logger.info(
            "graph_sync_effective_revision",
            domain=domain,
            version=config.version,
            source_sha256=config.source_sha256,
            approval_ref=config.approval_ref,
        )
        return spec if isinstance(spec, dict) else {}

    async def route(
        self,
        target: NodeTarget,
        action: str,
        tenant_id: str,
        payload: dict[str, Any],
        correlation_id: str | None = None,
        *,
        idempotency_key: str | None = None,
        on_retry: Callable[[], None] | None = None,
    ) -> dict[str, Any]:
        """
        Dispatch one logical operation through Gate.

        The SDK builds the root packet (destination Gate, EIE identity, one
        deadline, signing); this layer owns only the domain payload, the
        logical-operation identity, and the bounded retry policy above.
        ``on_retry`` is called before each retry: the earlier request's outcome
        is unknown and it may still be applied (graph_sync_intents.md rule 5).
        """
        last_exc: Exception | None = None
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            try:
                response = await self._client.execute(
                    action=action,
                    payload=payload,
                    tenant=tenant_id,
                    idempotency_key=idempotency_key,
                    timeout_ms=self._timeout_ms,
                    correlation_id=correlation_id,
                    compliance_tags=("INTER_NODE",),
                )
                if _is_failure_packet(response):
                    # The worker executed and failed. Not retried here: the same
                    # packet would re-run the worker, and whether that is safe is
                    # the logical operation's (the caller's) decision, not the
                    # transport's. Gate did not cache this answer, so a caller's
                    # retry is not answered from a stale failure (SEAM-013).
                    logger.warning(
                        "packet_route_worker_failure",
                        target=target.value,
                        action=action,
                        packet_id=str(response.header.packet_id),
                        packet_type=response.header.packet_type,
                        detail=response.payload.get("message"),
                        attempt=attempt,
                    )
                    raise NodeOperationFailedError(
                        f"Gate-routed {action!r} for {target.value} answered a failure "
                        f"packet: {response.payload.get('error') or response.payload.get('code')}",
                        error=response.payload.get("error"),
                    )
                data = dict(response.payload)
                data["packet_id"] = str(response.header.packet_id)
                logger.info(
                    "packet_routed",
                    target=target.value,
                    action=action,
                    packet_id=str(response.header.packet_id),
                    packet_type=response.header.packet_type,
                    gate_url=self._gate_url,
                    attempt=attempt,
                )
                return data

            except GateClientError as exc:
                last_exc = exc
                retry = attempt < _MAX_ATTEMPTS and _retry_allowed(
                    exc, has_idempotency_key=bool(idempotency_key)
                )
                logger.warning(
                    "packet_route_error",
                    target=target.value,
                    action=action,
                    attempt=attempt,
                    error=type(exc).__name__,
                    detail=str(exc),
                    will_retry=retry,
                )
                if not retry:
                    break
                if on_retry is not None:
                    on_retry()
                await asyncio.sleep(_BACKOFF_BASE_SECONDS * (2 ** (attempt - 1)))

        raise NodeUnreachableError(
            f"Gate-routed {action!r} for {target.value} failed: "
            f"{type(last_exc).__name__ if last_exc else 'unknown'}"
        ) from last_exc

    def route_fire_and_forget(
        self,
        target: NodeTarget,
        action: str,
        tenant_id: str,
        payload: dict[str, Any],
        correlation_id: str | None = None,
        *,
        idempotency_key: str | None = None,
    ) -> None:
        """
        Dispatch without awaiting. Errors are logged, never raised.
        Use for non-critical downstream notifications.
        """

        async def _safe_route() -> None:
            try:
                await self.route(
                    target,
                    action,
                    tenant_id,
                    payload,
                    correlation_id,
                    idempotency_key=idempotency_key,
                )
            except Exception as exc:
                logger.warning(
                    "fire_and_forget_failed",
                    target=target.value,
                    action=action,
                    error=str(exc),
                )

        task = asyncio.create_task(_safe_route())
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

    @staticmethod
    def _log_extension_projection(
        tenant_id: str,
        entity_id: str,
        contract: GraphSyncContract,
        projection: GraphSyncRowProjection,
        supported: bool,
    ) -> None:
        """Log what the projection did with the row's A2 extension keys (lane L10-b)."""
        where = {
            "tenant_id": tenant_id,
            "entity_id": entity_id,
            "entity_type": contract.entity_type,
        }
        if projection.extensions:
            logger.info("graph_sync_extension_keys_sent", keys=list(projection.extensions), **where)
        if projection.extensions_pending:
            logger.info(
                "graph_sync_extension_unsupported",
                keys=list(projection.extensions_pending),
                reason="ceg_support_not_seen" if not supported else "row_not_enriched",
                fix="kept pending in the durable graph-sync intent; the next sync of this "
                "entity carries them once CEG answers with ack_extensions on an enriched row",
                **where,
            )
        if projection.extensions_overflow:
            logger.warning(
                "graph_sync_extension_keys_over_bound",
                keys=list(projection.extensions_overflow),
                bound=EXTENSION_MAX_KEYS,
                fix="A2 refuses a row with more than 32 undeclared keys; these were not sent",
                **where,
            )
        for name, defect in projection.extensions_rejected:
            logger.warning("graph_sync_extension_key_rejected", field=name, reason=defect, **where)

    async def notify_graph_sync(
        self,
        tenant_id: str,
        entity_id: str,
        fields: dict[str, Any],
        domain: str | None = None,
        correlation_id: str | None = None,
        *,
        node_label: str | None = None,
        expected_contract_digest: str | None = None,
        on_outcome: Callable[[GraphSyncOutcome], None] | None = None,
        operation_key: str | None = None,
        sync_version: int | None = None,
    ) -> dict[str, Any] | None:
        """
        Sync enriched entity fields into the graph through Gate (action `sync`,
        owned by Cognitive.Engine.Graphs).

        The endpoint and id property come from the TENANT's own spec
        (:meth:`graph_sync_contract` keyed by ``tenant_id``, GRAPH-IDENT-02):
        tenant id == domain spec id, and CEG validates the sync against the
        spec it loads for the same tenant. ``domain`` does not select the spec
        and is not a row property (the row carries only the endpoint's declared
        properties); a ``domain`` other than the tenant is logged as
        ``graph_sync_domain_is_not_tenant``. The row is projected onto the
        endpoint's typed declaration (:func:`project_graph_sync_row`): a type
        mismatch is ``graph_sync_refused_row_type`` -- nothing is sent, None is
        returned -- and undeclared fields are dropped and counted. A row whose
        id is not a graph ref in the endpoint's declared ``refnamespace`` is
        ``graph_sync_refused_id_namespace``: the row is never sent and the
        attempt is refused as ``id_outside_ref_namespace``. A tenant that resolves
        no contract is skipped -- nothing is sent and
        ``graph_sync_skipped_no_contract`` names it -- rather than addressed
        to an endpoint another tenant owns.

        Returns CEG's sync acknowledgment only when it confirms the intended
        operation (``graph_sync_acknowledged`` against the resolved endpoint),
        else None: a skipped domain, a Gate outage, an unresolvable route, a
        worker ``failure`` packet, a rejected batch, or a malformed answer are
        each a logged, bounded failure. There is no fallback path. ``None``
        means "not synced" — never "synced, response lost" (RV-DOMAIN-RD-07).

        ``on_outcome`` receives the attempt's :class:`GraphSyncOutcome` (A2): the
        same answer, classified for a caller that retries -- refused (terminal)
        versus retryable. ``expected_contract_digest`` pins the endpoint
        contract a durable intent was admitted against: when the tenant's
        current contract differs, nothing is sent and the attempt is refused as
        ``contract_changed`` rather than addressed to a contract the pinned
        fields were never checked against. ``operation_key`` binds the Gate
        idempotency key to the durable operation (:func:`_sync_idempotency_key`).
        ``sync_version`` is the durable version (the intent's ``seq``): sent as
        the row property ``sync_version`` when the endpoint declares it, which
        replaces any value of that name in ``fields``; otherwise not sent
        (graph_sync_intents.md rule 6).

        Lane L5-GUARD (graph_sync_intents.md *Two-writer guard*): a row bound
        for a tenant whose two-writer contract is not proven live is preceded
        by one probe (:meth:`probe_graph_sync_contract`); while the tenant stays
        unproven the row omits its shared fields, and the outcome is DEFERRED
        (``contract_unproven``) whenever the shared fields did not reach the
        graph: withheld and acknowledged, refused ``writer_node_unmapped``, or
        refused by CEG as ``TwoWriterContractNotLiveError``. Every answer
        re-decides the tenant's liveness.
        """

        retried: list[bool] = []

        def settle(
            kind: GraphSyncOutcomeKind,
            reason: str,
            ack: dict[str, Any] | None = None,
            captured_keys: tuple[str, ...] = (),
        ) -> dict[str, Any] | None:
            if on_outcome is not None:
                on_outcome(
                    GraphSyncOutcome(
                        kind=kind,
                        reason=reason,
                        ack=ack,
                        retried=bool(retried),
                        captured_keys=captured_keys,
                    )
                )
            return ack if kind is GraphSyncOutcomeKind.ACKNOWLEDGED else None

        def refuse_identity_only(entity_type: str) -> None:
            logger.warning(
                "graph_sync_refused_identity_only_row",
                tenant_id=tenant_id,
                entity_id=entity_id,
                entity_type=entity_type,
                reason=GRAPH_SYNC_IDENTITY_ONLY_ROW,
                fix="a sync row must carry a value beyond the identity; an empty field set "
                "creates no intent (graph_sync_intents.md *Empty field set*)",
            )
            settle(GraphSyncOutcomeKind.REFUSED, GRAPH_SYNC_IDENTITY_ONLY_ROW)

        if domain and domain != tenant_id:
            logger.warning(
                "graph_sync_domain_is_not_tenant",
                tenant_id=tenant_id,
                domain=domain,
                fix="the tenant's spec governs the sync (tenant id == domain spec id); "
                "the payload domain does not select it",
            )
        contract = self.graph_sync_contract(tenant_id, node_label=node_label)
        if contract is None:
            logger.warning(
                "graph_sync_skipped_no_contract",
                tenant_id=tenant_id,
                entity_id=entity_id,
                domain=domain,
                fix=_NO_CONTRACT_FIX,
            )
            return settle(GraphSyncOutcomeKind.REFUSED, "no_contract")
        if (
            expected_contract_digest is not None
            and graph_sync_contract_digest(contract) != expected_contract_digest
        ):
            logger.warning(
                "graph_sync_refused_contract_changed",
                tenant_id=tenant_id,
                entity_id=entity_id,
                entity_type=contract.entity_type,
                fix="the tenant's sync contract changed after this result committed; "
                "the pinned fields were admitted against the earlier contract and are not sent",
            )
            return settle(GraphSyncOutcomeKind.REFUSED, "contract_changed")
        fields = _with_sync_version(fields, sync_version, contract)
        withdrawal: list[str] | None = None
        if wire.WITHDRAWN_FIELDS in fields and retraction_enabled():
            fields, withdrawal, refusal = _split_withdrawal(fields, contract)
            if refusal is not None:
                logger.warning(
                    "graph_sync_withdrawal_refused",
                    tenant_id=tenant_id,
                    entity_id=entity_id,
                    entity_type=contract.entity_type,
                    reason=refusal,
                    fix="a withdrawal names only provenance-governed fields, on the enriched "
                    "writer's row, with a sync_version; nothing was sent",
                )
                return settle(GraphSyncOutcomeKind.REFUSED, refusal)
        supported = bool(
            extension_keys(fields, contract.row_schema or {}) or attested_line_extensions(fields)
        ) and await self._extensions_supported(tenant_id)
        projection = _with_withdrawal(
            project_graph_sync_row(
                entity_id=entity_id,
                fields=fields,
                contract=contract,
                extensions_supported=supported,
            ),
            withdrawal,
        )
        # Lane EMPTY-CONVERGE: a row of the identity alone is never sent, and no
        # probe precedes it. This is the one send of an entity row, so no path
        # reaches Gate with one (tests/contracts/tier2/
        # test_empty_converge_contract.py enumerates the sends). Checked on the
        # first projection (before the probe) and on the row actually sent.
        if projection.identity_only:
            refuse_identity_only(contract.entity_type)
            return None
        # Lane L5-GUARD: a row that would be sent goes to an unproven tenant
        # only after a probe; until an answer proves the tenant's two-writer
        # contract live, the row carries no shared field. A row refused here
        # (type defects, no declared row) sends nothing, so it probes nothing.
        if (
            projection.row is not None
            and not self.contract_live(tenant_id)
            and not await self.probe_graph_sync_contract(
                tenant_id, correlation_id=correlation_id, contract=contract
            )
        ):
            withheld = _shared_values_withheld(fields, contract)
            if withheld:
                # Lane L5-GUARD-2 (X-CEG-ROWREFUSE option 1): a row that would lose a
                # shared field is never built, and nothing is sent. CEG makes every
                # spec-required property an existence constraint, so a cut row
                # (identity-only on a legacy endpoint) fails CEG's write for a
                # subject it has not seen, and the bounded retry would end the whole
                # intent failed_terminal. The whole intent is deferred instead and
                # replays in order once the tenant is live (L5-GUARD-C hold).
                logger.info(
                    "graph_sync_shared_fields_withheld",
                    tenant_id=tenant_id,
                    entity_id=entity_id,
                    entity_type=contract.entity_type,
                    withheld=list(withheld),
                    reason=GRAPH_SYNC_CONTRACT_UNPROVEN,
                )
                self._defer_graph_sync(
                    settle, tenant_id, entity_id, contract, "shared_fields_withheld", withheld
                )
                return None
            projection = _with_withdrawal(
                project_graph_sync_row(
                    entity_id=entity_id,
                    fields=fields,
                    contract=contract,
                    extensions_supported=supported,
                    withhold_shared=True,
                ),
                withdrawal,
            )
        if projection.withheld:
            logger.info(
                "graph_sync_shared_fields_withheld",
                tenant_id=tenant_id,
                entity_id=entity_id,
                entity_type=contract.entity_type,
                withheld=list(projection.withheld),
                reason=GRAPH_SYNC_CONTRACT_UNPROVEN,
            )
        self._log_extension_projection(tenant_id, entity_id, contract, projection, supported)
        if projection.dropped:
            logger.info(
                "graph_sync_undeclared_fields_dropped",
                tenant_id=tenant_id,
                entity_id=entity_id,
                entity_type=contract.entity_type,
                dropped_count=len(projection.dropped),
                dropped=list(projection.dropped),
            )
        if projection.unkeyed:
            logger.warning(
                "graph_sync_unkeyed_line_items_dropped",
                tenant_id=tenant_id,
                entity_id=entity_id,
                entity_type=contract.entity_type,
                dropped_count=sum(n for _, n in projection.unkeyed),
                fields=dict(projection.unkeyed),
                fix="line items must carry their declared edge identity (childsync edgeidentity); "
                "CEG refuses a row with an unkeyed item (line_id_absent)",
            )
        row = projection.row
        if row is None:
            logger.warning(
                "graph_sync_refused_row_type",
                tenant_id=tenant_id,
                entity_id=entity_id,
                entity_type=contract.entity_type,
                defects=[
                    {
                        "field": d.field,
                        "declared": d.declared,
                        "actual": d.actual,
                        "reason": d.reason,
                    }
                    for d in projection.defects
                ],
                fix="send values of each property's declared type (domains/<tenant>/spec.yaml); "
                "nothing was sent and nothing is recorded as synced",
            )
            return settle(GraphSyncOutcomeKind.REFUSED, "row_type")
        if projection.identity_only:
            refuse_identity_only(contract.entity_type)
            return None
        id_defect = (
            graph_ref_defect(row[contract.id_property], contract.ref_namespace)
            if contract.ref_namespace is not None
            else None
        )
        if id_defect is not None:
            # CEG refuses this id on this endpoint every time, as a failure
            # packet the durable intent would retry to its bound. Checked here,
            # on the row about to be sent: this is the one send of an entity
            # row, so no path reaches Gate with such an id. The two-writer guard
            # above is unchanged: an unproven tenant is still probed, and an
            # intent that would lose a shared field is still deferred, first.
            logger.warning(
                "graph_sync_refused_id_namespace",
                tenant_id=tenant_id,
                entity_id=entity_id,
                entity_type=contract.entity_type,
                id_property=contract.id_property,
                ref_namespace=contract.ref_namespace,
                reason=GRAPH_SYNC_ID_OUTSIDE_REF_NAMESPACE,
                defect=id_defect,
                fix="send the endpoint's graph ref <refnamespace>:<record id> as the entity id "
                "(domains/<tenant>/spec.yaml sync.endpoints[].refnamespace); the row was not "
                "sent and nothing is recorded as synced",
            )
            return settle(GraphSyncOutcomeKind.REFUSED, GRAPH_SYNC_ID_OUTSIDE_REF_NAMESPACE)
        if withdrawal is not None:
            # Lane N17 (W2): the row-level list of withdrawn names, never a value.
            row = {**row, wire.WITHDRAWN_FIELDS: list(withdrawal)}
        batch = [row]
        epoch = self.contract_epoch(tenant_id)  # recorded at send time (design 1)
        try:
            ack = await self.route(
                NodeTarget.GRAPH,
                "sync",
                tenant_id,
                {"entity_type": contract.entity_type, "batch": batch},
                correlation_id,
                idempotency_key=_sync_idempotency_key(tenant_id, entity_id, row, operation_key),
                on_retry=lambda: retried.append(True),
            )
        except NodeUnreachableError as exc:
            failure_reason = _route_failure_reason(exc)
            logger.warning(
                "graph_sync_failed", entity_id=entity_id, error=str(exc), reason=failure_reason
            )
            # No v1 answer: the tenant is unproven until one proves it again.
            self._note_contract_answer(
                tenant_id, False, cause=f"route:{type(exc).__name__}", epoch=epoch
            )
            failure = graph_sync_failure_kind(exc)
            if failure is GraphSyncOutcomeKind.DEFERRED:
                refused = failure_reason.startswith(GRAPH_SYNC_GATE_REFUSED)
                self._defer_graph_sync(
                    settle,
                    tenant_id,
                    entity_id,
                    contract,
                    GRAPH_SYNC_GATE_REFUSED if refused else "ceg_contract_not_live",
                    projection.withheld,
                    reason=failure_reason if refused else GRAPH_SYNC_CONTRACT_UNPROVEN,
                )
                return None
            return settle(failure, failure_reason)
        self._note_contract_answer(
            tenant_id,
            _reads_true(sync_answer_proves_contract, ack),
            cause="sync_answer",
            epoch=epoch,
        )
        captured: tuple[str, ...] = ()
        if has_sync_ack_schema(ack):
            self._note_extension_support(tenant_id, ack)
            kind, reason = self._versioned_sync_outcome(ack, row, contract, entity_id, tenant_id)
            captured = sync_ack_captured_keys(ack)
        elif not graph_sync_acknowledged(
            # CEG answers synced_count == len(batch); an acknowledgment for any other
            # count cannot be this request's and does not confirm this row.
            ack,
            entity_type=contract.entity_type,
            expected_count=len(batch),
        ):
            logger.warning(
                "graph_sync_unacknowledged",
                entity_id=entity_id,
                status=ack.get("status"),
                synced_count=ack.get("synced_count"),
                entity_type=ack.get("entity_type"),
                expected_entity_type=contract.entity_type,
            )
            kind, reason = _unconfirmed_outcome(ack, contract.entity_type)
        else:
            kind, reason = GraphSyncOutcomeKind.ACKNOWLEDGED, "acknowledged"
        if reason == f"refused:{SYNC_ACK_WRITER_NODE_UNMAPPED}" or _reads_true(
            _names_writer_node_unmapped, ack
        ):
            # The writer map is not set: the contract is not live for this tenant.
            self._defer_graph_sync(
                settle,
                tenant_id,
                entity_id,
                contract,
                SYNC_ACK_WRITER_NODE_UNMAPPED,
                projection.withheld,
            )
            return None
        return settle(
            kind, reason, ack if kind is GraphSyncOutcomeKind.ACKNOWLEDGED else None, captured
        )

    @staticmethod
    def _defer_graph_sync(
        settle: Callable[[GraphSyncOutcomeKind, str], dict[str, Any] | None],
        tenant_id: str,
        entity_id: str,
        contract: GraphSyncContract,
        cause: str,
        withheld: tuple[str, ...],
        reason: str = GRAPH_SYNC_CONTRACT_UNPROVEN,
    ) -> None:
        """Report one row deferred, logged and counted.

        ``contract_unproven`` (lane L5-GUARD) unless Gate refused EIE's authority
        or route, whose ``reason`` is ``gate_refused:<status>[:<code>]``.
        """
        logger.warning(
            "graph_sync_deferred",
            tenant_id=tenant_id,
            entity_id=entity_id,
            entity_type=contract.entity_type,
            reason=reason,
            cause=cause,
            withheld=list(withheld),
            fix="restore EIE's `sync` permission and CEG's route in Gate; the durable intent "
            "keeps every field and is replayed once Gate admits this tenant's sync"
            if cause == GRAPH_SYNC_GATE_REFUSED
            else "the durable intent keeps every field and is replayed once CEG's two-writer "
            "flags and writer map are set for this tenant and an answer proves it",
        )
        _GRAPH_SYNC_DEFERRED.add(1, {"tenant_id": tenant_id, "reason": reason, "cause": cause})
        settle(GraphSyncOutcomeKind.DEFERRED, reason)

    @staticmethod
    def _versioned_sync_outcome(
        ack: dict[str, Any],
        row: dict[str, Any],
        contract: GraphSyncContract,
        entity_id: str,
        tenant_id: str,
    ) -> tuple[GraphSyncOutcomeKind, str]:
        """Classify and log a ``l9.ceg.sync-ack/v1`` answer for the one sent row."""
        row_id = str(row[contract.id_property])
        kind, reason = sync_ack_row_outcome(
            ack, row_id, entity_type=contract.entity_type, expected_count=1
        )
        block = parse_sync_ack_v1(ack)
        listed = block.rows.get(row_id) if block is not None else None
        context = {
            "tenant_id": tenant_id,
            "entity_id": entity_id,
            "row_id": row_id,
            "entity_type": contract.entity_type,
            "reason": reason,
        }
        if reason == f"refused:{SYNC_ACK_WRITER_NODE_UNMAPPED}":
            logger.error(
                "graph_sync_writer_node_unmapped", **context, fix=_WRITER_NODE_UNMAPPED_FIX
            )
        elif listed is not None and listed.outcome == "stale":
            logger.info(
                "graph_sync_row_stale",
                **context,
                stored_version=listed.stored_version,
                incoming_version=listed.incoming_version,
                action="dropped: a newer own write is stored; not retried, not confirmed",
            )
        elif kind is GraphSyncOutcomeKind.REFUSED:
            known = listed is None or listed.reason in SYNC_ACK_KNOWN_REFUSED_REASONS
            logger.warning(
                "graph_sync_row_refused",
                **context,
                ceg_reason=escape_ack_reason(listed.reason) if listed is not None else None,
                reason_known=known,
                fix="the row must be fixed and resent; the same row is refused again",
            )
        elif kind is GraphSyncOutcomeKind.RETRYABLE:
            logger.warning(
                "graph_sync_unacknowledged",
                **context,
                status=ack.get("status"),
                synced_count=ack.get("synced_count"),
                ack_schema=ack.get("ack_schema"),
            )
        if block is not None:
            logger.debug("graph_sync_ack_lines", **context, lines=block.lines)
            if block.extensions_malformed:
                logger.warning(
                    "graph_sync_ack_extensions_malformed",
                    **context,
                    ack_extensions=ack.get("ack_extensions"),
                    note="row classification is unaffected; captured keys are not reported",
                )
            elif block.extensions is not None:
                logger.info(
                    "graph_sync_ack_extensions",
                    **context,
                    captured=dict(block.extensions.captured),
                    rejected_rows=block.extensions.rejected_rows,
                )
        return kind, reason

    def graph_sync_pin(
        self, tenant_id: str, *, node_label: str | None = None
    ) -> GraphSyncPin | None:
        """The endpoint a graph intent for ``tenant_id`` is pinned to now, or None.

        None when no contract resolves; the intent is then recorded unpinned and
        its dispatch refuses as ``no_contract`` if none resolves then either.
        """
        contract = self.graph_sync_contract(tenant_id, node_label=node_label)
        if contract is None:
            return None
        return GraphSyncPin(
            entity_type=contract.entity_type,
            contract_digest=graph_sync_contract_digest(contract),
        )

    def relationship_sync_contract(
        self,
        tenant_id: str,
        assertion: RelationshipAssertion,
    ) -> RelationshipSyncContract | None:
        """Resolve the tenant's declared endpoint for ``assertion``'s relationship."""
        spec = self._load_domain_spec(tenant_id)
        if spec is None:
            return None
        return resolve_relationship_sync_contract(
            spec,
            relation_type=assertion.relation_type,
            from_label=assertion.subject_label,
            to_label=assertion.object_label,
        )

    def observed_association_contract(
        self,
        tenant_id: str,
        *,
        provider: str,
        from_object_type: str,
        to_object_type: str,
        association_category: str,
        association_type_id: int,
    ) -> ObservedRelationshipContract | None:
        """The tenant relationship one provider association is declared for, else None.

        Read from the tenant's spec (``sync.endpoints[].observedfrom`` and the
        node endpoints' ``refnamespace``); nothing is defaulted and there is no
        settings fallback. Every refusal is logged with its reason and a fix.
        """
        # Imported here: the resolver reuses this module's relationship contract.
        from app.engines.observed_association_contract import (
            resolve_observed_association_contract,
        )

        spec = self._load_domain_spec(tenant_id)
        if spec is None:
            logger.warning(
                "observed_association_skipped_no_spec",
                tenant_id=tenant_id,
                fix="provide domains/<tenant_id>/spec.yaml mirroring CEG's tenant spec",
            )
            return None
        resolution = resolve_observed_association_contract(
            spec,
            provider=provider,
            from_object_type=from_object_type,
            to_object_type=to_object_type,
            association_category=association_category,
            association_type_id=association_type_id,
        )
        if resolution.contract is None:
            failure = resolution.failure.value if resolution.failure else "unknown"
            logger.warning(
                f"observed_association_skipped_{failure}",
                tenant_id=tenant_id,
                provider=provider,
                detail=resolution.detail,
                fix="declare exactly one sync.endpoints[].observedfrom entry for this association "
                "on a valid relationship endpoint, and refnamespace on both node endpoints",
            )
        return resolution.contract

    async def notify_relationship_sync(
        self,
        tenant_id: str,
        assertion: RelationshipAssertion,
        correlation_id: str | None = None,
    ) -> RelationshipSyncResult:
        """Propose one evidenced relationship to the graph through Gate ``sync``.

        The endpoint comes from the TENANT's spec (tenant id == domain spec id),
        exactly as for node sync; there is no settings fallback for a
        relationship. Always answers a typed ``RelationshipSyncResult``; only
        ``ACKNOWLEDGED`` (CEG's relationship endpoint confirmed this row,
        ``relationship_sync_acknowledged``) carries the ack and means synced.
        An incomplete assertion or an undeclared or mismatched relationship is
        ``NOT_PROPOSED``; a Gate outage after retries is ``TRANSPORT_UNAVAILABLE``;
        a worker failure, a 4xx or any unconfirming answer is ``NOT_ACKNOWLEDGED``.
        A retry with the same assertion reuses the same idempotency key.
        """
        defects = relationship_assertion_defects(assertion)
        if defects:
            logger.warning(
                "relationship_sync_skipped_incomplete_assertion",
                tenant_id=tenant_id,
                evidence_ref=assertion.evidence_ref,
                defects=defects,
            )
            return RelationshipSyncResult(
                RelationshipSyncOutcome.NOT_PROPOSED, "incomplete assertion: " + "; ".join(defects)
            )
        contract = self.relationship_sync_contract(tenant_id, assertion)
        if contract is None:
            logger.warning(
                "relationship_sync_skipped_no_contract",
                tenant_id=tenant_id,
                relation_type=assertion.relation_type,
                from_label=assertion.subject_label,
                to_label=assertion.object_label,
                fix="declare a sync endpoint with this targetedge/fromnode/tonode and the "
                "matching DIRECTED, managedby: sync edge in ontology.edges",
            )
            return RelationshipSyncResult(
                RelationshipSyncOutcome.NOT_PROPOSED,
                "tenant declares no sync endpoint for this relationship",
            )
        return await self._send_relationship(tenant_id, assertion, contract, correlation_id)

    async def _send_relationship(
        self,
        tenant_id: str,
        assertion: RelationshipAssertion,
        contract: RelationshipSyncContract,
        correlation_id: str | None,
    ) -> RelationshipSyncResult:
        """Route one relationship row through Gate and classify the answer."""
        row = _relationship_sync_row(assertion)
        try:
            ack = await self.route(
                NodeTarget.GRAPH,
                "sync",
                tenant_id,
                {"entity_type": contract.entity_type, "batch": [row]},
                correlation_id,
                idempotency_key=_relationship_idempotency_key(tenant_id, contract, row),
            )
        except NodeUnreachableError as exc:
            outcome = relationship_failure_outcome(exc)
            logger.warning(
                "relationship_sync_failed",
                evidence_ref=assertion.evidence_ref,
                outcome=outcome.value,
                error=str(exc),
            )
            return RelationshipSyncResult(outcome, str(exc))
        if assertion.withdraws:
            return _withdrawal_result(ack, contract, assertion)
        if assertion.op is not None:
            versioned = _versioned_assert_result(ack, contract, assertion)
            if versioned is not None:
                return versioned
        if not relationship_sync_acknowledged(
            ack, entity_type=contract.entity_type, expected_count=1
        ):
            logger.warning(
                "relationship_sync_unacknowledged",
                evidence_ref=assertion.evidence_ref,
                status=ack.get("status"),
                entity_type=ack.get("entity_type"),
                expected_entity_type=contract.entity_type,
            )
            return RelationshipSyncResult(
                RelationshipSyncOutcome.NOT_ACKNOWLEDGED,
                f"answer does not confirm the row on endpoint {contract.entity_type!r} "
                f"(status {ack.get('status')!r})",
            )
        return RelationshipSyncResult(
            RelationshipSyncOutcome.ACKNOWLEDGED, "acknowledged by CEG", ack
        )

    async def close(self) -> None:
        """No-op close; GateClient is request-scoped."""
        return None


_router_singleton: PacketRouter | None = None


#: Environments allowed to read checked-in, unpublished domain specs. Mirrors
#: the startup reader in app/main.py (lifespan ``DomainYamlReader``); every
#: other environment serves tenants and requires native publication (F-A1-09).
UNPUBLISHED_SPEC_ENVIRONMENTS = frozenset({"local", "dev", "test"})
_SETTINGS_DEFAULT_ENVIRONMENT = "local"  # app.core.config.Settings.l9_environment


def requires_published_specs(settings: Any) -> bool:
    """Whether the graph-sync reader must refuse unpublished specs, as startup does.

    A settings object without ``l9_environment`` takes ``Settings``' own default
    (``"local"``); any value that is not a string requires publication.
    """
    environment = getattr(settings, "l9_environment", _SETTINGS_DEFAULT_ENVIRONMENT)
    return not (isinstance(environment, str) and environment in UNPUBLISHED_SPEC_ENVIRONMENTS)


def get_router(settings: Any) -> PacketRouter:
    """Module-level singleton router. One instance per process.

    The router reads each domain's sync contract from ``settings.domains_dir``
    -- the same directory the converge path reads, so one spec per tenant
    governs both. ``Settings.graph_sync_*`` is the labeled fallback; a settings
    object without those attributes gets none and fails closed for a domain
    whose spec declares no endpoint.
    """
    global _router_singleton
    if _router_singleton is not None:
        return _router_singleton
    domains_dir = getattr(settings, "domains_dir", None)
    _router_singleton = PacketRouter(
        gate_url=settings.gate_url,
        domain_reader=(
            DomainYamlReader(domains_dir, require_published=requires_published_specs(settings))
            if domains_dir
            else None
        ),
        fallback_entity_type=getattr(settings, "graph_sync_entity_type", "") or "",
        fallback_id_property=getattr(settings, "graph_sync_id_property", "") or "",
    )
    return _router_singleton

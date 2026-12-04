"""The field set one converge sends to CEG, with per-field provenance.

Contract: ``docs/contracts/data/graph_sync_intents.md`` *Field set and
provenance* (operator ruling 2026-11-24) and the *Sync provenance* convention of
``docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md``. Keyed only on the endpoint's
declared row properties (``row_schema``) -- no field name, node label or
cartridge is known here (G6).

Per declared value field ``F`` the endpoint selects a mode:

* **legacy** -- ``F``'s provenance property is not declared: the admitted value
  is sent exactly as before, unlabelled (unlabelled means enriched).
* **full** -- ``F_provenance`` (row) or the item property ``provenance``
  (childsync ``map`` / ``list<map>``) is declared: graph-origin values are
  excluded, an admitted value is sent as ``enriched`` and wins, else the
  consumer's observed value is sent as ``observed`` (G1, G2, G5).

A full-mode declaration may carry ``syncobserved: false`` (default true when
absent): the consumer writes that field to the graph itself (two-writer
operator decision D1), so EIE never re-emits the consumer's observed value for
it -- only an admitted, non-graph-origin value is sent, as ``enriched``.

A row may declare the row property ``line_provenance`` (FROZEN two-writer
contract v1, operator decision D1): the provenance of the row's line items as a
whole. It is row metadata, never a value field. EIE always sends it as
``enriched`` on every row it sends, and every item-provenance (``map`` /
``list<map>``) full-mode field of that row is sent only as ``enriched`` (its
observed fallback is disabled, as under ``syncobserved: false``), so each item's
``provenance`` equals the row's ``line_provenance``. Scalar ``F_provenance``
companions are unaffected. Undeclared, nothing changes.

The caller selects (:func:`select`), shapes the selected values with its
existing single writer, then labels (:func:`label`) and applies the echo guard
(:func:`apply_echo_guard`, G4). An observed value never reaches a legacy field.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

import structlog

from app.engines.spec_types import value_defects

logger = structlog.get_logger("sync_field_set")

OBSERVED = "observed"
ENRICHED = "enriched"
ROW_PROVENANCE_SUFFIX = "_provenance"
ITEM_PROVENANCE = "provenance"
# Transport metadata (graph_sync_intents.md rule 6): set at send time from the
# intent's version, never a value field of the converge.
SYNC_VERSION = "sync_version"
# Declaration key: ``syncobserved: false`` opts a full-mode field out of the
# observed fallback. EIE-only; not part of the compared typed shape.
SYNC_OBSERVED = "syncobserved"
# Row metadata (FROZEN two-writer contract v1): the provenance of the row's line
# items. Sent only when the row schema declares it, always as ``enriched``.
LINE_PROVENANCE = "line_provenance"
# CEG addendum A2 (b): the optional confidence companion of an enriched value X,
# ``X_confidence``, a finite float in [0.0, 1.0]. Sent only for an enriched
# scalar value whose admitted evidence states one; never for an observed value,
# never fabricated, never clamped (lane L10-c).
CONFIDENCE_SUFFIX = "_confidence"
#: Lane L10-c4 (M-L10C4-C): the companion state a guarded field set records for
#: each enriched value field it carries -- its ``X_confidence``, or None for "sent
#: without one". CEG clears a stored companion when an enriched write re-sends X
#: without one (M-XCONF-2), so an acknowledged intent settles the graph's
#: companion state from this record (``pg_store.settled_graph_fields``). Not a
#: lower snake case name, so never a declared value nor an A2 extension key; the
#: row projection drops it, so it never reaches the wire.
COMPANION_STATE = "eie:companion_state"
#: Joint conflict carrier v1 (operator ruling D16 A, lane N20): beside a
#: provenance-governed (full-mode) field F the row may carry ``F_state``
#: (``conflicting`` | ``unknown``; absent means ``known``) and ``F_conflict``
#: (the candidates). Emitted only with ``L9_GRAPH_CONFLICT_MARKER_ENABLED``.
STATE_SUFFIX = "_state"
CONFLICT_SUFFIX = "_conflict"
STATE_CONFLICTING = "conflicting"
STATE_UNKNOWN = "unknown"
MARKER_STATES = frozenset({STATE_CONFLICTING, STATE_UNKNOWN})
CONFLICT_MIN_CANDIDATES = 2
CONFLICT_MAX_CANDIDATES = 8
CONFLICT_MAX_VALUE_CHARS = 256
#: field_evidence ``sources[].source_type`` -> the carrier's candidate ``source``.
_CANDIDATE_SOURCES = {
    "request_entity": "observation",
    "request_observation": "observation",
    "provider": "claim",
    "graph": "inference",
}
#: Lane N20: the marker state a guarded field set records for each marker field
#: it carries (``{F: {F_state: ..., F_conflict: ...}}``), so an acknowledged
#: intent settles it for the echo guard (``pg_store.settled_graph_fields``).
#: Not a lower snake case name; the row projection drops it.
MARKER_STATE = "eie:marker_state"


def state_property(name: str) -> str:
    """The conflict-carrier state companion of field ``name`` (lane N20)."""
    return f"{name}{STATE_SUFFIX}"


def conflict_property(name: str) -> str:
    """The conflict-carrier candidates companion of field ``name`` (lane N20)."""
    return f"{name}{CONFLICT_SUFFIX}"


def confidence_property(name: str) -> str:
    """The A2 confidence companion of field ``name``."""
    return f"{name}{CONFIDENCE_SUFFIX}"


def as_confidence(value: Any) -> float | None:
    """``value`` as an A2 (b) confidence: a finite float in [0.0, 1.0], else None.

    Only an int or float (never a bool, never a string) is accepted; nothing is
    clamped. A conversion that fails is None, never an exception.
    """
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        confidence = float(value)
    except (OverflowError, TypeError, ValueError):
        return None  # e.g. an int too large for a float
    return confidence if math.isfinite(confidence) and 0.0 <= confidence <= 1.0 else None


def valid_confidence(value: Any) -> bool:
    """A2 (b): a finite number (never a bool) with ``0.0 <= v <= 1.0``."""
    return as_confidence(value) is not None


def provenance_property(name: str) -> str:
    """The companion row property that carries ``name``'s provenance."""
    return f"{name}{ROW_PROVENANCE_SUFFIX}"


def _item_properties(declaration: Mapping[str, Any]) -> list[Mapping[str, Any]] | None:
    """The item properties of a ``map`` or ``list<map>`` declaration, else None."""
    if declaration.get("type") == "map":
        props = declaration.get("properties")
    elif declaration.get("type") == "list":
        items = declaration.get("items")
        if not isinstance(items, Mapping) or items.get("type") != "map":
            return None
        props = items.get("properties")
    else:
        return None
    return [p for p in props if isinstance(p, Mapping)] if isinstance(props, list) else []


def _declares_item_provenance(declaration: Mapping[str, Any]) -> bool:
    props = _item_properties(declaration)
    return props is not None and any(p.get("name") == ITEM_PROVENANCE for p in props)


def provenance_properties(row_schema: Mapping[str, Any]) -> frozenset[str]:
    """Declared row properties that are provenance metadata, not value fields."""
    return frozenset(
        name
        for name in row_schema
        if name.endswith(ROW_PROVENANCE_SUFFIX)
        and name[: -len(ROW_PROVENANCE_SUFFIX)] in row_schema
    )


def syncs_observed(declaration: Mapping[str, Any]) -> bool:
    """True only when ``syncobserved`` is absent or literally ``true``.

    Fails closed: any other value (``false``, or a malformed ``"false"``/``0``)
    disables the observed fallback, so a mistyped opt-out can never re-emit a
    two-writer field's observation (D1).
    """
    return declaration.get(SYNC_OBSERVED, True) is True


def declares_line_provenance(row_schema: Mapping[str, Any] | None) -> bool:
    """True when the endpoint's row schema declares ``line_provenance``."""
    return row_schema is not None and LINE_PROVENANCE in row_schema


def full_mode(name: str, row_schema: Mapping[str, Any]) -> bool:
    """True when value field ``name`` declares its provenance property."""
    declaration = row_schema.get(name)
    if not isinstance(declaration, Mapping):
        return False
    if _item_properties(declaration) is not None:
        return _declares_item_provenance(declaration)
    companion = provenance_property(name)
    # ``line_provenance`` is reserved row metadata (FROZEN two-writer contract
    # v1): it never doubles as a scalar's companion, so a scalar whose companion
    # would be that key stays legacy (admitted values only, unlabelled).
    return companion in row_schema and companion != LINE_PROVENANCE


@dataclass(frozen=True)
class FieldState:
    """One field's conflict-carrier state (lane N20): ``conflicting`` or ``unknown``.

    ``conflict`` is the wire block (``{"candidates": [...]}``) or None when the
    state travels alone.
    """

    state: str
    conflict: dict[str, Any] | None = None


@dataclass(frozen=True)
class Selection:
    """Selected values and, for full-mode fields only, their provenance."""

    values: dict[str, Any]
    provenance: dict[str, str] = field(default_factory=dict)
    rejected: tuple[str, ...] = ()
    """Full-mode fields whose observed value did not match its declaration: not sent."""
    states: dict[str, FieldState] = field(default_factory=dict)
    """Lane N20: full-mode fields sent with no value whose evidence is conflicting or unknown."""


def select(
    *,
    admitted: Mapping[str, Any],
    observed: Mapping[str, Any],
    graph_origin: Iterable[str],
    conflicting: Iterable[str] = (),
    row_schema: Mapping[str, Any] | None,
    id_property: str | None = None,
    evidence_states: Mapping[str, FieldState] | None = None,
) -> Selection:
    """Choose each field's value and provenance (G1, G2, G5); legacy is unchanged.

    ``admitted`` is ``handlers.admitted_fields`` -- exactly what synced before
    the ruling. With no ``row_schema`` every field is legacy and the selection
    is ``admitted`` itself.
    """
    if not row_schema:
        return Selection(values=dict(admitted))
    if SYNC_VERSION in row_schema:
        admitted = {k: v for k, v in admitted.items() if k != SYNC_VERSION}
    line_declared = declares_line_provenance(row_schema)
    from_graph = frozenset(graph_origin)
    conflicts = frozenset(conflicting)
    meta = provenance_properties(row_schema)
    if line_declared:
        # Row metadata, never a value field: an admitted value of that name is
        # not sent as data (label() sets the row's value).
        meta = meta | {LINE_PROVENANCE}
    values: dict[str, Any] = {}
    provenance: dict[str, str] = {}
    rejected: list[str] = []
    for name, value in admitted.items():
        if name in meta or full_mode(name, row_schema):
            continue
        values[name] = value  # legacy: byte-identical to the pre-ruling sync
    for name in row_schema:
        if name in meta or name in (id_property, SYNC_VERSION) or not full_mode(name, row_schema):
            continue
        declaration = row_schema[name]
        allow_observed = _allows_observed(declaration, line_declared)
        choice = _choose(
            name, admitted, observed, from_graph, conflicts, declaration, allow_observed
        )
        if choice == _REJECTED:
            rejected.append(name)
        elif choice is not None:
            provenance[name], values[name] = choice
    states = _marker_states(
        row_schema, meta, id_property, evidence_states, sent=set(provenance) | set(rejected)
    )
    return Selection(values=values, provenance=provenance, rejected=tuple(rejected), states=states)


def _marker_states(
    row_schema: Mapping[str, Any],
    meta: Iterable[str],
    id_property: str | None,
    evidence_states: Mapping[str, FieldState] | None,
    *,
    sent: set[str],
) -> dict[str, FieldState]:
    """Lane N20: the marker of each full-mode field the selection sends no value for.

    Only on an endpoint that declares ``line_provenance`` (the carrier rides
    ``line_provenance: enriched``); a field with a chosen or rejected value is
    not a marker field.
    """
    if not evidence_states or not declares_line_provenance(row_schema):
        return {}
    skip = set(meta) | {id_property, SYNC_VERSION} | sent
    states: dict[str, FieldState] = {}
    for name in row_schema:
        if name in skip or not full_mode(name, row_schema):
            continue
        marker = _marker_state(name, evidence_states, row_schema)
        if marker is not None:
            states[name] = marker
    return states


def _marker_state(
    name: str,
    evidence_states: Mapping[str, FieldState] | None,
    row_schema: Mapping[str, Any],
) -> FieldState | None:
    """Lane N20: the marker of a full-mode field sent with no value, or None.

    The evidence says why there is no value (conflicting or unknown). A field
    whose value was chosen is known and never reaches here.
    """
    if not evidence_states or name not in evidence_states:
        return None
    if _declares_marker(name, row_schema):
        return None
    return evidence_states[name]


def _declares_marker(name: str, row_schema: Mapping[str, Any]) -> bool:
    """The row schema declares ``F_state`` or ``F_conflict`` itself: a declared value
    is never overwritten by a marker, so F gets none (lane N20, T14)."""
    collides = state_property(name) in row_schema or conflict_property(name) in row_schema
    if collides:
        logger.warning(
            "sync_conflict_marker_skipped",
            field=name,
            reason="the row schema declares a property of the marker's name; no marker is sent",
        )
    return collides


def evidence_state(
    entry: Mapping[str, Any], *, conflict_allowed: bool, field_name: str = ""
) -> FieldState | None:
    """The conflict-carrier state of one ``field_evidence`` entry, or None when it is known.

    ``conflicting`` carries its candidates (:func:`conflict_block`) only when
    ``conflict_allowed`` (the field is known not to be PII-class); otherwise, or
    when the block would break the carrier's bounds, the state travels alone.
    ``unknown`` never carries candidates. Any other state is known: no marker.
    """
    state = entry.get("state") if isinstance(entry, Mapping) else None
    if state == STATE_UNKNOWN:
        return FieldState(STATE_UNKNOWN)
    if state != STATE_CONFLICTING:
        return None
    block = None
    if conflict_allowed:
        block = conflict_block(entry.get("conflict"), field_name=field_name)
    return FieldState(STATE_CONFLICTING, block)


def _candidate_source(candidate: Mapping[str, Any]) -> str | None:
    if candidate.get("derivation"):
        return "inference"
    kinds = {
        _CANDIDATE_SOURCES.get(str(source.get("source_type")))
        for source in candidate.get("sources") or []
        if isinstance(source, Mapping)
    }
    kinds.discard(None)
    return kinds.pop() if len(kinds) == 1 else None


def _carrier_scalar(value: Any) -> bool:
    if isinstance(value, bool | int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return isinstance(value, str) and len(value) <= CONFLICT_MAX_VALUE_CHARS


_CARRIER_SOURCES = frozenset(_CANDIDATE_SOURCES.values())


def valid_conflict_block(block: Any) -> bool:
    """Whether ``block`` is a wire ``F_conflict`` of joint conflict carrier v1 (lane N20)."""
    if not isinstance(block, Mapping) or set(block) - {"candidates", "evidence_ref"}:
        return False
    if "evidence_ref" in block and not isinstance(block["evidence_ref"], str):
        return False
    candidates = block.get("candidates")
    if not isinstance(candidates, list) or not (
        CONFLICT_MIN_CANDIDATES <= len(candidates) <= CONFLICT_MAX_CANDIDATES
    ):
        return False
    return all(
        isinstance(c, Mapping)
        and set(c) == {"value", "source", "confidence"}
        and _carrier_scalar(c["value"])
        and c["source"] in _CARRIER_SOURCES
        and as_confidence(c["confidence"]) is not None
        for c in candidates
    )


def conflict_block(conflict: Any, *, field_name: str = "") -> dict[str, Any] | None:
    """``{"candidates": [...]}`` for the wire, or None: the state then travels alone.

    Joint conflict carrier v1: 2 to 8 candidates, each a scalar value (a string
    of at most 256 characters), a ``source`` (observation, claim or inference)
    and a ``confidence`` in [0, 1]. A block outside those bounds is never sent
    in part: it is omitted whole and logged (fail closed to state only).
    """
    candidates = conflict.get("candidates") if isinstance(conflict, Mapping) else None
    reason = None
    out: list[dict[str, Any]] = []
    if not isinstance(candidates, list) or not (
        CONFLICT_MIN_CANDIDATES <= len(candidates) <= CONFLICT_MAX_CANDIDATES
    ):
        reason = "candidate_count"
    else:
        for candidate in candidates:
            wire, reason = _wire_candidate(candidate)
            if wire is None:
                break
            out.append(wire)
    if reason is not None:
        logger.info("sync_conflict_block_omitted", field=field_name, reason=reason)
        return None
    return {"candidates": out}


def _wire_candidate(candidate: Any) -> tuple[dict[str, Any] | None, str | None]:
    """One evidence candidate as a carrier candidate, or (None, why it cannot be one)."""
    if not isinstance(candidate, Mapping) or not _carrier_scalar(candidate.get("value")):
        return None, "candidate_value"
    source = _candidate_source(candidate)
    if source is None:
        return None, "candidate_source"
    confidence = as_confidence(candidate.get("confidence"))
    if confidence is None:
        # Q1 (N20 SPEC): an observation states no confidence. Until the carrier
        # says how to send a candidate without one, the block is omitted.
        return None, "candidate_confidence"
    return {"value": candidate["value"], "source": source, "confidence": confidence}, None


_REJECTED = ("rejected", None)


def _allows_observed(declaration: Mapping[str, Any], line_declared: bool) -> bool:
    """Whether a full-mode field may fall back to the consumer's observation.

    Not under ``syncobserved: false``, and never for an item-provenance field of
    a row declaring ``line_provenance``: its items' provenance must equal the
    row's, which EIE sends as ``enriched``.
    """
    if not syncs_observed(declaration):
        return False
    return not (line_declared and _item_properties(declaration) is not None)


def _choose(
    name: str,
    admitted: Mapping[str, Any],
    observed: Mapping[str, Any],
    from_graph: frozenset[str],
    conflicts: frozenset[str],
    declaration: Mapping[str, Any],
    allow_observed: bool,
) -> tuple[str, Any] | None:
    """One full-mode field: (provenance, value), ``_REJECTED``, or None (G2, G5)."""
    if name in admitted and name not in from_graph and admitted[name] is not None:
        return ENRICHED, admitted[name]
    if not allow_observed:
        # syncobserved: false, or an item field of a line_provenance row: the
        # consumer writes this field itself (D1), never echo its observation.
        return None
    if name in conflicts or observed.get(name) is None:
        return None
    # A consumer observation is untyped input: one that does not match its
    # declaration is dropped here, so it can never make the row projection
    # refuse the other fields of the same row.
    if value_defects(observed[name], declaration, name):
        return _REJECTED
    return OBSERVED, observed[name]


def _labelled_item(item: Any, provenance: str) -> Any:
    return {**item, ITEM_PROVENANCE: provenance} if isinstance(item, Mapping) else item


def _confidence_companions(
    fields: Mapping[str, Any],
    provenance: Mapping[str, str],
    row_schema: Mapping[str, Any] | None,
    confidences: Mapping[str, Any],
) -> dict[str, float]:
    """``X_confidence`` for each enriched scalar value X with a valid evidence confidence.

    Enriched means a full-mode field labelled ``enriched`` (the row projection
    keeps a companion only beside such a label). An observed value never carries
    one, and neither does a legacy (unlabelled) field. A container value (a
    childsync ``map`` / ``list<map>``) has no row-level companion. A confidence
    that is absent sends none; one that is out of range, non-finite or not a
    number is omitted and logged, never clamped, and the value itself is still
    sent.
    """
    companions: dict[str, float] = {}
    for name, value in fields.items():
        if name in (SYNC_VERSION, LINE_PROVENANCE) or provenance.get(name) != ENRICHED:
            continue
        if name.endswith((ROW_PROVENANCE_SUFFIX, CONFIDENCE_SUFFIX)) or name not in confidences:
            continue
        declaration = row_schema.get(name, {}) if row_schema is not None else {}
        if isinstance(value, Mapping | list) or _item_properties(declaration) is not None:
            continue
        raw = confidences[name]
        if raw is None:
            continue
        confidence = as_confidence(raw)
        if confidence is None:
            logger.warning(
                "sync_confidence_companion_omitted",
                field=name,
                confidence=repr(raw),
                reason="not a finite number in [0.0, 1.0] (CEG A2 confidence_invalid); "
                "the value is sent without a companion, never clamped",
            )
            continue
        companions[confidence_property(name)] = confidence
    return companions


def label(
    values: Mapping[str, Any],
    provenance: Mapping[str, str],
    row_schema: Mapping[str, Any] | None,
    confidences: Mapping[str, Any] | None = None,
    states: Mapping[str, FieldState] | None = None,
) -> dict[str, Any]:
    """Attach each full-mode field's provenance by the declared convention (G1).

    When the row schema declares ``line_provenance``, keys the schema does not
    declare are dropped (wire projection drops them anyway), and a row that
    still carries a declared value also carries ``line_provenance: enriched``.
    A field set with no values sends no row.

    ``confidences`` maps a field to its admitted evidence confidence. Each
    enriched scalar value with a valid one gains ``X_confidence`` (CEG addendum
    A2 (b)), kept even when the row schema does not declare it; see
    :func:`_confidence_companions`. An ``X_confidence`` already in ``values``
    beside its value X never passes through: the labeller is its only source.
    """
    # The labeller is the only source of ``X_confidence``: a value of that name
    # beside a value field is never passed through; it is replaced by the
    # labeller's companion below, or dropped when there is no evidence.
    fields = {
        k: v
        for k, v in values.items()
        if not (k.endswith(CONFIDENCE_SUFFIX) and k[: -len(CONFIDENCE_SUFFIX)] in values)
    }
    companions = (
        _confidence_companions(fields, provenance, row_schema, confidences) if confidences else {}
    )
    for name, source in provenance.items():
        if name not in fields or row_schema is None:
            continue
        declaration = row_schema.get(name, {})
        if _item_properties(declaration) is not None:
            value = fields[name]
            fields[name] = (
                [_labelled_item(item, source) for item in value]
                if isinstance(value, list)
                else _labelled_item(value, source)
            )
        else:
            fields[provenance_property(name)] = source
    if row_schema is not None and declares_line_provenance(row_schema):
        # Keys the endpoint does not declare never reach the wire (the row
        # projection drops them), so they are dropped here: the echo guard then
        # sees the row CEG would receive, and a row left with only
        # ``line_provenance`` is recognised as empty.
        fields = {k: v for k, v in fields.items() if k in row_schema and k != LINE_PROVENANCE}
        # Lane N20: each marker field's state (and candidates) rides the row
        # under the same line_provenance: enriched as a value would. The value
        # itself is not in the row: the field had none to send.
        for name, marker in (states or {}).items():
            if name in fields:
                continue
            fields[state_property(name)] = marker.state
            if marker.conflict is not None:
                fields[conflict_property(name)] = marker.conflict
        if any(key != SYNC_VERSION for key in fields):
            fields[LINE_PROVENANCE] = ENRICHED
    # A companion travels only with its value: one whose value did not survive
    # the filter above is not sent.
    for companion, confidence in companions.items():
        if companion[: -len(CONFIDENCE_SUFFIX)] in fields:
            fields[companion] = confidence
    return fields


def _carries_companion(value: Any) -> bool:
    """Whether a value can carry a row-level ``X_confidence`` (a scalar, not a container)."""
    return not isinstance(value, Mapping | list)


def _marker_values(fields: Mapping[str, Any], name: str) -> dict[str, Any]:
    """The conflict-carrier companions ``fields`` carries for field ``name`` (lane N20)."""
    keys = (state_property(name), conflict_property(name))
    return {key: fields[key] for key in keys if key in fields}


def apply_echo_guard(
    fields: Mapping[str, Any],
    provenance: Mapping[str, str],
    settled: Mapping[str, Mapping[str, Any]],
    states: Mapping[str, FieldState] | None = None,
) -> dict[str, Any]:
    """Drop full-mode fields the graph provably holds already (G4).

    ``settled`` maps a field to the labelled values (``F`` and, for a row field,
    ``F_provenance``) the store may suppress against -- only fields whose every
    sent intent ended acknowledged (``pg_store.graph_sync_settled_fields``).
    Legacy fields are never suppressed. ``line_provenance`` is row metadata and
    is never suppressed while the row still carries a value; a row left with no
    value field is empty and sends nothing.

    Lane L10-c4 (M-L10C4-C, M-XCONF-2): an enriched field is suppressed only
    when its companion state matches too -- the same ``X_confidence``, or none
    on both sides. The settled history carries ``X_confidence`` for the field
    only when an acknowledged intent recorded it (:data:`COMPANION_STATE`; None
    is "settled absent"); without that record the state is unknown and the
    field is resent (fail toward re-send). The record itself is written by
    :func:`record_companion_state` on the guarded field set.
    """
    kept = dict(fields)
    kept.pop(COMPANION_STATE, None)  # record_companion_state is this record's only source
    kept.pop(MARKER_STATE, None)
    for name in states or {}:
        # Lane N20: a marker the graph provably holds already (the same state and
        # candidates, settled by an acknowledged intent) is not sent again. A
        # changed marker, or one the graph does not hold, is sent.
        markers = _marker_values(kept, name)
        if markers and name not in kept and dict(settled.get(name) or {}) == markers:
            for key in markers:
                kept.pop(key, None)
    for name in provenance:
        known = settled.get(name)
        if known is None or name not in kept:
            continue
        companion = provenance_property(name)
        confidence = confidence_property(name)
        current = {name: kept[name]}
        # ``line_provenance`` is row metadata, never a field's companion (an
        # item field ``line`` has none): it is neither compared nor removed. The
        # settled history may still pair it with ``line``, so it is ignored there.
        if companion in kept and companion != LINE_PROVENANCE:
            current[companion] = kept[companion]
        settled_value = {k: v for k, v in known.items() if k not in (LINE_PROVENANCE, confidence)}
        if provenance.get(name) == ENRICHED and _carries_companion(kept[name]):
            # M-L10C4-C: the settled companion state must be known and equal --
            # present with the same value, or absent on both sides. "Settled
            # present, current absent" and the reverse both resend.
            if confidence not in known or known[confidence] != kept.get(confidence):
                continue
        elif confidence in kept and known.get(confidence) != kept[confidence]:
            # A2 (b): a new confidence the graph does not hold yet resends.
            continue
        if settled_value == current:
            kept.pop(name, None)
            if companion != LINE_PROVENANCE:
                kept.pop(companion, None)
            # A2 (b): confidence moves with its value, never sent without it.
            kept.pop(confidence, None)
    # Row metadata alone is not a row: once the guard has suppressed every value,
    # nothing is sent. The loop above never removes ``line_provenance``; a row
    # the guard suppressed nothing from is returned as it came.
    if (
        len(kept) < len(fields) - (COMPANION_STATE in fields) - (MARKER_STATE in fields)
        and set(kept) == {LINE_PROVENANCE}
        and kept[LINE_PROVENANCE] == ENRICHED
    ):
        return {}
    return kept


def record_companion_state(
    fields: Mapping[str, Any],
    provenance: Mapping[str, str],
    states: Mapping[str, FieldState] | None = None,
) -> dict[str, Any]:
    """``fields`` with the companion state of each enriched scalar it carries (L10-c4).

    Called on the guarded field set (``handlers.converge_graph_fields``, right
    after :func:`apply_echo_guard`): :data:`COMPANION_STATE` maps each enriched
    scalar value field to its ``X_confidence``, or None when it is sent without
    one. An acknowledged intent settles that state for the echo guard
    (``pg_store.settled_graph_fields``). A field set with no such field is
    returned unchanged; the row projection never sends the record.
    """
    recorded = {k: v for k, v in fields.items() if k not in (COMPANION_STATE, MARKER_STATE)}
    # Lane N20: the markers each marker field is sent with, so an acknowledged
    # intent settles them for the echo guard (pg_store.settled_graph_fields).
    markers = {
        name: _marker_values(recorded, name)
        for name in (states or {})
        if name not in recorded and _marker_values(recorded, name)
    }
    if markers:
        recorded[MARKER_STATE] = markers
    state = {
        name: recorded.get(confidence_property(name))
        for name, source in provenance.items()
        if source == ENRICHED and name in recorded and _carries_companion(recorded[name])
    }
    if state:
        recorded[COMPANION_STATE] = state
    return recorded

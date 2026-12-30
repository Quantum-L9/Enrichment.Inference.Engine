"""
--- L9_META ---
l9_schema: 1
origin: engine-specific
engine: enrichment
layer: [engines]
tags: [convergence, observations, inference, provenance]
owner: engine-team
status: active
--- /L9_META ---

Qualification of request v2.1 observations into inference premises.

Behind ``settings.l9_observation_premises_enabled`` (env
``L9_OBSERVATION_PREMISES_ENABLED``, default off). With the flag off nothing here
runs, and observations are evidence only (``observation_evidence``).
``settings.l9_observation_premises_tenants`` narrows the flag to the tenants it
names; for every other tenant it is off (``premises_enabled``).

With the flag on, the observations of one field are qualified before inference.

* **Admissibility.** A property may declare ``evidence_classes``, the
  ``source_kind`` values that can evidence it. An observation of another class
  is kept and reported as inadmissible. It is never that field's evidence and
  never a premise. A property that declares no list admits every class.
* **One value.** Admissible observations that agree, by the same value and unit
  identity ``observation_evidence`` uses, qualify their value.
* **Supersession.** Disagreeing values are told apart only by the observations'
  own ``observed_at``. When every observation of one value is strictly later
  than every observation of each other value, that value is current and the
  others are ``superseded`` (a stale statement, never a contradiction).
* **Unit.** A qualified value is a premise only when its stated ``unit`` is the
  unit the property declares (no unit on both sides counts as equal). Nothing
  is converted. A value on another scale stays evidence only.
* **Contradiction.** Anything else (a time missing, equal times, or interleaved
  times) stays ``conflicting``. Nothing is reconciled, and no premise is taken.

A qualified value becomes a premise: inference may read it, it is never
admitted, and every derivation that used it names its ``source_ref`` values.
Nothing here names a cartridge, a field, a source kind or a domain.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from .observation_evidence import _value_key

if TYPE_CHECKING:
    from app.core.config import Settings

OBSERVED = "observed"
SUPERSEDED = "superseded"
CONFLICTING = "conflicting"
INADMISSIBLE = "inadmissible"
EVIDENCE_CLASSES_KEY = "evidence_classes"


def premises_enabled(settings: Settings, tenant_id: str | None) -> bool:
    """Is the flag on for this tenant? A nonempty list covers exactly the tenants it names."""
    if not getattr(settings, "l9_observation_premises_enabled", False):
        return False
    listed = getattr(settings, "l9_observation_premises_tenants", "")
    if not isinstance(listed, str) or not listed.strip():
        return True
    return tenant_id in {name.strip() for name in listed.split(",") if name.strip()}


@dataclass(frozen=True)
class FieldQualification:
    """What one field's observations qualify to."""

    field: str
    # observed | superseded | conflicting | inadmissible
    state: str
    # The admissible observations of the current value (observed, superseded).
    current: tuple[Mapping[str, Any], ...] = ()
    # Older values, one tuple of observations per value (superseded only).
    superseded: tuple[tuple[Mapping[str, Any], ...], ...] = ()
    # Observations whose source_kind the field does not admit.
    inadmissible: tuple[Mapping[str, Any], ...] = ()
    # The current value's stated unit is not the property's declared unit, so a
    # rule would compare it on the wrong scale. Evidence only, never a premise.
    unit_mismatch: bool = False

    @property
    def is_premise(self) -> bool:
        return (
            self.state in (OBSERVED, SUPERSEDED) and bool(self.current) and not self.unit_mismatch
        )

    @property
    def value(self) -> Any:
        return self.current[0]["value"] if self.current else None

    @property
    def source_refs(self) -> list[str]:
        return [o["source_ref"] for o in self.current]

    @property
    def confidence(self) -> float | None:
        """One consumer-stated confidence for the current value, else None."""
        stated = {o["confidence"] for o in self.current if "confidence" in o}
        return next(iter(stated)) if len(stated) == 1 else None


@dataclass(frozen=True)
class Qualification:
    """Every observed field's qualification, in first-seen order."""

    fields: dict[str, FieldQualification] = field(default_factory=dict)
    # The observations that may evidence their field, in request order.
    admissible: tuple[Mapping[str, Any], ...] = ()

    def premises(self) -> dict[str, Any]:
        return {name: q.value for name, q in self.fields.items() if q.is_premise}

    def premise_sources(self) -> dict[str, list[str]]:
        return {name: q.source_refs for name, q in self.fields.items() if q.is_premise}

    def stated_confidence(self) -> dict[str, float]:
        return {
            name: q.confidence
            for name, q in self.fields.items()
            if q.is_premise and q.confidence is not None
        }

    def unit_mismatches(self) -> list[str]:
        return [name for name, q in self.fields.items() if q.unit_mismatch]

    def inadmissible(self) -> dict[str, tuple[Mapping[str, Any], ...]]:
        return {name: q.inadmissible for name, q in self.fields.items() if q.inadmissible}


def evidence_classes(
    declarations: Mapping[str, Iterable[Mapping[str, Any]]] | None, name: str
) -> frozenset[str] | None:
    """The source kinds a field admits, or None when no declaration restricts them."""
    classes: set[str] = set()
    restricted = False
    for prop in (declarations or {}).get(name, ()):
        declared = prop.get(EVIDENCE_CLASSES_KEY)
        if declared is not None:
            restricted = True
            classes.update(declared)
    return frozenset(classes) if restricted else None


def declared_unit(
    declarations: Mapping[str, Iterable[Mapping[str, Any]]] | None, name: str
) -> str | None:
    """The unit a property declares, or None when it declares none."""
    for prop in (declarations or {}).get(name, ()):
        unit = prop.get("unit")
        if isinstance(unit, str) and unit:
            return unit
    return None


def _instant(observation: Mapping[str, Any]) -> datetime | None:
    stamp = observation.get("observed_at")
    if not isinstance(stamp, str):
        return None
    try:
        parsed = datetime.fromisoformat(stamp)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _current_group(
    groups: list[tuple[Mapping[str, Any], ...]],
) -> tuple[Mapping[str, Any], ...] | None:
    """The one value every other value precedes in time, or None (a contradiction)."""
    spans: list[tuple[datetime, datetime]] = []
    for group in groups:
        instants = [_instant(o) for o in group]
        if any(t is None for t in instants):
            return None
        known = [t for t in instants if t is not None]
        spans.append((min(known), max(known)))
    for index, (earliest, _latest) in enumerate(spans):
        others = [span for i, span in enumerate(spans) if i != index]
        if all(latest < earliest for _first, latest in others):
            return groups[index]
    return None


def _qualify_field(
    name: str,
    observed: list[Mapping[str, Any]],
    declarations: Mapping[str, Iterable[Mapping[str, Any]]] | None,
) -> FieldQualification:
    admits = evidence_classes(declarations, name)
    admissible = [o for o in observed if admits is None or o["source_kind"] in admits]
    inadmissible = tuple(o for o in observed if not any(o is a for a in admissible))
    groups: dict[Any, list[Mapping[str, Any]]] = {}
    for observation in admissible:
        groups.setdefault(_value_key(observation), []).append(observation)
    values = [tuple(group) for group in groups.values()]
    if not values:
        return FieldQualification(name, INADMISSIBLE, inadmissible=inadmissible)
    if len(values) == 1:
        qualified = FieldQualification(name, OBSERVED, current=values[0], inadmissible=inadmissible)
    else:
        current = _current_group(values)
        if current is None:
            return FieldQualification(name, CONFLICTING, inadmissible=inadmissible)
        qualified = FieldQualification(
            name,
            SUPERSEDED,
            current=current,
            superseded=tuple(group for group in values if group is not current),
            inadmissible=inadmissible,
        )
    # A premise is read on the property's own scale: its stated unit must be
    # the declared one (both absent counts as equal). No unit is converted.
    expected = declared_unit(declarations, name)
    if any(o.get("unit") != expected for o in qualified.current):
        return FieldQualification(
            name,
            qualified.state,
            current=qualified.current,
            superseded=qualified.superseded,
            inadmissible=qualified.inadmissible,
            unit_mismatch=True,
        )
    return qualified


def qualify(
    observations: Iterable[Mapping[str, Any]],
    declarations: Mapping[str, Iterable[Mapping[str, Any]]] | None,
) -> Qualification:
    """Qualify validated v2.1 observations field by field (see module docstring)."""
    ordered = tuple(observations)
    by_field: dict[str, list[Mapping[str, Any]]] = {}
    for observation in ordered:
        by_field.setdefault(observation["field"], []).append(observation)
    qualified = {
        name: _qualify_field(name, observed, declarations) for name, observed in by_field.items()
    }
    refused = {id(o) for q in qualified.values() for o in q.inadmissible}
    return Qualification(qualified, tuple(o for o in ordered if id(o) not in refused))

"""
Consensus Engine — Weighted multi-variation synthesis.

Synthesizes N variations into single consensus output:
  - Type-aware value selection (mode for strings, median for numbers)
  - Agreement gating: the share of replies carrying the selected value must
    clear the consensus (agreement) threshold
  - Per-field score: a bounded, uncalibrated heuristic (see _field_score).
    Agreement never raises it above the provider's own assertion, duplication
    never raises it, and dissent among distinct values lowers it.

Input: list[dict[str, Any]] — validated responses from N Sonar variations
Output: dict with "fields", "confidence", "per_field_confidence"

Called by: enrichment_orchestrator.py after variation validation
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

import structlog

from app.utils.safe_convert import normalize_confidence, safe_float

logger = structlog.get_logger("consensus")


def apply_field_confidence_thresholds(
    variations: list[dict[str, Any]],
    field_thresholds: Mapping[str, float],
    *,
    requested_fields: Iterable[str] = (),
    default_threshold: float | None = None,
) -> list[dict[str, Any]]:
    """Keep a field only when this reply's confidence clears that field's bar.

    A field's bar is its ``field_thresholds`` entry. A requested field the map
    omits inherits ``default_threshold`` (the field confidence threshold, never
    the agreement threshold). A field that is neither named in the map nor
    requested is unsolicited and dropped, as is any requested field when no
    ``default_threshold`` is given.
    """
    requested = frozenset(requested_fields)
    filtered: list[dict[str, Any]] = []
    for variation in variations:
        confidence = normalize_confidence(variation.get("confidence"))
        kept: dict[str, Any] = {"confidence": variation.get("confidence")}
        for key, value in variation.items():
            if key == "confidence":
                continue
            required = _resolved_threshold(key, field_thresholds, requested, default_threshold)
            if required is None or confidence < required:
                continue
            if value in (None, "", [], {}):
                continue
            kept[key] = value
        filtered.append(kept)
    return filtered


def apply_field_score_thresholds(
    synthesis: dict[str, Any],
    field_thresholds: Mapping[str, float],
    *,
    requested_fields: Iterable[str] = (),
    default_threshold: float | None = None,
) -> dict[str, Any]:
    """Drop a synthesized field whose final score is below that field's bar.

    The per-reply filter above judges each reply's raw confidence; this judges
    the score the response will carry, so agreement or a synthetic value can
    never deliver a field below its consumer bar. Bars resolve exactly as in
    ``apply_field_confidence_thresholds``.
    """
    requested = frozenset(requested_fields)
    fields: dict[str, Any] = {}
    scores: dict[str, float] = {}
    for name, value in synthesis.get("fields", {}).items():
        score = normalize_confidence(synthesis.get("per_field_confidence", {}).get(name))
        required = _resolved_threshold(name, field_thresholds, requested, default_threshold)
        if required is None or score < required:
            logger.debug("field_below_field_threshold", field=name, score=score, threshold=required)
            continue
        fields[name] = value
        scores[name] = score
    return {
        **synthesis,
        "fields": fields,
        "per_field_confidence": scores,
        "confidence": sum(scores.values()) / len(scores) if scores else 0.0,
    }


def _resolved_threshold(
    name: str,
    field_thresholds: Mapping[str, float],
    requested: frozenset[str],
    default_threshold: float | None,
) -> float | None:
    """A field's bar: its map entry, else the default when it was requested."""
    required = field_thresholds.get(name)
    if required is None and name in requested:
        return default_threshold
    return required


def synthesize(
    variations: list[dict[str, Any]],
    threshold: float = 0.6,
    total_attempted: int = 5,
    optional_numbers: Mapping[str, frozenset[str]] | None = None,
) -> dict[str, Any]:
    """
    Synthesize consensus from multiple enrichment variations.

    Parameters
    ----------
    variations : list[dict]
        Validated responses from N Sonar API calls
    threshold : float
        Minimum agreement ratio to include field (default 0.6)
    total_attempted : int
        Replies the agreement ratio is measured over (the caller passes the
        valid replies, so a failed call is never a dissenting vote)
    optional_numbers : Mapping[str, frozenset[str]] | None
        Per list field, the optional number properties of its elements. The
        replies agree on the elements without them; each number is then voted
        on by itself (``_settle_numbers``)

    Returns
    -------
    dict with:
        - fields: dict[str, Any] — consensus values
        - confidence: float — mean of the per-field scores
        - per_field_confidence: dict[str, float] — bounded uncalibrated
          per-field score (``_field_score``), never a calibrated probability
        - disputed_properties: dict[str, list] — per field, the numbers left out
          for want of agreement; the key is absent when there are none
    """
    if not variations:
        return {
            "fields": {},
            "confidence": 0.0,
            "per_field_confidence": {},
        }

    all_fields = _get_all_fields(variations)
    consensus_fields: dict[str, Any] = {}
    per_field_confidence: dict[str, float] = {}
    disputed_properties: dict[str, list[dict[str, Any]]] = {}

    for field in all_fields:
        # An empty value is the absence of an answer, not an answer: it neither
        # becomes an enriched field nor counts toward agreement.
        values = [v.get(field) for v in variations if field in v and not _is_empty(v.get(field))]

        if not values:
            continue

        numbers = (optional_numbers or {}).get(field, frozenset())
        stated = values
        if numbers:
            values = [_without_numbers(v, numbers) for v in stated]

        # Agreement among the replies is the admission gate only.
        agreement = _calculate_field_confidence(values, total_attempted)
        if agreement < threshold:
            logger.debug(
                "field_below_threshold",
                field=field,
                confidence=agreement,
                threshold=threshold,
            )
            continue

        winning_value = _select_value(values)
        confidences = [
            normalize_confidence(v.get("confidence"))
            for v in variations
            if field in v and not _is_empty(v.get(field))
        ]
        per_field_confidence[field] = _field_score(
            winning_value, list(zip(values, confidences, strict=True))
        )
        if numbers:
            winner = _value_key(winning_value)
            winning_value, disputed = _settle_numbers(
                winning_value,
                [
                    full
                    for full, bare in zip(stated, values, strict=True)
                    if _value_key(bare) == winner
                ],
                numbers,
                threshold,
            )
            if disputed:
                disputed_properties[field] = disputed
        consensus_fields[field] = winning_value

    # Calculate aggregate confidence
    aggregate_confidence = (
        sum(per_field_confidence.values()) / len(per_field_confidence)
        if per_field_confidence
        else 0.0
    )

    logger.info(
        "consensus_synthesized",
        fields=len(consensus_fields),
        variations=len(variations),
        aggregate_confidence=round(aggregate_confidence, 3),
    )

    return {
        "fields": consensus_fields,
        "confidence": aggregate_confidence,
        "per_field_confidence": per_field_confidence,
        **({"disputed_properties": disputed_properties} if disputed_properties else {}),
    }


def _without_numbers(value: Any, numbers: frozenset[str]) -> Any:
    """A list value without its elements' optional numbers; equal elements become one."""
    if not isinstance(value, list):
        return value
    bare: list[Any] = []
    for element in value:
        kept = _bare(element, numbers)
        if kept not in bare:
            bare.append(kept)
    return bare


def _bare(element: Any, numbers: frozenset[str]) -> Any:
    if not isinstance(element, Mapping):
        return element
    return {key: value for key, value in element.items() if key not in numbers}


def _settle_numbers(
    agreed: Any, replies: list[Any], numbers: frozenset[str], threshold: float
) -> tuple[Any, list[dict[str, Any]]]:
    """Give the agreed elements back the numbers enough of ``replies`` state alike.

    ``replies`` are the full values of the replies that agreed. A number needs the
    same share of them as a field needs of all replies, and one clear winner. One
    that falls short is left out and returned as disputed with every value stated:
    a consumer may read a missing bound as "no limit", which no reply said.
    """
    if not isinstance(agreed, list):
        return agreed, []
    settled: list[Any] = []
    disputed: list[dict[str, Any]] = []
    for element in agreed:
        if not isinstance(element, Mapping):
            settled.append(element)
            continue
        # Per reply, the numbers of each of its elements that is this one.
        stated = [
            [
                {name: member[name] for name in sorted(numbers) if member.get(name) is not None}
                for member in reply
                if _bare(member, numbers) == element
            ]
            for reply in replies
        ]
        ranges = _agreed_ranges(stated, numbers, threshold)
        settled.extend({**element, **kept} for kept in ranges)
        given = [one for each in stated for one in each]
        for name in sorted(numbers):
            values = _distinct([one[name] for one in given if name in one])
            if values and not any(name in kept for kept in ranges):
                disputed.append({"element": dict(element), "property": name, "values": values})
    return settled, disputed


def _agreed_ranges(
    stated: list[list[dict[str, Any]]], numbers: frozenset[str], threshold: float
) -> list[dict[str, Any]]:
    """The numbers of one element, given what each reply states for it.

    A reply that states the element more than once gives alternative ranges.
    Those are judged together and never mixed into a range no reply stated.
    """
    if any(len(each) != 1 for each in stated):
        whole: list[dict[str, Any]] | None = _clear_winner(stated, len(stated), threshold)
        return whole or [{}]
    kept: dict[str, Any] = {}
    for name in sorted(numbers):
        winner = _clear_winner(
            [each[0][name] for each in stated if name in each[0]], len(stated), threshold
        )
        if winner is not None:
            kept[name] = winner
    return [kept]


def _clear_winner(values: list[Any], total: int, threshold: float) -> Any:
    """The one value enough of ``total`` replies gave; None on a tie or too few."""
    ranked = Counter(_value_key(v) for v in values).most_common(2)
    if not ranked or ranked[0][1] / total < threshold:
        return None
    if len(ranked) > 1 and ranked[1][1] == ranked[0][1]:
        return None
    return next(v for v in values if _value_key(v) == ranked[0][0])


def _distinct(values: list[Any]) -> list[Any]:
    first: dict[tuple[str, Any], Any] = {}
    for value in values:
        first.setdefault(_value_key(value), value)
    return list(first.values())


def _value_key(value: Any) -> tuple[str, Any]:
    """The one key that decides whether two replies gave the same value.

    Selection, the agreement gate and score support all use it, so the score
    can never borrow confidence from a spelling or type that lost the pick.
    A genuine number compares by numeric value (3 and 3.0 agree); anything
    else by its exact text ("Boston" and "boston", True and "true", differ).
    """
    if _is_number(value):
        return ("number", safe_float(value))
    return ("text", str(value))


def _field_score(selected: Any, observations: list[tuple[Any, float]]) -> float:
    """Bounded, uncalibrated score for the selected value of one field.

    ``observations`` are the (value, normalized provider confidence) pairs of
    the replies that answered this field.

    support: the strongest provider assertion made for exactly the selected
        value. A numeric median no reply stated is supported only as strongly
        as the weaker of the observations it was computed from.
    distinct_share: 1 / (number of distinct values answered). Repeated replies
        of one provider are not independent evidence (no reply carries
        per-field provenance), so identical values count once: duplicating a
        reply cannot raise the score, and dissent lowers it.

    score = min(support, distinct_share). One reply scores its own assertion,
    never the 1/1 self-agreement of 1.0, and a raw 0 stays 0.
    """
    if not observations:
        return 0.0
    selected_key = _value_key(selected)
    supporting = [conf for value, conf in observations if _value_key(value) == selected_key]
    support = max(supporting) if supporting else _median_support(observations)
    distinct = {_value_key(value) for value, _ in observations}
    return min(support, 1.0 / len(distinct))


def _median_support(observations: list[tuple[Any, float]]) -> float:
    """Support for a median no reply stated: the weaker of its middle values."""
    ordered = sorted(observations, key=lambda o: safe_float(o[0]))
    n = len(ordered)
    middle = ordered[n // 2 - 1 : n // 2 + 1] if n % 2 == 0 else [ordered[n // 2]]
    return min(conf for _, conf in middle)


def _calculate_field_confidence(values: list[Any], total_attempted: int) -> float:
    """Agreement ratio for a single field: replies carrying the modal value.

    Logic:
      - 5/5 agree → 1.0
      - 4/5 agree → 0.8
      - 3/5 agree → 0.6
      - All different → 1/5

    This is the admission gate only, not the field's score. The former 0.2
    floor is gone: it let total disagreement pass any threshold at or below
    0.2.
    """
    if not values or total_attempted <= 0:
        return 0.0

    value_counts = Counter(_value_key(v) for v in values)
    max_agreement = max(value_counts.values())
    return max_agreement / total_attempted


# Keys `validate_response` attaches to every normalized variation that are
# response metadata, not enriched domain fields. `confidence` in particular is
# guaranteed present on each variation, so without this exclusion it wins
# consensus on every pass and reaches consumers as an enriched field named
# "confidence" (observed on the live Odoo -> Gate -> EIE rail).
_RESPONSE_META_KEYS: frozenset[str] = frozenset({"confidence"})


def _get_all_fields(variations: list[dict[str, Any]]) -> set[str]:
    """Extract unique enriched field names across all variations.

    Response metadata keys are excluded: they describe the variation, they are
    not values the caller asked to enrich.
    """
    fields: set[str] = set()
    for v in variations:
        fields.update(k for k in v if k not in _RESPONSE_META_KEYS)
    return fields


def _is_empty(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


def _is_number(value: Any) -> bool:
    # bool subclasses int; a boolean is a categorical answer, not a quantity.
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _select_value(values: list[Any]) -> Any:
    """
    Select winning value from variations.

    Strategy:
      - Numbers (genuine int/float only): median; an int median stays an int
      - Strings: mode (most common) — "02139" is a string, never a number
      - Booleans: mode
      - Mixed: mode
    """
    if not values:
        return None

    if all(_is_number(v) for v in values):
        median = _median([safe_float(v) for v in values])
        if all(isinstance(v, int) for v in values) and median.is_integer():
            return int(median)
        return median

    # Mode over the shared value key; the first reply carrying the modal key
    # supplies the returned value, so its original type is kept.
    most_common = Counter(_value_key(v) for v in values).most_common(1)[0][0]
    return next(v for v in values if _value_key(v) == most_common)


def _median(numbers: list[float]) -> float:
    """Calculate median of numeric list."""
    sorted_nums = sorted(numbers)
    n = len(sorted_nums)
    if n % 2 == 0:
        return (sorted_nums[n // 2 - 1] + sorted_nums[n // 2]) / 2
    return sorted_nums[n // 2]

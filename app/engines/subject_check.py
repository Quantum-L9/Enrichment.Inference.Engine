"""
--- L9_META ---
l9_schema: 1
origin: engine-specific
engine: enrichment
layer: [engines]
tags: [convergence, evidence, identity]
owner: engine-team
status: active
--- /L9_META ---

Did a provider reply describe the company the request is about?

The prompt asks each reply for a ``subject``: the name and city it found. The
identity compared is the name and city the cartridge's ``key_fields`` declare; the
request's ``parent_company`` is a second accepted name. Equal names match; when one only contains the other, both cities
must be stated and agree, and the match is flagged as partial. Any other name, or
another city, loses its vote and stays evidence. A reply that states no name is
admitted and flagged.

The outcome is stated beside a field's evidence and changes nothing else there:
``subject_check`` is ``partial_match`` or ``unconfirmed`` when any voting reply that
gave the field was, or ``mismatched`` when none voted. It is absent when every one
named the requested company, or no check ran. ``mismatched_replies`` lists what
the replies that lost their vote said.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ..utils.safe_convert import normalize_confidence

#: Failure reason of a pass in which every valid reply described another company.
SUBJECT_MISMATCH = "subject_mismatch"

CONFIRMED = "confirmed"
PARTIAL_MATCH = "partial_match"
UNCONFIRMED = "unconfirmed"
MISMATCHED = "mismatched"
#: What a field reports when its replies differ: the check a reviewer most needs to see.
_REPORTED = {MISMATCHED: 0, CONFIRMED: 1, UNCONFIRMED: 2, PARTIAL_MATCH: 3}

NAME_FIELD = "name"
CITY_FIELD = "city"
#: A site may be published under its parent company's name.
PARENT_NAME_FIELD = "parent_company"

_LEGAL_SUFFIXES = frozenset(
    {"inc", "incorporated", "llc", "co", "corp", "corporation", "company"}
    | {"ltd", "limited", "lp", "llp"}
)
_CITY_ABBREVIATIONS = {"st": "saint", "ste": "sainte", "ft": "fort", "mt": "mount"}


@dataclass(frozen=True)
class ExpectedSubject:
    """The requested company: its accepted names and its city, normalised; empty when not stated."""

    names: tuple[str, ...]
    city: str


def normalized_name(value: Any) -> str:
    """A company name with case, punctuation and trailing legal suffixes ignored."""
    text = " ".join(value.split()).casefold() if isinstance(value, str) else ""
    text = text.replace("&", " and ")
    # "L.L.C." loses its inner dots, so the suffix is one word.
    text = re.sub(r"\b(\w)\.(?=\w\.)", r"\1", text).replace(".", " ")
    words = re.sub(r"[^\w\s]", " ", text).split()
    while len(words) > 1 and words[-1] in _LEGAL_SUFFIXES:
        words.pop()
    return " ".join(words)


def normalized_city(value: Any) -> str:
    """A city without case, accents, punctuation or a ", ST" tail; "St. Louis" is "saint louis"."""
    if not isinstance(value, str):
        return ""
    folded = unicodedata.normalize("NFKD", value.split(",")[0]).casefold()
    plain = "".join(c for c in folded if not unicodedata.combining(c))
    words = re.sub(r"[^\w\s]", " ", plain).split()
    return " ".join(_CITY_ABBREVIATIONS.get(word, word) for word in words)


def expected_subject(
    spec: Mapping[str, Any] | None, node: str | None, entity: Mapping[str, Any]
) -> ExpectedSubject | None:
    """The requested company, or None when the cartridge does not key the node by name."""
    registry = (spec or {}).get("semantic_registry") or {}
    keys = {
        key
        for declared in registry.get("canonical_entities") or []
        if node is None or declared.get("entity_type") == node
        for key in declared.get("key_fields") or []
    }
    if NAME_FIELD not in keys:
        return None
    names = (normalized_name(entity.get(field)) for field in (NAME_FIELD, PARENT_NAME_FIELD))
    return ExpectedSubject(
        names=tuple(name for name in names if name),
        city=normalized_city(entity.get(CITY_FIELD)) if CITY_FIELD in keys else "",
    )


def _stated(reply: Any) -> Mapping[str, Any]:
    subject = reply.get("subject") if isinstance(reply, Mapping) else None
    return subject if isinstance(subject, Mapping) else {}


def _contained(one: str, other: str) -> bool:
    """One holds the other as whole words."""
    return f" {one} " in f" {other} " or f" {other} " in f" {one} "


def check_subject(expected: ExpectedSubject, reply: Any) -> str:
    """Compare the reply's stated subject with every name the request carries.

    CONFIRMED: an equal name. PARTIAL_MATCH: a contained name in the same stated
    city. UNCONFIRMED: no name to compare. MISMATCHED: anything else.
    """
    stated = _stated(reply)
    name, city = normalized_name(stated.get(NAME_FIELD)), normalized_city(stated.get(CITY_FIELD))
    if city and expected.city and city != expected.city:
        return MISMATCHED
    if not name or not expected.names:
        return UNCONFIRMED
    if name in expected.names:
        return CONFIRMED
    same_city = bool(city and expected.city)  # differing cities returned above
    if same_city and any(_contained(name, known) for known in expected.names):
        return PARTIAL_MATCH
    return MISMATCHED


def subject_notes(
    voting: Iterable[tuple[str, Mapping[str, Any]]],
    mismatched: Iterable[tuple[Any, Mapping[str, Any]]],
) -> dict[str, dict[str, Any]]:
    """Per field: what the check found for the replies that gave it, and what others said.

    ``voting`` pairs each reply's check with its validated fields; ``mismatched``
    pairs each raw reply with its validated fields.
    """
    notes: dict[str, dict[str, Any]] = {}
    for raw, reply in mismatched:
        subject = {
            key: value[:256]
            for key in (NAME_FIELD, CITY_FIELD)
            if isinstance(value := _stated(raw).get(key), str)
        }
        for name, value in _values(reply):
            note = notes.setdefault(name, {"subject_check": MISMATCHED, "mismatched_replies": []})
            note["mismatched_replies"].append(
                {
                    "value": value,
                    "confidence": normalize_confidence(reply.get("confidence")),
                    "subject": subject,
                }
            )
    for check, reply in voting:
        for name, _ in _values(reply):
            note = notes.setdefault(name, {"subject_check": MISMATCHED})
            note["subject_check"] = max(note["subject_check"], check, key=_REPORTED.__getitem__)
    for note in notes.values():
        if note["subject_check"] == CONFIRMED:
            del note["subject_check"]
    return notes


def _values(reply: Mapping[str, Any]) -> list[tuple[str, Any]]:
    return [(k, v) for k, v in reply.items() if k != "confidence" and v not in (None, "", [], {})]


def attach_subject_notes(
    evidence: Mapping[str, dict[str, Any]],
    notes_by_pass: Mapping[int, Mapping[str, Mapping[str, Any]]],
    supplied_by: Mapping[str, int],
) -> None:
    """State the check on each entry. ``supplied_by``: the pass whose replies the entry reports."""
    for name, entry in evidence.items():
        status = notes_by_pass.get(supplied_by.get(name, 0), {}).get(name, {}).get("subject_check")
        if status:
            entry["subject_check"] = status
        others = [
            reply
            for notes in notes_by_pass.values()
            for reply in notes.get(name, {}).get("mismatched_replies", ())
        ]
        if others:
            entry["mismatched_replies"] = others

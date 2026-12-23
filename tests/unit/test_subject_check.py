"""Which company a provider reply describes: name, city and cartridge-key rules."""

from __future__ import annotations

from typing import Any

import pytest

from app.engines.subject_check import (
    CONFIRMED,
    MISMATCHED,
    PARTIAL_MATCH,
    UNCONFIRMED,
    attach_subject_notes,
    check_subject,
    expected_subject,
    normalized_name,
    subject_notes,
)
from app.services.prompt_builder import build_prompt
from app.services.validation_engine import validate_response

pytestmark = pytest.mark.unit


def _spec(*key_fields: str, node: str = "Site") -> dict[str, Any]:
    entity = {"entity_type": node, "key_fields": list(key_fields)}
    return {"semantic_registry": {"canonical_entities": [entity]}}


def _check(entity: dict[str, Any], subject: Any) -> str:
    expected = expected_subject(_spec("name", "city", "state"), "Site", entity)
    assert expected is not None
    return check_subject(expected, {"subject": subject})


@pytest.mark.parametrize(
    ("raw", "normalized"),
    [
        ("Acme Plastics, Inc.", "acme plastics"),
        ("ACME  Plastics L.L.C.", "acme plastics"),
        ("Smith & Sons Co., Ltd.", "smith and sons"),
        ("Company", "company"),  # a name that is only a suffix keeps it
        ("Müller Kunststoffe", "muller kunststoffe"),
        ("Joe’s Scrap, Inc.", "joes scrap"),
        ("N/A", ""),
        ("Unknown", ""),
        ("Unknown Plastics", "unknown plastics"),
        (None, ""),
        (7, ""),
    ],
)
def test_names_ignore_case_punctuation_and_legal_suffixes(raw: Any, normalized: str) -> None:
    assert normalized_name(raw) == normalized


@pytest.mark.parametrize(
    ("subject", "outcome"),
    [
        ({"name": "Acme Plastics Inc.", "city": "Newark"}, MISMATCHED),
        ({"name": "Apex Plastics", "city": "Houston"}, MISMATCHED),
        ({"name": "Acme Plastics Inc.", "city": "Houston"}, PARTIAL_MATCH),
        ({"name": "Acme Plastics Recycling Houston Plant", "city": "Houston"}, PARTIAL_MATCH),
        ({"name": "Acme Plastics Inc."}, MISMATCHED),  # contained, and no city to agree
        ({"name": "Acme Plastics Recyclingwerke", "city": "Houston"}, MISMATCHED),  # whole words
        ({"city": "Newark"}, MISMATCHED),
        ({"name": "Acme Plastics Recycling LLC", "city": "HOUSTON, Texas"}, CONFIRMED),
        ({"name": "Acme Plastics Recycling"}, CONFIRMED),
        ({"city": "Houston"}, UNCONFIRMED),
        ({"name": "", "city": None}, UNCONFIRMED),
        ("Acme Plastics Recycling", UNCONFIRMED),
        (None, UNCONFIRMED),
    ],
)
def test_a_reply_is_compared_by_name_and_city(subject: Any, outcome: str) -> None:
    assert _check({"name": "Acme Plastics Recycling", "city": "Houston"}, subject) == outcome


@pytest.mark.parametrize(
    ("asked", "found"),
    [("St. Louis", "Saint Louis"), ("Montréal", "Montreal"), ("Ft Worth", "Fort Worth, TX")],
)
def test_one_city_written_two_ways_agrees(asked: str, found: str) -> None:
    assert _check({"name": "Acme", "city": asked}, {"name": "Acme", "city": found}) == CONFIRMED


@pytest.mark.parametrize(
    ("asked", "found"),
    [
        ("Müller Kunststoffe", "Muller Kunststoffe"),
        ("Joe's Scrap", "Joes Scrap"),
        ("Joe’s Scrap", "Joe's Scrap LLC"),
        ("O'Brien Recycling", "O Brien Recycling"),
    ],
)
def test_accents_and_apostrophes_do_not_make_names_differ(asked: str, found: str) -> None:
    assert _check({"name": asked}, {"name": found}) == CONFIRMED
    assert _check({"name": found}, {"name": asked}) == CONFIRMED


@pytest.mark.parametrize("blank", ["N/A", "unknown", "Not available", "-", "none", "(Unknown)"])
def test_a_placeholder_name_or_city_is_not_stated(blank: str) -> None:
    site = {"name": "Acme", "city": "Houston"}
    assert _check(site, {"name": blank, "city": "Houston"}) == UNCONFIRMED
    assert _check(site, {"name": blank, "city": "Newark"}) == MISMATCHED
    assert _check(site, {"name": "Acme", "city": blank}) == CONFIRMED
    assert _check(site, {"name": "Acme Plastics", "city": blank}) == MISMATCHED
    assert _check({"name": blank, "city": blank}, {"name": "Acme"}) == UNCONFIRMED


@pytest.mark.parametrize(
    ("asked", "found", "outcome"),
    [
        ("Houston", "Houston TX", CONFIRMED),
        ("Houston tx", "Houston", CONFIRMED),
        ("Houston TX", "Houston, Texas", CONFIRMED),
        ("St Louis", "Saint Louis MO", CONFIRMED),
        ("Billings", "Billings MT", CONFIRMED),
        ("Houston", "Newark NJ", MISMATCHED),
        ("Portland OR", "Portland ME", MISMATCHED),
        ("Houston", "Houston Heights", MISMATCHED),
        ("Kansas", "Kansas City", MISMATCHED),
    ],
)
def test_a_state_code_after_the_city_is_not_part_of_it(
    asked: str, found: str, outcome: str
) -> None:
    assert _check({"name": "Acme", "city": asked}, {"name": "Acme", "city": found}) == outcome


def test_a_contained_name_needs_both_cities() -> None:
    found = {"name": "Acme Plastics", "city": "Houston"}
    assert _check({"name": "Acme Plastics Recycling"}, found) == MISMATCHED
    assert _check({"name": "Acme Plastics"}, found) == CONFIRMED


@pytest.mark.parametrize(
    ("found", "outcome"),
    [("Acme Plastics LLC", CONFIRMED), ("Ship Channel Yard", CONFIRMED), ("Acme", PARTIAL_MATCH)],
)
def test_a_site_is_compared_under_both_names_the_request_carries(found: str, outcome: str) -> None:
    site = {"name": "Ship Channel Yard", "parent_company": "Acme Plastics", "city": "Houston"}
    assert _check(site, {"name": found, "city": "Houston"}) == outcome


def test_a_request_without_a_name_confirms_nothing() -> None:
    assert _check({"city": "Houston"}, {"name": "Acme", "city": "Houston"}) == UNCONFIRMED


def test_only_the_cartridge_key_fields_are_compared() -> None:
    entity = {"name": "Acme", "city": "Houston"}
    by_name = expected_subject(_spec("name"), "Site", entity)
    assert by_name is not None and by_name.city == ""
    assert expected_subject(_spec("consumer_id", "provider_id"), "Site", entity) is None
    assert expected_subject(_spec("name", node="Other"), "Site", entity) is None
    assert expected_subject(_spec("name"), None, entity) == by_name
    assert expected_subject({}, "Site", entity) is None
    assert expected_subject(None, None, entity) is None


def test_notes_follow_the_pass_that_supplied_the_value() -> None:
    off = {"subject": {"name": "Other", "city": 3}, "fields": {"phone": "2"}}
    voting = [(CONFIRMED, {"site": "a"}), (UNCONFIRMED, {"phone": "1"})]
    first = subject_notes(voting, [(off, {"phone": "2"})])
    second = subject_notes([(CONFIRMED, {"phone": "1"})], [])
    evidence: dict[str, dict[str, Any]] = {"site": {}, "phone": {}, "tier": {}}

    attach_subject_notes(evidence, {1: first, 2: second}, {"site": 1, "phone": 2})
    rejected = [{"value": "2", "confidence": 0.0, "subject": {"name": "Other"}}]
    assert evidence == {"site": {}, "phone": {"mismatched_replies": rejected}, "tier": {}}

    attach_subject_notes(evidence, {1: first}, {"phone": 1})
    assert evidence["phone"]["subject_check"] == UNCONFIRMED


def test_a_doubtful_reply_is_reported_even_beside_a_confirmed_one() -> None:
    partial, unnamed = (PARTIAL_MATCH, {"phone": "1"}), (UNCONFIRMED, {"phone": "1"})
    assert subject_notes([partial, unnamed], []) == {"phone": {"subject_check": PARTIAL_MATCH}}
    assert subject_notes([unnamed, partial], []) == {"phone": {"subject_check": PARTIAL_MATCH}}
    confirmed = (CONFIRMED, {"phone": "2"})
    assert subject_notes([confirmed, partial], []) == {"phone": {"subject_check": PARTIAL_MATCH}}
    assert subject_notes([confirmed, unnamed], []) == {"phone": {"subject_check": UNCONFIRMED}}
    assert subject_notes([confirmed], []) == {"phone": {}}


def test_the_subject_is_asked_only_on_request_and_is_never_a_field() -> None:
    def system(**kwargs: Any) -> str:
        return str(build_prompt({"name": "Acme"}, "Site", "x", **kwargs)["messages"][0]["content"])

    assert "exactly two" in system() and '"subject"' not in system()
    assert "exactly three" in system(ask_subject=True) and '"subject"' in system(ask_subject=True)
    flat = {"confidence": 0.9, "subject": {"name": "Acme"}, "phone": "1"}
    assert validate_response(flat) == {"confidence": 0.9, "phone": "1"}

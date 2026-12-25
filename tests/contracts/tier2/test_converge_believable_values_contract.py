"""Which provider values converge believes, and what it asks for.

The loop, the default enricher, the checked-in cartridge and the prompt are real;
only the provider call is scripted (``_converge``). Contract: `enrichment_prompt` in
docs/contracts/agents/prompt-contracts/_index.yaml.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import pytest

from tests.contracts.tier2.test_converge_subject_check_contract import _SPEC, _converge

pytestmark = [pytest.mark.unit, pytest.mark.enforcement]

_ENTITY = {"id": "rec:1", "name": "Acme"}
_HINTS = _SPEC["ontology"]["nodes"][0]["enrichment_hints"]
_CONTACT = ("name", "website", "city", "zip_code", "phone", "email", "street", "street2")


def _reply(confidence: Any = 0.9, **fields: Any) -> dict[str, Any]:
    return {"confidence": confidence, "subject": {"name": "Acme"}, "fields": fields}


def _question(payload: dict[str, Any]) -> str:
    return str(payload["messages"][0]["content"])


# ── Units ────────────────────────────────────────────────────────────────────


async def test_ten_percent_stays_ten_percent() -> None:
    response, sent = await _converge(
        _reply(contamination_tolerance=10, capacity_tons_month=450),
        entity=_ENTITY,
        schema={"contamination_tolerance": "float", "capacity_tons_month": "float"},
        hints=_HINTS,
    )
    question = _question(sent[0])
    assert "contamination_tolerance (float, unit: percent)" in question
    assert "capacity_tons_month (float, unit: short_ton/month)" in question
    assert "ten percent is 10, never 0.10" in question
    assert response.fields == {"contamination_tolerance": 10.0, "capacity_tons_month": 450.0}
    entry = (response.field_evidence or {})["contamination_tolerance"]
    assert (entry["value"], entry["admitted"]) == (10.0, True)


async def test_a_question_without_units_names_none() -> None:
    _, sent = await _converge(_reply(website="acme.example"), schema={"website": "string"})
    assert "website (string)" in _question(sent[0]) and "unit" not in _question(sent[0])


# ── The declared minimum ─────────────────────────────────────────────────────


@pytest.mark.parametrize("contract", [None, "eie.converge.response/v2"])
@pytest.mark.parametrize("confidence", [0.15, 0.74, None, "high"])
async def test_a_reply_below_the_declared_minimum_is_not_admitted(
    confidence: Any, contract: str | None
) -> None:
    response, _ = await _converge(
        _reply(confidence, website="acme.example"),
        entity=_ENTITY,
        schema={"website": "string"},
        hints=_HINTS,
        contract=contract,
    )
    assert response.state == "failed" and response.fields == {}
    if contract:
        entry = (response.field_evidence or {})["website"]
        assert (entry["state"], entry["admitted"]) == ("external_claim", False)
        assert entry["value"] == "acme.example"


async def test_the_minimum_judges_each_reply_not_the_final_score() -> None:
    response, _ = await _converge(
        _reply(0.5, website="weak.example"),
        _reply(website="acme.example"),
        _reply(website="other.example"),
        _reply(website="acme.example"),
        entity=_ENTITY,
        schema={"website": "string"},
        hints=_HINTS,
        max_variations=4,
    )
    assert response.fields == {"website": "acme.example"}
    # Two distinct values among the three votes; the weak reply is not one.
    assert (response.field_evidence or {})["website"]["confidence"] == 0.5


async def test_without_a_declared_minimum_nothing_changes() -> None:
    response, _ = await _converge(
        _reply(0.15, website="acme.example"), entity=_ENTITY, schema={"website": "string"}
    )
    assert response.fields == {"website": "acme.example"}


async def test_a_weak_reply_does_not_mark_the_value_others_voted_for() -> None:
    weak = {**_reply(0.3, website="acme.example"), "subject": {}}
    response, _ = await _converge(
        weak,
        _reply(website="acme.example"),
        schema={"website": "string"},
        hints=_HINTS,
        entity=_ENTITY,
    )
    assert "subject_check" not in (response.field_evidence or {})["website"]


async def test_a_placeholder_is_never_a_value() -> None:
    response, _ = await _converge(
        _reply(website="N/A", phone="713-555-0100"),
        entity=_ENTITY,
        schema={"website": "string", "phone": "string"},
        hints=_HINTS,
    )
    assert response.fields == {"phone": "713-555-0100"}
    assert (response.field_evidence or {})["website"]["unknown_reason"] == "no_evidence"


# ── A rule's field ───────────────────────────────────────────────────────────


def _tier_is_computed() -> dict[str, Any]:
    spec = deepcopy(_SPEC)
    for prop in spec["ontology"]["nodes"][0]["properties"]:
        if prop["name"] == "tier":
            prop["managed_by"] = "computed"
    return spec


_FACTS = {"processed_polymers": [{"code": "HDPE"}], "contamination_tolerance": 2.0}


async def _tier(capacity: float, passes: int = 1, **schema: str) -> Any:
    return await _converge(
        _reply(capacity_tons_month=capacity, tier="gold"),
        entity={**_ENTITY, **_FACTS},
        schema={**schema, "tier": "string"},
        spec=_tier_is_computed(),
        rules=_SPEC["inference_rules"],
        hints=_HINTS,
        max_passes=passes,
        max_variations=5,
    )


async def test_the_rules_tier_wins_over_the_models() -> None:
    response, sent = await _tier(900, capacity_tons_month="float")
    assert response.fields == {"capacity_tons_month": 900.0, "tier": "tier_1"}
    assert (response.field_evidence or {})["tier"]["state"] == "inferred"
    assert "tier (" not in _question(sent[0]) and len(sent) == 1


async def test_a_rule_that_does_not_fire_leaves_the_tier_unknown() -> None:
    response, _ = await _tier(100, capacity_tons_month="float")
    assert response.fields == {"capacity_tons_month": 100.0}
    assert (response.field_evidence or {})["tier"]["state"] == "unknown"
    # It still counts as not ready, but no provider can supply it: no second call.
    response, sent = await _tier(100, passes=3, capacity_tons_month="float")
    tracking = (response.feature_vector or {})["confidence_tracking"]
    assert tracking["converged"] is False and len(sent) == 1
    assert response.convergence_reason == "only_computed_fields_missing"


async def test_only_computed_fields_run_the_rules_and_ask_no_provider() -> None:
    entity = {**_ENTITY, **_FACTS, "capacity_tons_month": 900.0}
    asked = {
        "schema": {"tier": "string"},
        "spec": _tier_is_computed(),
        "rules": _SPEC["inference_rules"],
    }
    response, sent = await _converge(_reply(tier="gold"), entity=entity, **asked)
    assert (response.state, response.fields, sent) == ("completed", {"tier": "tier_1"}, [])
    response, sent = await _converge(_reply(tier="gold"), entity=_ENTITY, **asked)
    assert (response.state, response.fields, sent) == ("failed", {}, [])
    assert response.failure_reason == "no_targets_planned"


# ── Cost of one missing field ────────────────────────────────────────────────


async def _contact(*replies: Any, passes: int = 3) -> Any:
    return await _converge(
        *replies,
        entity=_ENTITY,
        schema=dict.fromkeys(_CONTACT, "string"),
        max_passes=passes,
        max_variations=5,
        hints=_HINTS,
    )


async def test_one_missing_field_costs_one_more_request_not_a_second_pass() -> None:
    found = {name: f"v-{name}" for name in _CONTACT[:-1]}
    found["name"] = "Acme"
    response, sent = await _contact(_reply(**found, street2="N/A"))
    assert response.state == "completed" and response.fields == found
    assert len(sent) == 2
    assert "research them first: street2" in str(sent[1]["messages"][1]["content"])


async def test_the_follow_up_can_still_find_the_field() -> None:
    found = {name: f"v-{name}" for name in _CONTACT}
    first = _reply(**{k: v for k, v in found.items() if k != "street2"})
    # Its lone reply does not replace a value that is already ready.
    response, sent = await _contact(first, _reply(**{**found, "phone": "other"}))
    assert response.fields == found and len(sent) == 2


async def test_a_field_no_reply_of_a_full_pass_mentions_is_asked_once_more() -> None:
    response, sent = await _converge(
        _reply(), entity=_ENTITY, schema={"street2": "string"}, max_passes=3, max_variations=5
    )
    assert response.fields == {} and len(sent) == 6


async def test_an_uncertain_or_unusable_answer_still_gets_the_full_budget() -> None:
    most = {name: f"v-{name}" for name in _CONTACT[:-1]}
    # A last pass, or a reply that gives little, searches on as before.
    _, last = await _contact(_reply(**most), passes=1)
    _, sparse = await _contact(_reply(website="acme.example"), passes=1)
    assert (len(last), len(sparse)) == (5, 5)
    # Every reply is about another company: nothing was heard about this one.
    other = {**_reply(website="x.example"), "subject": {"name": "Other"}}
    _, mismatched = await _contact(other, passes=2)
    assert len(mismatched) == 10


# ── Line keys ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("form", ["typed", "name"])
async def test_a_lines_key_and_provenance_are_never_asked_for_or_taken(form: str) -> None:
    declared = next(
        p for p in _SPEC["ontology"]["nodes"][0]["properties"] if p["name"] == "processed_polymers"
    )
    typed = {"type": "list", "items": declared["items"]}
    line = {"code": "HDPE", "line_id": "4711", "direction": "in", "provenance": "observed"}
    response, sent = await _converge(
        _reply(processed_polymers=[line]),
        entity=_ENTITY,
        schema={"processed_polymers": typed if form == "typed" else "list"},
        hints=_HINTS,
    )
    assert "'code'" in _question(sent[0]) and "'direction'" in _question(sent[0])
    assert "line_id" not in _question(sent[0]) and "provenance" not in _question(sent[0])
    assert response.fields == {"processed_polymers": [{"code": "HDPE", "direction": "in"}]}

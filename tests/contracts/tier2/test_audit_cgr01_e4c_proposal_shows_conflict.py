"""Audit test (response.v2 section 5): a reviewer still sees that an answer rests on a disputed value.

A proposal lists entries "including unknown and conflicting ones, so a reviewer sees what is
missing". A field the request observed was listed before its entry could also be an input, and its
conflict was among the review reasons. Naming it as an input must not take it off the list.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.contracts.tier2 import test_converge_derivation_inputs_contract as lane

pytestmark = [pytest.mark.unit, pytest.mark.enforcement]
persisted = lane.persisted


@pytest.mark.parametrize("entity", [lane.BIG_A, lane.GRADED])
async def test_a_conflict_about_an_input_stays_in_the_proposal(
    entity: dict[str, Any], persisted: Any
) -> None:
    body = await lane._converge(
        entity,
        observations=[
            {**lane.GRADE_SEEN, "value": value, "source_ref": f"seen:{value}"}
            for value in ("A", "C")
        ],
        subject={"type": "facility", "role": "buyer"},
    )
    assert body["fields"] == {"tier": "tier_1"}
    assert body["field_evidence"]["material_grade"]["state"] == "conflicting"
    (proposal,) = body["proposals"]
    assert "material_grade" in proposal["fields"]
    assert "contains_conflict" in proposal["review"]["reasons"]
    assert proposal["admitted_fields"] == ["tier"]

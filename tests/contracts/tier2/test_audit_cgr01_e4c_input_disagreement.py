"""Audit test (response.v2 sections 3 and 13): an input's entry states the value the rule read.

An observation of the same field may say something else. Section 3 rule 5 calls a
disagreement between the request and what the run produced ``conflicting``, and a field the
request asked for is already reported that way. An input nobody asked for must not show only the
other value: the answer would then rest on a grade its own evidence contradicts.
"""

from __future__ import annotations

from typing import Any

import pytest
from constellation_node_sdk.transport import create_transport_packet

from app.services.graph_return_channel import handle_graph_inference_result
from tests.contracts.tier2 import test_converge_derivation_inputs_contract as lane

pytestmark = [pytest.mark.unit, pytest.mark.enforcement]
persisted = lane.persisted


async def _graph_returns_grade_a() -> None:
    output = {"entity_id": lane.RECORD, "field": "material_grade", "value": "A"}
    packet = create_transport_packet(
        action="graph-inference-result",
        payload={"inference_outputs": [{**output, "confidence": 0.9, "rule": "r1"}]},
        tenant=lane.TENANT,
        source_node="gate",
        destination_node="enrichment-engine",
        reply_to="gate",
    )
    await handle_graph_inference_result(lane.TENANT, packet.payload, packet)


@pytest.mark.parametrize("origin", ["graph", "rule", "entity"])
@pytest.mark.parametrize("asked", [False, True])
async def test_a_disagreement_about_an_input_is_a_conflict(
    origin: str, asked: bool, persisted: Any
) -> None:
    entity = {"graph": {"capacity_tons_month": 900.0}, "rule": lane.GRADED, "entity": lane.BIG_A}
    if origin == "graph":
        await _graph_returns_grade_a()
    body = await lane._converge(
        entity[origin],
        observations=[{**lane.GRADE_SEEN, "value": "C"}],
        targets=[{"field": "tier"}, *([{"field": "material_grade"}] if asked else [])],
    )
    assert body["fields"]["tier"] == "tier_1", "the rule read grade A"
    entry = body["field_evidence"]["material_grade"]
    assert entry["state"] == "conflicting", entry
    assert {c["value"] for c in entry["conflict"]["candidates"]} == {"A", "C"}

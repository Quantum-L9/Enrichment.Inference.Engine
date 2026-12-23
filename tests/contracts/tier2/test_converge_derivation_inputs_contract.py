"""Every input a derivation names has its own evidence entry (response.v2 sections 2 and 13).

The canonical converge handler, the loop, the rules, the sweep and the published
cartridge are real. Persistence and the graph engine's readiness are doubles, and
the provider answers nothing except where a test says what it answers.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from copy import deepcopy
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import yaml
from constellation_node_sdk.transport import create_transport_packet

from app.core.config import get_settings
from app.engines import handlers, sweep_handlers
from app.engines.convergence.field_evidence import (
    EvidenceContractError,
    add_input_evidence,
    check_response_v2,
)
from app.engines.domain_yaml_reader import DomainYamlReader
from app.models.schemas import EnrichResponse
from app.services.graph_return_channel import GraphReturnChannel, handle_graph_inference_result
from app.services.side_effect_coordinator import SideEffectReport
from tests.contracts.tier2.test_converge_subject_check_contract import _converge as _research
from tests.unit.test_enrichment_sweep import _ENV, NOW, Graph, MemoryStore, healthy

pytestmark = [pytest.mark.unit, pytest.mark.enforcement]

TENANT = "plasticos"
RECORD = "res.partner:1"
READER = DomainYamlReader(Path(__file__).resolve().parents[3] / "domains", require_published=True)
BIG_A = {"capacity_tons_month": 900.0, "material_grade": "A"}
# The grade is not stated: one rule derives it, and the tier's rule reads it.
GRADED = {
    "capacity_tons_month": 900.0,
    "contamination_tolerance": 2.0,
    "processed_polymers": [{"code": "HDPE"}],
}


async def _finds_nothing(*_: Any, **__: Any) -> EnrichResponse:
    return EnrichResponse(fields={}, confidence=0.9, tokens_used=10, state="completed")


@pytest.fixture
def persisted() -> Iterator[list[dict[str, Any]]]:
    saved = (handlers._kb, handlers._idem, handlers._domain_reader)
    calls: list[dict[str, Any]] = []

    async def persist(*_: Any, **kwargs: Any) -> SideEffectReport:
        calls.append(kwargs)
        return SideEffectReport(key="captured")

    with patch.dict(os.environ, _ENV):
        get_settings.cache_clear()
        GraphReturnChannel.reset_instance()
        handlers.init_handlers(kb=None, idem=None, domain_reader=READER)
        with (
            patch("app.engines.enrichment_orchestrator.enrich_entity", _finds_nothing),
            patch("app.engines.handlers._persist_and_sync", persist),
        ):
            yield calls
        GraphReturnChannel.reset_instance()
        handlers._kb, handlers._idem, handlers._domain_reader = saved
    get_settings.cache_clear()


async def _converge(entity: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return await handlers.handle_converge(
        TENANT,
        {
            "contract": "eie.converge.request/v2",
            "cartridge": {"id": TENANT, "version": READER.load(TENANT).version},
            "node": "Facility",
            "targets": [{"field": "tier"}],
            "entity": {"id": RECORD, "name": "Acme", **entity},
            "object_type": "res.partner",
            "objective": "Fill the record",
            **extra,
        },
    )


async def _sweep(entity: dict[str, Any]) -> dict[str, Any]:
    gaps = Graph({"entities": [healthy(RECORD, gaps=["tier"], targets=[], score=0.3)]})
    sweep_handlers.init_sweep(reader=READER, store=MemoryStore(), assess=gaps, clock=lambda: NOW)
    candidate = {
        "entity_id": RECORD,
        "node_label": "Facility",
        "entity": {"id": RECORD, "name": "Acme", **entity},
    }
    reply = await sweep_handlers.handle_enrichment_sweep(
        TENANT, {"candidates": [candidate], "daily_budget_usd": 10.0, "idempotency_key": "s"}
    )
    await sweep_handlers.wait_for_background_sweeps()
    page = await sweep_handlers.handle_enrichment_sweep_results(
        TENANT, {"sweep_id": reply["sweep_id"]}
    )
    (result,) = page["results"]
    return dict(result["response"])


def _entries(body: dict[str, Any]) -> dict[str, tuple[str, bool]]:
    """Each entry's state and admission, once every named input is known to have one."""
    evidence = body["field_evidence"]
    assert body["state"] == "completed", body["failure_reason"]
    for name, entry in evidence.items():
        assert set((entry["derivation"] or {}).get("inputs", [])) <= evidence.keys(), name
        assert entry["declaration"]["type"] and entry["identity"]["subject_ref"] == RECORD, name
    return {name: (entry["state"], entry["admitted"]) for name, entry in evidence.items()}


@pytest.mark.parametrize("run", [_converge, _sweep])
async def test_an_input_the_request_supplied_is_observed(run: Any, persisted: Any) -> None:
    body = await run(BIG_A)
    assert body["fields"] == {"tier": "tier_1"}
    assert _entries(body) == {
        "tier": ("inferred", True),
        "capacity_tons_month": ("observed", False),
        "material_grade": ("observed", False),
    }
    entry = body["field_evidence"]["material_grade"]
    assert (entry["value"], entry["confidence"]) == ("A", None)
    assert [s["source_ref"] for s in entry["sources"]] == ["entity.material_grade"]


@pytest.mark.parametrize("run", [_converge, _sweep])
async def test_an_input_that_was_itself_derived_names_its_own_inputs(
    run: Any, persisted: Any
) -> None:
    body = await run(GRADED)
    # It was not asked for, so it is evidence, never an answer.
    assert body["fields"] == {"tier": "tier_1"}
    assert _entries(body) == {
        "tier": ("inferred", True),
        "capacity_tons_month": ("observed", False),
        "material_grade": ("inferred", False),
        "contamination_tolerance": ("observed", False),
        "processed_polymers": ("observed", False),
    }
    assert body["field_evidence"]["material_grade"]["derivation"]["method"] == (
        "grade-assignment-hdpe-a"
    )


@pytest.mark.parametrize("run", [_converge, _sweep])
async def test_an_input_the_graph_returned_is_a_graph_claim(run: Any, persisted: Any) -> None:
    packet = create_transport_packet(
        action="graph-inference-result",
        payload={
            "inference_outputs": [
                {
                    "entity_id": RECORD,
                    "field": "material_grade",
                    "value": "A",
                    "confidence": 0.9,
                    "rule": "r1",
                }
            ]
        },
        tenant=TENANT,
        source_node="gate",
        destination_node="enrichment-engine",
        reply_to="gate",
    )
    await handle_graph_inference_result(TENANT, packet.payload, packet)
    body = await run({"capacity_tons_month": 900.0})
    assert body["fields"] == {"tier": "tier_1"}
    assert _entries(body)["material_grade"] == ("external_claim", False)
    (source,) = body["field_evidence"]["material_grade"]["sources"]
    assert source["source_type"] == "graph"


async def test_the_proposal_and_the_graph_row_carry_only_the_answer(persisted: Any) -> None:
    body = await _converge(GRADED, subject={"type": "facility", "role": "buyer"})
    (proposal,) = body["proposals"]
    assert proposal["fields"] == proposal["admitted_fields"] == ["tier"]
    assert proposal["review"]["reasons"] == ["contains_inferred"]
    (call,) = persisted
    sent = {name: value for name, value in call["graph_fields"].items() if ":" not in name}
    assert sent == {
        "line_provenance": "enriched",
        "tier": "tier_1",
        "tier_provenance": "enriched",
    }


async def test_an_answer_whose_input_has_no_entry_is_refused(persisted: Any) -> None:
    body = await _converge(BIG_A)
    del body["field_evidence"]["material_grade"]
    with pytest.raises(EvidenceContractError, match="material_grade"):
        check_response_v2(body, ["tier"])


GRADE_SEEN = {
    "field": "material_grade",
    "value": "A",
    "source_ref": "plasticos.load:7",
    "source_kind": "transaction",
}


@pytest.mark.parametrize("premises", ["true", "false"])
async def test_an_observation_is_an_input_only_as_a_premise(premises: str, persisted: Any) -> None:
    with patch.dict(os.environ, {"L9_OBSERVATION_PREMISES_ENABLED": premises}):
        get_settings.cache_clear()
        body = await _converge({"capacity_tons_month": 900.0}, observations=[GRADE_SEEN])
    entry = body["field_evidence"]["material_grade"]
    assert (entry["state"], entry["value"], entry["admitted"]) == ("observed", "A", False)
    assert [s["source_ref"] for s in entry["sources"]] == ["plasticos.load:7"]
    if premises == "false":
        # Off, no rule reads an observation, so nothing names it as an input.
        assert body["fields"] == {} and "capacity_tons_month" not in body["field_evidence"]
        return
    assert body["fields"] == {"tier": "tier_1"}
    assert _entries(body)["capacity_tons_month"] == ("observed", False)
    assert body["field_evidence"]["tier"]["derivation"]["input_sources"] == {
        "capacity_tons_month": ["entity.capacity_tons_month"],
        "material_grade": ["plasticos.load:7"],
    }


async def test_an_inadmissible_observation_does_not_hide_the_value_the_rule_read(
    persisted: Any, tmp_path: Path
) -> None:
    spec = deepcopy(READER.load(TENANT).raw_spec)
    for prop in spec["ontology"]["nodes"][0]["properties"]:
        if prop["name"] == "material_grade":
            prop["evidence_classes"] = ["audit"]
    (tmp_path / TENANT).mkdir()
    (tmp_path / TENANT / "spec.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    handlers.init_handlers(kb=None, idem=None, domain_reader=DomainYamlReader(tmp_path))
    with patch.dict(os.environ, {"L9_OBSERVATION_PREMISES_ENABLED": "true"}):
        get_settings.cache_clear()
        body = await _converge(BIG_A, observations=[{**GRADE_SEEN, "value": "C"}])
    assert _entries(body)["material_grade"] == ("observed", False)
    entry = body["field_evidence"]["material_grade"]
    assert (entry["value"], entry["inadmissible_sources"][0]["value"]) == ("A", "C")


@pytest.mark.parametrize("confidence", [0.95, 0.5])
async def test_no_rule_reads_a_value_the_provider_volunteers(confidence: float) -> None:
    """Replies are cut to the requested fields before a rule can read them."""
    response, sent = await _research(
        {"confidence": confidence, "fields": {"website": "acme.example", "material_grade": "A"}},
        entity={"id": RECORD, "name": "Acme", "capacity_tons_month": 900.0},
        schema={"tier": "string", "website": "string"},
        spec=READER.load(TENANT).raw_spec,
        rules=READER.load(TENANT).raw_spec["inference_rules"],
        hints={"min_confidence": 0.75},
    )
    evidence = response.field_evidence or {}
    assert sent and response.fields == ({"website": "acme.example"} if confidence > 0.75 else {})
    assert evidence.keys() == {"tier", "website"} and evidence["tier"]["state"] == "unknown"


@pytest.mark.parametrize(
    ("name", "value", "operator", "read"),
    [
        ("handles_bales", False, "ISFALSE", True),
        ("contamination_tolerance", 0.0, "LT", True),
        ("street2", "", "EXISTS", True),
        ("street2", None, "EXISTS", False),
    ],
)
async def test_an_empty_request_value_is_stated_when_a_rule_read_it(
    name: str, value: Any, operator: str, read: bool
) -> None:
    condition = {"field": name, "operator": operator, **({"value": 3} if operator == "LT" else {})}
    rule = {
        "rule_id": "from-empty",
        "conditions": [condition],
        "outputs": [
            {"field": "material_grade", "value_expr": "A", "derivation_type": "classification"}
        ],
        "confidence": 0.9,
        "rule_or_model_version": "v-test",
    }
    response, _ = await _research(
        {"confidence": 0.9, "fields": {"website": "acme.example"}},
        entity={"id": RECORD, "name": "Acme", name: value},
        schema={"material_grade": "string", "website": "string"},
        spec=READER.load(TENANT).raw_spec,
        rules=[rule],
    )
    evidence = response.field_evidence or {}
    derived = {"material_grade": "A"} if read else {}
    assert response.fields == {"website": "acme.example", **derived}
    assert (name in evidence) is read
    if read:
        assert (evidence[name]["state"], evidence[name]["value"]) == ("observed", value)


@pytest.mark.parametrize("asked", [False, True])
@pytest.mark.parametrize("seen", [["C"], ["A", "C"], ["A"]])
async def test_an_input_the_request_observed_too_states_every_value(
    seen: list[str], asked: bool, persisted: Any
) -> None:
    body = await _converge(
        BIG_A,
        observations=[{**GRADE_SEEN, "value": v, "source_ref": f"seen:{v}"} for v in seen],
        targets=[{"field": "tier"}, *([{"field": "material_grade"}] if asked else [])],
        subject={"type": "facility", "role": "buyer"},
    )
    assert body["fields"] == {"tier": "tier_1"}
    entry = body["field_evidence"]["material_grade"]
    stated = entry["conflict"]["candidates"] if entry["conflict"] else [entry]
    assert entry["state"] == ("conflicting" if "C" in seen else "observed")
    refs = {c["value"]: {s["source_ref"] for s in c["sources"]} for c in stated}
    assert len(stated) == len(refs)  # one candidate per value, with every source of it
    assert refs == {
        "A": {"entity.material_grade", *({"seen:A"} if "A" in seen else ())},
        **({"C": {"seen:C"}} if "C" in seen else {}),
    }
    # The request observed it, so a reviewer sees it, and that its value is disputed.
    (proposal,) = body["proposals"]
    assert "material_grade" in proposal["fields"]
    assert proposal["review"]["reasons"] == [
        "contains_inferred",
        *(["contains_conflict"] if "C" in seen else []),
    ]


async def test_an_observed_input_a_rule_derived_too_adds_no_review_reason(persisted: Any) -> None:
    """It was not asked for, so it is not "below its threshold" (section 5)."""
    body = await _converge(
        GRADED, observations=[GRADE_SEEN], subject={"type": "facility", "role": "buyer"}
    )
    assert _entries(body)["material_grade"] == ("inferred", False)
    (proposal,) = body["proposals"]
    assert proposal["fields"] == ["tier", "material_grade"]
    assert proposal["review"]["reasons"] == ["contains_inferred"]


def _derived(*inputs: str) -> dict[str, dict[str, Any]]:
    return {"tier": {"state": "inferred", "admitted": True, "derivation": {"inputs": [*inputs]}}}


@pytest.mark.parametrize("state", ["conflicting", "unknown", "external_claim"])
def test_an_input_that_already_has_an_entry_keeps_it(state: str) -> None:
    held = {"state": state, "admitted": False, "derivation": None}
    evidence = {**_derived("grade"), "grade": dict(held)}
    add_input_evidence(
        evidence,
        reported={"tier", "grade"},
        produced={},
        provenance={},
        entity={"grade": "A"},
        identity={"subject_ref": "1"},
    )
    assert evidence == {**_derived("grade"), "grade": held}


def test_an_input_nothing_recorded_is_refused_never_invented() -> None:
    with pytest.raises(EvidenceContractError, match="grade"):
        add_input_evidence(
            _derived("grade"),
            reported={"tier"},
            produced={},
            provenance={},
            entity={},
            identity={"subject_ref": "1"},
        )

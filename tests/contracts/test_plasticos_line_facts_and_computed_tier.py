"""PlasticOS 0.6.6: a line states what it accepts, and only a rule sets ``tier``.

0.6.6 is in the repository and not served (``tests/contracts/plasticos_unserved.py``).
Every case reads its exact bytes through the published-store reader, never a
modified copy. Provider replies are scripted; the loop, the
prompt, the rules and the sync row are real.

L9_META:
  tier: 2
  domain: native-domain
  authority: docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md
  pr_class: tier2_test
"""

from __future__ import annotations

import atexit
import tempfile
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.engines.converge_request_v2 import ConvergeRequestRefusedError, resolve_converge_request_v2
from app.engines.domain_yaml_reader import DomainYamlReader, enrichment_hints_for
from app.engines.spec_types import row_properties, shape
from tests.contracts.plasticos_unserved import store_serving_0_6_6
from tests.contracts.tier2.test_converge_subject_check_contract import _converge
from tests.unit.test_plasticos_full_mode_two_writer import _field_set, _sent

pytestmark = [pytest.mark.unit, pytest.mark.enforcement]

ROOT = Path(__file__).resolve().parents[2]
_STORE = tempfile.TemporaryDirectory()
atexit.register(_STORE.cleanup)
READER = DomainYamlReader(store_serving_0_6_6(Path(_STORE.name)), require_published=True)
CONFIG = READER.load("plasticos")
SPEC = CONFIG.raw_spec
CEG = yaml.safe_load((ROOT / "tests/fixtures/ceg/plasticos.spec.yaml").read_bytes())
BOUNDS = {
    "mfi_min": "g/10min",
    "mfi_max": "g/10min",
    "density_min": "g/cm3",
    "density_max": "g/cm3",
}
# Rule outputs a provider or the CRM may state too, and why.
NOT_ONLY_A_RULES = {
    "material_grade": (
        "the rules grade HDPE only, as A or B; a source may state any other grade, "
        "and tier-1-high-capacity reads A+, which no rule produces"
    )
}


def _facility(spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    node = next(n for n in spec["ontology"]["nodes"] if n["label"] == "Facility")
    return {prop["name"]: prop for prop in node["properties"]}


def _line(spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    items = _facility(spec)["processed_polymers"]["items"]
    return {prop["name"]: prop for prop in items["properties"]}


def _lines(spec: dict[str, Any]) -> dict[str, Any]:
    endpoint = next(e for e in spec["sync"]["endpoints"] if e["path"] == "/v1/sync/facilities")
    (child,) = endpoint["childsync"]
    return child


async def _research(fields: dict[str, Any], schema: dict[str, Any]) -> Any:
    return await _converge(
        {"confidence": 0.95, "subject": {"name": "Acme"}, "fields": fields},
        entity={
            "id": "res.partner:1",
            "name": "Acme",
            "processed_polymers": [{"code": "HDPE"}],
            "contamination_tolerance": 2.0,
        },
        schema=schema,
        spec=SPEC,
        rules=SPEC["inference_rules"],
        hints=enrichment_hints_for(CONFIG, "Facility"),
    )


# ── tier is a rule's ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(("capacity", "tier"), [(900.0, "tier_1"), (100.0, None)])
async def test_a_tier_the_provider_volunteers_is_dropped(capacity: float, tier: str | None) -> None:
    response, sent = await _research(
        {"capacity_tons_month": capacity, "tier": "gold"},
        {"capacity_tons_month": "float", "tier": "string"},
    )
    assert response.fields["capacity_tons_month"] == capacity
    assert response.fields.get("tier") == tier
    entry = (response.field_evidence or {})["tier"]
    assert (entry["state"], entry.get("value")) == (("inferred" if tier else "unknown"), tier)
    assert all("tier (" not in str(payload["messages"][0]["content"]) for payload in sent)


def test_every_rule_output_is_computed_or_listed_with_a_reason() -> None:
    outputs = {o["field"] for rule in SPEC["inference_rules"] for o in rule["outputs"]}
    computed = {n for n, p in _facility(SPEC).items() if p.get("managed_by") == "computed"}
    assert computed == {"tier"} == outputs - NOT_ONLY_A_RULES.keys()
    assert NOT_ONLY_A_RULES.keys() <= outputs


# ── What a line accepts ──────────────────────────────────────────────────────


def test_a_line_carries_cegs_facts_shape_for_shape() -> None:
    line, ceg = _line(SPEC), _line(CEG)
    assert {name: shape(prop) for name, prop in line.items()} == {
        name: shape(prop) for name, prop in ceg.items()
    }
    assert {name: line[name].get("unit") for name in BOUNDS} == BOUNDS
    assert _lines(SPEC)["edgeproperties"] == _lines(CEG)["edgeproperties"]


async def test_a_researched_line_is_asked_in_units_and_never_sent(tmp_path: Path) -> None:
    researched = {"code": "HDPE", "direction": "in", "mfi_min": 0.3, "mfi_max": 0.8}
    response, sent = await _research(
        {
            "processed_polymers": [{**researched, "line_id": "4711", "provenance": "observed"}],
            "capacity_tons_month": 100.0,
        },
        {"processed_polymers": "list", "capacity_tons_month": "float"},
    )
    question = str(sent[0]["messages"][0]["content"])
    for name, unit in BOUNDS.items():
        assert f"'name': '{name}', 'type': 'float', 'unit': '{unit}'" in question
    assert "line_id" not in question
    assert response.fields["processed_polymers"] == [researched]
    # Without its key it is no line: the row EIE sends carries the capacity alone.
    fields = await _field_set("plasticos", SPEC, "Facility", {"fields": response.fields}, {})
    packet = await _sent(tmp_path, "plasticos", SPEC, "res.partner:1", fields)
    (row,) = packet.payload["batch"]
    assert row["capacity_tons_month"] == 100.0
    assert "processed_polymers" not in row


# ── Replies that differ in what a line accepts ───────────────────────────────

# Enough fields for the planner to compare several replies in one pass.
WIDE = {
    "processed_polymers": "list",
    "contamination_tolerance": "float",
    "capacity_tons_month": "float",
    "tier": "string",
    **dict.fromkeys(
        ["website", "phone", "email", "city", "process_type", "feedstock_type"], "string"
    ),
}


async def _disagreeing(lines: list[Any]) -> Any:
    replies = [
        {
            "confidence": 0.95,
            "subject": {"name": "Acme"},
            "fields": {
                "processed_polymers": line if isinstance(line, list) else [line],
                "contamination_tolerance": 2.0,
                "capacity_tons_month": 900.0,
            },
        }
        for line in lines
    ]
    return await _converge(
        *replies,
        entity={"id": "res.partner:1", "name": "Acme"},
        schema=WIDE,
        spec=SPEC,
        rules=SPEC["inference_rules"],
        hints=enrichment_hints_for(CONFIG, "Facility"),
        max_passes=3,
    )


HDPE = {"code": "HDPE", "direction": "in"}


async def test_a_disputed_bound_costs_the_bound_not_the_line_or_the_tier() -> None:
    """F-634-2: every reply names HDPE; no two state the same highest melt flow."""
    lines = [{**HDPE, "mfi_min": 0.3, "mfi_max": 0.8 + i} for i in range(12)]
    response, sent = await _disagreeing(lines)
    assert response.fields["processed_polymers"] == [{**HDPE, "mfi_min": 0.3}]
    assert response.fields["tier"] == "tier_1"
    entry = (response.field_evidence or {})["processed_polymers"]
    assert (entry["state"], entry["admitted"], entry["confidence"]) == (
        "external_claim",
        True,
        0.95,
    )
    # "No bound" means "no limit" to a reader, so the dispute is stated beside the value.
    (disputed,) = entry["disputed_properties"]
    assert (disputed["element"], disputed["property"]) == (HDPE, "mfi_max")
    assert len(disputed["values"]) > 1 and set(disputed["values"]) <= {x["mfi_max"] for x in lines}
    # What 0.6.5, which knew no bounds, spent on the same replies.
    assert len(sent) == 4


async def test_a_bound_most_replies_omit_is_left_out_and_stated() -> None:
    lines = [{**HDPE, "mfi_max": 0.8} if i % 3 == 0 else HDPE for i in range(12)]
    response, _ = await _disagreeing(lines)
    assert response.fields["processed_polymers"] == [HDPE]
    assert response.fields["tier"] == "tier_1"
    (disputed,) = (response.field_evidence or {})["processed_polymers"]["disputed_properties"]
    assert (disputed["property"], disputed["values"]) == ("mfi_max", [0.8])


async def test_agreed_bounds_are_kept_and_nothing_is_disputed() -> None:
    line = {**HDPE, "mfi_min": 0.3, "mfi_max": 0.8, "density_min": 0.94, "density_max": 0.97}
    response, _ = await _disagreeing([line] * 12)
    assert response.fields["processed_polymers"] == [line]
    assert "disputed_properties" not in (response.field_evidence or {})["processed_polymers"]


@pytest.mark.parametrize("name", ["code", "direction"])
async def test_replies_about_different_lines_still_conflict(name: str) -> None:
    """Only a number qualifies a line. What the line is must be agreed on."""
    lines = [{**HDPE, name: f"{name}-{i}"} for i in range(12)]
    response, _ = await _disagreeing(lines)
    assert "processed_polymers" not in response.fields and "tier" not in response.fields
    assert (response.field_evidence or {})["processed_polymers"]["state"] == "conflicting"


@pytest.mark.parametrize("bad", ["0.3 g/10min", "low", float("nan"), float("inf"), True, [0.3], {}])
async def test_an_unusable_bound_costs_the_bound_not_the_line(bad: Any) -> None:
    """F-634-3."""
    response, _ = await _research(
        {"processed_polymers": [{**HDPE, "form": "Regrind", "mfi_min": bad, "mfi_max": 0.8}]},
        {"processed_polymers": "list"},
    )
    assert response.fields["processed_polymers"] == [{**HDPE, "form": "Regrind", "mfi_max": 0.8}]


async def test_a_line_without_its_code_is_still_refused() -> None:
    response, _ = await _research(
        {"processed_polymers": [{"direction": "in", "mfi_min": 0.3}]},
        {"processed_polymers": "list"},
    )
    assert "processed_polymers" not in response.fields


@pytest.mark.parametrize("bad", ["0.3 g/10min", False])
async def test_the_rules_read_a_callers_line_with_an_unusable_bound(bad: Any) -> None:
    response, _ = await _converge(
        {
            "confidence": 0.95,
            "subject": {"name": "Acme"},
            "fields": {"capacity_tons_month": 900.0},
        },
        entity={
            "id": "res.partner:1",
            "name": "Acme",
            "processed_polymers": [{"code": "HDPE", "mfi_min": bad}],
            "contamination_tolerance": 2.0,
        },
        schema={"capacity_tons_month": "float", "tier": "string"},
        spec=SPEC,
        rules=SPEC["inference_rules"],
        hints=enrichment_hints_for(CONFIG, "Facility"),
    )
    assert response.fields["tier"] == "tier_1"


async def test_a_tier_no_rule_gives_costs_no_second_call() -> None:
    """F-634-4: everything a provider can answer is ready after one reply."""
    response, sent = await _converge(
        {
            "confidence": 0.95,
            "subject": {"name": "Acme"},
            "fields": {"capacity_tons_month": 100.0, "website": "acme.example"},
        },
        entity={"id": "res.partner:1", "name": "Acme"},
        schema={"capacity_tons_month": "float", "website": "string", "tier": "string"},
        spec=SPEC,
        rules=SPEC["inference_rules"],
        hints=enrichment_hints_for(CONFIG, "Facility"),
        max_passes=3,
    )
    assert len(sent) == 1 and "tier" not in response.fields
    assert response.convergence_reason == "only_computed_fields_missing"


# ── approved_research_fields is the CRM's ────────────────────────────────────


def test_approved_research_fields_can_be_neither_asked_for_nor_written() -> None:
    name = "approved_research_fields"
    assert name in _facility(CEG)
    row = row_properties(SPEC, "Facility") or {}
    assert not {name, f"{name}_provenance"} & (_facility(SPEC).keys() | row.keys())
    body = {
        "contract": "eie.converge.request/v2",
        "cartridge": {"id": "plasticos", "version": CONFIG.version},
        "node": "Facility",
        "targets": [{"field": name}],
        "entity": {"id": "res.partner:1", "name": "Acme"},
        "object_type": "res.partner",
        "objective": "Enrich the facility profile",
    }
    with pytest.raises(ConvergeRequestRefusedError) as refused:
        resolve_converge_request_v2("plasticos", body, READER)
    assert refused.value.code == "target_not_declared"

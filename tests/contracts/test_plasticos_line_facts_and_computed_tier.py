"""PlasticOS 0.6.6: a line states what it accepts, and only a rule sets ``tier``.

Every case reads the published revision (``domains/plasticos/current.json``), never
the authoring copy or a modified one. Provider replies are scripted; the loop, the
prompt, the rules and the sync row are real.

L9_META:
  tier: 2
  domain: native-domain
  authority: docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md
  pr_class: tier2_test
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from app.engines.converge_request_v2 import ConvergeRequestRefusedError, resolve_converge_request_v2
from app.engines.domain_yaml_reader import DomainYamlReader, enrichment_hints_for
from app.engines.spec_types import row_properties, shape
from tests.contracts.tier2.test_converge_subject_check_contract import _converge
from tests.unit.test_plasticos_full_mode_two_writer import _field_set, _sent

pytestmark = [pytest.mark.unit, pytest.mark.enforcement]

ROOT = Path(__file__).resolve().parents[2]
READER = DomainYamlReader(ROOT / "domains", require_published=True)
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

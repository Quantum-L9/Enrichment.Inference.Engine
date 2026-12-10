"""E5b end to end: a field-reference rule on a non-L9 cartridge, through the real handler.

A tmp_path variant of the test-only `freight-carriers` cartridge (the fixture
file itself is untouched) adds `contracted_units` and one rule:
`power_units GTE value_from contracted_units` -> `contract_status: met`. The
handler, loop and evidence builder are real. Only the provider seam,
persistence, Gate and event sinks are stubbed: no network, $0.

The right operand arrives as a request v2.1 observation, so both flags are on:
L9_OBSERVATION_PREMISES_ENABLED for the premise and
L9_RULE_FIELD_REFERENCES_ENABLED for the comparison.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
import yaml

from app.core.config import get_settings
from app.engines.domain_yaml_reader import DomainYamlReader
from app.models.schemas import EnrichResponse

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
FREIGHT = "freight-carriers"
FIXTURE = REPO / "tests/fixtures/cartridges" / FREIGHT / "spec.yaml"
REF_A = "src-a#L1-L1;sha256=" + "1" * 64
REF_B = "src-b#L2-L2;sha256=" + "2" * 64
RULE = {
    "rule_id": "fleet-meets-contract",
    "node": "Carrier",
    "conditions": [{"field": "power_units", "operator": "GTE", "value_from": "contracted_units"}],
    "outputs": [
        {"field": "contract_status", "value_expr": "met", "derivation_type": "classification"}
    ],
    "confidence": 0.9,
    "priority": 10,
    "rule_or_model_version": "freight-carriers-reference-0.1.0",
}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    spec = yaml.safe_load(FIXTURE.read_bytes())
    carrier = next(n for n in spec["ontology"]["nodes"] if n["label"] == "Carrier")
    carrier["properties"] += [
        {"name": "contracted_units", "type": "int", "evidence_classes": ["kind.contract"]},
        {"name": "contract_status", "type": "string"},
    ]
    spec["inference_rules"].append(RULE)
    (tmp_path / FREIGHT).mkdir()
    (tmp_path / FREIGHT / "spec.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    return tmp_path


@pytest.fixture
def flags(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "l9_observation_premises_enabled", True)
    monkeypatch.setattr(get_settings(), "l9_rule_field_references_enabled", True)


async def _converge(root: Path, payload: dict[str, Any]) -> dict[str, Any]:
    from app.engines import handlers
    from app.services.side_effect_coordinator import get_side_effect_coordinator

    async def nothing(*_a: Any, **_k: Any) -> EnrichResponse:
        return EnrichResponse(state="completed", fields={}, confidence=0.0, tokens_used=0)

    with (
        patch("app.engines.handlers._domain_reader", DomainYamlReader(root)),
        patch("app.engines.enrichment_orchestrator.enrich_entity", AsyncMock(side_effect=nothing)),
        patch("app.services.result_store.ResultStore.persist_enrich_response"),
        patch("app.engines.packet_router.get_router") as router_factory,
        patch("app.services.event_emitter.get_emitter") as emitter_factory,
    ):
        router_factory.return_value.notify_graph_sync = AsyncMock()
        router_factory.return_value.notify_score_invalidate = AsyncMock()
        emitter_factory.return_value.emit_enrichment_completed = AsyncMock()
        get_side_effect_coordinator().reset_for_tests()
        try:
            return await handlers.handle_converge(FREIGHT, payload)
        finally:
            get_side_effect_coordinator().reset_for_tests()


def _payload(observations: list[dict[str, Any]], **entity: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "contract": "eie.converge.request/v2",
        "cartridge": {"id": FREIGHT, "version": "0.1.0"},
        "node": "Carrier",
        "targets": [{"field": "contract_status"}],
        "entity": {"id": "carrier:e5b", "legal_name": "Synthetic Carrier", **entity},
        "object_type": "carrier",
        "objective": "Compare two fields",
        "max_passes": 1,
    }
    if observations:
        body["observations"] = observations
    return body


def _obs(value: Any, ref: str, kind: str = "kind.contract", **extra: Any) -> dict[str, Any]:
    return {
        "field": "contracted_units",
        "value": value,
        "source_kind": kind,
        "source_ref": ref,
        **extra,
    }


def _record(result: dict[str, Any]) -> dict[str, Any]:
    return next(
        e["inference_provenance"]["contract_status"]
        for e in result["inferences"]
        if "contract_status" in e.get("inference_provenance", {})
    )


async def test_qualified_operands_fire_with_both_in_lineage(flags: None, root: Path) -> None:
    result = await _converge(root, _payload([_obs(500, REF_A, confidence=0.8)], power_units=820))

    entry = result["field_evidence"]["contract_status"]
    assert (entry["state"], entry["value"]) == ("inferred", "met")
    derivation = entry["derivation"]
    assert derivation["method"] == "fleet-meets-contract"
    assert derivation["inputs"] == ["contracted_units", "power_units"]
    assert derivation["input_sources"] == {
        "contracted_units": [REF_A],
        "power_units": ["entity.power_units"],
    }
    record = _record(result)
    assert record["input_confidence"] == {"power_units": 1.0, "contracted_units": 0.8}
    assert record["confidence"] == min(0.9, 0.8)


async def test_a_failing_comparison_derives_nothing(flags: None, root: Path) -> None:
    result = await _converge(root, _payload([_obs(900, REF_A)], power_units=820))
    assert result["field_evidence"]["contract_status"]["state"] == "unknown"


async def test_a_missing_right_operand_stays_unknown(flags: None, root: Path) -> None:
    result = await _converge(root, _payload([], power_units=820))
    assert result["field_evidence"]["contract_status"]["state"] == "unknown"


async def test_a_missing_left_operand_stays_unknown(flags: None, root: Path) -> None:
    result = await _converge(root, _payload([_obs(500, REF_A)]))
    assert result["field_evidence"]["contract_status"]["state"] == "unknown"


async def test_conflicting_observations_are_no_operand(flags: None, root: Path) -> None:
    same_time = "2026-11-01T00:00:00+00:00"
    observations = [
        _obs(500, REF_A, observed_at=same_time),
        _obs(900, REF_B, observed_at=same_time),
    ]
    result = await _converge(root, _payload(observations, power_units=820))
    assert result["field_evidence"]["contracted_units"]["state"] == "conflicting"
    assert result["field_evidence"]["contract_status"]["state"] == "unknown"


async def test_inadmissible_evidence_is_no_operand(flags: None, root: Path) -> None:
    result = await _converge(root, _payload([_obs(500, REF_A, kind="kind.other")], power_units=820))
    assert result["field_evidence"]["contracted_units"]["inadmissible_sources"]
    assert result["field_evidence"]["contract_status"]["state"] == "unknown"


async def test_the_reference_flag_off_never_fires(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "l9_observation_premises_enabled", True)
    monkeypatch.setattr(get_settings(), "l9_rule_field_references_enabled", False)
    result = await _converge(root, _payload([_obs(500, REF_A)], power_units=820))
    assert result["field_evidence"]["contract_status"]["state"] == "unknown"


async def test_literal_rules_are_identical_with_the_reference_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The checked-in literal-only fixture answers the same with the flag on and off."""
    payload = _payload([], power_units=820, on_time_pct=0.97)
    payload["targets"] = [{"field": "fleet_class"}, {"field": "service_tier"}]

    def stable(result: dict[str, Any]) -> dict[str, Any]:
        keys = ("state", "fields", "field_evidence", "proposals", "inferences")
        return {k: result.get(k) for k in keys}

    root = FIXTURE.parents[1]
    monkeypatch.setattr(get_settings(), "l9_rule_field_references_enabled", False)
    off = await _converge(root, payload)
    monkeypatch.setattr(get_settings(), "l9_rule_field_references_enabled", True)
    on = await _converge(root, payload)
    assert stable(on) == stable(off)
    assert off["fields"]["service_tier"] == "preferred"

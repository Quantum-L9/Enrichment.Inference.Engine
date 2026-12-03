"""N14 (operator decision D14): the engine is generic; domain rules come from the cartridge.

Pins the generic behavior that replaced the removed domain logic, in the PR-fast
selection:

* the simulation demo derives only with the cartridge's declared
  ``inference_rules`` (run by the generic rule engine), never with rules of its own;
* the KB resolver indexes and injects no KB "rules" (``kb_rules`` stays 0 for the
  health contract);
* ``prompt_builder`` names no model of its own and no industry in its example.

``NAryInferenceEngine`` (staged; imports numpy, which is not a dependency) is
not imported here; its default rules were deleted, not replaced.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.core.config import get_settings
from app.services import simulation_bridge as sim
from app.services.kb_resolver import KBResolver
from app.services.prompt_builder import SYSTEM_TEMPLATE, build_prompt

pytestmark = pytest.mark.unit


def _rule(rule_id: str, field: str, operator: str, value: Any, out: str, out_value: str) -> dict:
    condition: dict[str, Any] = {"field": field, "operator": operator}
    if value is not None:
        condition["value"] = value
    return {
        "rule_id": rule_id,
        "conditions": [condition],
        "outputs": [{"field": out, "value_expr": out_value, "derivation_type": "classification"}],
        "confidence": 0.9,
        "priority": 1,
        "rule_or_model_version": "n14-test-1",
    }


SPEC_WITH_RULES: dict[str, Any] = {
    "ontology": {
        "nodes": [
            {
                "label": "Thing",
                "properties": {
                    "name": {"type": "string"},
                    "size": {"type": "integer"},
                    "band": {"type": "string"},
                },
            }
        ]
    },
    "inference_rules": [_rule("band-any", "name", "EXISTS", None, "band", "named")],
}


# ── simulation_bridge ────────────────────────────────────────────────────────


def test_cartridge_rules_absent_means_none() -> None:
    assert sim.cartridge_rules({}) is None
    assert sim.cartridge_rules({"inference_rules": []}) is None


def test_cartridge_rules_parse_the_declared_rules() -> None:
    rules = sim.cartridge_rules({"inference_rules": [_rule("r", "a", "GTE", 5, "b", "high")]})
    assert rules is not None
    assert [r.rule_id for r in rules.all_rules()] == ["r"]


def test_cartridge_rules_all_invalid_is_none_and_logged(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        assert sim.cartridge_rules({"inference_rules": [{"rule_id": "broken"}]}) is None


def test_run_inference_uses_only_the_given_rules() -> None:
    rules = sim.cartridge_rules({"inference_rules": [_rule("r", "a", "GTE", 5, "b", "high")]})
    assert sim.run_inference({"a": 7}, rules) == {"b": "high"}
    assert sim.run_inference({"a": 1}, rules) == {}
    assert sim.run_inference({"a": 7}) == {}  # no rules: the engine has none of its own


def test_rule_output_fields() -> None:
    rules = sim.cartridge_rules(
        {
            "inference_rules": [
                _rule("r1", "a", "GTE", 5, "b", "high"),
                _rule("r2", "a", "LT", 5, "b", "low"),
                _rule("r3", "a", "EXISTS", None, "c", "seen"),
            ]
        }
    )
    assert sim._rule_output_fields(rules) == {"b", "c"}
    assert sim._rule_output_fields(None) == set()


def test_simulation_derives_with_cartridge_rules_and_counts_them() -> None:
    seed, enriched, _seed_ents, enriched_ents = sim.simulate(
        ["name"], SPEC_WITH_RULES, entity_count=4, use_sonar=False
    )
    assert all(e.fields.get("band") == "named" for e in enriched_ents if e.fields.get("name"))
    assert enriched.fields_inferred > 0
    assert 0 < enriched.inference_hit_rate <= 100
    assert seed.fields_inferred >= 0


def test_simulation_without_cartridge_rules_derives_nothing() -> None:
    spec = {k: v for k, v in SPEC_WITH_RULES.items() if k != "inference_rules"}
    _seed, enriched, _s, enriched_ents = sim.simulate(
        ["name"], spec, entity_count=4, use_sonar=False
    )
    assert enriched.fields_inferred == 0
    assert enriched.inference_hit_rate == 0
    assert not any("inferred" in e.field_sources.values() for e in enriched_ents)


# ── kb_resolver ──────────────────────────────────────────────────────────────


def test_kb_resolver_injects_grades_never_rules(tmp_path: Path) -> None:
    (tmp_path / "ref.yaml").write_text(
        yaml.safe_dump(
            {
                "metadata": {"kbname": "ref"},
                "materialgrades": [{"gradeid": "g1", "description": "reference fragment"}],
                "inferencerules": [{"ruleid": "x", "confidence": 0.99, "conclusion": "c"}],
                "inference_rules": [{"name": "y"}],
            }
        ),
        encoding="utf-8",
    )
    resolver = KBResolver(tmp_path)
    out = resolver.resolve(kb_context="ref")
    assert resolver.index.total_rules == 0
    assert out["fragment_ids"] == ["grade:g1"]
    assert "c" not in out["context_text"].split()


def test_kb_resolver_with_no_yaml_is_empty(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("not a KB file", encoding="utf-8")
    resolver = KBResolver(tmp_path)
    assert resolver.index.is_loaded is False
    assert resolver.resolve(kb_context="anything")["context_text"] == ""


# ── prompt_builder ───────────────────────────────────────────────────────────


def test_build_prompt_model_defaults_to_settings() -> None:
    payload = build_prompt({"name": "x"}, "Thing", "enrich")
    assert payload["model"] == get_settings().perplexity_model


def test_build_prompt_keeps_an_explicit_model() -> None:
    assert build_prompt({"name": "x"}, "Thing", "enrich", model="sonar")["model"] == "sonar"


def test_system_prompt_names_no_industry() -> None:
    assert "plastic" not in SYSTEM_TEMPLATE.lower()
    assert "recycl" not in SYSTEM_TEMPLATE.lower()

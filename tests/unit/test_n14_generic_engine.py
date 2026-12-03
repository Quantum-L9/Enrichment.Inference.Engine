"""N14 (operator decision D14): the engine is generic; domain rules come from the cartridge.

Pins, in the PR-fast selection, the generic behavior that replaced removed
domain logic:

* the KB resolver indexes and injects no KB "rules" (``kb_rules`` stays 0 for
  the health contract);
* ``prompt_builder`` names no model of its own and no industry in its example.

The simulation demo (``simulation_bridge``) is unchanged in this PR; its
retirement PR deletes it after #531, with its tests. ``NAryInferenceEngine``
(staged; it imports numpy, which is not a dependency) lost its default rules
without replacement.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from app.core.config import get_settings
from app.services.kb_resolver import KBResolver
from app.services.prompt_builder import SYSTEM_TEMPLATE, build_prompt

pytestmark = pytest.mark.unit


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

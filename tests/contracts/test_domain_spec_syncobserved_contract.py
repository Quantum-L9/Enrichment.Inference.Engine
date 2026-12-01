"""``syncobserved`` must be a JSON boolean at spec publication (eie-l5-A3).

``app.engines.sync_field_set`` reads ``syncobserved: false`` as a full-mode
field's opt-out of the observed fallback (operator decision D1) and fails closed
on any other value at runtime. Publication is stricter: a non-boolean
``syncobserved`` is a schema error naming the property path, beside the same
check for ``evidenceonly``. Absence stays valid. The repository's published
PlasticOS spec and every test cartridge still validate.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from app.engines.domain_spec_schema import validate_spec

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[2]
_TENANT = "syncobserved-probe"


def _spec(prop: dict[str, Any], *, query: bool = False) -> dict[str, Any]:
    spec: dict[str, Any] = {
        "name": _TENANT,
        "version": "1.0.0",
        "ontology": {
            "nodes": [
                {
                    "label": "Gauge",
                    "properties": [{"name": "gauge_id", "type": "string"}, prop],
                }
            ]
        },
    }
    if query:
        spec["queryschema"] = {"fields": [prop]}
    return spec


@pytest.mark.parametrize("value", [True, False])
def test_a_boolean_syncobserved_is_accepted(value: bool) -> None:
    prop = {"name": "reading", "type": "float", "syncobserved": value}
    validated = validate_spec(_spec(prop), _TENANT)
    declared = validated["ontology"]["nodes"][0]["properties"][1]
    assert declared["syncobserved"] is value


def test_an_absent_syncobserved_is_accepted() -> None:
    validate_spec(_spec({"name": "reading", "type": "float"}), _TENANT)


@pytest.mark.parametrize("value", ["false", "true", 0, 1, None, [], {}])
def test_a_non_boolean_syncobserved_is_refused_with_its_path(value: Any) -> None:
    prop = {"name": "reading", "type": "float", "syncobserved": value}
    with pytest.raises(
        ValueError, match=r"^Gauge\.properties\.reading\.syncobserved must be boolean$"
    ):
        validate_spec(_spec(prop), _TENANT)


def test_a_container_declaration_is_checked_too() -> None:
    prop = {
        "name": "lines",
        "type": "list",
        "syncobserved": "false",
        "items": {"type": "map", "properties": [{"name": "ref", "type": "string"}]},
    }
    with pytest.raises(ValueError, match=r"Gauge\.properties\.lines\.syncobserved must be boolean"):
        validate_spec(_spec(prop), _TENANT)


def test_queryschema_fields_are_checked_by_the_same_rule() -> None:
    good = {"name": "reading", "type": "float"}
    spec = _spec(good, query=True)
    spec["queryschema"]["fields"] = [{"name": "q", "type": "string", "syncobserved": 0}]
    with pytest.raises(ValueError, match=r"queryschema\.fields\.q\.syncobserved must be boolean"):
        validate_spec(spec, _TENANT)


_SPECS = sorted(
    [
        *_ROOT.glob("domains/*/spec.yaml"),
        *_ROOT.glob("domains/*/revisions/*/spec.yaml"),
        *_ROOT.glob("tests/fixtures/cartridges/*/spec.yaml"),
        *_ROOT.glob("tests/e2e/gate_loop/cartridges/*/spec.yaml"),
    ]
)


def test_the_spec_inventory_is_not_empty() -> None:
    assert any("plasticos/revisions" in str(p) for p in _SPECS)
    assert any("cartridges" in str(p) for p in _SPECS)


@pytest.mark.parametrize("path", _SPECS, ids=lambda p: str(p.relative_to(_ROOT)))
def test_published_revisions_and_cartridges_still_validate(path: Path) -> None:
    spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    validate_spec(spec, spec["name"])

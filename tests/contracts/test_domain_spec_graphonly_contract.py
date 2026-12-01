"""``graphonly: true`` declaration key (lane L10-d, M-L10-GO D10-3).

A domain property declared ``graphonly: true`` may be enriched and synced to
CEG but is never a CRM-mapped field. Contract pinned here:

- publication (``domain_spec_schema.validate_spec``) accepts ``true``, ``false``
  and absence, and refuses any non-boolean with the property path;
- ``spec_types.graph_only_properties`` returns exactly the declared graph-only
  properties of a node, none when absent, keyed on the declaration only;
- the key is EIE-only: not part of the typed shape the compatibility contract
  compares with CEG (``domain_spec_compatibility._shape_defects``);
- every published PlasticOS revision and every test domain still validates.

Markers: unit
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from app.engines.domain_spec_compatibility import _shape_defects
from app.engines.domain_spec_schema import validate_spec
from app.engines.spec_types import graph_only_properties, node_properties, shape

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[2]
_TENANT = "graphonly-probe"


def _spec(*props: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": _TENANT,
        "version": "1.0.0",
        "ontology": {
            "nodes": [
                {
                    "label": "Gauge",
                    "properties": [{"name": "gauge_id", "type": "string"}, *props],
                }
            ]
        },
    }


@pytest.mark.parametrize("value", [True, False])
def test_a_boolean_graphonly_is_accepted(value: bool) -> None:
    validated = validate_spec(
        _spec({"name": "reading", "type": "float", "graphonly": value}), _TENANT
    )
    assert validated["ontology"]["nodes"][0]["properties"][1]["graphonly"] is value


def test_an_absent_graphonly_is_accepted() -> None:
    validate_spec(_spec({"name": "reading", "type": "float"}), _TENANT)


@pytest.mark.parametrize("value", ["true", "false", 1, 0, None, [], {}])
def test_a_non_boolean_graphonly_is_refused_with_its_path(value: Any) -> None:
    prop = {"name": "reading", "type": "float", "graphonly": value}
    with pytest.raises(
        ValueError, match=r"^Gauge\.properties\.reading\.graphonly must be boolean$"
    ):
        validate_spec(_spec(prop), _TENANT)


def test_queryschema_fields_are_checked_by_the_same_rule() -> None:
    spec = _spec({"name": "reading", "type": "float"})
    spec["queryschema"] = {"fields": [{"name": "q", "type": "string", "graphonly": "true"}]}
    with pytest.raises(ValueError, match=r"queryschema\.fields\.q\.graphonly must be boolean"):
        validate_spec(spec, _TENANT)


def test_the_helper_returns_exactly_the_declared_graph_only_properties() -> None:
    spec = _spec(
        {"name": "reading", "type": "float", "graphonly": True},
        {"name": "band", "type": "string", "graphonly": False},
        {"name": "unit", "type": "string"},
        {
            "name": "lines",
            "type": "list",
            "graphonly": True,
            "items": {"type": "map", "properties": [{"name": "ref", "type": "string"}]},
        },
    )
    validate_spec(spec, _TENANT)
    props = node_properties(spec, "Gauge")
    assert props is not None
    assert graph_only_properties(props) == frozenset({"reading", "lines"})


def test_the_helper_returns_none_when_no_property_is_graph_only() -> None:
    spec = _spec({"name": "reading", "type": "float"})
    props = node_properties(spec, "Gauge")
    assert props is not None
    assert graph_only_properties(props) == frozenset()
    assert graph_only_properties([]) == frozenset()


def test_the_helper_counts_only_a_literal_true() -> None:
    # Defence in depth for an unvalidated declaration: a truthy non-boolean is
    # not a graph-only marker.
    decls = [
        {"name": "a", "type": "string", "graphonly": "true"},
        {"name": "b", "type": "string", "graphonly": 1},
        {"name": "c", "type": "string", "graphonly": True},
    ]
    assert graph_only_properties(decls) == frozenset({"c"})


def test_the_key_is_not_part_of_the_ceg_compared_shape() -> None:
    for decl in (
        {"name": "reading", "type": "float", "graphonly": True},
        {
            "name": "lines",
            "type": "list",
            "graphonly": True,
            "items": {"type": "map", "properties": [{"name": "ref", "type": "string"}]},
        },
    ):
        bare = {k: v for k, v in decl.items() if k != "graphonly"}
        assert shape(decl) == shape(bare)
        assert _shape_defects(decl["name"], shape(decl), shape(bare)) == []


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
    assert any("tests/" in str(p) for p in _SPECS)


@pytest.mark.parametrize("path", _SPECS, ids=lambda p: str(p.relative_to(_ROOT)))
def test_published_revisions_and_test_domains_still_validate(path: Path) -> None:
    spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    validate_spec(spec, spec["name"])

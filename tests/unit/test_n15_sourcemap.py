"""N15 (a): declared line shaping (``items.sourcemap``) and its spec validation.

* Parity oracle: with the PlasticOS 0.6.4 ``sourcemap`` (the declaration lane
  N15 (b) publishes) applied to a copy of today's cartridge, the generic shaper
  produces byte-identical output to ``polymer_capability`` on every case of the
  E5 characterization corpus. That is what licenses deleting the module in (c).
* A neutral cartridge with no PlasticOS vocabulary is shaped the same way, so
  the mechanism is generic.
* Spec validation refuses every malformed or misplaced ``sourcemap``.
* The eie-ceg-sync/v2 verdict does not see the EIE-only key.
* Until a cartridge declares a sourcemap, the converge leg keeps its fallback.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.engines import polymer_capability
from app.engines.domain_spec_compatibility import check_compatibility
from app.engines.domain_spec_schema import validate_spec
from app.engines.sourcemap import (
    CONVERTERS,
    bind_shaper,
    declared_sourcemaps,
    shape_graph_fields,
    shape_lines,
)

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
FIELD = "processed_polymers"
NODE = "Facility"

# The declaration lane N15 (b) adds to the PlasticOS cartridge (0.6.4).
PLASTICOS_SOURCEMAP: dict[str, Any] = {
    "detect": ["polymer", "polymer_id"],
    "keys": {
        "code": {"from": ["polymer", "polymer_id.code"]},
        "line_id": {"from": ["id"], "as": "decimal_id"},
        "direction": {"from": ["direction"], "as": "text", "optional": True},
        "form": {"from": ["form"], "as": "text", "optional": True},
    },
    "on_empty": "omit",
}


def _plasticos() -> dict[str, Any]:
    return yaml.safe_load((ROOT / "domains/plasticos/spec.yaml").read_text(encoding="utf-8"))


def _items(spec: dict[str, Any], node: str, field: str) -> dict[str, Any]:
    for entry in spec["ontology"]["nodes"]:
        if entry["label"] == node:
            for prop in entry["properties"]:
                if prop["name"] == field:
                    return prop["items"]
    raise AssertionError(f"{node}.{field} not declared")


def _with_sourcemap(sourcemap: Any = None) -> dict[str, Any]:
    spec = _plasticos()
    _items(spec, NODE, FIELD)["sourcemap"] = copy.deepcopy(
        PLASTICOS_SOURCEMAP if sourcemap is None else sourcemap
    )
    return spec


def _refuse_fallback(_domain: str, _fields: dict[str, Any]) -> dict[str, Any]:
    raise AssertionError("a declared sourcemap must not reach the fallback")


# ── parity oracle ────────────────────────────────────────────────────────────

_PROFILE = {"polymer": "HDPE", "id": 411, "direction": "in", "form": "Pellet"}
CORPUS: list[Any] = [
    [_PROFILE],
    [{"polymer": "  HDPE  ", "id": "0411"}],
    [{"polymer": "", "polymer_id": {"code": " PP "}, "id": "7"}],
    [{"polymer": "   ", "polymer_id": {"code": ""}, "id": 3}],
    [{"polymer_id": "PP", "id": 3}],
    [{"polymer": "HDPE", "id": True}],
    [{"polymer": "HDPE", "id": False}],
    [{"polymer": "HDPE", "id": ""}],
    [{"polymer": "HDPE", "id": "1a"}],
    [{"polymer": "HDPE", "id": "-1"}],
    [{"polymer": "HDPE", "id": "٣"}],
    [{"polymer": "HDPE", "id": 1.0}],
    [{"polymer": "HDPE", "id": "000"}],
    [{"polymer": "HDPE", "id": "9" * 5000}],
    [{"polymer": "HDPE", "id": 1, "direction": "", "form": " "}],
    [{"polymer": "HDPE", "id": 1, "direction": 5, "form": None}],
    [{"polymer": "HDPE", "id": 1, "capability_id": 9}],
    ["HDPE", {"polymer": "PP", "id": 1}],
    [{"code": "HDPE", "line_id": "411"}, {"polymer": "PP", "id": 2}],
    [{"code": "HDPE", "line_id": "411"}],
    [{"polymer": "HDPE"}],
    [{"polymer_id": {"code": "PP"}}],
    [],
    "HDPE",
    '[{"polymer": "HDPE"}]',
    7,
    {"polymer": "HDPE"},
    None,
    [_PROFILE, {"polymer": "LDPE", "id": 412}, {"polymer": "PP", "id": None}],
]


@pytest.mark.parametrize("value", CORPUS, ids=lambda v: json.dumps(v)[:40])
def test_declared_sourcemap_is_byte_identical_to_polymer_capability(value: Any) -> None:
    spec = validate_spec(_with_sourcemap(), "plasticos")
    shape = bind_shaper(spec, NODE, fallback=_refuse_fallback)
    fields = {FIELD: copy.deepcopy(value), "name": "Buyer"}
    expected = polymer_capability.shape_graph_fields("plasticos", copy.deepcopy(fields))
    actual = shape("plasticos", fields)
    assert json.dumps(actual) == json.dumps(expected)
    assert fields == {FIELD: value, "name": "Buyer"}  # the input is not mutated


def test_fields_without_the_mapped_field_are_returned_by_identity() -> None:
    shape = bind_shaper(validate_spec(_with_sourcemap(), "plasticos"), NODE, _refuse_fallback)
    fields = {"name": "Acme"}
    assert shape("plasticos", fields) is fields
    nulls = {FIELD: None}
    assert shape("plasticos", nulls) is nulls


def test_on_empty_keep_sends_an_empty_list() -> None:
    sourcemap = {**PLASTICOS_SOURCEMAP, "on_empty": "keep"}
    shaped = shape_graph_fields({FIELD: sourcemap}, {FIELD: [{"polymer": "HDPE"}]})
    assert shaped == {FIELD: []}


# ── fallback while no cartridge declares one ─────────────────────────────────


def test_a_spec_without_sourcemap_keeps_the_fallback() -> None:
    spec = validate_spec(_plasticos(), "plasticos")
    assert declared_sourcemaps(spec, NODE) == {}
    assert bind_shaper(spec, NODE, polymer_capability.shape_graph_fields) is (
        polymer_capability.shape_graph_fields
    )


@pytest.mark.parametrize("node_label", [None, "", "PolymerFamily", "Unknown"])
def test_no_sourcemap_outside_the_endpoint_node(node_label: str | None) -> None:
    spec = validate_spec(_with_sourcemap(), "plasticos")
    assert declared_sourcemaps(spec, node_label) == {}
    assert bind_shaper(spec, node_label, _refuse_fallback) is _refuse_fallback


@pytest.mark.parametrize("spec", [None, {}, {"sync": []}, {"ontology": [], "sync": {}}])
def test_malformed_spec_shapes_nothing(spec: Any) -> None:
    assert declared_sourcemaps(spec, NODE) == {}


# ── neutral cartridge: no PlasticOS vocabulary ───────────────────────────────


def _neutral(sourcemap: Any) -> dict[str, Any]:
    return {
        "name": "neutral",
        "version": "1.0.0",
        "ontology": {
            "nodes": [
                {
                    "label": "Plant",
                    "properties": [
                        {"name": "plant_id", "type": "string"},
                        {
                            "name": "parts",
                            "type": "list",
                            "items": {
                                "type": "map",
                                "properties": [
                                    {"name": "sku", "type": "string", "required": True},
                                    {"name": "slot", "type": "string"},
                                    {"name": "note", "type": "string"},
                                ],
                                "sourcemap": sourcemap,
                            },
                        },
                    ],
                },
                {"label": "Part", "properties": [{"name": "sku", "type": "string"}]},
            ]
        },
        "sync": {
            "endpoints": [
                {
                    "path": "/v1/sync/plant",
                    "targetnode": "Plant",
                    "idproperty": "plant_id",
                    "childsync": [
                        {
                            "field": "parts",
                            "targetnode": "Part",
                            "targetid": "sku",
                            "edgetype": "USES",
                            "edgedirection": "parenttochild",
                            "edgeidentity": "slot",
                        }
                    ],
                }
            ]
        },
    }


NEUTRAL_SOURCEMAP: dict[str, Any] = {
    "detect": ["part_ref"],
    "keys": {
        "sku": {"from": ["part_ref.sku", "part_ref.alt"]},
        "slot": {"from": ["row"], "as": "decimal_id"},
        "note": {"from": ["memo"], "as": "text", "optional": True},
    },
    "on_empty": "omit",
}


def test_neutral_cartridge_is_shaped_by_its_own_declaration() -> None:
    spec = validate_spec(_neutral(NEUTRAL_SOURCEMAP), "neutral")
    shape = bind_shaper(spec, "Plant", fallback=_refuse_fallback)
    source = [
        {"part_ref": {"sku": " A-1 "}, "row": 12, "memo": "front"},
        {"part_ref": {"alt": "B-2"}, "row": "007"},
        {"part_ref": {"sku": "C-3"}},  # no slot: not a line
    ]
    assert shape("neutral", {"parts": source, "plant_id": "p1"}) == {
        "parts": [
            {"sku": "A-1", "slot": "12", "note": "front"},
            {"sku": "B-2", "slot": "7"},
        ],
        "plant_id": "p1",
    }
    assert shape("neutral", {"parts": [{"part_ref": {}}]}) == {}
    wire = [{"sku": "A-1", "slot": "12"}]
    assert shape("neutral", {"parts": wire})["parts"] is wire


def test_neutral_shaping_ignores_the_domain_argument() -> None:
    spec = validate_spec(_neutral(NEUTRAL_SOURCEMAP), "neutral")
    shape = bind_shaper(spec, "Plant", fallback=_refuse_fallback)
    fields = {"parts": [{"part_ref": {"sku": "A"}, "row": 1}]}
    assert shape("anything", fields) == shape("neutral", fields)


def test_shape_lines_leaves_non_source_values() -> None:
    for value in ("x", 7, {"part_ref": {}}, [{"sku": "A"}], []):
        assert shape_lines(value, NEUTRAL_SOURCEMAP) is value


# ── validation: refusals ─────────────────────────────────────────────────────


def _key(**rule: Any) -> dict[str, Any]:
    keys = copy.deepcopy(PLASTICOS_SOURCEMAP["keys"])
    keys["form"] = rule
    return {**PLASTICOS_SOURCEMAP, "keys": keys}


REFUSED: dict[str, Any] = {
    "not a mapping": ["polymer"],
    "unknown sourcemap key": {**PLASTICOS_SOURCEMAP, "eval": "x"},
    "empty detect": {**PLASTICOS_SOURCEMAP, "detect": []},
    "missing detect": {k: v for k, v in PLASTICOS_SOURCEMAP.items() if k != "detect"},
    "duplicate detect": {**PLASTICOS_SOURCEMAP, "detect": ["polymer", "polymer"]},
    "non-identifier detect": {**PLASTICOS_SOURCEMAP, "detect": ["poly mer"]},
    "bad on_empty": {**PLASTICOS_SOURCEMAP, "on_empty": "drop"},
    "empty keys": {**PLASTICOS_SOURCEMAP, "keys": {}},
    "undeclared line key": {
        **PLASTICOS_SOURCEMAP,
        "keys": {**PLASTICOS_SOURCEMAP["keys"], "grade": {"from": ["grade"]}},
    },
    "unknown converter": _key(**{"from": ["form"], "as": "eval"}),
    "empty from": _key(**{"from": []}),
    "non-list from": _key(**{"from": "form"}),
    "bad path": _key(**{"from": ["form..x"]}),
    "non-bool optional": _key(**{"from": ["form"], "optional": "yes"}),
    "unknown line-key field": _key(**{"from": ["form"], "default": "Pellet"}),
    "optional edge identity": {
        **PLASTICOS_SOURCEMAP,
        "keys": {
            **PLASTICOS_SOURCEMAP["keys"],
            "line_id": {"from": ["id"], "as": "decimal_id", "optional": True},
        },
    },
    "unmapped edge identity": {
        **PLASTICOS_SOURCEMAP,
        "keys": {k: v for k, v in PLASTICOS_SOURCEMAP["keys"].items() if k != "line_id"},
    },
    "unmapped target id": {
        **PLASTICOS_SOURCEMAP,
        "keys": {k: v for k, v in PLASTICOS_SOURCEMAP["keys"].items() if k != "code"},
    },
    "optional target id": {
        **PLASTICOS_SOURCEMAP,
        "keys": {
            **PLASTICOS_SOURCEMAP["keys"],
            "code": {"from": ["polymer"], "optional": True},
        },
    },
}


@pytest.mark.parametrize("case", sorted(REFUSED))
def test_malformed_sourcemap_is_refused(case: str) -> None:
    with pytest.raises(ValueError, match="sourcemap"):
        validate_spec(_with_sourcemap(REFUSED[case]), "plasticos")


def test_sourcemap_on_the_list_itself_is_refused() -> None:
    spec = _plasticos()
    for node in spec["ontology"]["nodes"]:
        for prop in node["properties"]:
            if prop["name"] == FIELD:
                prop["sourcemap"] = copy.deepcopy(PLASTICOS_SOURCEMAP)
    with pytest.raises(ValueError, match="sourcemap"):
        validate_spec(spec, "plasticos")


def test_sourcemap_below_the_items_is_refused() -> None:
    spec = _neutral(NEUTRAL_SOURCEMAP)
    parts = spec["ontology"]["nodes"][0]["properties"][1]["items"]
    parts["properties"][2] = {"name": "note", "type": "string", "sourcemap": {}}
    with pytest.raises(ValueError, match="sourcemap"):
        validate_spec(spec, "neutral")


def test_sourcemap_on_a_field_no_childsync_names_is_refused() -> None:
    spec = _neutral(NEUTRAL_SOURCEMAP)
    spec["sync"]["endpoints"][0]["childsync"] = []
    spec["ontology"]["nodes"][0]["properties"][1]["evidenceonly"] = True
    with pytest.raises(ValueError, match="sourcemap is valid only on a childsync"):
        validate_spec(spec, "neutral")


def test_sourcemap_without_sync_is_refused() -> None:
    spec = _neutral(NEUTRAL_SOURCEMAP)
    del spec["sync"]
    with pytest.raises(ValueError, match="sourcemap is valid only on a childsync"):
        validate_spec(spec, "neutral")


def test_sourcemap_on_a_scalar_list_is_refused() -> None:
    spec = _neutral(NEUTRAL_SOURCEMAP)
    spec["ontology"]["nodes"][1]["properties"].append(
        {"name": "tags", "type": "list", "items": {"type": "string", "sourcemap": {}}}
    )
    with pytest.raises(ValueError, match="sourcemap is valid only on a childsync"):
        validate_spec(spec, "neutral")


def test_converters_are_a_closed_set() -> None:
    assert set(CONVERTERS) == {"trimmed", "text", "decimal_id"}


# ── eie-ceg-sync/v2 does not see the EIE-only key ────────────────────────────


def test_compatibility_verdict_is_unchanged_by_a_sourcemap() -> None:
    ceg = yaml.safe_load((ROOT / "tests/fixtures/ceg/plasticos.spec.yaml").read_text())
    assert check_compatibility(_with_sourcemap(), ceg) == check_compatibility(_plasticos(), ceg)

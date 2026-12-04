"""Contract: declared line shaping (``items.sourcemap``), lane N15.

Pins the grammar documented in ``docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md``
*Declared line shaping* against the code that enforces it:

* the documented key, converter and ``on_empty`` vocabularies are exactly the
  ones ``app/engines/sourcemap.py`` accepts;
* the key is EIE-only: the ``eie-ceg-sync/v2`` verdict is identical with and
  without it;
* the published PlasticOS cartridge is still valid, and declares no sourcemap
  until lane N15 (b) publishes one, so its converge leg keeps its previous
  shaper.

Behaviour (parity, refusals, neutral cartridge) is covered in
``tests/unit/test_n15_sourcemap.py``.
"""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.engines.domain_spec_compatibility import check_compatibility
from app.engines.domain_spec_schema import validate_spec
from app.engines.sourcemap import (
    CONVERTERS,
    DEFAULT_CONVERTER,
    LINE_KEY_FIELDS,
    ON_EMPTY,
    SOURCEMAP_KEYS,
    declared_sourcemaps,
)

pytestmark = [pytest.mark.unit, pytest.mark.enforcement]

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md"

_SOURCEMAP = {
    "detect": ["polymer", "polymer_id"],
    "keys": {
        "code": {"from": ["polymer", "polymer_id.code"]},
        "line_id": {"from": ["id"], "as": "decimal_id"},
    },
    "on_empty": "omit",
}


def _section() -> str:
    text = DOC.read_text(encoding="utf-8")
    start = text.index("### Declared line shaping")
    return text[start : text.index("\nNonempty `gates`", start)]


def _plasticos() -> dict[str, Any]:
    return yaml.safe_load((ROOT / "domains/plasticos/spec.yaml").read_text(encoding="utf-8"))


def _with_sourcemap() -> dict[str, Any]:
    spec = _plasticos()
    for node in spec["ontology"]["nodes"]:
        for prop in node["properties"]:
            if prop["name"] == "processed_polymers":
                prop["items"]["sourcemap"] = copy.deepcopy(_SOURCEMAP)
    return spec


def test_documented_vocabulary_matches_the_engine() -> None:
    block = re.search(r"```yaml\n(.*?)```", _section(), re.S)
    assert block is not None
    grammar = block.group(1)
    for key in SOURCEMAP_KEYS:
        assert re.search(rf"^\s*{key}:", grammar, re.M), key
    for field in LINE_KEY_FIELDS:
        assert f"{field}:" in grammar, field
    assert "as: " + "|".join(CONVERTERS) in grammar
    assert "on_empty: " + "|".join(sorted(ON_EMPTY, reverse=True)) in grammar
    assert f"`{DEFAULT_CONVERTER}` (the default)" in _section()


def test_eie_ceg_sync_v2_verdict_ignores_the_sourcemap() -> None:
    ceg = yaml.safe_load((ROOT / "tests/fixtures/ceg/plasticos.spec.yaml").read_text())
    assert check_compatibility(_with_sourcemap(), ceg) == check_compatibility(_plasticos(), ceg)


def test_published_plasticos_is_valid_and_declares_no_sourcemap_yet() -> None:
    spec = validate_spec(_plasticos(), "plasticos")
    assert declared_sourcemaps(spec, "Facility") == {}
    assert declared_sourcemaps(validate_spec(_with_sourcemap(), "plasticos"), "Facility")

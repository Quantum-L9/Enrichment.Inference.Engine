"""`l9-ops` fixture cartridge contract (mission L9-DOMAIN-OPERATIONALIZATION-01, EIE slice 2).

The successor of the frozen `l9-org-eie` fixture. It loads and validates through
the existing, unchanged reader, validator and cartridge contract CLI like any
tenant, and its sync declaration passes `eie-ceg-sync/v2` against CEG's `l9-ops`
pack as vendored. It is a test fixture: not under `domains/`, never published,
unknown to `app/`.

Offline: no network, no provider.

L9_META:
  tier: 2
  domain: enrichment
  authority: docs/campaigns/l9-domain-operationalization-01-12-26-26 (slice 2)
  pr_class: tier2_test
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.engines.domain_spec_compatibility import check_compatibility
from app.engines.domain_yaml_reader import DomainYamlReader, validate_native_spec
from app.engines.inference.rule_engine import infer
from app.engines.inference.rule_loader import parse_rules
from app.engines.spec_types import row_properties
from app.engines.sync_field_set import full_mode
from tools.cartridge_contract import validate_file

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
CARTRIDGES = REPO / "tests/fixtures/cartridges"
DOMAIN_ID = "l9-ops"
ROOT = CARTRIDGES / DOMAIN_ID
SPEC_PATH = ROOT / "spec.yaml"
MAPPING_PATH = ROOT / "MAPPING.md"
NODE = "Repository"
KEY = "repository_id"
ROW = (KEY, "revision", "packet_id")
OBSERVABLE = (
    "revision",
    "packet_id",
    "provided_capability_count",
    "provided_capability_kinds",
    "repository_dependency_count",
    "repository_dependent_count",
)
COMPUTED = {
    "provides_capabilities": "provided_capability_count",
    "has_observed_dependents": "repository_dependent_count",
}
SOURCE_KIND = "l9.observed.topology"

# CEG's `l9-ops` design pack, vendored read-only (MAPPING.md pins the commit).
CEG_PACK = REPO / "tests/fixtures/ceg/l9-ops.spec.yaml"
CEG_PACK_SHA256 = "42f08e4efc9c6a3162e70eb960e05393501983546ceceedbdb51976621d609a1"
CEG_REVISION = "78244782693e9ef059c601e87e7942cfc3b1b777"
# The frozen predecessor: this slice must not change it.
FROZEN = {
    "tests/fixtures/cartridges/l9-org-eie/spec.yaml": (
        "9eae6d9f78f9a00041107e02750153490bad63f9afe6895f2f37fed70baeb024"
    ),
    "tests/fixtures/cartridges/l9-org-eie/MAPPING.md": (
        "649ef5f7530d0e360453036519712b084a32787c65bfc6d764ac95346d13902f"
    ),
}
REAL_REPOSITORY_NAMES = (
    "quantum-l9",
    "constellation.gate",
    "cognitive.engine.graphs",
    "enrichment.inference.engine",
    "l9-constellation-topology",
    "l9-meta-injector",
)
HEX_TOKEN = re.compile(r"\b(?=[0-9a-f]*\d)[0-9a-f]{7,64}\b", re.IGNORECASE)


def _spec() -> dict[str, Any]:
    loaded = yaml.safe_load(SPEC_PATH.read_bytes())
    assert isinstance(loaded, dict)
    return loaded


def _properties(spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    (node,) = spec["ontology"]["nodes"]
    assert node["label"] == NODE
    return {p["name"]: p for p in node["properties"]}


def _ceg() -> dict[str, Any]:
    loaded = yaml.safe_load(CEG_PACK.read_bytes())
    assert isinstance(loaded, dict)
    return loaded


# ── Loads and validates through the existing mechanisms ──────────────────────


def test_cartridge_is_a_valid_native_spec() -> None:
    spec = _spec()
    assert validate_native_spec(spec, DOMAIN_ID) == spec


def test_cartridge_passes_the_cartridge_contract_cli() -> None:
    assert validate_file(SPEC_PATH) == {
        "ok": True,
        "file": str(SPEC_PATH),
        "tenant": DOMAIN_ID,
        "errors": [],
    }


def test_cartridge_loads_through_the_existing_reader() -> None:
    config = DomainYamlReader(CARTRIDGES).load(DOMAIN_ID)
    assert (config.domain_id, config.version) == (DOMAIN_ID, "0.1.0")
    assert list(config.node_schemas) == [NODE]
    schema = config.node_schemas[NODE]
    assert list(schema.properties) == [KEY, *OBSERVABLE, *COMPUTED]
    assert schema.required_fields == [KEY]


def test_identity_is_the_stable_repository_id_not_a_name() -> None:
    spec = _spec()
    (entity,) = spec["semantic_registry"]["canonical_entities"]
    assert (entity["entity_type"], entity["resolution_strategy"]) == (NODE, "exact")
    assert entity["key_fields"] == [KEY]
    assert "name" not in _properties(spec)


def test_every_observable_field_admits_only_topology_evidence() -> None:
    props = _properties(_spec())
    for name in OBSERVABLE:
        assert props[name]["evidence_classes"] == [SOURCE_KIND], name
        assert not props[name].get("required", False), name
    for name in COMPUTED:
        assert props[name]["managed_by"] == "computed", name
        assert props[name]["type"] == "bool", name


def test_no_ceg_owned_policy_is_declared() -> None:
    """Gates, ranking and scoring stay CEG's."""
    spec = _spec()
    for key in ("gates", "scoring", "ranking", "matching", "matchentities", "ranking_rules"):
        assert key not in spec, key


# ── Rules: only honest restatements, never a `false` ─────────────────────────


def test_rules_only_restate_an_observed_count_as_true() -> None:
    rules = _spec()["inference_rules"]
    assert len(rules) == len(COMPUTED)
    for rule in rules:
        (condition,) = rule["conditions"]
        (output,) = rule["outputs"]
        assert COMPUTED[output["field"]] == condition["field"]
        assert (condition["operator"], condition["value"]) == ("GTE", 1)
        assert output["value_expr"] is True


@pytest.mark.parametrize(("output", "premise"), sorted(COMPUTED.items()))
def test_rule_fires_on_a_present_premise_and_abstains_otherwise(output: str, premise: str) -> None:
    rules = parse_rules(_spec()["inference_rules"], strict=True)
    assert infer({KEY: "repo:x/y", premise: 3}, rules).derived_fields == {output: True}
    # Absent, or a zero a caller should never have stated: no derivation, never False.
    assert infer({KEY: "repo:x/y"}, rules).derived_fields == {}
    assert infer({KEY: "repo:x/y", premise: 0}, rules).derived_fields == {}


def test_cartridge_names_no_real_repository_or_revision() -> None:
    """No expected conclusion about a real repository can hide in the cartridge."""
    text = SPEC_PATH.read_text(encoding="utf-8")
    assert [name for name in REAL_REPOSITORY_NAMES if name in text.lower()] == []
    assert HEX_TOKEN.findall(text) == []


# ── Sync: consistent with CEG's pack, and silent ─────────────────────────────


def test_vendored_ceg_pack_is_the_pinned_bytes() -> None:
    assert hashlib.sha256(CEG_PACK.read_bytes()).hexdigest() == CEG_PACK_SHA256
    mapping = MAPPING_PATH.read_text(encoding="utf-8")
    assert CEG_PACK_SHA256 in mapping and CEG_REVISION in mapping


def test_sync_declaration_is_compatible_with_the_ceg_pack() -> None:
    verdict = check_compatibility(_spec(), _ceg())
    assert verdict["defects"] == []
    assert (verdict["verdict"], verdict["endpoints_checked"]) == ("pass", 1)
    assert verdict["tenant_id"] == _ceg()["domain"]["id"] == DOMAIN_ID
    # CEG's lowering owns the other endpoints and the row's provenance properties.
    assert verdict["ceg_endpoints_not_produced"] == [
        "/v1/sync/capabilities",
        "/v1/sync/depends-on",
        "/v1/sync/provides",
    ]
    assert verdict["ceg_properties_not_produced"] == {
        "/v1/sync/repositories": ["observed_at", "publication_run_id", "record_ref", "source_class"]
    }


def test_sync_row_is_legacy_mode_so_no_observed_value_is_ever_sent() -> None:
    """CEG declares no `F_provenance`; declaring one here would break compatibility."""
    spec = _spec()
    row = row_properties(spec, NODE)
    assert row is not None and tuple(row) == ROW
    assert not any(name.endswith("_provenance") for name in _properties(spec))
    assert not any(full_mode(name, row) for name in row)
    ceg_repository = next(n for n in _ceg()["ontology"]["nodes"] if n["label"] == NODE)
    assert not any(p["name"].endswith("_provenance") for p in ceg_repository["properties"])


# ── A test fixture, a successor, and nothing else touched ────────────────────


def test_cartridge_is_a_test_fixture_only() -> None:
    assert not (REPO / "domains" / DOMAIN_ID).exists()
    assert DOMAIN_ID not in DomainYamlReader(REPO / "domains").list_directory_domains()
    mentions = [
        str(path.relative_to(REPO))
        for path in sorted((REPO / "app").rglob("*.py"))
        if DOMAIN_ID in path.read_text(encoding="utf-8")
    ]
    assert mentions == [], f"shared code must not know the fixture cartridge: {mentions}"


def test_the_frozen_predecessor_is_unchanged() -> None:
    for path, digest in FROZEN.items():
        assert hashlib.sha256((REPO / path).read_bytes()).hexdigest() == digest, path


@pytest.mark.parametrize(
    "other",
    [REPO / "domains/plasticos/spec.yaml", CARTRIDGES / "freight-carriers/spec.yaml"],
    ids=["plasticos", "freight-carriers"],
)
def test_shares_no_node_or_field_with_a_commercial_cartridge(other: Path) -> None:
    theirs = yaml.safe_load(other.read_bytes())
    labels = {n["label"] for n in theirs["ontology"]["nodes"]}
    fields = {p["name"] for n in theirs["ontology"]["nodes"] for p in n["properties"]}
    assert NODE not in labels
    assert set(_properties(_spec())).isdisjoint(fields)


def test_mapping_accounts_for_every_term() -> None:
    """Each term maps to one CEG term, or is stated as EIE evidence only."""
    rows: dict[str, tuple[str, str]] = {}
    for line in MAPPING_PATH.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) >= 3 and not set(cells[0]) <= {"-", " "}:
            rows[cells[0]] = (cells[1], cells[2])
    ceg_repository = next(n for n in _ceg()["ontology"]["nodes"] if n["label"] == NODE)
    ceg_terms = {NODE} | {f"{NODE}.{p['name']}" for p in ceg_repository["properties"]}
    for term in (NODE, *_properties(_spec())):
        status, ceg = rows[f"`{term}`"]
        assert status in {"mapped", "EIE evidence only"}, term
        if status == "mapped":
            cited = set(re.findall(r"`([^`]+)`", ceg))
            assert len(cited) == 1 and cited <= ceg_terms, (term, ceg)
        # A field that rides the sync row must be a CEG term, and only those.
        assert (status == "mapped") == (term == NODE or term in ROW), term

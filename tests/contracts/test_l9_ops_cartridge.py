"""`l9-ops` fixture cartridge contract (mission L9-DOMAIN-OPERATIONALIZATION-01, EIE slice 2).

The successor of the frozen `l9-org-eie` fixture. It loads and validates through
the existing, unchanged reader, validator and cartridge contract CLI like any
tenant, and its sync declaration passes `eie-ceg-sync/v2` against CEG's `l9-ops`
pack as vendored. `domains/` serves exactly these bytes, published with the
operator's private approval. It stays unknown to `app/`.

Offline: no network, no provider.

L9_META:
  tier: 2
  domain: enrichment
  authority: docs/campaigns/l9-domain-operationalization-01-12-26-26 (slice 2)
  pr_class: tier2_test
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.engines.domain_spec_compatibility import check_compatibility
from app.engines.domain_yaml_reader import DomainYamlReader, validate_native_spec
from app.engines.inference.rule_engine import infer
from app.engines.inference.rule_loader import parse_rules
from app.engines.spec_types import row_properties
from app.engines.sync_field_set import full_mode, label, select
from app.services.domain_spec_workflow import publish_effective_spec
from tools.cartridge_contract import validate_file

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
CARTRIDGES = REPO / "tests/fixtures/cartridges"
DOMAIN_ID = "l9-ops"
ROOT = CARTRIDGES / DOMAIN_ID
SPEC_PATH = ROOT / "spec.yaml"
MAPPING_PATH = ROOT / "MAPPING.md"
REVIEW_PACKET = (
    REPO / "docs/campaigns/l9-domain-operationalization-01-12-26-26/CARTRIDGE-REVIEW-0.4.0.md"
)
NODE = "Repository"
KEY = "repository_id"
FULL_MODE = ("revision", "packet_id")
COMPANIONS = ("revision_provenance", "packet_id_provenance")
ROW = (KEY, "revision", "revision_provenance", "packet_id", "packet_id_provenance")
OBSERVABLE = (
    "revision",
    "packet_id",
    "provided_capability_count",
    "provided_capability_kinds",
    "repository_dependency_count",
    "repository_dependent_count",
)
# Computed output -> the premise its primary rule reads, in declaration order.
COMPUTED = {
    "provides_capabilities": "provided_capability_count",
    "has_observed_dependents": "repository_dependent_count",
    "has_observed_dependencies": "repository_dependency_count",
    "provides_command_capability": "provided_capability_kinds",
    "provides_http_route_capability": "provided_capability_kinds",
    "provides_library_export_capability": "provided_capability_kinds",
    "has_multi_kind_capability_surface": "provided_capability_kinds",
    "is_dependency_integration_point": "has_observed_dependents",
}
SOURCE_KIND = "l9.observed.topology"

# CEG's `l9-ops` design pack, vendored read-only (MAPPING.md pins the commit).
CEG_PACK = REPO / "tests/fixtures/ceg/l9-ops.spec.yaml"
CEG_PACK_SHA256 = "ee6a887c9be63c4edd2fb9963a327d4b6f1af2fd436b6d8ccd29ee90700d67b1"
CEG_REVISION = "b51932e1"
CEG_PACK_VERSION = "0.12.0-proposed"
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
    assert (config.domain_id, config.version) == (DOMAIN_ID, "0.4.0")
    assert list(config.node_schemas) == [NODE]
    schema = config.node_schemas[NODE]
    assert [name for name in schema.properties if name not in COMPANIONS] == [
        KEY,
        *OBSERVABLE,
        *COMPUTED,
    ]
    assert sorted(set(schema.properties) & set(COMPANIONS)) == sorted(COMPANIONS)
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


# ── Rules: honest derivations over present premises, never a `false` ────────

# Count rules: one GTE condition on the observed count the output restates.
COUNT_RULES = {
    "provides_capabilities": "provided_capability_count",
    "has_observed_dependents": "repository_dependent_count",
    "has_observed_dependencies": "repository_dependency_count",
}
# Kind rules: CONTAINS on the observed kinds list.
KIND_RULES = {
    "provides_command_capability": "command",
    "provides_http_route_capability": "http-route",
    "provides_library_export_capability": "library-export",
}


def test_every_rule_outputs_true_on_the_repository_node() -> None:
    rules = _spec()["inference_rules"]
    assert {rule["outputs"][0]["field"] for rule in rules} == set(COMPUTED)
    for rule in rules:
        (output,) = rule["outputs"]
        assert output["value_expr"] is True
        assert rule["node"] == NODE


def test_count_rules_restate_one_observed_count() -> None:
    by_output = {r["outputs"][0]["field"]: r for r in _spec()["inference_rules"]}
    for output, premise in COUNT_RULES.items():
        (condition,) = by_output[output]["conditions"]
        assert (condition["field"], condition["operator"], condition["value"]) == (
            premise,
            "GTE",
            1,
        )


def test_kind_rules_classify_the_observed_kinds_list() -> None:
    by_output = {r["outputs"][0]["field"]: r for r in _spec()["inference_rules"]}
    for output, kind in KIND_RULES.items():
        (condition,) = by_output[output]["conditions"]
        assert (condition["field"], condition["operator"], condition["value"]) == (
            "provided_capability_kinds",
            "CONTAINS",
            kind,
        )


def test_multi_kind_rules_cover_each_pair_of_known_kinds() -> None:
    pairs = [
        r
        for r in _spec()["inference_rules"]
        if r["outputs"][0]["field"] == "has_multi_kind_capability_surface"
    ]
    seen = {frozenset(c["value"] for c in rule["conditions"]) for rule in pairs}
    assert seen == {
        frozenset({"command", "http-route"}),
        frozenset({"command", "library-export"}),
        frozenset({"http-route", "library-export"}),
    }
    for rule in pairs:
        assert all(
            (c["field"], c["operator"]) == ("provided_capability_kinds", "CONTAINS")
            for c in rule["conditions"]
        )


def test_posture_rule_chains_the_two_computed_booleans() -> None:
    (rule,) = [
        r
        for r in _spec()["inference_rules"]
        if r["outputs"][0]["field"] == "is_dependency_integration_point"
    ]
    assert {(c["field"], c["operator"]) for c in rule["conditions"]} == {
        ("has_observed_dependents", "ISTRUE"),
        ("has_observed_dependencies", "ISTRUE"),
    }


@pytest.mark.parametrize(("output", "premise"), sorted(COMPUTED.items()))
def test_rule_fires_on_a_present_premise_and_abstains_otherwise(output: str, premise: str) -> None:
    rules = parse_rules(_spec()["inference_rules"], strict=True)
    if premise == "provided_capability_kinds":
        # Each kind output needs its own kind present; multi-kind needs a pair.
        kinds_by_output = {
            "provides_command_capability": ["command"],
            "provides_http_route_capability": ["http-route"],
            "provides_library_export_capability": ["library-export"],
            "has_multi_kind_capability_surface": ["command", "http-route"],
        }
        fired = infer({KEY: "repo:x/y", premise: kinds_by_output[output]}, rules).derived_fields
        assert fired.get(output) is True
    elif premise == "has_observed_dependents":
        fired = infer(
            {
                KEY: "repo:x/y",
                "repository_dependent_count": 1,
                "repository_dependency_count": 1,
            },
            rules,
        ).derived_fields
        assert fired.get(output) is True
    else:
        assert infer({KEY: "repo:x/y", premise: 3}, rules).derived_fields.get(output) is True
    # Absent: no derivation, never False. A zero a caller should never have
    # stated also derives nothing for the count rules.
    assert infer({KEY: "repo:x/y"}, rules).derived_fields == {}
    if premise.endswith("_count"):
        assert infer({KEY: "repo:x/y", premise: 0}, rules).derived_fields == {}


def test_cascade_posture_requires_both_sides() -> None:
    rules = parse_rules(_spec()["inference_rules"], strict=True)
    both = infer(
        {
            KEY: "repo:x/y",
            "repository_dependent_count": 2,
            "repository_dependency_count": 1,
        },
        rules,
    )
    assert both.derived_fields["is_dependency_integration_point"] is True
    assert both.derivation_chains["is_dependency_integration_point"] == [
        "repository-is-dependency-integration-point"
    ]
    one_side = infer({KEY: "repo:x/y", "repository_dependent_count": 2}, rules)
    assert "is_dependency_integration_point" not in one_side.derived_fields
    assert one_side.derived_fields == {"has_observed_dependents": True}


def test_producer_unlock_map_matches_the_cartridge_rules() -> None:
    """The receipt's missing-evidence ranking must describe these exact rules."""
    from tools import l9_ops_observation_requests as producer

    spec_rules = {r["rule_id"]: r for r in _spec()["inference_rules"]}
    assert set(producer.RULE_PREMISES) == set(spec_rules)
    assert set(producer.RULE_OUTPUTS) == set(spec_rules)
    for rule_id, rule in spec_rules.items():
        assert set(producer.RULE_PREMISES[rule_id]) == {c["field"] for c in rule["conditions"]}, (
            rule_id
        )
        assert producer.RULE_OUTPUTS[rule_id] == rule["outputs"][0]["field"], rule_id
    assert set(producer.COMPUTED_FIELDS) == set(COMPUTED)
    assert tuple(producer.COMPUTED_FIELDS) == tuple(COMPUTED)
    assert set(producer.OBSERVABLE_FIELDS) == set(OBSERVABLE)
    assert tuple(producer.TARGETS) == (*OBSERVABLE, *COMPUTED)


def test_cartridge_names_no_real_repository_or_revision() -> None:
    """No expected conclusion about a real repository can hide in the cartridge."""
    text = SPEC_PATH.read_text(encoding="utf-8")
    assert [name for name in REAL_REPOSITORY_NAMES if name in text.lower()] == []
    assert HEX_TOKEN.findall(text) == []


# ── Sync: consistent with CEG's pack; two observed values are eligible ───────


def test_vendored_ceg_pack_is_the_pinned_bytes() -> None:
    assert hashlib.sha256(CEG_PACK.read_bytes()).hexdigest() == CEG_PACK_SHA256
    mapping = MAPPING_PATH.read_text(encoding="utf-8")
    assert CEG_PACK_SHA256 in mapping and CEG_REVISION in mapping
    assert _ceg()["domain"]["version"] == CEG_PACK_VERSION
    assert f"`{CEG_PACK_VERSION}`" in mapping


def test_sync_declaration_is_compatible_with_the_ceg_pack() -> None:
    verdict = check_compatibility(_spec(), _ceg())
    assert verdict["defects"] == []
    assert (verdict["verdict"], verdict["endpoints_checked"]) == ("pass", 1)
    assert verdict["tenant_id"] == _ceg()["domain"]["id"] == DOMAIN_ID
    # CEG's lowering owns the other endpoints and the row's provenance properties.
    # (0.4.0 added the Strategic Plan endpoints: another writer's, not EIE's.)
    assert verdict["ceg_endpoints_not_produced"] == sorted(
        e["path"] for e in _ceg()["sync"]["endpoints"] if e["path"] != "/v1/sync/repositories"
    )
    assert {"/v1/sync/capabilities", "/v1/sync/depends-on", "/v1/sync/provides"} <= set(
        verdict["ceg_endpoints_not_produced"]
    )
    assert "/v1/sync/repositories" not in verdict["ceg_endpoints_not_produced"]
    assert verdict["ceg_properties_not_produced"] == {
        # `sync_version` (pack 0.10.0 stale guard) and `line_provenance`
        # (pack 0.11.0 row marker) are row metadata the sync sender stamps;
        # neither is a cartridge field.
        "/v1/sync/repositories": [
            "line_provenance",
            "observed_at",
            "publication_run_id",
            "record_ref",
            "source_class",
            "sync_version",
        ]
    }


def test_exactly_revision_and_packet_id_sync_in_full_mode() -> None:
    """Both sides declare the `F_provenance` companion of those two fields, and of no other."""
    spec = _spec()
    row = row_properties(spec, NODE)
    assert row is not None and tuple(row) == ROW
    assert tuple(name for name in row if full_mode(name, row)) == FULL_MODE
    props = _properties(spec)
    assert sorted(n for n in props if n.endswith("_provenance")) == sorted(COMPANIONS)
    ceg_repository = next(n for n in _ceg()["ontology"]["nodes"] if n["label"] == NODE)
    ceg_props = {p["name"]: p for p in ceg_repository["properties"]}
    for companion in COMPANIONS:
        ours, theirs = props[companion], ceg_props[companion]
        assert (ours["type"], ours["values"]) == (theirs["type"], theirs["values"])
        assert ours["values"] == ["observed", "enriched"]
        assert "evidence_classes" not in ours and "managed_by" not in ours
    # `syncobserved` is left at its default (true) so the observation may sync.
    assert not any("syncobserved" in p for p in props.values())
    # The aggregates and the computed fields are not row properties, on either side.
    not_sent = set(OBSERVABLE) - set(FULL_MODE) | set(COMPUTED)
    assert not_sent.isdisjoint(row) and not_sent.isdisjoint(ceg_props)
    assert all(props[name]["evidenceonly"] is True for name in not_sent)


def test_an_observed_only_row_selects_the_two_values_labelled_observed() -> None:
    row = row_properties(_spec(), NODE)
    assert row is not None
    observed = {
        KEY: "repo:x/y",
        "revision": "git:" + "0" * 40,
        "packet_id": "packet:" + "0" * 64,
        "provided_capability_count": 3,
        "provided_capability_kinds": ["command"],
        "repository_dependency_count": 1,
        "repository_dependent_count": 2,
    }
    selection = select(
        admitted={}, observed=observed, graph_origin=(), row_schema=row, id_property=KEY
    )
    assert selection.provenance == {"revision": "observed", "packet_id": "observed"}
    assert selection.values == {name: observed[name] for name in FULL_MODE}
    assert (selection.rejected, selection.states) == ((), {})
    assert label(selection.values, selection.provenance, row) == {
        "revision": observed["revision"],
        "revision_provenance": "observed",
        "packet_id": observed["packet_id"],
        "packet_id_provenance": "observed",
    }
    # Nothing observed for the two fields: nothing selected, never a default.
    empty = select(admitted={}, observed={KEY: "repo:x/y"}, graph_origin=(), row_schema=row)
    assert (empty.values, empty.provenance) == ({}, {})


# ── A test fixture, a successor, and nothing else touched ────────────────────


def test_cartridge_is_published_as_reviewed_with_the_operators_private_approval() -> None:
    """Served are these bytes and no others, and the public receipt names a record, not a person."""
    digest = hashlib.sha256(SPEC_PATH.read_bytes()).hexdigest()
    served = DomainYamlReader(REPO / "domains", require_published=True).load(DOMAIN_ID)
    assert served.source_sha256 == digest
    receipt = json.loads(
        (REPO / "domains" / DOMAIN_ID / "revisions" / digest / "receipt.json").read_text()
    )
    assert receipt["reviewed_by"] == "the operator"
    record = re.fullmatch(
        r"release-approval:[\w.-]+@([0-9a-f]{40}) sha256:([0-9a-f]{64})", receipt["approval_ref"]
    )
    assert record, receipt["approval_ref"]
    assert all(set(part) != {"0"} for part in record.groups()), "a rehearsal is not an approval"
    assert "REHEARSAL" not in receipt["approval_ref"]
    mentions = [
        str(path.relative_to(REPO))
        for path in sorted((REPO / "app").rglob("*.py"))
        if DOMAIN_ID in path.read_text(encoding="utf-8")
    ]
    assert mentions == [], f"shared code must not know the fixture cartridge: {mentions}"


def test_the_review_packet_names_the_exact_bytes_and_ceg_pack() -> None:
    """A reviewer approves a digest: it must be this file's, and it goes stale with any change."""
    packet = REVIEW_PACKET.read_text(encoding="utf-8")
    assert packet.count(hashlib.sha256(SPEC_PATH.read_bytes()).hexdigest()) == 2
    assert f"`{DOMAIN_ID}` {_spec()['version']}" in packet
    assert CEG_PACK_SHA256 in packet


def test_the_reviewed_bytes_publish_beside_plasticos_and_leave_it_unchanged(tmp_path: Path) -> None:
    """The existing publisher, in a throwaway copy of the store. The reviewer here is not a real one."""
    store = tmp_path / "domains"
    shutil.copytree(REPO / "domains", store, ignore=shutil.ignore_patterns(DOMAIN_ID))
    before = {p.relative_to(store): p.read_bytes() for p in store.rglob("*") if p.is_file()}
    digest = hashlib.sha256(SPEC_PATH.read_bytes()).hexdigest()
    publish_effective_spec(
        store,
        DOMAIN_ID,
        SPEC_PATH.read_bytes(),
        reviewed_input_sha256=digest,
        reviewed_by="Test Reviewer",
        approval_ref="test-only:approval",
    )
    reader = DomainYamlReader(store, require_published=True)
    assert reader.list_directory_domains() == [DOMAIN_ID, "plasticos"]
    assert reader.load(DOMAIN_ID).source_sha256 == digest
    assert {path: (store / path).read_bytes() for path in before} == before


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

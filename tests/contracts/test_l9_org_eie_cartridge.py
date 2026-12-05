"""`l9-org-eie` reference fixture cartridge contract (campaign eie-domain-neutral-dogfood, lane E1).

Claim (ACCEPTANCE A1): the L9 organization reference cartridge loads and validates
through the existing, unchanged `DomainYamlReader` and native spec validation, like
any published tenant. Beside that:

- C2: the cartridge holds no expected conclusion about any real repository pair.
  It names no repository, no commit SHA, and no rule constant a conclusion could
  hide in.
- C6: `MAPPING.md` accounts for every node, field and relation, either as a CEG
  `l9-org` term at the pinned CEG revision or as a proposed shared extension.
- Abstention: no rule may derive `dependency_status` except from qualified
  premises. The existing rule schema cannot state one (MAPPING.md "Open for
  E3"), so the real rule engine derives nothing from a fully populated entity.

Offline: no network, no provider, no `app/` import beyond the reader, the spec
validator and the rule engine.

L9_META:
  tier: 2
  domain: enrichment
  authority: docs/campaigns/eie-domain-neutral-dogfood-12-04-26 (ROADMAP E1, ACCEPTANCE A1, DECISIONS OD-2 C2 C6)
  pr_class: tier2_test
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.engines.domain_yaml_reader import DomainYamlReader, validate_native_spec
from app.engines.inference.rule_engine import infer
from app.engines.inference.rule_loader import parse_rules

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
CARTRIDGES = REPO / "tests/fixtures/cartridges"
DOMAIN_ID = "l9-org-eie"
ROOT = CARTRIDGES / DOMAIN_ID
SPEC_PATH = ROOT / "spec.yaml"
MAPPING_PATH = ROOT / "MAPPING.md"

NODE = "RepositoryDependency"
KEY = ("consumer_repository_id", "provider_repository_id", "consumer_revision", "provider_revision")
WITNESSES = ("declared_ref", "implemented_ref", "ci_witness_revision", "runtime_witness")
STATUS = "dependency_status"

# C6 pin: the CEG `l9-org` design pack this mapping is written against.
CEG_REVISION = "fe9d86de2e56c2f1c010a7a0795eb7e242a127a9"
CEG_PACK_SHA256 = "cf83c837fe2171b37f8f1b6712f60f9736f422e4f1e0e7e2d77b37eb48e4e482"
# Terms of that pack (nodes, edges, `Node.property`) that a `mapped` row may cite.
# Copied read-only from the pinned pack; there is no network at test time.
CEG_TERMS = frozenset(
    {
        *("Intervention", "Objective", "Repository", "Capability", "Contract"),
        *("Finding", "Decision"),
        *("PROVIDES", "DECLARES", "GOVERNED_BY", "DEPENDS_ON", "BLOCKS", "CONCERNS"),
        *("OWNED_BY", "RESOLVES", "DELIVERS", "REQUIRES_DECISION", "ADVANCES"),
        *("Repository.repository_id", "Repository.revision"),
        *("Repository.source_class", "Repository.record_ref"),
        *("Contract.contract_id", "Contract.contract_version"),
        *("Capability.capability_id", "Capability.readiness_state"),
        *("Finding.finding_state", "Decision.decided"),
    }
)

# C2: names of the real repositories this campaign reads. The cartridge must
# never name one: a cartridge naming a real pair is where an expected
# conclusion would hide.
REAL_REPOSITORY_NAMES = (
    "quantum-l9",
    "constellation.gate",
    "cognitive.engine.graphs",
    "enrichment.inference.engine",
    "l9-constellation-topology",
    "l9-meta-injector",
)
# Any run of 7+ hex digits that holds a digit is a commit SHA or a digest.
HEX_TOKEN = re.compile(r"\b(?=[0-9a-f]*\d)[0-9a-f]{7,64}\b", re.IGNORECASE)


def _spec() -> dict[str, Any]:
    loaded = yaml.safe_load(SPEC_PATH.read_bytes())
    assert isinstance(loaded, dict)
    return loaded


def _node(spec: dict[str, Any]) -> dict[str, Any]:
    nodes = spec["ontology"]["nodes"]
    assert [n["label"] for n in nodes] == [NODE]
    return nodes[0]


def _properties(spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {p["name"]: p for p in _node(spec)["properties"]}


# ── A1: loads and validates through the existing reader ──────────────────────


def test_cartridge_is_a_valid_native_spec() -> None:
    """The fixture passes the same native validation a published tenant does."""
    spec = _spec()
    assert validate_native_spec(spec, DOMAIN_ID) == spec


def test_cartridge_loads_through_the_existing_reader() -> None:
    config = DomainYamlReader(CARTRIDGES).load(DOMAIN_ID)
    assert config.domain_id == DOMAIN_ID
    assert config.version == "0.1.0"
    assert list(config.node_schemas) == [NODE]
    schema = config.node_schemas[NODE]
    assert list(schema.properties) == [*KEY, *WITNESSES, STATUS]
    assert schema.required_fields == list(KEY)
    assert DOMAIN_ID in DomainYamlReader(CARTRIDGES).list_directory_domains()


def test_identity_is_the_four_part_key() -> None:
    """Keyed by (consumer, provider, consumer revision, provider revision), no surrogate id."""
    spec = _spec()
    (entity,) = spec["semantic_registry"]["canonical_entities"]
    assert entity["entity_type"] == NODE
    assert entity["resolution_strategy"] == "exact"
    assert tuple(entity["key_fields"]) == KEY
    assert not any(name.endswith("_id") and name not in KEY for name in _properties(spec))


def test_status_vocabulary_abstains_to_unknown_never_absent() -> None:
    """A7: missing evidence is `unknown`; `absent` is not a value the cartridge can hold."""
    status = _properties(_spec())[STATUS]
    assert status["type"] == "enum"
    assert "unknown" in status["values"]
    assert {"stale", "conflicting"} <= set(status["values"])  # C3: distinct statuses
    assert "absent" not in status["values"]
    assert not status.get("required", False)


def test_witness_fields_are_optional_source_stated_strings() -> None:
    """Each witness may be missing; none is required, so its absence cannot be filled in."""
    props = _properties(_spec())
    for name in WITNESSES:
        assert props[name]["type"] == "string"
        assert not props[name].get("required", False)


# ── Abstention: no rule derives a status from an unqualified premise ─────────


def test_no_rule_derives_status_from_an_unqualified_premise() -> None:
    """The existing schema cannot state a qualified premise, so no rule derives status.

    A condition compares one body field with a literal. It can name neither an
    observation's source_kind/source_ref nor another field (MAPPING.md "Open for
    E3"). Any status rule written today would rest on presence alone or on a
    literal revision. This test fails if one is added before E3 settles that.
    """
    rules = _spec()["inference_rules"]
    assert [r for r in rules if any(o["field"] == STATUS for o in r["outputs"])] == []


def test_real_rule_engine_abstains_on_a_fully_populated_entity() -> None:
    """Every witness present and in agreement: still no derived status, no fired rule."""
    revision = "a" * 40
    entity = {
        "consumer_repository_id": "consumer",
        "provider_repository_id": "provider",
        "consumer_revision": "b" * 40,
        "provider_revision": revision,
        "declared_ref": revision,
        "implemented_ref": revision,
        "ci_witness_revision": revision,
        "runtime_witness": revision,
    }
    result = infer(entity, parse_rules(_spec()["inference_rules"], strict=True))
    assert STATUS not in result.derived_fields
    assert result.derived_fields == {}


# ── C2: no repository-specific expected conclusion ───────────────────────────


def test_cartridge_names_no_real_repository_or_revision() -> None:
    """Grep test: no real repository name and no SHA or digest anywhere in the spec."""
    text = SPEC_PATH.read_text(encoding="utf-8")
    lowered = text.lower()
    named = [name for name in REAL_REPOSITORY_NAMES if name in lowered]
    assert named == [], f"cartridge names a real repository: {named}"
    assert HEX_TOKEN.findall(text) == [], "cartridge carries a commit SHA or digest"


def test_no_rule_carries_a_literal_a_conclusion_could_hide_in() -> None:
    """A condition or output value naming a revision or repository would be a conclusion."""
    for rule in _spec()["inference_rules"]:
        literals = [c.get("value") for c in rule["conditions"]]
        literals += [o["value_expr"] for o in rule["outputs"]]
        for literal in literals:
            text = str(literal).lower()
            assert not HEX_TOKEN.search(text), (rule["rule_id"], literal)
            assert not any(name in text for name in REAL_REPOSITORY_NAMES), (
                rule["rule_id"],
                literal,
            )


# ── Test-only, and distinct from the other cartridges ────────────────────────


def test_cartridge_is_test_only() -> None:
    """Not a tenant: absent from `domains/`, and unknown to shared code."""
    assert not (REPO / "domains" / DOMAIN_ID).exists()
    assert "sync" not in _spec()
    mentions = [
        str(path.relative_to(REPO))
        for path in sorted((REPO / "app").rglob("*.py"))
        if DOMAIN_ID in path.read_text(encoding="utf-8")
    ]
    assert mentions == [], f"shared code must not know the test cartridge: {mentions}"


@pytest.mark.parametrize(
    "other",
    [REPO / "domains/plasticos/spec.yaml", CARTRIDGES / "freight-carriers/spec.yaml"],
    ids=["plasticos", "freight-carriers"],
)
def test_shares_no_node_or_field_with_other_cartridges(other: Path) -> None:
    """Passing proves nothing by overlap with a commercial cartridge."""
    theirs = yaml.safe_load(other.read_bytes())
    labels = {n["label"] for n in theirs["ontology"]["nodes"]}
    fields = {p["name"] for n in theirs["ontology"]["nodes"] for p in n["properties"]}
    assert NODE not in labels
    assert set(_properties(_spec())).isdisjoint(fields)


# ── C6: one shared meaning with CEG `l9-org` ─────────────────────────────────

MAPPED = "mapped"
PROPOSED = "proposed shared extension"


def _mapping_rows() -> dict[str, tuple[str, str]]:
    """First-column term → (status, CEG term cell), for every table row of MAPPING.md."""
    rows: dict[str, tuple[str, str]] = {}
    for line in MAPPING_PATH.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not line.startswith("|") or len(cells) < 3 or set(cells[0]) <= {"-", " "}:
            continue
        rows[cells[0]] = (cells[1], cells[2])
    return rows


def _row_for(term: str, rows: dict[str, tuple[str, str]]) -> tuple[str, str]:
    matches = [v for k, v in rows.items() if re.search(rf"`{re.escape(term)}`", k)]
    assert len(matches) == 1, f"{term!r}: expected one MAPPING.md row, found {len(matches)}"
    return matches[0]


def test_mapping_pins_the_ceg_pack() -> None:
    text = MAPPING_PATH.read_text(encoding="utf-8")
    assert CEG_REVISION in text
    assert CEG_PACK_SHA256 in text
    assert "tests/fixtures/design_packs/l9-org/spec.yaml" in text


def test_mapping_accounts_for_every_node_field_and_relation() -> None:
    """Each term is mapped to a pinned CEG term, or listed as a proposed shared extension."""
    rows = _mapping_rows()
    spec = _spec()
    terms = [NODE, *_properties(spec)]
    # The relation (consumer → provider) and the composite identity key.
    relation = [k for k in rows if "consumer → provider" in k]
    identity = [k for k in rows if "composite key" in k]
    assert len(relation) == 1 and len(identity) == 1
    statuses = {term: _row_for(term, rows) for term in terms}
    statuses["relation"] = rows[relation[0]]
    statuses["identity"] = rows[identity[0]]
    for term, (status, ceg) in statuses.items():
        assert status in {MAPPED, PROPOSED}, (term, status)
        if status == MAPPED:
            cited = set(re.findall(r"`([^`]+)`", ceg))
            assert len(cited) == 1 and cited <= CEG_TERMS, (term, ceg)


def test_inferred_status_is_never_mapped_onto_an_existing_ceg_state() -> None:
    """`dependency_status` is new meaning: proposing it, not aliasing a CEG state field."""
    assert _row_for(STATUS, _mapping_rows())[0] == PROPOSED


def test_mapping_records_the_open_e3_gaps() -> None:
    """The schema gaps are recorded for E3, not worked around (C4; OD-4 deferred)."""
    text = MAPPING_PATH.read_text(encoding="utf-8")
    assert "## Open for E3" in text
    open_for_e3 = text.split("## Open for E3", 1)[1]
    for gap in ("rule premise", "field-to-field", "absence", "Lineage"):
        assert gap in open_for_e3, gap

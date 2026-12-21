"""Native EIE spec checks; graph matching/ranking remains CEG-owned.

L9_META:
  tier: 3
  domain: enrichment
  authority: native-domain-supply-chain-g27r-v3
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from copy import deepcopy
from pathlib import PurePosixPath
from typing import Any

from app.engines.inference.rule_loader import RuleDefinition, bound_node
from app.engines.sourcemap import (
    CONVERTERS,
    LINE_KEY_FIELDS,
    ON_EMPTY,
    SOURCEMAP_KEYS,
    childsync_fields,
)
from app.engines.spec_types import (
    TypeDeclarationError,
    describe,
    is_container,
    is_scalar_or_scalar_list,
    shape,
    validate_declaration,
)

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SEMVER = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
_EDGE_DIRECTIONS = {"parenttochild", "childtoparent"}
# A sync endpoint that declares any of these writes a relationship, not a node.
RELATIONSHIP_KEYS = ("targetedge", "fromnode", "tonode", "observedfrom")
_RELATIONSHIP_ENDPOINT_KEYS = {"path", "method", "batchstrategy", *RELATIONSHIP_KEYS}


def _mapping(value: object, context: str) -> dict[str, Any]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise ValueError(f"{context} must be a string-keyed mapping")
    return value


def _list(value: object, context: str, *, nonempty: bool = False) -> list[Any]:
    if not isinstance(value, list) or (nonempty and not value):
        raise ValueError(f"{context} must be a {'nonempty ' if nonempty else ''}list")
    return value


def _text(value: object, context: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{context} must be a nonempty string")
    return value


def _identifier(value: object, context: str) -> str:
    text = _text(value, context)
    if not _IDENTIFIER.fullmatch(text):
        raise ValueError(f"{context} must be an identifier")
    return text


def _unique(value: str, seen: set[str], context: str) -> None:
    if value in seen:
        raise ValueError(f"Duplicate {context}: {value}")
    seen.add(value)


def _probability(value: object, context: str) -> None:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or not 0 <= value <= 1
    ):
        raise ValueError(f"{context} must be a finite number in [0, 1]")


def _integer(value: object, context: str, minimum: int, maximum: int | None = None) -> None:
    if type(value) is not int or value < minimum or (maximum is not None and value > maximum):
        raise ValueError(
            f"{context} must be an integer >= {minimum}"
            + (f" and <= {maximum}" if maximum is not None else "")
        )


def _field_refs(value: object, fields: set[str], context: str, *, nonempty: bool = False) -> None:
    seen: set[str] = set()
    for name in _list(value, context, nonempty=nonempty):
        name = _identifier(name, context)
        if name not in fields:
            raise ValueError(f"{context} references undeclared field {name}")
        _unique(name, seen, context)


def _reject_ceg(spec: dict[str, Any]) -> None:
    for key in (
        "gates",
        "ranking",
        "matchentities",
        "match_entities",
        "matching",
        "ranking_rules",
        "scoring_dimensions",
    ):
        if spec.get(key):
            raise ValueError(f"{key} is CEG-owned and cannot be authored by EIE")
    if "gates" in spec and spec["gates"] != []:
        raise ValueError("EIE gates placeholder must be []")
    if "scoring" in spec:
        scoring = _mapping(spec["scoring"], "scoring")
        if any(key != "dimensions" for key in scoring) or scoring.get("dimensions", []) != []:
            raise ValueError("EIE scoring may only contain empty dimensions")


def _properties(value: object, context: str) -> dict[str, dict[str, Any]]:
    """Declared properties by name; every type follows the shared typed syntax."""
    declared: dict[str, dict[str, Any]] = {}
    for entry in _list(value, context, nonempty=True):
        prop = _mapping(entry, context)
        name = _identifier(prop.get("name"), f"{context}.name")
        _unique(name, set(declared), context)
        try:
            validate_declaration(prop, f"{context}.{name}")
        except TypeDeclarationError as exc:
            raise ValueError(str(exc)) from exc
        if "evidenceonly" in prop and type(prop["evidenceonly"]) is not bool:
            raise ValueError(f"{context}.{name}.evidenceonly must be boolean")
        # sync_field_set opt-out of the observed fallback (D1): a non-boolean is
        # refused at publication rather than left to the runtime fail-closed read.
        if "syncobserved" in prop and type(prop["syncobserved"]) is not bool:
            raise ValueError(f"{context}.{name}.syncobserved must be boolean")
        # Graph-only marker (M-L10-GO D10-3): enriched and synced to CEG, never
        # a CRM-mapped field. Read through spec_types.graph_only_properties.
        if "graphonly" in prop and type(prop["graphonly"]) is not bool:
            raise ValueError(f"{context}.{name}.graphonly must be boolean")
        if "evidence_classes" in prop:
            _evidence_classes(prop["evidence_classes"], f"{context}.{name}")
        declared[name] = prop
    return declared


def _evidence_classes(classes: object, context: str) -> None:
    """Observation admissibility (L9_OBSERVATION_PREMISES_ENABLED): the source kinds
    that may evidence a property. Opaque names; none are named here, and the
    runtime reads them only with the flag on."""
    if (
        not isinstance(classes, list)
        or not classes
        or any(not isinstance(c, str) or not c.strip() for c in classes)
        or len(set(classes)) != len(classes)
    ):
        raise ValueError(f"{context}.evidence_classes must be a nonempty list of distinct names")


def _hints(value: object, fields: set[str]) -> None:
    hints = _mapping(value, "enrichment_hints")
    if not hints:
        return
    supported = {
        "objective_template",
        "priority_fields",
        "kb_context",
        "min_confidence",
        "refresh_interval_days",
        "max_variations_discovery",
        "max_variations_targeted",
    }
    if hints.keys() - supported:
        raise ValueError("Unsupported enrichment_hints keys")
    _text(hints.get("objective_template"), "enrichment_hints.objective_template")
    if "priority_fields" in hints:
        _field_refs(hints["priority_fields"], fields, "priority_fields")
    if "kb_context" in hints and hints["kb_context"] is not None:
        _text(hints["kb_context"], "kb_context")
    if "min_confidence" in hints:
        _probability(hints["min_confidence"], "min_confidence")
    for key in ("refresh_interval_days", "max_variations_discovery", "max_variations_targeted"):
        if key in hints:
            _integer(hints[key], key, 1)


def _rules(
    value: object,
    nodes: dict[str, set[str]],
    tenant_id: str,
    declarations: dict[str, dict[str, dict[str, Any]]] | None = None,
) -> None:
    """Each rule belongs to one declared node and references only that node's fields.

    A rule names its node with `node`; in a single-node spec it may omit it.
    An unnamed rule in a multi-node spec, or an undeclared node, refuses the spec.
    """
    seen: set[str] = set()
    for entry in _list(value, "inference_rules"):
        rule = _mapping(entry, "inference rule")
        _reject_ceg(rule)
        rule_id = _text(rule.get("rule_id"), "rule_id")
        _unique(rule_id, seen, "rule_id")
        node = rule.get("node")
        if node is not None:
            node = _identifier(node, "rule node")
        label = bound_node(rule_id, node, list(nodes))
        fields = nodes[label]
        _text(rule.get("rule_or_model_version"), "rule_or_model_version")
        _probability(rule.get("confidence"), "rule confidence")
        _integer(rule.get("priority", 10), "rule priority", 0, 100)
        if rule.get("domain") is not None and rule["domain"] != tenant_id:
            raise ValueError("Rule domain must match the tenant")
        _rule_members(rule, fields, (declarations or {}).get(label, {}))
        # Reuse the inference owner's operator/output semantics, without replacing
        # reviewed dictionaries with coerced/defaulted model output.
        RuleDefinition.model_validate(rule)


def _rule_members(
    rule: dict[str, Any], fields: set[str], declared: dict[str, dict[str, Any]]
) -> None:
    """Every condition and output names a field of the rule's node."""
    for key in ("conditions", "outputs"):
        for member in _list(rule.get(key), key, nonempty=True):
            member = _mapping(member, key)
            field = _identifier(member.get("field"), f"{key}.field")
            if field not in fields:
                raise ValueError(f"{key} references undeclared field {field}")
            if key == "conditions" and "value_from" in member:
                _field_reference(member, field, declared)


def _field_reference(
    condition: dict[str, Any], field: str, declared: dict[str, dict[str, Any]]
) -> None:
    """A `value_from` operand (proposed; L9_RULE_FIELD_REFERENCES_ENABLED).

    It names another declared field of the same node, so the reference is never
    ambiguous across entities. Both operands are scalars of the same typed shape
    and the same declared unit, so a comparison never crosses types or scales.
    Operator support is the rule model's (`RuleCondition`).
    """
    reference = _identifier(condition["value_from"], "conditions.value_from")
    context = f"conditions.{field}.value_from"
    if reference == field:
        raise ValueError(f"{context} must name another field")
    if reference not in declared:
        raise ValueError(f"{context} references undeclared field {reference}")
    left, right = declared[field], declared[reference]
    if is_container(left) or is_container(right) or "list" in {left["type"], right["type"]}:
        raise ValueError(f"{context}: only scalar fields can be compared")
    if {**shape(left), "required": False} != {**shape(right), "required": False}:
        raise ValueError(f"{context}: {field} and {reference} are not the same type")
    if left.get("unit") != right.get("unit"):
        raise ValueError(f"{context}: {field} and {reference} do not share a unit")


def _resolution(value: object, nodes: dict[str, set[str]]) -> None:
    registry = _mapping(value, "semantic_registry")
    if "enabled" in registry and type(registry["enabled"]) is not bool:
        raise ValueError("semantic_registry.enabled must be boolean")
    seen: set[str] = set()
    for entry in _list(registry.get("canonical_entities", []), "canonical_entities"):
        entity = _mapping(entry, "canonical entity")
        label = _identifier(entity.get("entity_type"), "entity_type")
        _unique(label, seen, "canonical entity")
        if label not in nodes:
            raise ValueError(f"Undeclared canonical entity {label}")
        if not isinstance(entity.get("resolution_strategy"), str) or entity[
            "resolution_strategy"
        ] not in {"exact", "fuzzy", "semantic", "hybrid"}:
            raise ValueError("Unsupported resolution_strategy")
        _probability(entity.get("resolution_threshold"), "resolution_threshold")
        _field_refs(entity.get("key_fields"), nodes[label], "key_fields", nonempty=True)


def _subjects(value: object, nodes: dict[str, set[str]]) -> None:
    """Subject vocabulary: opaque type and role names bound to declared nodes.

    A type's `ceg_owned` names must not be declared by its node: declaring one
    would make a CEG-written property an EIE target. `fields` is the concern's
    grouping and is checked for form only. Node properties are rewritten by the
    schema-proposal workflow, which does not maintain this list, so membership
    is pinned for the checked-in cartridge by its own contract test
    (tests/contracts/test_plasticos_subject_profiles.py), not here.
    """
    subjects = _mapping(value, "subjects")
    if subjects.keys() - {"roles", "types"}:
        raise ValueError("Unsupported subjects keys")
    roles: set[str] = set()
    for role in _list(subjects.get("roles", []), "subjects.roles"):
        _unique(_identifier(role, "subjects.roles"), roles, "subject role")
    names: set[str] = set()
    for entry in _list(subjects.get("types"), "subjects.types", nonempty=True):
        subject = _mapping(entry, "subject type")
        if subject.keys() - {"name", "node", "fields", "ceg_owned"}:
            raise ValueError("Unsupported subject type keys")
        name = _identifier(subject.get("name"), "subject type name")
        _unique(name, names, "subject type")
        node = subject.get("node")
        if not isinstance(node, str) or node not in nodes:
            raise ValueError(f"Subject type {name} is bound to undeclared node {node}")
        grouped: set[str] = set()
        for member in _list(subject.get("fields", []), f"subjects.{name}.fields"):
            _unique(_identifier(member, f"subjects.{name}.fields"), grouped, "subject field")
        for owned in _list(subject.get("ceg_owned", []), f"subjects.{name}.ceg_owned"):
            if _identifier(owned, f"subjects.{name}.ceg_owned") in nodes[node]:
                raise ValueError(f"subjects.{name}.ceg_owned {owned} is declared by {node}")


def _sync_children(endpoint: dict[str, Any], path: str) -> None:
    """CEG's childsync / taxonomyedges declaration shapes (SyncEndpointSpec)."""
    for entry in _list(endpoint.get("childsync", []), f"{path}.childsync"):
        child = _mapping(entry, f"{path}.childsync")
        for key in ("field", "targetnode", "targetid", "edgetype"):
            _identifier(child.get(key), f"{path}.childsync.{key}")
        if child.get("edgedirection") not in _EDGE_DIRECTIONS:
            raise ValueError(f"{path}.childsync.edgedirection must be one of {_EDGE_DIRECTIONS}")
    for entry in _list(endpoint.get("taxonomyedges", []), f"{path}.taxonomyedges"):
        edge = _mapping(entry, f"{path}.taxonomyedges")
        for key in ("field", "edgetype", "targetlabel", "targetid"):
            _identifier(edge.get(key), f"{path}.taxonomyedges.{key}")


def _sync_row_contract(
    endpoint: dict[str, Any], path: str, declared: dict[str, dict[str, Any]]
) -> None:
    """The target node's row-scoped declarations must be a sendable row contract.

    The same rules CEG applies to its own declaration: the id property is a
    declared scalar; a map or list<map> is a wire-only shape, valid only as the
    field of one of this endpoint's childsync entries, whose items carry the
    child's ``targetid``; a taxonomy-edge field is a scalar or a list of scalars.
    """
    row = {n: p for n, p in declared.items() if p.get("evidenceonly") is not True}
    children = {c["field"]: c for c in endpoint.get("childsync", [])}
    _check_row_id(row, endpoint["idproperty"], path)
    _check_wire_shapes(row, children, path)
    for name, child in children.items():
        _check_childsync_field(row.get(name), name, child["targetid"], path)
        _check_sourcemap(row[name], name, child, path)
    for edge in endpoint.get("taxonomyedges", []):
        _check_taxonomy_field(row.get(edge["field"]), edge["field"], path)


def _check_row_id(row: dict[str, dict[str, Any]], identifier: str, path: str) -> None:
    decl = row.get(identifier)
    if decl is None or decl.get("type") in {"list", "map"}:
        raise ValueError(f"{path}: idproperty {identifier} must be a declared scalar row property")


def _check_wire_shapes(row: dict[str, dict[str, Any]], children: dict[str, Any], path: str) -> None:
    for name, prop in row.items():
        if is_container(prop) and name not in children:
            raise ValueError(
                f"{path}: {name} is declared {describe(prop)}; a map shape is valid "
                "only as the field of a childsync entry"
            )


def _check_childsync_field(
    container: dict[str, Any] | None, name: str, targetid: str, path: str
) -> None:
    if container is None or not is_container(container):
        raise ValueError(f"{path}: childsync field {name} must be a declared map or list<map>")
    element = container["items"] if container["type"] == "list" else container
    if targetid not in {p["name"] for p in element["properties"]}:
        raise ValueError(f"{path}: childsync field {name} items must declare {targetid}")


def _check_sourcemap(
    container: dict[str, Any], name: str, child: dict[str, Any], path: str
) -> None:
    """A childsync field's declared line shaping (``items.sourcemap``, lane N15)."""
    if "sourcemap" in container:
        raise ValueError(f"{path}: {name}.sourcemap belongs on the items of a list<map> field")
    element = container["items"] if container["type"] == "list" else container
    if any(_carries_sourcemap(prop) for prop in element["properties"]):
        raise ValueError(f"{path}: {name} declares a sourcemap below its items")
    if "sourcemap" not in element:
        return
    context = f"{path}: {name}.items.sourcemap"
    sourcemap = _mapping(element["sourcemap"], context)
    if sourcemap.keys() - SOURCEMAP_KEYS:
        raise ValueError(f"{context}: unsupported keys {sorted(sourcemap.keys() - SOURCEMAP_KEYS)}")
    detect: set[str] = set()
    for key in _list(sourcemap.get("detect"), f"{context}.detect", nonempty=True):
        _unique(_identifier(key, f"{context}.detect"), detect, "sourcemap detect key")
    if sourcemap.get("on_empty", "keep") not in ON_EMPTY:
        raise ValueError(f"{context}.on_empty must be one of {sorted(ON_EMPTY)}")
    keys = _sourcemap_keys(sourcemap, {p["name"] for p in element["properties"]}, context)
    _check_identity_keys(keys, child, context)


def _sourcemap_keys(sourcemap: dict[str, Any], declared: set[str], context: str) -> dict[str, Any]:
    keys = _mapping(sourcemap.get("keys"), f"{context}.keys")
    if not keys:
        raise ValueError(f"{context}.keys must not be empty")
    for key, raw in keys.items():
        _identifier(key, f"{context}.keys")
        if key not in declared:
            raise ValueError(f"{context}.keys.{key} is not a declared item property")
        _check_line_key(_mapping(raw, f"{context}.keys.{key}"), f"{context}.keys.{key}")
    return keys


def _check_identity_keys(keys: dict[str, Any], child: dict[str, Any], context: str) -> None:
    """The childsync targetid and edgeidentity must be mapped and required."""
    identities = {child["targetid"]}
    if isinstance(child.get("edgeidentity"), str):
        identities.add(child["edgeidentity"])
    for identity in sorted(identities):
        if identity not in keys or keys[identity].get("optional") is True:
            raise ValueError(f"{context}: identity key {identity} must be mapped and required")


def _check_line_key(rule: dict[str, Any], context: str) -> None:
    if rule.keys() - LINE_KEY_FIELDS:
        raise ValueError(f"{context}: unsupported keys {sorted(rule.keys() - LINE_KEY_FIELDS)}")
    for source in _list(rule.get("from"), f"{context}.from", nonempty=True):
        text = _text(source, f"{context}.from")
        for part in text.split("."):
            _identifier(part, f"{context}.from")
    if "as" in rule and rule["as"] not in CONVERTERS:
        raise ValueError(f"{context}.as must be one of {sorted(CONVERTERS)}")
    if "optional" in rule and type(rule["optional"]) is not bool:
        raise ValueError(f"{context}.optional must be boolean")


def _sourcemap_placements(declarations: dict[str, dict[str, dict[str, Any]]], sync: object) -> None:
    """A sourcemap is valid only on the items of a synced childsync field."""
    allowed = childsync_fields({"sync": sync})
    for label, props in declarations.items():
        for name, prop in props.items():
            if _carries_sourcemap(prop) and (label, name) not in allowed:
                raise ValueError(
                    f"{label}.{name}: a sourcemap is valid only on a childsync field's items"
                )


def _carries_sourcemap(decl: object) -> bool:
    if not isinstance(decl, dict):
        return False
    if "sourcemap" in decl:
        return True
    nested = [decl.get("items")] + list(decl.get("properties") or [])
    return any(_carries_sourcemap(item) for item in nested)


def _check_taxonomy_field(decl: dict[str, Any] | None, name: str, path: str) -> None:
    if decl is None or not is_scalar_or_scalar_list(decl):
        raise ValueError(f"{path}: taxonomy field {name} must be a declared scalar or list<scalar>")


def is_relationship_endpoint(endpoint: Mapping[str, Any]) -> bool:
    """Whether a ``sync.endpoints[]`` entry declares a relationship rather than a node."""
    return any(key in endpoint for key in RELATIONSHIP_KEYS)


def _relationship_endpoint(endpoint: dict[str, Any], path: str) -> None:
    """The structure of a relationship endpoint; ``_sync_mapping`` owns what it declares."""
    for key in ("targetedge", "fromnode", "tonode"):
        _identifier(endpoint.get(key), f"{path}: sync.{key}")
    if endpoint.get("batchstrategy") != "UNWINDMERGE":
        raise ValueError(f"{path}: a relationship endpoint declares batchstrategy UNWINDMERGE")
    # A node key here would make the entry both a node and a relationship write.
    unknown = sorted(endpoint.keys() - _RELATIONSHIP_ENDPOINT_KEYS)
    if unknown:
        raise ValueError(f"{path}: not a relationship endpoint key: {', '.join(unknown)}")


def _sync_mapping(spec: dict[str, Any]) -> None:
    """Refuse a relationship mapping the observed-association resolver would refuse.

    ``observed_association_contract`` owns the grammar and the all-or-nothing
    rules, which are CEG's; nothing is parsed a second time here.
    """
    if not any(
        is_relationship_endpoint(endpoint) or "refnamespace" in endpoint
        for endpoint in spec["sync"]["endpoints"]
    ):
        return
    # Imported here: that module imports packet_router, whose spec reader imports this one.
    from app.engines.observed_association_contract import mapping_declaration_defect

    defect = mapping_declaration_defect(spec)
    if defect is not None:
        raise ValueError(f"sync relationship mapping: {defect}")


def _sync(value: object, nodes: dict[str, dict[str, dict[str, Any]]]) -> None:
    sync = _mapping(value, "sync")
    seen: set[str] = set()
    for entry in _list(sync.get("endpoints"), "sync.endpoints", nonempty=True):
        endpoint = _mapping(entry, "sync endpoint")
        path = _text(endpoint.get("path"), "sync.path")
        if not re.fullmatch(r"/v1/sync/[A-Za-z0-9_-]+", path):
            raise ValueError("sync.path must be a local /v1/sync/<endpoint> path")
        _unique(path, seen, "sync endpoint path")
        if "batchstrategy" in endpoint and endpoint["batchstrategy"] != "UNWINDMERGE":
            raise ValueError("Unsupported sync.batchstrategy")
        if "method" in endpoint and endpoint["method"] not in {"POST", "PATCH"}:
            raise ValueError("Unsupported sync.method")
        if is_relationship_endpoint(endpoint):
            _relationship_endpoint(endpoint, path)
            continue
        target = _identifier(endpoint.get("targetnode"), "sync.targetnode")
        _identifier(endpoint.get("idproperty"), "sync.idproperty")
        _sync_children(endpoint, path)
        # CEG owns target/id vocabulary. A target this ontology declares carries
        # the row contract EIE projects every row onto (packet_router); one it
        # does not declare has no row EIE can build, and the compatibility
        # contract (eie-ceg-sync/v2) reports it.
        if target in nodes:
            _sync_row_contract(endpoint, path, nodes[target])


def validate_spec(raw: object, tenant_id: str) -> dict[str, Any]:
    """Validate EIE-owned native structure, preserving all reviewed values."""
    spec = _mapping(raw, "native spec")
    if spec.get("name") != tenant_id:
        raise ValueError("Native spec name must match its tenant id")
    version = _text(spec.get("version"), "version")
    if not _SEMVER.fullmatch(version):
        raise ValueError("Native spec version must be a semantic-version string")
    prerelease = version.split("+", 1)[0].partition("-")[2]
    if any(
        part.isdigit() and len(part) > 1 and part.startswith("0") for part in prerelease.split(".")
    ):
        raise ValueError("Numeric version prerelease identifiers must not have leading zeroes")
    if "domain" in spec or "domain_identity" in spec:
        raise ValueError("Native identity is top-level name/version, not legacy identity blocks")
    _reject_ceg(spec)
    ontology = _mapping(spec.get("ontology"), "ontology")
    declarations: dict[str, dict[str, dict[str, Any]]] = {}
    nodes: dict[str, set[str]] = {}
    for entry in _list(ontology.get("nodes"), "ontology.nodes", nonempty=True):
        node = _mapping(entry, "ontology node")
        label = _identifier(node.get("label"), "node.label")
        if label in nodes:
            raise ValueError(f"Duplicate node label: {label}")
        _reject_ceg(node)
        declarations[label] = _properties(node.get("properties"), f"{label}.properties")
        nodes[label] = set(declarations[label])
        if "enrichment_hints" in node:
            _hints(node["enrichment_hints"], nodes[label])
    if "queryschema" in spec:
        query = _mapping(spec["queryschema"], "queryschema")
        _properties(query.get("fields"), "queryschema.fields")
    if "inference_rules" in spec:
        _rules(spec["inference_rules"], nodes, tenant_id, declarations)
    if "inference_rules_path" in spec:
        path = _text(spec["inference_rules_path"], "inference_rules_path")
        if (
            not re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*", path)
            or any(part in {".", ".."} for part in path.split("/"))
            or PurePosixPath(path).suffix not in {".yaml", ".yml"}
        ):
            raise ValueError("inference_rules_path must be a bounded relative YAML path")
        if spec.get("inference_rules"):
            raise ValueError("Declare inline inference_rules or a reference, not both")
    if "semantic_registry" in spec:
        _resolution(spec["semantic_registry"], nodes)
    if "subjects" in spec:
        _subjects(spec["subjects"], nodes)
    if "sync" in spec:
        _sync(spec["sync"], declarations)
        _sync_mapping(spec)
    _sourcemap_placements(declarations, spec.get("sync"))
    return deepcopy(spec)

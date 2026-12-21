"""The EIE cartridge contract: a static JSON Schema and a validator entry point.

Lane 4 of SUCCESSOR-ACQUISITION-COMPILATION.md (sections 8 and 9). The
Semantic Compiler pins EIE's native cartridge contract by the schema file this
module writes; nothing here changes how EIE validates a cartridge.

* ``schema --write`` builds the schema deterministically from the existing
  contract (``app/engines/domain_spec_schema.py:validate_spec`` and the loader
  contract in ``app/engines/domain_yaml_reader.py``), reading the vocabulary
  from its owners (``spec_types``, ``sourcemap``, ``TENANT_ID_PATTERN``,
  ``RuleDefinition``). It writes the schema, its index entry and its document.
  ``schema --check`` regenerates in memory and fails on any difference.
* ``validate <spec.yaml>`` loads one cartridge the way the domain reader does
  (``parse_native_yaml``, then ``validate_native_spec``) and prints one JSON
  object: ``{"ok", "file", "tenant", "errors": [{"path", "code", "message"}]}``.
  It calls the existing validator; it is not a second one.

The schema is the structural part of the contract. Rules JSON Schema cannot
state (cross-references, uniqueness, name == tenant, ...) are listed in
``VALIDATOR_ONLY`` and in the generated document; ``validate_spec`` alone
enforces them, and none is dropped.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.engines.domain_spec_schema import _SEMVER, RELATIONSHIP_KEYS  # noqa: E402
from app.engines.domain_yaml_reader import (  # noqa: E402
    TENANT_ID_PATTERN,
    TENANT_ID_RESERVED_PREFIX,
    is_legal_tenant_id,
    validate_native_spec,
)
from app.engines.inference.rule_loader import RuleDefinition  # noqa: E402
from app.engines.native_yaml import NativeYamlError, parse_native_yaml  # noqa: E402
from app.engines.observed_association_contract import (  # noqa: E402
    _ENTRY_KEYS,
    PROVIDER_ASSOCIATION_CATEGORY,
    PROVIDER_OBJECT_TYPE,
    PROVIDER_TOKEN,
    REF_NAMESPACE,
)
from app.engines.sourcemap import (  # noqa: E402
    CONVERTERS,
    LINE_KEY_FIELDS,
    ON_EMPTY,
    SOURCEMAP_KEYS,
)
from app.engines.spec_types import _RETIRED, SCALAR_ALIASES, SCALAR_TYPES  # noqa: E402

SCHEMA_VERSION = "1.1.0"
SCHEMA_ID = f"urn:l9:eie:cartridge-schema:{SCHEMA_VERSION}"
CONTRACT_DIR = Path("docs/contracts/cartridge")
SCHEMA_FILE = CONTRACT_DIR / "eie-cartridge.schema.json"
INDEX_FILE = CONTRACT_DIR / "_index.yaml"
DOC_FILE = CONTRACT_DIR / "README.md"

IDENTIFIER = "^[A-Za-z_][A-Za-z0-9_]*$"
NONBLANK = "\\S"
# Keys CEG owns (domain_spec_schema._reject_ceg): present only when falsy.
CEG_OWNED_KEYS = (
    "ranking",
    "matchentities",
    "match_entities",
    "matching",
    "ranking_rules",
    "scoring_dimensions",
)
# Python falsiness, as JSON values (`spec.get(key)` is falsy).
FALSY: list[Any] = [None, False, 0, "", [], {}]

# Rules validate_spec enforces that JSON Schema cannot state. Each names where
# the validator enforces it. Never drop one: the generated document lists all.
VALIDATOR_ONLY: tuple[tuple[str, str], ...] = (
    ("name equals the tenant id the cartridge is loaded as", "validate_spec"),
    (
        "version prerelease numeric identifiers carry no leading zero",
        "validate_spec",
    ),
    (
        "unique: node labels; property names per node and per map; rule_id; "
        "canonical entity types; subject roles and type names; sync endpoint paths",
        "validate_spec, spec_types.validate_declaration",
    ),
    (
        "references name declared fields of the right node: priority_fields, "
        "key_fields, rule conditions/outputs, value_from",
        "validate_spec (_field_refs, _rule_members, _field_reference)",
    ),
    (
        "a rule binds to a declared node; an unnamed rule only in a single-node spec",
        "inference.rule_loader.bound_node",
    ),
    ("a rule's domain, when set, equals the tenant id", "validate_spec (_rules)"),
    (
        "value_from: another field, both scalars of the same typed shape and unit; "
        "a value_from condition takes no value and a comparison operator",
        "validate_spec (_field_reference), RuleCondition",
    ),
    (
        "canonical entity types, subject nodes and sync targets refer to declared "
        "nodes; a subject's ceg_owned names are not declared by its node",
        "validate_spec (_resolution, _subjects, _sync)",
    ),
    (
        "sync row contract: idproperty is a declared scalar; a map shape only as a "
        "childsync field whose items declare targetid; a taxonomy field is a scalar "
        "or list of scalars",
        "validate_spec (_sync_row_contract)",
    ),
    (
        "sync relationship mapping: a relationship endpoint matches exactly one "
        "DIRECTED ontology edge with managedby sync, and no other endpoint writes it; "
        "both its nodes have one stable id; with observedfrom, both nodes declare a "
        "refnamespace and a provider association is declared at most once; a label has "
        "one refnamespace on all its endpoints, no other label shares it, and no "
        "childsync or taxonomy edge writes that label",
        "validate_spec (_sync_mapping), observed_association_contract",
    ),
    (
        "sourcemap: only on the items of a synced childsync field; keys name declared "
        "item properties; the targetid and edgeidentity keys are mapped and required",
        "validate_spec (_check_sourcemap, _sourcemap_placements)",
    ),
    (
        "integers are exact (a bool or an integral float is refused) and numbers are finite",
        "validate_spec (_integer, _probability)",
    ),
    (
        "inline inference_rules and inference_rules_path are not both declared with "
        "rules (an empty inline list beside a path is allowed)",
        "validate_spec",
    ),
    (
        "loader: one YAML document of at most the native byte limit, string keys, no "
        "duplicate keys, bounded merges, safe constructors only",
        "native_yaml.parse_native_yaml",
    ),
)


# ── schema ──────────────────────────────────────────────────────────────────


def _whole(pattern: re.Pattern[str]) -> str:
    """A grammar the validator applies with ``fullmatch``, as an anchored schema pattern."""
    return f"^(?:{pattern.pattern})$"


def _string(pattern: str = NONBLANK) -> dict[str, Any]:
    return {"type": "string", "pattern": pattern}


def _identifiers(*, nonempty: bool = False) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "array", "items": _string(IDENTIFIER), "uniqueItems": True}
    if nonempty:
        schema["minItems"] = 1
    return schema


def _probability() -> dict[str, Any]:
    return {"type": "number", "minimum": 0, "maximum": 1}


def _ceg_guard() -> dict[str, Any]:
    """domain_spec_schema._reject_ceg, for any mapping it is applied to."""
    guard: dict[str, Any] = {key: {"enum": FALSY} for key in CEG_OWNED_KEYS}
    guard["gates"] = {"const": []}
    guard["scoring"] = {
        "type": "object",
        "propertyNames": {"const": "dimensions"},
        "properties": {"dimensions": {"const": []}},
    }
    return guard


def _declaration_defs() -> dict[str, Any]:
    scalars = sorted(SCALAR_TYPES | set(SCALAR_ALIASES))
    sourcemap = {
        "type": "object",
        "required": ["detect", "keys"],
        "additionalProperties": False,
        "propertyNames": {"enum": sorted(SOURCEMAP_KEYS)},
        "properties": {
            "detect": _identifiers(nonempty=True),
            "on_empty": {"enum": sorted(ON_EMPTY)},
            "keys": {
                "type": "object",
                "minProperties": 1,
                "propertyNames": {"pattern": IDENTIFIER},
                "additionalProperties": {"$ref": "#/$defs/line_key"},
            },
        },
    }
    line_key = {
        "type": "object",
        "required": ["from"],
        "additionalProperties": False,
        "propertyNames": {"enum": sorted(LINE_KEY_FIELDS)},
        "properties": {
            "from": {
                "type": "array",
                "minItems": 1,
                "items": _string("^[A-Za-z_][A-Za-z0-9_]*(\\.[A-Za-z_][A-Za-z0-9_]*)*$"),
            },
            "as": {"enum": sorted(CONVERTERS)},
            "optional": {"type": "boolean"},
        },
    }
    declaration = {
        "type": "object",
        "required": ["type"],
        "properties": {
            "type": {"type": "string", "not": {"enum": sorted(_RETIRED)}},
            "required": {"type": "boolean"},
            "sourcemap": {"$ref": "#/$defs/sourcemap"},
        },
        "allOf": [
            {
                "if": {"properties": {"type": {"const": "list"}}},
                "then": {
                    "required": ["items"],
                    "not": {"required": ["properties"]},
                    "properties": {"items": {"$ref": "#/$defs/item_declaration"}},
                },
            },
            {
                "if": {"properties": {"type": {"const": "map"}}},
                "then": {
                    "required": ["properties"],
                    "not": {"required": ["items"]},
                    "properties": {
                        "properties": {
                            "type": "array",
                            "minItems": 1,
                            "items": {"$ref": "#/$defs/named_declaration"},
                        }
                    },
                },
            },
            {
                "if": {"properties": {"type": {"not": {"enum": ["list", "map"]}}}},
                "then": {
                    "properties": {
                        "type": {"enum": scalars},
                        "values": {
                            "type": "array",
                            "minItems": 1,
                            "items": {"type": "string"},
                        },
                    },
                    "allOf": [
                        {"not": {"required": ["items"]}},
                        {"not": {"required": ["properties"]}},
                    ],
                },
            },
        ],
    }
    item = {
        "allOf": [
            {"$ref": "#/$defs/declaration"},
            {"properties": {"type": {"not": {"const": "list"}}}},
        ]
    }
    named = {
        "allOf": [
            {"$ref": "#/$defs/declaration"},
            {"required": ["name"], "properties": {"name": _string(IDENTIFIER)}},
        ]
    }
    node_property = {
        "allOf": [
            {"$ref": "#/$defs/named_declaration"},
            {
                "properties": {
                    "evidenceonly": {"type": "boolean"},
                    "syncobserved": {"type": "boolean"},
                    "graphonly": {"type": "boolean"},
                    "evidence_classes": {
                        "type": "array",
                        "minItems": 1,
                        "uniqueItems": True,
                        "items": _string(),
                    },
                }
            },
        ]
    }
    return {
        "declaration": declaration,
        "item_declaration": item,
        "named_declaration": named,
        "node_property": node_property,
        "properties_list": {
            "type": "array",
            "minItems": 1,
            "items": {"$ref": "#/$defs/node_property"},
        },
        "sourcemap": sourcemap,
        "line_key": line_key,
    }


def _hints() -> dict[str, Any]:
    integer_keys = ("refresh_interval_days", "max_variations_discovery", "max_variations_targeted")
    properties: dict[str, Any] = {
        "objective_template": _string(),
        "priority_fields": _identifiers(),
        "kb_context": {"anyOf": [{"type": "null"}, _string()]},
        "min_confidence": _probability(),
    }
    properties.update({key: {"type": "integer", "minimum": 1} for key in integer_keys})
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
        # An empty mapping is allowed; any key requires the objective template.
        "if": {"minProperties": 1},
        "then": {"required": ["objective_template"]},
    }


def _rule_defs() -> tuple[dict[str, Any], dict[str, Any]]:
    """The rule shape: the inference owner's model, tightened as validate_spec reads it."""
    model = RuleDefinition.model_json_schema(ref_template="#/$defs/{model}")
    defs = model.pop("$defs", {})
    member = {
        "type": "array",
        "minItems": 1,
        "items": {
            "type": "object",
            "required": ["field"],
            "properties": {"field": _string(IDENTIFIER)},
        },
    }
    rule = {
        "allOf": [
            model,
            {
                "type": "object",
                "required": [
                    "rule_id",
                    "conditions",
                    "outputs",
                    "confidence",
                    "rule_or_model_version",
                ],
                "properties": {
                    **_ceg_guard(),
                    "rule_id": _string(),
                    # None binds a rule to the only node (rule_loader.bound_node).
                    "node": {"anyOf": [{"type": "null"}, _string(IDENTIFIER)]},
                    "rule_or_model_version": _string(),
                    "confidence": _probability(),
                    "priority": {"type": "integer", "minimum": 0, "maximum": 100},
                    "conditions": member,
                    "outputs": member,
                },
            },
        ]
    }
    return rule, defs


def build_schema() -> dict[str, Any]:
    tenant = TENANT_ID_PATTERN.pattern
    defs = _declaration_defs()
    rule, model_defs = _rule_defs()
    collisions = set(defs) & set(model_defs)
    if collisions:
        raise RuntimeError(f"schema $defs collide with the rule model: {sorted(collisions)}")
    defs.update(model_defs)
    defs["rule"] = rule
    defs["node"] = {
        "type": "object",
        "required": ["label", "properties"],
        "properties": {
            **_ceg_guard(),
            "label": _string(IDENTIFIER),
            "properties": {"$ref": "#/$defs/properties_list"},
            "enrichment_hints": _hints(),
        },
    }
    common = {
        "path": _string("^/v1/sync/[A-Za-z0-9_-]+$"),
        "batchstrategy": {"const": "UNWINDMERGE"},
        "method": {"enum": ["PATCH", "POST"]},
    }
    # A key only a relationship endpoint declares is refused here (`False`), so
    # an endpoint is a node endpoint or a relationship endpoint, never both.
    node_endpoint = {
        "type": "object",
        "required": ["path", "targetnode", "idproperty"],
        "properties": {
            **common,
            **dict.fromkeys(RELATIONSHIP_KEYS, False),
            "targetnode": _string(IDENTIFIER),
            "idproperty": _string(IDENTIFIER),
            "refnamespace": {
                "type": ["string", "null"],
                "pattern": _whole(REF_NAMESPACE),
            },
            "childsync": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["field", "targetnode", "targetid", "edgetype", "edgedirection"],
                    "properties": {
                        **{
                            key: _string(IDENTIFIER)
                            for key in ("field", "targetnode", "targetid", "edgetype")
                        },
                        "edgedirection": {"enum": ["childtoparent", "parenttochild"]},
                    },
                },
            },
            "taxonomyedges": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["field", "edgetype", "targetlabel", "targetid"],
                    "properties": {
                        key: _string(IDENTIFIER)
                        for key in ("field", "edgetype", "targetlabel", "targetid")
                    },
                },
            },
        },
    }
    relationship_endpoint = {
        "type": "object",
        "required": ["path", "targetedge", "fromnode", "tonode", "batchstrategy"],
        "additionalProperties": False,
        "properties": {
            **common,
            **{key: _string(IDENTIFIER) for key in ("targetedge", "fromnode", "tonode")},
            "observedfrom": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "required": sorted(_ENTRY_KEYS),
                    "additionalProperties": False,
                    "properties": {
                        "provider": _string(_whole(PROVIDER_TOKEN)),
                        "fromobjecttype": _string(_whole(PROVIDER_OBJECT_TYPE)),
                        "toobjecttype": _string(_whole(PROVIDER_OBJECT_TYPE)),
                        "associationcategory": _string(_whole(PROVIDER_ASSOCIATION_CATEGORY)),
                        "associationtypeid": {"type": "integer", "minimum": 1},
                    },
                },
            },
        },
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": SCHEMA_ID,
        "title": "EIE native enrichment/inference cartridge",
        "description": (
            "Structural contract of an EIE native cartridge (spec.yaml), generated by "
            "tools/cartridge_contract.py from app/engines/domain_spec_schema.py:validate_spec "
            "and the domain reader's loader contract. Rules JSON Schema cannot state are "
            "listed in x-validator-only and enforced by validate_spec alone."
        ),
        "x-schema-version": SCHEMA_VERSION,
        "x-validator-only": [rule for rule, _owner in VALIDATOR_ONLY],
        "type": "object",
        "required": ["name", "version", "ontology"],
        "properties": {
            **_ceg_guard(),
            "name": {
                "type": "string",
                "pattern": tenant,
                "not": {"pattern": f"^{TENANT_ID_RESERVED_PREFIX}"},
            },
            "version": {"type": "string", "pattern": _SEMVER.pattern},
            "domain": False,
            "domain_identity": False,
            "ontology": {
                "type": "object",
                "required": ["nodes"],
                "properties": {
                    "nodes": {"type": "array", "minItems": 1, "items": {"$ref": "#/$defs/node"}}
                },
            },
            "queryschema": {
                "type": "object",
                "required": ["fields"],
                "properties": {"fields": {"$ref": "#/$defs/properties_list"}},
            },
            "inference_rules": {"type": "array", "items": {"$ref": "#/$defs/rule"}},
            "inference_rules_path": _string(
                "^(?!(.*/)?\\.\\.?(/|$))[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*\\.ya?ml$"
            ),
            "semantic_registry": {
                "type": "object",
                "properties": {
                    "enabled": {"type": "boolean"},
                    "canonical_entities": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": [
                                "entity_type",
                                "resolution_strategy",
                                "resolution_threshold",
                                "key_fields",
                            ],
                            "properties": {
                                "entity_type": _string(IDENTIFIER),
                                "resolution_strategy": {
                                    "enum": ["exact", "fuzzy", "hybrid", "semantic"]
                                },
                                "resolution_threshold": _probability(),
                                "key_fields": _identifiers(nonempty=True),
                            },
                        },
                    },
                },
            },
            "subjects": {
                "type": "object",
                "required": ["types"],
                "additionalProperties": False,
                "properties": {
                    "roles": _identifiers(),
                    "types": {
                        "type": "array",
                        "minItems": 1,
                        "items": {
                            "type": "object",
                            "required": ["name", "node"],
                            "additionalProperties": False,
                            "properties": {
                                "name": _string(IDENTIFIER),
                                "node": {"type": "string"},
                                "fields": _identifiers(),
                                "ceg_owned": {"type": "array", "items": _string(IDENTIFIER)},
                            },
                        },
                    },
                },
            },
            "sync": {
                "type": "object",
                "required": ["endpoints"],
                "properties": {
                    "endpoints": {
                        "type": "array",
                        "minItems": 1,
                        "items": {"anyOf": [node_endpoint, relationship_endpoint]},
                    }
                },
            },
        },
        "$defs": dict(sorted(defs.items())),
    }


def render_schema() -> str:
    return json.dumps(build_schema(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def render_index(schema_text: str) -> str:
    digest = hashlib.sha256(schema_text.encode("utf-8")).hexdigest()
    return (
        "# Generated by tools/cartridge_contract.py (make cartridge-schema). Do not edit.\n"
        "contracts:\n"
        "  - name: eie-cartridge\n"
        f"    path: {SCHEMA_FILE.as_posix()}\n"
        f"    sha256: {digest}\n"
        f"    schema_version: {SCHEMA_VERSION}\n"
        f"    schema_id: {SCHEMA_ID}\n"
        "    validates: native cartridge spec.yaml (app/engines/domain_spec_schema.py:validate_spec)\n"
    )


def render_doc() -> str:
    rows = "\n".join(f"| {rule} | {owner} |" for rule, owner in VALIDATOR_ONLY)
    return f"""<!-- Generated by tools/cartridge_contract.py (make cartridge-schema). Do not edit. -->
# EIE cartridge contract

[`eie-cartridge.schema.json`](eie-cartridge.schema.json) (schema version
`{SCHEMA_VERSION}`, `{SCHEMA_ID}`) is the structural contract of an EIE native
cartridge (`spec.yaml`). It is generated from the validator EIE already runs,
`app/engines/domain_spec_schema.py:validate_spec`, and the domain reader's
loader contract. It does not replace that validator: a cartridge is valid only
when `validate_spec` accepts it. [`_index.yaml`](_index.yaml) pins the schema
by path, sha256 and schema version.

| Command | Effect |
| --- | --- |
| `make cartridge-schema` | Regenerate the schema, the index and this document |
| `python tools/cartridge_contract.py schema --check` | Fail when the committed files differ from a regeneration |
| `python tools/cartridge_contract.py validate <spec.yaml> [--tenant <id>]` | Validate one cartridge with `validate_spec`; print `{{ok, file, tenant, errors[{{path, code, message}}]}}` |

The tenant defaults to the cartridge's directory name for `spec.yaml`, else the
file stem, as the domain reader resolves it. `validate_spec` reports its first
defect without a document location, so an error's `path` is `$` unless the
loader names a narrower one.

## Validator-only rules

JSON Schema cannot state these. `validate_spec` enforces every one; a cartridge
the schema accepts can still be refused for them.

| Rule | Enforced by |
| --- | --- |
{rows}
"""


def generated_files() -> dict[Path, str]:
    schema = render_schema()
    return {SCHEMA_FILE: schema, INDEX_FILE: render_index(schema), DOC_FILE: render_doc()}


def check(root: Path = ROOT) -> list[str]:
    """The generated files that differ from a regeneration (empty when in sync)."""
    stale = []
    for relative, content in generated_files().items():
        path = root / relative
        if not path.is_file() or path.read_text("utf-8") != content:
            stale.append(relative.as_posix())
    return stale


def write(root: Path = ROOT) -> None:
    for relative, content in generated_files().items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, "utf-8")


# ── validate ────────────────────────────────────────────────────────────────


def _tenant_for(path: Path) -> str:
    return path.parent.name if path.name == "spec.yaml" else path.stem


def validate_file(path: Path, tenant: str | None = None) -> dict[str, Any]:
    """Validate one cartridge with the existing validator; typed, never raises."""
    tenant_id = tenant if tenant is not None else _tenant_for(path)
    result: dict[str, Any] = {"ok": False, "file": path.as_posix(), "tenant": tenant_id}

    def fail(code: str, message: str) -> dict[str, Any]:
        result["errors"] = [{"path": "$", "code": code, "message": message}]
        return result

    if not is_legal_tenant_id(tenant_id):
        return fail("tenant_invalid", f"Invalid domain id: {tenant_id!r}")
    try:
        content = path.read_bytes()
    except OSError as exc:
        return fail("unreadable", f"{type(exc).__name__}: {exc.strerror or exc}")
    try:
        raw = parse_native_yaml(content)
    except (NativeYamlError, ValueError, UnicodeError) as exc:
        return fail("yaml_invalid", str(exc))
    except Exception as exc:  # yaml.YAMLError and friends: the loader refuses them too
        return fail("yaml_invalid", f"{type(exc).__name__}: {exc}")
    try:
        validate_native_spec(raw, tenant_id)
    except (ValueError, TypeError, AttributeError) as exc:
        # The domain reader refuses the same three for a malformed spec (for
        # example an unhashable `method: []`); report them typed, never raise.
        return fail("spec_invalid", str(exc) or type(exc).__name__)
    result["ok"] = True
    result["errors"] = []
    return result


def render_result(result: dict[str, Any]) -> str:
    return json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


# ── CLI ─────────────────────────────────────────────────────────────────────


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="EIE cartridge contract")
    sub = parser.add_subparsers(dest="command", required=True)
    schema = sub.add_parser("schema", help="write or check the generated contract files")
    mode = schema.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    validate = sub.add_parser("validate", help="validate one cartridge with validate_spec")
    validate.add_argument("file", type=Path)
    validate.add_argument("--tenant")
    args = parser.parse_args(argv)

    if args.command == "schema":
        if args.write:
            write()
            return 0
        stale = check()
        for name in stale:
            print(f"cartridge contract drift: {name} differs from a regeneration", file=sys.stderr)
        if stale:
            print("run: make cartridge-schema", file=sys.stderr)
        return 1 if stale else 0
    result = validate_file(args.file, args.tenant)
    print(render_result(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

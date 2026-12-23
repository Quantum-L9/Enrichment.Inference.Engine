# EIE native DomainSpec and effective reader

**Contract version:** `eie.native-domain-spec/v2` (v2, 2026-11-11: typed property declarations shared with CEG; typed sync row contract)
**Executable owner:** `app/engines/domain_yaml_reader.py::validate_native_spec`
**Execution authority:** `native-domain-supply-chain-g27r-v3` (local source changes only)

EIE enrichment/inference YAML and CEG graph/matching YAML are distinct artifacts with independent versions and hashes. EIE does not inherit CEG's DomainSpec schema, generate graph ranking policy, or require a semantic compiler. The checked-in `domains/plasticos/spec.yaml` is an immutable authoring/test specimen, not an implicitly approved production artifact.

## Native validation

```python
from app.engines.domain_yaml_reader import validate_native_spec

validated = validate_native_spec(raw, tenant_id="plasticos")
```

The function accepts an object, raises `ValueError` for refused native structure, and returns a deep-copied `dict[str, Any]` preserving reviewed values. It does not normalize identities, rewrite YAML, add defaults, coerce fields into CEG models, or create review evidence.

The root must be a string-keyed mapping. Native identity is top-level `name` and `version`; `name` must equal the requested tenant. The existing shared Neo4j/tenant grammar is unchanged: lowercase, a leading letter, then letters/digits/dots/dashes, 3–63 characters, excluding the reserved `system` prefix. Legacy `domain`/`domain_identity` blocks are not native identity authority. `version` must be a semantic-version string, including optional prerelease/build identifiers; numeric prerelease identifiers cannot have leading zeroes. Numeric YAML versions and booleans are refused.

`ontology.nodes` is a nonempty list of node mappings with unique identifier-shaped `label` values. Each node has a nonempty list of property mappings with unique identifier-shaped `name` values and an explicit `type` in the typed declaration syntax EIE and CEG share (`app/engines/spec_types.py`, owner decision 2026-11-11):

```yaml
- {name: certifications, type: list, items: {type: string}}
- name: processed_polymers
  type: list
  items:
    type: map
    properties:
      - {name: code, type: string, required: true}
- name: location
  type: map
  properties:
    - {name: lat, type: float}
```

Scalar types are CEG's `string`, `int`, `float`, `bool`, `datetime`, `date`, `duration` and `enum` (optional nonempty string `values`); the EIE-native spellings `integer`, `boolean` and `number` remain admitted for EIE-only properties, but a property that rides a sync row must use CEG's spelling (eie-ceg-sync/v2 compares the literal type). `items` is required iff the type is `list` (a scalar, enum or map; never a list of lists) and `properties` is required iff it is `map`; `type: list` without `items` is refused, and the untyped containers `dict` and `object` are refused (declare a `map`). Optional `required` is a boolean. Optional `evidenceonly: true` marks an EIE enrichment, inference or resolution input that is never projected onto a sync row and is not part of the row contract. Optional `graphonly: true` marks a property that EIE may enrich and sync to CEG but that is never a CRM-mapped field (M-L10-GO D10-3); it must be a JSON boolean, any other value is refused at publication with the property path, and absence means `false`. It is EIE-only and is not part of the typed shape the compatibility contract compares with CEG (`spec_types.shape`). Consumers read the set through `spec_types.graph_only_properties`, which is keyed on the declaration only (no field, node or domain name). Optional `evidence_classes` is a nonempty list of distinct, nonempty names: the request v2.1 observation `source_kind` values that may evidence the property. It is read only while `L9_OBSERVATION_PREMISES_ENABLED` is on, where an observation of another class is reported as inadmissible and is never a premise (`docs/contracts/converge/response.v2.md` section 11). Absence admits every class. Like `graphonly`, it is EIE-only and is not part of the typed shape (`spec_types.shape`). Optional `managed_by: computed` marks a property only a rule produces: converge never asks a provider for it and drops a value one volunteers. A declared `unit` is stated beside the field in the question a provider is asked. A declared `unit` also gates premises: an observation is a premise only when its stated unit equals the declared one. A rule condition may name, instead of a literal `value`, another field of the same node in `value_from` (proposed, read only while `L9_RULE_FIELD_REFERENCES_ENABLED` is on): it must be declared on that node, differ from `field`, and have the same scalar typed shape and the same declared `unit`; only `EQUALS`, `GT`, `LT`, `GTE` and `LTE` take it, and a condition never carries both `value` and `value_from`. A missing operand never satisfies the condition, so the result stays unknown. For planner unlock ranking, each field lists each rule at most once, however many of the rule's conditions read that field, and a `value_from` operand is listed only while `L9_RULE_FIELD_REFERENCES_ENABLED` is on. Native properties are not a CEG-style mapping or legacy string list. Optional `queryschema.fields` uses the same property-list checks.

Temporal values (`app/engines/spec_types.py`, shared with CEG's row contract). A `datetime` or `date` value is a string Python 3.12's `datetime.fromisoformat` / `date.fromisoformat` accepts, with a trailing `Z` read as UTC; both engines use the same parser on the same Python pin. A `duration` value is an ISO 8601 duration string `P[nY][nM][nW][nD][T[nH][nM][nS]]`: at least one component, each unit at most once and in that order, a `T` followed by at least one time component, no sign, uppercase designators and `.` as the decimal mark, and a decimal fraction only on the last component present (operator decision 2026-11-29). So `P1.5D`, `PT1.5H` and `PT0.5S` are durations; `P1.5Y2.5M`, `P1.5DT1H`, `P3DT` and `-P1D` are not. The case table both engines pin is `VERDICTS` in `tests/unit/test_audit_duration_grammar.py`. CEG's row contract still accepts a fraction on any component until its matching change lands. That test names exactly the cases still pending, so the gap stays visible.

Optional node `enrichment_hints` is a mapping. Empty hints are allowed; nonempty hints require a nonblank `objective_template`. Supported keys are `objective_template`, `priority_fields`, `kb_context`, `refresh_interval_days`, `min_confidence`, `max_variations_discovery`, and `max_variations_targeted`. Priority fields must be unique declarations on that node. `kb_context` is a nonblank string or null. Confidence must be finite and within `[0, 1]`, excluding booleans. Refresh days and variation limits are positive integers.

Optional `inference_rules` is a list of uniquely identified rules. Each rule requires nonempty conditions and outputs, a nonblank `rule_id`, nonblank `rule_or_model_version` provenance, and finite `[0, 1]` confidence. Priority is an integer in `[0, 100]` when present. An optional rule domain equals the tenant. Condition/output fields must be declared in the EIE ontology. Existing EIE `RuleDefinition` validation owns operator and output semantics: `CONTAINS`, `EQUALS`, `GT`, `LT`, `GTE`, `LTE`, `IN`, `NOTIN`, `ISTRUE`, `ISFALSE`, and `EXISTS`; output derivations are `classification`, `computation`, `lookup`, and `transform`. Validation preserves the original dictionaries rather than model-coerced output.

Drafts may instead declare an `inference_rules_path` using a bounded relative `.yaml`/`.yml` path with safe alphanumeric/dot/dash/underscore components. Absolute paths, URLs, backslashes, empty components, `.`/`..`, and control characters are refused. Nonempty inline rules and a reference cannot coexist. **Published artifacts must contain inline rules:** no referenced external file is admitted as effective authority. An operator must materialize and review those rules inside the exact published YAML bytes. On a legacy (unpublished) snapshot, the converge loader resolves a relative reference against the directory of the spec file that declares it (`DomainEnrichmentConfig.source_dir`), never against the process working directory. A declared file that cannot be read is passed on as its error text, so `InferenceBridge` reports `invalid_rules` naming that path, never `not_configured`.

Optional `semantic_registry` is a mapping with a boolean `enabled` when supplied. `canonical_entities` is a list of unique declared EIE node types. Each entry declares a resolution strategy (`exact`, `fuzzy`, `semantic`, or `hybrid`), finite `[0, 1]` resolution threshold, and nonempty unique key fields declared on that node.

Optional `sync.endpoints` is a nonempty list of mappings with unique local `/v1/sync/<endpoint>` paths and identifier-shaped `targetnode`/`idproperty`, or, for a relationship endpoint, the keys described below. Optional `batchstrategy` is `UNWINDMERGE`, optional `method` is `POST` or `PATCH`, and optional `childsync` (`field`, `targetnode`, `targetid`, `edgetype`, `edgedirection` of `parenttochild`/`childtoparent`) and `taxonomyedges` (`field`, `edgetype`, `targetlabel`, `targetid`) take CEG's `SyncEndpointSpec` shapes. Sync target and identifier vocabulary belongs to CEG. When the endpoint's `targetnode` is declared in this ontology, its properties that are not `evidenceonly` are the endpoint's typed **row contract**: the id property must be a declared scalar; a `map` or `list<map>` is a wire-only shape valid only as the `field` of one of the endpoint's childsync entries, whose items must declare that entry's `targetid`; a taxonomy-edge field must be a scalar or a list of scalars. `packet_router` builds every sync row from exactly that declaration (see `docs/contracts/dependencies/constellation-gate.yaml` `sync`). An endpoint whose target node this ontology does not declare has no row, and EIE sends nothing to it. The compatibility contract `eie-ceg-sync/v2` (`app/engines/domain_spec_compatibility.py`) proves, for every endpoint EIE declares, that the endpoint keys, childsync and taxonomyedges are identical to CEG's and that every property EIE can send is declared by CEG's target node with the identical typed shape (subset semantics: CEG-owned properties EIE never produces are not declared by EIE and pass).

### Relationship endpoints and `refnamespace`

An endpoint that declares any of `targetedge`, `fromnode`, `tonode` or `observedfrom` is a **relationship endpoint**. It requires identifier-shaped `targetedge`, `fromnode` and `tonode` and `batchstrategy: UNWINDMERGE`, accepts only `path`, `method` and `observedfrom` besides, and never a node key (`targetnode`, `idproperty`, `childsync`, `taxonomyedges`, `refnamespace`). A node endpoint may declare `refnamespace`: a record id then becomes the graph ref `<refnamespace>:<record id>`.

`app/engines/observed_association_contract.py` owns the mapping rules, which are CEG's, and the validator applies them all-or-nothing (`mapping_declaration_defect`):

- `ontology.edges` declares exactly one edge with that type, `from` and `to`, `direction: DIRECTED` and `managedby: sync`, and no second endpoint writes it;
- both labels have one stable id;
- `observedfrom` is a nonempty list of `provider`, `fromobjecttype`, `toobjecttype`, `associationcategory` and `associationtypeid`, each association declared at most once in the cartridge;
- with `observedfrom`, both labels have a `refnamespace`; a label has the same one on all its node endpoints, no two labels share one, and no childsync or taxonomy edge writes such a label.

A relationship row has no declared properties, so `eie-ceg-sync/v2` compares a relationship endpoint for exact equality with CEG's: method, `targetedge`, `fromnode`, `tonode`, `batchstrategy`, the set of `observedfrom` entries and both labels' `refnamespace`. Each side's mapping must also satisfy the rules above. `refnamespace` is compared on node endpoints too.

### Declared line shaping (`items.sourcemap`, lane N15)

The `items` of a `list<map>` property that a childsync entry of an endpoint targeting its node names as `field` may declare `sourcemap`. It tells EIE how a list of source records becomes the wire lines of that field. A `sourcemap` anywhere else is refused, including on the list itself or below its items.

```yaml
sourcemap:
  detect: [<source key>, ...]    # nonempty, unique identifiers
  keys:                          # nonempty; each key is a declared item property
    <line key>: {from: [<dotted.identifier.path>, ...], as: trimmed|text|decimal_id, optional: <bool>}
  on_empty: omit|keep            # default keep
```

**Detection and keys.**
- A list is a source list when **any** member is a mapping carrying a `detect` key. Any other value is returned unchanged.
- For each line key, the first `from` path whose converted value is not null wins. The converters are a closed set:
  - `trimmed` (the default) gives a non-empty string, stripped.
  - `text` gives a non-empty string, verbatim.
  - `decimal_id` gives an int (never a bool), or an ASCII-digit string, as a bare decimal string.

**Lines.**
- A member that is not a mapping is not a line.
- A member whose required (non-`optional`) key resolves to nothing is not a line.
- The childsync `targetid` and, when declared, its `edgeidentity` must be mapped and required.
- A source list that yields no line omits the field (`on_empty: omit`) or sends `[]` (`keep`).

**Who reads it.** The key is EIE-only: `eie-ceg-sync/v2` does not compare it, so a spec's compatibility verdict is the same with or without it. The converge graph leg (`app/engines/sourcemap.py`) uses a declared sourcemap. Until a cartridge declares one, it keeps the cartridge's previous shaper. Contract test: `tests/contracts/test_sourcemap_grammar_contract.py`.

Nonempty `gates`, `ranking`, `ranking_rules`, `matching`, `matchentities`, `match_entities`, or `scoring_dimensions` are refused at the root, node, and rule ownership surfaces. EIE `gates: []` and `scoring: {dimensions: []}` remain compatible with PlasticOS. No nonempty scoring dimensions or alternative scoring policy is admitted.

## Sync provenance

Convention of `eie-ceg-sync/v2` for the provenance of a synced value (operator
ruling 2026-11-24; the field-set rules are
`docs/contracts/data/graph_sync_intents.md` *Field set and provenance*). It is
defined here once and keyed only on declarations:

> **Status:** implemented (campaign PR-2, #420 and #421) in
> `app/engines/sync_field_set.py`, which selects and labels the field set, and
> `app/engines/handlers.py` `converge_graph_fields`. Both modes below, legacy
> and full, are live code; which one a field syncs in is chosen per field by the declarations of
> the published pack, not by an EIE release. The packs in this repository
> declare provenance properties: `domains/plasticos/spec.yaml` (0.6.3) declares
> the item `provenance` of `processed_polymers` and the `F_provenance` companion
> of every governed Facility field it sends, each with `syncobserved: false`, so
> its rows sync in full mode under CEG's two-writer contract with admitted
> values only, labelled `enriched` (the PlasticOS reversal of the observed
> fallback, decision M-F11); the pinned CEG snapshot
> `tests/fixtures/ceg/plasticos.spec.yaml` declares both conventions.
> A deployed pack's mode is read from that pack, not from this note
> (`tests/contracts/test_audit_provenance_status.py`).


- A row field `F` of an endpoint's row contract carries its provenance in the
  companion row property **`F_provenance`**: a declared scalar `enum` with
  `values: [observed, enriched]`, declared on the same target node and not
  `evidenceonly`.
- Each item of a childsync `list<map>` field carries its provenance in the item
  property **`provenance`**: the same `enum`, declared among that field's item
  properties.
- `observed`: the consumer supplied the value (the request entity or a v2
  observation). `enriched`: EIE admitted it (`inferred` or `external_claim`).
  An observed value is never labelled `enriched`.
- Provenance properties are metadata, not value fields: `F_provenance` and the
  item `provenance` need no provenance of their own (there is no
  `F_provenance_provenance`). Each is sent as an ordinary declared row or item
  property alongside the value it labels, and only with it.
- Whether a value field's provenance property is declared selects its sync
  mode (CEG packs are published independently of EIE releases):

  | Mode | Provenance property | Syncs |
  |---|---|---|
  | Legacy | not declared | admitted (enriched) values only, exactly as before, unlabelled (unlabelled means enriched) |
  | Full | declared | observed and enriched values, each labelled |

  An observed value never syncs to a field whose provenance property is not
  declared.
- **`syncobserved`** (`bool`, default `true` when absent) on a property
  declaration. Under `syncobserved: false`, a full-mode field never falls back
  to the consumer's observed value. It syncs only an admitted, non-graph-origin
  value (`enriched`). Otherwise nothing is sent for it. This covers fields with
  two writers, where the consumer writes the field to CEG itself (operator
  decision D1, campaign LAST-MILE-MATCHING-2026-11-30), so EIE must not re-emit
  the consumer's own value. The check fails closed: only an absent key or a literal `true` keeps the
  fallback, and any other value (including a malformed `"false"` or `0`) opts
  the field out. A legacy field is
  unaffected. The key is EIE-only and is not part of the typed shape compared
  with CEG (`spec_types.shape`), so declaring it needs nothing from CEG
  (`docs/contracts/data/graph_sync_intents.md` *Field set and provenance*).
- **`line_provenance`** (row property, a scalar `enum` `[observed, enriched]`,
  declared on the target node) is the provenance of the row's line items as a
  whole, under CEG's FROZEN two-writer contract v1 (operator decision D1,
  campaign LAST-MILE-MATCHING-2026-11-30: the consumer and EIE both write buyer
  lines to CEG). It is row metadata, not a value field: an admitted or observed
  value of that name is never sent as data. When the endpoint declares it, every
  row EIE sends that carries a declared value carries `line_provenance:
  enriched`, and the echo guard never drops it from a row that still carries a
  value. It is never a scalar's companion: a scalar whose companion would be
  `line_provenance` syncs in legacy mode. A row
  left with no value field is still empty and sends nothing. Every
  item-provenance field (`map` or `list<map>` with item `provenance`) of that
  row syncs only an admitted value as `enriched`, never an observed one, exactly
  as under `syncobserved: false`, so every item's `provenance` equals the row's
  `line_provenance`. CEG attests EIE's node as `enriched` and refuses the whole
  row when `line_provenance` is absent (`line_provenance_absent`) or an item's
  `provenance` differs from it (`line_provenance_mismatch`). Scalar
  `F_provenance` companions and `sync_version` are unaffected. Undeclared, the
  field set is byte-identical to before (`app/engines/sync_field_set.py`).
- **Prerequisite on CEG.** CEG must declare `F_provenance` and the item
  `provenance` with the identical `enum` shape `[observed, enriched]` on the
  target node before EIE sends them; the compatibility contract then compares
  them like any other row property. This gates full mode per field, not the
  implementation: a field stays legacy until its CEG target node declares the
  companion property, and the pinned CEG revision
  (`tests/contracts/ceg_revision.py`, snapshot
  `tests/fixtures/ceg/plasticos.spec.yaml`) moves to a revision that declares
  it in the same change that publishes a pack enabling full mode for that
  field. CEG applies the over-time precedence (G3) by reading them, once they
  are declared.
- **`sync_version`** (`integer`, declared on the target node) is the
  per-subject monotonic version of
  `docs/contracts/data/graph_sync_intents.md` rule 6, which CEG compares to
  refuse a stale write. It is transport metadata, not a value field, and is
  independent of provenance: an endpoint may declare either, both or neither.
  Undeclared means rule 5 ordering only (legacy).

## Published filesystem layout

```text
<root>/<tenant>/
  current.json
  revisions/<sha256>/
    spec.yaml
    receipt.json
```

`current.json` has exactly this schema and a lowercase 64-character hexadecimal digest:

```json
{"schema": "eie.domain-current/v1", "sha256": "<sha256-of-exact-spec.yaml-bytes>"}
```

The per-artifact approval receipt requires:

| Field | Reader admission requirement |
| --- | --- |
| `schema` | `eie.domain-approval/v1` |
| `tenant_id` | Equals requested tenant and native `name` |
| `version` | Equals native top-level `version` |
| `sha256` | Equals current pointer, revision directory, and exact YAML byte digest |
| `reviewed_input_sha256` | Equals that same exact published byte digest; stale review input is refused |
| `reviewed_by` | Explicit nonblank caller-supplied review identity |
| `approval_ref` | Explicit nonblank caller-supplied evidence reference |
| `reviewed_at` | Parseable timezone-aware ISO timestamp, not in the future |
| `previous_sha256` | Present; null for first revision, otherwise a distinct lowercase SHA-256 digest |
| `approval_batches` | Present list of unique nonblank batch identifiers; empty is allowed |

The reader neither invents nor verifies a human's real-world authorization. Receipt structure and byte hashes are not signatures. The operator-owned publication process, approval audit, permissions, and read-only runtime mount remain the trust boundary. A structurally valid receipt substituted before a fresh reader starts cannot be authenticated from these unsigned files alone. There is no invented expiration interval or reviewer allowlist.

## Effective-reader API and failure behavior

```python
from app.engines.domain_yaml_reader import (
    DomainPublicationError,
    DomainYamlReader,
    enrichment_hints_for,
)

reader = DomainYamlReader(operator_root, require_published=True, max_cache_entries=128)
config = reader.load("plasticos")
hints = enrichment_hints_for(config, "Facility")  # no second revision read
```

`require_published` is a public read-only property. When true, a missing/non-directory or symlinked production root fails in the constructor. Publication admission rejects symlinked root ancestors or descendants, hardlinked files, nonregular files, over-limit files, unsafe pointers, unreadable/missing bytes or receipts, digest/identity/version/review mismatches, future/naive timestamps, and seed/draft-only artifacts. YAML is read with `yaml.safe_load`; JSON duplicate keys are refused. Approved `spec.yaml` bytes are read once per `load` and hashed, and the digest is bound to the pointer. They are parsed and validated when their identity (revision SHA-256, receipt digest, pointer digest) is first admitted, and that result is reused only while the identity computed from the bytes read on this `load` is unchanged (2026-12-22: parsing and native-shape validation are a pure function of the bytes and the tenant, so repeating them for identical bytes changed nothing). Pointer and receipt are reread before return; changes during admission fail closed and require an explicit caller retry.

Every `load` rechecks filesystem bytes, the receipt (tenant, digest, version, clock) and the pointer, including cache hits; only the parse and native-shape validation of an unchanged identity are reused. SHA-256 verification is not replaced by mtime, file size, or TTL checks. The bounded LRU retains at most `max_cache_entries` parsed configurations; `invalidate(tenant)` or `invalidate()` evicts snapshots. A receipt byte change for the same revision while its cached provenance is retained is refused, including valid-looking review-reference edits. Retained provenance is never returned after failed admission. Integrity restoration permits a later fresh admission; eviction/restart does not provide historical signature verification.

If `current.json` exists (including a dangling symlink), or `require_published` is true, **there is no legacy fallback**. A reader also remembers tenants for which it has observed publication, so deleting their pointer does not silently revive `<tenant>/spec.yaml` or `<tenant>.yaml` in that reader. Fresh production readers remain protected by `require_published=True`.

`DomainPublicationError` subclasses `ValueError`; effective consumers must propagate it rather than interpreting publication refusal as “domain absent” or running an unconfigured fallback. Other owners are responsible for wiring this reader into registry, handlers, router, and readiness policy.

`DomainEnrichmentConfig` adds optional `source_sha256` and `approval_ref`. Published snapshots include both; legacy snapshots leave both null. All `load` returns are deep copies of cached configurations. `get_target_schema` and `get_enrichment_hints` return caller-owned data. `enrichment_hints_for(config, node_label)` extracts defensive hints from an existing snapshot without I/O, enabling hints and rules to come from one revision; missing labels/hints return `{}`. `default_node_label(config)` names the node a caller that supplies no `node_label` addresses: the spec's only node, else `None`. A multi-node spec has no implicit owner, and the converge loader then loads no hints and logs `handlers.converge_node_label_ambiguous`; it never substitutes a hard-coded label the spec may not define. Legacy snapshots also carry `source_dir`, the directory of the spec file read; published snapshots leave it null.

`list_directory_domains` includes tenants with either `current.json` or legacy `spec.yaml`. Listing is discovery, not approval. Legacy flat-file discovery remains available for existing diagnostics, but production load refuses it. With `require_published=False` and no observed pointer, permissive `_parse`, `_declared_id`, `_declared_version`, and `declared_spec_identity` behavior is preserved for historical nonproduction fixtures. Legacy files are rehashed on load, so mutation/deletion is no longer masked by an indefinite cache.

## Validation and delivery limits

Contract tests are `tests/contracts/test_native_domain_spec.py`; reader tests are `tests/unit/test_effective_domain_reader.py`. They cover actual PlasticOS admission, hostile schema variants, receipt/hash drift, pointer reload/restart, cached tamper, unsafe filesystem entries, same-size/restored-mtime corruption, admission races, published-reference refusal, bounded cache, and defensive snapshots.

Local diagnostic pytest uses `--no-cov` only to avoid applying the repository-wide coverage calculation to a narrow slice. This does not change or satisfy the mandatory canonical coverage gate. This implementation performs no production publication, deployment, push, PR, merge, or commit, and generates no real approval.

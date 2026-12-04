# N15 — Generic line shaping and generic KB health (spec)

Status: SPEC, awaiting CTO approval. No code is written until it is approved.
Branch: `agent/eie/n15-generic-health`, from origin/main `db2cf4b` (#537).
Authority: operator decision D14 ("EIE holds no domain logic; it is loaded from
the domain spec"). This lane follows the N14 disposition in
`N14_DOMAIN_LOGIC_PURGE.md` §7.

## 0. Goal and exit criteria

1. The behaviour of `app/engines/polymer_capability.py` is declared as data in
   the PlasticOS cartridge and executed by a generic shaper. The module is
   deleted.
2. `app/services/kb_resolver.py` indexes no domain-named KB sections. The
   health contract exposes generic KB counters. `kb_polymers` and `kb_grades`
   are kept, deprecated, for a compat window.
3. `ALLOWLIST` in `tests/contracts/test_no_domain_vocabulary.py` is empty.
4. PlasticOS PROCESSES lines are byte-identical before and after. This is
   proven by the existing characterization oracle.

## 1. Census (origin/main `db2cf4b`)

### 1.1 `app/engines/polymer_capability.py`

- `PLASTICOS_CARTRIDGE = "plasticos"`, `_PROFILE_KEYS = ("polymer", "polymer_id")`.
- `shape_graph_fields(domain, fields)` has two cases:
  - On a non-plasticos domain it returns `fields` itself, unchanged.
  - On plasticos it rewrites `processed_polymers` when it is a list of profile
    dicts. A profile is a dict carrying either `polymer` or `polymer_id`. If
    the profile list yields no lines, the key is deleted. A wire-shaped list
    passes through untouched.
- `prepare_processed_polymers(value)` maps each profile to a line:
  - `{code, line_id}` is always present. `direction` and `form` are included
    only when present.
  - Elements without a code or a line id are dropped.
- `_polymer_code(p)` returns the stripped `polymer` string, or else the
  stripped `polymer_id["code"]`.
- `_line_id(v)` normalises the line id:
  - `bool` gives `None`.
  - `int` gives `str(v)`.
  - An ASCII-digit `str` has its leading zeros removed (`"0"` if nothing is
    left).
  - Anything else gives `None`.

### 1.2 Runtime caller

There is exactly one runtime caller.

- `app/engines/handlers.py:1608` imports the module, and `:1620` passes
  `shape=shape_graph_fields`.
- The shape is threaded at `handlers.py:439-448`:
  - `shape(domain, selection.values)`;
  - `_without_echoed_lines(..., shape=lambda v: shape(domain, v))`.

### 1.3 Test callers, to re-point

| File | Use |
|---|---|
| `tests/unit/test_polymer_capability_producer.py` | `prepare_processed_polymers`, `shape_graph_fields` (gate-contract producer) |
| `tests/unit/test_eie_native_e5_shape_characterization.py` | behaviour oracle |
| `tests/unit/test_eie_native_e5_generic_projection.py:45,371,456` | neutral passthrough, wire passthrough |
| `tests/unit/test_l5c_f1_echo_admission.py:23,52,165` | `shape=` injection |
| `tests/unit/test_plasticos_full_mode_two_writer.py:46,102` | `shape=` injection |
| `tests/contracts/test_processes_line_identity_contract.py:30,47,80` | line identity |
| `tests/contracts/test_converge_sync_provenance_contract.py:176-220` | provenance on shaped lines |

### 1.4 Docs naming the module

- `docs/contracts/data/graph-schema.yaml:117`
- `AGENTS.md:446`. AGENTS.md is append-only, so an appended correction block
  is added and the original line is left.
- `CHANGELOG.md:263` is history and is left unchanged.

### 1.5 KB and health

- `app/services/kb_resolver.py` indexes these domain-shaped sections:
  - `materialgrades`, keyed by polymertype, materialtype and kbname;
  - recycling rules;
  - contamination profiles;
  - quality tiers;
  - the hints "polymer" and "material".
- `index.polymers`, `total_grades` and `total_rules` (always 0) feed `/api/v1/health`.
- These health fields are affected:
  - `app/main.py:577-579`;
  - `app/models/schemas.py:380-382`;
  - `docs/contracts/api/openapi.yaml:353-359`;
  - the openapi example at `:1082-1084`, which is stale (`kb_rules: 23`).
- These tests touch the fields:
  - `tests/test_api.py:76`;
  - `tests/contracts/test_contract_todos_gaps.py:133-154`;
  - `tests/unit/test_orchestration_layer.py:32-33`;
  - `tests/unit/test_n14_generic_engine.py:38-54`.

## 2. Grammar: `sourcemap` on a list<map> childsync field

EIE gains an EIE-only key, `sourcemap`, on the `items` of a `list<map>`
ontology property that a `sync.endpoints[*].childsync` entry names as `field`.
It declares how a source record list (the enrichment output) is shaped into
wire lines.

```yaml
processed_polymers:
  type: list
  items:
    type: map
    sourcemap:
      detect: [polymer, polymer_id]       # an element is a source record iff it has any of these keys
      keys:
        code:      {from: [polymer, polymer_id.code]}   # first non-empty trimmed string
        line_id:   {from: [id], as: decimal_id}
        direction: {from: [direction], optional: true}
        form:      {from: [form], optional: true}
      on_empty: omit                       # a source list yielding no lines deletes the field
```

### 2.1 Semantics

1. **Detection.** The field is shaped only when it is a list and **every**
   element is a dict carrying at least one `detect` key. Otherwise the list
   passes through unchanged (wire-shaped lists, or mixed lists). This matches
   today's `_is_profile_list`. The exact rule is pinned by the oracle before
   coding.
2. **`from`.** An ordered list of dotted paths. For a string value, the first
   path whose value is a non-empty trimmed string wins. With `as`, the value is
   resolved through the converter instead.
3. **`as`.** Only one converter is defined: `decimal_id`, which is the
   `_line_id` semantics above. Any other value is refused at spec load. No
   string or code is executed.
4. **Required keys.** A key without `optional: true` is required. An element
   whose required key resolves to nothing is dropped. The keys named in the
   childsync `edgeidentity` must be required, and this is checked at load.
5. **`on_empty`.** The values are `omit` (delete the field) and `keep`
   (default: leave an empty list).
6. **Output order.** Lines keep source order. Line keys come in declaration
   order, which equals the current dict insertion order (`code`, `line_id`,
   `direction`, `form`).

### 2.2 Load-time validation

The checks live in `app/engines/domain_spec_schema.py`, beside
`_check_childsync_field`. Each one is a hard spec defect:

- `sourcemap` appears on a field that is not a childsync `field`;
- `sourcemap` appears on items whose type is not `map`;
- `sourcemap` has an unknown key;
- `detect` is empty, or a `from` list is empty;
- `as` is unknown;
- a key is declared that is not a declared `properties` key of the items, when
  `properties` is given;
- an `edgeidentity` key is optional or missing from `keys`.

### 2.3 Compatibility

The `eie-ceg-sync/v2` comparison (`domain_spec_compatibility.py`) reads only
type, required, values, items and properties, plus the five childsync keys, so
an extra `sourcemap` key on `items` is invisible to CEG. A test pins that the
compatibility verdict is unchanged for a spec with and without `sourcemap`.
CEG's own spec loader is not affected, because it never reads EIE's copy of the
cartridge.

### 2.4 Runtime

A new generic module, `app/engines/sourcemap.py`, provides
`shape_graph_fields(spec, node_label, fields)`:

- It walks the childsync fields of `node_label` that carry a `sourcemap`.
- It applies them, and returns `fields` itself (identity) when nothing changed.
- It holds no domain literal.

`handlers.py:1608-1620` binds it to the loaded spec of the request's domain.
The `shape` callable signature stays `(domain, fields)` through a closure, so
the threading at `:439-448` does not change.

## 3. Publication path for PlasticOS 0.6.4

EIE never edits `domains/plasticos/` by hand.

1. The `sourcemap` block in §2 is authored as the 0.6.4 delta and published
   through `docs/runbooks/native-domain-publication.md`, the reviewed
   native-domain publication workflow (0.6.3 → 0.6.4, revision bump and
   fingerprint).
2. **Order.**
   1. **PR-A** lands the grammar, validator, generic shaper and tests. In PR-A
      the shaper is wired with a **fallback to `polymer_capability`** only
      while the effective PlasticOS revision has no `sourcemap`. Otherwise the
      grammar has no consumer, and PlasticOS behaviour must not regress.
   2. 0.6.4 is published and becomes effective.
   3. **PR-B** deletes `polymer_capability.py` and the fallback, and empties its
      allowlist entry.
3. **Reviewer needed.** The publication runbook requires a reviewer and
   approver, which this agent is not.

## 4. KB and health deprecation plan

1. `kb_resolver` becomes a generic fragment index:
   - Every top-level list of dicts in a KB YAML becomes `fragments`, each with
     an `id` (its first `*id`-suffixed string key, or else its index) and a
     `description`.
   - Files are keyed by `metadata.kbname` or the file stem.
   - Hints are caller-declared (`kb_context`), with no built-in hint words.
   - `fragment_ids` keep the `<section>:<id>` form. Today it is
     `grade:g1`, which becomes `materialgrades:g1`.
2. Health gains `kb_sources` (the number of KB files indexed) and
   `kb_fragments` (the number of fragments).
3. `kb_polymers`, `kb_grades` and `kb_rules` stay in the schema and the
   response, marked `deprecated: true` in openapi with a removal note naming
   the next contract major. The values are:
   - `kb_grades` = `kb_fragments`;
   - `kb_polymers` = `kb_sources`;
   - `kb_rules` = 0.

   Pydantic fields get `deprecated=True`. The stale openapi example is fixed.
4. Removal is a later lane, after the compat window, gated on consumer
   confirmation. Graph and gate must not read them, which is checked by a code
   search at removal time.
5. The `kb_resolver.py` allowlist entry is removed once the guard passes on the
   file.

## 5. Tests

### 5.1 Positive tests

- **Oracle.** For every case in
  `tests/unit/test_eie_native_e5_shape_characterization.py`, the generic
  shaper's output on the 0.6.4-equivalent spec (a fixture copy with
  `sourcemap`) equals today's `polymer_capability` output, compared as
  `json.dumps` byte equality, including key order. This runs in PR-A while both
  exist.
- **Neutral cartridge.** A neutral spec (`parts` / `components`, with no
  plasticos literal) using `sourcemap` shapes lines and projects through
  `project_graph_sync_row`. This proves the mechanism is generic.
- **Generic KB.**
  - A KB with arbitrary section names indexes fragments.
  - Health reports `kb_sources` and `kb_fragments`.
  - The deprecated fields carry the mapped values.
  - openapi marks them `deprecated`.

### 5.2 Negative tests

| Case | Expected |
|---|---|
| `sourcemap` on a field no childsync names | spec load refused |
| `sourcemap` on `items.type: string` | refused |
| `as: eval` or another unknown converter | refused |
| an empty `detect` or `from` | refused |
| an edgeidentity key marked optional | refused |
| an unknown key inside `sourcemap` | refused |
| a profile with `id: True`, `id: ""`, `id: "1a"` or `id: -1` | element dropped |
| a profile with blank `polymer` and no `polymer_id.code` | element dropped |
| a wire-shaped list (no `detect` key) | identity passthrough (`is`) |
| a mixed list (profiles and wire lines) | passthrough |
| a profile list that yields nothing, with `on_empty: omit` | field deleted |
| a domain without any `sourcemap` | `fields` returned by identity |
| the `eie-ceg-sync/v2` verdict with or without `sourcemap` | unchanged |
| the guard `ALLOWLIST` at the end of PR-B | `== {}` |
| `app/engines/sourcemap.py` | guard finds no domain literal (the guard runs on it, with no allowlist entry) |

### 5.3 Re-pointing

The §1.3 tests are re-pointed to the generic shaper bound to the PlasticOS
spec, and keep their assertions. If any of them is auditor-authored, I do not
edit it; see Q4.

## 6. Questions

The questions are carried in the CTO-QUESTION that accompanies this file.

## 7. Approved scope (CTO ANSWER, N15 SPEC, 2026-12-04)

This section supersedes §2–§4 where they differ.

**Three PRs, each from main after its predecessor merges:**

| PR | Content |
|---|---|
| (a) | The line-shaping grammar in the domain-spec schema, its loader validation, and the engine evaluating it. No cartridge change. |
| (b) | PlasticOS 0.6.4 publication declaring the sourcemap of §7.1. Held until the operator names a human reviewer (Q1); `domains/plasticos` stays untouched until then. |
| (c) | Delete `polymer_capability.py` and the fallback, remove both guard allowlist entries, and make the KB/health fields generic. |

Auditor-authored tests that call `polymer_capability` are not edited by this
lane. They are listed in a CTO-QUESTION at (c), and agent-5 retargets them
(Q4).

**Health (Q3, PR (c)).** `kb_polymers` and `kb_grades` keep being read for
one release:
- each read emits a structured deprecation warning and increments a counter;
- when a generic field and its deprecated field are both present, the generic
  field wins.

Their removal is a later PR.

**fragment_ids (Q5, PR (c)).** The domain spec loader has no fragment-id
convention. Today the KB resolver emits `grade:<id>`. The new form is
`<domain>:<fragment>`, where `<domain>` is the cartridge's domain id.

### 7.1 Grammar as built in (a)

The parity oracle against today's `polymer_capability` corrected two points of
§2.1:

1. **Detection is "any", not "every".** A list is a source list when **any**
   member is a mapping carrying a `detect` key. A mixed list is shaped: its
   wire-shaped members carry no required source key, so they are dropped,
   exactly as today.
2. **Converters are a closed set of three.** The default, `trimmed`, returns a
   non-empty string, stripped. `text` returns a non-empty string, verbatim
   (today `direction` and `form` are not stripped). `decimal_id` follows the
   `_line_id` semantics. Converters apply per `from` path; the first non-`None`
   value wins.

The PlasticOS declaration that (b) publishes:

```yaml
sourcemap:
  detect: [polymer, polymer_id]
  keys:
    code:      {from: [polymer, polymer_id.code]}
    line_id:   {from: [id], as: decimal_id}
    direction: {from: [direction], as: text, optional: true}
    form:      {from: [form], as: text, optional: true}
  on_empty: omit
```

**Where the rules live:**
- `app/engines/sourcemap.py` is the shaper. It has no domain literal and needs
  no allowlist entry.
- `app/engines/domain_spec_schema.py` holds `_check_sourcemap`,
  `_check_line_key` and `_sourcemap_placements`.
- The binding is at `handlers.py` (`bind_shaper(domain_spec, node_label,
  fallback=polymer_capability.shape_graph_fields)`). The fallback is used only
  while the effective spec declares no sourcemap for the endpoint node, so
  PlasticOS 0.6.3 behaviour is unchanged in (a).

**Validation.** Besides §2.2:
- a `targetid` key, like an `edgeidentity` key, must be mapped and required;
- `from` paths are dot-separated identifiers;
- a `sourcemap` on the list itself, or below its items, is refused.

**Tests:** `tests/unit/test_n15_sourcemap.py`.
- The parity oracle runs 29 inputs, byte-compared with `json.dumps`.
- The neutral cartridge is `Plant`/`parts`.
- There are 24 refusal cases.
- The `eie-ceg-sync/v2` verdict is checked as equal with and without the
  sourcemap.
- The fallback cases are covered.

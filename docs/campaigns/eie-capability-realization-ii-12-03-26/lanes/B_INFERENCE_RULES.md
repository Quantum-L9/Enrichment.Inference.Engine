# Lane B — Inference-rule consolidation: discovery (Phase 0, D0-D2)

| Field | Value |
|---|---|
| Lane | R2-BC, contract `eie-r2-bc` |
| Pack | [`../CAMPAIGN.md`](../CAMPAIGN.md) § Lane B, [`../ACCEPTANCE.md`](../ACCEPTANCE.md) rows B01-B06, [`../EXECUTION.md`](../EXECUTION.md) gates D0-D2. Read from PR #526 at `b54e5ee`. |
| Baseline | EIE `origin/main` `1a639d173e5815e9d55bbf76c4cb07e2225eb298`, fetched 2026-12-03. Every `file:line` below is at this SHA. |
| Authority | Operator decision D13: read-only discovery, specifications only. D3 admits deltas. |
| Governing projection | `l9.projection/coding-agent-execution@1`, bundle `acbd296b0714`, ADMITTED_AND_CURRENT. Applied invariants: L9-OWNER-001 (one owner per rule), L9-PROV-001, L9-UNKNOWN-001, L9-COMPAT-001. |
| Excluded | Enabling the n-ary engine, a new rule language, scoring relocation (CAMPAIGN.md, D8) |

Evidence labels: **O** observed at the baseline, **I** inferred from observed code, **U** unknown.

## 1. Outcome

- **Only one rule executor runs at runtime: the cartridge's `inference_rules`.** They are parsed strictly by `rule_loader.parse_rules` and evaluated by `rule_engine.infer` through `InferenceBridge._run_condition_rules`, one bridge per request, built from the tenant's resolved cartridge (O, §3.1).
- **`app/services/inference_rule_registry.py` is on no runtime path.**
  - No importer in `app/`, `scripts/`, `Makefile` or `.github/`.
  - It is listed in the shrink-only `UNREACHABLE_BASELINE` (`tests/compliance/test_module_reachability.py:112`), not in `STAGED_ARTIFACTS` (O).
  - Its callers are two test files (O, §4).
- **None of its 8 rules is a useful missing rule that a live cartridge can admit.**
  - Five produce fields no cartridge declares.
  - One writes a string into a float percent field.
  - Two duplicate or conflict with a cartridge rule or a CEG rule (§5).
  - **There is no B01 candidate inside the registry.** The B01-B06 specifications are frozen anyway (§8), so any later candidate is judged by fixed thresholds.
- **Three more rule dialects are inert:**
  - `config/inference_rules.yaml`;
  - the `derivation_rules` in `config/domains/*.yaml`;
  - the `inference_rules` in `kb/plastics_recycling.yaml`, which is unread because `KBResolver` reads the key `inferencerules`.
- **Two defects inside Lane B:**
  - **A direct-access path defect (B-ADM):** the HTTP `POST /v1/converge` and `/v1/converge/batch` routes run a tenant's cartridge rules with no node binding and **no admission**. They load rules only behind `require_direct_domain_access()` (`app/api/v1/converge.py:666,775`), which refuses outside local, dev and test (EIE-SEC-03, `app/core/auth.py:49,95-106`). No tenant-serving deployment reaches it (§6).
  - **A live-path defect (B-V2):** the v2 derivation graph builds zero edges for every native cartridge and has no production rule registrant (§6).
- **Disposition:**
  - Retire the registry and the three inert dialects (X05), after the caller/contract reconciliation in §7.
  - Route the PlasticOS and scoring rules to their owners as proposals only.
  - Specify B-ADM for D3 at low priority (P3, §7).

## 2. Historical findings disposed

| Finding | Status | Evidence |
|---|---|---|
| The registry contains dormant decorators and domain rules | **current** | 8 decorator registrations `inference_rule_registry.py:124-407`; KB generator `:410-478`; no runtime importer (O) |
| `inference_bridge_adapter.py` is active | **current** | `convergence_controller.py:283-288` builds `InferenceBridge` per request (O) |
| Registry is "RUNTIME_BRANCH (dead)" (`docs/campaigns/eie-native-closure-001/e1_census.md:128`) | **current** | as above |
| "Consolidation candidate, not authorized now" (Realization I `EVIDENCE_DETAIL.md:8`) | **current**; authorized for discovery now (D13) | — |
| `config/inference_rules.yaml` is "loaded by InferenceBridgeAdapter" (its own `:3`) | **stale, never true** | no reader in the repository (O) |
| `kb/plastics_recycling.yaml` is "Loaded by InferenceBridge at startup" (its own `:2`) | **stale, never true** | `KBResolver` reads `inferencerules` (`app/services/kb_resolver.py:103`); the file uses `inference_rules` (`kb/plastics_recycling.yaml:6`) (O) |
| N-ary engine is staged, not enabled | **current**; out of scope (X04) | `STAGED_ARTIFACTS` `test_module_reachability.py:59-64`; no importer, no flag (O) |

## 3. The active owner

### 3.1 Pipeline (O unless marked)

| Stage | `file:line` |
|---|---|
| Entry: SDK/Gate `converge` | `orchestration_layer.py:51` → `handlers.handle_converge:1258` → `_run_canonical_converge:1474` → `_load_domain_converge_bundle:1775-1842` → `run_convergence_loop(..., inference_rules, domain_spec, node_label)` `:1540-1556` |
| Entry: sweep | `sweep_handlers.py:306-308` → `handle_converge` |
| Entry: HTTP (direct access only) | Router prefix `/v1` (`api/v1/converge.py:83`, mounted without a prefix at `main.py:520`). `POST /v1/converge` `:637` (loop at `:709-717`) loads rules only when `body.domain` is set, after `require_direct_domain_access()` `:666`. `POST /v1/converge/batch` `:752` calls it unconditionally at `:775` (loop at `:835-843`). Both refuse outside local/dev/test (EIE-SEC-03). Rules and hints only; **no `domain_spec`, no `node_label`** (§6). A domainless `POST /v1/converge` loads no rules |
| Rule source | `DomainYamlReader` at `settings.domains_dir` `./domains` (`core/config.py:164`, `main.py:118-121`); `inference_rules_path` (`handlers.py:1860-1893`) or `raw_spec["inference_rules"]` (`:1840`). Published revisions refuse `inference_rules_path` (`domain_yaml_reader.py:209,420`) |
| Publish-time validation | `domain_spec_schema._rules:164-195`: node binding, undeclared fields, `rule_or_model_version`, confidence, priority, domain = tenant, `RuleDefinition.model_validate` |
| Field declarations | `convergence_controller._field_declarations:991-1010` |
| Admission | `_admission:1055-1067`, `_type_defect:1083-1088` (`spec_types.value_defects`); `None` when nothing is declared |
| Request-entity admission | `_admitted_entity:1070-1079`: off-type request facts are held as None |
| Bridge | `InferenceBridge.__init__` `inference_bridge_adapter.py:128-185`; node scoping `_node_labels:427`, `_scope_to_node:439`, `_rules_for_node:462` via `rule_loader.bound_node:41-57` |
| Strict parse | `rule_loader.parse_rules:221-278`: the whole set or nothing; duplicate ids refused. A refused set becomes `STATUS_INVALID` and runs nothing (adapter `:181-183,228-230`) |
| Derivation graph (v2) | `inference_bridge_v2.build_derivation_graph:105-171`; cross-node conflicts dropped `:137-143`; Kahn sort with cycles excluded `:174-222`; cycle targets blocked `_block_cycle_targets:410-437` |
| Condition rules | adapter `_run_condition_rules:306-317` → `rule_engine.infer:288-323` |
| Cascade | `MAX_CASCADE_DEPTH`=3 (`rule_engine.py:16`); each rule fires once; all trigger fields required; missing premise yields nothing (EXISTS excepted) `:173-185,247-285` |
| Operators | total; finite non-bool numerics; CONTAINS on a mapping is a subset match; strings strip+lower (`rule_engine.py:50-62,94-170`) |
| Conflict | per field, higher (priority, confidence) wins; a value already consumed by `working` is not replaced; admission-refused outputs dropped (`rule_engine.py:195-244`) |
| Composition | present facts are never overwritten; winners applied in cascade order (adapter `:336-363`) |
| Provenance | `rule_id`, `rule_version`, `derivation_type`, `inputs`, `input_confidence` (request record input = 1.0, `:105`), `rule_confidence`, `confidence` = min(rule, inputs), `cascade_level` (adapter `:504-524`) |
| Per-pass run over facts only | `convergence_controller.py:642-647`; derived fields enter state as source `"inference"` `:651-676`; retraction when a derivation stops firing `:656-657,885-896` |
| Planner unlock | `build_unlock_index` (`rule_loader.py:332`) at `convergence_controller.py:315-320`; `rank_fields_by_unlock` (`rule_loader.py:423`) in `meta_prompt_planner.py:330-338`; condition-rule unlock credit adapter `:527-550` |
| Response | `inference_context=bridge.describe()` `:765`; per-pass `rules_fired`/`inference_provenance` `:1229-1234`; v2 field-evidence provenance `:1480-1503` |
| Graph-returned inferences | a separate source, `graph_return_channel.handle_graph_inference_result:638` (`chassis_handlers.py:115`), `GRAPH_INFERENCE_SOURCE` (`convergence_controller.py:126`). That is Lane A territory. |

### 3.2 Eight-stage trace of the active owner

| Stage | Trace |
|---|---|
| Intent | Derive declared fields from admitted evidence using the tenant's own versioned rules, with no provider call (O) |
| Implementation | `inference_bridge_adapter.py`, `inference/rule_engine.py`, `inference/rule_loader.py`, `inference_bridge_v2.py` |
| Caller | `run_convergence_loop` from SDK `converge` and the sweep (tenant-serving), and HTTP `/v1/converge` with a domain (direct access, local/dev/test only) (§3.1) |
| Config | cartridge `inference_rules` in `domains/<tenant>/spec.yaml` (published revisions, `current.json`) |
| Contract | `domain_spec_schema._rules`; `docs/contracts/converge/response.v2.md` (`inference_context`, field evidence); contract tests §9 |
| Persistence | none of its own; derived fields ride `convergence_runs` state and the result store (I) |
| Consumer | response → `handlers.admitted_fields:278` → CEG via `packet_router.py`. PlasticOS `material_grade` is `evidenceonly` (`domains/plasticos/spec.yaml:88`), so it informs EIE but does not ride sync rows (`spec_types.py:438-440`) |
| Measurable outcome | `rules_fired`, `inference_provenance`, derived field count, unlock map (O) |

## 4. Callers of the registry (complete census)

| Caller | Evidence | Class |
|---|---|---|
| `tests/services/test_inference_rule_registry.py:5-11` | imports the API and asserts built-ins (5 of 8; rules 5 and 6 never exercised), floor suppression, `load_domain_rules`, `to_dict` | test-only (O) |
| `tests/unit/test_scan72_broad_except.py:177-188` | patches `get_rule`; a raising rule is logged and yields None | test-only (O) |
| `tests/compliance/test_module_reachability.py:112` | `UNREACHABLE_BASELINE` entry; the block says removal "by wiring the module up or deleting it is the point" (`:88-100`) | compliance baseline (O) |
| `tests/e2e/gate_loop/rail.py:2057,2066-2068,2215,2369,2437`, `test_rail_harness.py:71`, `README.md:38-40` | the **string** `infer_geography_from_postal_code`, a CEG-side rule name in the synthneutral TEST_ONLY pack. `rail.py:2066-2068` reproduces the registry's output (West, 0.82). No import. | e2e rig string, not a caller (O). **Retiring the registry must not rename this string**: CEG owns it. |
| `TODO.md:112`, `docs/gap-fixes-sdk-README.md:35`, `docs/campaigns/eie-native-closure-001/e1_census.md:128`, `docs/campaigns/last-mile-11-30-26/lanes/SCAN-72-app-alerts.md:30,66`, Realization I `EVIDENCE_DETAIL.md:8` | documents | doc-only (O) |
| `app/`, `scripts/`, `Makefile`, `.github/`, `config/`, root `*.py` | none | — (O) |

Name collision, not a caller: `inference_bridge_v2.py:234-240` has its own `_RULE_REGISTRY`/`register_rule`. Only tests register into it (`tests/unit/test_corrective_paired_baseline.py:26,37`, `test_eie_native_f06_node_binding.py:275`, `test_audit_typed_state_entry.py:555`, `test_eie_native_e3_derivation_graph.py:66`) (O).

## 5. Rule inventory, classification and eight-stage traces

### 5.1 Registry API (O)

| Symbol | Line | Note |
|---|---|---|
| `InferenceContext` | 30-39 | `tenant_id`, `domain_id`, `pass_number`, `known_fields`, `domain_kb`, `confidence_floor=0.55`. No rule reads `tenant_id`, `domain_id`, `pass_number` or `known_fields` |
| `InferenceResult`, `to_dict` | 42-61 | provenance `"inference"` + `rationale`; no rule version, no input values or confidences |
| `_RULE_REGISTRY` | 66 | **process-global**, not tenant-scoped (B05 hazard if wired) |
| `register_inference_rule` | 69-79 | duplicate name → `ValueError` |
| `get_rule` | 82-89 | `KeyError` listing the available rules |
| `execute_rule` | 92-116 | swallows every exception → None; suppresses below the floor (strict `<`) |
| `load_domain_rules` | 410-426 | reads `domain_kb["inference_rules"]`; **skips** names already present (first registration wins across tenants) |
| `_register_condition_rule` | 429-478 | `eq`/`gt`/`lt`/`contains`; requires `spec["field"]` (`:431`); provenance `"domain_kb"`; writes the global dict directly, bypassing the duplicate check (`:477`) |
| `list_registered_rules` | 481-482 | — |

### 5.2 The eight rules

Stages 3-7 are identical for every rule and are stated once (O):
- **Caller:** none at runtime; tests only (§4).
- **Config:** none, though rules 4-5 read optional `domain_kb` keys that no loader supplies.
- **Contract:** none. No cartridge declares any input or output, except as noted.
- **Persistence:** none.
- **Consumer:** none.

Stage 8 (measurable outcome) is "a derived field admitted for a consumer", and it is **unreachable** for all eight at the baseline.

| # | Rule (`file:line`) | Intent | Inputs (aliases) → output | Conditions, units | Confidence | Domain owner | Current equivalent | Classification |
|---|---|---|---|---|---|---|---|---|
| R1 | `infer_company_size_tier` 124-170 | size tier from headcount or revenue | `employee_count` (`employees`), `annual_revenue_usd` (`revenue`) → `company_size_tier` str | headcount bands <10/<50/<250/<1000; revenue USD fallback <1M/<10M/<100M | 0.90-0.83; revenue 0.70-0.65 | generic firmographic (I) | none live. Inert `employee_range`/`account_segment` (`config/domains/company.yaml:195`, `account.yaml:215`, `config/inference_rules.yaml:30,63`), different vocabulary | **useful-missing, undeclared**: no cartridge declares the output or inputs (O). `"150.5"` makes `int()` fail, so it returns None even with revenue present (`:132-135`) |
| R2 | `infer_email_domain_from_website` 173-190 | email domain from website | `website` (`website_url`) → `email_domain` str | strip scheme, `www.`, path | 0.92 | generic | none. Inert `contact_email_domain` from `contact_email` | **useful-missing, undeclared; overconfident**: a website domain is not evidence of an email domain (I). PlasticOS declares `website`, `email` (`spec.yaml:93-94`) but no `email_domain` |
| R3 | `infer_geography_from_postal_code` 193-219 | US region from ZIP | `postal_code` (`zip_code`) → `region` str | `^\d{5}(-\d{4})?$`; bands <20000 NE, <30000 SE, <50000 MW, <80000 S, else W | 0.82 | **CEG-owned** in the synthneutral pack (`tests/e2e/gate_loop/README.md:38-40`) | CEG rule of the same name; synthneutral EIE cartridge `inference_rules: []` (`tests/e2e/gate_loop/cartridges/synthneutral/spec.yaml:75`) | **duplicate (of a CEG rule) and invalid**: the bands mislabel 30xxx-34xxx (GA/FL → "Midwest") and 50xxx-62xxx (IA/MN/IL → "South") (I). CEG's implementation is U |
| R4 | `infer_facility_tier_from_capacity` 222-252 | facility tier from capacity | `processing_capacity_tons_per_year` (`annual_capacity_tons`) → `facility_tier` | ≤500/≤5 000/≤25 000 **t/year** | 0.87-0.83, 0.88 | PlasticOS cartridge | `tier-1-high-capacity` → `tier` from `capacity_tons_month` ≥ 416.67 **t/month** + grade (`domains/plasticos/spec.yaml:329-338`) | **domain-owned; invalid as written**: undeclared input/output, unit t/year against the cartridge's t/month (`:58-59`), vocabulary micro…large against `tier_1` |
| R5 | `infer_material_grade_from_mfi` 255-288 | polymer grade from MFI | `melt_flow_index` (`mfi`), `material_type` (default `"HDPE"`) → `material_grade` | ≤0.5/≤2.0/≤8.0 **g/10 min** → HD_pipe/blow/injection/fiber | 0.88-0.80; other 0.60 | PlasticOS cartridge | `grade-assignment-hdpe-a/-b` → `material_grade` A/B from `processed_polymers` + `contamination_tolerance` (`spec.yaml:308-327`) | **domain-owned; conflicting**: same output, different premises and vocabulary (HD_* against A/B). It fabricates a premise (defaults the material to HDPE). An explicit `material_type: null` raises, and `execute_rule` swallows it. Cartridge declares `min_mfi`/`max_mfi` (`:52-55`), not `melt_flow_index` |
| R6 | `infer_contamination_tolerance` 291-314 | tolerance label from tier and grade | `facility_tier`, `material_grade` → `contamination_tolerance` str high/low | high if tier ∈ {micro, small} or grade contains fiber/generic | 0.78/0.72 | PlasticOS cartridge | none: in PlasticOS `contamination_tolerance` is an **observed input**, `float`, unit percent (`spec.yaml:56`) | **invalid**: a type violation that `_type_defect` would refuse. It inverts a measured quantity into a label |
| R7 | `infer_icp_fit_score` 317-351 | ICP fit score | five firmographic/plastics fields → `icp_fit_score` float | additive weights 0.30/0.25/0.10/0.10/0.25 | `min(0.55+0.06·n, 0.90)` | **CEG** (scoring and ranking are CEG's: `domains/plasticos/spec.yaml:5-6,14-17,164-167`) | none in EIE; `app/score/score_icp_plastics.py` is also in `UNREACHABLE_BASELINE` | **domain-owned (CEG), out of scope**: scoring relocation is excluded (CAMPAIGN.md) |
| R8 | `infer_buyer_persona` 354-407 | persona from job title | `job_title` (`title`) → `buyer_persona` | substring keyword sets; else `"unknown"` | 0.85/0.83/0.80/0.78; unknown 0.55 | generic CRM contact | inert `contact_level` from `contact_title` (`config/inference_rules.yaml:19`, `contact.yaml:148`) | **unknown/invalid**: undeclared everywhere. Substrings misfire ("coo" ⊂ "coordinator", "ops" ⊂ "shops"). It emits `"unknown"` at 0.55, which passes the 0.55 floor (strict `<`, `:108`), so absence of evidence is reported as a value (L9-UNKNOWN-001) |
| R9 | `load_domain_rules` / `_register_condition_rule` 410-478 | load KB condition rules | `domain_kb.inference_rules[]` → `spec.field` | `eq`/`gt`/`lt`/`contains` | spec or 0.65 | mechanism | cartridge `inference_rules` via `rule_loader` (strict, versioned, node-bound, tenant-scoped) | **duplicate (mechanism)**: its operators are a subset of `rule_loader.Operator` (`:65-78`), its provenance lacks a version, and it writes a process-global registry. It is incompatible with the only KB file: those rules have `name` but no `field`, so `:431` raises `KeyError` (I) |

### 5.3 Other rule surfaces (all inert or out of scope)

| Surface | Rules | Status | Classification |
|---|---|---|---|
| `domains/plasticos/spec.yaml:308-338` (`current.json` = sha256 of the file) | `grade-assignment-hdpe-a`, `-b`, `tier-1-high-capacity` | **live** | the owner for material_grade and tier. Revisions 0.4.0/0.5.0 used fraction thresholds 0.03/0.07; 0.6.0-0.6.3 use percent 3/7 (O) |
| `tests/fixtures/cartridges/freight-carriers/spec.yaml:53-105` | `fleet-class-enterprise`, `fleet-class-regional`, `haul-profile-long`, `hazmat-qualified`, `service-tier-preferred` (cascade) | test-only cartridge | fixture for B04/B05 |
| `tests/e2e/gate_loop/cartridges/synthneutral/spec.yaml:75` | `inference_rules: []` | rail cartridge | CEG owns its region rule |
| `config/inference_rules.yaml:9-83` | `extract_contact_domain`, `derive_contact_full_name`, `derive_contact_level`, `derive_employee_range`, `derive_revenue_range`, `derive_is_public`, `derive_account_mrr`, `derive_account_segment`, `derive_opportunity_risk`, `derive_days_to_close` (Python `logic` strings) | **inert**, no reader (O) | a third rule language. Retire (X05); do not revive (no new rule language) |
| `config/domains/{account,company,contact,opportunity}.yaml` `derivation_rules` + per-field `derived_from` | account `:195,202,206,215,224`; company `:191,195,204,214`; contact `:140,144,148,158`; opportunity `:121,125,129,133` | **inert** (O): `fields:` list shape, read only by `ConvergenceConfig.from_domain_yaml`, which only a test calls | retire or defer with the inert CRM schema. Inconsistencies: `contact_company_name`, `opportunity_stage_normalized` have `derived_from` but no rule; `contact_email_valid` calls an undefined `validate_email_deliverability` |
| `kb/plastics_recycling.yaml:6-140` | `material_grade_from_contamination` (fraction 0.01-0.20 → A+…D), `facility_tier_from_capabilities`, `buyer_class_from_grade_and_volume`, `buyer_class_standard`, `application_class_from_food_grade`, `application_class_industrial`, `mfi_range_from_process` | **inert** (key mismatch, §2) | domain-owned (PlasticOS). Fraction thresholds against the percent field repeat the 0.5.0 defect; premises `food_grade_certified` are CEG-written (`spec.yaml:28`). Route to the PlasticOS owner, do not activate |
| `app/services/simulation_bridge.py:301-380` `_INFERENCE_RULES` | material_grade, facility_tier, buyer_class, quality_tier, application_class | demo; `simulate` is not a runtime action (`main.py:366-369`) | out of scope |
| `app/engines/inference/nary_inference_engine.py` (`_register_default_rules` ≥ `:186`) | `shared_grade_buyer_path`, `tier_grade_compatibility` | staged | excluded (X04) |
| `app/engines/inference/grade_engine.py` | `classify`, `load_grade_definitions` | exported by `inference/__init__.py`, no app caller (O) | out of this lane's delta; recorded |

## 6. Live-path findings inside Lane B

| ID | Finding | Evidence | Label | Disposition |
|---|---|---|---|---|
| B-ADM | **Direct-access path defect.** HTTP `POST /v1/converge` and `/v1/converge/batch` load a tenant's cartridge rules (`converge.py:671-677` via `_discovery_snapshot` / `_load_domain_convergence_context`) but call `run_convergence_loop` without `domain_spec` or `node_label` (`:709-717`, `:835-843`). With no declarations, `_admission` returns None (`convergence_controller.py:1055-1058`): derived values are **not type-checked**, request facts are not admitted, and multi-node rules run unscoped. The rule-loading branch sits behind `require_direct_domain_access()` (`:666`, `:775`), so it runs only in local/dev/test (EIE-SEC-03, `app/core/auth.py:49`). Tenant-serving deployments refuse it with 403, so there is no tenant impact | O for the arguments, `_admission` and the gate; I for the consequence | **complete, D3 priority P3 (low)**. Rationale: a two-argument fix (pass the resolved `domain_spec` and `node_label`, as `handlers._run_canonical_converge` already does) that removes a divergence between the developer HTTP path and the SDK path, where cartridge authors test rules. It is not deferred because the fix is smaller than its tracking cost. It is not raised because no tenant reaches it. B03(c)/B05 cover it |
| B-V2 | `inference_bridge_v2._collect_edges_from_node` returns no edges unless `properties` is a dict (`inference_bridge_v2.py:84-86`). Native cartridges use lists, so the derivation graph is empty for every published cartridge (pinned by `tests/unit/test_eie_native_e3_derivation_graph.py:207`). No production code calls v2 `register_rule`, so any named rule would be NO_RULE | O | **defer**: record and keep the pinning test. Completing it would make `derived_from` a second rule dialect beside cartridge `inference_rules`, which the pack forbids (no new rule language) |
| B-V2b | `inference_bridge_v2.InferenceResult.get_live_field_map_patches` (`:299-311`) imports `from field_classifier import …`, a non-package path; it has no caller | O; would fail if called (I) | **retire** the method with B-V2 or fix the import; no behavior today |
| B-KB | `KBResolver` indexes `inferencerules`; the only KB file uses `inference_rules` (§2) | O | **retire** the KB rule block (X05) or route it to the PlasticOS owner. Do not fix the key: that would activate fraction-threshold rules that contradict the live percent rules |

## 7. Disposition and proposed deltas

| ID | Candidate | Disposition | Owner / predecessor |
|---|---|---|---|
| B-R | `inference_rule_registry.py` (R1-R9) | **retire (X05)** after reconciliation: no runtime caller; no rule admissible against a live cartridge; R9 is superseded by the strict cartridge loader | EIE; no predecessor (no open PR touches it, [`BC_OVERLAP.md`](BC_OVERLAP.md)) |
| B-R4/R5/R6 | PlasticOS-flavoured rules | **relocate as proposals only** to the PlasticOS cartridge owner (operator / IB-Odoo_19 cartridge review via `docs/runbooks/native-domain-publication.md`). Not as written: R4 needs a t/month restatement, R5 needs declared MFI premises and the A/B vocabulary, R6 is withdrawn | PlasticOS cartridge owner; EIE embeds nothing |
| B-R3 | region from postal code | **retire in EIE**; CEG owns its rule (synthneutral pack). Report the band defect to CEG through the CTO (read-only peer) | CEG |
| B-R7 | ICP score | **out of scope** (scoring relocation excluded); retire with the registry | CEG |
| B-R1/R2/R8 | generic firmographic/contact rules | **defer**: admissible only if a cartridge declares the output. No live cartridge does, and declaring CRM fields is excluded (CRM adapters). R2 and R8 also need correction (confidence, substring matching) before any re-proposal | cartridge owner of a future CRM cartridge |
| B-INERT | `config/inference_rules.yaml`, `config/domains/*.yaml` `derivation_rules`, `kb/plastics_recycling.yaml` `inference_rules` | **retire (X05)**; no reader; three rule dialects | EIE (KB content: PlasticOS owner) |
| B-ADM | HTTP `/v1/converge` (direct access, local/dev/test) without admission | **complete, D3 priority P3**; no tenant impact | EIE; overlaps Lane D (admission semantics) only, see [`BC_OVERLAP.md`](BC_OVERLAP.md) |
| B-V2 | empty native derivation graph | **defer** | EIE |

### 7.1 Reconciliation before retiring B-R (must hold before deletion)

1. **Callers:** delete `tests/services/test_inference_rule_registry.py`. Adjust `tests/unit/test_scan72_broad_except.py:177-188` to drop the registry case. The SCAN-72 broad-except policy is then pinned on the remaining sites, so check that this test file still covers them.
2. **Compliance:** remove `app.services.inference_rule_registry` from `UNREACHABLE_BASELINE` (`test_module_reachability.py:112`). That removal is the stated intent of the shrink-only list.
3. **Rail:** leave every `infer_geography_from_postal_code` string in `tests/e2e/gate_loop/**`. It names CEG's rule, not this module.
4. **Docs:** update `TODO.md:112`, `docs/gap-fixes-sdk-README.md:35`. Campaign records stay as historical evidence (L9-REVISION-001).
5. **Contracts:** no `docs/contracts/**` file names the registry (O, repo-wide grep). No consumer contract changes.

### 7.2 Exact proposed delta for D3 (nothing implemented)

| Candidate | Files : symbols | Stores | Config keys | Contracts | Fixtures |
|---|---|---|---|---|---|
| B-R retire | delete `app/services/inference_rule_registry.py` (all symbols in §5.1); `tests/services/test_inference_rule_registry.py`; `tests/unit/test_scan72_broad_except.py` registry case; `tests/compliance/test_module_reachability.py` `UNREACHABLE_BASELINE`; `TODO.md`, `docs/gap-fixes-sdk-README.md` | none | none | none | none |
| B-INERT retire | delete `config/inference_rules.yaml`; delete `derivation_rules` blocks in `config/domains/*.yaml` (or the files, if Lane D / CRM census finds no reader of the rest); remove `inference_rules:` block from `kb/plastics_recycling.yaml` and the dead `inferencerules` branch in `app/services/kb_resolver.py:103-106,212` (`KBIndex.inference_rules`) | none | none | none | none. `tests/contracts/test_native_yaml_integrity.py:195-212` exercises `ConvergenceConfig.from_domain_yaml` on a `tmp_path` copy, not the repository files (O), so it is unaffected |
| B-ADM | `app/api/v1/converge.py` `converge_single` (`:637-717`) and the batch route (`:752-843`): pass `domain_spec` and `node_label` to `run_convergence_loop`; `_discovery_snapshot` already returns the spec (`:495-535`) | none | none | `docs/contracts/converge/response.v2.md` unchanged; HTTP converge behavior for off-type derivations changes from "kept" to "refused" | freight-carriers + PlasticOS fixtures (B03, B05) |

Rejected alternatives:
- Activating the registry through `load_domain_rules`: a process-global, unversioned second rule mechanism.
- Fixing the `kb_resolver` key: it activates contradicting fraction thresholds.
- Completing v2 `derived_from` edges: a second rule dialect.
- Moving R7 into EIE: scoring relocation is excluded.

## 8. B01-B06 executable specifications (frozen before any candidate result)

### 8.1 Frozen harness

| Item | Frozen value |
|---|---|
| Baseline SHA | `1a639d173e5815e9d55bbf76c4cb07e2225eb298` |
| Harness | `run_convergence_loop` with a **counting scripted enricher** (the `enricher` parameter, `convergence_controller.py:545-547`) that returns a fixed per-pass field set and counts invocations. Inference runs on the real `InferenceBridge`. A second harness drives HTTP `POST /v1/converge` with `domain` set through `TestClient`, with `L9_ENVIRONMENT=test` (the direct-access posture) and the same enricher patched in, for B-ADM. |
| Provider calls | The scripted enricher is the only provider seam. "Extra calls" = enricher invocations(candidate) − enricher invocations(baseline). Frozen threshold: **0**. |
| Cartridges | `domains/plasticos/spec.yaml` at `current.json` sha `55e337…` (Facility); `tests/fixtures/cartridges/freight-carriers/spec.yaml` (Carrier + Lane); a frozen two-rule cyclic fixture `B04-cycle` (rule X: `a` → `b`, rule Y: `b` → `a`) and a duplicate-id fixture `B04-dup` (two rules, same `rule_id`), defined in the test module at D4 |
| Oracle | For each entity: the expected derived fields with value, `rule_id`, `rule_version`, `cascade_level` and confidence = min(rule confidence, input confidences), or "not derived". The oracle is computed by hand from the cartridge text, not by running the engine. |
| Metrics | `derived_valid`, `derived_invalid`, `enricher_calls`, `rules_fired`, provenance completeness (all of `rule_id`, `rule_version`, `inputs`, `input_confidence`, `confidence`, `cascade_level` present), `type_refused` count, determinism (byte-equal `inference_context` across 3 runs) |

### 8.2 Rows

| ID | Witness | Expected outcome | Frozen threshold |
|---|---|---|---|
| B01 | PlasticOS Facility with `processed_polymers=[{code: HDPE}]`, `contamination_tolerance=2.5`, `capacity_tons_month=500` (all premises present). Equivalent freight-carriers Carrier with `power_units=600`, `on_time_pct=0.97`. **A candidate rule enters B01 only if D3 admits one;** at the baseline, no registry rule qualifies (§5.2). | Correct admitted output and provenance; zero extra calls | PlasticOS: `material_grade=A` (0.92, level 0) and `tier=tier_1` (min(0.90, 0.92) = 0.90, level 1). Carrier: `fleet_class=enterprise`, `service_tier=preferred` (level 1). Provenance completeness 100%. `enricher_calls` equal to baseline. |
| B02 | Same Facility with `contamination_tolerance` absent; then present but refused by admission (string `"low"`) | No derived descendant contamination | No `material_grade`, no `tier` (descendant). `derived_invalid` = 0. With the refused input, `_admitted_entity` holds it as None and nothing derives (`convergence_controller.py:1070-1079`). |
| B03 | (a) `contamination_tolerance=3` with a second scripted source asserting `material_grade=B` while the rule derives A; (b) `contamination_tolerance="2.5%"` (wrong type); (c) a candidate rule emitting a string into a float field (the R6 shape) on the SDK path **and** the HTTP path | Fail closed under the existing policy | (a) The present fact is not overwritten (adapter `:336-363`); a rule never replaces an observed value. (b) No derivation; `type_refused` or None per the existing `_type_defect`. (c) SDK path: the output is refused (`type_refused` ≥ 1, field absent). HTTP path: **baseline** expected to keep it (B-ADM defect, I); candidate B-ADM must refuse it. The B-ADM threshold is that HTTP output equals SDK output field for field. |
| B04 | `B04-dup` cartridge; `B04-cycle` cartridge with `a` present | No duplicate or unbounded derivation | `B04-dup`: the whole set is refused (`STATUS_INVALID`), 0 rules fire. `B04-cycle`: each rule fires at most once, cascade ≤ `MAX_CASCADE_DEPTH` 3, `b` derived once, `a` not overwritten, run terminates. |
| B05 | Run freight-carriers and PlasticOS in the same process, interleaved, with each other's evidence (Carrier fields on a Facility request and vice versa); multi-node freight request with `node_label=Lane` | No domain leakage | 0 fields derived from the other cartridge's rules (`tests/contracts/test_cross_cartridge_runtime_contract.py` semantics). Lane request fires 0 Carrier rules. No process-global state changes between runs (bridge per request). Any candidate that introduces a module-level registry fails B05. |
| B06 | Paired: (equivalent) a candidate rule equal in output to an existing cartridge rule, e.g. R5 against `grade-assignment-hdpe-a`; (novel) a candidate rule whose output no cartridge rule produces, on the same evidence | Incremental correct inference or no activation | Equivalent: `derived_valid`(cand) = base and no conflicting value (a candidate disagreeing with the cartridge on any case is rejected). Novel: accepted only if `derived_valid`(cand) ≥ base + 1 across the frozen 8-entity corpus (4 Facility, 4 Carrier) with `derived_invalid` = 0 and 0 extra calls. Otherwise X05 (no activation). |

Determinism holds across all rows: three runs give a byte-equal `inference_context`.

## 9. Tests in scope (inventory)

Registry:
- `tests/services/test_inference_rule_registry.py`
- `tests/unit/test_scan72_broad_except.py:177`

Active owner:
- `tests/test_inference_bridge_adapter.py`
- `tests/test_rule_engine.py`
- `tests/test_rule_loader.py`
- `tests/test_grade_engine.py`
- `tests/test_pr20_import_fix.py`
- `tests/contracts/test_eie_native_closure_l1_inference_contract.py` (C1-C6)
- `tests/contracts/test_eie_native_closure_l1_f06_contract.py`
- `tests/contracts/test_converge_node_binding_contract.py`
- `tests/contracts/test_cross_cartridge_runtime_contract.py`
- `tests/contracts/test_cartridge_classification_contract.py`
- `tests/contracts/test_cartridge_resolution_contract.py`
- `tests/contracts/test_native_yaml_integrity.py:199-210`
- `tests/contracts/test_retired_surfaces.py:46-52`
- `tests/contracts/tier2/test_convergence_unlock_map_contract.py`
- `tests/contracts/tier2/test_scan72_domain_path_contract.py`
- `tests/integration/test_convergence_e2e.py`
- `tests/test_convergence_controller.py`
- `tests/unit/test_audit_typed_state_entry.py`
- `tests/unit/test_converge_domain_context.py`
- `tests/unit/test_corrective_paired_baseline.py`
- `tests/unit/test_eie_native_e2_contains_mapping.py`
- `tests/unit/test_eie_native_e2_numeric_finite.py`
- `tests/unit/test_eie_native_e3_derivation_graph.py`
- `tests/unit/test_eie_native_f06_node_binding.py`
- `tests/unit/test_eie_native_f06_plasticos_characterization.py`
- `tests/unit/test_eie_native_f06_spec_contract.py`
- `tests/unit/test_f06_converge_node_wiring.py`
- `tests/unit/test_inference_bridge_v2_logging.py`
- `tests/unit/test_scan72_domain_paths.py`
- `tests/e2e/gate_loop/rail.py`, `test_rail_harness.py` (CEG region rule, P22/P27/P30)

Gap: no test covers admission on the direct-access HTTP converge route (B-ADM).

## 10. Residuals and unknowns

- **U:** CEG's `infer_geography_from_postal_code` implementation. It is not in this repository, and whether it shares the band defect is unknown.
- **U:** whether any external operator script imports the registry outside this repository. Inside the repository: none.
- **I:** the B-ADM consequence (off-type derived values kept on direct-access HTTP converge) is inferred from the missing arguments and `_admission`. B03(c) at D4 measures it. It applies only in local/dev/test (EIE-SEC-03).
- Proposed CTO-QUESTION for D3: may B-R4/R5 be sent to the PlasticOS cartridge owner as rule proposals, or are they withdrawn with the registry?

> **2026-12-19 correction (additive).** Row R4 cites `tier-1-high-capacity` as `capacity_tons_month` >= 416.67 **t/month**. That was the unit of PlasticOS 0.6.0 to 0.6.3. From 0.6.4 the property is US short tons per month and 416.67 means 5000 short tons per year / 12, by operator decision: `docs/adr/ADR-013-capacity-unit-short-tons.md`.

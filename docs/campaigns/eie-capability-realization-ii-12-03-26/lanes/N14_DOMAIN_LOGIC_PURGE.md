# N14 — Domain-logic purge: EIE is a generic engine

| Field | Value |
|---|---|
| Lane | N14, contract `eie-n14`, branch `agent/eie/n14-domain-logic-purge` |
| Authority | Operator decision D14 (2026-12-03 ~15:00 EST): "remove from EIE which should have no domain logic in its codebase — that gets loaded from the domain spec — the inference engine must be generic." CTO ASSIGN N14. |
| Baseline | EIE `origin/main` `7c82e2ee5dc01f8e9b84a0f3f0eb55544510d1ff` (after #529) |
| Evidence base | [`B_INFERENCE_RULES.md`](B_INFERENCE_RULES.md) §5-§7 (rule classification, B-R reconciliation §7.1); domain-owner issues cryptoxdog/IB-Odoo_19 #729 (R4), #730 (R5), #731 (R6), #732 (KB rules) |
| Governing projection | `l9.projection/coding-agent-execution@1`, bundle `acbd296b0714`, ADMITTED_AND_CURRENT. Invariants applied: L9-OWNER-001 (a rule has one owner, its cartridge), L9-AUTH-002, L9-UNKNOWN-001 |
| Constraints | No change to `domains/plasticos` or to any response contract. Retirements are justified by X05 (no metric changes). `app/services/enrichment/*` belongs to P1 (only domain literals may be removed there). `outcome_delegator`, the events model and `data_hygiene` belong to R2-RET. |

Classes:
- **(a)** Domain logic in engine code: a rule, threshold, vocabulary, scoring formula, or polymer/plastics branch.
- **(b)** A generic mechanism whose docstring, comment or example only mentions the domain.
- **(c)** Test fixture or published cartridge data.

Labels: **O** observed at the baseline, **I** inferred.

## 1. Census

Method:
- `git grep -i -E "plastic|hdpe|polymer|recycl|facility_tier|material_grade" -- app config kb`.
- Then an AST scan of every string constant under `app/`, excluding comments and docstrings, with a wider vocabulary: resin, polymer codes, MFI/melt flow, contamination, regrind, bale, pellet, flake, food grade, SQF, ISCC.

The AST scan is the guard's method (§4). `config/` has no hit. `kb/` has one file.

| File (hits) | What the hits are | Class | Disposition |
|---|---|---|---|
| `app/services/inference_rule_registry.py` (19) | 8 hard-coded rules (R1-R8) + KB condition generator (R9); plastics thresholds and vocabularies | (a) | **removed** (B-R §7.1): no runtime caller (O); test-only importers reconciled |
| `app/score/score_icp_plastics.py` (17) | plastics ICP: HDPE criteria, contamination tolerances, facility tiers | (a) | **removed**: in `UNREACHABLE_BASELINE`, no importer (O); scoring is CEG's (ADR-010, INV-8) |
| `app/engines/inference/grade_engine.py` (1) | grade-envelope classifier reading `material_grades`, emitting tier/application_class/quality_tier | (a) | **removed**: only re-exported by `inference/__init__.py`, no app caller (O). Cartridge `inference_rules` cover classification |
| `app/engines/inference/nary_inference_engine.py` (6) | default n-ary rules `shared_grade_buyer_path`, `tier_grade_compatibility` (facility / material_grade / buyer relations) | (a) | **removed** the defaults: the engine starts empty and stays staged and unwired (X04 holds). Docstring example (`HDPE-2`) is (b) |
| `kb/plastics_recycling.yaml` (14) | 7 plastics rules, never read (`KBResolver` reads `inferencerules`) | (a) | **removed**, now IB-Odoo_19#732. `kb/README.md` keeps the directory for `Dockerfile`/`Dockerfile.prod` `COPY kb/` (protected files untouched) |
| `config/inference_rules.yaml` (CRM rules; 0 plastics hits) | 10 CRM derivation rules as Python `logic` strings; no reader anywhere (O) | (a) | **removed** (B-INERT; a fourth rule dialect) |
| `app/services/kb_resolver.py` (20) | `inferencerules` index and rule injection (dead, B-INERT); KB index keyed by `polymertype` with `material_grades`, `recycling_rules`, `contaminationprofiles`; entity hint `"polymer"` | (a) live loader | **rules removed** (`total_rules` is a constant 0 for the health contract). **Index vocabulary kept, allowlisted temporarily until N15** (CTO ANSWER N14-Q2): N15 adds generic health fields additively and deprecates `kb_polymers`/`kb_grades` under a versioned contract note |
| `app/engines/polymer_capability.py` (28) | `shape_graph_fields` branches on `domain == "plasticos"` and reshapes `processed_polymers` profiles into CEG PROCESSES lines | (a) **live** | **kept, allowlisted temporarily until N15** (CTO ANSWER N14-Q1): live on the converge graph-sync path (`handlers.py:1614`), pinned by 8 test files. N15 adds a declarative line-shaping grammar to the domain spec, moves the shaping into the plasticos cartridge by reviewed native publication, and deletes this module |
| `app/services/simulation_bridge.py` (47) | `_INFERENCE_RULES` + 5 `_infer_*` functions; seeded polymer data `:205`; field hints `:275-295`; HDPE default query profile; plastics company list | (a) demo | **unchanged in #531, allowlisted until its retirement PR** (CTO ruling 2026-12-03 22:35Z): the file is at its `origin/main` bytes. It is not a runtime action (PREVIEW-01). The retirement PR (from main right after #531 merges) deletes it, `handle_simulate`, `scripts/run_simulation_demo.py`, the `.coveragerc` omit, the `audit-pr-review.yml` entry, the allowlist entry and its tests |
| `app/services/prompt_builder.py` (1) | system-prompt example `"Industry": "Plastics Recycling"`, sent to the provider on **every** request (O); hard-coded `model="sonar-reasoning"` default | (b), leaking | **neutralized**: example field is `"<field_name>"`; `model=None` means `settings.perplexity_model` (same default value, so the request is byte-equal at default config, I) |
| `app/engines/field_classifier.py` (7) | commented example cartridge (`# domain: "plastics_recycling"`) | (b) | left (comments) |
| `app/engines/inference_bridge_v2.py` (10) | commented example spec | (b) | left (comments) |
| `app/engines/inference/rule_loader.py` (6) | docstring example rules | (b) | left |
| `app/engines/handlers.py` (3) | docstring/comment naming PlasticOS 0.6.3 lines; the `polymer_capability` import | (b) + caller | left; the caller is N14-Q1 |
| `app/engines/packet_router.py` (2), `spec_types.py` (1), `domain_spec_schema.py` (1), `inference_bridge_adapter.py` (1), `core/config.py` (2), `services/validation_engine.py` (1) | docstrings/comments citing PlasticOS as an example | (b) | left |
| `app/models/schemas.py` (2) | comment example; `kb_polymers` health field | (b) + contract | left: response contract (N14-Q2) |
| `app/main.py` (1) | `kb_polymers=` health keyword | contract | left (N14-Q2) |
| `app/score/__init__.py` (1) | docstring line naming `score_icp_plastics` | (b) | line removed with the module |
| `app/services/enrichment/kb_resolver.py` (1), `waterfall_engine.py` (1) | docstring example `"plastics"` | (b) | left: P1 owns these files; docstring only, no literal |
| `app/services/enrichment/README.md` (17) | documentation | (b) | left: P1 owns |
| `domains/plasticos/**`, `tests/fixtures/**`, `tests/e2e/gate_loop/cartridges/**`, contract example JSON (`contracts/converge_response.json`, `docs/contracts/api/openapi.yaml` `kb_files_consulted` example) | published cartridge, fixtures, examples | (c) | left |
| `config/domains/{account,company,contact,opportunity}.yaml` `derivation_rules` | CRM derivation logic as Python strings; read only by `ConvergenceConfig.from_domain_yaml`, which only a test calls (B §5.3) | (a), inert, CRM domain | **not removed in N14**: CRM files are excluded from this campaign (CRM adapters). Recorded residual for the CRM owner |

## 2. Callers reconciled

| Removed symbol | Callers before | After |
|---|---|---|
| `inference_rule_registry` | `tests/services/test_inference_rule_registry.py` (deleted); `tests/unit/test_scan72_broad_except.py` registry case (removed; its SCAN-72 site left with the module); `UNREACHABLE_BASELINE` entry (removed); rail strings `infer_geography_from_postal_code` | rail strings **unchanged**: they name CEG's rule, not this module |
| `score_icp_plastics` | `UNREACHABLE_BASELINE` entry; `app/score/__init__.py` docstring | both removed |
| `grade_engine` | `app/engines/inference/__init__.py` exports; `tests/test_grade_engine.py`; `.pre-commit-config.yaml` test list | exports and list entry removed; test deleted |
| `NAryInferenceEngine._register_default_rules` | constructor only | engine starts empty |
| `KBIndex.inference_rules`, `resolve(confidence_threshold=)` | `resolve` rule selection; no external caller passed the threshold (O) | removed; `total_rules` returns 0 (health contract); new test pins that KB rules are never injected |
| `kb/plastics_recycling.yaml`, `config/inference_rules.yaml` | no reader (O); `tools/validate_kb_rules.py` passes an empty `kb/` (its docstring: "No kb/ directory passes") | removed |

Documents updated: `AGENTS.md` (append-only 2026-12-03 correction), `TODO.md:112,350`, `docs/ARCHITECTURE.md:64`, `docs/gap-fixes-sdk-README.md:35`. Historical audits, plans and campaign records (`docs/AUDIT-2026-03-31.md`, `docs/File Build Plan.md`, `tests/test suite.md`, `reports/…`, `docs/campaigns/**`) stay as dated evidence (L9-REVISION-001).

## 3. What did not change

- No change to `domains/plasticos/**` or to any response contract. `/api/v1/health` keeps `kb_polymers`/`kb_grades`/`kb_rules`, and `kb_rules` was already 0 in production because the KB had no readable rules (I).
- No live behavior changed except the provider system-prompt example text (§1, `prompt_builder`). No metric changed (X05).
- Realization I paths (sweep, corrective retrieval, schema publication) and `app/core/sonar_clamp.py` are untouched.
- N-ary stays staged and unwired (X04).

## 4. Guard

`tests/contracts/test_no_domain_vocabulary.py` runs in `make test-fast` on every PR.

**Python under `app/`.** It checks every string the code can build from constants:
- literals;
- `+` concatenation of constants;
- implicit concatenation;
- f-string constant parts (`f"HD{x}PE"` reads as `"HDPE"`);
- `"".join` of a constant list or tuple.

Comments and docstrings are not counted, so (b) examples stay legal.

**Data files (`*.yaml`, `*.yml`, `*.json`) under `app/`, `kb/` and `config/`.**
- `KBResolver` loads `kb/` at startup and the engine reads `config/`.
- Every parsed key and string value is checked.
- A file that does not parse is checked as raw text (fail closed).
- `config/domains/*` CRM files hold no guard vocabulary today.

This closes the audit's bypass finding: constant `+`, implicit concatenation, f-string constant parts, and engine data files. A self-test shows that restoring either retired rule file fails the guard.

**Grade labels.** `A+`/`B+` are matched exactly. Plain letters cannot be told from ordinary strings by inspection (recorded limitation).

**Allowlist.** Shrink-only; a stale entry fails the test.
- `polymer_capability.py`: temporary until N15.
- `kb_resolver.py`: temporary until N15.
- `simulation_bridge.py`: temporary until its retirement PR.

## 5. Questions answered (CTO ANSWER, 2026-12-03)

| ID | Answer | Applied |
|---|---|---|
| N14-Q1 | keep `polymer_capability` allowlisted, temporary until lane N15 (line-shaping grammar in the domain spec; shaping moves into the plasticos cartridge; module deleted) | allowlist entry |
| N14-Q2 | keep `kb_resolver` allowlisted, temporary until N15 (generic health fields added; domain-named ones deprecated under a versioned contract note) | allowlist entry |
| N14-Q3 | retire `simulation_bridge` under X05, as a **separate PR from main right after #531 merges** (CTO rulings 2026-12-03, route revision and 22:35Z). The retirement touches files outside #531's scope (`handlers.py`, `main.py`, `orchestration_layer.py`, `scripts/run_simulation_demo.py`, `.coveragerc`, `audit-pr-review.yml`, two contract tests) | `simulation_bridge.py` and `tests/test_simulation_bridge.py` restored to `origin/main` bytes in #531; allowlisted; retirement held on local branch `agent/eie/n14-q3-simulation-retire` |
| N14-Q4 | do not waive or weaken the coverage gate, and do not touch `.coveragerc`; keep the fix inside #531's scope | see below |

**N14-Q4 evidence.**
- At `e0e85fa` and `182e358` the SonarCloud job downloaded `coverage-pr-fast`. Its log reads "Artifact download completed successfully" and "Parsing report '…/coverage.xml'". The "coverage.xml from the Test Suite job is missing" line is the guard script's own source being echoed, not an executed error. **The artifact was present.**
- The gate read 11.1% (3 of 27 new executable lines). The 24 uncovered lines were #531's new lines in `app/services/simulation_bridge.py`, which `.coveragerc` omits from measurement.
- Fix (CTO ruling 22:35Z): #531 no longer changes `simulation_bridge.py`. Its remaining new executable lines in `app/` are `kb_resolver.py` (2/2) and `prompt_builder.py` (1/1), all covered by `tests/unit/test_n14_generic_engine.py` in the PR-fast selection.

## 6. Validation

| Check | Result |
|---|---|
| `make check` (ruff, T20, format, mypy strict, ratchet) | PASS |
| `make test-fast` | PASS: tests=4914, passed=4911, skipped=3 |
| Full suite (`make test`) | NOT RUN (chat gate); CI runs it |

## 7. Follow-up: simulation-demo retirement (after #531)

Per the CTO ruling of 2026-12-03 22:35Z, step 5, this follow-up PR from `main` (after #531 at `7a17210` and P1 #532 at `6b1e480`) deletes:
- `app/services/simulation_bridge.py`;
- `handlers.handle_simulate` and its import;
- `scripts/run_simulation_demo.py`;
- the demo's own test module;
- the `.coveragerc` omit, the `.pre-commit-config.yaml` list entry and the `audit-pr-review.yml` legacy-baseline entry;
- the guard allowlist entry;
- the cartridge-resolution contract's `simulate` case;
- the clamp contract's simulation egress pin.

The clamp contract's "unclamped egress keeps the caller's own model" case now calls `query_perplexity` directly, and the demo leaves its `query_perplexity` caller set.

Comments naming the demo are updated in `handlers.py`, `orchestration_layer.py`, `main.py`, `prompt_builder.py`, the prompt-envelope contract docstring, `TODO.md` and the N14 unit-module docstring. `AGENTS.md` gets an append-only follow-up correction.

PREVIEW-01 is unchanged: `simulate` is not a runtime action. X05 applies, so no metric changes. The guard allowlist now holds only the two N15 entries.

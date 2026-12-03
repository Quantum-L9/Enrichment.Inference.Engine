# Phase 0 — rebind and freeze (EIE capability realization)

Lane `eie-phase0`, campaign `eie-capability-realization`. Operator decision D2=A
(2026-12-03): Phase 0 only. This document is read-only investigation output. It
changes no product code, flag, provider call, spend or deployment, and it
authorizes no Lane 1-3 execution.

## 0. Bindings

| Item | Value |
|---|---|
| EIE `origin/main` (fetched 2026-12-03T03:58Z, `git ls-remote`) | `9804a499dc0c9278a6979819d313a8974e965978` |
| Pack audit baseline | `9804a499dc0c9278a6979819d313a8974e965978` |
| Commits `9804a49..origin/main` | **0** (`git log --oneline 9804a49..origin/main` is empty; `git diff` is empty) |
| Campaign pack source | PR #503, branch `docs/eie-capability-realization-campaign`, head `1c0c33deb0` (not on main) |
| `Quantum-L9/.github` authority checkout | `acbd296b0714d83000e4262c737e4aa34ace32d3` (non-shallow, HEAD == origin/main) |
| Coding-agent projection | `l9.projection/coding-agent-execution@1`, bundle `f8e44d1536cb`, `ADMITTED_AND_CURRENT` |
| Constellation.Gate (read-only) | `main` `142dec4950be30e152dfa15211c6620e6993fc1a` (2026-12-02) |
| Cognitive.Engine.Graphs (read-only) | `main` `1e2df8830a0d557f3dcf914e1103acbfefdf1a52` (2026-12-02) |

Because main did not move, every rebind row below is a check that the pack's
citation resolves at `9804a49`. A row is **unchanged** when the cited path and
lines hold the cited symbol. It is **miscited** when the code exists at
`9804a49` but at a path or line the pack did not name. It is **missing** when the
code is not there. No row is **changed** or **moved** by a commit, because there
are no commits. All paths are EIE paths at `9804a49` unless prefixed `Gate:` or
`CEG:`.

## 1. Rebind: pack citations vs current main

### 1.1 Lane 1 — Sweep activation

| Pack citation | Status | Evidence at current main |
|---|---|---|
| `docs/contracts/enrichment-sweep.md` (intent) | unchanged | 263 lines; scope §1 at 8-32, settings §2 at 45-60 |
| `app/engines/enrichment_sweep.py` | unchanged | 721 lines; `ASSESS_ACTION = "health-assess"` :64, `reservation_estimate` :114-116, `actual_cost` (unknown spend charges the estimate) :119-124, `SweepRunner` :481, completed-only counting :655-662 |
| "sweep handlers" | unchanged (pack gave no path) | `app/engines/sweep_handlers.py`: `_require_enabled` :323-327, `handle_enrichment_sweep` :330, `handle_enrichment_sweep_results` :421, `_gate_assess` :295-302, `_canonical_converge` :305-308 |
| `services/sweep_store.py` | **miscited** | Real path is `app/services/sweep_store.py`; `PgSweepStore.reserve` :254-272, `settle` :274-285, `close_stale_sweeps` :361 |
| `app/main.py:237-249` "conditional registration" | unchanged lines, **wording corrected** | `advertised_actions` :237-249 makes *advertisement* conditional. *Registration* is unconditional: `app/engines/orchestration_layer.py:55-56` and `app/engines/handlers.py:2024-2033` register both handlers, `RUNTIME_ALLOWED_ACTIONS` lists both (`app/main.py:370-382`), and the handlers refuse with `disabled` while the flag is off (`sweep_handlers.py:323-327`) |
| `app/main.py:228-249` advertised set | unchanged | `SWEEP_ACTIONS` :225, `ADVERTISED_ACTIONS` :228-234 |
| Config: flag false, $5, 500, 72h, page 50 | unchanged | `app/core/config.py:168-172` |
| `sweep_budget_ledger` atomic reservation | unchanged | `app/services/pg_models.py:291-300` (`SweepBudgetLedger`); conditional `UPDATE ... WHERE spent+reserved+amount <= cap` at `sweep_store.py:262-271`; migration `migrations/versions/004_enrichment_sweep.py` |
| Stale recovery | unchanged | `start_stale_sweep_poll` `sweep_handlers.py:208`, started from `init_sweep` :152; `close_stale_sweeps` :266 |
| "Gate must own both sweep actions"; rejection can affect converge | unchanged in EIE; **pack premise outdated in Gate** | EIE docstring `app/main.py:238-246`. Gate now owns both (see 3.1). EIE's own contract still says Gate routing is "not in this repository (Gate #43)" (`enrichment-sweep.md:30-32`), which is true of EIE but no longer describes Gate |

### 1.2 Lane 2 — Corrective retrieval consolidation

| Pack citation | Status | Evidence at current main |
|---|---|---|
| `app/engines/convergence/corrective_retrieval.py` | unchanged | 291 lines; `CorrectiveTarget` :52, `CorrectiveState` :73, `extract_corrective_targets` :140, `should_apply_corrective` (pass ≥ 2 and flag) :194-201, `apply_corrective_override` :203, `consume_corrective_override` :230, `build_corrective_state_for_next_pass` :255 |
| "no runtime importer identified" | unchanged | `grep` over `app/` finds no import of the module or its symbols outside the module itself; the only importer is `tests/engines/convergence/test_corrective_retrieval.py:8` |
| Corrective flag false | unchanged | `app/engines/convergence/convergence_config.py:42`; runtime builds `ConvergenceConfig(max_passes=...)` only (`app/engines/handlers.py:1519`) and the controller defaults the rest (`convergence_controller.py:298`) |
| `app/engines/convergence/convergence_controller.py:389-443` | **miscited** | Real path is `app/engines/convergence_controller.py` (1592 lines). Lines 389-443 hold the cited code: graph-target claim :389-401, `planner.plan_pass` :403-425, unlock reorder :428-443 |
| `_claim_graph_targets` | unchanged | `convergence_controller.py:882-900`; calls `GraphReturnChannel.claim_for_entity` (`app/services/graph_return_channel.py:442`) |
| MetaPromptPlanner receives known/unknown, confidence, required/deciding/withheld | unchanged | `app/engines/meta_prompt_planner.py:50` class, `plan_pass` :129; arguments at `convergence_controller.py:410-425` |
| unlock map only reorders | unchanged | comment and call `convergence_controller.py:428-436`; `prioritize_search_targets` `app/engines/inference_bridge_v2.py:617` |
| `_corrective_targets` legacy metadata | unchanged | used only inside `corrective_retrieval.py` |
| `docs/contracts/data/graph_return_intake.md` forbids autonomous research | unchanged | Rule 7 "Bounded wait", lines 112-116 |

### 1.3 Lane 3 — Governed schema evolution

| Pack citation | Status | Evidence at current main |
|---|---|---|
| `docs/runbooks/native-domain-publication.md` | unchanged | 159 lines |
| Runbook lines 139-143 HOLD | unchanged (139-141) | promotion-worker HOLD :139, chassis ack-only :140, PG audit-only :141 |
| `app/api/v1/converge.py:975-1044` | unchanged | `approve_proposals` :974-1046; `require_direct_domain_access` :976, `HUMAN_HOLD` check :981, per-domain lock :990, legacy-unbound refusal :991-994, `awaiting_operator_publication` :1037-1043 |
| Direct API restriction local/dev/test | unchanged | `DIRECT_TENANT_READ_ENVIRONMENTS` `app/core/auth.py:49`; `require_direct_domain_access` `converge.py:116-126` |
| "schema proposer" / `schema_proposer.py` | **miscited** (no path given) | `app/engines/convergence/schema_proposer.py`: `propose` :117, `apply` :209, `validate_ownership` :332 |
| `scripts.domain_spec_operator` | unchanged | `scripts/domain_spec_operator.py` subcommands scan :82, materialize :94, publish :125, rollback :136 |
| Immutable `spec.yaml` + `receipt.json`, `current.json` CAS | unchanged | `app/services/domain_spec_workflow.py`: exact revision members :247-248, pointer replace :360-366, `publish_effective_spec` :376 with `expected_previous_sha256` :385/:429, `rollback_effective_spec` :453 |
| `schema_promotion_worker.py` exported, no startup | unchanged | `app/services/workers/schema_promotion_worker.py`; exported `app/services/workers/__init__.py:16`, `app/services/__init__.py:59`; no constructor call in `app/` |
| `chassis_handlers.handle_schema_proposal` ack only | unchanged | `app/services/chassis_handlers.py:78-107` returns `status: received`; registered :117 |
| `schema_proposals` audit table | unchanged | `app/services/pg_models.py:214` |
| Native reader reads published bytes | unchanged | `DomainYamlReader` `app/engines/domain_yaml_reader.py:241-257`; production binds `require_published=True` outside local/dev/test (`app/main.py:119-122`) |

### 1.4 Item 4 (deferred) — scope guard only

`app/engines/convergence/hierarchical_synthesis.py` (246 lines) is unchanged and
out of scope (DEFERRED.md, ACCEPTANCE X01). No lane write set below touches it.

## 2. Overlap with open EIE pull requests (REST, 2026-12-03)

`GET repos/Quantum-L9/Enrichment.Inference.Engine/pulls?state=open` returns
#503, #502, #500, #488. No other PR is open.

| PR | Head | Changed files | Intersection with lane write sets (section 6) |
|---|---|---|---|
| #488 `scan-auth/hash-api-key-helper` | `67baca6c74` | `app/core/auth.py`, `tests/integration/test_converge_api.py`, `tests/test_pr22_converge_endpoint.py`, `tests/test_pr22_fields_endpoint.py`, `tests/unit/test_auth_hash_api_key.py`, docs, CHANGELOG | **Lane 3 indirect.** `auth.py` holds the direct-access rule Lane 3 must preserve; the two converge-endpoint test files exercise the approval API. Lane 3's frozen write set excludes them; if Lane 3 needs to touch either test file it must merge #488's base first. |
| #500 `ci-core-analyze-01/deep-guard` | `1b4d04345b` | `.github/workflows/ci.yml`, `docs/ci/CI-DEDUP-EIE.md`, `tools/changed_integration.py`, `tests/ci/*`, `tests/deep_guard_selection.py` | No file intersection. Operational: changes which `tests/integration` files run on a PR, which affects where Lane 1 and Lane 3 PostgreSQL cases execute. |
| #502 `ci/pr-fast-coverage` | `dffc51ae0a` | `Repo.mk`, `tests/ci/pr_service_bound_tests.json`, `tests/ci/test_pr_test_coverage.py`, lane doc | No file intersection today. **Conditional:** once merged, a new test file outside `tests/unit`, `tests/contracts`, `tests/ci` must be added to `repo-test-fast` in `Repo.mk` or to `tests/ci/pr_service_bound_tests.json`, or its guard fails. The frozen write sets therefore place new tests under `tests/unit`, `tests/contracts` or `tests/integration/*_pg.py` only. |
| #503 campaign pack | `1c0c33deb0` | `docs/campaigns/eie-capability-realization-12-02-26/*` (8 files) | Same directory as this file, different file name. No textual conflict. This file does not edit `SHA256SUMS`. |

## 3. Seams confirmed from code

### 3.1 Lane 1 — Sweep

| Seam | Finding | Evidence |
|---|---|---|
| Registration pair | Both handlers always registered and runtime-allowed; advertised to Gate only while `L9_ENRICHMENT_SWEEP_ENABLED`; both refuse `disabled` while off | `orchestration_layer.py:55-56`; `handlers.py:2024-2033`; `app/main.py:225-249, 370-382`; `sweep_handlers.py:323-327` |
| Gate action ownership | Gate `main` owns both actions to `eie` and classes them consumer actions; `health-assess` is owned by `ceg`, operator-only, with `enrichment-engine` the one worker allowed to originate it | `Gate:constellation-gate/src/constellation_gate/routing/hand_curated_owners.py:37, 59-60`; `Gate:.../routing/action_ownership.py:79-82, 97-101`; contracts `Gate:docs/contracts/enrichment-sweep-route.md`, `Gate:docs/contracts/health-assess-operator-route.md`. Whether the *deployed* Gate runs a revision containing these entries: **UNKNOWN** (no deployment inventory readable from here). |
| Actual authorized consumer and result retrieval | No consumer exists in EIE. Gate's go-live runbook names an Odoo consumer key `odoo-plasticos-v1` allowed `enrichment-sweep` and `enrichment-sweep-results`; the e2e rail grants the same to `odoo-gl`. Retrieval is `enrichment-sweep-results` paged by `sweep_id`/`cursor` | `Gate:docs/runbooks/l9-deploy-go-live.md:118, 132`; `tests/e2e/gate_loop/compose.gate_loop.yml:33-35`; `enrichment-sweep.md` §6. The consumer's implementation (IB-Odoo_19, outside the campaign repository set) and whether it calls or reads sweep results: **UNKNOWN**. No e2e driver or probe in `tests/e2e/gate_loop/` exercises the sweep today. |
| CEG readiness contract | EIE sends `{subaction: health_batch_assess, entities:[{entity_id,node_label,data,field_confidences}], max_entities}` and reads `entities[i].entity_health.*`. CEG reads exactly `entity_id`, `node_label`, `data`, `field_confidences` per entity and returns `BatchHealthReport.entities[].entity_health`. CEG applies a server-owned cost ceiling and `max_entities`; truncated entities come back absent, which EIE skips as `readiness_absent`. `batch_scan` needs the `discover` tier or the default non-commercial mode | `enrichment-sweep.md:112-130`; `enrichment_sweep.py:271-332`; `CEG:engine/health/api.py:181-297`; `CEG:engine/health/health_schemas.py:102-127, 171-187, 204-225`; `CEG:engine/handlers.py:4684-4725, 5278`. CEG deployment value of `health_commercial_mode_enabled` / `health_entitled_tier`: **UNKNOWN**. If commercial mode is on with an entitled tier below `discover`, every readiness call fails and every candidate is skipped. |
| Tenant binding | Chassis-resolved packet tenant only; sweep id and idempotency are per (tenant, key); store lookups filter by tenant; ledger keyed (tenant, UTC day) | `enrichment-sweep.md:23-25, 94-102`; `enrichment_sweep.py:94-96`; `sweep_store.py:86-95, 254-285` |
| Budget ledger | `sweep_budget_ledger` with atomic conditional reservation; per-converge reservation = token ceiling × rate; actual from `tokens_used`, unknown charges the reservation | `pg_models.py:291-300`; `sweep_store.py:254-285`; `enrichment_sweep.py:114-124` |
| Convergence path | Each admitted candidate runs the canonical `handle_converge` with the pinned cartridge; reply stored unchanged; only `completed` counts | `sweep_handlers.py:305-308`; `enrichment_sweep.py:433, 655-662`; `enrichment-sweep.md:152` |

### 3.2 Lane 2 — Corrective retrieval

| Seam | Finding | Evidence |
|---|---|---|
| Registration pair | None. Corrective is not an action; it would be an in-loop step. No caller | section 1.2 |
| Gate action ownership | Lane runs inside `converge`, owned by `eie` in Gate; `graph-inference-result` likewise | `Gate:.../routing/hand_curated_owners.py:44-45` |
| Actual authorized consumer | The next pass's `MetaPromptPlanner.plan_pass` inside the controller. The dormant helpers have no consumer | `convergence_controller.py:403-425` |
| CEG readiness contract | Not used by this lane. CEG reaches it only through `graph-inference-result` into the graph-return ledger | `docs/contracts/data/graph_return_intake.md` |
| Tenant binding | Graph-return targets are leased per packet tenant and entity, `FOR UPDATE SKIP LOCKED` with fencing; cross-tenant outputs rejected | `graph_return_intake.md:84-87, 108-111`; `convergence_controller.py:392-394`; `graph_return_channel.py:442` |
| Budget ledger | The convergence `CostTracker` token budget, not the sweep ledger | `convergence_controller.py:347, 383-387` |
| Convergence path | Claim graph targets → plan pass → unlock reorder → exclusions → pass; `should_apply_corrective` would only act on pass ≥ 2 | `convergence_controller.py:389-443`; `corrective_retrieval.py:194-201` |

### 3.3 Lane 3 — Governed schema evolution

| Seam | Finding | Evidence |
|---|---|---|
| Registration pair | Approval is HTTP, not an SDK action: `POST /converge/{run_id}/approve`, `GET /converge/proposals/{domain}`. `schema-proposal` is SDK-registered and runtime-allowed but not advertised, and Gate has no owner for it, so Gate cannot route it | `converge.py:974, 1047`; `chassis_handlers.py:117`; `app/main.py:380`; no `schema-proposal` entry under `Gate:constellation-gate/src` |
| Gate action ownership | Not applicable to the approval API (direct HTTP, local/dev/test only). `schema-proposal` has no Gate owner (as above) | `auth.py:49` |
| Actual authorized consumer | Runtime `DomainYamlReader(require_published=True)` outside local/dev/test reads only `current.json` → revision `spec.yaml` + `receipt.json` | `app/main.py:119-122`; `domain_yaml_reader.py:241-257`; `domain_spec_workflow.py:244-296`. Whether any production tenant has a native publication today: **UNKNOWN** |
| CEG readiness contract | Not used. The runbook requires a paired CEG rollback/revalidation before a coordinated release | `native-domain-publication.md:133` |
| Tenant binding | Approval binds owner/tenant/domain/node/digest; legacy unbound runs refused | `converge.py:991-994`; `schema_proposer.py:309-366` |
| Budget ledger | None; no paid work | — |
| Convergence path | Discovery run ends in `HUMAN_HOLD`; approval moves it to `CONVERGED` and returns `awaiting_operator_publication`; publication is the offline operator CLI | `converge.py:981, 1021, 1037-1043`; `scripts/domain_spec_operator.py:81-136` |

## 4. Canonical resolution (`Quantum-L9/.github` @ `acbd296`)

| Item | Resolution |
|---|---|
| Repository identity | `semantics/repository_registry.yaml:404-410`: `enrichment-inference-engine`, `Quantum-L9/Enrichment.Inference.Engine`, lifecycle `current`, class `l9.repository-class/l9@1` |
| Projection governing coding work on EIE | `l9.projection/coding-agent-execution@1` (`semantics/projection_profiles.yaml:1454`), bundle `f8e44d1536cb`, ADMITTED_AND_CURRENT |
| Product manifest for EIE | **UNAVAILABLE.** The authority holds the schema (`semantics/product_manifest.schema.yaml`) and the stage profile `l9.projection/stage-product-manifest@1` (`projection_profiles.yaml:1338`), but no EIE product-manifest instance. No file in `semantics/` other than the repository registry names EIE. |
| EIE-local manifest | `tools/l9_enrichment_manifest.yaml` (v3.0.0, "active transport/runtime contract manifest") is repository-owned, not canonical (L9-DERIVED-001) |
| Producer-validated architecture projection / GAR receipts for EIE | **UNAVAILABLE**, as the pack's README already states; nothing at `acbd296` supplies one |
| Organization policy | `policies/ORG_INVARIANTS.yaml` v4.1.0 bound at `.github` `ec3f5c6`; release BLOCKED, signature UNKNOWN (coding-agent mode output). Applied as edit constraint only |

## 5. Tests and publication route

| Lane | Native commands (`Makefile` make-v2 facade → `Repo.mk`) |
|---|---|
| All | `make test-fast` (`Repo.mk:128-155`: `tests/unit`, `tests/contracts`, `tests/ci`, three named files) is the PR check. `make check` (`Repo.mk:99`) is the static gate. `make test` (`Repo.mk:156`) is the full catalog with the coverage floor; never on a PR. `make test-deep` (`Repo.mk:168`) needs Redis, Neo4j and pinned CEG/Gate peers. |
| PostgreSQL | CI job `pg-integration` runs `tests/integration/*_pg.py` on every event (`.github/workflows/ci.yml:290-341`) |
| Lane 1 | `tests/unit/test_enrichment_sweep.py`, `test_sweep_closed_loop.py`, `test_sweep_interrupted.py`, `test_audit_sweep_failure_integrity.py`, `tests/contracts/tier2/test_enrichment_sweep_store_contract.py`, `..._interrupted_contract.py` (PR-fast); `tests/services/test_gate_registration.py` (PR-fast, named); `tests/integration/test_sweep_store_pg.py`, `test_sweep_interrupted_pg.py` (pg-integration); live Gate routing: e2e rail `tests/e2e/gate_loop/` via `tests/e2e/run_converge_e2e.sh` (test-deep) |
| Lane 2 | `tests/contracts/tier2/test_convergence_unlock_map_contract.py`, `tests/unit/test_graph_return_*`, `tests/contracts/tier2/test_graph_return_intake_contract.py` (PR-fast); `tests/engines/convergence/test_corrective_retrieval.py`, `tests/test_convergence_controller.py`, `tests/test_meta_prompt_planner.py`, `tests/services/test_graph_return_channel.py` (not in PR-fast at main; nightly/`make test` only until #502); `tests/integration/test_graph_return_store_pg.py` (pg-integration) |
| Lane 3 | Runbook command `native-domain-publication.md:149-152`: `tests/unit/test_native_domain_workflow.py`, `tests/integration/test_native_domain_publication.py`, `tests/test_schema_proposer.py`, `tests/contracts/tier2/test_schema_proposer_behavioral.py`; plus `tests/unit/test_effective_domain_reader.py`, `test_eie_native_e7_schema_proposal_publication.py`, `test_schema_proposal_*_ownership.py`, `tests/integration/test_schema_proposal_node_ownership.py`, `tests/services/test_schema_promotion_worker.py` |
| Publication | EIE is not listed in governance `ops/config/publish-authority.json`, so the route is the governance default: `python3 ops/autonomy/l4_local.py authorize-release`, then as a separate call `PR_REMEDIATE=0 make pr` (`l9 pr` / `make -C "$GOV" pr WS="$PWD"`). EIE's own `Repo.mk:301 pr` is not the route. |

## 6. Freeze

Write sets are **candidate** paths: a lane may write only within its set, and
only where a demonstrated gap requires it. Any path outside its set is a new
CTO-QUESTION.

### 6.1 Lane 1 — Sweep activation

**Candidate write set**
- `app/engines/enrichment_sweep.py`, `app/engines/sweep_handlers.py`, `app/services/sweep_store.py` — repairs of demonstrated gaps only
- `docs/contracts/enrichment-sweep.md` — correct §1 lines 30-32 to cite Gate's now-existing ownership (`ENRICH-SWEEP-01`)
- `tests/unit/test_enrichment_sweep*.py`, `tests/unit/test_sweep_*.py`, `tests/contracts/tier2/test_enrichment_sweep_*.py`, `tests/integration/test_sweep_*_pg.py`
- `tests/e2e/gate_loop/driver/**`, `tests/e2e/gate_loop/probes/**` — a sweep probe on the existing real-Gate rail
- Lane evidence doc under `docs/campaigns/eie-capability-realization-12-02-26/`

Excluded: `app/core/config.py` default for `l9_enrichment_sweep_enabled` (stays `false`), `app/main.py` advertisement logic, any scheduler, any new ledger, any CEG or Gate file.

**Preserved contracts**: `docs/contracts/enrichment-sweep.md` §§1-7 (payload names, idempotency, budget rule, failure rule, refusals); advertised ⊆ implemented ⊆ runtime-allowed (`app/main.py`); GATE-OWN-01 rollout order; converge request v2 / response v2 unchanged; `sweep_budget_ledger` schema (migration 004); Gate `enrichment-sweep-route.md`; CEG `BatchHealthRequest`/`EntityHealthResponse` shape.

**Acceptance cases and fixtures**

| Case | Fixture strategy |
|---|---|
| S01 | Unit: flag off → `disabled` for both actions; `advertised_actions` excludes both; converge handler still registered (extends `tests/services/test_gate_registration.py` pattern) |
| S02 | Unit: registration payload with flag off is exactly the converge-only set. Gate's refusal-whole behavior proven against Gate's own `assert_canonical_actions` only in the e2e rail, never a mock |
| S03 | e2e rail (`tests/e2e/gate_loop`, real Gate + real CEG, TEST_ONLY packs, deterministic provider double) driven by the `odoo-gl` consumer key; proves readiness call, pinned cartridge, stored result and paged retrieval by that consumer. A mocked consumer is not proof (ACCEPTANCE.md) |
| S04 | Unit with deterministic `assess` stub returning no gap / absent entity → `readiness_absent`/not-ready skip, zero converge calls |
| S05 | `tests/integration/test_sweep_store_pg.py` on disposable PostgreSQL: concurrent `reserve` near cap, two tenants, two UTC days |
| S06 | Unit + PG: replayed `(tenant, idempotency_key)` returns original answer, no new reservation |
| S07 | Unit: converge reply without valid `tokens_used` charges the reservation (`actual_cost`) |
| S08 | `tests/integration/test_sweep_interrupted_pg.py`: stale worker closed by `close_stale_sweeps`; partial failure never counted `completed` |
| S09 | Unit + PG: page size, cursor, TTL purge, cross-tenant `sweep_not_found` |
| S10 | Live bounded proof — **blocked** until operator decisions 1-4 (section 7) |
| C07, X02 | Combined revision with Lane 2, full `make test` + pg-integration |

**Blockers and decision gates**

| Gate | Trips now? |
|---|---|
| CAMPAIGN "activation blocked if either Gate action or actual authorized consumer is missing" | Gate action: **does not trip in source** (Gate main owns both); deployed Gate revision UNKNOWN. Consumer: **trips** — no consumer implementation is verifiable from the campaign repository set; only Gate caller-policy entries exist. S03/S10 cannot pass until an authorized consumer is identified (operator decision 5). |
| CEG `batch_scan` capability in deployment | UNKNOWN; trips if commercial mode is on below `discover` |
| Live spend / flag | Requires operator decisions 1-4 |
| Overlap #502 | Conditional: new tests stay in PR-fast directories or `*_pg.py` |

### 6.2 Lane 2 — Corrective retrieval consolidation

**Candidate write set**
- `app/engines/convergence/corrective_retrieval.py`
- `app/engines/convergence_controller.py` — only the pass-planning block (lines 389-443 region), only if C01 shows incremental value
- `app/engines/meta_prompt_planner.py` — only if the incremental signal must enter `plan_pass` inputs
- `tests/engines/convergence/test_corrective_retrieval.py` (existing), new tests under `tests/unit/` or `tests/contracts/tier2/`
- Lane evidence doc under `docs/campaigns/eie-capability-realization-12-02-26/`

Excluded: `app/services/graph_return_channel.py`, `app/services/outcome_delegator.py`, provider clients, persistence models, `convergence_config.py` default for `corrective_retrieval_enabled` (stays `false`).

**Preserved contracts**: converge request v2 / response v2 and provenance; `graph_return_intake.md` states and rules 1-8 (leased consumption, bounded wait, evidence-not-writeback, schema refusal); unlock map reorders only; `CostTracker` budget and stopping reasons; planner never receives `U_mean` (`convergence_controller.py:403-404`).

**Acceptance cases and fixtures**

| Case | Fixture strategy |
|---|---|
| C01 | Paired deterministic runs of `convergence_controller` with a scripted provider double over the five baseline cases (unresolved required, low confidence, contradictory, withheld, off-schema); record valid-field completion, calls, cost. No-op disposition if no delta |
| C02 | Off-schema and withheld targets: assert never in `priority_fields` nor emitted |
| C03 | Refused input → descendants absent (reuse refused-value path `convergence_controller.py:626`) |
| C04 | Graph-return target alone: no converge, sweep or provider call starts (`graph_return_intake.md` rule 7) |
| C05 | `tests/integration/test_graph_return_store_pg.py`: lease, settle, expiry; target applied once |
| C06 | Budget exhausted / max passes: corrective cannot add a pass or tokens |
| C07 | Combined with Lane 1 on one revision |

**Blockers and decision gates**

| Gate | Trips now? |
|---|---|
| "If paired comparison shows no incremental value, close with evidence" | Not yet evaluated (needs C01). Static reading: the planner already receives every input the helpers derive except `missing_inputs`/`unlock_score` per field (`corrective_retrieval.py:116-138`), and unlock scores already reorder. Incremental value is **UNKNOWN** until C01 runs |
| Shared convergence with Lane 1 | Lane 1 baseline must land first; combined acceptance required |
| Default flag change | Requires operator decision 7 |

### 6.3 Lane 3 — Governed schema evolution

**Candidate write set**
- `scripts/domain_spec_operator.py`, `app/services/domain_spec_workflow.py` — only for a demonstrated missing step
- `docs/runbooks/native-domain-publication.md` — operator procedure and reader-consumption evidence
- `tests/unit/test_native_domain_workflow.py`, `tests/unit/test_effective_domain_reader.py`, new tests under `tests/unit/`, `tests/integration/test_native_domain_publication.py`, new `tests/integration/*_pg.py`
- Lane evidence doc under `docs/campaigns/eie-capability-realization-12-02-26/`

Excluded: `app/api/v1/converge.py` approval route (no new or widened API), `app/core/auth.py` (#488 territory), `app/services/workers/schema_promotion_worker.py`, `app/services/chassis_handlers.py`, any production approval route.

**Preserved contracts**: EIE-SEC-03 direct access only in local/dev/test; approval binds owner/tenant/domain/node/digest, named reviewer and reference; proposal DB audit-only; revision = exactly `spec.yaml` + `receipt.json`; `current.json` CAS via `expected_previous_sha256`; reader never falls back (`DomainPublicationError`); runbook holds at lines 139-141.

**Acceptance cases and fixtures**

| Case | Fixture strategy |
|---|---|
| G01 | Unit: discovery → proposal leaves reader output unchanged |
| G02 | Unit/API (TESTING env): wrong owner/domain/node/digest → 409/422, `current.json` unchanged |
| G03 | Rejected / stale approval → `materialize`/`publish` refuse, pointer unchanged |
| G04 | Temp publication root: spec bytes and receipt digest match, reviewer and reference present |
| G05 | Two publishers with the same predecessor: one wins, the other fails CAS |
| G06 | `DomainYamlReader(require_published=True)` over the temp root reads published bytes; seeded PG audit rows do not change the result |
| G07 | Rollback through `scripts/domain_spec_operator.py rollback` restores the prior revision |
| G08 | `SchemaPromotionWorker` driven against a temp KB root: effective native root untouched |
| G09 | `handle_schema_proposal` reply never carries approval/publication status |
| X02 | Combined revision regression |

Real PostgreSQL for the audit transaction (`tests/integration/*_pg.py`); file-system publication on a disposable temp root.

**Blockers and decision gates**

| Gate | Trips now? |
|---|---|
| "If existing workflow already satisfies requirements, close with replay evidence" | Not yet evaluated; the runbook (line 159) states its tests use mocked PostgreSQL audit seams, so a real-PG replay is the open gap |
| "If production approval route is genuinely required, return for architecture approval" | Does not trip yet; no evidence a route is required |
| Production publication state | UNKNOWN (operator decision 8) |
| Overlap #488 | Trips only if Lane 3 must edit the converge-endpoint tests |

## 7. Unknowns (stated once)

1. Deployed Gate revision and whether it carries `ENRICH-SWEEP-01` ownership — no deployment inventory reachable.
2. The actual sweep consumer implementation and whether it retrieves results — lives in IB-Odoo_19, outside the campaign repository set.
3. CEG deployment `health_commercial_mode_enabled` / `health_entitled_tier` — deployment config not in source.
4. Whether any production tenant has a native publication (`current.json`) — no deployment data.
5. EIE product manifest — absent from `.github` @ `acbd296`.
6. Incremental value of corrective helpers — requires C01; not inferable statically.
7. Real provider invoice reconciliation for sweep spend — no billing source in the repository.

## 8. Operator decisions required before Lane 1-3 execution

1. **Sweep live spend cap.** What daily cap per tenant applies to the bounded live proof (S10)? Options: (a) keep the default $5/tenant/UTC day; (b) a lower cap, e.g. $1; (c) no live proof in this campaign — S10 stays BLOCKED.
2. **Sweep proof environment.** Where may S03 and S10 run? Options: (a) the existing e2e `gate_loop` rail only (real Gate + CEG, deterministic provider, no spend); (b) a named staging environment with a real provider; (c) both, rail first.
3. **Sweep flag.** May `L9_ENRICHMENT_SWEEP_ENABLED=true` be set in that environment for the proof, with mandatory restore on failure? Options: (a) yes, proof environment only; (b) no.
4. **Live candidate set.** How many candidates and which tenant for S10? Options: (a) ≤ 10 records of `plasticos`; (b) ≤ 10 records of the synthetic `synthneutral` tenant; (c) operator supplies the list.
5. **Sweep consumer.** Which authorized consumer proves S03/S10, given none is in the campaign repository set? Options: (a) add IB-Odoo_19 read-only to the campaign repository set to verify the `odoo-plasticos-v1` consumer; (b) accept the e2e rail's `odoo-gl` consumer as the nonproduction proof and route a separate owner task for the production consumer; (c) Lane 1 stops at S09 and routes a consumer owner task.
6. **Numeric improvement threshold for corrective (C01).** What minimum gain in valid-field completion justifies integration? Options: (a) any strictly positive gain with no extra provider calls; (b) ≥ 5 percentage points with cost ≤ baseline; (c) operator sets a value.
7. **Corrective default flag.** If C01 passes, may `corrective_retrieval_enabled` default change? Options: (a) no — stays `false`, separate approval later (CAMPAIGN default); (b) yes, after C07.
8. **Schema replay storage.** Where does the Lane 3 replay publish? Options: (a) disposable temp root plus disposable PostgreSQL only; (b) a named non-production publication root.
9. **CEG deployment tier.** Confirm CEG's deployed health capability for the proof environment. Options: (a) commercial mode off (full capability); (b) commercial mode on with `discover` or higher; (c) unknown — Lane 1 live proof waits.
10. **Lane sequencing.** Options: (a) Lane 1 baseline first, then Lane 2, Lane 3 in parallel after its write set is confirmed disjoint (CAMPAIGN default); (b) Lane 3 alone first; (c) all three in parallel with combined acceptance at the end.

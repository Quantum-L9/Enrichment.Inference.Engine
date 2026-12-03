# Phase 0 — rebind and freeze (EIE capability realization)

Lane `eie-phase0`, campaign `eie-capability-realization`. Operator decision D2=A
(2026-12-03): Phase 0 only. This document is read-only investigation output: it
changes no product code, flag, provider call, spend or deployment. Operator
decision D7 frames it as the activation plan the Lane 1-3 builders execute
(section 6).

## 0. Bindings

| Item | Value |
|---|---|
| EIE `origin/main` (fetched 2026-12-03T03:58Z, `git ls-remote`) | `9804a499dc0c9278a6979819d313a8974e965978` |
| Pack audit baseline | `9804a499dc0c9278a6979819d313a8974e965978` |
| Commits `9804a49..origin/main` | **0** at the rebind (03:58Z). Refreshed 2026-12-03T04:3xZ: `origin/main` = `1c12649` (#503 merged). `git diff --stat 9804a49 1c12649` touches only the 8 pack files under `docs/campaigns/eie-capability-realization-12-02-26/`; no seam cited below changed |
| Campaign pack source | PR #503, merged to main as `1c12649` |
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
| #502 `ci/pr-fast-coverage` | `dffc51ae0a` | `Repo.mk`, `tests/ci/pr_service_bound_tests.json`, `tests/ci/test_pr_test_coverage.py`, lane doc | No file intersection today. **Conditional:** once merged, a new test file outside `tests/unit`, `tests/contracts`, `tests/ci` must be added to `repo-test-fast` in `Repo.mk` or to `tests/ci/pr_service_bound_tests.json`, or its guard fails. The guard counts a file as covered when any `pull_request` job runs it, and it treats the `pg-integration` glob as such a job: `test_postgres_modules_are_covered_by_the_pg_integration_glob` (`tests/ci/test_pr_test_coverage.py:847` at #502 head `dffc51ae0a`). So new `tests/integration/*_pg.py` files need no registration. `tests/e2e/gate_loop/test_gate_loop.py` is a named deferred exception there (same file, line 78). A **new** `test_*.py` under `tests/e2e/` would need registration, so Lane 1 adds rail drivers and probes, not a new `test_*.py`. The frozen write sets therefore place new test files under `tests/unit`, `tests/contracts` or `tests/integration/*_pg.py` only. |
| #503 campaign pack | merged (`1c12649`) | `docs/campaigns/eie-capability-realization-12-02-26/*` (8 files) | Now on main. Same directory as this file, different file name; merged into this branch without conflict. This file does not edit `SHA256SUMS`. |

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
| Lane 1 | `tests/unit/test_enrichment_sweep.py`, `test_sweep_closed_loop.py`, `test_sweep_interrupted.py`, `test_audit_sweep_failure_integrity.py`, `tests/contracts/tier2/test_enrichment_sweep_store_contract.py`, `..._interrupted_contract.py` (PR-fast); `tests/services/test_gate_registration.py` (PR-fast, named); `tests/integration/test_sweep_store_pg.py`, `test_sweep_interrupted_pg.py` (pg-integration); live Gate routing: the e2e rail `tests/e2e/gate_loop/`, which `make test-deep` does **not** run (`Repo.mk:168` calls `tests/e2e/run_converge_e2e.sh`, which sets only `EIE_E2E=1`, `run_converge_e2e.sh:64`; `gate_loop/conftest.py:1,16` collects nothing without `EIE_E2E_GATE_LOOP=1`). S03 runs as `GL_GATE_RAIL=<Gate>/constellation-gate/tests/e2e/docker GL_CEG_REPO=<CEG checkout> bash tests/e2e/gate_loop/scripts/rail.sh up`, then `EIE_E2E_GATE_LOOP=1 pytest tests/e2e/gate_loop` (`tests/e2e/gate_loop/scripts/rail.sh:4-6`, `tests/e2e/gate_loop/README.md:59-62`). A green `make test-deep` is not S03 evidence. |
| Lane 2 | `tests/contracts/tier2/test_convergence_unlock_map_contract.py`, `tests/unit/test_graph_return_*`, `tests/contracts/tier2/test_graph_return_intake_contract.py` (PR-fast); `tests/engines/convergence/test_corrective_retrieval.py`, `tests/test_convergence_controller.py`, `tests/test_meta_prompt_planner.py`, `tests/services/test_graph_return_channel.py` (not in PR-fast at main; nightly/`make test` only until #502); `tests/integration/test_graph_return_store_pg.py` (pg-integration) |
| Lane 3 | Runbook command `native-domain-publication.md:149-152`: `tests/unit/test_native_domain_workflow.py`, `tests/integration/test_native_domain_publication.py`, `tests/test_schema_proposer.py`, `tests/contracts/tier2/test_schema_proposer_behavioral.py`; plus `tests/unit/test_effective_domain_reader.py`, `test_eie_native_e7_schema_proposal_publication.py`, `test_schema_proposal_*_ownership.py`, `tests/integration/test_schema_proposal_node_ownership.py`, `tests/services/test_schema_promotion_worker.py` |
| Publication | From the EIE lane worktree: first `python3 "$GOV/ops/autonomy/l4_local.py" authorize-release` (`$GOV` = the governance checkout, `$HOME/.cursor-governance`). Then, as a separate call, `PR_REMEDIATE=0 make pr PR_BASE=origin/main`. EIE's own target (`Repo.mk:301-303`) runs `pr-base-guard` (`Repo.mk:305-314`) and `pr-check` = `agent-check` + `pr-guards` (`Repo.mk:315-317`), then delegates once to the governance ceremony (`make -C "$GOV" pr WS=... PR_BASE=...`). EIE is not listed in governance `ops/config/publish-authority.json`, so the governance default applies after that delegation. Calling `make -C "$GOV" pr` directly skips EIE's `agent-check` and `pr-guards` and is not the lane route. |

## 6. Activation plan and freeze

Operator decision D7 (relayed by CTO directive, supersedes D6): the campaign
activates dormant and almost-finished components and wires them together.
Every gap below therefore carries the EIE-side wiring that closes it. A
dependency outside EIE (Gate, CEG, IB-Odoo_19, deployment) is recorded beside
the EIE work that can land now; it is never a reason to stop that work. Flag
defaults stay off in code and are turned on per environment (section 8).

Operator decision D8 (relayed by CTO directive) sets each capability's
disposition, and the build lists below encode it:

| Capability | Disposition | Constraint carried into the lane |
|---|---|---|
| Sweep (Lane 1) | **ACTIVATE** | End to end: Gate → CEG readiness → EIE converge → durable results, retrieved by the consumer. Negative tests: idempotency, budget, concurrent reservations, crash recovery, failure, tenant isolation. No CRM mutation. The missing consumer is build work (D7). |
| Corrective retrieval (Lane 2) | **CONSOLIDATE** | Into the existing `MetaPromptPlanner` and inference-unlock ranking. No parallel loop, no new orchestration. Integrate only behavior proven by paired cases against the current planner. No off-schema targets, no contamination from inferred-fact feedback, no extra provider calls. |
| Governed schema evolution (Lane 3) | **COMPLETE** | Discovery → explicit decision → materialization → exact-byte review → publication → reader reload. Native reviewed exact-byte publication stays the sole effective-spec path. The Redis auto-promotion worker is never enabled. Rejected and stale revisions never become effective. The acknowledge-only `schema-proposal` handler is a gap to close. |
| Hierarchical synthesis (capability 7) | **DEFERRED ENTIRELY** | Excluded. No lane contains implementation, experiment, test or consumer integration for it. |

Cross-cutting, for every lane:
- **F4 is preserved.** Graph-return never launches converge, sweep or provider calls (`graph_return_intake.md` rule 7, lines 112-116). Each lane's acceptance includes that assertion.
- **Existing pathways only.** No parallel orchestration.
- **One owner per responsibility.** Where two implementations compete for one responsibility, the canonical runtime pipeline owns it and the other is folded in or retired.

Write sets are frozen: a lane builder writes only inside its set. A path outside
it is a CTO-QUESTION. New test files go under `tests/unit/`, `tests/contracts/`
or `tests/integration/*_pg.py`. The #502 guard covers all three (section 2), so
no lane needs a `Repo.mk` or `tests/ci/pr_service_bound_tests.json` edit. The
e2e rail is the one exception: Lane 1 adds drivers and probes there, never a
new `test_*.py`.

### 6.1 Lane 1 — Sweep: ACTIVATE

**Acceptance target**: a consumer submits candidates through Gate. CEG `health-assess` readiness runs through Gate. EIE runs the canonical converge for each ready candidate. Results land durably in `enrichment_sweep_results`, and the same consumer pages them back through `enrichment-sweep-results`. EIE writes nothing to the consumer or the CRM (`enrichment-sweep.md:20-21`).

**Gaps and the wiring that closes each**

| Gap (evidence) | EIE wiring | External dependency recorded |
|---|---|---|
| No consumer drives the sweep. EIE's Odoo dependency contract names only `converge` (`docs/contracts/dependencies/odoo-crm.yaml:35-41`); the in-repo Odoo module is retired (`odoo_modules/plasticos_research_enrichment/__manifest__.py:1-6`) | (a) A reference consumer on the real-Gate e2e rail: a driver that sends `enrichment-sweep` then pages `enrichment-sweep-results` with the `odoo-gl` consumer key, which the rail already permits (`tests/e2e/gate_loop/compose.gate_loop.yml:33-35`). (b) Declare the sweep pair in `docs/contracts/dependencies/odoo-crm.yaml` as the interface the Odoo side calls | The production Odoo caller lives in IB-Odoo_19, outside the campaign set: route an owner task there with the frozen payload names from `enrichment-sweep.md` §1.1 and §6 |
| The rail never enables the sweep: no `L9_ENRICHMENT_SWEEP_ENABLED` in the EIE service env (`compose.gate_loop.yml:44-55`) | Set `L9_ENRICHMENT_SWEEP_ENABLED: "true"` in the rail's EIE service only (`L9_ENVIRONMENT: test`, deterministic provider) | The rail's Gate image is built from `GL_GATE_RAIL` (`tests/e2e/gate_loop/scripts/rail.sh:4,17`); it must be a Gate revision at or after `142dec4` so the advertisement is accepted |
| EIE contract says Gate routing is absent (`enrichment-sweep.md:30-32`) | Rewrite those lines to cite Gate `ENRICH-SWEEP-01` ownership (`Gate:.../hand_curated_owners.py:59-60`, `action_ownership.py:79-82, 97-101`) | Deployed Gate revision: UNKNOWN |
| CEG readiness may refuse `batch_scan` under commercial mode below `discover` (`CEG:engine/health/api.py:202-204`) | Make that refusal visible: a unit test that a CEG failure packet maps to `readiness_failed` (`enrichment-sweep.md` §5, line 201) and shows in `enrichment-sweep-results` skips, so a mis-tiered CEG appears as a named skip reason rather than silent zero enrichment | CEG deployment tier: UNKNOWN (decision 9) |
| No end-to-end proof of paging and expiry with a real store | PostgreSQL tests for paging, TTL purge and cross-tenant isolation | — |

**Ordered build list**

1. `docs/contracts/enrichment-sweep.md`: replace lines 30-32 with the Gate ownership citation; add the rollout precondition "deployed Gate at or after `142dec4`".
2. `tests/unit/test_enrichment_sweep.py` (extend): S01 flag-off refusal of both actions with converge still registered; S04 not-ready skip with zero converge calls; S06 replay returns the original answer with no reservation; S07 unknown spend charges the reservation (`enrichment_sweep.py:119-124`); CEG failure maps to `readiness_failed`.
3. `tests/integration/test_sweep_store_pg.py` (extend): S05 concurrent reservations near the cap across two tenants and two UTC days; S09 paging, cursor, TTL purge, cross-tenant `sweep_not_found`.
4. `tests/integration/test_sweep_interrupted_pg.py` (extend): S08 stale worker closed by `close_stale_sweeps` (`sweep_handlers.py:266`); partial failure never counted `completed`.
5. `tests/services/test_gate_registration.py` (extend; already in PR-fast): S01/S02, flag off advertises exactly the converge set and flag on advertises the pair.
6. `tests/e2e/gate_loop/compose.gate_loop.yml` and `compose.gate_loop.hmac.yml`: enable the sweep in the EIE service.
7. The S03 rail case:
   - `tests/e2e/gate_loop/driver/gate_loop_driver.py`: add the sweep driver operations. `drive.sh:12` mounts only this file into the Gate container, so the operations must live here, not in a new file.
   - `tests/e2e/gate_loop/rail.py`: register a `sweep` scenario in `CASES` (`rail.py:2422`) and its acceptance IDs in `CASE_IDS` (`rail.py:2442`), for example `S03-SUBMIT`, `S03-READINESS`, `S03-CONVERGE`, `S03-RESULTS`.
   - The flow: `odoo-gl` submits candidates, CEG `health-assess` runs through real Gate, converge runs with the pinned cartridge, and `odoo-gl` pages the results.
   - `test_gate_loop.py` needs no edit: it parametrizes every ID in `rail.CASE_IDS` for the selected scenarios (`test_gate_loop.py:30-32`, `GL_CASES` defaults to all of `rail.CASES`). A case passes only when the rail recorded PASS (`tests/e2e/gate_loop/README.md:62`).
   - The evidence is `EIE_E2E_GATE_LOOP=1 GL_CASES=sweep pytest tests/e2e/gate_loop` after `rail.sh up` (section 5), never `make test-deep`.
8. `docs/contracts/dependencies/odoo-crm.yaml`: declare the sweep consumer interface.
9. Repairs in `app/engines/enrichment_sweep.py`, `app/engines/sweep_handlers.py`, `app/services/sweep_store.py`, only where steps 2-7 go red.
10. No-CRM-mutation and F4 guards in `tests/unit/test_sweep_closed_loop.py` (extend). A full sweep run invokes no `writeback` handler (`app/engines/handlers.py:1991-2017`) and no CRM client. A graph-return target present for a candidate starts no extra converge.
11. S10 live proof in the environment and under the cap chosen in section 8; restore the flag if acceptance fails.

**Frozen write set**: `docs/contracts/enrichment-sweep.md`; `docs/contracts/dependencies/odoo-crm.yaml`; `app/engines/enrichment_sweep.py`, `app/engines/sweep_handlers.py`, `app/services/sweep_store.py` (repairs only); `tests/unit/test_enrichment_sweep*.py`, `tests/unit/test_sweep_*.py`; `tests/contracts/tier2/test_enrichment_sweep_*.py`; `tests/integration/test_sweep_*_pg.py`; `tests/services/test_gate_registration.py`; `tests/e2e/gate_loop/compose.gate_loop.yml`, `tests/e2e/gate_loop/compose.gate_loop.hmac.yml`, `tests/e2e/gate_loop/driver/gate_loop_driver.py`, `tests/e2e/gate_loop/rail.py` (the `sweep` scenario in `CASES` and `CASE_IDS` only); a lane evidence doc in this campaign directory. Outside the set: the `app/core/config.py` default, the `app/main.py` advertisement logic, any scheduler or new ledger, any Gate or CEG file.

**Preserved contracts**: `enrichment-sweep.md` §§1-7; advertised ⊆ implemented ⊆ runtime-allowed; GATE-OWN-01 rollout order; converge request/response v2; migration 004 ledger schema; Gate `enrichment-sweep-route.md`; CEG `BatchHealthRequest` / `EntityHealthResponse`.

**Acceptance trace**: S01 → steps 2, 5; S02 → step 5 and the rail in step 7 (Gate's own `assert_canonical_actions`, never a mock); S03 (the end-to-end target) → step 7; S04, S06, S07 → step 2; S05, S09 → step 3; S08 → step 4; no CRM mutation and F4 → step 10; S10 → step 11; C07, X02 → combined revision with Lane 2. The D8 negative tests map as follows: idempotency S06; budget S07 plus the cap in S05; concurrent reservations S05; crash recovery S08; failure (readiness, converge, ledger) step 2 and S08; tenant isolation S05 and S09.

### 6.2 Lane 2 — Corrective retrieval: CONSOLIDATE

**Owner**: the canonical runtime pipeline. `MetaPromptPlanner.plan_pass` (`app/engines/meta_prompt_planner.py:129`) and the inference-unlock ranking `prioritize_search_targets` (`app/engines/inference_bridge_v2.py:617`, applied at `convergence_controller.py:428-443`) own target selection and ordering. The dormant `corrective_retrieval.py` competes for that responsibility. Its proven signal folds into those two owners, and its separate inject/consume lifecycle is not wired. No parallel loop and no new orchestration.

**Gaps and the consolidation that closes each**

| Gap (evidence) | EIE consolidation |
|---|---|
| Two implementations of "what to search next": the planner plus unlock ranking (runtime), and the corrective helpers (no runtime caller, section 1.2) | Keep the planner and unlock ranking as owners. Port only the signal C01 proves incremental into them. Retire the helpers' duplicate parts. |
| Input-shape mismatch: `extract_corrective_targets` reads `blocked_fields` and `rule_trace` through `getattr` defaults (`corrective_retrieval.py:151-152`), but the live bridge result carries `blocked: dict[str, FieldInferenceResult]` and `unlock_map` (`app/engines/inference_bridge_v2.py:271-289`). Fed the live result, the helper silently returns no targets | Port the signal in the live shape. The planner and unlock ranking consume the live bridge's `blocked` entries (`FieldInferenceResult.status`, `.missing_inputs`) and `unlock_map`. The legacy `blocked_fields`/`rule_trace` reading is not ported. |
| State-type mismatch: the helpers take `app.models.enrichment.ConvergenceState` (`corrective_retrieval.py:33`; `app/models/enrichment.py:17-30`); the controller uses its own `ConvergenceState` (`convergence_controller.py:175`) | No second state. The ported signal reads the controller's existing state (`unlock_map` at `convergence_controller.py:189`, the inference result at `:621-654`). The legacy `metadata["_corrective_targets"]` inject/consume lifecycle (`corrective_retrieval.py:203-253`) is not wired. |
| The flag never reaches runtime: handlers build `ConvergenceConfig(max_passes=...)` only (`handlers.py:1519`); `from_domain_yaml` reads `config/domains/{domain}.yaml` (`convergence_config.py:45-72`) and nothing calls it; the controller takes the defaults (`convergence_controller.py:298`) | Gate the ported behavior with `corrective_retrieval_enabled`, sourced from the tenant cartridge's `convergence_settings` through the domain reader converge already uses; default `false` |
| Inferred-fact feedback could masquerade as evidence: graph-return values enter a pass as `graph_inference` source (`graph_return_intake.md` rule 8, line 117), and inference derives fields from other fields | The ported signal ranks a field only from provider evidence, the declared schema and the bridge's `blocked`/`unlock_map`. A value whose source is `graph_inference` or an inference derivation never creates, removes or promotes a target. |

**Ordered build list**

1. C01 paired harness first, before any change. `tests/unit/test_corrective_paired_baseline.py` runs `convergence_controller` against the current planner with a scripted deterministic provider over the five baseline cases: unresolved required, low confidence, contradictory, withheld, off-schema. It records valid-field completion, provider calls and tokens.
2. Candidate signal in place. Add the helper's per-field missing-inputs and unlock-score ranking, read from the live bridge result, as an input to the existing owners: a planner argument of `MetaPromptPlanner.plan_pass` and/or a tie-break inside `prioritize_search_targets`. It reorders or boosts existing `priority_fields` only, gated by the flag. It adds no target the planner did not already admit.
3. Re-run C01 with the flag on. Only the parts of step 2 that show a strictly positive delta, with zero extra provider calls (threshold in section 8), stay. Revert the rest. A zero delta closes the lane as already satisfied by the current planner, with the evidence, and the flag stays off.
4. Flag plumbing: carry `corrective_retrieval_enabled` from the cartridge's `convergence_settings` into the config the controller receives (`app/engines/convergence/convergence_config.py`; the converge config construction in `app/engines/handlers.py` near `:1519`). Default `false`.
5. Retire the competing implementation. Remove from `corrective_retrieval.py` the duplicated inject/consume lifecycle and legacy-shape readers, keeping only what step 3 proved, or delete the module if everything moved. Update `tests/engines/convergence/test_corrective_retrieval.py` to the result.
6. Guard tests:
   - C02: off-schema and withheld fields are never planned.
   - C03: descendants of a refused input are absent.
   - C04/F4: a graph-return target alone starts no converge, sweep or provider call.
   - C06: with budget or passes exhausted, nothing adds a pass or tokens.
   - C08 (D8): a `graph_inference`-sourced or inference-derived value never creates or promotes a target.
   - No extra provider calls: provider call count with the flag on is at most the count with it off, case by case.
7. C05 on `tests/integration/test_graph_return_store_pg.py`: the graph-return lease and settle are unchanged with the flag on, and each target is applied once.
8. C07 with Lane 1 on one combined revision.

**Frozen write set**: `app/engines/meta_prompt_planner.py`; `app/engines/inference_bridge_v2.py` (`prioritize_search_targets` only); `app/engines/convergence_controller.py` (planning block `:403-443` and the post-inference block `:621-654`); `app/engines/convergence/corrective_retrieval.py` (reduce or delete); `app/engines/convergence/convergence_config.py`; `app/engines/handlers.py` (converge config construction only); `tests/engines/convergence/test_corrective_retrieval.py`; `tests/test_meta_prompt_planner.py`; `tests/contracts/tier2/test_convergence_unlock_map_contract.py`; new `tests/unit/test_corrective_*.py`; `tests/integration/test_graph_return_store_pg.py`; a lane evidence doc in this campaign directory. Outside the set: `app/services/graph_return_channel.py`, `app/services/outcome_delegator.py`, provider clients, persistence models, `app/models/enrichment.py`, any new loop, orchestrator or state object.

**Preserved contracts**: converge request/response v2 and provenance; `graph_return_intake.md` states and rules 1-8 (F4); the unlock map reorders and never adds or drops targets (`convergence_controller.py:428-431`, `tests/contracts/tier2/test_convergence_unlock_map_contract.py`); `CostTracker` budget and stopping reasons; the planner never receives `U_mean` (`convergence_controller.py:404`).

**Acceptance trace**: C01 → steps 1, 3; C02, C03, C04, C06, C08 and no-extra-calls → step 6; C05 → step 7; C07 → step 8; consolidation (one owner) → step 5.

### 6.3 Lane 3 — Governed schema evolution: COMPLETE

**Flow to complete**: discovery → explicit decision → materialization → exact-byte review → publication → reader reload. The reader reload already exists per load: every load fingerprints the pointer, spec and receipt bytes and rebuilds on change (`app/engines/domain_yaml_reader.py:398-460`). Native reviewed exact-byte publication stays the sole effective-spec path. `SchemaPromotionWorker` is never enabled.

**Gaps and the wiring that closes each**

| Gap (evidence) | EIE wiring | External dependency recorded |
|---|---|---|
| The decision step cannot run in a tenant-serving environment: `approve_proposals` is refused outside local/dev/test (`converge.py:976`, `auth.py:49`), and `materialize` builds only from decisions that route persisted (`scripts/domain_spec_operator.py:94-124`, `--batch-run-id`) | An operator CLI subcommand (step 6; established by the code, not by the `TESTING` replay) in `scripts/domain_spec_operator.py` that records a named-reviewer decision for one bound run through the existing `schema_proposer.validate_ownership` and audit persistence. Operator tooling, not an HTTP route (CAMPAIGN Lane 3 step 2) | How operators record decisions today: UNKNOWN |
| No real-PostgreSQL replay: the runbook's tests mock the audit seam (`native-domain-publication.md:159`) | Disposable-PostgreSQL replay of discovery → proposal → decision → materialize → publish → reader | — |
| Proof that the runtime reader sees exact published bytes is unit-level only | The replay ends with `DomainYamlReader(require_published=True)` over the published root | Which production tenants have publications: UNKNOWN |
| The `schema-proposal` SDK handler acknowledges without persisting (`chassis_handlers.py:78-107`; packet contract requires only `proposed_fields`, `app/services/contract_enforcement.py:53`). D8: a gap to close | The handler persists an owner-bound proposal as a **pending** audit row through the existing `pg_store.save_schema_proposal` (`app/services/pg_store.py:603`), under the packet tenant only (EIE-SEC-01, `chassis_handlers.py:88-91`). The packet contract adds the binding fields that writer needs (domain, batch run, node label, discovery digest). An unbound payload is refused with a named reason, not acknowledged. The reply reports `pending`, never approval or publication. Decision and publication stay on the explicit path. | Gate has no owner for `schema-proposal` and the producer is UNKNOWN: the EIE handler lands now; routing is a separate Gate owner task |
| `SchemaPromotionWorker` has no startup (section 1.3) | Never enabled (D8): held outside the effective-spec chain (`native-domain-publication.md:139`); G08 proves it cannot touch the native root | — |
| Rejected and stale revisions | Already refused by `validate_ownership` and CAS (`schema_proposer.py:332`, `domain_spec_workflow.py:429`); G03/G05 prove it on real PostgreSQL | — |

**Ordered build list**

1. `tests/integration/test_native_domain_replay_pg.py` (new): disposable PostgreSQL and a temp publication root. The steps:
   1. A discovery run in `HUMAN_HOLD` produces a proposal.
   2. A decision is made through the existing API under `TESTING`.
   3. `materialize` writes the candidate bytes.
   4. **Exact-byte review**: the reviewer records the SHA-256 of exactly those materialized bytes.
   5. `publish` passes that digest as `reviewed_input_sha256`, with `reviewed_by` and `approval_ref`. Publication refuses any byte change (`app/services/domain_spec_workflow.py:395-397`), and the receipt binds the reviewed digest (`app/engines/domain_yaml_reader.py:144`).
   6. `DomainYamlReader(require_published=True)` reads bytes identical to the reviewed bytes: equal SHA-256 and equal content.

   Negative case: alter one byte after review; publication refuses and the pointer is unchanged (G01, G04, G06). Record each friction point the replay hits.
2. Same file: G02 wrong owner/domain/node/digest refused with the pointer unchanged; G03 a rejected or stale decision cannot publish; G05 two publishers, one CAS winner; G07 rollback through `domain_spec_operator rollback`.
3. `tests/unit/test_native_domain_workflow.py` (extend): G08, the promotion worker against a temp KB root leaves the native root untouched and nothing starts it.
4. Close the `schema-proposal` gap:
   - `app/services/contract_enforcement.py`: add the binding fields to the `schema-proposal` contract (line 53).
   - `app/services/chassis_handlers.py`: persist a bound proposal as pending through `pg_store.save_schema_proposal`; refuse an unbound payload.
   - Tests: `tests/unit/test_schema_proposal_handler.py` (new) and `tests/integration/test_schema_proposal_handler_pg.py` (new). G09: the reply is never approval or publication. A persisted row is `pending` and never effective. A foreign `tenant_id` in the payload is ignored. A replay is idempotent on the durable key (`pg_store.py:672-677`).
5. Reader reload (same replay file as step 1): publish revision N, load, publish N+1, load again with the **same** reader instance. It returns N+1's exact bytes without a restart. Then attempt a rejected candidate and a stale-predecessor candidate (expected previous = N). Both are refused, and the same reader still returns N+1's exact bytes.
6. `scripts/domain_spec_operator.py` (and `app/services/domain_spec_workflow.py` only if needed): the operator decision recorder.
   - Its trigger is the code fact, not the step 1 replay. Step 1 runs under `TESTING`, where the API is allowed, so it cannot show the refusal. The refusal outside local/dev/test is established at `converge.py:976` and `auth.py:49`.
   - Build it subject to operator decision 10 only.
   - It writes through the existing `pg_store.persist_schema_proposal_batch` (`app/services/pg_store.py:664`), with a named reviewer and an exact-digest binding.
   - Unit tests in `tests/unit/test_domain_spec_operator_*.py` run with `L9_ENVIRONMENT` set to a tenant-serving value such as `staging`. They prove two things there: the HTTP approval route refuses, and the recorder still records a valid decision and refuses an unbound or stale one.
7. `docs/runbooks/native-domain-publication.md`:
   - The end-to-end operator procedure, with the reader-consumption and reload evidence from steps 1 and 5.
   - Replace the line 140 "acknowledgement-only" row with the new pending-audit behavior.
   - Keep the line 139 worker hold as "never enabled".
   - F4 and the CRM boundary are unaffected: no step here launches converge, sweep or a provider call.

**Frozen write set**: `app/services/chassis_handlers.py` (`handle_schema_proposal` only); `app/services/contract_enforcement.py` (the `schema-proposal` entry only); `scripts/domain_spec_operator.py`; `app/services/domain_spec_workflow.py` (missing step only); `docs/runbooks/native-domain-publication.md`; `tests/unit/test_native_domain_workflow.py`, `tests/unit/test_effective_domain_reader.py`, new `tests/unit/test_domain_spec_operator_*.py`, new `tests/unit/test_schema_proposal_handler.py`; `tests/integration/test_native_domain_publication.py`, new `tests/integration/*_pg.py`; a lane evidence doc in this campaign directory. Outside the set: `app/api/v1/converge.py`, `app/core/auth.py` (#488), `app/services/workers/schema_promotion_worker.py` (never enabled), `app/services/pg_store.py` (reused, not changed), any HTTP approval route.

**Preserved contracts**:
- EIE-SEC-03: direct access only in local/dev/test.
- Approval binds owner/tenant/domain/node/digest, a named reviewer and a reference.
- The proposal DB is audit-only: a pending row is never effective.
- A revision is exactly `spec.yaml` + `receipt.json`.
- `current.json` CAS via `expected_previous_sha256`.
- The reader never falls back (`DomainPublicationError`).
- The runbook line 139 hold.
- EIE-SEC-01: the packet tenant only.

**Acceptance trace**: G01, G04 (exact-byte review), G06 → step 1; G02, G03, G05, G07 → step 2; G08 → step 3; G09 and the schema-proposal gap → step 4; reader reload → step 5; X02 → combined revision.

### 6.4 Sequencing

Lanes 1 and 3 start at once; their write sets are disjoint. Lane 2 starts at
once with its C01 harness (step 1), which touches no Lane 1 file. Its planner
and ranking change (steps 2-5) merges after Lane 1's baseline tests land, and
C07 runs on the combined revision. The three write sets are pairwise disjoint:
`app/engines/handlers.py` belongs to Lane 2 alone, and `chassis_handlers.py`
and `contract_enforcement.py` to Lane 3 alone. No write set intersects an open PR's files;
Lane 3 must not edit the #488 test files.

## 7. Unknowns (stated once)

1. Deployed Gate revision and whether it carries `ENRICH-SWEEP-01` ownership — no deployment inventory reachable.
2. The production sweep consumer — it lives in IB-Odoo_19, outside the campaign repository set; EIE's own contract names only `converge` for Odoo.
3. CEG deployment `health_commercial_mode_enabled` / `health_entitled_tier` — deployment configuration is not in source.
4. How operators record schema decisions in tenant-serving environments today, and which tenants have native publications.
5. EIE product manifest — absent from `.github` @ `acbd296`.
6. Incremental value of corrective retrieval — measured by C01, not inferable statically.
7. Real provider invoice reconciliation for sweep spend — no billing source in the repository.

## 8. Operator decisions (activation settings; none stops the builds in section 6)

1. **Sweep live spend cap** for S10. Options: (a) keep the $5/tenant/UTC-day default; (b) lower, e.g. $1; (c) no paid run this campaign, S10 recorded as not run.
2. **Sweep proof environment.** Options: (a) the e2e `gate_loop` rail only (real Gate + CEG, deterministic provider, no spend); (b) a named staging environment with the real provider; (c) the rail first, then staging.
3. **Sweep flag outside the rail.** May `L9_ENRICHMENT_SWEEP_ENABLED=true` be set in the staging environment of decision 2, restored on failure? Options: (a) yes; (b) rail only.
4. **Live candidate set** for S10. Options: (a) at most 10 `plasticos` records; (b) at most 10 `synthneutral` records; (c) the operator supplies the list.
5. **Production sweep consumer.** Options: (a) add IB-Odoo_19 to the campaign set and wire its caller in a separate lane; (b) accept the rail's `odoo-gl` driver as the proof now and route an owner task to IB-Odoo_19.
6. **Corrective improvement threshold** for C01. Options: (a) any strictly positive valid-field gain with no extra provider calls; (b) at least 5 percentage points at cost no higher than baseline; (c) the operator sets a value.
7. **Corrective flag in cartridges.** If C01 passes, may a tenant cartridge set `corrective_retrieval_enabled: true`? Options: (a) yes, for named tenants after C07; (b) the code ships off everywhere and a later decision turns it on.
8. **Schema replay storage.** Options: (a) a disposable temp root and disposable PostgreSQL only; (b) a named non-production publication root.
9. **CEG health tier in the proof environment.** Options: (a) commercial mode off (full capability); (b) commercial mode on with `discover` or higher.
10. **Schema decision recorder.** The HTTP approval route refuses outside local/dev/test (`converge.py:976`, `auth.py:49`). May Lane 3 add the operator CLI decision subcommand (step 6)? Options: (a) yes; (b) no, document the local/dev procedure only.

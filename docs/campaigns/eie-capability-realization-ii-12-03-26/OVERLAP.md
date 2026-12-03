# Realization II — overlap matrix for lanes A and D

Lane R2-AD · baseline EIE `main` `1a639d17`. Lane R2-BC writes `lanes/BC_OVERLAP.md` in parallel. Together the two files are the D3 combined matrix (EXECUTION.md §1).

Lane B and C write sets are taken from the pack (CAMPAIGN.md, "Concurrency"), because R2-BC had published no branch when this was written (PHASE0 §2). They are candidates, not verified write sets. Every row below gives:
- the overlapping path and symbol;
- whether the overlap is textual (`git merge-tree` would conflict), semantic (the same behavior is read or changed), or none;
- the **owner** (who decides the content);
- the **predecessor** (what must land first, or which head to stack on).

## 1. Lane A and D candidate write sets (from the lane documents)

| Candidate | Status | Paths and symbols |
|---|---|---|
| A-1 retire | proposed | delete `app/services/outcome_delegator.py`, `app/models/events.py`, `tests/services/test_outcome_delegator.py`; edit `tests/compliance/test_module_reachability.py` (`UNREACHABLE_BASELINE` line 113, comment 96-102); append to `AGENTS.md`; edit `TODO.md:97`; conditional `Repo.mk` line (if #502 has merged) |
| A-2 sweep rank | deferred | `app/engines/enrichment_sweep.py` `rank`; new read `pg_store.graph_return_open_entities`; `docs/contracts/enrichment-sweep.md` rank text |
| D-1 retire | proposed | delete `app/agents/data_hygiene.py`; edit `tests/test_agents.py` (import line 11, `TestDataHygiene` 195-247); edit `tests/compliance/test_module_reachability.py` (`UNREACHABLE_BASELINE` line 105) |
| D-2 format check | blocked | `app/engines/spec_types.py` (`_validate_scalar_declaration`, `_check_string`, new `_check_format`); `docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md`, `EIE_NATIVE_YAML.md`, `EIE_NATIVE_VERSION_POLICY.md`; a cartridge fixture |
| A-5 replay identity | proposed | `app/services/chassis_handlers.py` `handle_community_export` (third argument `packet`; envelope `idempotency_key`); `app/services/graph_return_channel.py` `build_graph_inference_result_envelope` (optional `idempotency_key`); `tests/services/test_chassis_handlers.py`, `tests/services/test_graph_return_channel.py` (call sites) |
| A-3, A-4, D-3, D-4 | no change | none |

## 2. Against lanes B and C

| # | Path / symbol | A/D side | B/C side (pack candidate) | Overlap | Owner | Predecessor and rule |
|---|---|---|---|---|---|---|
| O1 | `tests/compliance/test_module_reachability.py` `UNREACHABLE_BASELINE` (lines 105, 111-113) | A-1 removes line 113; D-1 removes line 105 | B retiring `app.services.inference_rule_registry` removes line 112 (and possibly `app.services.contract_enforcement`, line 111) | **textual**: lines 111-113 are adjacent; separate PRs editing 112 and 113 conflict in `merge-tree` | repository compliance rule ARCH-004 (the test itself); content decided by each retiring lane | Put A-1 and D-1 in **one** D4 PR (same owner, R2-AD). B stacks on that PR's head, or merges main after it lands. Never parallel edits of 111-113. |
| O2 | `app/engines/convergence_controller.py` admission (`_admission` 1055, `_type_defect` 1083, `_typed_entries` 1092, `InferenceBridge(admit=…)` 280-286), graph-return block 405-418, settle 756, `_apply_graph_targets` 1116 | A-4 regression witnesses read it; no A or D delta edits it | B: inference bridge and admission; C: provider path and cost rate (#522 already edited lines in this file) | **semantic** for A-4 (seeding uses `_type_defect`) and for D-2 (admission reads `value_defects`); no textual overlap from A or D | B owns admission changes; C owns the provider and cost path; A owns graph-return claim and settle | A01-A05 must be rerun on B's and C's candidate heads (X02). No A/D predecessor. |
| O3 | `app/engines/spec_types.py` (`value_defects` 339, scalar checks 232-290) | D-2 adds `format` | B03 "wrong type/unit" may change type or unit checks | **semantic**, and **textual** if both edit `_check_string` or `_validate_scalar_declaration` | shared declaration grammar; its contract is `EIE_NATIVE_DOMAIN_SPEC.md` | D-2 is blocked. If admitted, it is serialized **after** any B grammar change (predecessor: B's admitted head). |
| O4 | `app/engines/enrichment_sweep.py` (`rank` 416, `targets_for` 435, `reservation_estimate` 127, `actual_cost` 132) | A-2 would edit `rank` | C: sweep budget and cost accounting (`reservation_estimate`, `actual_cost`, cost tracker) | **semantic**: ranking decides which converges spend the budget; textual only if both edit `rank` | `enrichment-sweep.md` (sweep owner) | A-2 is deferred. If admitted, it stacks on C's admitted head and reruns C06 and A06 together. |
| O5 | `app/services/graph_return_channel.py`, `pg_store` graph-return functions (2196-2720), migration 006 | A (A-2 adds one read; A-5 adds an optional envelope keyword) | none in B or C | none | Lane A | — |
| O5a | `app/services/chassis_handlers.py` (`handle_community_export`, `register_all_handlers`) | A-5 edits `handle_community_export` | none in B or C. It is in the **C-13 transport lockstep set** (`AGENTS.md:178`) with `app/main.py`, `chassis_endpoint.py`, `orchestration_layer.py`, `handlers.py`, `graph_sync_client.py`, `packet_router.py`, `gate_client.py` and `gate_ingress.py`. | **semantic** (C-13 alignment); no textual overlap with any open PR | C-13 transport bundle (`AGENTS.md` C-13, `tools/l9_enrichment_manifest.yaml`) | A-5 lands as its own C-13-reviewed change. Any other campaign lane touching a C-13 file (for example C's provider path in `handlers.py`) serializes with it at D4. |
| O6 | `app/models/events.py`, `app/services/outcome_delegator.py` | A-1 deletes | none | none | Lane A | — |
| O7 | `app/agents/data_hygiene.py`, `tests/test_agents.py::TestDataHygiene` | D-1 | none | none | Lane D | — |
| O8 | Response and provenance contracts (`converge/response.v2.md`: `graph_seeded`, per-field evidence) | read only (A-4, D03) | B adds inference provenance; C adds provider provenance | **semantic** (shared answer shape) | converge contract owner (`docs/contracts/converge/`) | Any B or C change to the v2 shape reruns D03 (evidence byte-equality) on the combined head. |
| O9 | `docs/campaigns/eie-capability-realization-ii-12-03-26/` | `PHASE0_REFRESH.md`, `OVERLAP.md`, `lanes/A_*`, `lanes/D_*` | R2-BC: `lanes/B_*`, `lanes/C_*`, `lanes/BC_OVERLAP.md`; CTO #526: pack, plan, ledger | none (disjoint files) | each lane | any order |

## 3. Against open PRs (heads in PHASE0 §2)

| PR | Overlapping path | With | Overlap | Owner | Predecessor and rule |
|---|---|---|---|---|---|
| #502 `ci/pr-fast-coverage` `dffc51ae` | `Repo.mk` `repo-test-fast` literal list names `tests/services/test_outcome_delegator.py` and `tests/test_agents.py` (and B's `tests/services/test_inference_rule_registry.py`); `tests/ci/test_pr_test_coverage.py` fails on a collected file in neither the list nor `pr_service_bound_tests.json` | A-1 (deletes a listed file); D-1 (keeps `tests/test_agents.py`, so no effect) | **semantic** (a listed path stops existing) and **textual** if the retire PR edits the same `Repo.mk` lines | #502 (lane PR-FAST-COVERAGE) | #502 is older. Whichever lands second makes the edit: if #502 lands first, A-1's PR removes the line; if A-1 lands first, #502 must be refreshed from main and drop the line. B's retirement follows the same rule. |
| #500 `ci-core-analyze-01/deep-guard` `1b4d0434` | `tools/changed_integration.py`, `tests/deep_guard_selection.py` (selects integration files a PR changes) | none: A/D change no `tests/integration/**` file | none | #500 | — |
| #488 `scan-auth/hash-api-key-helper` `67baca6c` | `app/core/auth.py`, `tests/integration/test_converge_api.py` | none | none | #488 | — |
| #525 S10 `38e51ec2` | Realization I campaign docs and receipt | none | none | S10 | — |
| #526 CTO pack `6ac0653c` | the same directory, different files | none (disjoint) | none | CTO | any order |
| #527 N12 `e771d6d5` | `tests/e2e/gate_loop/*` | none | none | N12 | — |
| merged #522 (`e88c0bad`) | `convergence_controller.py`, `search_optimizer.py`, `perplexity_client.py`, `sonar_clamp.py` | O2 (C side) | already in the baseline | C / S10a | baseline |

## 4. Items outside this lane's write paths, routed to the CTO

| # | Item | Why it is not fixed here | Proposed owner |
|---|---|---|---|
| R1 | `AGENTS.md:357` is stale (it claims `test_outcome_delegator.py` fails at collection; 21 tests pass) | outside the write paths; `AGENTS.md` is append-only | the A-1 D4 lane (a dated append), or any docs lane the CTO names |
| R2 | `TODO.md:97` is stale (it claims `POST /v1/outcomes` is live) | outside the write paths | the A-1 D4 lane |
| R3 | D-3: the MCP `data_hygiene` tool contract says "quality assessment", but the tool runs `enrich` with autonomous approval; `ingress.mcp.enabled: true` while no server is constructed | the agent and MCP surface is excluded (autonomous agents); fixing it changes a contract | CTO decision: a separate agent-surface initiative |
| R4 | D-2: a `format` key in the shared grammar is a domain-spec contract change | crosses lanes (B's grammar) and contracts | CTO-QUESTION at D3 |
| R5 | A-2 would amend the sweep's ranking contract | contract text | CTO-QUESTION at D3, only if A06 shows a gain |
| R6 | CEG and Gate were not attached (the committed brief in #526 names them as read-only peers; my CTO ASSIGN did not). CEG producer facts rest on EIE's pin test. | the repository set must be settled at bootstrap, not mid-lane | CTO |

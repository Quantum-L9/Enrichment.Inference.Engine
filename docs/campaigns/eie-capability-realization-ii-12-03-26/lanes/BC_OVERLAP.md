# Lanes B and C — overlap matrix (Phase 0, D1)

| Field | Value |
|---|---|
| Lane | R2-BC, contract `eie-r2-bc` |
| Inputs | [`B_INFERENCE_RULES.md`](B_INFERENCE_RULES.md) §7, [`C_PROVIDER_INTELLIGENCE.md`](C_PROVIDER_INTELLIGENCE.md) §7. Pack [`../CAMPAIGN.md`](../CAMPAIGN.md) § Concurrency; [`../EXECUTION.md`](../EXECUTION.md) gate D3 (this file joins `OVERLAP.md` from R2-AD) |
| Baseline | EIE `origin/main` `1a639d173e5815e9d55bbf76c4cb07e2225eb298` |
| Open PRs observed | 2026-12-03 ~19:30Z (REST): #488 `67baca6c`, #500 `1b4d0434`, #502 `dffc51ae`, #525 `85a2062a`, #527 `e771d6d5`. #526 (the pack) merged as `0b5c049e` during this lane |
| Lanes A and D | R2-AD has not published (no `agent/eie/r2-ad-discovery` on origin at the time of writing). Their surfaces below come from the pack's candidate list plus the symbol map gathered for this lane. **Each A/D row is provisional** until reconciled against `OVERLAP.md` |

Labels: **O** observed, **I** inferred, **U** unknown.

## 1. Candidate write sets (B and C)

Nothing here is admitted. These are the D3 proposals.

| Candidate | Files : symbols | Stores / migrations | Config keys | Contracts |
|---|---|---|---|---|
| B-R retire registry | `app/services/inference_rule_registry.py` (whole); `tests/services/test_inference_rule_registry.py`; `tests/unit/test_scan72_broad_except.py` (registry case `:177-188`); `tests/compliance/test_module_reachability.py` `UNREACHABLE_BASELINE` (`:112`); `TODO.md:112`; `docs/gap-fixes-sdk-README.md:35` | none | none | none |
| B-INERT retire dialects | `config/inference_rules.yaml`; `config/domains/{account,company,contact,opportunity}.yaml` `derivation_rules`; `kb/plastics_recycling.yaml` `inference_rules`; `app/services/kb_resolver.py:36,53,103-106,212` (`KBIndex.inference_rules`) | none | none | none |
| B-ADM direct-access HTTP converge admission (P3) | `app/api/v1/converge.py` `converge_single` `:637-717`, batch `:752-843` (pass `domain_spec`, `node_label`) | none | none | direct-access `/v1/converge` behavior in local/dev/test (off-type derived values refused); no tenant-serving effect |
| C-W/C-Q/C-F retire waterfall | `app/services/enrichment/**` (`waterfall_engine.py`, `consensus.py`, `uncertainty.py`, `kb_resolver.py`, `quality_scorer.py`, `__init__.py`, `sources/perplexity_adapter.py`, `README.md`); `config/{waterfall_config,provider_config,enrichment_sources,quality_thresholds}.yaml`; waterfall tests (C §7); `docs/contracts/dependencies/_index.yaml:94-97`; `workflow_state.md`; `TODO.md:161-185`; `tests/contracts/test_contract_todos_gaps.py:265` | none | none | `docs/contracts/dependencies/_index.yaml` |
| C-A defer adapters | `tests/compliance/test_module_reachability.py` `STAGED_ARTIFACTS` (`:51-90`); vendor dependency yamls `:14-15` wording | none | `*_api_key` unchanged | vendor yamls (descriptive) |
| C-K1 count calls | `app/engines/convergence/cost_tracker.py` `CostTracker.record_pass`, `to_summary`; `app/services/perplexity_client.py` `SonarResponse`, `_sync_call`; `app/engines/enrichment_orchestrator.py` `_process_variation_results:570-599` | none | none | `response.v2` `feature_vector.cost_summary` (additive) |
| C-K2 direct-access status cost (**deferred**, P3) | `app/engines/convergence_controller.py:1251-1254`; `app/engines/convergence/loop_state.py:47`; `app/api/v1/converge.py:898` | `convergence_runs` (U whether `cost_summary` is persisted) | none | direct-access `GET /v1/converge/{run_id}` (value) |
| C-P provider provenance | `perplexity_client.SonarResponse`; `enrichment_orchestrator._process_variation_results:570-599`, response build `:399-421`; `app/models/schemas.py` `EnrichResponse:309-353` | `enrichment_results` payload (I) | none | `EnrichResponse`, `docs/contracts/converge/response.v2.md`, CEG packet (peer) |

No B or C candidate adds a migration, a table, a queue, a config key or a fixture store (O by construction). No B or C candidate touches a Realization I surface (X01): `enrichment_sweep.py`, `sweep_store.py`, `sweep_handlers.py`, `convergence/corrective_retrieval.py`, the schema publication path (`domain_spec_workflow.py`, `domain_yaml_reader.py`, `scripts/domain_spec_operator`) or `app/core/sonar_clamp.py`.

## 2. Lane A and D surfaces used for the comparison (provisional, I)

| Lane | Surfaces (`file:symbol:line` at baseline, O) |
|---|---|
| A outcome feedback | `app/services/graph_return_channel.py` (`GraphReturnChannel.submit:331`, `_retain:351`, `claim_for_entity:442`, `settle:489`, `handle_graph_inference_result:638`); `app/services/pg_store.py` `GraphReturnTarget:2218`, `retain/claim/settle_graph_return_targets:2475/2556/2652`; `app/engines/convergence_controller.py` `_claim_graph_targets:925` (called `:411`), `_settle_graph_consumption:947` (called `:756`); `app/engines/meta_prompt_planner.py` `plan_pass:129`, `_rank_fields:304`; `app/services/outcome_delegator.py` (`UNREACHABLE_BASELINE`); migration `006` `graph_return_targets` |
| D data hygiene | `app/agents/data_hygiene.py` (`UNREACHABLE_BASELINE`); admission `convergence_controller._admission:1055`, `_admitted_entity:1070`, `_type_defect:1083`; `app/engines/spec_types.py` `value_defects`; `app/services/validation_engine.validate_response:53` (called `enrichment_orchestrator.py:489,595`); `app/engines/convergence/field_evidence.py` (`withheld_fields:63`, `build_field_evidence:167`, `check_response_v2:287`); `app/engines/handlers.admitted_fields:278`; possibly `inference_bridge_adapter.py` (pack) |

## 3. Overlap matrix

**Kind:**
- **T**: textual, the same file.
- **S**: semantic, a behavior or oracle dependency.
- **C**: a shared contract.

**Owner** is the lane whose change governs the shared surface. **Predecessor** lands first, and the other rebases or stacks on its exact head (CAMPAIGN.md).

| # | Surface | B/C candidate | Other party | Kind | Owner | Predecessor | Note |
|---|---|---|---|---|---|---|---|
| 1 | `tests/compliance/test_module_reachability.py` `UNREACHABLE_BASELINE:104-114` | B-R (remove `inference_rule_registry`, `:112`) | A (`outcome_delegator`, `:113`), D (`data_hygiene`, `:105`) | T | each lane owns its own entry | the **first lane admitted at D3**; the others rebase. The entries are adjacent lines in one set literal, so `git merge-tree` may report a conflict (I) | resolution is mechanical: remove each lane's own line |
| 2 | same file, `STAGED_ARTIFACTS:51-90` | C-A (add `app.services.enrichment.sources.*`) | A/D if either stages its module instead of retiring it | T | R2-BC for its entries | as row 1 | — |
| 3 | `app/engines/convergence_controller.py` | C-K2 (`:1251-1254`, cost summary; deferred, so this row is inactive unless C-K2 is taken up) | A (`:411,925-960,756`), D (`:1055-1088`) | T, disjoint hunks (I) | per hunk | none required: disjoint hunks merge cleanly unless D3 widens them. Rebase and rerun on the combined head | C-K2 must not move the `feature_vector` build, which A's planner signal and Realization I corrective signal read |
| 4 | `app/engines/enrichment_orchestrator.py` `_process_variation_results:570-599` | C-K1, C-P | D (`validate_response` called at `:595` inside the same function) | T + S | **D** (admission precedes provenance) | **D first** when both are admitted; C-K1/C-P stack on D's head | C-P provenance must describe only fields D admits |
| 5 | `app/services/perplexity_client.py` `SonarResponse`, `_sync_call` | C-K1, C-P | none of A/D (I); Realization I S10a (#522) already merged | T | R2-BC | none; must keep `tests/contracts/tier2/test_sonar_clamp_contract.py` green (X01) | `clamp_payload` call site `:289-291` unchanged |
| 6 | `docs/contracts/converge/response.v2.md`, `EnrichResponse` (`schemas.py:309-353`) | C-P (fields), C-K1 (`cost_summary.provider_calls`) | A (planner/target provenance), D (provenance, evidence state) | C | **CTO / contract owner**; CEG is a read-only consumer (peer) | contract change serialized through one PR. C-P is a CTO-QUESTION at D3 | X03: pinned CEG/Gate seam tests rerun |
| 7 | admission semantics (`_admission`, `_type_defect`, `value_defects`) | B-ADM routes HTTP converge through the existing admission; B03(c) oracle | D (may change the checks) | S | **D** for the check; R2-BC for the route wiring | **D first** if D changes `value_defects`/`_type_defect`, so B03(c) freezes against D's head; otherwise independent | B-ADM writes only `api/v1/converge.py` |
| 8 | `app/api/v1/converge.py` | B-ADM (`:637-843`, P3), C-K2 (`:898`, deferred) | none of A/D (I) | T, disjoint hunks, same lane | R2-BC | B-ADM alone; C-K2 later if taken up | both are direct-access routes (EIE-SEC-03); no tenant-serving effect |
| 9 | `app/engines/inference_bridge_adapter.py`, `inference/*` | none (B proposes no change to the active owner) | D (pack: "potentially the inference bridge") | — | D if it edits | — | B's B01-B06 baselines bind to the head after D, if D edits the bridge (S) |
| 10 | `TODO.md` | B-R (`:112`), C-W (`:161-185`) | A/D (U) | T | R2-BC | B-R and C-W in one PR, or sequential | — |
| 11 | `app/services/kb_resolver.py` (live KB resolver) | B-INERT (`:103-106,212`) | C-W deletes `app/services/enrichment/kb_resolver.py`, a different file | none textual | R2-BC | — | the live resolver's other behavior must be unchanged |
| 12 | `config/domains/*.yaml` | B-INERT | D (U: whether D treats `config/domains` field validation as a hygiene owner) | T/S, U | **U until `OVERLAP.md`** | ask at D3 | — |
| 13 | converge passes, tokens, sweep budget | C-K1 measures calls; C06 metrics | A (graph-target claim changes per-pass work), Realization I sweep | S | A (behavior), C (measurement) | C06 baseline recorded **after A lands**, or both baselines pinned to the same combined head | pack: A/C overlap on sweep budget and provider execution; no B/C write touches `sweep_store.py` |
| 14 | `tests/e2e/gate_loop/rail.py`, `test_rail_harness.py` | none (B-R leaves the CEG rule string) | #527 (N12) edits these files | none | N12 | — | B-R must not edit rail strings |

## 4. Open PRs

| PR | Head | Files | Overlap with B/C | Owner / predecessor |
|---|---|---|---|---|
| #488 SCAN-AUTH | `67baca6c` | `app/core/auth.py`, `CHANGELOG.md`, two docs, `tests/integration/test_converge_api.py`, `tests/test_pr22_converge_endpoint.py`, `tests/test_pr22_fields_endpoint.py`, `tests/unit/test_auth_hash_api_key.py` | **S/T risk with B-ADM:** #488 edits HTTP converge tests. B-ADM's tests go in a **new** file so they do not collide | #488 predecessor for those test files |
| #500 DEEP-GUARD | `1b4d0434` | `.github/workflows/ci.yml`, `docs/ci/CI-DEDUP-EIE.md`, `tests/ci/test_changed_integration.py`, `tests/deep_guard_selection.py`, `tools/changed_integration.py` | none textual. S: integration-test selection will pick up B-ADM/C changes; no action | — |
| #502 PR-FAST-COVERAGE | `dffc51ae` | `Repo.mk`, `tests/ci/pr_service_bound_tests.json`, `tests/ci/test_pr_test_coverage.py`, lane doc | **S, and T on deletion.** #502's `Repo.mk` names `tests/services/test_inference_rule_registry.py`, `tests/test_waterfall_enrichment.py`, `tests/test_waterfall_autoregister.py`, `tests/test_enrichment_sources.py`, `tests/integration/test_consensus_enrichment.py` (O, head `dffc51ae`). Deleting any of them under B-R or C-W must remove them from that list in the same PR | **#502 predecessor**: B-R and C-W stack on main after #502 merges, or edit `Repo.mk` themselves if #502 merged first |
| #525 S10 live proof | `85a2062a` | `.gitleaksignore`, S10 lane doc, S10 receipt | none | — |
| #527 N12 | `e771d6d5` | N12 lane doc, `tests/e2e/gate_loop/rail.py`, `rail.sh`, `test_rail_harness.py` | none textual (row 14). #527 changes the converge schema the rail sends (`REQUIRED_SCHEMA`); B-ADM must keep the rail's SDK path, not HTTP, so no S overlap (I) | — |
| #526 pack | merged `0b5c049e` | pack files | none (disjoint write paths) | — |

## 5. Serialization proposal for D3

1. Each lane's own `UNREACHABLE_BASELINE`/`STAGED_ARTIFACTS` edit in admission order (row 1-2).
2. #502 before B-R/C-W deletions (§4).
3. D before C-K1/C-P (row 4) and before freezing B03(c) (row 7).
4. A before the C06 baseline is recorded (row 13), or both on one pinned combined head.
5. The C-P/C-K1 contract change in a single contract PR owned by the CTO (row 6).

Everything else in B and C is disjoint from A, D and the open PRs and may proceed independently once admitted.

D3 priority after the BC-F1 audit correction:
- **P1 (tenant-serving value or retirement):** C-K1, C-P, B-R, B-INERT, C-W/C-Q/C-F.
- **P3 (direct-access only, local/dev/test under EIE-SEC-03):** B-ADM, complete.
- **P3 (deferred):** C-K2 and C-D. These change no ordering above. Row 7 binds only if B-ADM is admitted.

## 6. Unknowns

- **U:** R2-AD's actual candidate write sets. Rows 1, 3, 4, 7, 9, 12 and 13 are reconciled when `OVERLAP.md` lands.
- **U:** whether `state.cost_summary` is persisted (C-K2 store impact).
- **U:** row 12 ownership of `config/domains/*.yaml`.

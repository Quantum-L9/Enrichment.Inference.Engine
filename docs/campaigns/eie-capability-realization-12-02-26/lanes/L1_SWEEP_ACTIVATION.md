# L1 Enrichment sweep activation

Campaign `eie-capability-realization` · lane L1 · EIE capability 3.
Plan: `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md` §1.1, §3.1, §6.1
(PR #504). The operator decisions D7, D8 and D9 override the freeze wherever they differ.

## Objective

Wire the default-disabled sweep into a proven, end-to-end working path that a real Gate-routed
consumer calls and reads. Reuse the existing engine, handlers, store, ledger and stale recovery.
Repair only gaps you demonstrate.

Not allowed:
- a scheduler, a new budget store, or a parallel orchestration path;
- any CRM mutation;
- any change to the code default of `l9_enrichment_sweep_enabled` (it stays false; activation is
  deployment configuration);
- paid provider calls;
- anything for hierarchical synthesis.

Graph-return must never launch a converge, sweep or provider call (F4).

## Acceptance

- S01: with the flag off, both sweep actions reply `disabled`, `advertised_actions` excludes both,
  and converge stays registered.
- S02: with the flag off, the registration payload is exactly the converge-only set.
- S03: on the e2e gate_loop rail (real Gate, real CEG, TEST_ONLY packs, deterministic provider
  double, flag on inside the rail only), the `odoo-gl` consumer submits `enrichment-sweep`, EIE
  calls CEG `health-assess`, runs canonical converge with the pinned cartridge, stores the result,
  and the same consumer retrieves it paged through `enrichment-sweep-results`. A probe in
  `tests/e2e/gate_loop/probes` is that consumer. A mocked consumer is not proof.
- S04: an assess stub with no gap, or with an absent entity, yields a `readiness_absent` or
  not-ready skip with zero converge calls.
- S05: on disposable PostgreSQL, concurrent `reserve` calls near the cap never overspend, across
  two tenants and two UTC days.
- S06: a replayed `(tenant, idempotency_key)` returns the original answer with no new reservation.
- S07: a converge reply without valid `tokens_used` charges the reservation.
- S08: a stale worker is closed by `close_stale_sweeps`, and a partial failure is never counted
  `completed`.
- S09: page size, cursor and TTL purge work, and a cross-tenant lookup returns `sweep_not_found`.
- No CRM mutation path is reachable from either sweep handler. Graph-return never starts a
  converge, sweep or provider call.
- `make test-fast` and `make check` pass, and the pg-integration job passes, at the PR's head.

## Preserved contracts

- `docs/contracts/enrichment-sweep.md` §§1-7
- advertised ⊆ implemented ⊆ runtime-allowed
- converge request and response v2 unchanged
- `sweep_budget_ledger` schema (migration 004) unchanged
- Gate `enrichment-sweep-route.md`
- CEG `BatchHealthRequest` and `EntityHealthResponse` shapes

## Out of this repository and deferred

- The production consumer `odoo-plasticos-v1` (IB-Odoo_19) is an owner task outside this
  repository (D9.5). S10, the live bounded proof, is deferred: no paid calls tonight (D9.1).

## Evidence

Builder evidence on branch `agent/eie/l1-sweep-activation` from `origin/main` `9804a49`. Local
runs used a disposable PostgreSQL 16 container (`EIE_REQUIRE_INTEGRATION=1`, so nothing skips).

| Case | Proof | Local result |
|---|---|---|
| S01 | `tests/unit/test_sweep_activation.py` `test_s01_*` (three tests: both actions `disabled` with no CEG call, converge or reservation; neither action advertised; converge and both sweep handlers still registered and runtime-allowed; code default false) | pass |
| S02 | `test_s02_flag_off_registration_is_exactly_the_converge_only_set` (`build_node_registration` → `converge`, `graph-inference-result`, `enrich`, `enrich-and-sync`); `test_s02_flag_on_registration_adds_exactly_the_sweep_pair` | pass |
| S03 | `tests/e2e/gate_loop/probes/sweep_consumer_probe.py` is the `odoo-gl` consumer: submit → poll → page by cursor → replay → cross-tenant read, all through Gate with the driver's real `GateClient`; launcher `tests/e2e/gate_loop/driver/sweep_probe.sh`. Its verdict is held to this text by `tests/unit/test_sweep_consumer_probe.py` (PASS needs every part, including a stored result for every accepted candidate; each missing part is a named FAIL; `disabled` is BLOCKED). The rail runs it as case `sweep_consumer` → `S03` in `tests/e2e/gate_loop/rail.py` (verdict mapped one to one; no document is NOT_RUN), and the rail's EIE service sets `L9_ENRICHMENT_SWEEP_ENABLED: "true"` in `compose.gate_loop.yml` only (CTO ANSWER L1, D9.3; the hmac overlay does not touch the flag and is unchanged) | **NOT RUN** here: rail unavailable in the builder container (`/root/l9e2e/gate_loop/run.env: No such file or directory`; no rail images). `EIE_E2E_GATE_LOOP=1 pytest tests/e2e/gate_loop` runs it in CI's deep tier |
| S04 | `test_s04_not_ready_candidates_are_skipped_with_zero_converge[no-gap, absent-entity]`: `no_readiness_gaps` / `readiness_absent`, zero converge, zero reservations | pass |
| S05 | `tests/integration/test_sweep_activation_pg.py` `test_s05_*`: 100 interleaved concurrent `reserve` calls over two tenants × two UTC days, each cell at $4.40 of $5.00; exactly two $0.30 grants per cell, never over the cap; a capped cell never blocks another | pass |
| S06 | `test_s06_replay_returns_the_original_answer_with_no_new_reservation` (unit) and `test_s06_a_replay_returns_the_original_answer_and_reserves_nothing` (PostgreSQL: ledger, result rows and sweep rows unchanged) | pass |
| S07 | `test_s07_a_reply_without_valid_tokens_used_charges_the_reservation[absent, null, bool, negative, string]`: spent = the full reservation; `test_s07_a_valid_tokens_used_charges_only_what_was_spent` | pass |
| S08 | `test_s08_a_partial_failure_counts_only_completed_replies_as_enriched` (completed, degraded, raised, failed → `enriched` 1); `test_s08_a_stale_sweep_is_closed_*` (unit) and `test_s08_close_stale_sweeps_closes_a_dead_worker_and_counts_only_completed` (PostgreSQL, through `sweep_handlers.close_stale_sweeps`) | pass |
| S09 | `test_s09_results_page_by_the_configured_size_and_cursor` (page size 2 → 2, 2, 1; cursors `2`, `4`, end; a repeated request is the same page), `test_s09_an_expired_sweep_is_not_found_then_purged_by_the_sweep_action`, `test_s09_another_tenant_gets_sweep_not_found` (PostgreSQL) | pass |
| CEG refusal visible | `test_a_ceg_failure_packet_is_readiness_failed_in_the_results`: the production `_gate_assess` over a router answering `NodeOperationFailedError` → every candidate skipped `readiness_failed` in `enrichment-sweep-results`, zero converge | pass |
| EIE → CEG seam | `test_the_production_assess_sends_only_health_assess_to_the_graph_node`: the only route is `(GRAPH, health-assess, tenant)` with the sweep's assess idempotency key | pass |
| No CRM mutation | `test_no_crm_mutation_path_is_reachable_from_the_sweep` (no writeback/Odoo/CRM import or name in the three sweep modules); `test_the_sweep_handlers_reach_only_health_assess_and_canonical_converge` | pass |
| F4 | `test_graph_return_never_starts_a_converge_sweep_or_provider_call` (`app/services/graph_return_channel.py` imports no handler or sweep module and names no converge, sweep or enrichment entry point) | pass |

Repairs: none. Every acceptance case passed against the existing engine, handlers and store, so
no gap was demonstrated and `app/` is unchanged (lane rule: repair only demonstrated gaps).

Contract: `docs/contracts/enrichment-sweep.md` §1 now cites Gate's ENRICH-SWEEP-01 ownership
(Constellation.Gate `142dec4`: `routing/hand_curated_owners.py`, `routing/action_ownership.py`,
`docs/contracts/enrichment-sweep-route.md`) and the rollout precondition "deployed Gate at or
after `142dec4`". The deployed Gate revision is UNKNOWN.

Repository gates at the builder head: `make check` pass (ruff, format, strict mypy, ratchet);
`make test-fast` pass (`PR-fast: tests=4753 passed=4750 skipped=3`). The pg-integration job and
the deep-tier rail run are CI's.

### L1b — S03 rail run and repair

The CTO ran the real rail at `main` `7c689a4` (Gate `9e4d943`, CEG `296082d`, ed25519,
`--cases sweep_consumer`). S03 ran end to end for the first time: the sweep was accepted through
Gate, CEG `health-assess` answered, converge ran, and 2 results were stored and paged back by
`odoo-gl` (`stats {enriched: 2, targets_dropped_undeclared: 8}`). It was judged FAIL for three
reasons. Classification, from code:

| Reason | Class | Evidence | Repair |
|---|---|---|---|
| `gl-sweep-st-{1,2}: resolution.cartridge_sha256 missing` | probe defect | Response v2 §10.1 keeps the key always present; its value is the published spec digest, or null for an unpublished revision (`app/engines/converge_request_v2.py` `resolution_echo`). The rail's EIE runs `L9_ENVIRONMENT=test`, where `DomainYamlReader` serves the checked-in cartridge unpublished (`app/main.py` `require_published`), so `source_sha256` is None and the reply carries `null`. The sweep passes the sha whenever the reader has one (`enrichment_sweep.converge_body`) and always pins `version`: no provenance is dropped | The probe requires the key present with a null or 64-hex value, and now also requires `cartridge_version` to equal the rail cartridge's `0.1.0` (held against `cartridges/synthneutral/spec.yaml` by a unit test): stricter on the pin, correct on the digest |
| `another tenant could read the sweep` | **product defect** (contract §7), not an isolation breach | The handler reads the tenant from the packet (`constellation_node_sdk.runtime.execution._invoke_handler`: `packet.tenant.org_id`) and the store filters every lookup by tenant (S09 PostgreSQL tests). But `SweepRefusedError` declared no SDK `problem`, so with internal errors hidden the SDK sent every refusal as `error: SweepRefusedError`: the contract's "message begins with the code" never reached a consumer, and the probe could not tell a `sweep_not_found` refusal from a read | `SweepRefusedError.problem = {code, message}`: the failure packet carries `error = <code>` and a message beginning with it; the detail of `sweep_store_unavailable` and `cartridge_unavailable` (database or loader text) is withheld. `tests/unit/test_sweep_refusal_codes.py` runs the real SDK `create_error_transport_packet` over the real handlers: red before (6/6), green after. The probe also treats a failure packet Gate returns (rather than raises) as a refusal, reports an answer as a read, and an uncoded refusal as unattributed |

Also tightened (CodeRabbit, optional on #505): S03 needs at least one `completed` stored reply;
all-failed or all-degraded replies prove routing and storage, not enrichment.

The rail re-run on this branch's head is the CTO's (D10).

**Finding (L1b, floating Core ref).** The required gitleaks range scan is Core's `org-ci.yml` `jobs.gitleaks`, attached by organization ruleset 21895545 (`.github/workflows/gitleaks.yml:40-41`); its Core rules are written inline at `org-ci.yml` (`cat > "${core_rules}"`, line 356 at `main`) with gitleaks pinned at line 341 (`GITLEAKS_VERSION="8.24.3"`).
This repository cannot see the ref the ruleset runs, so `tests/ci/test_gitleaks_config_contract.py:180` reads that rule set from the floating branch `main` (`CORE_REF = os.environ.get("L9_CI_CORE_GITLEAKS_REF", "main")`).
A floating ref lets a Core edit change which `.gitleaksignore` fingerprints EIE accepts without any EIE commit, and it can diverge from what the ruleset actually executes.
Recommendation (Core's contract, not pinned here): Core runs the ruleset at a pinned commit sha and publishes it; EIE then sets the default to that sha (today's `main` is `cf4c06c3152a72de04b6324f6b8630288609fe91`).
S03 on the real rail: PASS at integrated `main` `627805f` (Gate `9e4d943`, CEG `296082d`, ed25519; 2 results paged, launcher rc 0, leak check clean), receipt under `receipts/combined_627805f/` (CTO, lane R1).

# Realization II — Phase 0 refresh (gate D0)

Lane R2-AD · contract `eie-r2-ad` · branch `agent/eie/r2-ad-discovery` · written 2026-12-03.

The pack ([README.md](README.md), [CAMPAIGN.md](CAMPAIGN.md), [ACCEPTANCE.md](ACCEPTANCE.md)) was decoded from the brief's base64 zip and verified before reading:

- the zip's sha256 is `7b23f73710309a46ebb44ae1f4aa9151fe398586b848a943bca21a25c00e4fc5` (6555 bytes);
- `sha256sum -c SHA256SUMS` reported OK for README.md `b1025629…6fc9`, CAMPAIGN.md `07172f04…5751` and ACCEPTANCE.md `99c358a9…e9da`.

This lane does not commit the pack. The CTO publishes it in PR #526 (CTO DIRECTIVE R2-AD, 2026-12-03).

Labels used throughout:
- **O** (observed): read in the named file at the named revision, or produced by a command run in this lane.
- **I** (inferred): a conclusion drawn from observed facts, not itself read anywhere.
- **U** (unknown): not established. The row says what would establish it.

## 1. Baseline

| Fact | Value | Label |
|---|---|---|
| EIE `origin/main` (fetched 2026-12-03 18:46Z) | `1a639d173e5815e9d55bbf76c4cb07e2225eb298` | O |
| Its tree | `08714690fe38f609d83490d824596f223d7ec540` | O |
| Its commit | `test(synthneutral): Station declares line_provenance; pin CEG at 84bd422 (#652) (N11) (#524)`, 2026-12-03T18:15:20Z | O |
| Pack historical census | `9804a499` (#501), 22 commits behind main | O |
| Pack last-reviewed head | `8cd64131` (#523), an ancestor of main, one commit behind | O |

Every inventory, test count and line reference in this lane is taken at `1a639d17` unless a row says otherwise.

## 2. Open pull requests

These were listed through REST `GET /repos/Quantum-L9/Enrichment.Inference.Engine/pulls?state=open`. Merge bases were computed locally against `origin/main` at `1a639d17`.

| PR | Head branch | Head SHA | Base (GitHub `base.sha`) | Merge base with main | Files changed |
|---|---|---|---|---|---|
| #527 | `agent/eie/n12-synthneutral-sync-execution-error` | `e771d6d5` | main `1a639d17` | `1a639d17` | 4: `tests/e2e/gate_loop/{rail.py,scripts/rail.sh,test_rail_harness.py}`, N12 lane doc |
| #526 | `cto/eie-r2-campaign-pack` | `6ac0653c` | main `1a639d17` | `1a639d17` | 11, all under `docs/campaigns/eie-capability-realization-ii-12-03-26/` (pack, EXECUTION, DECISIONS, decisions.json, ROSTER, briefs/**, PACK_SHA256SUMS) |
| #525 | `agent/s10/live-proof` | `38e51ec2` | main `1a639d17` | `1a639d17` | 2: S10 lane doc and `receipts/s10/s10_live_receipt.json` (Realization I directory) |
| #502 | `ci/pr-fast-coverage` | `dffc51ae` | main `9804a499` | `9804a499` | 4: `Repo.mk`, `tests/ci/pr_service_bound_tests.json`, `tests/ci/test_pr_test_coverage.py`, lane doc |
| #500 | `ci-core-analyze-01/deep-guard` | `1b4d0434` | main `9804a499` | `9804a499` | 5: `.github/workflows/ci.yml`, `docs/ci/CI-DEDUP-EIE.md`, `tests/ci/test_changed_integration.py`, `tests/deep_guard_selection.py`, `tools/changed_integration.py` |
| #488 | `scan-auth/hash-api-key-helper` | `67baca6c` | main `66f2b28e` | `59d617d0` | 8: `app/core/auth.py`, `CHANGELOG.md`, `tests/integration/test_converge_api.py`, `tests/test_pr22_*`, `tests/unit/test_auth_hash_api_key.py`, two lane docs |

Observations on the PR set:
- #488's merge base (`59d617d0`) differs from its stored `base.sha` (`66f2b28e`). GitHub's `base.sha` is the base tip when the PR was last synchronised, not the merge base. (O)
- #502 and #500 are 22 commits behind main. Mergeability on the current main was not probed in this lane. (U: needs `git merge-tree` per PR, which the CTO's integration step owns.)
- No PR touches a Lane A or Lane D runtime file. #502 is the only one that touches a Lane A/D test path: it names `tests/services/test_outcome_delegator.py` and `tests/test_agents.py` in `Repo.mk` `repo-test-fast` (see [OVERLAP.md](OVERLAP.md)). (O)
- Lane R2-BC has no remote branch at the time of writing (`git ls-remote origin 'refs/heads/agent/eie/r2-*'` returned nothing). Its write set is taken from the pack and brief only. (O)

## 3. Realization I acceptance changes since `8cd64131`

`8cd64131` is #523 itself. #522 is its parent. Only #524 lies strictly after it on main. All three are recorded because the brief names them.

| PR | Commit | Position | Runtime files | What changed, as it bears on lanes A-D | Label |
|---|---|---|---|---|---|
| #522 S10a sonar clamp | `e88c0bad` | parent of `8cd64131` | `app/core/config.py`, `app/core/sonar_clamp.py` (new), `app/engines/convergence_controller.py` (+12), `app/engines/enrichment_orchestrator.py` (+3), `app/engines/search_optimizer.py` (+47), `app/services/perplexity_client.py` (+14) | `L9_SONAR_MODEL_CLAMP` / `L9_SONAR_CONTEXT_CLAMP` pin every Perplexity request's model and context size. The loop's cost rate follows the clamp. Both default to `None`. No dollar limit. This is a Lane C surface. Lane A shares `convergence_controller.py` with it, but the hunk is in the rate and config path, not the graph-return claim and settle path. | O |
| #523 N10 close-out | `8cd64131` | the review head | none under `app/` | `docs/contracts/converge/response.v2.md` (nullable `cartridge_sha256`), the gitleaks pinned-ref test, and rail static registration (`tests/e2e/gate_loop/*`) | O |
| #524 N11 | `1a639d17` | main | none under `app/` | Synthneutral Station declares `line_provenance`. The CEG pin moves to `84bd422` (`tests/contracts/ceg_revision.py`). Fixtures and sync-field-set tests. No Lane A/D file. | O |
| N12 (in flight) | #527 `e771d6d5` | open | none under `app/` | Rail schemas name Station's required `title`. `rail.sh` exports `L9E2E_CEG_PACK_ROOT`. | O |
| S10 (in flight) | #525 `38e51ec2` | open | none | A live sweep proof document and its receipt ($0.244863 of $1, per the PR title). | O (title) / U (receipt contents not audited by this lane) |

Lanes A and D change no Realization I acceptance semantics. X01 (sweep activation, the corrective planner signal and governed schema publication) is unaffected by any candidate in this lane that is classified retire or no-op. (I, from the write sets in the lane documents)

## 4. Governing authority

| Fact | Value | Label |
|---|---|---|
| Mode | `coding_agent_mode.py on --workspace /home/user/enrichment.inference.engine --authority-root $HOME/.l9/authority/.github` reported `"mode": "ACTIVE"`, `selection_status: complete` | O |
| Projection | `l9.projection/coding-agent-execution@1`, status `ADMITTED_AND_CURRENT`: "bundle @acbd296b0714 verifies and is current at local origin/main @95015fcb19fa" | O |
| Authority checkout | `$HOME/.l9/authority/.github`, non-shallow (`is-shallow-repository` = `false`), HEAD = `origin/main` = `95015fcb19fa5125073d38b1f706088676853598` | O |
| Views read | `authority_model.projection.json` (source `l9.source/authority-model@1`, digest `sha256:9303ee59…`), `contracts.projection.json`, `invariants.projection.json`, all compiled by l9-semantic-compiler 0.10.0 | O |
| Invariants applied | L9-AUTH-001/002 (no self-expansion; capability is not authority), L9-OWNER-001 (one owner per concept), L9-PROMOTION-001 and L9-DERIVED-001 (a derived or inferred value does not become a stronger class by being produced or repeated), L9-EVIDENCE-001, L9-ASSURANCE-001 (implemented ≠ verified ≠ complete), L9-UNKNOWN-001 | O |
| Organization policy | `ORG_INVARIANTS.yaml` 4.1.0 bound at `.github` `ec3f5c67`. Signature UNKNOWN, release BLOCKED. Admission false: this lane claims no admission. | O |
| Pack status | Advisory CTO pack, not compiled GAR execution authorization (README.md). D13 authorizes D0-D2 only. | O |

How this governs the lane documents:
- An inventory finding is evidence, not authority (L9-EVIDENCE-001).
- "Covered by tests" is not "reachable" or "verified in production" (L9-ASSURANCE-001).
- A graph-return seed stays a graph inference however often it repeats (L9-PROMOTION-001), and the lane documents reason within that rule.

## 5. Product manifest and applicable contracts

| Artifact | Revision fact | Bears on |
|---|---|---|
| `tools/l9_enrichment_manifest.yaml` v3.0.0 (last changed `68ffd8a`, 2026-11-15) | Active transport and runtime manifest. It records `app/api/v1/chassis_endpoint.py` as a retired, empty router: "`/v1/execute` and `/v1/outcomes` are not defined here". | A (outcome ingress) |
| `app/main.py` `ADVERTISED_ACTIONS` / `RUNTIME_ALLOWED_ACTIONS` | Advertised: `converge`, `graph-inference-result`, `enrich`, `enrich-and-sync`, and the sweep pair while enabled. No `outcomes` action and no outcome-event action is served by EIE. | A |
| `docs/contracts/node.constitution.yaml` (node 2.3.0, contract 1.0.0) | `ingress.mcp.enabled: true`. Agent tool `data_hygiene` has `chassis_action: enrich`, `mutation_class: enrich_only`, `approval_mode: autonomous`. | D |
| `docs/contracts/data/graph_return_intake.md` | Table `graph_return_targets`, rules 1-8, states and outcomes. Contract test `tests/contracts/tier2/test_graph_return_intake_contract.py`. | A |
| `docs/contracts/enrichment-sweep.md` | Consumer-authorized sweep (`enrichment-sweep`, `enrichment-sweep-results`) behind `L9_ENRICHMENT_SWEEP_ENABLED` (default false). EIE owns the trigger; the consumer reviews every result. | A, D |
| `docs/contracts/converge/request.v2.md`, `response.v2.md` | The converge request and answer, per-field evidence, and `graph_seeded`. | A, D |
| `docs/contracts/agents/tool-schemas/data-hygiene.schema.json`, `_index.yaml`, `docs/contracts/agents/README.md`, `docs/contracts/README.md` | The MCP `data_hygiene` tool, described as "CRM data quality assessment … fill rate analysis, duplicate risk". `x-mcp-action: enrich`. | D |
| `docs/contracts/data/graph_sync_intents.md`, `graph-schema.yaml` | The graph egress side (G4: a CEG-seeded value is never echoed back). | A |
| `docs/contracts/events/asyncapi.yaml` | Event channels. No outcome-verdict channel is consumed by EIE (`grep` found no OutcomeEvent producer). | A |
| `app/engines/spec_types.py` (shared declaration grammar) | Types: string, bool, int, float, enum, datetime, date, duration, list, map. **No format, pattern or unit keyword.** | D |
| `app/models/evidence_odoo_mapping.py` (ADR-012) | Consumer apply policy: `proposal_only`, `merge_not_overwrite`, review `always` / `inferred_only`, and `reject_human_precedence` / `reject_overwrite` / `reject_stale`. Its only callers are `tools/payload_contract_compiler.py` and tests. | D |

## 6. Historical findings in the pack, disposed

| Pack finding | Disposition at `1a639d17` | Evidence | Label |
|---|---|---|---|
| A: `outcome_delegator.py` was dormant | **current** | No module under `app/` imports it. It is listed in `tests/compliance/test_module_reachability.py` `UNREACHABLE_BASELINE` (line 113). Its only importer is `tests/services/test_outcome_delegator.py`. | O |
| A: `graph_return_channel.py` already persisted graph-return targets | **current** | `GraphReturnChannel._retain` → `pg_store.retain_graph_return_targets` (`pg_store.py:2475`); migration `006_graph_return_targets.py` | O |
| A: `convergence_controller.py` claims them for subsequent convergence | **current** | `_claim_graph_targets` (`convergence_controller.py:925`), called per pass at `:410`; `_settle_graph_consumption` at `:756` | O |
| A: `graph_return_intake.md` prohibits feedback from launching converge, sweep or provider calls | **current** | Rule 7 ("Bounded wait") | O |
| A: the sweep offers consumer-authorized bounded execution | **current** | `enrichment-sweep.md` §1; `sweep_handlers._canonical_converge` → `handlers.handle_converge` | O |
| D: `app/agents/data_hygiene.py` unreachable | **current** | `UNREACHABLE_BASELINE` line 105. The only importer is `tests/test_agents.py`. The MCP tool of the same name dispatches to `enrich`, not to this class (`mcp_server.py:277`). | O |
| D: existing normalization, evidence admission and inference already perform the checks | **partly current** | Completeness and freshness have owners: CEG readiness gaps and the planner. The single syntactic check (an email has an `@`) has **no** owner in the shared grammar. See [lanes/D_DATA_HYGIENE.md](lanes/D_DATA_HYGIENE.md) §2. | O |
| Repo note: `AGENTS.md:357` says `tests/services/test_outcome_delegator.py` "fails at collection on main (references `OutcomeVerdict.GRAPH_REJECTED`)" | **stale** | `grep GRAPH_REJECTED` finds nothing under `app/` or `tests/`. The file collects 21 tests, and they pass (§7). | O |
| Repo note: `TODO.md:97` says the outcome endpoint `POST /v1/outcomes` is "live in `app/api/v1/chassis_endpoint.py`" | **stale** | The endpoint was retired on 2026-09-02 (EIE-SIDE-DOOR-04, `chassis_endpoint.py:8-13`). The router mounts no route. | O |

Neither stale repository note is in this lane's write paths. `AGENTS.md` is append-only (§14). Both are routed to the CTO in [OVERLAP.md](OVERLAP.md) §4.

## 7. Commands run (all read-only on tracked files)

| Command | Result |
|---|---|
| `uv sync --frozen --all-groups`, plus a local `pytest` 9.2.0 install into the untracked `.venv` (pytest is Core-owned and excluded from `uv.lock`) | environment only; no tracked file changed |
| `pytest -q --no-cov tests/services/test_outcome_delegator.py "tests/test_agents.py::TestDataHygiene" tests/compliance/test_module_reachability.py tests/services/test_graph_return_channel.py tests/unit/test_graph_return_intake.py tests/contracts/tier2/test_graph_return_intake_contract.py tests/unit/test_graph_inference_producer_contract.py tests/contracts/test_mcp_server_alignment.py tests/contracts/test_agent_tool_contracts.py` | **145 passed**, 1 warning (pythonjsonlogger deprecation), 5.89 s |
| `pytest --collect-only tests/services/test_outcome_delegator.py "tests/test_agents.py::TestDataHygiene"` | 26 collected: 21 delegator, 5 hygiene |

Not run:
- the full suite (`full suite NOT RUN (gate)`; CI owns it);
- the integration files needing PostgreSQL (`tests/integration/test_graph_return_store_pg.py`, `tests/integration/test_corrective_graph_return_pg.py`).

## 8. Observed, inferred and unknown

| # | Statement | Label | What would settle a U |
|---|---|---|---|
| F1 | Nothing in EIE produces or consumes an `OutcomeEvent`, and no Gate action EIE serves carries `verdict` / `failed_gates` / `confidence_deltas`. | O | — |
| F2 | CEG's `engine/gate_egress.emit_graph_inference_result` is one producer of `graph-inference-result` packets. The other is EIE's own SDK action `community-export` (`chassis_handlers.handle_community_export`), which wraps community labels in the same envelope (lanes/A §1.4a). Its outputs carry `entity_id`, `field`, `value`, `confidence`, `rule`, `provenance` and `rationale`. | O (from EIE's pin test `tests/unit/test_graph_inference_producer_contract.py`) / U (CEG source at its pinned revision not read in this lane) | Read CEG `engine/gate_egress.py` at the pin `84bd422` |
| F3 | CEG's match-outcome feedback is a CEG-owned Gate action (`outcomes`) that never enters EIE. | O (`chassis_endpoint.py:8-13`) | — |
| F4 | A graph-return target is a value seed (an inferred value with a confidence), not a request to research a field. | O (`EnrichmentTarget`, `_apply_graph_targets`) | — |
| F5 | The HTTP `POST /api/v1/converge` and `/converge/batch` call `run_convergence_loop` without `tenant_id` / `entity_id`, so they never lease graph-return targets. The SDK `converge` handler (and therefore the sweep) does. | O (`app/api/v1/converge.py:709,835`; `handlers.py:1540`) | — |
| F6 | No column binds a graph-return target to a cartridge or node revision. The tenant spec current at consumption decides `field_not_in_schema` / `type_mismatch`. | O (migration 006 columns; `_apply_graph_targets`) | — |
| F7 | An entity whose retained targets no authorized converge reaches expires them after 7 days (`ttl_expired`). | O (rule 7) | — |
| F8 | How many production targets expire unconsumed. | U | `pg_store.graph_return_status_counts()` on a production store; this lane has no access, and the campaign forbids production enablement |
| F9 | `MCPServer` is constructed by nothing under `app/` and is not served at startup, while the constitution says `ingress.mcp.enabled: true`. | O (the only importer is `app/agents/__init__.py`; `main.py` does not reference it) | — |
| F10 | The MCP `data_hygiene` tool would run `enrich` (provider calls), not a hygiene assessment, if served. | O (`mcp_server.py:272-281`) | — |
| F11 | The shared grammar cannot express an email, URL or phone format. | O (`spec_types.py` checkers) | — |
| F12 | The CEG and Gate revisions deployed in production. | U | out of scope (D9.9: the deployed tier stays UNKNOWN) |

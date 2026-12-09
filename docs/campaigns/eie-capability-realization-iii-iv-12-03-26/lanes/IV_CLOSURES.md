# Campaign IV census closures (read-only, evidence-bound)

- Repository: `Quantum-L9/Enrichment.Inference.Engine`
- Revision: `origin/main` = `db2cf4bba9cb6f661f467c3ccf76b4fbb57b5f75` (fetched 2026-12-04; #537)
- Method: `git show db2cf4bb:<path>` / `git grep db2cf4bb` only. No checkout, no edit, no test run.
- Validation: **NOT RUN** — no test was executed in this pass. Every witness below is a test or receipt that exists at the SHA; "PASS" appears only where a recorded receipt says so.
- Pack: this directory (`AUDIT.md` §3 census, `lanes/IV_RESIDUALS.md`, `ACCEPTANCE.md` IV-01…IV-22).
- Not reopened: rows 2, 6, 7 and 10 (IV-1 re-proof, rail run `20261204T001317Z-ed25519`), I-rows 5, 14 and 15, the II retirements, and DEFER rows 29 and 30.

## Summary

| Row | Census # | Disposition | Primary witness | Operator decision? |
|---|---|---|---|---|
| 1 Single enrichment | 1 | Implemented but acceptance incomplete | `tests/unit/test_providers_audit.py:110,175,238`; `tests/unit/test_provider_c_specs.py:275,289,302,375`; `tests/test_enrichment_orchestrator.py:484,497`; `tests/contracts/tier2/test_enrich_sync_opid_contract.py:99-125`; `tests/unit/test_enrich_graph_skip.py:119,150` | No. The missing Gate-rail receipt for `enrich` is a proof gap, not a decision. |
| 2 Inference rule engine | 3 | Implemented and operationally proven | `tests/contracts/test_cross_cartridge_runtime_contract.py:238`; `tests/contracts/test_no_domain_vocabulary.py:280`; `tests/contracts/test_converge_node_binding_contract.py:280`; IV-21 rail run (P22/P23/P27/P30) | No |
| 3 CRM scanner | 8 | Implemented but acceptance incomplete (no tenant-serving consumer) | `tests/contracts/test_domain_registry_contract.py:312`; `tests/unit/test_native_domain_workflow.py:257,429` | Yes, only if a production consumer is wanted (OD: Odoo-first or generic consumer). |
| 4 Domain spec reader/publication | 11 | Implemented and operationally proven | G01–G07 `tests/integration/test_schema_evolution_flow_pg.py:194,401,422,503,604` (real PostgreSQL) | No |
| 5 Batch enrichment | 12 | Implemented but acceptance incomplete | `tests/unit/test_enrichbatch_no_graph_leg.py:116,127`; EB-DESIGN `docs/campaigns/last-mile-11-30-26/DECISIONS.md:120` | Yes: adding a graph leg needs an admitted consumer contract. |
| 6 Schema discovery | 13 | Implemented but acceptance incomplete (response-only, no consumer) | `tests/test_discover_scan_endpoints.py:71,101` | No for closure. Yes if a consumer of `schema_proposal` output is to be named. |
| 7 Automatic schema promotion | 27 (narrow) | Redundant and eligible for retirement (held; the narrow check PASSES on its witness) | G08 `tests/unit/test_schema_evolution_holds.py:93,145` | Yes: retirement versus keeping the HOLD. |
| 8 Local scoring/decay | 22 | Dormant but reusable (classified only) | `tests/test_api.py:130-141`; `tests/unit/test_score_api_compare_explain.py:174-212` | Yes: the ownership handoff (EIE vs CEG) belongs to IV-D. |
| 9 Legacy transport enforcement | 28 | Redundant and eligible for retirement | `tests/compliance/test_module_reachability.py:104-110`; sole importer `tests/services/test_contract_enforcement.py:5` | Yes: retirement (C-13 / IV-E inventory first). |
| 10 Event emission | 9 | Inventory only (no disposition requested) | `tests/services/test_event_emitter.py:69-180` | Yes: whether any delivery obligation exists (IV-C). |

---

## Row 1 — Single enrichment (`enrich`, `enrich-and-sync`; census #1, IV-A)

### Eight-stage trace

1. **Intent.** One entity → schema-bound fields with consensus, cost and provenance metadata. `app/engines/enrichment_orchestrator.py:1-15`, `:112-134`.
2. **Implementation.** `enrich_entity`, as rewritten by #532 (`6b1e4808`), at `app/engines/enrichment_orchestrator.py:101-516`.
   - **Replay.** The replay binding (`:82-98`) and cache read (`:137-145`) apply only to a scoped key.
   - **Inferrable bypass.** `disable_search` skips the provider (`:148-164`).
   - **Single count owner.** `authorized_variations`, else `sonar_config`, else `compute_uncertainty`. It is capped by `request.max_variations` (`:181-193`), which the schema bounds at `ge=1, le=10` (`app/models/schemas.py:213`). A zero count returns `no_variations_authorized` without dispatch (`:194-209`).
   - **Model choice.** The D11 clamp sets the model (`:212-214`). A non-Perplexity primary uses its own model (`:218-222`).
   - **Deadline gate.** The request deadline gates the call (`:266-286`).
   - **Deterministic source.** With the deterministic source there is no egress (`:308-314`). Otherwise the operator chain runs: the primary, then the listed fallbacks, and configured providers only (`_callable_chain` `:522-541`, `_with_fallback` `:544-570`).
   - **Request counting.** Every request sent is counted (`RequestCounter` `:299-300`, `:320`).
   - **Lookups.** Each lookup answers once and is skipped when unconfigured or when the deadline has passed (`:351-358`, `:573-615`).
   - **Synthesis.** Per-field bars, consensus synthesis and score bars (`:394-420`). The response is not `completed` when no field clears the bar (`:428-449`).
   - **Spend recording.** `_costed`/`record_spend` record spend on every exit that called a provider (`:367-386`, `:429-449`, `:479`, `:493-495`, `:618-634`). The log line is at `:497-505`.
3. **Caller.**
   - **SDK actions.** `handle_enrich` (`app/engines/handlers.py:1201-1233`) is registered as `enrich` (`app/engines/orchestration_layer.py:49`). `enrich-and-sync` is a thin delegate to `handle_enrich` (`orchestration_layer.py:54`, `:74-90`).
   - **Gate exposure.** Both actions are in `RUNTIME_ALLOWED_ACTIONS` (`app/main.py:370-382`) and `ADVERTISED_ACTIONS` (`app/main.py:228-234`).
   - **HTTP.** The direct route `POST /api/v1/enrich` (`app/main.py:653-668`) needs an API key and records no side effects.
   - **Other callers.** The convergence loop calls `enrich_entity` once per pass (`app/engines/convergence_controller.py:544-560`). So do `handle_discover` (`handlers.py:1893`) and `enrich_batch` (`enrichment_orchestrator.py:797`).
4. **Config.**
   - **Provider selection.** `l9_enrichment_provider` (`app/core/config.py:55`), `l9_enrichment_fallback_providers` (`:105`) and `l9_enrichment_lookup_providers` (`:108`).
   - **Clamps.** `l9_provider_model_clamps` (`:100`), plus `l9_sonar_model_clamp` and `l9_sonar_context_clamp` (`:44-45`).
   - **Concurrency.** `max_concurrent_variations` (`:71`).
   - **Validation.** An unknown provider is refused at load (`:242-244`).
5. **Contract.**
   - **Response.** `EnrichResponse` is the closed response for both actions (`orchestration_layer.py:82-87`). The test `tests/contracts/tier2/test_enrich_sync_opid_contract.py:125` checks that the action declares `EnrichResponse`.
   - **Identity.** Identity is required before any provider call (`handlers.py:1218-1220`).
6. **Persistence.**
   - **Trigger.** Only a `completed` result triggers `_persist_and_sync` (`handlers.py:1228-1231`, `:120-201`). That leads to `SideEffectCoordinator.commit_after_enrich` (`app/services/side_effect_coordinator.py:974`).
   - **Write.** `ResultStore.persist_enrich_response` writes under the graph-intent scope (`side_effect_coordinator.py:1177-1189`).
   - **Keying.** The operation id comes from the signed header's `packet_id` (`handlers.py:1195-1198`).
7. **Consumer.**
   - **Graph leg.** CEG `sync` through Gate: `packet_router.notify_graph_sync` (`side_effect_coordinator.py:563-575`).
   - **Two-writer endpoints.** On a two-writer endpoint (`line_provenance` declared) the unlabelled `enrich` leg is skipped with `GRAPH_WRITE_REQUIRES_CONVERGE` (`handlers.py:204-242`). Only converge labels rows.
   - **Field filtering.** EIE companions (`X_provenance`, `X_confidence`, `line_provenance`) are stripped from the unlabelled field set (`handlers.py:245-269`).
   - **Event.** The event goes to `enrich:events:{tenant}` (see row 10).
8. **Measurable outcome.**
   - **Response metrics.** `state`, `fields`, `confidence`, `variation_count` and `tokens_used` in the response.
   - **Spend metrics.** `provider_calls` and `provider_cost_usd` in `pipeline_completed` (`enrichment_orchestrator.py:497-505`), and `_GRAPH_WRITE_SKIPPED` (`handlers.py:232`).

### IV-06 witness (no unauthorized provider call or spend)

- **An unconfigured primary makes no request.** `tests/unit/test_providers_audit.py:175`.
- **Provider calls equal provider requests under retry.** `test_providers_audit.py:110`.
- **A lookup that sends nothing counts nothing.** `test_providers_audit.py:238`.
- **No unauthorized fallback.** There is no fallback without authorization, and an unlisted vendor is never called (`tests/unit/test_provider_c_specs.py:275`, `:302`).
- **No request after the deadline.** An exhausted deadline makes no request (`test_provider_c_specs.py:289`).
- **Deterministic source refused in production.** `test_provider_c_specs.py:297`.
- **No provider request on replay.** `test_provider_c_specs.py:375`.
- **Zero variations dispatch nothing.** `tests/test_enrichment_orchestrator.py:484`.
- **`disable_search` bypasses the provider.** `test_enrichment_orchestrator.py:497`.
- **The authorization caps the count.** `test_enrichment_orchestrator.py:462`, `:468`, `:507`, and `:216` (a `sonar_config` cannot exceed `max_variations`).
- **Clamp contract.** `tests/contracts/tier2/test_sonar_clamp_contract.py:184-304`.
- **Receipts.**
  - IV-21 rail run `20261204T001317Z-ed25519` at `6911eabc` (post-#532). It ran `L9_ENRICHMENT_PROVIDER=deterministic` with no provider keys and paid nothing. It exercises `enrich_entity` through converge only (`convergence_controller.py:546`).
  - The S10 live receipt `docs/campaigns/eie-capability-realization-12-02-26/receipts/s10/s10_live_receipt.json` ($0.244863 of $1) predates #532 (`d6c57ba5` comes before `6b1e4808`). It does not witness the rewritten owner.

### IV-07 witness (admission with provenance)

- **Single `enrich` has no `field_evidence`.** Its admission is consensus plus field bars (`enrichment_orchestrator.py:394-449`). Witnesses: `tests/test_enrichment_orchestrator.py:175` (empty consensus is not `completed`), `:293-318` (field bars) and `:380` (dissent cannot clear a bar).
- **Provenance of graph rows.** The unlabelled leg cannot write a provenance-less row to a two-writer endpoint: `tests/unit/test_enrich_graph_skip.py:119`, `:150` (`enrich-and-sync` takes the same skip), `:164` and `:196`. Also `tests/contracts/tier2/test_enrich_graph_skip_contract.py:59`.
- **Companion handling.** No incoming companion passes through (`tests/unit/test_enriched_confidence_companion.py:118`, `:138`).
- **Converge admission and provenance** are proven separately: `tests/contracts/test_converge_sync_provenance_contract.py:118-173`, `tests/test_field_evidence_response_v2.py`, and rows 2/7 in IV-1.

### Gaps and findings

- **Gap (acceptance).** No Gate-rail or live receipt drives the `enrich` or `enrich-and-sync` action end to end at a post-#532 head. All the action-level witnesses are unit or contract tests with transport fakes.
- **Residual (Campaign II owner; not reopened).** A keyless Perplexity primary is still called (`enrichment_orchestrator.py:530-537`, "keyless behavior is unchanged"). This sits beside AUDIT F-24 (`lanes/P1_MULTI_PROVIDER.md:70`).

**Disposition: Implemented but acceptance incomplete.** No operator decision is needed. Closing the gap needs a deterministic rail case that sends `enrich` and `enrich-and-sync` through Gate.

---

## Row 2 — Inference rule engine (census #3, IV-A)

### Trace (rules come only from the cartridge)

1. `handle_converge` (`app/engines/handlers.py:1252-1276`) calls `_run_canonical_converge`, which calls `_load_domain_converge_bundle(domain_id, node_label, config=cartridge)` (`handlers.py:1504-1508`).
2. `_load_domain_converge_bundle` (`handlers.py:1769-1836`):
   - **No domain or reader.** Returns `[]` (`:1802-1803`).
   - **Single read.** Exactly one `DomainYamlReader.load` (`:1809`).
   - **Rule source.** Rules come from `inference_rules_path` (`:1831-1832`, `_load_referenced_rules` `:1854-1876`, resolved against the spec's own directory), else from the spec's own `inference_rules` (`:1834`). There is no other source.
3. **Published revisions.** A published revision refuses `inference_rules_path` (`app/engines/domain_yaml_reader.py:420-423`). In tenant-serving environments (`require_published`, `app/main.py:119-121`), rules are therefore only inline in the approved cartridge bytes.
4. **Into the loop.** `run_convergence_loop(..., inference_rules=inference_rules, domain_spec=..., ...)` (`handlers.py:1534-1545`), defined at `app/engines/convergence_controller.py:211-217`.
5. **Into the bridge.** `InferenceBridge(rules=inference_rules or [], domain_spec, node, admit=_admission(declarations))` (`convergence_controller.py:283-289`). The bridge parses the rules strictly from the source `"domain inference_rules"` (`app/engines/inference_bridge_adapter.py:177-180`) and refuses a malformed set as `invalid_rules` (`:100`).
6. **Direct HTTP path.** The direct converge route reads the same spec sections (`app/api/v1/converge.py:503-529`, `:677-728`, `:856`). It is local/dev/test only (`converge.py:680`, `:790`).
7. **No second rule source in `app/` or `scripts/`.**
   - `load_rules` and `reload_rules` (`app/engines/inference/rule_loader.py:281`, `:307`) have no caller there.
   - #531 removed `app/services/inference_rule_registry.py`, `kb/plastics_recycling.yaml`, `config/inference_rules.yaml` and `grade_engine.py`, and left the n-ary engine with no rules (commit `7a172102` message).

### Witnesses

- **Rules come from the cartridge.** Derived fields come from the cartridge's own rules (`tests/contracts/test_cross_cartridge_runtime_contract.py:238`), and the cartridges share no rule (`:184`).
- **Retired rule files stay out.** Restoring them would fail (`tests/contracts/test_no_domain_vocabulary.py:280`).
- **Node binding.** `tests/contracts/test_converge_node_binding_contract.py:192`, `:213`, `:253`, and `:280` (a cartridge with no rules answers identically).
- **Bad rules do not run or spend.** `tests/integration/test_convergence_e2e.py:455` (incompatible rules are reported, not executed), `:475` (no extra provider pass), and `:503`, `:530`.
- **Symlinked spec.** Rules resolve from the tenant directory (`tests/contracts/tier2/test_scan72_domain_path_contract.py:79`).
- **Receipt.** IV-21 rail `20261204T001317Z-ed25519` at `6911eabc`, the first post-#531 image: P22, P23, P27 and P30 PASS with Neo4j readback (`ACCEPTANCE.md` IV-21).

**Disposition: Implemented and operationally proven.** No operator decision is needed. Inherited note only: AUDIT F-23 (#531 changed `nary_inference_engine.py`) belongs to its owner and is not reopened.

---

## Row 3 — CRM scanner (census #8, IV-B)

### Trace

- **Module.** `app/services/crm_field_scanner.py`.
- **Live import sites.**
  - `app/api/v1/converge.py:71-77`, which serves `scan_registered_domain` (`:468-481`) and `POST /v1/scan` (`:1085-1088`).
  - `app/api/v1/discover.py:26`, which serves `POST /api/v1/scan` (`:110-144`) through `converge.scan_registered_domain`.
  - `app/services/domain_spec_workflow.py:38`, through `scan_to_seed` (`:598-700`; scanner calls at `:622-685`).
- **HTTP posture.** Both HTTP routes go through `get_domain_spec`, which calls `require_direct_domain_access` first (`converge.py:442-452`, `:116-126`). That calls `ensure_direct_tenant_read_allowed`, which allows only `{"local","dev","test"}` (`app/core/auth.py:49`, `:97-104`) and answers 403 elsewhere (`converge.py:19-25`).
- **Correction to the brief.** "Live only on local/dev/test" is true for the served HTTP paths. It is **not** the whole picture. The scanner also runs in the offline operator CLI `scripts/domain_spec_operator.py scan` (`:399` parser, `:483` `workflow.scan_to_seed`). That path is not environment-gated and is not a served route. It writes only redacted draft and seed artifacts and never publishes (`domain_spec_workflow.py:605-610`).

### Witnesses

- **Shared posture.** Both scan routes share one tenant posture (`tests/contracts/test_domain_registry_contract.py:312`), and an unknown domain is 404 on both (`:264`).
- **Posture rule owner.** `tests/unit/test_audit_tenant_boundary.py:88`, `:274`.
- **Route shape.** `tests/test_discover_scan_endpoints.py:125`, `:152`, `:195`.
- **Function contract.** `tests/contracts/test_discover_scan_contract.py:27-80`.
- **CLI.** The CLI scan creates only draft artifacts (`tests/unit/test_native_domain_workflow.py:429`), reuses the scanner and redacts values (`:257`), and reports ambiguity rather than resolving it (`:302`).
- **Not applicable.** IV-11 pagination: the scanner takes posted field metadata and pulls from no CRM, so there is nothing to paginate. Source identity is carried by `source_system` and `source_resource` (`app/api/v1/discover.py:47-51`; `tests/contracts/test_discover_scan_contract.py:68-80`).

**Disposition: Implemented but acceptance incomplete.** It is live on dev paths and the operator CLI, with no tenant-serving consumer. **Operator decision:** needed only to name a production (Odoo-first or generic) consumer. Otherwise close with no change.

---

## Row 4 — Domain spec reader and publication (census #11, IV-B)

### Trace

- **Reader.** `DomainYamlReader`, constructed in `app/main.py:119-121`. `require_published` is set unless `l9_environment ∈ {local, dev, test}`. Other constructions: `app/engines/packet_router.py:3058` and `app/models/domain_admission.py:26`.
- **Published load.** The reader validates the digest, the receipt and the native shape (`app/engines/domain_yaml_reader.py:414-426`).
- **Publisher.** `app/services/domain_spec_workflow.py`. There is no `domain_spec_reader` module.
  - `scan_to_seed` `:598`
  - `materialize_approved_spec` `:482`
  - `approve_and_publish` `:515`
  - `materialize_audited_spec` `:701`
  - `publish_effective_spec` `:376`, with the CAS pointer swap in `_replace_pointer` `:360`
  - `rollback_effective_spec` `:453`
- **Operator CLI.** `scripts/domain_spec_operator.py` subcommands are scan `:399`, materialize `:411`, publish `:442`, proposals `:453`, show `:464` and rollback `:470`. They call the workflow at `:483`, `:507`, `:531` and `:546`, and `show` uses `DomainYamlReader(require_published=True)` at `:372`.

### Witnesses (G01–G07)

All run on real PostgreSQL. The module skips without `EIE_TEST_DATABASE_URL`, or fails under `EIE_REQUIRE_INTEGRATION=1` (`tests/integration/test_schema_evolution_flow_pg.py:9-11`, `:21`, `:31`). Test locations:

| Gate | Location in `test_schema_evolution_flow_pg.py` |
|---|---|
| G01 | `:194` (marker `:206`) |
| G02 | `:401` |
| G03 | `:422`, `:503`, and inline `:284` |
| G04 | `:305` |
| G05 | `:604` |
| G06 | `:337-363` |
| G07 | `:369-383` |

- **Recorded PASS evidence.** `docs/campaigns/eie-capability-realization-12-02-26/lanes/L3_SCHEMA_EVOLUTION.md:67-73`, measured at `dfc3fbd` (`:83`).
- **Stale line numbers.** That lane doc cites `:189`, `:392` and `:494`. At `db2cf4bb` the tests sit at `:194`, `:401` and `:604`. The content is unchanged; the line numbers drifted.
- **Unit coverage.** `tests/unit/test_native_domain_workflow.py:314`, `:332`, `:460`, `:504`.

**Disposition: Implemented and operationally proven** through the operator CLI against real PostgreSQL. No operator decision is needed. The G-suite was NOT RUN at `db2cf4bb` here. CI runs only the integration files a PR changes (`d89f2836`, #500).

---

## Row 5 — Batch enrichment (census #12, IV-B)

### Trace

- **SDK action.** `handle_enrichbatch` (`app/engines/handlers.py:1236-1249`) calls `enrich_batch` (`app/engines/enrichment_orchestrator.py:784-802`): a semaphore of 10 and `asyncio.gather` over `enrich_entity`.
  - **Registration.** It is registered (`orchestration_layer.py:50`) and runtime-allowed (`app/main.py:376`), but **not** in `ADVERTISED_ACTIONS` (`app/main.py:228-234`).
  - **Bounds.** At most 50 entities (`app/models/schemas.py`, `BatchEnrichRequest.entities` `max_length=50`).
- **HTTP.** `POST /api/v1/enrich/batch` (`app/main.py:671-690`) needs an API key and records no side effects.
- **No graph leg, no result row.** `handle_enrichbatch` never calls `_persist_and_sync`. This is by design.
- **EB-DESIGN.** The ruling is `docs/campaigns/last-mile-11-30-26/DECISIONS.md:120` (master CTO, 2026-12-02 14:06Z), recorded in `docs/contracts/data/graph_sync_intents.md:886`. A known inconsistency remains: `docs/contracts/node.constitution.yaml:54` declares `enrichbatch` like `enrich` (scheduled for correction in RELEASE-3-0-0).

### Witnesses

- **No graph leg.** `tests/unit/test_enrichbatch_no_graph_leg.py:116` (no intent, no result row), `:127` (the answer is results and counts only) and `:139` (the harness does see the `enrich` leg).
- **Tenant-scoped idempotency.** `tests/integration/test_redis_idempotency_tenant_isolation.py:220-222`.
- **Contract-level.** `tests/contracts/tier2/test_enforcement_authority.py:66`.
- **Gap (IV-10, static read, UNVERIFIED by test).** No test drives per-item partial failure. `enrich_entity` turns failures inside its `try` into a per-item `failed` (`enrichment_orchestrator.py:509-516`). But the idempotency `store.get` at `:141` sits outside that `try` and only catches `IdempotencyConflictError`. A store transport error on one keyed item could therefore fail the whole `gather` (`:801`).

**Disposition: Implemented but acceptance incomplete** (partial-failure witness absent). **Operator decision:** yes for any graph leg. It needs an admitted consumer contract (EB-DESIGN); do not add one otherwise.

---

## Row 6 — Schema discovery (census #13, IV-B)

### Trace

1. `handle_discover` (`app/engines/handlers.py:1890-1922`) calls `enrich_entity` (`:1893`, under row 1's spend controls). It then runs `SchemaDiscoveryEngine(current_schema, version).analyze(...)` (`:1899-1904`; engine at `app/engines/schema_discovery.py:52-63`) and returns `{enrichment, schema_proposal}`.
2. **Callers.**
   - **SDK action.** `discover` (`orchestration_layer.py:52`; `app/main.py:373`). It is not in `ADVERTISED_ACTIONS` (`app/main.py:228-234`).
   - **HTTP.** `POST /api/v1/discover` (`app/api/v1/discover.py:76-107`) is guarded by `require_direct_tenant_read`, so it is local/dev/test only.
3. **Persistence and consumer.** There are none. The proposal is response-only. It is never emitted as a `schema_proposal` TransportPacket, written to Odoo or fed to CEG (`app/engines/schema_discovery.py:10-15`).
4. **Separate path.** The SDK `schema-proposal` handler (`app/services/chassis_handlers.py:90-129`) acknowledges only. It is not part of this path (`docs/runbooks/native-domain-publication.md:140`).

### Witnesses

- `tests/test_discover_scan_endpoints.py:57` (the engine, not a module function, is exposed), `:71` (the route delegates to `handle_discover`) and `:101` (a handler error maps to 500).
- **No dedicated engine test.** No unit test targets `SchemaDiscoveryEngine.analyze`'s version bumps; there is no `tests/**/test_schema_discovery*.py`.

**Disposition: Implemented but acceptance incomplete.** The behaviour is response-only with no named consumer, and there is no direct engine test. No operator decision is needed to close as-is. Naming a consumer of `schema_proposal` output would be one.

---

## Row 7 — Automatic schema promotion (census #27, narrow retirement check, IV-E)

### Trace

- **Behaviour.** `SchemaPromotionWorker` (`app/services/workers/schema_promotion_worker.py:45`) consumes Redis `schema.field.discovered` (group `schema-promotion-group`, `:32-34`, `:94-110`). It writes `kb_root/<domain>/schema.yaml` and XADDs `schema.field.promoted` (`:170`).
- **Exports.** It is exported only from `app/services/workers/__init__.py:16` and `app/services/__init__.py:59`, `:113`.
- **Construction sites.** `git grep 'SchemaPromotionWorker('` at `db2cf4bb` finds **only tests**:
  - `tests/unit/test_schema_evolution_holds.py:100`
  - `tests/services/test_schema_promotion_worker.py:23`
  - `tests/contracts/tier2/test_convergence_signals_contract.py:101`

  It finds no site in `app/` or `scripts/`.
- **No producer.** No code in `app/`, `scripts/` or `tools/` writes `schema.field.discovered`.
- **HOLD.** `docs/runbooks/native-domain-publication.md:139` keeps it "outside the effective-spec supply chain"; see also `docs/campaigns/eie-capability-realization-12-02-26/PHASE0_FREEZE.md:273`.

### Witness (G08)

- **Location correction.** The brief's path `tests/integration/test_schema_evolution_holds.py` does not exist. The test is `tests/unit/test_schema_evolution_holds.py`, and the functions are at `:93` and `:145` (the L3 lane cites `:92` and `:144`; off by one).
- **`:93`.** Driven directly against a temp KB root, the worker promotes into that root only. The published root is byte- and mtime-identical, and `DomainYamlReader(require_published=True)` still serves the reviewed digest without the field.
- **`:145`.** No `app/` or `scripts/` file matches `\bSchemaPromotionWorker\s*\(` (package `__init__`s are scanned too). This matches the independent `git grep` above.

**Disposition: Redundant and eligible for retirement.** It duplicates the governed proposal and approval path (row 14, I) with threshold-only, unapproved promotion. It is held and cannot publish or bypass approval: the narrow check is met. **Operator decision:** yes, retire versus keep the HOLD. Per IV-E, retirement also needs an indirect-import and deployment inventory; the runbook does not claim that a deployment inventory was inspected.

---

## Row 8 — Local scoring and decay (census #22, IV-D; classification only)

- **Mount.** `app/score/score_api.py` is mounted at `app/main.py:64` and `:523` (`prefix="/score"`). Its router dependencies are `verify_api_key` and `require_direct_tenant_read` (`score_api.py:206-210`), so it answers 403 outside local/dev/test.
- **Providers not configured.** All five dependency providers raise `DependencyNotConfiguredError`: `get_score_engine` `:55`, `get_decay_engine` `:63`, `get_explainer` `:71`, `get_profile_store` `:79` and `get_score_store` `:87`. Every route therefore fails after auth (routes at `:216`, `:269`, `:306` and `:337`).
- **Remaining modules.**

  | Module | Content | Imported by (`app/`) |
  |---|---|---|
  | `score_engine.py` | ICP, affinity, signals | `app/score/__init__.py:13` only |
  | `score_decay.py` | `DecayEngine` | `app/score/__init__.py:12` only |
  | `score_explainer.py` | — | `app/score/__init__.py:14` only |
  | `score_models.py` | shared models | `score_api.py:45` and the three modules above |

- **Retired.** `score_icp_plastics.py` was removed by #531, which states "scoring is CEG's".
- **Witnesses.** `tests/test_api.py:130-141`: 401 without a key, 403 with a wrong key, and `DependencyNotConfiguredError` with a valid key. `tests/unit/test_score_api_compare_explain.py:174-212` covers the logic through a test double.

**Classification:**
- The engine logic is **graph scoring, owned by CEG**, or a duplicate of it.
- The HTTP surface is **no consumer**: it is mounted but unconfigured.
- **Label: Dormant but reusable.** No migration was made.
- **Operator decision:** yes, for the IV-D ownership handoff (relocate to CEG versus retire). It is not taken here.

---

## Row 9 — Legacy transport enforcement (census #28, IV-E)

- **Module.** `app/services/contract_enforcement.py` (`ContractViolationError`, `_ACTION_ALIASES` from `:28`, using `constellation_node_sdk.transport` `TransportPacket` and `create_transport_packet`).
- **In `UNREACHABLE_BASELINE`.** `tests/compliance/test_module_reachability.py:109`, a shrink-only set at `:104-110`, enforced by `test_baseline_is_shrink_only` `:227` and `test_no_undeclared_unreachable_modules` `:208`.
- **Importers.** The only importer at `db2cf4bb` is `tests/services/test_contract_enforcement.py:5`. Other mentions are the reachability baseline string, `TODO.md:111` and docs. There is no importer in `app/`, `scripts/`, `tools/` or `.github/`.
- **Live replacement.** Live transport enforcement is the SDK runtime plus the Gate-only ingress middleware (`app/middleware/gate_ingress.py:103` gates `POST /v1/execute`; trust posture `:155-168`) and the runtime action allow-list (`app/main.py:370-382`). This matches CLAUDE.md C-21 (SDK ingress ownership).

**Disposition: Redundant and eligible for retirement.** **Operator decision:** yes, as an IV-E retirement. Do the IV-E inventory first: C-13 lockstep, `docs/` references and `reports/GMP-Report-TRANSPORT-SDK-Cutover.md:40`. Note that `PHASE0_FREEZE.md:272` and `:290` still cite its `schema-proposal` entry as a write target.

---

## Row 10 — Event emission (census #9, IV-C; consumer inventory only)

### Producers

- **Emitter.** `app/services/event_emitter.py`: `RedisStreamsBackend` XADD `enrich:events:{tenant_id}` (`:63-87`) and `NATSBackend` (`:93-117`). The NATS backend is **never constructed**: `get_emitter` always builds Redis (`:228-236`).
- **Emit calls.**

  | Method | Production caller |
  |---|---|
  | `emit_enrichment_completed` | `SideEffectCoordinator` `app/services/side_effect_coordinator.py:1274-1289`, from `_persist_and_sync` (`handlers.py:185`), reached by `enrich`/`enrich-and-sync` (`handlers.py:1229`) and converge (`handlers.py:1636`) |
  | `emit_convergence_completed` (`:185`) | none (tests only: `tests/services/test_event_emitter.py:144`) |
  | `emit_schema_proposed` (`:210`) | none (tests only: `tests/services/test_event_emitter.py:163`) |

- **Startup.** The emitter is built at startup (`app/main.py:134-137`).
- **`event_contract_guard.emit_event`.** Its only caller is `scripts/validate_phase5_readiness.py:68`, `:179`.

### Consumers

- **None in this repository.** No `xread` or `xreadgroup` of `enrich:events:*` exists in `app/`, `scripts/` or `tools/`.
- **Different stream.** The only `xreadgroup` (`schema_promotion_worker.py:100`) reads `schema.field.discovered`, and nothing constructs that worker (row 7).
- **Contract only.** The contract names no consumer: `docs/contracts/events/README.md:7-34` gives an example `xread` only, and `docs/contracts/events/asyncapi.yaml:15-103` declares the channel.
- **Earlier recording.** The prior campaign recorded "Consumer/outcome unknown" (`docs/campaigns/eie-capability-realization-12-02-26/EVIDENCE_DETAIL.md:14`).
- **External consumers: UNKNOWN.** This pass did not inspect Gate, CEG or Odoo.

### Delivery semantics (facts for IV-C/IV-13, not changed)

- **Fire-and-forget.** `emit` schedules `asyncio.create_task` and returns (`event_emitter.py:156-160`). Publish errors and timeouts are only logged (`:131-154`).
- **`event_emitted` means scheduled.** `SideEffectReport.event_emitted=True` is set after `emit_enrichment_completed` returns (`side_effect_coordinator.py:1286`). That means the publish was **scheduled**, not that XADD succeeded.
- **Relevant to IV-13.** "An event sink failure is reported truthfully" — this is a finding for IV-C. Fixing it is not in scope.

**Witnesses.** `tests/services/test_event_emitter.py:69` (XADD arguments), `:99` and `:110` (backend error and timeout are swallowed), `:124` and `:180`.

**Operator decision:** yes. IV-C must establish whether any delivery obligation and named consumer exist before adding reliability, and must not turn best-effort into a durable promise.

---

## Corrections to the brief, recorded

1. **G08 location.** G08 is `tests/unit/test_schema_evolution_holds.py:93,145`, not `tests/integration/...:92,144`.
2. **Scanner scope.** The CRM scanner is local/dev/test-only on its **served** routes, but it also runs in the offline operator CLI `domain_spec_operator.py scan` (`domain_spec_workflow.py:598-700`).
3. **G-suite line numbers.** G01, G02 and G05 moved to `:194`, `:401` and `:604` from the lane doc's `:189`, `:392` and `:494`.
4. **Gate exposure.** `enrichbatch` and `discover` are runtime-allowed and registered but not advertised to Gate (`app/main.py:228-234` vs `:370-382`).

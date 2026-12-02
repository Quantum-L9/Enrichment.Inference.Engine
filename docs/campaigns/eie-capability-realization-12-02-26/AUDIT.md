# Repository-wide capability census
Evidence basis: prior pinned GitHub source inspection; links below bind that baseline. Dispositions are recommendations, not activation authority. Activate means use existing capability after its prerequisites are proven. Unknown runtime consumers, deployment configuration and measured outcomes remain unknown.

| Capability | Disposition | Basis / gap |
|---|---|---|
| Single entity enrichment | Activate | Existing handler/orchestrator/provider path |
| Multi-pass convergence | Activate | Existing controller and planner |
| Inference rule engine | Activate | Active inference bridge |
| Inference-unlock ranking | Activate | Existing unlock map reorders priority fields |
| Budgeted sweep | Activate | Registered conditionally; disabled default |
| Graph-return enrichment targets | Activate | Durable targets claimed by later converge |
| Graph sync | Activate | Packet router and side-effect coordinator |
| CRM scanner | Activate | Existing discovery path; live binding unverified |
| Event emission | Activate | Tenant Redis stream/NATS; no guaranteed delivery |
| Idempotent persistence/recovery | Activate | Durable intent and graph retry |
| Domain spec reader/publication | Activate | Immutable publication and pointer |
| Batch enrichment | Complete | Assess consumer need; graph leg intentionally absent, not established defect |
| Schema discovery | Complete | Existing discovery; operational handoff unproven |
| Governed schema proposal/approval | Complete | Native operator publication; ack-only chassis route |
| Corrective retrieval | Consolidate | Dormant helpers overlap active planner |
| Legacy inference registry | Consolidate | Separate registry from active bridge |
| Waterfall engine | Consolidate | Test-only construction; provider config mismatches |
| Provider quality scoring | Consolidate | Reuse active provider path, avoid parallel engine |
| Outcome dispatcher | Consolidate | Dormant delegator overlaps graph return |
| Data hygiene agent | Consolidate | No runtime caller identified |
| Separate audit persistence | Consolidate | Separate asyncpg/DDL path vs existing persistence |
| Local scoring/decay | Relocate | CEG ownership candidate; five unconfigured DI providers |
| Lead routing | Relocate | Consumer/orchestration ownership candidate |
| Deal risk | Relocate | Scoring/consumer ownership candidate |
| Sales handoff | Relocate | CRM ownership candidate |
| Legacy graph sync client | Retire | Reconcile with active packet router first |
| Automatic schema promotion | Retire | From effective publication only; separate KB workflow may remain |
| Legacy transport enforcement | Retire | Reconcile current transport contracts first |
| Hierarchical synthesis | Deliberately defer | Joint Odoo semantic kernel initiative |
| N-ary inference | Deliberately defer | Missing KB schema/loader/bridge inputs |
| Observed CRM relationships | Deliberately defer | Tenant association mapping and CEG cross-check required |
| CRM writeback | Deliberately defer | Explicitly disabled; trusted binding/approval/journal required |
| CRM source adapters | Deliberately defer | Trusted activation unverified |
| MCP server | Deliberately defer | No serving startup identified; Gate boundary unresolved |
| Synthetic simulation bridge | Deliberately defer | Offline demo/test only |

## Evidence and eight-stage traces
All EIE links are relative to https://github.com/Quantum-L9/Enrichment.Inference.Engine/blob/9804a499dc0c9278a6979819d313a8974e965978/ .

### 1 Sweep
Intent: `docs/contracts/enrichment-sweep.md`. Implementation: `app/engines/enrichment_sweep.py`, sweep handlers, `services/sweep_store.py`. Caller: chassis sweep actions, conditional registration in `app/main.py:237-249`; consumer candidate submission and CEG readiness through Gate. Config: l9_enrichment_sweep_enabled false, default $5/tenant/UTC day, 500 candidates, 72h TTL, page 50. Contract: pinned cartridge, unchanged converge v2 results, completed state only counts enriched. Persistence: sweep_budget_ledger atomic reservation; token-rate charge, unknown spend charges reservation; stale recovery. Consumer: actual production caller unproven. Outcome: measure coverage, completed/skipped counts, estimated spend; no live measurements. Gate must own both sweep actions before enabling; registration rejection can affect converge.

### 2 Corrective retrieval
Intent: targeted correction on later convergence pass. Implementation: `app/engines/convergence/corrective_retrieval.py` (CorrectiveState, extract/build/apply/consume helpers). Caller: no runtime importer identified; active controller `app/engines/convergence/convergence_controller.py:389-443` claims graph targets before MetaPromptPlanner; unlock map reorders only. Config: corrective flag false. Contract: legacy response metadata `_corrective_targets`; active planner already receives known/unknown, confidence, required/deciding/withheld fields. Persistence: no independent durable correction path proven; reuse existing convergence and graph-return persistence. Consumer: next pass planner, proposed only for dormant helpers. Outcome: paired comparison must show incremental improvement without extra unauthorized calls; no measured benefit.

### 3 Governed schema evolution
Intent: `docs/runbooks/native-domain-publication.md`. Implementation: `app/api/v1/converge.py:975-1044`, schema proposer, `scripts.domain_spec_operator`. Caller: restricted direct approval API and explicit operator workflow; chassis schema-proposal handler acknowledgment only. Config: local/dev/test direct API restriction; human hold. Contract: owner/tenant/domain/node/digest binding, named reviewer and approval reference, exact bytes, CAS pointer. Persistence: schema_proposals audit only; immutable spec.yaml and receipt.json, current.json pointer. Consumer: native domain reader; actual live publication unverified. Outcome: approved fields available only after explicit publication, reject stale/rejected candidates. Separate schema_promotion_worker writes mutable KB schema and emits promoted event; explicitly held outside effective spec supply chain. Do not enable as shortcut.

### 4 Hierarchical synthesis
Intent: composite evidence abstraction. Implementation: `app/engines/convergence/hierarchical_synthesis.py`, CompositeNode, deterministic IDs. Caller: tests only identified. Config: synthesize_composites false, confidence .75, minimum two fields. Contract: legacy EnrichResponse.feature_vector `_composite_nodes`; groups by pass rather than meaning. Persistence: no independent durable path proven. Consumer: no active CRM/CEG consumer identified. Outcome: no measured reasoning benefit. Deferred entirely; see DEFERRED.md.

## Cross-cutting findings
- Reachability checks based on import presence can mistake isolated subgraphs for runtime wiring. Distinguish runtime roots, operator roots, test-only and deliberate dormancy. Proposed campaign-specific verification only; broad remediation is separate.
- Mounted score API has five unconfigured dependencies (`app/score/score_api.py`); not evidence of usable scoring. CRM writeback intentionally disabled; schema proposal ack not publication.
- `app/services/enrichment/waterfall_engine.py` is a competing dormant path; `docs/campaigns/last-mile-11-30-26/designs/f17-arch004.md` records activation blockers including list/dict config mismatch, provider keys and unconsumed configuration. Active enrichment uses orchestrator and Perplexity. Do not activate in this campaign.
- `app/services/outcome_delegator.py` overlaps `graph_return_channel.py`; graph feedback must not independently launch research. `docs/contracts/data/graph_return_intake.md` defines the boundary.
- `app/engines/graph_sync_client.py` competes with packet router; side-effect coordinator owns durable retries. Do not introduce another writer.
- `app/engines/inference/nary_inference_engine.py` staged; no integration obligation in this campaign.
- `app/services/audit_persistence.py` separate asyncpg/DDL seam; agents under app/agents and MCP serving need ownership review, not indiscriminate activation.

## Assurance limits
Static selected-source census, not exhaustive behavioral audit. No full clone (network DNS failure in prior inspection), no dynamic call graph, no live DB/provider tests, no verified canonical projection. Prior open PR observations #488, #500, #502 may have changed. All nonpriority rows require full eight-stage evidence before their own realization campaign. No finding is certified as canonical nonconformance.

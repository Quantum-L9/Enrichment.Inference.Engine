# Audit: what was wrong in the superseded plans, what is true in the code, and the full capability census

This pack replaces the Campaign III and Campaign IV candidates once proposed in #533. Their still-valid content is
restated here in full; nothing needs to be read from #533.

## 1. Findings that changed the plan

Each finding gives the evidence and the place in this pack that fixes it. "Superseded plan" means the #533 candidates.

| Id | Finding | Evidence | Fixed in |
|---|---|---|---|
| F-1 | The superseded plan left the route open (an "A vs B" alternative). The operator has since fixed it: Odoo → Gate → EIE → Gate `sync` → CEG. | OD-2 | [ARCHITECTURE.md](ARCHITECTURE.md) §1, §6 |
| F-2 | **The EIE producer is HubSpot-bound and cannot serve Odoo as written.** It hard-codes `PROVIDER = "hubspot"`, takes a `HubSpotClient`, checks HubSpot numeric ids, and pulls from the provider. Odoo needs push ingress. The neutral parts can be moved to a core module; HubSpot behaviour, including its `evidence_ref` digest, must stay byte-identical. | EIE `observed_relationship_producer.py:72-82`, :129-159, :210-373; tests :409, :438 | ARCHITECTURE §3; [lanes/W3_EIE_ODOO_ADAPTER.md](lanes/W3_EIE_ODOO_ADAPTER.md) |
| F-3 | **Runtime modules may not import the producer.** A new handler that imported it would fail two existing tests, which is why the shared logic goes into a new core module. | EIE `tests/unit/test_eie_native_e6_observed_association.py:474`, :491 | ARCHITECTURE §3 |
| F-4 | **`res.partner` fails the association-key grammar.** Object types allow no dots. Changing the grammar would mean a lockstep change in EIE, CEG and the mirror test, so the adapter translates instead (`res_partner`). The translation applies **only to the association-key object types**; the graph ref namespace stays `res.partner` (IC-4 allows dots), so node ids stay `res.partner:<id>`. | IC-3, IC-4 | [CONTRACTS.md](CONTRACTS.md) §2, §4 |
| F-5 | **No tenant mapping exists for any Odoo association.** The plasticos pack declares the meaning (`EXCLUDED_FROM`, `TRANSACTED_WITH`), but neither the CEG pack nor EIE's mirror declares a relationship sync endpoint, an `observedfrom` key or a Facility `refnamespace`. The campaign may not invent one (OD-14 §3). | IC-6 | UP-9, gate G3; BLOCKERS D-1 |
| F-6 | **The sister-site fixture would be fabricated, and the exclusion fixture is unsuitable.** Sister sites are derived from `parent_id`; Odoo stores no sister association. `plasticos.match.exclusion` → `EXCLUDED_FROM` (the former UP-1) would over-exclude: CEG's `exclusion_check` is not scoped to the supplier–buyer pair, so one edge would exclude the buyer from every supplier; the supplier side is a company, not a facility; and the edge could never be withdrawn. The operator rejected it (OD-15). Per-transaction `TRANSACTED_WITH` also fails (OPERATOR_DECISIONS §D.1). | IC-6, IC-7; OPERATOR_DECISIONS §D.1 | UP-9 (closed-load facility pair, provisional, G3) |
| F-7 | **The Facility re-key fear is narrower than first thought.** CEG requires `<refnamespace>:<id>` on observed endpoints. Odoo already sends Facility ids as `res.partner:<id>`, and `res.partner` is a valid namespace. Declaring `refnamespace: res.partner` therefore admits Odoo-synced Facility nodes unchanged. Nodes created by any other writer with another id shape would not match; whether any such production nodes exist is **UNKNOWN**. | IC-4, IC-8; CEG `generator.py:1198-1235` | UP-9 (b); BLOCKERS P-4 |
| F-8 | **There is no observation-time contract.** CEG accepts no `observed_at`. `source_revision` is a free string with no semantics, and re-sending a fact with a changed revision is **refused**. Carrying Odoo `write_date` as the revision would both disguise observation time (OD-9) and break re-sends of edited records. v1 therefore carries no time field. `expires_at` is a real contract, but CEG honours it in scoring only (F-22), so it is not used in v1. | IC-5 | UP-5 |
| F-9 | **CEG cannot attest the Odoo origin.** Gate attests the Odoo origin only to EIE (`original_source_node`). CEG sees `enrichment-engine` as the writer, and lineage fields are never verified. OD-8 is met at EIE ingress, before persistence, plus CEG's `observedfrom` cross-check. A CEG-side writer binding would add schema without new evidence and is not proposed. | IC-9; Gate `dispatch.py:99-125`; SDK `derive()` clears security | ARCHITECTURE §5; UP-6 |
| F-10 | **The Odoo sync drains as superuser with no company or private filter.** It must not be copied. The association publisher filters explicitly. `plasticos_matching` does not depend on `plasticos_security_base`, so `is_private` must be checked with `"is_private" in Partner._fields`. | Odoo `graph_sync_outbox.py:90-100`, :250, :267, :290-294; `record_rules.xml:7-24` | [lanes/W1_ODOO_PUBLISHER.md](lanes/W1_ODOO_PUBLISHER.md) |
| F-11 | **The existing Odoo outbox cannot carry associations.** It is keyed one row per facility, with the `sync` wire shape and the sync identity. Associations need a pair key and the consumer identity. | Odoo `graph_sync_outbox.py:108-143` | UP-7 |
| F-12 | **The Odoo XML-RPC `OdooClient` is writeback only.** Its one activation path is the disabled, caller-less `WriteBackOrchestrator`, and `handle_writeback` is disabled. It is not the ingress and must not be imported by it. | EIE `odoo_client.py:117-245`; `writeback.py:41-66`; `handlers.py:1991-2017` | OD-4; ARCHITECTURE §3 |
| F-13 | **Adding an advertised action breaks two existing EIE action-set tests by design.** They pin the sweep difference and the converge-only set. They must be extended in the same PR, keeping their intent. The mechanism is a **separate default-off advertise flag** for the new action (`l9_observed_association_ingest_enabled`), gating it exactly as `l9_enrichment_sweep_enabled` gates `SWEEP_ACTIONS`; the sweep flag is not reused. | EIE `tests/unit/test_sweep_activation.py:65`, :108-137, :402; `tests/services/test_gate_registration.py:106-132`; `app/main.py:225-249` | W3 §Registration |
| F-14 | **Gate needs no routing code, but registration is more than one map entry.** It needs: the owner map, `CONSUMER_ACTIONS`, `WORKER_OWNED_RETRY_ACTIONS`, the three node registries, the **two pinned YAML digests** (`constellation-gate/tests/unit/test_node_registry_yaml_content_pinned.py:21-26`), the exact-set architecture tests (`test_seam_route_contract.py:95-98`, `test_enrichment_sweep_route.py:119`, :138), and a route contract doc; plus deployment caller policy. Ordering matters: GATE-OWN-01 refuses **all** of EIE's registration if EIE advertises an action Gate does not yet own, so W2 must be live before W3's flag is turned on anywhere. The sync key `odoo-plasticos-sync-v1` must never receive the new action. | Gate `hand_curated_owners.py`, `action_ownership.py:79-82`, `replay_safety.py:54-61`, node registries, the tests named | [lanes/W2_GATE_ACTION.md](lanes/W2_GATE_ACTION.md) |
| F-15 | **`D14` is cited on `main` with two meanings (merged #531 and #532), #534 gave it a third, and the ledger has no `D14` entry.** "D3 implementation admission", which #534 relies on, is not recorded either. | [PHASE0_REBIND.md](PHASE0_REBIND.md) §4 | [lanes/IV_RESIDUALS.md](lanes/IV_RESIDUALS.md) IV-G0 |
| F-16 | ~~#534 is stale against its base (#531).~~ **Moot:** #531 and #534 are both merged (`7a172102`, `39da58ab`), and #534 at its final head no longer touched `simulation_bridge.py`. | PHASE0_REBIND §3 | IV_RESIDUALS IV-R1 |
| F-17 | The superseded plan called for a blanket reconciliation before any EIE work. Under OD-14 §5 there is no blanket wait. At `db2cf4bb` the question is settled: #531, #532, #534 and #537 are merged, so W3 builds on them, and no open PR shares a W3 path. G1(c) re-probes against whatever is open then. | §4 below; PHASE0_REBIND §3 | [EXECUTION.md](EXECUTION.md) §2 |
| F-18 | **The relationship ack can be "success" without a write.** EIE requires `synced_count == 1` and `created_count + replayed_count == 1`. A Gate 200 alone is not proof (OD-11). | IC-10 | CONTRACTS §3; ACCEPTANCE RL-01 |
| F-19 | **Scoring reads only the FROM endpoint** (`r._subject_ref IN $refs`), and remote scoring is off by default. A `TRANSACTED_WITH` edge's real consumer is CEG's Louvain job and `community_match` scoring, not a gate. | CEG `handlers.py:5290-5342`; plasticos pack :506-515; `engine/gds/scheduler.py:735-797` | ACCEPTANCE R11-R13 |
| F-20 | **Production Neo4j is not Enterprise.** The per-type `(_tenant, evidence_ref)` uniqueness constraint needs Enterprise 5.7+, otherwise relationship sync fails closed with `ExecutionError`. Test images are already Enterprise, so this blocks production only. | CEG `generator.py:1337-1351`; `handlers.py:5478-5490`; CEG `.claude/rules/system-state.md` pending operator actions | BLOCKERS P-1 |
| F-21 | **CEG Louvain projects across tenants, and an edgeless facility then scores 0.2, not 0.5.** These are CEG findings routed to the CEG CTO, not changes. | CEG `engine/gds/scheduler.py:735-797`; `engine/scoring/assembler.py:674-725` | UP-9 (f); BLOCKERS P-11, P-12; ACCEPTANCE R12, R13 |
| F-22 | **`expires_at` is honoured only by CEG scoring**, never by gates or GDS. It cannot stand in for withdrawal. CEG D3 as recorded covers scalar and inferred evidence, not relationship evidence. | IC-5; CEG `CENSUS.md:156,190-198,573` | BLOCKERS P-7 |
| F-23 | **#531 changed the deferred module `nary_inference_engine.py`.** That is a finding against OD-10's deferral, owned by #531's author. IV-20 is measured from `db2cf4bb`. | merged #531 `7a172102` | ACCEPTANCE IV-20 |
| F-24 | **`lanes/P1_MULTI_PROVIDER.md:70` is untrue after #532.** It says "default settings keep pre-P1 behaviour exactly"; settlement is now `max(flat, tracker)`. Recorded for Campaign II's owner; not fixed here. | merged #532 `6b1e4808` | IV-A note |
| F-25 | **Census evidence corrections.** `mcp_server.py` does not import `lead_router` or `deal_risk`: it defines MCP tools with those names that route to `enrich` (`app/agents/mcp_server.py:64-79`, :275-276); the agent modules are imported only by tests; and `mcp_server` itself is not served. `graph_sync_client` is not imported by `gate_client`: it is named only in comments (`app/services/gate_client.py:122`, `app/engines/orchestration_layer.py:99`), in tests, and in `tools/verify_contracts.py:162`'s path list (an existence check). `crm_field_scanner` is live only on the local/dev/test direct-access paths. | EIE `db2cf4bb` | §3 below; IV_RESIDUALS IV-B, IV-D, IV-E |

## 2. Verified facts by node (observed at the pinned SHAs)

**EIE.**
- Actions:
  - Advertised (`app/main.py:228-249`): `converge`, `graph-inference-result`, `enrich`, `enrich-and-sync`, plus the flag-gated sweep pair.
  - Runtime-allowed (near `:366-382`, moved by #537) adds `community-export`, `discover`, `enrichbatch`, `schema-proposal` and `writeback`. `simulate` is not an action (#537).
- Handler map: `handlers.py:1954` (`get_handler_map`, moved).
- Tenant comes only from `packet.tenant.org_id` (EIE-SEC-01, `chassis_handlers.py:34-41`).
- No handler reads `packet.provenance` today. The only provenance check is the `gate_ingress` middleware.
- Payload validation precedent:
  - `enrichment_sweep.validate_request` / `_envelope`: unknown keys refused, idempotency key ≤ 256, typed `SweepRefusedError`.
  - Flag precedent: `l9_enrichment_sweep_enabled` (`config.py:214`, moved).
- Integration harness (`tests/integration/test_observed_relationship_producer.py`):
  - real signed Gate, real CEG, Neo4j, `EIE_REQUIRE_INTEGRATION=1`;
  - `L9_SEAM_GATE_ROOT`, `L9_SEAM_CEG_ROOT`, `L9_SEAM_NEO4J_URI`;
  - CI wiring at `.github/workflows/ci.yml:683-730`.
- Make targets: `repo-test-fast`, `test-unit`, `test-integration`, `test-deep` (`Repo.mk:128-191`).

**Gate.**
- Payloads are opaque.
- Caller policy fields: node, kind, tenants and actions. One key per node; signatures are required.
- A consumer key may not claim a registered node identity.
- Idempotency is process-local, keyed `(tenant, action, idempotency_key)`, with a 24-hour TTL, and caches success only. The replay guard keys on `packet_id`.
- Packet limit: 262 144 bytes.
- The installed SDK in Gate is 1.3.4 (`5c1cfc2`).

**Odoo.**
- `plasticos_gate/services/gate_client.py` is the only SDK egress.
- Identities:
  - Consumer `odoo` has actions `("match", "converge")` plus admitted extras (`:44`, :212-215).
  - Sync identity has `("sync",)` only (`:48`).
  - The consumer is refused `sync` (`:177-178`).
- Sweep template files:
  - `gate_sweep.py:32-37`
  - `gate_client.py:459-486`
  - `gate_builders.py:34`, :552-569
  - `gate_mappers.py:596`, :890
  - `gate_allowlists.py:853`
  - `plasticos_enrichment/models/enrichment_sweep.py:227`, :351
  - the ADR-012 amendment `:156-176`
  - the tests listed in W1.
- The three CEG pack names are unset, so live sync refuses (`gate_sync.py:16-18`, :145-155; system parameters seeded empty at `graph_sync_data.xml:23`).
- The drain cron `cron_graph_sync_drain` runs every 15 minutes, `active=False`.
- ADR rules:
  - ADR-011:57: a new intelligence feature needs a named Gate action and an ADR note.
  - Numbering: next root ADR is **ADR-023**.
- Module versions (README `module_version` must match the manifest; `tests/test_readme_module_version_sync.py` enforces it):
  - `plasticos_gate` 19.0.1.15.0
  - `plasticos_matching` 19.0.3.4.2

**CEG.**
- Refusals:

  | Condition | Raised as |
  |---|---|
  | Relationship sync feature off | `FeatureNotEnabled` |
  | `refnamespace` violation | `ValidationError` |
  | Undeclared association | `ObservedAssociationRejectedError` (HTTP 422; the failure packet carries the class name) |
  | Precheck failure | `ValidationError` |
  | Row not recorded | `ExecutionError` |

- Flags:

  | Flag | Default |
  |---|---|
  | `relationship_sync_enabled` | True |
  | `observed_association_required` | False |
  | `evidence_identity_per_type_enabled` | True |
  | `remote_score_enabled` | False |
  | `ingress_packet_audit_enabled` | True |

- The synthetic `observedfrom` fixture pattern is at `tests/unit/test_tenant_mapping_identity.py:56-81` and :127-147.

## 3. Capability census (35 rows) and campaign destination

Destinations:

| Code | Destination |
|---|---|
| I | Realization I, done |
| II | Campaign II, merged (#531, #532, #534) |
| III | This pack's Campaign III |
| IV-A … IV-E | This pack's Campaign IV lanes |
| DEFER | Operator deferral (OD-10) |
| HOLD | Carried, unconfirmed recommendation (OPERATOR_DECISIONS §E) |

Existing active rows need evidence of use, not new code.

| # | Capability | Dest. | # | Capability | Dest. |
|---|---|---|---|---|---|
| 1 | Single-entity enrichment | IV-A | 19 | Outcome dispatcher | II (retired by #534, merged) |
| 2 | Multi-pass convergence | IV-A (proof reused) | 20 | Data hygiene agent | II (retired by #534, merged) |
| 3 | Inference rule engine | IV-A | 21 | Separate audit persistence | IV-C |
| 4 | Inference-unlock ranking | IV-A | 22 | Local scoring/decay | IV-D |
| 5 | Budgeted sweep | I | 23 | Lead routing | IV-D (evidence corrected, F-25) |
| 6 | Graph-return enrichment targets | IV-A (proof reused) | 24 | Deal risk | IV-D (evidence corrected, F-25) |
| 7 | Graph sync | IV-A (proof reused) | 25 | Sales handoff | IV-D |
| 8 | CRM scanner | IV-B | 26 | Legacy graph sync client | IV-E (evidence corrected, F-25) |
| 9 | Event emission | IV-C | 27 | Automatic schema promotion | IV-E (retirement check only) |
| 10 | Idempotent persistence/recovery | IV-C (proof reused) | 28 | Legacy transport enforcement | IV-E |
| 11 | Domain spec reader/publication | IV-B | 29 | Hierarchical synthesis | DEFER |
| 12 | Batch enrichment | IV-B | 30 | N-ary inference | DEFER |
| 13 | Schema discovery | IV-B | 31 | Observed CRM relationships | **III** |
| 14 | Governed schema proposal/approval | I | 32 | CRM writeback | HOLD |
| 15 | Corrective retrieval | I | 33 | CRM source adapters (Odoo ingress) | **III** |
| 16 | Legacy inference registry | II (retired by #531, merged) | 34 | MCP server | HOLD |
| 17 | Waterfall engine | II (retired by #532, merged) | 35 | Synthetic simulation bridge | Retired by #537 (merged); the carried HOLD (§E) is moot — G0 question IV-G0 4 |
| 18 | Provider quality scoring | II (retired by #532, merged) | | | |

Partition check: I = 3 rows (5, 14, 15; row 27 sits in IV-E but must not reopen I); II = 5 rows (16-20, all merged);
III = 2 rows (31, 33); IV = 19 rows plus the narrow row-27 check; DEFER = 2; HOLD = 2 (32, 34); retired by a merged PR
outside Campaign II = 1 (35, #537). Every row has exactly one destination. ACCEPTANCE IV-01 re-checks this.

"Proof reused" (rows 2, 6, 7, 10; and I rows 5, 14, 15): the earlier proofs remain valid at `db2cf4bb` (OD-20). One
combined deterministic rail run on a post-#531 image was completed under IV-21 (run `20261204T001317Z-ed25519` at
`6911eabc`), not a per-row rerun.

## 4. Campaign III write set against PRs (OD-14 §5; rebound at `db2cf4bb`)

| Path Campaign III writes | Earlier overlap | Now |
|---|---|---|
| `app/core/config.py` | #532 (disjoint hunks) | #532 merged; W3 builds on it. |
| `tools/l9_enrichment_manifest.yaml` | #534 (adjacent entries) | #534 merged; W3 builds on it. |
| `app/main.py`, `app/engines/handlers.py`, `app/engines/orchestration_layer.py` | #537 (simulation retirement) | #537 merged; W3 builds on it. These are C-13 files: review the lockstep. |
| `app/services/crm/observed_relationship_producer.py`, new `observed_association_core.py`, `odoo_ingress.py`, `observed_association_ingest.py` | none | none |
| `tests/unit/test_sweep_activation.py`, `tests/services/test_gate_registration.py`, new tests | none | none |
| `docs/contracts/observed-association-ingest.md`, `docs/contracts/dependencies/constellation-gate.yaml`, `docs/INVARIANTS.md` | none | none |
| `domains/plasticos/spec.yaml` (only after G3) | none | none |

Open PRs at `db2cf4bb` (#488, #502, #535) touch none of these.

Campaign III does **not** write `AGENTS.md`, `TODO.md`, `tests/compliance/test_module_reachability.py`,
`.pre-commit-config.yaml` or `app/services/chassis_handlers.py`. The
producer stays in `STAGED_ARTIFACTS` unchanged (a staged entry whose module still exists does not fail, per
`test_module_reachability.py:196-202`).

# Lane A — outcome feedback: inventory (D1) and paired-test specification (D2)

Lane R2-AD · baseline EIE `main` `1a639d173e5815e9d55bbf76c4cb07e2225eb298` (tree `08714690`) · authority `l9.projection/coding-agent-execution@1`, bundle `@acbd296b0714` at `.github` `95015fcb` · labels O (observed), I (inferred), U (unknown), as in [PHASE0_REFRESH.md](../PHASE0_REFRESH.md).

## 0. Verdict

| Candidate | Disposition | Smallest delta |
|---|---|---|
| **A-1** dormant corrective request (`outcome_delegator.py` + `app/models/events.py`) | **retire**. Nothing in EIE produces its inputs, and no Gate action EIE serves carries them (O). Whether any peer (CEG, Gate) emits such a verdict is unknown (U) until the peer census in §7 is done. Even if a peer did, EIE has no ingress for it. Its one action (emitting a new `EnrichRequest`) would breach graph-return rule 7 and D8's F4. Everything else it offers is already done, better, by an active owner. | Delete 3 files; remove 1 baseline entry; fix 2 stale notes (§5.1) |
| **A-2** sweep selection informed by retained graph-return targets | **defer**: no evidence of value. A06 decides, with thresholds frozen below. Promote only on a strictly positive valid-field gain at no extra provider calls. | Specified, not admitted (§5.2) |
| **A-3** the HTTP `/api/v1/converge` paths do not lease graph-return targets | **no-op**, by design. Graph-return ingress and tenancy are Gate-only (intake rule 1). | none |
| **A-4** the active intake → claim → settle path | **keep** (no-op). It is the existing owner. A01-A05 pin it as regression witnesses for any campaign change touching convergence state. | none |
| **A-5** second producer: SDK action `community-export` (`chassis_handlers.handle_community_export`) feeds the same intake | **complete**. Its envelope carries no `idempotency_key`, so each delivery gets a fresh producer key and exact-key dedup never matches a replay (§1.4a, audit finding AD-F1). Whether the producer delivers value is a separate unknown (§7). | Thread the outer packet's producer key into the envelope (§5.4) |

No candidate in Lane A activates code. D7 ("activate dormant components") is satisfied here by a retirement with a compatibility census, as the pack allows: "If no incremental behavior, propose retirement after compatibility census" (CAMPAIGN.md, Lane A). (O)

## 1. Inventory

### 1.1 Dormant: `app/services/outcome_delegator.py` (195 lines)

| Symbol | Line | What it does | Callers under `app/` | Other callers | Label |
|---|---|---|---|---|---|
| `_ELEVATED_CONSENSUS_THRESHOLD = 0.80` | 38 | Corrective consensus threshold, versus a stated "standard 0.65" | none | `tests/services/test_outcome_delegator.py::test_elevated_consensus_threshold` | O |
| `_ELEVATED_MAX_VARIATIONS = 4` | 39 | Corrective variation count | none | `test_elevated_max_variations` | O |
| `_CORRECTIVE_PASS_LABEL = "outcome_corrective"` | 40 | Lineage label | none | `test_pass_label_set` | O |
| `parse_outcome_payload(payload)` | 46 | Requires `entity_id`, `run_id`, `verdict`, `failed_gates`. Raises `ValueError` on missing keys or an unknown verdict. Builds an `OutcomeEvent`. | none | 5 `test_parse_*` | O |
| `_build_idempotency_key(entity_id, run_id)` | 84 | `sha256("entity_id:run_id")` | `build_corrective_request` | 2 `test_idempotency_*` | O |
| `_select_target_fields(event)` | 96 | Fields from `failed_gates` entries shaped `gate:field`, then fields with a negative `confidence_deltas` value, most negative first, de-duplicated | `build_corrective_request` | `test_gate_colon_parse`, `test_gate_no_colon_ignored`, `test_delta_negative_included`, `test_delta_ordering_most_negative_first`, `test_no_duplicates` | O |
| `build_corrective_request(event)` | 127 | Returns `None` unless the verdict is `REJECTED`. Otherwise returns an `EnrichRequest` with `consensus_threshold=0.80`, `max_variations=4`, `idempotency_key`, `objective` text, `object_type` from metadata (default `"unknown"`), and `schema = dict.fromkeys(target_fields, "string")`. | none | 9 tests | O |

The docstrings claim integration points that do not exist:
- they name `app/handlers/handle_outcome.py` and `task_queue.enqueue`;
- neither exists (`grep` for `handle_outcome` under `app/` finds only these docstrings). (O)

Two latent defects would matter only if A-1 were activated:
- `schema = dict.fromkeys(target_fields, "string")` declares every target field a string. A declared `int`, `enum` or `list` field would then be asked for and coerced as a string. That contradicts the tenant declaration the admission boundary enforces (`_type_defect`, EIE-PR-U01). (O for the code; I for the effect.)
- `object_type` falls back to `"unknown"`, which no cartridge declares. (O)

### 1.2 Dormant model: `app/models/events.py` (38 lines)

| Symbol | Line | Importers under `app/` | Other importers | Label |
|---|---|---|---|---|
| `OutcomeVerdict(StrEnum)`: `ACCEPTED`, `REJECTED`, `PARTIAL` | 15 | `app/services/outcome_delegator.py:31` only | `tests/services/test_outcome_delegator.py:10` | O |
| `OutcomeEvent` dataclass: `entity_id`, `run_id`, `verdict`, `failed_gates`, `confidence_deltas`, `graph_score`, `metadata` | 24 | the same | the same | O |

`app/models/__init__.py` does not re-export either symbol. (O)

Consequence for the delta: if only the delegator were deleted, `app.models.events` would become unimported. `test_no_undeclared_unreachable_modules` (`tests/compliance/test_module_reachability.py:212`) would then fail. The two files must go together. (I, from the test's rule)

### 1.3 Census of every other reference to A-1

| Location | Kind | Content | Label |
|---|---|---|---|
| `tests/services/test_outcome_delegator.py` | test (21 cases) | All 21 pass at `1a639d17` (PHASE0 §7) | O |
| `tests/compliance/test_module_reachability.py:113` | baseline | `"app.services.outcome_delegator"` in `UNREACHABLE_BASELINE` (shrink-only) | O |
| `tests/compliance/test_module_reachability.py:96-102` | comment | "outcome_delegator.py is 100% covered and still imported by nothing under app/ … orchestration_layer.run_outcome_feedback … is gone — EIE-006" | O |
| `AGENTS.md:357` | stale note | claims a collection failure (`OutcomeVerdict.GRAPH_REJECTED`); false at `1a639d17` | O |
| `TODO.md:97` | stale note | claims `POST /v1/outcomes` is live; it was retired 2026-09-02 | O |
| Realization I `docs/campaigns/eie-capability-realization-12-02-26/{AUDIT.md:61, EVIDENCE_DETAIL.md:7, PHASE0_FREEZE.md:255}` | campaign evidence | historical; immutable campaign records | O |
| `#502` `Repo.mk` `repo-test-fast` | open PR | names `tests/services/test_outcome_delegator.py` literally; `tests/ci/test_pr_test_coverage.py` (in #502) fails on a collected file listed nowhere | O |
| `scripts/`, `tools/`, `chassis/`, `infra/`, `Makefile`, `Repo.mk` (main), `pyproject.toml`, `.coveragerc`, `sonar-project.properties`, `.github/**`, `config/**` | operator roots and config | **no reference** (Grep) | O |
| `docs/contracts/**`, `tools/l9_enrichment_manifest.yaml`, `app/main.py` action lists | contracts and manifest | **no reference**; no outcome action is advertised or allowed | O |
| Stores, migrations, env keys | persistence and config | **none**: the module persists nothing and reads no setting | O |

### 1.4 Active: `app/services/graph_return_channel.py` (654 lines)

| Symbol | Line | Role | Label |
|---|---|---|---|
| `EnrichmentTarget` (frozen) | 39 | `entity_id`, `tenant_id`, `field_name`, `seed_value`, `source_confidence`, `origin_packet_id`, `origin_inference_rule`, `created_at`, `intake_id` (internal; not in `to_dict`) | O |
| `CONFIDENCE_FLOOR = 0.55` | 67 | intake floor (rule 2) | O |
| `GRAPH_RETURN_TTL_SECONDS` = 7 d, `GRAPH_RETURN_LEASE_SECONDS` = 300 s, `GRAPH_RETURN_TENANT_CAPACITY` = 10 000 | 70-74 | lifecycle bounds (rules 5-7) | O |
| `REJECT_MALFORMED`, `REJECT_CROSS_TENANT`, `REJECT_BELOW_THRESHOLD`, `REJECT_FIELD_NOT_IN_SCHEMA`, `REJECT_TYPE_MISMATCH` | 77-81 | rejection reasons; `unchanged_fact`, `ttl_expired` and `attempts_exhausted` are set in `pg_store` (2450, 2592, 2605) | O |
| `GraphReturnCapacityError` | 84 | refuses the whole packet (never half-accepted) | O |
| `GraphReturnRejection`, `GraphReturnClaim` (`durable` = owner token present) | 104, 114 | intake refusal record; one converge's lease | O |
| `validate_graph_inference_packet` | 125 | action must be `graph-inference-result`; `inference_outputs` must be a list | O |
| `producer_key(packet)` | 136 | header `idempotency_key`, else `packet:<packet_id>` | O |
| `_identity`, `_confidence`, `_classify_output`, `classify_packet`, `extract_targets_from_packet` | 145-240 | per-output binding; tenant taken only from `packet.tenant.org_id`; an output naming another tenant is `cross_tenant` | O |
| `intake_key(packet_key, target)` | 242 | sha256 of producer key, tenant, entity, field, rule and canonical value | O |
| `_durable_store()` | 258 | `pg_store` when its engine is initialised, else `None` (in-process fallback) | O |
| `GraphReturnChannel.submit` / `_retain` / `_enqueue` | 331 / 351 / 398 | durable intake (one transaction per packet) or the in-process fallback | O |
| `GraphReturnChannel.claim_for_entity` | 442 | durable lease (`claim_graph_return_targets`, `FOR UPDATE SKIP LOCKED`, fencing token) or in-process `take_for_entity` | O |
| `GraphReturnChannel.settle` | 489 | records outcomes and rejections by `intake_id` under the claim's owner token | O |
| `drain`, `take_for_entity`, `_forget`, `stats` | 519-616 | in-process fallback and the operator view | O |
| `build_graph_inference_result_envelope` | 618 | builds a `graph-inference-result` packet (`source_node="graph-service"`). It takes **no** `idempotency_key`, so the header's is `None`. Runtime caller: `chassis_handlers.handle_community_export` (§1.4a). Also used by tests. | O |
| `handle_graph_inference_result` | 638 | SDK handler; answers `status`, `targets_queued`, `packet_id`, `tenant` | O |

Registration and advertisement:
- `chassis_handlers.register_all_handlers` registers the handler (`chassis_handlers.py:115`);
- `app/main.py` lists `graph-inference-result` in `ADVERTISED_ACTIONS` (`:230`) and `RUNTIME_ALLOWED_ACTIONS` (`:379`);
- `contract_enforcement.py:33,49` lists it (that module is itself in `UNREACHABLE_BASELINE`; Lane B/C context). (O)

Store, in `app/services/pg_store.py`:
- `GraphReturnTarget` (2218), `GraphReturnIntake` (2269), `GraphReturnIntakeResult` (2307), `GraphReturnRecord` (2317);
- the per-tenant advisory lock (2368), `_unchanged_facts` (2371), `retain_graph_return_targets` (2475), `claim_graph_return_targets` (2556), `settle_graph_return_targets` (2652) and `graph_return_status_counts` (2703);
- migration `migrations/versions/006_graph_return_targets.py`. (O)

### 1.4a Active: second producer, `community-export` (`app/services/chassis_handlers.py`)

| Symbol | Line | Role | Label |
|---|---|---|---|
| `handle_community_export(tenant, payload)` | 23-75 | Reads `payload["communities"]`. Each element with an `entity_id` and a non-`None` `community_id` becomes an output: `field: "community_id"`, `value: <community_id>`, `confidence: 0.95` (constant), `rule: "louvain_community_detection"`. It builds a **new** packet with `build_graph_inference_result_envelope` and calls `GraphReturnChannel.submit`. It answers `status`, `targets_queued` and the **inner** `packet_id`. | O |
| tenant binding | 35-39 | The tenant is the SDK's `tenant` argument (`packet.tenant.org_id`, EIE-SEC-01). A payload `tenant_id` is ignored. Pinned by `tests/services/test_graph_return_channel.py::test_community_export_ignores_payload_tenant_id`. | O |
| `register_all_handlers` | 116 | `register_handler("community-export", handle_community_export)` | O |
| `RUNTIME_ALLOWED_ACTIONS` | `app/main.py:371` | `community-export` is runtime-allowed. It is **not** in `ADVERTISED_ACTIONS`. | O |
| `contract_enforcement.py:30` | — | maps `community_export` → `community-export` (module is in `UNREACHABLE_BASELINE`) | O |

Identity on a replay:
- the handler never reads the outer Gate packet, so the outer header's `idempotency_key` and `packet_id` are discarded (the two-argument signature cannot see them) (O);
- the inner envelope has `idempotency_key = None` (O, checked with the SDK at `1a639d17`), so `producer_key` is `packet:<fresh uuid>` on every delivery (O);
- `intake_key` therefore differs on each replay, and exact-key dedup (rule 3) never matches (I, from `intake_key`).

What a replay does today:
- **durable store**: the replayed fact (same tenant, entity, field, rule and value, same 0.95 confidence) is caught by semantic dedup, rule 4: it is recorded `rejected(unchanged_fact)` while an accepted row holds the fact. Once that row has expired, a replay is retained again as new. (I, from rule 4 and `pg_store._unchanged_facts`; not executed in this lane)
- **in-process fallback**: `_seen` is keyed by `intake_key`, so every replay is queued again: duplicate targets (I, from `_enqueue`);
- the answer's `targets_queued` counts each replay as newly accepted in the fallback (I).

Value of the targets: `community_id` is a CEG GDS-written property that EIE's specs do not declare (`docs/contracts/dependencies/constellation-gate.yaml:138-143`). With a declared tenant spec, every community target is therefore leased and then `rejected(field_not_in_schema)` at consumption (O for the contract text; I for the outcome). Whether Gate routes `community-export` to EIE at all is unknown (U: Gate routing table not read).

Tests: `tests/services/test_chassis_handlers.py` (empty, missing-key and filtering cases) and `tests/services/test_graph_return_channel.py:170` (tenant). No test replays a community export. (O)

### 1.5 Active: the claim and planner path in `app/engines/convergence_controller.py`

| Symbol | Line | Role | Label |
|---|---|---|---|
| `GRAPH_INFERENCE_SOURCE = "graph_inference"` | 126 | the source a seeded value carries | O |
| `PassResult.graph_seeded_fields` | 158 | per-pass record; `_assemble_convergence_response` puts it into `graph_seeded` (1217, 1231) | O |
| `ConvergenceState.planner_unlock_inputs` | 204 | the corrective planner signal (Realization I, Lane 2 consolidation) | O |
| `run_convergence_loop(…, tenant_id, entity_id, …)` | 210 | leases graph targets only when both identities are set | O |
| per-pass block "GRAPH RETURN (EIE-POST-F001)" | 405-418 | `_apply_graph_targets(await _claim_graph_targets(...))`, **before** planning, so the planner sees seeded values as known | O |
| `planner.plan_pass(…, unlock_inputs=state.planner_unlock_inputs)` | 427-444 | the planner input; never launches a pass | O |
| `state.planner_unlock_inputs = _planner_unlock_inputs(...)` | 683-697 | the next pass's corrective input from blocked derivations (`corrective_retrieval.planner_unlock_inputs`, `corrective_retrieval.py:223`) | O |
| `_settle_graph_consumption(graph_ledger, _consumption_key(...))` | 756 | once, after the loop | O |
| `GraphConsumption` (`record`, `refuse`, `seed`) | 895-922 | outcome ledger: `seeded`, `outranked`, `kept_entity_value`, `kept_stronger_value`; refusals `field_not_in_schema`, `type_mismatch` | O |
| `_claim_graph_targets` | 925 | a store failure yields `[]` and leaves rows retained (logs `graph_return_claim_failed`) | O |
| `_settle_graph_consumption` | 947 | a settle failure is left to lease expiry (`graph_return_settle_failed`) | O |
| `_consumption_key` | 968 | `converge:<idempotency_key>`, else `converge:<tenant>:<entity>` | O |
| `_apply_graph_targets` | 1116 | declared-field and type checks; never replaces entity-supplied values; a stronger held value wins | O |

Callers of `run_convergence_loop` that pass identity:
- `app/engines/handlers.py:1540` (SDK `converge`, reached by Gate and by the sweep through `sweep_handlers._canonical_converge`, `sweep_handlers.py:305`). (O)

Callers that do not pass identity:
- `app/api/v1/converge.py:709` (`converge_single`) and `:835` (`converge_batch`). (O)

### 1.6 Tests covering the active path (all at `1a639d17`)

- unit: `test_graph_return_intake.py`, `test_graph_return_store_logic.py`, `test_graph_inference_producer_contract.py`, `test_worker_singleton_invariant.py`, `test_deployment_topology.py`, `test_sweep_activation.py`, `test_sweep_closed_loop.py`, `test_converge_graph_only_field_set.py`, `test_audit_typed_state_entry.py`;
- services: `test_graph_return_channel.py`, `test_chassis_handlers.py`, `test_gate_registration.py`;
- contracts: `tier2/test_graph_return_intake_contract.py`, `tier2/test_convergence_signals_contract.py`, `tier2/test_corrective_consolidation_guards.py`, `test_retired_surfaces.py`, `test_enrich_request_identity.py`;
- integration (PostgreSQL): `test_graph_return_store_pg.py`, `test_corrective_graph_return_pg.py`;
- e2e rail: `tests/e2e/gate_loop/{rail.py,test_rail_harness.py,driver/gate_loop_driver.py,compose.gate_loop*.yml,README.md}`. (O)

## 2. Producer identities and bindings

| Aspect | Existing intake (active) | Dormant delegator | Label |
|---|---|---|---|
| Producer | **Two.** (1) CEG `engine/gate_egress.emit_graph_inference_result`, through Gate, action `graph-inference-result`. (2) EIE's own `handle_community_export` (SDK action `community-export`), which wraps community labels in a `graph-inference-result` envelope and submits it to the same channel (§1.4a). | none: no Gate action, packet or module produces `verdict` / `failed_gates` / `confidence_deltas` for EIE | O (EIE side; CEG source U, see PHASE0 F2) |
| Event identity | `producer_key` = header `idempotency_key`, else `packet:<id>`; `intake_key` = producer key plus fact; `fact_key` = fact regardless of sender | `sha256(entity_id:run_id)` | O |
| Tenant | `packet.tenant.org_id` only; output-claimed tenants refused (`cross_tenant`) | none: no tenant field anywhere | O |
| Entity | output `entity_id` (string or int, non-empty) | `entity_id` (stringified) | O |
| Cartridge / node | none stored; the current spec applies at consumption (`field_not_in_schema`, `type_mismatch`; node-bound declarations when a node is bound) | none; `object_type` from metadata, default `"unknown"` | O |
| Rejection reasons | `malformed` (not recorded), `cross_tenant`, `below_threshold`, `unchanged_fact`, `field_not_in_schema`, `type_mismatch`, `ttl_expired`, `attempts_exhausted` | `ValueError` on a missing key or unknown verdict (NACK) | O |
| Lifecycle | `retained` → `consuming` → `consumed` / `rejected` / `expired`; durable; TTL 7 d; lease 300 s; `max_attempts` 5 | none: a transient object | O |
| Deduplication | exact: `intake_key` (retransmit / retry / replay); semantic: `unchanged_fact` (an echo at ≤ the held confidence). **Gap (A-5):** a `community-export` replay gets a fresh producer key, so only the semantic rule catches it, and only on the durable store. | `entity_id:run_id` key on the request (only meaningful if a queue honoured it; none exists) | O |
| Claim / retry | lease per (tenant, entity), fencing token, `SKIP LOCKED`; each lease counts an attempt; settle only under the token; a failed settle leaves the row to lease expiry | none | O |
| Effect | seeds a value as `graph_inference` into the next authorized converge of that entity; never starts a converge, sweep or provider call (rule 7, F4) | builds a request to run a **new** enrichment at elevated cost | O |
| Planner effect | a seeded field is known, so the planner does not ask a provider for it unless it falls below threshold; blocked derivations feed `planner_unlock_inputs` | target fields would become the new request's schema | O |

## 3. Dormant corrective behavior compared with the existing intake

| Dormant behavior | Existing owner today | Missing useful behavior? | Label |
|---|---|---|---|
| Re-target fields named by a rejection (`gate:field`) | CEG readiness `critical_gaps` / `enrichment_targets` → `enrichment_sweep.targets_for` (`:435`), within a consumer-authorized sweep; within a converge, `planner_unlock_inputs` names the missing inputs of blocked derivations | **No.** The input this derivation needs (a rejection verdict with gate names) is produced nowhere in EIE and reaches EIE through no served action. Peer production is U (§7). The constellation's equivalent signal (readiness gaps) already drives target selection. | O / I |
| Prioritise by the most negative confidence delta | the planner's ranking from field confidences, thresholds, deciding fields and the unlock index (`meta_prompt_planner.plan_pass`); the sweep's `rank` (`:416`) | **No.** No producer supplies `confidence_deltas`. | O |
| Elevated consensus (0.80) and variations (4) for a corrective pass | per-field thresholds (`consensus_engine.apply_field_confidence_thresholds`) and the planner's pass budget (post-#320 F2) | **No evidence of value.** More variations are more provider calls; under D11 and the sweep budget, extra spend needs a measured gain. None exists. | O / I |
| Launch a new enrichment after rejection | forbidden: intake rule 7 and D8 F4; a consumer-authorized sweep is the only autonomous-adjacent trigger | **Must not be added** | O |
| Idempotency per (entity, run) | `intake_key` / `fact_key`; sweep `converge_idempotency_key(sweep_id, entity_id)`; converge idempotency keys | No | O |
| Skip accepted and partial outcomes | graph-return never acts on a verdict | n/a | O |

Conclusion: no incremental behavior survives the comparison. Retire A-1 (§5.1). (I)

## 4. Eight-stage traces

| Stage | A-1 delegator | A-2 sweep selection | A-3 HTTP converge | A-4 intake → claim → settle |
|---|---|---|---|---|
| Intent | turn a graph rejection into a corrective re-enrichment (EvidenceRL/CRAG, module docstring) | converge entities that hold retained graph targets before they expire | direct-API converge | retain CEG inferences durably; seed them into the next authorized converge |
| Implementation | `outcome_delegator.py:46-195`; `models/events.py` (O) | none (O) | `api/v1/converge.py:637-877` (O) | `graph_return_channel.py`; `pg_store.py:2196-2720`; `convergence_controller.py:405-418, 756, 895-1185` (O) |
| Caller | none under `app/`; tests only (O) | n/a; the sweep is called by the consumer through Gate (O) | HTTP clients with an API key (O) | Gate → SDK handler; SDK `converge` (`handlers.py:1540`), sweep (O) |
| Config | none (O) | would read `L9_ENRICHMENT_SWEEP_ENABLED` and the sweep settings (O) | `Settings` (O) | `pg_store` engine presence; constants in `graph_return_channel.py:67-74`, not env-configurable (O) |
| Contract | none (O) | `enrichment-sweep.md` (rank: critical gaps, then CEG order, then readiness) (O) | `api/openapi.yaml` (O) | `graph_return_intake.md`; tier-2 contract test (O) |
| Persistence | none (O) | would read `graph_return_targets` (O for the table) | the loop store `LoopState` (O) | `graph_return_targets`, migration 006 (O) |
| Consumer | none (O) | sweep results → consumer human review (O) | API caller (O) | the converge pass: `graph_seeded`, per-field evidence (O) |
| Measurable outcome | none observable; activation would add provider calls (I) | U: unconsumed-target expiry and the valid fields gained per sweep dollar (PHASE0 F8) | n/a | per-state counts (`graph_return_status_counts`), outcome per target, `graph_seeded` per pass (O) |

## 5. Proposed deltas

### 5.1 A-1 retire

| Kind | Exact item |
|---|---|
| Delete | `app/services/outcome_delegator.py` (all symbols in §1.1) |
| Delete | `app/models/events.py` (`OutcomeVerdict`, `OutcomeEvent`) |
| Delete | `tests/services/test_outcome_delegator.py` (21 tests) |
| Edit | `tests/compliance/test_module_reachability.py`: remove `"app.services.outcome_delegator"` from `UNREACHABLE_BASELINE` (line 113); amend the comment at lines 96-102 so it no longer names the module as a live example |
| Edit (append-only) | `AGENTS.md`: a dated correction for line 357 (the stale collection-failure note), per the file's append-only rule (§14) |
| Edit | `TODO.md:97`: the retired `/v1/outcomes` endpoint and the retired delegator |
| Conditional | if #502 merges first: remove the `tests/services/test_outcome_delegator.py` line from `Repo.mk` `repo-test-fast` (otherwise `#502`'s list names a deleted file) |
| Stores, migrations, config keys, contracts, fixtures | **none** |

Negative witnesses for A-1:
- `test_no_undeclared_unreachable_modules` and `test_baseline_is_shrink_only` stay green;
- no `app/` import of `app.models.events` or `app.services.outcome_delegator` remains;
- X01 and X05 stay green.

### 5.2 A-2 (deferred; specified only)

If A06 shows a gain, the candidate delta would be:
- in `app/engines/enrichment_sweep.py` `rank`, a stable tie-break after critical gaps that prefers candidates holding open `graph_return_targets` rows;
- read through a new read-only `pg_store.graph_return_open_entities(tenant_id, entity_ids) -> set[str]`;
- no new table, column, migration, config key or contract shape.

It touches the sweep's shared ranking (`docs/contracts/enrichment-sweep.md` §rank). It therefore needs a contract-text amendment and a D3 CTO question. It starts nothing: ranking only orders candidates the consumer already authorized (F4 preserved). (I)

### 5.3 A-3, A-4

No change.

### 5.4 A-5 complete (replay identity for `community-export`)

| Kind | Exact item |
|---|---|
| Edit | `app/services/graph_return_channel.py` `build_graph_inference_result_envelope`: add an optional keyword `idempotency_key: str \| None = None`, passed through to `create_transport_packet(idempotency_key=…)` (the SDK signature accepts it; O) |
| Edit | `app/services/chassis_handlers.py` `handle_community_export`: take the outer packet as a third argument, `(tenant, payload, packet)`, as `handle_graph_inference_result` already does. Build the envelope with `idempotency_key=f"community-export:{producer_key(packet)}"`, so a Gate retransmit of one export maps to one producer key. |
| Tests | `tests/services/test_chassis_handlers.py` and `tests/services/test_graph_return_channel.py` call the handler with two arguments; they gain the packet argument. A new replay case goes in A02 (§6). |
| Stores, migrations, config keys, contracts | **none**. The intake columns and keys are unchanged; only the producer key the envelope carries changes. |
| Governance | `chassis_handlers.py` is in the C-13 transport lockstep set (`AGENTS.md:178`), so the change needs the C-13 alignment review, not an ad hoc edit. |

Negative witnesses:
- a CEG `graph-inference-result` packet is answered and recorded exactly as before (A01, A02 unchanged);
- the tenant rule still holds (`test_community_export_ignores_payload_tenant_id`).

Rejected alternatives:
- deriving a key from the payload contents would make two genuinely distinct exports with equal labels collide; the outer packet's key is the producer's own identity;
- dropping the producer is a larger decision that rests on the unknowns in §7, so it is not the minimal delta.

### 5.5 Eight-stage trace for A-5 (extends §4)

| Stage | A-5 `community-export` |
|---|---|
| Intent | inject Louvain community labels as enrichment targets for later passes (handler docstring) (O) |
| Implementation | `chassis_handlers.py:23-75`; `graph_return_channel.build_graph_inference_result_envelope` (`:618`) (O) |
| Caller | SDK runtime, action `community-export` (`chassis_handlers.py:116`; `main.py:371`); the Gate route to it is U |
| Config | none; constant confidence 0.95 and rule `louvain_community_detection` (O) |
| Contract | none of its own; it rides `graph_return_intake.md`. `constellation-gate.yaml:138-143` says EIE specs do not declare `community_id` (O) |
| Persistence | `graph_return_targets` via `_retain` (durable) or the in-process queue (O) |
| Consumer | the next authorized converge of the entity; with a declared spec, `rejected(field_not_in_schema)` (I) |
| Measurable outcome | per-state counts for `rule = louvain_community_detection`; duplicates on replay (fallback) (I); production volume U |

## 6. Paired-test specifications (D2; frozen before any candidate result)

Common frame for every A test:

| Item | Frozen value |
|---|---|
| Baseline SHA | `1a639d173e5815e9d55bbf76c4cb07e2225eb298` |
| Candidate SHA | the D4 lane head admitted at D3; recorded in the receipt |
| Persistence | a disposable PostgreSQL owned by the test (`EIE_TEST_DATABASE_URL`, as in `tests/integration/test_graph_return_store_pg.py`); in-process arm without it |
| Provider | deterministic double (`app/services/deterministic_provider.py` pattern): scripted replies per field; every call counted; **0 paid calls** |
| Budget | `max_budget_tokens` from the fixture; sweep `daily_budget_usd = 1.00`, ceiling `L9_SWEEP_MAX_DAILY_BUDGET_USD = 1` |
| Tenants | `acme` (cartridge `acme` declaring `name:string`, `region:enum[na,eu]`, `employees:int`, `grade:enum[a,b,c]`) and `other` (a disjoint cartridge) |
| Oracle | a per-case expected table (fields → value, state, outcome, provider calls), checked in beside the test |
| Metrics | `valid_resolved_fields` (admitted values equal to the oracle), `invalid_admitted_fields`, `provider_calls`, `tokens`, `repeated_targets` (rows leased more than once without settle), `futile_requests` (provider calls for a field already resolved before the call), per-state row counts |
| Reporting | per-case baseline/candidate deltas; no aggregate-only result |

| ID | Fixture | Steps | Oracle / threshold (frozen) |
|---|---|---|---|
| **A01** | `acme` packet with one eligible output `{entity_id:"e-1", field:"grade", value:"b", confidence:0.80, rule:"r-grade"}`. `e-1` lacks `grade`; the provider double cannot resolve `grade`. | submit through `handle_graph_inference_result`; run one SDK `converge` for `acme/e-1` | exactly 1 row `retained` → `consumed` with outcome `seeded`; `graph_seeded == ["grade"]`; `attempts == 1`; a second converge leases **0** rows; provider calls for `grade` = **0** |
| **A02** | the A01 packet delivered 3 times (same header `idempotency_key`), then the same fact from a different producer key at confidence 0.80 | submit ×4; converge ×2 | rows: 1 `consumed` + 1 `rejected(unchanged_fact)`; every answer's `targets_queued` = 1 for the first 3 deliveries; provider calls attributable to graph-return = **0**; `repeated_targets == 0`. **Community-export replay (A-5):** one outer `community-export` packet (fixed header `idempotency_key`, `communities: [{entity_id:"e-1", community_id:7}]`) delivered 3 times, on both the durable and the in-process arm. Baseline expectation, recorded as measured: durable = 1 `retained` + 2 `rejected(unchanged_fact)`; in-process = 3 queued targets (the gap). Candidate threshold (frozen): exactly 1 row or queued target per arm, `targets_queued` = 1 on all 3 answers, and 0 duplicate seeds in the next converge. |
| **A03** | A01's packet; **no** converge or sweep issued; sweep flag off | submit; wait past a simulated clock of 7 d + 1 s; run the store's expiry path | provider calls = **0**; converges started = **0**; final row state `expired(ttl_expired)` |
| **A04** | four outputs: one claiming `tenant:"other"`; one for an undeclared field `colour`; one with `employees:"many"` (type defect); one for entity `e-2` | submit to `acme`; converge `acme/e-1` and `other/e-1` | `cross_tenant` recorded and never leased; `colour` → `rejected(field_not_in_schema)`; `employees` → `rejected(type_mismatch)` and not seeded; `e-2` untouched by `e-1`'s converge; `other` leases **0** rows |
| **A05** | an A01 row R (`max_attempts = 2`); a converge with budget 0 | (1) while R is `retained`, run the budget-0 converge; (2) converge #1 leases R and is killed before settle; advance past 300 s; (3) converge #2 leases R; kill; advance; (4) attempt a third lease | (1) **0** provider calls; R stays `retained` with `attempts = 0` (`budget_exhausted` stops the pass before the claim); (2) R is claimable again with a new fencing token, and the old token cannot settle (0 rows changed); (3)-(4) after 2 leases R is `expired(attempts_exhausted)` and the third lease takes 0 rows |
| **A06** | paired set of 8 entities: 4 "actionable" (a retained target fills a field the oracle needs and the provider cannot supply), 4 "already resolved" (the entity carries the field, or the provider double returns it at 0.90 ≥ target 0.70) | arm B = baseline sweep ranking; arm C = A-2 candidate ranking; identical candidates, budget and scripts | **Promote A-2 only if all hold:** `valid_resolved_fields(C) − valid_resolved_fields(B) ≥ 1`; `provider_calls(C) ≤ provider_calls(B)`; `invalid_admitted_fields(C) = 0`; no case where C resolves fewer oracle fields than B. Otherwise A-2 closes **defer → retire** with the receipt (X05). For A-1, A06 is satisfied by X05: deletion changes no case's metrics (all deltas 0). |

The A01-A05 rows already have partial coverage in `tests/unit/test_graph_return_intake.py`, `tests/integration/test_graph_return_store_pg.py` and `tests/contracts/tier2/test_graph_return_intake_contract.py`. At D4, each row either cites an existing test node id that already asserts its oracle, or adds one. (I)

## 7. Residuals and questions

- The CEG producer source at the pinned revision (`84bd422`) was not read in this lane. The EIE pin test is the evidence. The brief's committed form (#526, `briefs/R2-AD.md`) names CEG and Gate as read-only peers. My CTO ASSIGN did not, so they were not attached. (U)
- Production expiry counts are unknown (PHASE0 F8). They are the only evidence that could make A-2 worth pursuing beyond the fixture. (U)
- A-5: who sends `community-export`, whether Gate routes it to EIE, and whether any tenant spec declares `community_id` are unknown. If no tenant declares it, every community target ends `rejected(field_not_in_schema)`, and the producer's value is in question beyond the replay fix. That question needs the Gate and CEG census and is a D3 item. (U)
- A-1's retire edits `AGENTS.md` (append-only) and `TODO.md`, which are outside this lane's write paths. They are routed in [OVERLAP.md](../OVERLAP.md) §4.

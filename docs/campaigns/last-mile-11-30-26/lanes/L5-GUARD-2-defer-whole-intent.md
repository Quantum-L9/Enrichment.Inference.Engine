# Lane L5-GUARD-2 — defer the whole intent while the two-writer contract is unproven

Implements: X-CEG-ROWREFUSE option 1 (master 2026-12-02 03:53Z); follows L5-GUARD (#473, merged 5277b04f) and L5-GUARD-C.

Defect: with the tenant unproven, L5-GUARD withholds shared fields and sends an identity-only row. On a flags-off CEG that row passes the row contract, but the Neo4j write fails (ExecutionError, CEG engine/handlers.py:1972-1986). The cause is CEG init_schema, which makes every spec-required property an existence constraint (handlers.py:3505-3528), and PlasticOS declares Facility.name required (domains/plasticos/spec.yaml:34-35) while L5-GUARD withholds it as shared. Any failure other than TwoWriterContractNotLiveError takes the bounded retry and ends failed_terminal/retry_exhausted (pg_store.py:1327,1348,1468). So the whole intent, including the withheld fields, is lost for every subject CEG has not seen. Observed on Gate's rail at 03:44-03:46Z (Gate f1139144, EIE 5277b04f, CEG 1f849d23).

Rule: while a tenant is unproven, if the projection cut would withhold ANY shared field from a row, the guard defers the WHOLE intent (settle deferred, reason contract_unproven) and sends nothing. No identity-only row is ever built. Once live, the intent replays in original order per subject under the existing L5-GUARD-C hold and bounds.

(a) The rule is derived at run time from the loaded domain spec's shared-field set, the same accessor L5-GUARD uses. No PlasticOS name or literal field list appears in code.
(b) PG tests: (1) unproven tenant + a subject CEG has never seen → the whole intent is deferred, nothing is sent, and it replays in order once live; (2) the same for a subject already acknowledged earlier (option 1 defers both).
(c) Unit test: no identity-only row is ever built or sent for an unproven tenant whose row would lose a shared field.
(d) Existing failed_terminal/retry_exhausted intents from this path: none exist in production (#473 is not deployed). State whether any test or staging store needs a note; no migration and no re-drive in this lane.
(e) The deferred count/age bounds, graph_intent_deferred_count and the deferral log lines are unchanged and report these intents.
(f) docs/contracts/data/graph_sync_intents.md (one subsection) and CHANGELOG.md state plainly: between EIE's deploy and CEG's two-writer flags and writer map being set, no new EIE value reaches the graph for a guarded tenant. The owner controls that window (order-A runbook).

Not in scope:
- On a Neo4j Community CEG the old identity-only row would have created a nameless stub :Facility instead of failing, because CEG skips the existence constraint there (handlers.py:3505-3528). Option 1 removes that path. Owner: CEG, for its resume.
- The failure packet EIE receives carries only the exception class name. CEG does build the reason: SyncRowRejectedError lists every defect, and ExecutionError carries detail=str(exc) (CEG engine/handlers.py:110-121, 1972-1986). The shared SDK runtime drops it: Gate_SDK src/constellation_node_sdk/runtime/execution.py:290-295 sends error = message = the class name unless the exception carries a caller-safe `problem` mapping or L9_EXPOSE_INTERNAL_ERRORS is true (config.py:268, default false). No log call on that path records the reason at the node either. Hiding it from the caller is deliberate; the gap is that the node does not log it. This affects EIE, CEG and Gate alike. Owner: Gate_SDK.
- No re-drive tool (H13).

Exclusive paths: app/engines/packet_router.py (projection cut / send decision), app/services/side_effect_coordinator.py and app/services/pg_store.py only where the deferral path needs them, docs/contracts/data/graph_sync_intents.md, the tier-2 contract test, CHANGELOG.md, this spec, and the new tests. C-13 lockstep applies to packet_router.py/handlers.py.

Acceptance: (b) and (c) pass; the existing L5-GUARD and L5-GUARD-C tests pass unedited (any existing test whose expectation changes goes in a before/after table with its rule, M-32TESTS); the PG run is in CI once PG-IN-CI merges, local PG 16 until then; make check green; CI green; audit PASS at the exact head.

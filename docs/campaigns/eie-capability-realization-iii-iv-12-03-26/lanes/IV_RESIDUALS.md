# Campaign IV: residual capability closure (independent of Campaign III)

Campaign IV stays a distinct campaign (OD-10, OD-14 §6). It does not reopen Campaign III, and it does not change the
ingress contract in [../CONTRACTS.md](../CONTRACTS.md). Its scope is the 19 IV rows of the census
([../AUDIT.md](../AUDIT.md) §3) plus the narrow row-27 check. Its acceptance is IV-01 … IV-22.

## IV-G0: ledger reconciliation (operator; before any IV mutation)

These are honest questions. The CTO asks each one with `decide ask` and writes nothing the operator did not say. Nothing
is backdated.

1. **D14 (three meanings).** For each of #532 ("enable all of them … add deepseek pro and flash"), #531 ("remove from EIE
   which should have no domain logic") and #534 ("Realization II deltas admitted at D3"), ask whether the operator gave
   that decision, and when. Each confirmed answer gets its own new ledger id. The PR then cites that id, in a PR-body and
   doc correction made by the PR's owner. `D14` itself stays unused.
2. **D3 implementation admission** (named inside D13). Is Realization II implementation admitted, and for which deltas?
   (`A-1`, `D-1`, `A-5` are **proposed** on `main`.)
3. **C-K2** is **deferred, P3** on `main`, yet #534 implements it. Keep it, or drop it from #534?

If the operator answers "no" to any item, the owning PR's author removes the affected change. Campaign IV does not edit
another lane's PR.

## IV-R1 … IV-R4: rebind and reconcile (CTO, read-only, at Phase 0; OD-14 §5)

| Id | Item | Action |
|---|---|---|
| IV-R1 | #534 is based on the #531 branch and is stale: it lacks `182e35887` and `0dabc13de`, and differs on `simulation_bridge.py` and two tests. | #534's owner **merges** #531's live head into #534 (a merge, never a rebase or force-push), keeps `main`'s `simulation_bridge.py` bytes as #531 now does, then reruns CI. Bottom-up merge order: #531, then #534. |
| IV-R2 | #531, #532 and #534 share `AGENTS.md` (appends at end of file), `TODO.md`, `.pre-commit-config.yaml` (#531 and #532), `tests/compliance/test_module_reachability.py` (#531 and #534; #534 carries #531's removals) and `test_scan72_broad_except.py` (#531 and #532). | Record the `merge-tree` result per pair at the live heads. Append-only regions merge cleanly; anything else is resolved by the later PR's owner against the earlier PR's exact head. |
| IV-R3 | #500 (`CI Gate`, `Test Suite`) and #488 (`CodeQL`) are red. | Not Campaign IV scope. Record them as findings with their owners. They block only their own merge. |
| IV-R4 | The Campaign III write set ([../AUDIT.md](../AUDIT.md) §4) against the IV lanes. | IV lanes avoid `app/services/crm/observed_*`, `odoo_ingress.py`, `app/engines/observed_association_ingest.py` and the registration lines W3 adds. If an IV lane must touch `app/main.py`, `handlers.py` or `orchestration_layer.py`, it stacks on W3's exact head. |

No IV lane waits for all three PRs. A lane is blocked only by a demonstrated shared write path, contract dependency or
merge-dependent obligation recorded in IV-R2 or IV-R4.

## Lanes (prove, do not rebuild; existing active rows need evidence of use, not code)

For every row, record:
- the exact revision;
- the eight-stage trace (intent, implementation, caller, config, contract, persistence, consumer, measurable outcome);
- predecessor reconciliation;
- the consumer, or its explicit absence;
- the disposition (activate, complete, consolidate, relocate, retire, defer or blocked) and its rationale;
- the owner;
- tests and receipts, or the blocker.

For each changed seam: a baseline, a failing discriminating witness, a passing candidate, neighbouring regression
tests, and a combined head review. For a no-code closure: affirmative evidence that the code is sufficient or that no
demand is justified. Unknown is not proof of dead code.

**IV-A: existing intelligence paths** (rows 1, 2, 3, 4, 6, 7).
- Trace single enrichment, convergence, the inference bridge, unlock ranking, graph return and graph sync, from the
  registered handler to the real consumer.
- Compare the handler and orchestrator, `convergence_controller.py`, `packet_router.py` and `side_effect_coordinator.py`.
- Verify:
  - declared-field admission, with no invented facts;
  - no extra provider calls from feedback;
  - stable graph intents;
  - retry of only the unacknowledged leg.
- Measure admitted fields, useful target resolution and acknowledged graph writes, using fixtures.
- Keep Realization I and II behaviour. Route a defect back to its owning seam; never duplicate the fix.

**IV-B: discovery and batch** (rows 8, 11, 12, 13).
- Facts:
  - `crm_field_scanner` is live.
  - There is no `domain_spec_reader`; the reader and publisher is `domain_spec_workflow`.
  - `enrichbatch` is registered and has no graph leg by design (EB-DESIGN).
- Requirements:
  - a named Odoo-first or generic consumer;
  - scoped credentials;
  - bounded pagination;
  - per-item partial failure;
  - stable identity;
  - tenant separation;
  - no automatic publication.
- Do not add a batch graph leg without an admitted consumer contract.
- Preserve Realization I publication and the Campaign III adapter. If adequate, close with no change.

**IV-C: events, persistence and audit** (rows 9, 10, 21).
- `app/services/event_emitter.py` is reachable through `side_effect_coordinator`. It is fire-and-forget (Redis
  `enrich:events:{tenant_id}` or NATS), with no guaranteed delivery.
- `app/services/audit_persistence.py` is staged. It expects a raw `asyncpg.Pool` and startup DDL, unlike the app's
  SQLAlchemy/Alembic.
- Identify the real consumers and delivery obligations before adding any reliability. Compare schema, retention,
  lifecycle, tenant scope and migration ownership.
- Never quietly turn best-effort into a durable promise. Add no second journal or event bus.
- Tests:
  - crash and replay;
  - duplicate delivery;
  - unavailable sink;
  - migration rollback;
  - no lost or cross-tenant audit record.
- Measure emitted, acknowledged and persisted separately.

**IV-D: commercial-intelligence ownership** (rows 22-25).
- `app/score/score_api.py` is mounted, but its five DI providers raise `DependencyNotConfiguredError`.
- `score_engine.py` holds ICP, affinity and signals.
- `lead_router` and `deal_risk` are reachable only through `mcp_server`. `handoff` has no runtime caller.
- Classify each behaviour:
  - generic evidence enrichment (EIE);
  - graph scoring (CEG);
  - CRM domain workflow (Odoo or the consumer);
  - orchestration;
  - duplicate;
  - no consumer.
- Do not migrate whole agents or enable autonomous sales actions. A relocation is a handoff to the owner, not
  permission to edit another repository.
- Require:
  - paired consumer fixtures;
  - explainable scores;
  - approved relevance;
  - tenant separation;
  - no CRM mutation;
  - no PlasticOS hard-coding.

**IV-E: legacy retirement** (rows 26 and 28, plus row 27 narrowly).
- `app/engines/graph_sync_client.py` is staged. It is imported by `app/services/gate_client.py` and
  `tools/verify_contracts.py`.
- Compare it against `packet_router.py` and `side_effect_coordinator.py`. Inventory indirect imports, operator scripts,
  packaging, public contracts and tests before removing anything; AGENTS.md C-13 lists it.
- Legacy transport enforcement: resolve against the current Gate/SDK contract, keeping auth, retry and idempotency
  behaviour.
- Automatic schema promotion (`schema_promotion_worker.py`, exported, no startup): only verify that it cannot publish an
  effective spec or bypass operator approval.
- Negative witnesses:
  - unauthorized routes;
  - stale or rejected publication;
  - duplicate graph writes;
  - replay after a crash;
  - an old supported consumer.
- Delete nothing solely because static imports look absent.

## Holds

- **Deferred** (OD-10, OP): n-ary inference and hierarchical synthesis. No activation, tests, refactor or integration.
  Hierarchical synthesis resumes only with the IB-Odoo_19 PlasticOS Semantic Kernel campaign and explicit
  authorization. An open PR that happens to touch a dormant module does not expand either scope.
- **HOLD** (carried recommendations, not operator decisions):
  - CRM writeback resumes only with a trusted connector, an approval, a journal and an owner.
  - MCP serving resumes only with a real consumer and a Gate boundary.
  - The simulation bridge stays offline as a test and demo artifact.

## Agents and publication

One builder and one independent auditor per lane. They follow the same mode, reporting and publication rules as
[../EXECUTION.md](../EXECUTION.md) §4. Every IV mutation needs its own G2-EIE answer naming the lane and its write
paths.

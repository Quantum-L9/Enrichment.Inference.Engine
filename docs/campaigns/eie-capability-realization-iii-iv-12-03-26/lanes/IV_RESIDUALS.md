# Campaign IV: residual capability closure (independent of Campaign III)

Campaign IV stays a distinct campaign (OD-10, OD-14 §6). It does not reopen Campaign III, and it does not change the
ingress contract in [../CONTRACTS.md](../CONTRACTS.md). Its scope is the 19 IV rows of the census
([../AUDIT.md](../AUDIT.md) §3) plus the narrow row-27 check. Its acceptance is IV-01 … IV-22.

## IV-G0: ledger reconciliation (operator; before any IV mutation)

These are honest questions. The CTO asks each one with `decide ask` and writes nothing the operator did not say. Nothing
is backdated.

1. **D14 (three meanings; two now on `main`).** For each of #532 ("enable all of them … add deepseek pro and flash"),
   #531 ("remove from EIE which should have no domain logic") and #534 ("Realization II deltas admitted at D3"), all
   merged, ask whether the operator gave that decision, and when. Each confirmed answer gets its own new ledger id
   (from `D15`). The owning lane's doc on `main` then cites that id, in a correction made by that lane's owner. `D14`
   itself stays unused.
2. **D3 implementation admission** (named inside D13). Is Realization II implementation admitted, and for which deltas?
   (`A-1`, `D-1`, `A-5` are **proposed** on `main`.)
3. **C-K2** is **deferred, P3** on `main`, yet merged #534 implemented it. **Answered: RATIFIED (OD-22 (C-K2
   ratification)).** The EIE ledger entry, if any, is a new `D`-id assigned by the ledger owner; nothing is backdated.
4. **Row 35 simulation bridge.** The pack carried a HOLD recommendation (OPERATOR_DECISIONS §E, never an OP decision).
   Merged #537 (`db2cf4bb`) retired the module on `main`. **Answered: RATIFIED (OD-23).** Row 35 is "Retired (#537,
   ratified OD-23)"; that completed work is not reopened.

If the operator answers "no" to any item, the owning lane's author removes or reverts the affected change in a new PR.
Campaign IV does not edit another lane's work.

## IV-R1 … IV-R4: rebind and reconcile (CTO, read-only, at Phase 0; OD-14 §5)

| Id | Item | Action |
|---|---|---|
| IV-R1 | ~~#534 stale against #531.~~ **Superseded:** #531 (`7a172102`) and #534 (`39da58ab`) are merged, and #534's final head (`32748311`) no longer touched `simulation_bridge.py`. #537 then retired the module (`db2cf4bb`). | None. |
| IV-R2 | The shared files of #531, #532, #534 and #537 (`AGENTS.md`, `TODO.md`, `.pre-commit-config.yaml`, `test_module_reachability.py`, `test_scan72_broad_except.py`, `.github/workflows/audit-pr-review.yml`) are now **sequential on `main`**, not concurrent. The earlier adjacency of #537's `audit-pr-review.yml` edit (line 92) with rows 23-25 is resolved by that order. | None, beyond G1 re-reading the files at `db2cf4bb`. |
| IV-R3 | #500 is merged (`d89f2836`). #488 (`CodeQL`) is red; #502 is open. | Not Campaign IV scope. Record #488 as a finding with its owner. It blocks only its own merge. |
| IV-R4 | The Campaign III write set ([../AUDIT.md](../AUDIT.md) §4) against the IV lanes. | IV lanes avoid `app/services/crm/observed_*`, `odoo_ingress.py`, `app/engines/observed_association_ingest.py` and the registration lines W3 adds. If an IV lane must touch `app/main.py`, `handlers.py` or `orchestration_layer.py`, it stacks on W3's exact head. |
| IV-1 | Re-proof of rows 2, 6, 7 and 10 at a post-Campaign-II head. | **Complete.** Deterministic rail run `20261204T001317Z-ed25519` at EIE `6911eabc`, Gate `142dec4`, CEG `e1504b9c`: P05, P07, P14, P18, P22, P23, P27, P30 PASS with Neo4j graph readback (ACCEPTANCE IV-21). #537 only removed the unrouted simulation demo, so the converge paths are unchanged by it (I; not re-run). Rows 5, 14, 15 stay valid on their own receipts. |

No IV lane waits for all three PRs. A lane is blocked only by a demonstrated shared write path, contract dependency or
merge-dependent obligation recorded in IV-R2 or IV-R4.

## Lanes (prove, do not rebuild; existing active rows need evidence of use, not code)

### Residual units ready to dispatch (each needs its own G2-EIE answer naming the lane and paths)

| Unit | Rows | First step | Paths (read-only until G2) |
|---|---|---|---|
| IV-A | 1, 3, 4 | Eight-stage trace; no code unless a defect is found | handler and orchestrator, `convergence_controller.py`, inference bridge |
| IV-B | 8, 11, 12, 13 | Trace; close with no change if adequate | `crm_field_scanner.py`, `domain_spec_workflow.py`, `discover.py` |
| IV-C | 9, 21 | Name the consumers and delivery obligations first | `event_emitter.py`, `side_effect_coordinator.py`, `audit_persistence.py` |
| IV-D | 22-25 | Ownership classification; no migration | `app/score/*`, `app/agents/lead_router.py`, `deal_risk.py`, `handoff.py` |
| IV-E | 26, 28, narrow 27 | Import and contract inventory before any retirement | `graph_sync_client.py`, `tools/verify_contracts.py`, `schema_promotion_worker.py` |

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

**IV-A: existing intelligence paths** (rows 1, 2, 3, 4, 6, 7). Rows 2, 6, 7 are proven (IV-1); the remaining work is
rows 1, 3 and 4. Finding for Campaign II's owner, not fixed here: `lanes/P1_MULTI_PROVIDER.md:70` ("default settings
keep pre-P1 behaviour exactly") is untrue after #532, where settlement is `max(flat, tracker)` (AUDIT F-24).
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
  - `crm_field_scanner` is live only on the local/dev/test direct-access paths (`app/api/v1/converge.py`, `discover.py`).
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

**IV-C: events, persistence and audit** (rows 9, 10, 21). Row 10 is proven (IV-1); the remaining work is rows 9 and 21.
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
- `lead_router`, `deal_risk` and `handoff` (`app/agents/*.py`) are imported only by tests. `mcp_server.py` does **not**
  import them: it defines MCP tools with the names `lead_router` and `deal_risk` that route to `enrich`
  (`app/agents/mcp_server.py:64-79`, :275-276), and `mcp_server` itself is not served.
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
- `app/engines/graph_sync_client.py` is staged. Nothing imports it at runtime: it is named only in comments
  (`app/services/gate_client.py:122`, `app/engines/orchestration_layer.py:99`), in tests, and in
  `tools/verify_contracts.py:162`'s path list, which only checks that the file exists.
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

## Read-only closures (2026-12-04, at `db2cf4bb`)

Ten census rows were closed read-only under OD-27 ("Continue the remaining read-only Campaign IV closures").
The evidence for each row is in [`IV_CLOSURES.md`](IV_CLOSURES.md). No code changed and no test ran (NOT RUN).
Every witness is a test or receipt that exists at `db2cf4bb`.

| Row (census #) | Disposition | Operator decision |
|---|---|---|
| Single enrichment (1) | Implemented but acceptance incomplete | No. There is no Gate-rail receipt for `enrich` / `enrich-and-sync` after #532, which is a proof gap |
| Inference rule engine (3) | Implemented and operationally proven | No |
| CRM scanner (8) | Implemented but acceptance incomplete | Only if a production consumer is wanted |
| Domain spec reader/publication (11) | Implemented and operationally proven | No |
| **Batch enrichment (12)** | Implemented but acceptance incomplete | **Yes**: a graph leg needs an admitted consumer contract |
| Schema discovery (13) | Implemented but acceptance incomplete (response-only) | No for closure |
| **Automatic schema promotion (27, narrow)** | Redundant and eligible for retirement (HOLD; G08 witness holds) | **Yes**: retire it or keep the HOLD |
| **Local scoring/decay (22)** | Dormant but reusable | **Yes**: scoring ownership, EIE vs CEG (IV-D) |
| **Legacy transport enforcement (28)** | Redundant and eligible for retirement | **Yes**: retirement, after the IV-E inventory |
| **Event emission (9)** | Inventory only | **Yes**: whether any delivery obligation exists (IV-C) |

The five rows in bold need an operator decision. Nothing is mutated until one is recorded.

These closures produced findings that are routed and not fixed:
- `enrich` / `enrich-and-sync` have no live or rail receipt after #532.
- A keyless Perplexity primary is still called (`enrichment_orchestrator.py:530-537`, a Campaign II residual).
- Batch partial failure (IV-10) is untested. Read from the code, not confirmed by test: an idempotency-store error at `enrichment_orchestrator.py:141` sits outside the try block and could fail a whole batch.
- `event_emitted=True` is set on schedule, not on delivery (`side_effect_coordinator.py:1286`, IV-13).
- `enrichbatch` and `discover` are allowed at runtime but are not advertised to Gate (`app/main.py:228-234` vs `:370-382`).

## Holds

- **Deferred** (OD-10, OP): n-ary inference and hierarchical synthesis. No activation, tests, refactor or integration.
  Hierarchical synthesis resumes only with the IB-Odoo_19 PlasticOS Semantic Kernel campaign and explicit
  authorization. An open PR that happens to touch a dormant module does not expand either scope.
- **HOLD** (carried recommendations, not operator decisions):
  - CRM writeback resumes only with a trusted connector, an approval, a journal and an owner.
  - MCP serving resumes only with a real consumer and a Gate boundary.
  - ~~The simulation bridge stays offline as a test and demo artifact.~~ Retired (#537, ratified OD-23).

## Agents and publication

One builder and one independent auditor per lane. They follow the same mode, reporting and publication rules as
[../EXECUTION.md](../EXECUTION.md) §4. Every IV mutation needs its own G2-EIE answer naming the lane and its write
paths.

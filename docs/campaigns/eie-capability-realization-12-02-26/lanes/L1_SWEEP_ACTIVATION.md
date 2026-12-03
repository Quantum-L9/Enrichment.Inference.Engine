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

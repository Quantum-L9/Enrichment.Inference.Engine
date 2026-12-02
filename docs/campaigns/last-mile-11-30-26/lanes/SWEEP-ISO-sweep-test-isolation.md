# Lane SWEEP-ISO — order-dependent stale-poll test failure

- Campaign: LAST-MILE-MATCHING-2026-11-30
- Status: dispatched off `main` `c0ac783`
- C-13: touches no C-13 file (`app/engines/sweep_handlers.py` is not in the
  C-13 set). Its contract is `docs/contracts/enrichment-sweep.md`. The action
  surface is unchanged, and §3 gains the poll-ownership statement as the
  required lockstep.
- Merge method: squash, off `main`, not stacked

## Objective

`tests/unit/test_sweep_interrupted.py::test_production_wiring_starts_the_poll_and_an_injected_store_does_not`
passes alone but fails when it runs after the startup-wiring tests in the same
process. Fix it at its true cause. Do not skip, xfail, reorder or weaken it.

## Reproduction (unmodified `main` `c0ac783`)

```bash
.venv/bin/python -m pytest -q -p no:randomly \
  tests/unit/test_orchestration_layer.py \
  tests/unit/test_sweep_interrupted.py::test_production_wiring_starts_the_poll_and_an_injected_store_does_not
```

```
E  AssertionError: assert <Task cancelled name='enrichment-sweep:stale'
   coro=<_stale_loop() done, ...>> is None
tests/unit/test_sweep_interrupted.py:205: AssertionError
1 failed, 11 passed
```

Alone it passes (`1 passed`). Of the startup-wiring files, only
`tests/unit/test_orchestration_layer.py` triggers it: its
`test_startup_wires_domain_reader_into_converge` runs
`EnrichmentLifecycle().startup()`, which reaches `orchestration_layer.register`
→ `init_sweep(reader=...)` → `start_stale_sweep_poll()`. That test's event loop
closes and cancels the poll, and `_stale_poll` still holds the cancelled task.

## Classification: product defect

`init_sweep` documents that the production wiring (no store) starts the stale
poll and that "an injected store is a caller's own", so it gets no poll. But
`init_sweep(store=<injected>)` never clears a poll that an earlier production
wiring started. While that poll still runs, it now calls
`close_stale_sweeps` against the caller's injected store. The order-dependent
failure is the done-task form of the same defect. The live-task form is
reproduced by the new regression test
`test_rewiring_to_an_injected_store_ends_a_running_production_poll`, which on
`main` fails with `assert <Task pending name='enrichment-sweep:stale' ...> is None`.

Not a test defect: the failing test asserts the documented contract as written.
Not a race: the result depends on test order, not on timing.

Related gap, outside this lane: `EnrichmentLifecycle.shutdown` (`app/main.py`,
C-13) never calls `stop_stale_sweep_poll()`, so the poll started at startup
outlives the lifespan. Raised to the CTO as a question, not fixed here.

## Fix

`init_sweep(store=<injected>)` detaches the poll (`_detach_stale_sweep_poll`):
it sets `_stale_poll` to `None` and cancels the task if it is still running on
a live loop. A finished task, or a task on a closed loop, is just forgotten. A
cancelled poll is kept in `_detached_polls` until it is done, and
`stop_stale_sweep_poll` awaits it, so shutdown never returns while it is still
unwinding an in-flight close (review finding on #481).

## Contract lockstep

The Contract-Bound Change Gate and Review Signal require a contract change
with any `app/engines/` change. Approved by the CTO (CTO ANSWER, 2026-12-02):
`docs/contracts/enrichment-sweep.md` §3 states that only the production wiring
runs the closing poll and that wiring an injected store ends a running one.
`tests/contracts/tier2/test_enrichment_sweep_interrupted_contract.py` pins
that statement and its behavior, and `CHANGELOG.md` records the fix under
*Fixed*.

## Exclusive paths

- `app/engines/sweep_handlers.py`
- `tests/unit/test_sweep_interrupted.py`
- `docs/contracts/enrichment-sweep.md` (added by CTO ANSWER, 2026-12-02)
- `tests/contracts/tier2/test_enrichment_sweep_interrupted_contract.py`
  (contract test of that lockstep)
- `CHANGELOG.md` (one *Fixed* entry)
- this file

## Acceptance

- The reproduction command passes.
- The target test passes alone.
- `tests/unit/test_sweep_interrupted.py` and the startup-wiring and sweep test
  files pass together.
- The new regression test fails on `main` and passes with the fix.
- `ruff check`, `ruff format --check` and strict `mypy` are clean on the
  touched files.

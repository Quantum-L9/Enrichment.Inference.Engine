# N3 Reachability baseline: drop corrective_retrieval

Campaign: `eie-capability-realization` · Lane: N3 · unblocks the deep tier.

## Spec

- `app.engines.convergence.corrective_retrieval` is no longer in `UNREACHABLE_BASELINE`.
- `tests/compliance/test_module_reachability.py` passes in full.
- No other baseline entry changes. In particular `app.engines.convergence.hierarchical_synthesis` stays, because it is deferred (operator decision D8).

## Evidence

**Failure.** Deep dispatch run `47058813802` ran on `main` `05356fe` at 2026-12-03 07:32Z. Job `Integration Tests`, step `Run the full catalog once`: 1 failed, 5884 passed.

```
FAILED tests/compliance/test_module_reachability.py::test_baseline_is_shrink_only
These modules are now imported and must be removed from UNREACHABLE_BASELINE:
['app.engines.convergence.corrective_retrieval']
```

**Cause.** Lane L2 (#506) wired `corrective_retrieval` into the runtime, which was the intended outcome. `UNREACHABLE_BASELINE` is shrink-only, so a module that becomes reachable must leave it. Because that step failed, the deep tier skipped the integration tests, both seam passes and the converge e2e.

**Why #506 did not catch it.** `tests/compliance` does not run on pull requests. The PR selection, `make test-fast` (`repo-test-fast` in `Repo.mk`), runs only:

- `tests/unit`, `tests/contracts` and `tests/ci`;
- `tests/services/test_gate_registration.py`, `tests/architecture/test_no_bespoke_gate_transport.py` and `tests/test_pr21_packet_router.py`.

`tests/compliance` runs only in the deep tier's full catalog: `.github/workflows/ci.yml`, job `Integration Tests`, step `Run the full catalog once`, which runs `pytest tests/`. A reachability regression therefore first surfaces after merge. Moving `tests/compliance` into the PR selection is out of N3's scope.

**Fix.** One line removed from `UNREACHABLE_BASELINE` in `tests/compliance/test_module_reachability.py`. Nothing else in that file changed.

**Local runs on this branch (base `05356fe`):**

| Check | Before the fix | After the fix |
|---|---|---|
| `pytest tests/compliance/test_module_reachability.py` | 1 failed (`test_baseline_is_shrink_only`), 4 passed | 5 passed |
| `make check` | — | PASS: ruff, ruff format, the T20 print ban and strict mypy |

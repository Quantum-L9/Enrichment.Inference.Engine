# Lane N1-CI-PROOF — the cross-engine pair tests in CI (G4)

- Implements: GAP-RANK (G4), HELD-ITEMS (H11) ([`../DECISIONS.md`](../DECISIONS.md))
- Status: specced; GO after PG-IN-CI (#483) merges
- Merge method: squash, off `main`, not stacked

## Objective

A CI job checks out CEG read-only at a pinned sha and runs
`tests/integration/test_cross_engine_native_release.py` with `CEG_REPO` and
`CEG_PYTHON` set. The job never reports a skip as a pass.

## Scope

- One CI job: CEG checked out read-only at a pinned sha (the pin follows
  M-CEG-SHA: recorded in the pin files, not in this pack), CEG's Python
  environment prepared, then the N-1 pair tests run.
- A missing `CEG_REPO`, `CEG_PYTHON` or checkout fails the job; it never
  skips.

## Boundary

This proves compatibility only. It is independent of the reviewed approval
receipt (CEG-REVIEWED-RECEIPT, H11, owner-carried): a green job is not a
release-ready pair record.

## Exclusive paths

- `.github/workflows/ci.yml` (one job), or a new workflow file called from it
- the CEG pin file the job reads

## Dependencies

- After PG-IN-CI (#483) merges (shared `ci.yml`).

## Acceptance

- The job runs the N-1 tests against the pinned CEG and fails on any failure
  or skip.
- CI green on `main` once #455 is merged (M-N1-RED: they fail on `main` until
  then).
- Independent audit PASS at the final head.

# Lane PG-IN-CI — every PostgreSQL integration test runs in CI

- Implements: decision PG-IN-CI (master GO); CTO ANSWER 2026-12-02: option A,
  the new job listed in `ci-gate` needs
- Status: built 2026-12-02 (PR #483)
- C-13: touches no C-13 file
- Merge method: squash, off `main`, not stacked. Merges before #455 (L5-C);
  #455 merges only after this lane and after #473's PG tests are green in CI
  on `main`. SCAN-WF also edits `ci.yml` and goes after this lane

## Defect it closes

No workflow set `EIE_TEST_DATABASE_URL`. Every `tests/integration/*_pg.py`
module skipped wherever the integration flag was off, which reads as a pass.
In the deep `integration` job, which sets `EIE_REQUIRE_INTEGRATION=1`, the
same modules failed instead of running.

## Design

1. New job `pg-integration` ("PostgreSQL Integration Tests") in
   `.github/workflows/ci.yml`. It runs on every event (no event exclusion, as
   the `ci-gate` contract requires) and has a `postgres:16-alpine` service
   (the image `docker-compose.prod.yml` runs). It runs
   `tests/integration/*_pg.py` with `EIE_REQUIRE_INTEGRATION=1` and
   `EIE_TEST_DATABASE_URL`, so a missing database or any skip fails the job.
   The glob picks up a new PG module (L5-GUARD #473's) with no workflow edit.
2. `ci-gate` needs `pg-integration`: "CI Gate" now also waits on it, which
   changes what blocks a merge. Required check names are unchanged.
3. The deep `integration` job gets the same service and URL, so its PG
   modules run there too.
4. Access: one disposable service container per job. The install step uses
   the existing `SDK_TOKEN` exactly as the Test Suite job does. No new secret
   and no new permission (`contents: read`).
5. Option B (a step in Test Suite) was rejected because it couples the PG run
   to the Test Suite runtime. Option C (opening `integration` to pull
   requests) was rejected because it reverses M-NIGHTLY.

## Exclusive write paths

- `.github/workflows/ci.yml`: the `pg-integration` job, the `integration`
  job's service and env, and the `ci-gate` needs list
- `tests/unit/test_integration_requirement_guard.py`: its CI-shape
  assertions (CTO ANSWER 2026-12-02: approved; rule 95 test defect after the
  intended contract change)
- this file

## Acceptance criteria

- In CI on the PR head, `pg-integration` runs every PG module and passes;
  the job log shows the count and 0 skipped.
- `ci-gate` lists `pg-integration`; required check names are unchanged.
- A PG test that fails on `main` once it runs is a finding, classified under
  rule 95: test-infrastructure fixes land here, product defects are a
  CTO-QUESTION.

## Dependencies

None. #473 (L5-GUARD) adds PG tests that this job then runs.

## Result (CI on PR #483)

- Supersedes the PR body's first Problem paragraph, written before the CTO
  answer: the PR-side job is no longer pending; it is `pg-integration`
  (option A, in `ci-gate` needs).
- `pg-integration` at `549feca`: collected 59, 59 passed, 0 skipped
  (`EIE_REQUIRE_INTEGRATION=1`); job wall time 38 s (03:15:21Z to
  03:15:59Z), pytest 17.0 s. At `7726ba6`: 59 passed, 0 skipped, 41 s.
- `ci-gate` now also waits on `pg-integration`; this changes what blocks a
  merge. Required check names are unchanged.

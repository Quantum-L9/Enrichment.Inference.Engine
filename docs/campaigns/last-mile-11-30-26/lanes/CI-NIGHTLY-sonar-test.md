# Lane CI-NIGHTLY — deep nightly red on one stale CI test

- Implements: M-NIGHTLY ([`../DECISIONS.md`](../DECISIONS.md))
- Status: approved (M-NIGHTLY); dispatchable off `main` `0ea87aa`
- C-13: touches no C-13 file
- Merge method: squash, off `main`, not stacked

## Defect

The deep nightly is the Core scheduler's `workflow_dispatch` of `ci.yml` with
`mode=apply` (~07:2xZ). Its job *Integration Tests (Redis + Neo4j Enterprise +
Gate/CEG peers)*, step 11 *Run the full catalog once*, has failed on every run
we checked (runs `45957938556`, `46120661050`, `46237472525`, `46373652702`,
`46599276802`, 2026-11-27 to 2026-12-01) with exactly one failure:

`tests/ci/test_sonar_analysis_truthfulness.py::test_coverage_comes_from_the_single_test_run_and_is_required`

The test asserts that the Test Suite job runs the step
`make test PR_FAST_COVERAGE_XML=coverage.xml`. #403 (`77a6b51`, 2026-11-22)
changed that step on purpose to `make test-fast PR_FAST_COVERAGE_XML=coverage.xml`
(`.github/workflows/ci.yml`, *Run PR-fast tests*) and did not update the test.
`tests/ci/` is not in the pull-request selection (`Repo.mk` `repo-test-fast`),
so no pull request runs it. Only the full catalog does, and only at night.

Classification: test defect. The contract the test protects still holds: one
test run in the Test Suite job writes `coverage.xml`, it is uploaded with
`if-no-files-found: error`, and Sonar downloads it. Only the step literal the
test pins is stale.

The scheduled run (`schedule: '23 2 * * *'`) is green but runs no deep plan.
On `schedule` the `deep-admit` job gets no `mode` input, prints
`workflow_dispatch without mode is manual CI; no deep plan`, and sets
`run_heavy=false`. So the integration job is skipped, and the comment at
`ci.yml:10` ("Nightly full suite (deep plan) on the default branch") is false.

## Scope

1. In `test_coverage_comes_from_the_single_test_run_and_is_required`, pin the
   step `ci.yml` really runs, `make test-fast PR_FAST_COVERAGE_XML=coverage.xml`,
   in both places (the membership check and the ordering check). Keep every
   other assertion as it is: exactly one `make test*` step, the upload
   artifact's name, path and `if-no-files-found: error`, upload after the run,
   and the Sonar download and its input. Update the docstring so it names
   `make test-fast`.
2. Correct the comment at `ci.yml:10-11` to say what happens: the schedule runs
   the pull-request selection on `main`, and the full catalog runs only on a
   deep `workflow_dispatch` with `mode=apply` from the Core scheduler. Comment
   only; no job, trigger or condition changes. The 02:23Z schedule stays.
3. Add `tests/ci/` to the pull-request selection (`Repo.mk` `repo-test-fast`),
   as a literal path like the others, so a CI-contract test runs on every pull
   request (M-NIGHTLY-2).

## Exclusive write paths

- `tests/ci/test_sonar_analysis_truthfulness.py` (that one test function)
- `.github/workflows/ci.yml` (lines 10-11, comment only)
- `Repo.mk` (`repo-test-fast` selection: add `tests/ci/`)
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- Failing test first: on `main`,
  `pytest tests/ci/test_sonar_analysis_truthfulness.py` fails with the same
  assertion the nightly logs show; on the branch, the file passes.
- `pytest tests/ci/` passes in full, and `make test-fast` passes with it
  included (the PR records the count and wall time).
- No assertion removed or loosened. The diff in the test is the literal and
  the docstring only.
- `make check` green; CI green.
- The next deep `mode=apply` run after the merge is green. That is the
  operator's or Core scheduler's dispatch, never the lane's.

## Approved widening

The master approved adding `tests/ci/` to the pull-request selection
(M-NIGHTLY-2). Without it, #403 broke this test and it stayed broken for five
nights unseen.

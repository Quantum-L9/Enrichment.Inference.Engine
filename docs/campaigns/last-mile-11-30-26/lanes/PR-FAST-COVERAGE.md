# Lane PR-FAST-COVERAGE

The master ruled this lane YES on 2026-12-02 at 14:40Z. Repo: Quantum-L9/Enrichment.Inference.Engine. Branch: ci/pr-fast-coverage, cut from current origin/main (9ff115e3 or later). One PR, squash merge, not stacked.

## SPEC

Spec file: docs/campaigns/last-mile-11-30-26/lanes/PR-FAST-COVERAGE.md. Create it in your PR from this section, word for word (SPEC-IN-PR).

Problem: repo-test-fast (Repo.mk:128-145) is the only PR job that runs pytest without services. It runs tests/unit, tests/contracts, tests/ci and three named files. At main 9ff115e3, no pull_request job runs any of the following:
- tests/services/ (10 of 11 files, about 78 tests)
- tests/compliance/ (53)
- tests/engines/ (29)
- tests/eval/ (10)
- tests/architecture/ (10 of 11)
- most of the 40 top-level tests/test_*.py files

tests/integration and tests/e2e are excluded on purpose. The nightly and the deep run are the only places the listed tests run, so a PR can break them without anyone seeing it.

Terms (master ruling):
1. CLASSIFY BY RUNNING, NOT READING. Run every collected test file that no pull_request job runs, with no Neo4j, Redis, Postgres or peers available. A file that passes is PR-safe; one that needs a service is service-bound. Record the command and the result for each file.
2. Add the PR-safe files to repo-test-fast as literal paths. No globs that could hide a later addition. Keep the Repo.mk comment style.
3. Record the service-bound files in one checked-in list. Each entry gives the file, the owner job that runs it (pg-integration, the deep integration job, or nightly), and the reason, naming the service it needs.
4. GUARD. Write a test modelled on Cursor-Governance G30 (tests/ops/scripts/test_pr_ci_test_coverage.py in that repo; read-only reference). Put it in tests/ci/ so PR-fast runs it. It FAILS when a collected test file runs in no pull_request job and is not on the service-bound list. It also FAILS when a list entry names a file that no longer exists or that a pull_request job now runs. The list only shrinks.
5. COST. Report PR-fast wall time and runner-seconds before and after: measured locally the same way both times, and from CI on the PR. The owner's CI target is -40% per PR. If the lane adds more than about 60 s of wall time, STOP before pushing and send me the number. The master decides what moves to pg-integration.
6. A test that FAILS on its first run without services, for a reason other than a missing service, is a FINDING. Bring each one to me as a CTO-QUESTION with its cause. Never xfail, skip, deselect or exclude a test to get green. Never list a failing test as service-bound unless a service really is the reason.

Acceptance:
- Every test file outside PR-fast is either added to repo-test-fast, or on the service-bound list with an owner and a reason. No third state.
- The guard test is in tests/ci/. It fails on a synthetic uncovered file and on a stale list entry, and passes on the PR head.
- The PR body has the before/after cost numbers, and each first-run failure with the ruling it got.
- CI is green on the PR head.
- Independent audit PASS at that exact head.

## Amendment (2026-12-02, owner instruction relayed by the master at 14:44Z)

ADDED TERM 7: REMOVE THE DUPLICATE PR TEST RUN.
Today ci.yml's "Test Suite" job runs PR-fast a second time, only to feed SonarCloud's new-code coverage. Core's "Analyze (central Core)" already runs test-fast on the same head. Every test you add to repo-test-fast would therefore run twice per PR. The lane removes the duplicate:
a) Opt in to Core's coverage artifact. That is the l9-ci-core lane CORE-COVERAGE-ARTIFACT, a verify-step opt-in that produces coverage.xml with a bound log line. Consumers fetch it through a pinned Core action, and it stays inert until a consumer opts in.
b) EIE's Sonar job (ci.yml `sonar` at about line 284, which calls sonarcloud.yml) consumes that artifact for the EXACT head sha.
c) Fail closed. If the artifact is missing or its digest mismatches, the Sonar scan does not pass. Never run a scan without coverage.
d) On PRs into main, Test Suite goes back to running only the pinned native-CEG test. Stacked bases keep core-parity.
e) The required check name `Test Suite` stays.
f) The SonarCloud PR gate (new_coverage ≥ 80) stays. Your proof must show it judging a PR.
g) ORDER: if Core's PR has not merged when your test additions are ready, publish the additions first. Then add the consumer switch as a SECOND commit on the SAME PR once Core lands. It is one PR either way. Do not contact the ci-core CTO or builder-C; ask me for the Core PR's status and its pinned ref.
h) COST REPORT now covers three states: before, after the additions, and after the duplicate is removed. For each state give PR-fast wall seconds, runner-seconds and tests executed per PR. The ready line carries a "PR-time gates before/after" table. The 60 s STOP still applies to the additions-only state.

## Classification (builder, 2026-12-02)

Run at origin/main `9ff115e35805fa441ad8ffdcf4991d65c9963f2d`, before any change.
Universe: every tracked `tests/**/test_*.py` (pytest.ini `python_files`), 325
files. Covered by a pull_request job: 248 (repo-test-fast and
`tests/integration/*_pg.py` in pg-integration). The other 77 were each run
alone:

```text
python -m pytest <file> -p no:xdist --timeout=120 --tb=line -q --junitxml=<per-file>
env: TESTING=true PYTHONPATH=. ; no NEO4J*/REDIS*/EIE_TEST_*/L9_SEAM_*/CEG_*/
     POSTGRES*/DATABASE_URL/EIE_REQUIRE_INTEGRATION ; DOCKER_HOST=unix:///nonexistent-docker.sock
     (so testcontainers cannot start a service) ; no -x, no --maxfail
```

- **PR-safe, 69 files, 1,299 tests, all passed** (every file below passed
  alone; 0 failed, 0 errored, 0 skipped): the 9 tests/compliance files, the 2
  tests/engines/convergence files, tests/eval/test_quality_harness.py, the 10
  other tests/services files, 39 top-level tests/test_*.py files, 7
  tests/integration files (test_consensus_enrichment, test_converge_api,
  test_convergence_e2e, test_gap_fixes, test_native_domain_publication,
  test_native_version_policy, test_schema_proposal_node_ownership) and
  tests/e2e/gate_loop/test_rail_harness.py. Each is a literal path in
  repo-test-fast.
- **Service-bound, 8 files at classification** (7 after the ruling below), listed with owner step, service and the reported
  skip or error in `tests/ci/pr_service_bound_tests.json`: 6 tests/integration
  files (Redis; the CEG native/live checkout; the Constellation.Gate seam
  harness) and 2 tests/e2e files (the converge rail's Docker stack and its
  `EIE_E2E_ENV_FILE`). Their owner is ci.yml's deep `integration` job.
- **One named exception (GATE-LOOP-OWNER, option 2, master ruling 15:51Z):**
  tests/e2e/gate_loop/test_gate_loop.py is collected only with
  `EIE_E2E_GATE_LOOP=1` (tests/e2e/gate_loop/conftest.py), which no CI job
  sets, and needs the gate_loop rail (Gate docker rail +
  compose.gate_loop.yml, CEG, Neo4j) that the converge rail cannot host. It is
  recorded as `opt-in, no owner yet`, removal trigger `Core targeted runner
  adopted in EIE`, in the list's `exceptions`; the guard accepts exactly that
  one entry and fails on any other, and its owner check now requires an owner
  step to set every conftest collection gate of the file it claims to run.
- **First-run failures for a reason other than a service: none.**
- tests/architecture holds one tracked file, test_no_bespoke_gate_transport.py,
  already in PR-fast; the brief's "10 of 11" did not match the tree.

## Cost (local, same machine and interpreter both times)

`make test-fast PR_FAST_COVERAGE_XML=<file>` (the Test Suite invocation), no
services, Docker unreachable:

| State | Wall s | CPU s (user+sys) | Tests per PR |
|---|---|---|---|
| Before (main 9ff115e3) | 223.9 | 179.8 | 4,694 (4,691 passed, 3 skipped) |
| After the additions | 266.1 (+42.2) | 228.8 (+49.0) | 5,993 (5,990 passed, 3 skipped) |

The additions-only state is within the 60 s STOP. CI figures are recorded on
the PR; the third state (duplicate removed) follows the Term 7 commit.

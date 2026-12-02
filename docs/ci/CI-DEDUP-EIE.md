# CI-DEDUP-EIE — one run of each check per pull-request head

Campaign `ci-core-analyze-01`, lane CI-DEDUP-EIE. Owner directive (2026-12-02):
"No duplicate tests."

## Rule

On a `pull_request` or `merge_group` event, a test or analysis runs in exactly
one job. Core's required `Analyze (central Core)` workflow owns everything it
already runs; this repository's workflows keep only what Core does not run, and
each of those keeps one pull-request job. One stated exception: ci.yml `Test
Suite` still runs `make test-fast` beside Core, because its coverage feeds the
SonarCloud new-code gate (see "Test Suite and SonarCloud on pull requests").

Core's owner surface (Quantum-L9/l9-ci-core `main` @ `c1f964d9`,
`.github/workflows/org-ci.yml`):

| Core check | Where | Triggers |
|---|---|---|
| `make setup` → `make validate` → `make check` → `make test-fast` | `Analyze (central Core)` (L1744–1748), via `run-repository-verification`; EIE PR #480 job 143173053730, log lines 396, 538, 6387, 6403 | `pull_request` (opened, synchronize, reopened, edited) + `merge_group` (L62–65) |
| gitleaks over the PR range, defaults + Core rules + this repo's `[allowlist]` | job `gitleaks` (L160–) | same |
| CodeQL, python + actions, `security-extended`, build-mode none, fails a new high result | job `codeql` (L1116–1135) | same |
| pip-audit | job `pip-audit` (L505–) | same |

`make validate` (Repo.mk `repo-validate`) runs: `tools/verify_contracts.py`, the
payload contract compiler, `scripts/validate_sdk_pin.py --verify-tag`,
`tools/audit_engine.py --strict`, `tools/validate_kb_rules.py`, the C-21 guard
(`local_pr_pipeline/check_compliance_terminology.py`),
`scripts/verify_node_constitution.py`, `l9_contract_control.py
verify-constitution` and `verify-attestation`, and the workflow YAML parse.
`make setup` installs with `uv sync --locked`, which fails when `uv.lock`
disagrees with `pyproject.toml`. `make check` is ruff check, the T20 print ban,
ruff format --check and the strict `make type-check` mypy.

## Pull requests into another base

Core is attached by organization ruleset 21895545, whose `ref_name` condition
includes `~DEFAULT_BRANCH` only. A pull request into another base (a stacked
pull request: 11 of the last 100 here) gets no Core run. For that head the
repository runs Core's checks once, except CodeQL and pip-audit (see below):

- pr-pipeline.yml `Core checks (non-default base)`: `make setup` →
  `make validate` → `make check` → `make test-fast`, the sequence Core runs,
  with the pinned native CEG subject that ci.yml's `Test Suite` provisions for
  pull requests into main, so the native CEG validator test runs, not skips.
  `if:` confines it to `github.base_ref != github.event.repository.default_branch`.
  `PR Pipeline Gate` expects `skipped` everywhere else.
- gitleaks.yml: `pull_request` with `branches-ignore: [main]`. It is a trigger
  filter, so a PR into main starts no scan rather than reporting a skipped one
  as passed.
- Semgrep, the selected L9 gates, docs and compliance already run on every
  base.

So each check runs once per head: in Core when the PR targets main, and in
these jobs otherwise. The exceptions are CodeQL and pip-audit, which run only
at the stack's PR into main (below). The removals below are about PRs into
main.

Three limits, stated rather than hidden:
- **pip-audit** does not run on a stacked pull request. It did not before this
  change either: the repository's own pip-audit step left in the org-CI
  cutover, and Core's `pip-audit` check is part of the run ruleset 21895545
  attaches to pull requests into main only. `core-parity` runs Core's
  `make` sequence, which does not include it. A vulnerable dependency on a
  stacked head surfaces at the stack's pull request into main.
- **CodeQL** does not run on a stacked pull request. It did not before this
  change either (codeql.yml's `pull_request` trigger was `branches: [main]`).
  Core's CodeQL judges the change when the stack reaches its pull request into
  main.
- **Retargeting** an open PR from main to another base emits only `edited`,
  which pr-pipeline.yml and gitleaks.yml do not subscribe to. The next push
  starts the non-default-base jobs. The common direction, a stacked PR
  retargeted onto main after its parent merges, is covered: Core subscribes
  to `edited`.

compliance.yml likewise runs the contract steps (C-21 guard, KB rule schema, audit
engine, `verify_contracts.py`) on push to main and dispatch only, unfiltered.

Off pull requests, ci.yml keeps `Lint and Type Check` on push to main, the
nightly schedule and dispatch. Core does not run on push: main pushes
66f2b28, 59d617d and db983bd carry no `Analyze (central Core)` check. That
makes this job main's only per-push lint and type check. `Semgrep Policy
Check` stays in ci.yml for the schedule and dispatch, and pr-pipeline.yml
scans each push to main. `CI Gate` accepts `skipped` for lint on pull_request
only, and for semgrep on pull_request and push.

## Removed from pull-request events

Evidence is EIE PR #480, head `60f96af067c145efe9e03117691fec91aaee4367`; the
figures are that head's job durations.

| Removed (workflow · job/step) | Duplicate of (job id on PR #480) | Surviving owner | s |
|---|---|---|---|
| ci.yml · `Lint and Type Check` (143173148505) | Core `make check` (143173053730) | Core | 24 |
| pr-pipeline.yml · `Lint (Ruff + Mypy)` (143173164355) | same | Core | 27 |
| pr-pipeline.yml · `Test (pytest + coverage)` = `make test-fast` (143173365993: 4305 collected) | Core `make test-fast` (143173053730: 4305 collected) | Core | 112 |
| ci.yml · `Semgrep Policy Check` (143173148563) | pr-pipeline.yml `Semgrep Policy Check` (143173164418), same Core 1.171.0 lock and `--config .semgrep/` | pr-pipeline.yml `semgrep` (its pull_request trigger covers every base; ci.yml's is main-only, so stacked PRs keep the scan) | 56 |
| pr-pipeline.yml · `Validate (syntax + YAML)` (py_compile, workflow YAML, KB YAML) | ci.yml `Validate Structure` (py_compile, workflow YAML); Core `make validate` (KB rules) | ci.yml `validate`, Core | 14 |
| pr-pipeline.yml · `Architecture Compliance` (143173164388) | compliance.yml `Architecture Compliance Gate` (143173052241); Core `make validate` | compliance.yml (terminology grep, FastAPI isolation), Core (the rest) | 16 |
| compliance.yml · KB schema, audit `--strict`, `verify_contracts.py`, Python setup + full install | Core `make validate` | Core | ~12 |
| ci.yml · `Generate SBOM` (anchore SPDX, 143173148577) | supply-chain.yml `CycloneDX SBOM (SOC 2 CC9.2)` (143173052764), all of the same events | supply-chain.yml (the SBOM the SOC 2 control names) | 8 |
| codeql.yml · `pull_request` trigger (143173052174) | Core `CodeQL` (143173053818) | Core on PRs; codeql.yml keeps push to main + weekly schedule (SARIF to code scanning) | 101 |
| gitleaks.yml · PRs into main (143173052115) | Core `gitleaks` (143173053866). Core's rules cover all ten `.gitleaks.toml` rules: eight as `l9-*` Core rules, AWS and SendGrid as gitleaks defaults | Core on PRs; gitleaks.yml keeps push to main/develop | 11 |
| l9-constitution-gate.yml · `Constitution Verify` (143173052631) | Core `make validate` (`verify_node_constitution.py`, log 6377) | Core; push still runs it | 11 |
| l9-constitution-gate.yml · `Tier 2 Constitution + Attestation Tests` (143173141757) | Core `make test-fast` runs `tests/contracts/tier2/` (log 6671) | Core; push still runs it | 17 |
| l9-contract-control.yml · `Constitution + Attestation` (143173052597) | Core `make validate` (log 6382–6383) | Core; push still runs it | 10 |
| l9-contract-control.yml · `Select and Run Gates` (143173141884) | pr-pipeline.yml `L9 Constitution Gate` select step (143173164380): same `select_gates()` over the same base..head diff | pr-pipeline.yml `l9`. It has the stricter runner: undeclared commands are refused and every failing gate is reported. Push still runs this one. | 18 |
| pr-pipeline.yml · l9 step `Contract-bound change gate` (advisory) | l9-contract-control.yml `Review Signal` (143173142050): same `build_review_signal()` over the same diff, blocking | l9-contract-control.yml `review-signal` | <1 |
| pr-pipeline.yml · l9 steps: node constitution, verify-constitution, verify-attestation | Core `make validate` | Core | ~2 |
| pr-pipeline.yml · docs step `Run markdown link check` | the same script, run by `docs_consistency_local.sh` stage 2/2 in the step before it | pr-pipeline.yml `docs` | ~1 |
| ci.yml · `Gate_SDK Channel` (143173053621) | Core `make validate` (`validate_sdk_pin.py --verify-tag`, log 576–578) + `make setup` (`uv sync --locked`) | Core on PRs; push, schedule and dispatch still run it (that is where a moved `v1` tag is caught between changes). `CI Gate` accepts `skipped` for it on `pull_request` only. | 7 |
| refactoring-validation.yml · `pull_request` trigger | Core `make check` (ruff + mypy is all it ran) | Core; pushes to `refactor/**` still run it | 0 here (refactor/ heads only) |

## What still runs on a pull request

Core: `Analyze (central Core)`, gitleaks, CodeQL, pip-audit, npm-audit, Biome,
actionlint, sha-pins, no-bytecode.

This repository, one job each: ci.yml `Validate Structure`, `Test Suite`,
`PostgreSQL Integration Tests`, `Changed integration selection` and
`Changed Integration Tests` (DEEP-GUARD, below), `SonarCloud`,
`OpenSSF Scorecard`, `CI Gate`;
pr-pipeline.yml `Semgrep Policy Check`, `L9 Constitution Gate` (selected gates),
`Docs Consistency`, `PR Pipeline Gate`; compliance.yml (terminology grep,
FastAPI isolation); l9-constitution-gate.yml `Contract-Bound Change Gate`;
l9-contract-control.yml `Review Signal`; supply-chain.yml; docker-build.yml;
docs-consistency.yml; gitguardian.yml (vendor scan, a different engine from
gitleaks); audit-pr-review.yml; pr-review-enforcement.yml; governance.yml.

Things that look doubled but are not:
- **Sonar.** `SonarCloud Code Analysis` (sonarqubecloud app) is the quality-gate
  report of ci.yml's scan, not a second scan. Automatic Analysis is off;
  otherwise the CI scan would fail.
- **Scorecard and CodeQL.** The `Scorecard` and `CodeQL` checks from
  github-advanced-security are code-scanning reports of uploaded SARIF, not
  separate runs.

`tests/ci/test_ci_dedup.py` holds this map. A repository job that reruns a
Core-owned command on a pull request fails it, and so does a second
repository owner of a repository check.

## Test Suite and SonarCloud on pull requests

ci.yml `Test Suite` and its SonarCloud scan are unchanged from main on every
event: the job runs `make test-fast PR_FAST_COVERAGE_XML=coverage.xml`, and
SonarCloud analyses each same-repository pull request with that coverage. The
SonarCloud scan is a pull-request gate, not a duplicate. The project's
quality gate ("Sonar way") fails `new_coverage < 80` on new code, and no other
check judges a pull request's changed-line coverage (PR #486: `new_coverage`
100.0 against 80, measured from this report).

This is the one `make test-fast` that still runs twice on a pull request into
main: once in Core and once here. It stays until a Core lane
(CORE-COVERAGE-ARTIFACT) hands SonarCloud Core's coverage for the same head.
Core publishes no artifact today (Core Analyze run 46814023463 has none).

`Analyze (python)` (143173044237, 83 s) has no workflow in this repository; it
appears to be GitHub's CodeQL default setup, a third CodeQL. Turning it off is
a repository setting, outside this PR.

## PR-time gates before / after

One row per check that judged a pull request into main before #487. Before:
PR #480, head `60f96af`. After: PR #487, head `83c73d0`. Where the verdict
source moved to Core, the last column gives the proving pair of runs.

| Gate | Verdict source before | Verdict source after | Proving pair (before → after) |
|---|---|---|---|
| Core Analyze (`make setup/validate/check/test-fast`) | Core `Analyze (central Core)` (required) | unchanged | 143173053730 → 143353020545 |
| Unit/contract tests (`make test-fast`) | Core + ci.yml `Test Suite` + pr-pipeline `Test` | Core + ci.yml `Test Suite` (Sonar coverage, below) | pr-pipeline 143173365993 → Core 143353020545 |
| Sonar `new_coverage` ≥ 80 and new-code gate | ci.yml `SonarCloud` on `Test Suite` coverage | unchanged | — |
| ruff / ruff format / mypy | Core `make check` + ci.yml `Lint and Type Check` + pr-pipeline `Lint` | Core `make check` | 143173148505, 143173164355 → 143353020545 |
| Semgrep `.semgrep/` | ci.yml + pr-pipeline `Semgrep Policy Check` | pr-pipeline `Semgrep Policy Check` | 143173148563 → 143353018151 |
| gitleaks | Core `gitleaks` + gitleaks.yml | Core `gitleaks` | 143173052115 → 143353018294 |
| CodeQL | Core `CodeQL` + codeql.yml | Core `CodeQL` | 143173052174 → 143353020335 |
| pip-audit | Core `pip-audit` | unchanged | — |
| Contract manifest, audit, KB schema, C-21 | Core `make validate` + compliance.yml + pr-pipeline `Architecture Compliance` | Core `make validate` | 143173164388, 143173052241 → 143353020545 |
| Terminology grep, FastAPI isolation | compliance.yml + pr-pipeline `Architecture Compliance` | compliance.yml `Architecture Compliance Gate` | 143173164388 → 143353021378 |
| Node constitution | Core `make validate` + l9-constitution-gate `Constitution Verify` + pr-pipeline l9 | Core `make validate` | 143173052631 → 143353020545 |
| Constitution + attestation | Core `make validate` + l9-contract-control + pr-pipeline l9 | Core `make validate` | 143173052597 → 143353020545 |
| Tier 2 contract tests | Core `make test-fast` + l9-constitution-gate `Tier 2` | Core `make test-fast` | 143173141757 → 143353020545 |
| Selected L9 gates | pr-pipeline l9 + l9-contract-control `Select and Run Gates` | pr-pipeline `L9 Constitution Gate` | 143173141884 → 143353022139 |
| Contract-bound review signal | l9-contract-control `Review Signal` + pr-pipeline advisory step | l9-contract-control `Review Signal` | 143173164380 → 143353022059 |
| Contract-bound change gate (prefix rules) | l9-constitution-gate | unchanged | — |
| Gate_SDK channel, `uv.lock` agreement | Core `make validate`/`make setup` + ci.yml `Gate_SDK Channel` | Core | 143173053621 → 143353020545 |
| Syntax + workflow YAML | ci.yml `Validate Structure` + pr-pipeline `Validate` | ci.yml `Validate Structure` | 143173052917 → 143353020321 |
| Docs consistency + link check | pr-pipeline `Docs Consistency` (link check twice) | pr-pipeline `Docs Consistency` (once) | — |
| PostgreSQL integration | ci.yml `PostgreSQL Integration Tests` | unchanged | — |
| SBOM | ci.yml anchore SPDX + supply-chain CycloneDX | supply-chain CycloneDX | 143173148577 → supply-chain |

"Unchanged" rows judge the PR exactly as before. No gate that judged a
pull request into main before #487 is gone; each has at least one source after.

## Expected saving per pull request

Baseline: median 24.2 runner-minutes on a final head (about 63 across all
pushes). Measured on PR #480: 22.9 min of `github-actions` job time.

Removed above: about 444 s ≈ **7.4 runner-minutes per head (≈32 %)** of
job time against PR #480's 22.9. GitHub bills each job rounded up to a whole
minute, so the 14 jobs that no longer start on a pull request into main save
at least 14 billed minutes per head. Handing Sonar Core's coverage
(CORE-COVERAGE-ARTIFACT) would remove the remaining duplicate `make test-fast`
(213 s on PR #480), taking the saving to about 11 runner-minutes (≈47 %).

## Changed integration tests (DEEP-GUARD, 2026-12-02)

Master ruling DEEP-GUARD = A. The spec is Quantum-L9/l9-ci-core
[`docs/campaigns/ci-core-analyze-01/lanes/DEEP-GUARD.md`](https://github.com/Quantum-L9/l9-ci-core/blob/main/docs/campaigns/ci-core-analyze-01/lanes/DEEP-GUARD.md),
merged with the Core change that declares this selection (l9-ci-core #419).

**What changes on a pull request.** Before this, every `tests/integration`
file except the `_pg` ones ran only in the deep plan, so a pull request that
broke one passed. Now two `ci.yml` jobs run it:

- **`changed-select`** (no services) runs `tools/changed_integration.py` over
  the pull request's merge commit (`HEAD^1`..`HEAD^2`, the diff Core's judge
  reads). It selects the changed `tests/integration/test_*.py` files that
  exist at head, except the `_pg` files (`PostgreSQL Integration Tests` runs
  those) and the two seam modules (below).
- **It falls back to the full integration set** when the change touches a
  non-test file under `tests/integration/`, or a `L9_PR_SELECTION_FULL_ON`
  path:
  - `tests/conftest.py`, `pyproject.toml`, `uv.lock`, `tools/deps/**`;
  - the CEG pin;
  - `ci.yml`;
  - the selector.

  It also falls back when the diff is unreadable.
- **`changed-integration`** runs only when something was selected. It
  prepares exactly what the deep job prepares:
  - Redis and Postgres services;
  - Neo4j Enterprise with a per-run password;
  - the pinned CEG and Gate peers and their venvs.

  `test_every_setup_step_is_the_deep_jobs_own` holds these steps equal. It
  then runs one literal command, `pytest tests/integration`, under
  `EIE_REQUIRE_INTEGRATION=1`, and the `tests/integration/conftest.py` hook
  keeps only the selected files.
- **Declared, never full coverage.** The test step declares the selection
  (`L9_PR_SELECTION*`). Core's `Analyze` writes the exact files and "deep
  suite not run" in its summary; `changed-select` writes the same line.
  `CI Gate` requires `changed-integration` to succeed when a file was
  selected, and to be skipped otherwise.

**Still deep-only (residual):**
- **Engine changes.** This would not have caught the CEG ValueError
  regression at 1f849d23, because that came from an engine change with no
  change to an integration test file.
- **The two seam modules.** `test_l5_guard_seam.py` and
  `test_two_writer_companion_resync_seam.py` run only in the deep job's
  per-configuration passes. One plain pass turns the other configuration's
  skips into failures.
- **`tests/e2e`.**

**Cost** (the last 20 pull requests, #473-#495):
- 1 of 20 would select a file (#488: `test_converge_api.py`), and 0 of 20
  would fall back to the full set. #473, #474 and #485 changed only the seam
  modules or `_pg` files.
- `changed-select` costs about 10-15 s on every pull request.
- A selecting pull request adds about 1.5-2 min of runner time, in parallel:
  setup about 70-90 s, measured on the deep job, plus the files.

| Gate | Verdict source before | Verdict source after | Proving pair (before → after) |
|---|---|---|---|
| `tests/integration` non-`_pg`, non-seam files a PR changes | none on a pull request (deep plan only) | ci.yml `Changed Integration Tests`, declared in Core `Analyze` | — → this PR's own `changed-select` run (it changes `ci.yml`, so it selects the full set) |
| `tests/integration/*_pg.py` | ci.yml `PostgreSQL Integration Tests` | unchanged | — |
| Seam modules, `tests/e2e`, the full integration suite | deep plan only | unchanged (deep plan only) | — |

`tests/ci/test_changed_integration.py` holds the rule, the two jobs, `CI Gate`
and the hook.

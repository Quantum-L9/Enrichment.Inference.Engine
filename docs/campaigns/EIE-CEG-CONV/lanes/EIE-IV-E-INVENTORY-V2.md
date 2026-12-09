# Lane EIE-IV-E-INVENTORY-V2 (campaign EIE-CEG-CONV)

Brief-SHA256: e239abd5a69b01de361e6a56190ee2ba1eaffc984b1a5754ac50564750d60c8c

- CTO: session_013kCcgMyT55Dbib5ccxKP5R (CTO-INTELLIGENCE2). Builder: a Claude coding-agent session, no PEC (operator decision ECC1).
- Repository: Quantum-L9/Enrichment.Inference.Engine. Base: `main` @ `8f0627e921049acf717e36c5b3ab4cf0ba07ca0e`.
- Replaces EIE #573 (head `22fc8080a4bff25614eb97ff8b53c5ff68bda703`). Its three files were read over REST as unverified input only; nothing was branched from it.
- The SHA-256 above is over the brief text as received in the builder session (UTF-8, LF line endings, from `Brief-Kind: builder` through the last line of the indented handover block).

## Objective

Re-derive the IV-E import inventory from current `main` for three modules, as
evidence for operator decision OD-10, and pin its runtime facts in a test that
runs in the pull-request fast selection.

| Census | Module |
|---|---|
| Section 1 | `app/engines/graph_sync_client.py` |
| Row 27 | `app/services/workers/schema_promotion_worker.py` |
| Row 28 | `app/services/contract_enforcement.py` |

## Write paths

| Path | Change |
|---|---|
| `docs/evidence/iv-e-import-inventory.md` | added: the inventory |
| `tests/unit/test_iv_e_import_inventory.py` | added: the pinning test |
| `docs/campaigns/eie-ceg-conv-12-08-26/EIE-IV-E-IMPORT-INVENTORY/REPORT.md` | added: lane report |
| `docs/campaigns/EIE-CEG-CONV/CTO-HANDOVER.md` | added: CTO handover text, verbatim |
| `docs/campaigns/EIE-CEG-CONV/lanes/EIE-IV-E-INVENTORY-V2.md` | added: this spec |

No selection file was edited (see Root cause). `app/` is untouched, and so is
every inventoried module and its tests.

Non-goals: no module is deleted, retired, moved or edited. The PR-fast guard is
not weakened, skipped or bypassed.

## Acceptance criteria

1. The inventory is re-derived from current `main` for all three modules. Every
   reference has its path, line and classification. Coverage includes ast static
   imports, dynamic and string imports, `pyproject.toml` entry points, `scripts/`
   and `tools/`, packaging, Docker and compose (read only), `docs/`, AGENTS.md
   C-13, and tests. Each module has a runtime-reachability summary.
2. The evidence document states that it is evidence for OD-10 and changes nothing.
3. The test names the real module paths and keeps a planted self-check that
   proves the scan fires. It asserts the current runtime-reachability facts for
   all three modules, and it records a runtime importer instead of failing on it.
4. `make test-fast` passes locally, with the new test selected and run, not skipped.
5. Every check on the PR head is green except SonarCloud (shared org blocker
   l9-ci-core#472).

Added by CTO ANSWER [A-1] (narrows the brief):

6. `tests/ci/test_pr_test_coverage.py` passes and is unedited.
7. The test is not added to `pr_service_bound_tests.json` or to any exception or
   selection list.
8. The test lives at `tests/unit/test_iv_e_import_inventory.py`, and its
   `REPO_ROOT` depth is correct (`Path(__file__).resolve().parents[2]`, which
   `test_inventoried_modules_exist` proves by finding all three files).
9. No file under `app/` changes.
10. No reference to the predecessor's `tests/compliance/` test path remains
    under `docs/`.
11. A PR from `campaign/eie-ceg-conv-eie-iv-e-inventory-v2`, if a leftover PEC run
    opens one, is not this lane's input of record.

## Root cause of #573's red checks (reproduced, not assumed)

The CTO's hypothesis holds; the mechanism is now pinned.

- CI evidence: job `Test Suite` (run 48202852228, job 147959470412) ended
  `3 failed, 6965 passed, 23 skipped`. All three failures are in
  `tests/ci/test_pr_test_coverage.py`:
  `test_every_test_file_runs_on_pull_requests_or_is_service_bound`,
  `test_a_new_uncovered_file_fails` and `test_a_stale_entry_fails`. Each one
  names #573's test (then under `tests/compliance/`) as a file that "runs in no
  pull_request job and is not in pr_service_bound_tests.json". CTO ANSWER [A-1]
  relayed two failing guard tests; the CI log and the local reproduction both
  show three, including `test_a_stale_entry_fails`.
- The grpc/otel `_InactiveRpcError` and `I/O operation on closed file` lines come
  after the pytest summary. They are exporter teardown noise and do not change the
  exit code: the red herring, as the brief suspected.
- Mechanism: the guard enumerates test files with `git ls-files -z tests`
  (`tests/ci/test_pr_test_coverage.py:102`). `repo-test-fast` (`Repo.mk:133`)
  selects `tests/unit` and `tests/contracts` whole, but names `tests/compliance/`
  files one by one. A new tracked file under `tests/compliance/` is therefore in
  no pull-request job. The other two guard tests compare a synthetic violation
  list against the real one, so a real uncovered file also breaks them.
- Local reproduction (`.venv` built by `tools/deps/install_locked.sh full`):
  - With #573's file untracked under `tests/compliance/`: the guard reports
    `31 passed`, because git does not list the file.
  - The same file tracked (`git add -N`): `3 failed, 28 passed`, the same three
    failures as CI.
  - The same file tracked under `tests/unit/`: `31 passed`.
- Fix: put the test in `tests/unit/`, which `repo-test-fast` selects whole. The
  guard then needs no registration, so neither `Repo.mk` nor
  `tests/ci/pr_service_bound_tests.json` is edited. `Analyze (central Core)` and
  `CI Gate` both run `make repo-test-fast`, so the same root cause made them fail.

## Corrections to #573 (this lane's findings win)

1. **The worker module loads at startup.** #573 said "exported, never started".
   A fresh-interpreter probe shows that `import app.main` loads
   `app.services.workers.schema_promotion_worker`. The import chain is
   `app/services/__init__.py:59` → `app/services/workers/__init__.py:16`, and it
   runs on every `app.services.*` import. The class is still never constructed
   (G08). The evidence document and the test now pin "loaded, never constructed".
   The other two modules are not loaded.
2. **`domain_enrichment_api.egg-info/SOURCES.txt` is not repository content.**
   #573 cited `:35`, `:96` and `:147` as tooling references. No `*.egg-info` is
   tracked at `main`; the file was a local build artifact of the PEC container.
   Those rows are removed.
3. **Omitted references.** #573 left out 35 tracked lines that match a module
   name or its public symbols:
   - `app/engines/graph_sync_client.py:34` (the class definition).
   - Seven internal uses in `app/services/contract_enforcement.py`: lines 64, 71,
     77 and 85 (raises) and 110, 131 and 159 (calls).
   - Four lines naming the worker in its tests:
     `tests/services/test_schema_promotion_worker.py:18` and `:23`,
     `tests/unit/test_schema_evolution_holds.py:39`, and
     `tests/contracts/tier2/test_convergence_signals_contract.py:91`.
   - Twenty-three symbol lines in `tests/services/test_contract_enforcement.py`.

   The new tables are generated from `git grep`, one row per line, so none is
   dropped by hand.
4. **Classification of self-references.** #573 classified docstrings and log
   event names inside a module's own file as "runtime". They are now `self`, kept
   apart from real runtime references from other files.
5. **Importer records carry line numbers.** #573's test pinned importer file
   paths only. The new test records `path:line` and emits it as the junit
   testsuite properties `iv_e_runtime_importers` and `iv_e_dynamic_importers`.
   (`record_testsuite_property`, because the repo's `junit_family` is `xunit2`,
   where per-test `record_property` is dropped with a warning. The first
   `make test-fast` run exposed that, and the fix was verified in the junit XML.)
6. **Relative-import resolution.** #573's `_resolve_relative` anchored an
   over-deep relative import to the top-level package (`base[:1]`). The new one
   anchors it to nothing. A planted test now covers `from .x import y` inside a
   package `__init__`.
7. **Report line counts.** #573's REPORT gave 215 and 188 added lines, but the PR
   files have 269 and 200. It also reported results from the PEC attempt receipt,
   which nobody re-ran. This lane's REPORT records only commands run in this
   session.
8. **Census numbering.** #573's program title says "census rows 26, 27, 28". The
   brief says section 1, row 27 and row 28. This lane follows the brief. The
   census document itself is not in this repository, so which row number is
   right is UNKNOWN here.

Confirmed unchanged from #573:
- `graph_sync_client` and `contract_enforcement` have no static and no dynamic
  importer.
- The `STAGED_ARTIFACTS` and `UNREACHABLE_BASELINE` declarations are as #573 gave
  them.
- Docker, compose, `.github/`, `infra/` and tracked `.env*` files hold no
  reference, and there is no `deploy/` directory.
- `pyproject.toml` declares no entry points.

## Lane-local decisions

- **D1: "Record the importer instead of failing."** An importer the scan finds is
  recorded data. The worker's package importer is pinned as a fact and does not
  count as a violation. The test fails only when the recorded `path:line` set
  differs from the pinned set, and its message prints the new set. A test that
  could never fail would pin nothing (L9-VALIDATION-001), so drift must stay
  visible.
- **D2: The load probe runs in a subprocess.** The test imports `app.main` in a
  fresh interpreter, so that modules other tests imported cannot make the
  `sys.modules` result true by accident.
- **D3: No L9_META header.** No existing file under `docs/campaigns/` carries
  one, and no doc lint requires one for these paths. The handover file is the
  indented block with exactly 4 leading spaces removed per line.
- Governing authority for this lane: projection `l9.projection/coding-agent-execution@1`,
  ADMITTED_AND_CURRENT. Its source classes are `l9.source/authority-model@1`,
  contracts and invariants. Bundle `acbd296b0714` at `Quantum-L9/.github` `origin/main`
  `2dc021002936`. Contracts applied: `validation-and-correctness@1` and
  `evidence-and-receipt@1`.

## Verification (this session)

| Command | Result |
|---|---|
| `TESTING=true PYTHONPATH=. .venv/bin/python -m pytest tests/unit/test_iv_e_import_inventory.py -q` | `10 passed` |
| Mutation: planted `app/_iv_e_planted.py` (`from app.services import contract_enforcement`), then the pin test | failed with `recorded now: ['app/_iv_e_planted.py:1']`. The file was removed afterwards. |
| `ruff check` / `ruff format --check` / `mypy` on the test | clean |
| `TESTING=true PYTHONPATH=. .venv/bin/python -m pytest tests/ci/test_pr_test_coverage.py -q` (test tracked in `tests/unit/`) | `31 passed` |
| [A-1] `env TESTING=true python -m pytest -q -p no:cacheprovider tests/unit/test_iv_e_import_inventory.py tests/ci/test_pr_test_coverage.py` (`python` = repo `.venv`) | `41 passed` |
| `git diff --stat main -- app tests/ci Repo.mk` | empty: no change to `app/`, the guard or the selection |
| Criterion 10: the auditor's `test_audit_no_docs_reference_to_predecessor_test_path`, which scans every tracked file under `docs/` | passes |
| `make test-fast` | see the "make test-fast" section below |

Audit finding (L9-AUDIT-001, auditor commits `a16c394c` and `efec30f1`): an
earlier version of this table quoted the predecessor path inside its own grep
command. Criterion 10 then failed, and that row was the only hit. The grep had
run before the row was written. The row was reworded; the auditor's test is
unchanged and now passes.

## make test-fast

Command: `make test-fast`, run from the repository root on a `.venv` built by
`tools/deps/install_locked.sh full` (Python 3.12). It runs `repo-test-fast`.

| Run | Tree | Result |
|---|---|---|
| 1 | `3f53a8b` | `6998 passed, 3 skipped, 20 warnings`; `PR-fast: tests=7001 passed=6998 skipped=3`; exit 0. Two of the 20 warnings were this lane's own (`record_property is incompatible with junit_family 'xunit2'`), which were then fixed. |
| 2 | `1e20ed7` (final test code) | `6998 passed, 3 skipped, 18 warnings in 231.17s`; `PR-fast: tests=7001 passed=6998 skipped=3`; exit 0. |

In both runs, `tests/unit/test_iv_e_import_inventory.py ..........` was selected
and its 10 tests ran and passed; none was skipped. The 3 skipped tests are
existing ones that are not part of this lane.

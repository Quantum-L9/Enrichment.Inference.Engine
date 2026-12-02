# Lane SEAM-FIX — the L5-GUARD seam tests must set up and run (pin lane)

- Decisions: SEAM-FIX (09:09Z), SEAM-PIN (09:30Z), SEAM-PIN-ENV (09:41Z),
  SEAM-CEG-PIN (09:52Z), PR-A-DROP (10:43Z), master rulings 2026-12-02,
  490-SEAM-CONFIG (11:36Z)
- Merge method: squash, off `main` after #455 and #487 (merged: `main`
  `db1f0fe7`), not stacked
- Workflow scope: the sanctioned exception for the pin lines and, by
  490-SEAM-CONFIG, the integration job's test steps in
  `.github/workflows/ci.yml` only (`.github/workflows` is otherwise owned by
  l9-ci-core, #487)

## Defect

The nightly deep CI run 46833544856 (EIE `main` `66f2b28e`, job "Integration
Tests (Redis + Neo4j Enterprise + Gate/CEG peers)") errored at setup on all
three `tests/integration/test_l5_guard_seam.py::test_the_probe_reads_the_ceg_state_and_writes_nothing[flags-off|unmapped|live]`
with `AttributeError: 'SeamContext' object has no attribute 'ceg_spec'`
(`test_l5_guard_seam.py:178`, `:233`). The tests came from auditor PR #474,
merged through #473, and had never executed.

## Cause: the Gate pin, not the fixture call

The fixture call is correct against Gate `main`. The integration job checks
Gate out at `GATE_SUBJECT_SHA: b451b68b98b315f57f0c4f9b99090a437e9dac23`
(`.github/workflows/ci.yml:449` before #487, `:460` after; checkout `:538-542`), a 2026-11-15 commit.
That commit's seam harness (`constellation-gate/tests/e2e/seam/harness.py`) has
`SeamContext` at `:169` and `ceg_env(self, spec_path)` at `:256`, but no
`ceg_spec`. `ceg_spec` arrived in Gate #93 (`7e18eb4`, 2026-12-01). At the pin,
14 harness names the test uses are absent (`ceg_spec`, `extra_port`,
`write_registry`, `gate_command`, `ceg_command`, `eie_schema_command`,
`probe_registry_health`, `TWO_WRITER_CONFIGURATION`, `TWO_WRITER_CEG_FLAGS`,
`OBSERVED_WRITER`, `TENANT_PACK`, the `configuration`, `ceg_url` and
`sync_flags` parameters). At Gate `9e4d94313c5b715310e4bb0908fd7bce5eeeed91`
every call matches: `ceg_spec(url, path)` at `harness.py:413`, `extra_port` at
`:425`, `write_registry(path, *, ceg_url)` at `:379`, `gate_env(*, port,
registry_path)` at `:475`, `ceg_env(spec, *, sync_flags)` at `:633`.
No fixture-call change could reach the pinned harness without rewriting what
the test proves, so the fix is the pin. `test_l5_guard_seam.py` is unchanged.

## Root cause: no PR-time job collects the seam tests

- The integration job's `if` excludes `pull_request` and `push`
  (`.github/workflows/ci.yml:451`), and `deep-admit` admits only the default
  branch (`:406-407`). Line numbers are at `main` `db1f0fe7` (after #487).
- Test Suite runs `make test-fast`, which selects `tests/unit`,
  `tests/contracts`, `tests/ci` and three named files, never
  `tests/integration` (`Repo.mk:137-143`).
- `pg-integration` runs only `tests/integration/*_pg.py`
  (`.github/workflows/ci.yml:341`).

So the seam tests merged green without executing, and a stale pin had no
PR-time path to surface. This gap is ruled DEEP-GUARD A: l9-ci-core adds a
changed-integration job in EIE. It is not changed here.

## Change

1. Gate pin: `ci.yml` `GATE_SUBJECT_SHA` → `9e4d94313c5b715310e4bb0908fd7bce5eeeed91`
   (Gate `main` at 2026-12-02 04:43Z, #112). The pin is `ci.yml:460`; every use reads that
   one env value: checkout `:538-542`, HEAD checks `:577`, `:597`, `:771`.
2. The rail input the new pin requires: at the target, the Gate Docker rail
   `constellation-gate/tests/e2e/docker/compose.yml:197` mounts
   `${L9E2E_CEG_PACK_ROOT:?…}`, which compose interpolates for the whole file;
   Gate's own `scripts/run_e2e.sh:56` sets it to CEG's
   `tests/fixtures/test_only_packs`. Gate #73 (`86dd3bd`) introduced it before
   #93, so no Gate commit with the needed harness avoids it. EIE's
   "Run converge e2e" step (`ci.yml:774-780`) now sets it to the CEG peer checkout.
3. CEG pin: unchanged here. CEG stays at `296082d6`, set by #455 in
   `tests/contracts/ceg_revision.py` (the full sha lives only there), which
   already carries the TEST_ONLY packs the rail mounts: `TEST_ONLY.json`
   `ae0835b9ac2b3c8294d073441f8e01a80a4a854c` and `plasticos/spec.yaml`
   `a74371611900573fef4f5cbcc8b88246609b5094`. (The pin before #455, 26206e1b,
   had no `test_only_packs`; the earliest CEG commit with them is `92435dab`,
   #538.) A bump to CEG `main` `1f849d23` would be contentless (design pack
   blob `c5e70041686ce8c1c4a85f49734ea0a90ba068d3` and `tools/validate_domain.py`
   blob `25754ba1d9aff17a1cdb05894dcaaf8e679141c5` at both commits) but was
   dropped (decision PRB-CEG-BUMP, 11:05Z): `tests/fixtures/ceg/plasticos.pair.json`
   records a pair check observed at `296082d6` and binds the pin (M-L5C-PIN,
   `test_native_yaml_integrity.py:308`). Regenerating that record with CEG's own
   venv and a re-recorded approval is optional backlog. Every CI site reads
   `ceg_revision.py` (`ci.yml:236`, `:521`; `pr-pipeline.yml:144`, `:273`;
   `l9-contract-control.yml:162`), so no workflow line names the CEG sha.
4. New rows in `docs/campaigns/eie-ceg-gate/A1_CONTRACT_MATRIX.md`,
   `A7_TRUST_POLICY_MATRIX.md` and `UPSTREAM_REPAIR_REQUEST.md` for the Gate
   coordinate and the CEG CI peer (`296082d6`), including Gate's Gate_SDK lock move v1.3.2 → v1.3.4
   (`5c1cfc2049b7d8d762d6a08289b465929d6f732e`, Gate
   `constellation-gate/requirements.lock:10`). Old rows are unchanged; no
   signed receipt is edited.

5. Seam configuration passes (490-SEAM-CONFIG; Codex review
   (chatgpt-codex-connector), P1 on ci.yml:460, confirmed). The Gate harness
   picks its configuration from `L9_SEAM_CONFIGURATION` (`seam_configuration()`,
   `harness.py:249-265`, values `default` and `two-writer`), and each
   `test_l5_guard_seam.py` case skips unless the context matches its state
   (`STATES` `:80-84`, skip `:298-302`). One run with one configuration
   therefore skips one side, and `EIE_REQUIRE_INTEGRATION=1` turns that skip
   into a failure (`tests/conftest.py:60-65`). The integration job now runs:
   - "Run Integration Tests" (`ci.yml:636`): `tests/integration` with
     `--ignore=tests/integration/test_l5_guard_seam.py` and
     `--ignore=tests/integration/test_two_writer_companion_resync_seam.py`;
   - "Seam pass: default (L9_SEAM_CONFIGURATION=default)" (`:679`): L5-GUARD
     `[flags-off]` (1 case);
   - "Seam pass: two-writer (L9_SEAM_CONFIGURATION=two-writer)" (`:722`):
     L5-GUARD `[unmapped]`, `[live]` and
     `tests/integration/test_two_writer_companion_resync_seam.py` (5 cases).

   One pass per configuration, each selecting only its own cases (decision
   492-COMPANION (b)). The companion module (#485, `747020d8`, merged after
   #490 was built) skips unless the configuration is `two-writer` (its
   module fixture, `:162-166`), so all 3 of its cases belong to pass 2; without
   this the main run would fail on it before any seam pass (Codex review on
   #492 (chatgpt-codex-connector), P1, confirmed).

   Each pass echoes its name and selection, then counts collected items with a
   `pytest_collection_finish` hook, prints each selected test id, and fails
   unless exactly the expected number (1, 5) is selected. Line counting was rejected because
   `pytest.ini` verbosity shapes `--collect-only -q` output. Checked locally:
   the selections count 1 and 5, an unmatched id counts 0 and fails the step
   (pytest exit 4). The run itself uses `set -euo pipefail`, so any nonzero
   pytest exit, including 5, fails the step. `test_l5_guard_seam.py`,
   `test_two_writer_companion_resync_seam.py` and `tests/conftest.py` are unchanged.

   Two-writer bring-up: `L9_SEAM_CONFIGURATION=two-writer` alone drives it in
   the harness: `build_context` generates the caller keys (`:662-708`),
   `gate_env` adds the verifying keys and `L9_KEY_ALLOWED_ACTIONS_JSON`
   (`:475-484`), and `ceg_env` applies `TWO_WRITER_CEG_FLAGS` (`:230-235`,
   `:658`). One more input is required at the new pin for any live seam run:
   `L9_SEAM_EIE_DATABASE_URL` (`:193-196`, Gate #82 `d828f21`, else
   `SeamPreconditionError`). The job did not set it. "Run Integration Tests"
   now exports it from `EIE_TEST_DATABASE_URL` (the job's postgres service), so
   no credential is written twice, then appends every `L9_SEAM_*` input to
   `$GITHUB_ENV`; each pass sets only `L9_SEAM_CONFIGURATION`. A pass runs only
   when the main step succeeds (the default `success()` condition).

   Replaces #490 (decision 490-REPLACE, master ruling 490-GITLEAKS (a)). #490's
   commit `44e66fb9` copied the Neo4j test password literal into both passes;
   the org gitleaks range scan refused it (job 143437397872, rule
   `l9-neo4j-password-assignment`, two findings), and no later commit clears a
   range scan. This replacement is one commit off `main` whose diff adds no
   credential literal: the Neo4j password stays on its existing line and the
   seam database URL is derived from the existing one. Gate's
   own nightly uses a dedicated `seam` database
   (`live-seam-nightly.yml:163`); sharing the service database is a known
   difference, not observed. Risk: CEG `296082d6` settings lack
   `sync_enriched_extension_capture_enabled` (present at `1f849d23`); with
   `extra="ignore"` that one of the four two-writer flags is silently
   ignored. The other three exist (`engine/config/settings.py:475`, `:486`,
   `:493`). Whether `[unmapped]` / `[live]` depend on it is NOT RUN.

## Evidence on the CEG contract

Moving CEG from 26206e1b to its `main` against EIE `main`'s PlasticOS 0.6.2
changes 38 verdicts in the PR-fast selection plus the two pinned-CEG
integration files. 35 (x) failures confirm that EIE main's 0.6.2 is behind
CEG main's contract exactly where 0.6.3 (#455) closes it: CEG #560's
processed_polymers[].provenance. With #455 merged locally, all 38 pass; the two
`ceg_owned` set tests are handled by #455 (`ee411f2`) and are not an ownership
conflict.

## Proof and what was not run

- Static: `ci.yml` parses; each Gate HEAD check compares against the single
  `GATE_SUBJECT_SHA` value. The target harness loads and has every name the
  seam tests use. Collection with `L9_SEAM_GATE_ROOT` at the target collects
  all 19 seam tests; `test_l5_guard_seam.py` reaches its Neo4j precondition.
- Pre-existing on `main`, not this lane's:
  `tests/contracts/test_native_yaml_integrity.py::test_pair_real_pinned_ceg_native_cli_and_compatibility`
  fails in a local run because it needs CEG's own venv
  (`L9_CEG_NATIVE_REPO` / `L9_CEG_NATIVE_PYTHON`, `:234-238`), which this
  environment could not build. CI runs it with that venv: `ci.yml` job `test`
  ("Test Suite") checks out the pinned CEG subject, then step "Prepare native CEG
  validator" builds `$RUNNER_TEMP/ceg-native-venv` (`:259-264`, CEG
  `tools/deps/install_locked.sh runtime`) and exports both variables
  (`:267-268`) before `make test-fast` (`:274`), whose selection includes
  `tests/contracts` (`Repo.mk:137-143`). On `main` `db1f0fe7` (run 46865788937)
  that step succeeded and PR-fast reported 4588 passed, 23 skipped, 0 failed.
  `pr-pipeline.yml` `core-parity` does the same (`:168-177`, `make test-fast`
  `:183`) only for PRs into a non-default base, and the deep `integration` job
  passes the CEG peer venv (`ci.yml:610-611`) to the full catalog (`:615`).
- seam and e2e verdicts at the new Gate pin NOT RUN before merge (no Docker,
  Neo4j or peers here; `deep-admit` refuses branch refs). After merge the CTO
  dispatches the deep run on `main`; a red product verdict there is a finding,
  never a silent pin revert.

## Exclusive paths

- `.github/workflows/ci.yml` (`GATE_SUBJECT_SHA`, the converge-e2e env line,
  the integration job's test steps)
- the three campaign docs above (new rows only)
- this file

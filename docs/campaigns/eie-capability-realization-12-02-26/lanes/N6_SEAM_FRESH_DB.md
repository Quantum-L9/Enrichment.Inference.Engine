# N6: the seam passes share a dirty PostgreSQL

Lane N6, campaign `eie-capability-realization`. Builder branch: `agent/eie/n6-seam-fresh-db`, from `origin/main` `c240793`. Constellation.Gate is read-only, pinned at `9e4d943`.

## Spec (from the CTO brief)

- Each seam pass runs against its own empty database.
- actionlint and every CI gate stay green.
- Write paths: `.github/workflows/ci.yml` (the seam env and seam steps only) and this file.
- No change to any test assertion, to Gate or to CEG. The integration step keeps its own database.

## Evidence the CTO observed

Deep rerun `47077930010` on main `c240793`, after N4, N5 and N5b:
- The catalog and integration steps are green, Gate starts, and CEG boots.
- `Seam pass: default` fails at setup of `tests/integration/test_l5_guard_seam.py[flags-off]`: `sqlalchemy.exc.ProgrammingError: relation "convergence_runs" already exists` on `CREATE TABLE convergence_runs`.

## Root cause

- `Run Integration Tests` exports `L9_SEAM_EIE_DATABASE_URL="$EIE_TEST_DATABASE_URL"` into `GITHUB_ENV`, and both seam passes inherit it. That URL is the job postgres service's `postgres` database.
- The integration tests create EIE's tables there without alembic, so the database has no `alembic_version` row.
- Gate's harness readies EIE's schema with `eie_schema_command`, which runs `alembic upgrade head` (Gate `9e4d943` `constellation-gate/tests/e2e/seam/harness.py:578-587`). It passes the URL to EIE as `DATABASE_URL` (`:193-201`).
- With no alembic version recorded, alembic runs every migration from the start, and the first `CREATE TABLE` meets the existing table.

## Change

1. **Each seam pass** (`Seam pass: default`, `Seam pass: two-writer`) now begins by creating its own database on the same postgres service:
   - `eie_seam_default` for the default pass, `eie_seam_two_writer` for the two-writer pass.
   - It then re-exports `L9_SEAM_EIE_DATABASE_URL` for that step only, pointing at the new database.
   - The step uses EIE's `.venv`: `sqlalchemy.engine.make_url` derives both URLs from the inherited `L9_SEAM_EIE_DATABASE_URL`, which is `EIE_TEST_DATABASE_URL`, by replacing only the database name. `asyncpg`, a runtime dependency in `pyproject.toml`, runs `CREATE DATABASE`.
   - No credential is declared a second time.
2. **The step creates the database with a plain `CREATE DATABASE`**, so an existing database fails the step (`set -euo pipefail`). A pass can never run silently on a dirty database.
3. **`Run Integration Tests` keeps its own database**, `postgres`, unchanged. A comment next to the existing note there documents the per-pass databases.

Within a pass, the harness may run `alembic upgrade head` more than once. On a database alembic itself created, that is a no-op.

## Validation done here

- actionlint on `.github/workflows/ci.yml`: clean. The extracted step script passes `bash -n`.
- I ran the default pass's new block, extracted from the workflow YAML, against a disposable `postgres:16-alpine` container, using a venv with `sqlalchemy` 2.1.9 and `asyncpg` 0.32.0:
  - It created `eie_seam_default`.
  - It set `L9_SEAM_EIE_DATABASE_URL` to `postgresql+asyncpg://postgres:***@localhost:55432/eie_seam_default`.
  - A second run failed with `DuplicateDatabaseError`, and the step exited 1.
- NOT RUN: the deep tier itself. It runs only on a Core-scheduled dispatch, and the CTO re-dispatches it after merge.

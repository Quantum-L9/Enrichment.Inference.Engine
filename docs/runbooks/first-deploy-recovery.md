# EIE first-deploy recovery: teardown and restore of the pre-deploy dump

**Scope.** Recovering `enrichment-inference-engine` after its **first** production deploy through
l9-deploy fails (founder decision A4, 2026-12-11; lane spec
`docs/campaigns/conv1210/lanes/A4-RECOVERY.md`). This document runs nothing and authorizes nothing:
every host step is a protected-host action on C2, the host EIE deploys to (l9-deploy ADR 0013;
`.l9/deployment.yaml` `targets.production`), that the operator runs under its own explicit
approval (the same protection Cursor-Governance `rules/93-c1-server-protection` gives C1). No agent
runs them.

**Production only.** Staging runs beside it on C2 under names of its own:
`enrichment-inference-engine-staging-app-1`, `enrichment-inference-engine-staging-postgres`,
`enrichment-inference-engine-staging-redis` and
`/srv/l9/backups/enrichment-inference-engine/staging/`. After a failed staging deploy, never run a
command below as written: it acts on production.

The cross-service procedure, and why rollback cannot apply, are in Quantum-L9/Constellation.Gate
`docs/runbooks/l9-deploy-go-live.md`, section 6. l9-deploy paths below are at
`Quantum-L9/l9-deploy@4ddb811e126e8b1293cfbdb33347629f8e4af3c5`. EIE paths are in this
repository.

## Why this runbook exists

- **No rollback on a first deploy.** l9-deploy rolls back only to a sealed previous release
  (`src/l9_deploy/execution/engine.py:591`, `src/l9_deploy/execution/rollback.py:79-80`), and its
  Rollback workflow needs one too (`src/l9_deploy/cli.py:263-279`, `:288-290`). A first deploy has
  none.
- **The database is never rolled back.** The receipt says so: "database state was not
  automatically rolled back" (`engine.py:670`). EIE's migration is declared not rollback-safe
  (`.l9/deployment.yaml` `migrations.rollback_safe`).
- **Restoring the pre-deploy dump is the recovery point.** The pre-deploy backup is the only
  recovery point that predates the migration. l9-deploy restores it only into a throwaway container
  (`.l9/deployment.yaml` `backup.restore_test_command`; l9-deploy `docs/runbooks/restore.md:14-20`),
  never into `enrichment-inference-engine-postgres`.
- **No workflow can act on this target.** Backup, Backup Verification and the restore test all
  require a release currently running (`cli.py:429-442`, `:446-489`). A failed first deploy never
  writes the runtime state that names one (`engine.py:519-533`, `src/l9_deploy/execution/releases.py:165-176`).
- **Fix-forward alone is not a recovery.** A new release is the step *after* this procedure, not a
  substitute for it.

## What the deploy did, in order

The plan runs (`src/l9_deploy/planning/planner.py:201-232`):

| # | Step | Effect on EIE's state | Evidence |
|---|---|---|---|
| 1 | `verify`, `configure`, `conformance` | host configuration only | `engine.py:381-393` |
| 2 | `backup` | `pg_dump` of `enrich` to `/srv/l9/backups/enrichment-inference-engine/production/<request_id>.sql.gz`, plus `.sha256`; verified, or the deploy aborts | `.l9/deployment.yaml` `backup`; `engine.py:394-416` |
| 3 | `pull`, `render` | image pulled; `compose.yaml` rewritten | `engine.py:417-442` |
| 4 | `migration` | `alembic upgrade head` with the release image, **before** the container starts | `.l9/deployment.yaml` `migrations`; `engine.py:443-449`; l9-deploy `src/l9_deploy/execution/migrations.py:28-52` |
| 5 | `deploy` | `enrichment-inference-engine-app-1` started; its entrypoint runs `alembic upgrade head` again (a no-op), then serves and writes | `engine.py:450-460`; `.l9/deployment.yaml` `migrations` |
| 6 | `health`, `promote`, `cleanup` | runtime state written only at `promote` | `engine.py:461-546` |

Alembic runs every pending revision inside one transaction (`migrations/env.py:46-62`), and
PostgreSQL DDL is transactional. So a `migration` step that **failed** leaves the schema as it was.
A `migration` step that **passed** leaves it upgraded.

Since l9-deploy ADR 0026 a `bootstrap` step runs between steps 1 and 2. It creates the role `enrich`
and the empty database `enrich` when they are absent, and changes neither when they exist. `enrich`
owns that database but is not a superuser and cannot create databases.

## Step 1. Read the FAIL receipt (no host access)

Download the artifact `deployment-receipts-<run id>` from the failed **Deploy Dispatch** run in
Quantum-L9/l9-deploy. Deploy Dispatch uploads it even when the deploy fails (l9-deploy
`.github/workflows/deploy-dispatch.yml:265-271`). The receipt is `receipts/latest/deployment.json`
in that artifact, with the ledger copy under `receipts/ledger/`.

Record:

- `request_id`. It names the dump file.
- `status`. Must be `FAIL`.
- The `steps` list. Each completed step appears once, with `step_id`, `kind` and status `PASS`
  (`engine.py:548`). The last entry is `transaction-failure`, whose `details.error` is the error
  (`engine.py:659-668`). The failing step is the first plan step **not** listed as PASS.

Then decide:

| Receipt shows | Database touched by this deploy? | Do |
|---|---|---|
| no `backup` PASS | No: at most `bootstrap` ran after `conformance`, and no release container was started | Nothing to recover; stop |
| `backup` PASS, no `migration` PASS, no `deploy` PASS | No: a failed upgrade rolled back | Step 2 only if a container exists; Step 5 to confirm; no restore |
| `migration` PASS (with or without `deploy`) | **Yes** | Steps 2 to 5 |
| `promote` PASS | The candidate is the current release | Out of scope here: l9-deploy's Backup workflows now work against it; decide with the operator |

## Step 2. Stop and remove the candidate container (protected-host action)

l9-deploy has no teardown capability (Gate runbook, section 6.4: no CLI command, Compose helper or
workflow stops a release; `ansible/playbooks/decommission.yml:21-28` stops every project on the host
and must not be used). The operator, on C2, under explicit approval:

```bash
docker inspect --format '{{.Config.Image}} {{.Image}}' enrichment-inference-engine-app-1   # record for the incident
docker stop --time 30 enrichment-inference-engine-app-1    # .l9/deployment.yaml runtime.stop_grace_seconds
docker rm enrichment-inference-engine-app-1
```

The container must be gone before Step 4: otherwise it keeps writing to `enrich` while the database
is restored. Leave `enrichment-inference-engine-postgres`, `enrichment-inference-engine-redis`, their volumes and the network `l9-runtime` alone.

## Step 3. Locate and verify the dump (protected-host action)

```bash
f=/srv/l9/backups/enrichment-inference-engine/production/<request_id>.sql.gz
/usr/local/sbin/l9-backup-verify "$f"
```

- **Name the file by `request_id`.** The contract's own `verify_command` and
  `restore_test_command` pick the *newest* `*.sql.gz`. Name the file explicitly instead, so a later
  dump cannot be mistaken for this one.
- **What `l9-backup-verify` checks.** It is the same command both of those run.
  It requires a non-empty file, `sha256sum --check "$f.sha256"` against the digest the backup
  wrote, and `gzip -t` (l9-deploy `ansible/roles/backup_agent/files/l9-backup-verify:14-17`).
- **Completeness.** Confirm the dump finished, as the backup did when it was written:
  `gzip -dc "$f" | tail -n 5 | grep -q 'PostgreSQL database dump complete'`.
- **Recommended: rehearse the restore** on an isolated copy. Run `restore_test_command`
  (`.l9/deployment.yaml` `backup`) with `f` set to this file instead of the newest. It loads the
  dump into a network-less `postgres:16` container and removes it. On a true first adoption the dump can
  be of an empty database. Its `convergence_runs` check then fails by design, and only the load
  matters.

Any failure here stops the procedure. Do not restore an unverified dump.

## Step 4. Restore the dump into `enrichment-inference-engine-postgres` (protected-host action)

The dump is plain SQL taken with `--no-owner --no-privileges` and **without** `--clean`
(`.l9/deployment.yaml` `backup.command`). So it must be loaded into an empty database. Keep the
failed database for incident evidence by renaming it, not dropping it.

**Who runs what.** The contract's container keeps the image's own superuser, `postgres`, and
l9-deploy's bootstrap creates `enrich` as an ordinary role that owns the database `enrich`. So
`postgres` renames, creates and drops databases, and `enrich` loads the dump and owns what it
loads. Both connect through the container's local socket, which needs no password.

**Precondition.** Confirm it. If this prints anything but `t|enrich`, stop: the container was not
provisioned by the contract, and the operator who provisioned it decides.

```bash
docker exec enrichment-inference-engine-postgres psql -U postgres -d postgres -tAc \
  "select (select rolsuper from pg_roles where rolname = 'postgres'), pg_get_userbyid(datdba) from pg_database where datname = 'enrich'"
```

Then, with the container from Step 2 gone, run the block as one unit. The commands are joined with
`&&`, so a failed rename stops everything before `CREATE DATABASE` or the load can touch the original
`enrich`. Do not replace that with `set -e`: bash ignores it inside `( … ) && … || …`.

```bash
ts=$(date -u +%Y%m%d%H%M)
(
  set -uo pipefail
  test -s "$f" &&
  docker exec enrichment-inference-engine-postgres psql -v ON_ERROR_STOP=1 -U postgres -d postgres \
    -c "ALTER DATABASE enrich RENAME TO enrich_failed_${ts}" &&
  docker exec enrichment-inference-engine-postgres psql -v ON_ERROR_STOP=1 -U postgres -d postgres \
    -c "CREATE DATABASE enrich OWNER enrich" &&
  gzip -dc "$f" | docker exec -i enrichment-inference-engine-postgres psql -v ON_ERROR_STOP=1 -q -U enrich -d enrich >/dev/null
) && echo "RESTORED: failed database kept as enrich_failed_${ts}" \
  || echo "STOPPED: see the first error above"
```

Only `RESTORED` means the load completed. On `STOPPED`, list the databases before acting, to see
which statement failed:

```bash
docker exec enrichment-inference-engine-postgres psql -U postgres -d postgres -tAc "select datname from pg_database where datname like 'enrich%'"
```

- Only `enrich`: the dump file is missing or the rename failed, and nothing changed.
- `enrich_failed_${ts}` and no `enrich`: the create failed. Rename it back with the second command
  under "If the load fails".
- Both: the load failed. Use the recovery below.

- **The load line** is the restore test's (`.l9/deployment.yaml` `backup.restore_test_command`) with
  the target changed from the throwaway container's `postgres` database to the live `enrich`. It
  runs through the container's local socket, so no credential is on any command line.
- **If the rename fails** because sessions are still connected, find them with the query below. Do
  not terminate them blindly: a connection still open means something besides the removed container
  uses `enrich`, and the operator decides.

  ```bash
  docker exec enrichment-inference-engine-postgres psql -U postgres -d postgres -c "select pid, usename, application_name, client_addr from pg_stat_activity where datname = 'enrich'"
  ```

- **If the load fails** (`ON_ERROR_STOP`), the new `enrich` is partial. To get back to the state
  before Step 4, in the same shell so `ts` is still set:

  ```bash
  docker exec enrichment-inference-engine-postgres psql -v ON_ERROR_STOP=1 -U postgres -d postgres -c "DROP DATABASE enrich"
  docker exec enrichment-inference-engine-postgres psql -v ON_ERROR_STOP=1 -U postgres -d postgres -c "ALTER DATABASE enrich_failed_${ts} RENAME TO enrich"
  ```

- `enrich_failed_${ts}` is dropped only after the incident closes, by the operator.

## Step 5. Confirm the Alembic state

Read the revision the dump recorded, then the revision the database now reports:

```bash
gzip -dc "$f" | sed -n '/^COPY public.alembic_version/,/^\\\./p'
docker exec enrichment-inference-engine-postgres psql -U enrich -d enrich -tAc "select version_num from alembic_version"
```

They must match:

- **The dump has an `alembic_version` row.** The query must print exactly that `version_num`.
- **The dump has no `alembic_version` table** (a first adoption against an empty database). The
  query must fail with `relation "alembic_version" does not exist`, and
  `select count(*) from information_schema.tables where table_schema = 'public'` must print `0`.
- **On the no-restore paths of Step 1**, run the same query to confirm the failed migration left
  the revision unchanged.

Anything else, stop: the database is not in its pre-deploy state.

## Step 6. Evidence, then the forward path

Record under the incident:

- the FAIL receipt (`request_id`, run id);
- the operator;
- the outputs of Steps 2 to 5;
- the dump's `sha256` line;
- the name `enrich_failed_${ts}`.

Never record `runtime.env` contents or `DATABASE_URL`.

Release again only after the cause is fixed. Use a new request through **L9 Release** or l9-deploy
**deploy-manual.yml** (Gate runbook, section 5). The target is still a first adoption, so its
pre-deploy backup is taken again, and this runbook applies again if that deploy fails.

## Which steps need whom

| Step | Who | Existing workflow that can run it |
|---|---|---|
| 1. Read the FAIL receipt | anyone with read access to l9-deploy Actions | Deploy Dispatch's own artifact |
| 2. Teardown | operator, protected-host action | none (no l9-deploy teardown exists) |
| 3. Verify the dump | operator, protected-host action | none on a failed first deploy (Backup Verification needs a running release) |
| 4. Restore into `enrichment-inference-engine-postgres` | operator, protected-host action | none (l9-deploy restores only into an isolated container) |
| 5. Alembic state | operator, protected-host action | none |
| 6. Forward release | release owner (dispatching it is the approval; l9-deploy ADR 0010) | L9 Release / deploy-manual.yml |

A sanctioned l9-deploy teardown and live-restore action have been requested from l9-deploy's owner
through the campaign CTO (lane A4-RECOVERY). When they ship, Steps 2 to 4 move to them, and this
runbook is updated to name them.

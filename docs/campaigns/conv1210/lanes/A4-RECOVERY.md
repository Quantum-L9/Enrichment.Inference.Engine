# Lane A4-RECOVERY — first-deployment teardown and recovery procedure; correct the Gate rollback runbook (campaign conv1210)

Brief-Kind: builder

## CONTEXT

Founder decision A4 (2026-12-11, relayed verbatim by the master CTO, §8):
"Prepare the minimal sanctioned first-deployment teardown and recovery procedure. Correct inaccurate
rollback documentation. Reuse existing deployment, backup and restore capabilities. Do not accept
fix-forward as the sole recovery strategy for an unqualified first production deployment."

Read-only evidence gathered by the CTO (Quantum-L9/l9-deploy @ main):

**Automatic rollback needs a previous release.**

- `src/l9_deploy/execution/engine.py:591` runs rollback only when `sealed_previous is not None`; on a
  first deploy it is None (`:346-347`).
- `src/l9_deploy/execution/rollback.py:79-80` blocks automatic rollback for the same reason.
- The manual Rollback workflow is blocked too: `src/l9_deploy/cli.py:288-290`,
  `docs/runbooks/rollback.md:20-24`.

**A failed first deploy leaves state behind.**

- It only removes the candidate release directory: `engine.py:635-639`, `releases.py:227-234`.
- The container started by `compose up` (`engine.py:450-459`) keeps running, and `compose.yaml`
  stays rewritten (`:439-441`).
- A FAIL receipt is published (`:646-670`).
- No sanctioned teardown exists; ad-hoc compose is forbidden (`rollback.md:15`).

**EIE data state.**

- A pre-deploy `pg_dump` runs to `/srv/l9/backups/{project}/{environment}/{request_id}.sql.gz` and is
  verified (EIE `.l9/deployment.yaml:162-186`, l9-deploy `engine.py:402-416`).
- `alembic upgrade head` then runs before the container starts (EIE `:106-114`);
  `rollback_safe: false` (`:115-116`).
- The existing restore capability is only an isolated test: `restore_test_command` (EIE
  `:187-205`), l9-deploy `docs/runbooks/restore.md:14-20`.

**Gate's runbook is wrong.** `Constellation.Gate/docs/runbooks/l9-deploy-go-live.md:357-362` lists
"First deploy" under manual rollback through the Rollback workflow, which cannot run on a first
deploy.

## SCOPE

Write:

- Quantum-L9/Constellation.Gate `docs/runbooks/l9-deploy-go-live.md`, the rollback section only;
- Quantum-L9/Enrichment.Inference.Engine: one runbook file for the first-deploy recovery, at its
  existing runbooks location;
- the lane spec in each repo.

Read-only: Quantum-L9/l9-deploy, CEG.

Non-goals:

- No change to l9-deploy, Core or any workflow.
- No new architecture.
- No host access, deploy or restore execution.
- No secrets.

If the procedure needs a capability l9-deploy lacks (for example a sanctioned teardown or a live
restore action), do NOT build it. Write the exact minimal glue (file, function, input contract) into
a CTO-QUESTION, so the CTO can route it to l9-deploy's owner.

Stacking base: origin/main of each repo. One PR per repo is allowed for this lane: Gate PR plus EIE
PR.

## SPEC

Spec file: `docs/campaigns/conv1210/lanes/A4-RECOVERY.md` in each repo (this brief, copied in as the
first commit).

- **R1. Gate runbook correction.**
  - Replace the inaccurate "First deploy → Rollback workflow" guidance at go-live.md:357-362.
  - State the real behaviour, with the l9-deploy file:line above: no automatic or manual rollback on
    a first adoption, and what a failed first deploy leaves behind.
  - Then give the first-deploy recovery procedure for Gate, CEG and EIE, in order. Each step must
    name the EXISTING capability it uses: l9-deploy workflow name and inputs, Backup / Backup
    Verification workflows, receipts.
- **R2. Teardown.**
  - Describe the minimal sanctioned teardown of a failed first-deploy container through existing
    l9-deploy mechanisms, if one exists. Search the l9-deploy CLI and workflows (deploy-manual,
    rollback, any `down`/`remove`/`retire` action) and cite file:line.
  - If none exists, the runbook says so explicitly, names the operator-reserved fallback
    ("protected-host action under C1 rules"), and the CTO-QUESTION carries the proposed l9-deploy
    glue.
- **R3. EIE recovery.** A runbook giving the exact restore of the verified pre-deploy dump
  `{request_id}.sql.gz` into `eie-postgres`:
  - how to locate the dump from the FAIL receipt;
  - verifying it the same way `l9-backup-verify` does;
  - the restore command, modelled on `restore_test_command` but targeting the live database;
  - Alembic state confirmation afterwards.
  - Mark which steps need a protected-host operator action and which existing workflow can run them.
- **R4. CEG and Gate recovery.**
  - CEG: no migration, so the graph is untouched; the Neo4j backup block covers data loss.
  - Gate: stateless.
  - One paragraph each, with deployment.yaml file:line.
- **R5.** Docs-only CI green on both PRs; both PRs mergeable clean.

## PUBLISH

Scoped commits, then `l4_local.py authorize-release`, then (as a separate call)
`PR_REMEDIATE=0 make pr`, per repo. Write a ready-to-merge CTO-STATUS line per PR with its head, then
an idle line.

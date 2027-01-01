# Lane EIE-RELEASE-NEXT (campaign L9-DOMAIN-OPERATIONALIZATION-01)

- Repository: Quantum-L9/Enrichment.Inference.Engine. Started from `main` at
  `fdb6a6567877c406eebe1a806d590f7a90e86e77` (2027-01-01); `main` at `037c50fe` (#675) was merged in later. That one changes
  no served code. It states two settings in the deployment contract that leave everything as it is.
- Live in production before this release: 3.2.0, commit `0627a23b7ba99fcc6f6b41490dff2b3efa5e48a6`, with
  cartridge 0.6.5. Staging has never received this service.

## Objective

Prepare release 3.3.0: everything on `main` since 3.2.0, without serving PlasticOS cartridge 0.6.6.

## Acceptance criteria

| # | Criterion | Shown by |
|---|---|---|
| 1 | The version is 3.3.0 in every place that states it, with a dated changelog section | the release trial; `git grep "3\.2\.0"` finds only history |
| 2 | Cartridge 0.6.5 is served, byte for byte the revision 3.2.0 serves | `domains/plasticos/current.json`; `tests/contracts/test_plasticos_publication.py` |
| 3 | 0.6.6 stays in the repository and stays tested | `tests/contracts/plasticos_unserved.py` and the tests that read it |
| 4 | 0.6.5 differs from CEG's pack only in what production already differs in | `test_the_served_cartridge_lacks_only_the_four_line_bounds_of_cegs_pack` |
| 5 | A consumer that sends what it sends today gets the same answers | the comparison below |
| 6 | New EIE works with the CEG that runs now and with the next one, and so does old EIE | the live seam, below |

## Why 0.6.6 is not served

EIE serves one version. A request pinned to 0.6.5 is refused once 0.6.6 is served, so the consumer would have to
change at the same moment. The conditions for 0.6.6 stand in `CHANGELOG.md` under Unreleased; who may set a tier is
one of them and is still to be decided.

## What was run, 2027-01-01

**The live seam** (Constellation.Gate 1.6.1, `tests/e2e/seam`, configuration `default`, local containers): 136 tests each.

| EIE | CEG | Result |
|---|---|---|
| 3.2.0 | 2.8.0 `411616ea` | passed |
| `main`, 0.6.5 served | 2.8.0 `411616ea` | passed |
| `main`, 0.6.6 served | 2.8.0 `411616ea` | passed |
| 3.2.0 | `main` `e15eb070`, PlasticOS pack 1.11.1 | passed |
| `main`, 0.6.5 served | `main` `e15eb070`, PlasticOS pack 1.11.1 | passed |
| this release, `f4a29509` | 2.8.0 `411616ea` | passed |
| this release, `f4a29509` | `main` `5c07ed78`, later the same night | passed |
| 3.2.0 | `main` `5c07ed78` | passed |

So either of the two may be released first.

**The same requests to 3.2.0 and to this release.** Nine converge requests of the production consumer's shape (v1, and v2
pinned to 0.6.5 and to 0.6.6), each with three sets of scripted provider replies: 27 answers. Form, values, provider
calls and graph writes are equal; only the order of names in one list varies from run to run. With 0.6.6 served instead,
each request pinned to 0.6.5 is refused.

The code of `enrichment-sweep`, `enrichment-sweep-results` and `observed-association-ingest` did not change since 3.2.0,
apart from the converge loop the sweep uses. `outcomes` is answered by CEG, not by EIE.

**The deployment and the way back, with images.** The image 3.2.0 that production runs, and one of this release, ran on
one machine with production's contract: its environment settings, its own PostgreSQL and Redis, and the contract's own
commands for bootstrap, backup, restore test, migration and probes. The keys were made for the run, and there was no
telemetry collector and no Gate.

| Step | Result |
|---|---|
| 3.2.0 starts and stores a row | every probe passes |
| Backup, its check and the restore test | pass |
| Migration with 3.3.0 | 0 steps, schema stays `010` |
| 3.3.0 starts, reads that row and stores one | every probe passes, ready after 8 s |
| 3.2.0 starts again on the same database, with no database step | every probe passes, ready after 8 s; it reads both rows and stores a third |

The image of this release was the one `main` published, with this branch's files in it; the dependencies are the same.
The live seam did the same at code level: 136 tests with 3.3.0, then 136 with 3.2.0 on the database it left.

**Not run:** a real provider call, a deployed environment, and the consumer itself. The image the release workflow builds
does not exist before the release.

## Run sheet

A merge releases and deploys nothing. Each step is started on purpose and waits for the one before.

The served cartridge 0.6.5 lacks four limits that CEG's pack states for a line: `mfi_min`, `mfi_max`, `density_min` and
`density_max`. A caller sees no change from 3.2.0: research neither asks for them nor returns them, and EIE sends no
research result to the graph.

Production comes directly, without staging: staging cannot run this service yet (below). The rehearsal above stands in its
place. The whole takes about 20 minutes.

1. **Before.** Note what Gate and the telemetry say of this service: version, requests and failures in the last hour.
2. **Merge, then release** (about 7 minutes). Take this pull request out of draft, merge it, and start the release for this
   repository at once: it releases the tip of `main`. It ends with the tag `v3.3.0` and a GitHub release. It deploys nothing.
3. **Deploy** (about 9 minutes). Dispatch `L9 Release` on the tag with `production`. That is the decision to deploy: no
   approval follows, and nothing is started for staging.

   ```bash
   gh api -X POST repos/Quantum-L9/Enrichment.Inference.Engine/actions/workflows/l9-release.yml/dispatches \
     -f ref=v3.3.0 -f "inputs[environment]=production"
   ```

   `l9-deploy` runs, in this order: bootstrap, **backup with its check**, pull, migration, start, probes, promotion. A failed
   backup stops it before anything changes. A failed probe puts 3.2.0 back.
4. **Note the way back at once:** the run id and the `plan_digest` from the artifact `deployment-receipts-<run id>`.
   `previous_release` in it must name `0627a23b`, which is 3.2.0.
5. **After.**

   ```bash
   make -C "$HOME/.cursor-governance" release WS="$PWD" DEPLOY_RESULT=v3.3.0 WAIT=1   # DEPLOYED, version 3.3.0
   curl -s https://gate.quantumaipartners.com/v1/ready   # converge, enrich, enrich-and-sync, graph-inference-result: routable
   ```

   Gate asks for the service's readiness about every 20 s, so the four actions can be away for that long after the start.
   Then compare requests and failures of the first hour with step 1, and read one answer to a real request when one comes.

**Staging** has never received this service, and its secret store is not known to be complete. Each name below has to be
there first; `l9-deploy` does not check for a missing one before it starts.

| Names the store must hold | When it is missing (each tried on its own, same local setup) |
|---|---|
| `DATABASE_URL` | The bootstrap refuses, before the backup and the migration. It also refuses an address of another server, so a staging release cannot migrate production's database. |
| `L9_SIGNING_ALGORITHM`, `L9_SIGNING_PRIVATE_KEY`, `L9_GATE_SIGNING_KEY_IDS`, `L9_VERIFYING_KEYS_JSON` | The migration has run. The service refuses to start. |
| `REDIS_URL`, `GATE_URL`, `GATE_INTERNAL_URL` | The migration has run. A service probe refuses the release and names the setting. |
| `PERPLEXITY_API_KEY` | The migration has run. The readiness probe refuses the release. |
| **`L9_ENVIRONMENT`, `L9_SIGNING_KEY_ID`, `L9_VERIFYING_KEY_ALGORITHMS_JSON`** | **Nothing notices: the service starts and every probe passes.** Check these three by hand, then with a signed request through Gate. |

A first deployment that fails leaves that environment's database and Redis containers with their volumes, perhaps the
tables and a backup, and the stopped service. Production shares none of it. Complete the store and deploy again;
`l9-deploy`'s First-Deploy Recovery removes the stopped service and can restore the backup.

## Going back

- There is no database migration between 3.2.0 and 3.3.0, so 3.2.0 runs on the database 3.3.0 leaves.
- A deployment that fails its probes puts 3.2.0 back by itself (`automatic_rollback`).
- By hand, as a decision: `l9-deploy`'s `Rollback` with the environment, the run id and the plan digest of step 4. It restores
  the release that ran before: 3.2.0, image
  `sha256:9def5226b08f1167fdd690b81d5943a608bf7e1ffd62b694438cf899b2140029`.

  ```bash
  gh api -X POST repos/Quantum-L9/l9-deploy/actions/workflows/rollback.yml/dispatches -f ref=main \
    -f "inputs[environment]=production" -f "inputs[deployment-run-id]=<run of step 4>" \
    -f "inputs[expected-plan-digest]=<plan_digest of step 4>" -f "inputs[incident-id]=eie-330"
  ```
- Never run an old deployment again to go back.
- A first deployment to staging has no release before it, so there is nothing to roll back to there.

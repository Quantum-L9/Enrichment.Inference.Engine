# Lane EIE-RELEASE-NEXT (campaign L9-DOMAIN-OPERATIONALIZATION-01)

- Repository: Quantum-L9/Enrichment.Inference.Engine. Base: `main` at
  `fdb6a6567877c406eebe1a806d590f7a90e86e77` (2027-01-01).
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

So either of the two may be released first.

**The same requests to 3.2.0 and to this release.** Nine converge requests of the production consumer's shape (v1, and v2
pinned to 0.6.5 and to 0.6.6), each with three sets of scripted provider replies: 27 answers. Form, values, provider
calls and graph writes are equal; only the order of names in one list varies from run to run. With 0.6.6 served instead,
each request pinned to 0.6.5 is refused.

The code of `enrichment-sweep`, `enrichment-sweep-results` and `observed-association-ingest` did not change since 3.2.0,
apart from the converge loop the sweep uses. `outcomes` is answered by CEG, not by EIE.

**Not run:** a real provider call, a deployed environment, and the consumer itself.

## Deploying and going back

- A merge releases and deploys nothing. The release is started for this repository; then `L9 Release` is dispatched on
  the tag, once for `staging` and once for `production`.
- The deployment takes a database backup, checks it and restores it into a separate container before the new version starts.
- There is no database migration between 3.2.0 and 3.3.0, so 3.2.0 runs on the database 3.3.0 leaves.
- `l9-deploy`'s `Rollback` restores the release that ran before: 3.2.0, image
  `sha256:9def5226b08f1167fdd690b81d5943a608bf7e1ffd62b694438cf899b2140029`.
- A first deployment to staging has no release before it, so there is nothing to roll back to there.

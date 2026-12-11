# Lane RETIRE-EIE — retire bespoke release/deploy workflows in EIE (campaign conv1210)

Brief-Kind: builder

## CONTEXT

Founder directive (2026-12-11, relayed by the master): "No bespoke deployment
pipelines where the centralized machinery already satisfies the requirements."
Master ruling: GO for workflow retirement; protected files are HELD.

Centralized path in Quantum-L9/Enrichment.Inference.Engine:

- Core release engine via the l9-repo-template Release schedule, which produced
  v3.0.0 (run 48480391456).
- `.github/workflows/l9-release.yml`, which dispatches `l9.release.requested.v2`
  to l9-deploy.
- `.l9/deployment.yaml` (l9.deployment-profile/v2).

## SCOPE

Write, Quantum-L9/Enrichment.Inference.Engine:

- delete `.github/workflows/k8s-deploy.yml`;
- delete `.github/workflows/release.yml` (the legacy release path);
- delete `.github/workflows/release-drafter.yml`, plus its config
  (`.github/release-drafter.yml`) if present;
- deploy-path docs that point at k8s, Helm, kustomize or compose, so they point
  only at l9-deploy;
- the lane spec.

HELD — do NOT edit or delete (rule 93 protected, needs a human APPROVED):
`docker-compose*.yml`, `Dockerfile*`, and the Helm chart / kustomize trees,
including `values.yaml` and `base/deployment.yaml`.

Read-only: Quantum-L9/l9-ci-core, Quantum-L9/l9-repo-template,
Quantum-L9/l9-deploy.

Non-goals:

- no change to docker-build.yml or l9-release.yml;
- no deleting GitHub Releases or tags;
- no re-publish of v3.0.0.

Stacking base: origin/main. Fresh worktree or fresh clone.

## SPEC

- **T1. Coverage proof (PR body).** For each retired workflow (k8s-deploy,
  release, release-drafter), list every job and its function, and name the
  centralized capability that covers it, with file:line:
  - Core `tools/l9_release`: version, changelog, tag, GitHub Release,
    wheel/sdist/SHA256SUMS;
  - docker-build.yml, kept: image;
  - l9-release.yml → l9-deploy: deploy.

  In particular, check whether `release.yml` does anything the Core engine does
  not, for example a PyPI or package publish, or signing. Any uncovered function
  is a CTO-QUESTION before deletion.
- **T2. Workflow removal.** Delete the files. Confirm that nothing `uses:` them
  or depends on them via `workflow_run`, and that no required status check names
  their jobs (`gh api repos/Quantum-L9/Enrichment.Inference.Engine/branches/main/protection/required_status_checks`
  if readable, else UNKNOWN).
- **T3. Docs.** Update only the deploy-path wording so it names l9-deploy as the
  sole deploy path.
- **T4. HELD diff, prepared only.** Put in the PR body, under "HELD: protected
  removal diff (needs APPROVED)", the exact `git rm` list and diff that would
  remove the Helm chart and kustomize trees, plus any compose file used as a
  production deploy path, and their doc references. Do NOT commit it. Note that
  this also retires the D15 stale hmac config, which lives in `values.yaml:72`
  and `base/deployment.yaml:65-69`.
- **T5.** Required CI is green at the PR head and the PR is mergeable clean.

## PUBLISH

Scoped commits, then `l4_local.py authorize-release`, then (as a separate call)
`PR_REMEDIATE=0 make pr`. Write a ready-to-merge CTO-STATUS line with the PR and
head, then an idle line. Follow the dirty-tree recovery procedure; never use
bypass flags.

## Lane decisions (builder)

- `tests/unit/test_deployment_topology.py` executed the k8s-deploy.yml
  "Enforce Single-Replica Topology" step verbatim (EIE-POST-F002). With the
  workflow deleted those tests have no subject. Their invariant — the deploy
  path cannot run more than one EIE process while `GraphReturnChannel` is
  process-local — is re-pinned on the sole remaining deploy path,
  `.l9/deployment.yaml`, instead of being dropped. The Helm/kustomize topology
  tests in the same file stay: those trees are HELD.

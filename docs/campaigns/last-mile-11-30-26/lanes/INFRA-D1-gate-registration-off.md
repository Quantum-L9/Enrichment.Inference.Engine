# Lane INFRA-D1 + DEPLOY-PROFILE — Gate registration off and release-profile corrections

- Implements: DG4a ([`../DECISIONS.md`](../DECISIONS.md) line 38) and
  decision DEPLOY-PROFILE (option 1)
- Status: PR open (#482)
- Merge method: squash, off `main`, not stacked

## Objective

DG4a: Gate serves a static registry and refuses `/v1/admin/register` in
staging/prod, so EIE runs `GATE_REGISTRATION_ENABLED=false` there. The deploy
profile `.l9/deployment.yaml` still sets it to `"true"`. Set it to `"false"`.

DEPLOY-PROFILE: name every Infisical-sourced signing value in the profile
comment, release `Dockerfile.prod` rather than the dev `Dockerfile`, and
record that the l9-deploy pre-start migration is the sanctioned production
schema step.

## Approvals

Owner, verbatim, 2026-12-02 (relayed by the master to the EIE CTO):

> approve the .l9/deployment.yaml change

Owner, verbatim, 2026-12-02, DEPLOY-PROFILE option 1 (relayed by the master):

> 1

## The four edits

1. (D1) `.l9/deployment.yaml:54`: `GATE_REGISTRATION_ENABLED` `"true"` →
   `"false"`, with a DG4a comment line.
2. (i) `.l9/deployment.yaml` lines 43-47, comment only: the Infisical list
   names `L9_SIGNING_ALGORITHM (ed25519)`, `L9_SIGNING_PRIVATE_KEY`,
   `L9_VERIFYING_KEYS_JSON` and `L9_VERIFYING_KEY_ALGORITHMS_JSON` beside the
   values it already named.
3. (ii) `.github/workflows/l9-release.yml`: the release builds
   `Dockerfile.prod` instead of `Dockerfile`; the adjacent comment matches.
   Job names, triggers and permissions are unchanged.
4. (iii) `AGENTS.md`: one line appended at the end of §Forbidden Commands:
   the section binds agents; the l9-deploy pre_start migration after a
   verified backup is the sanctioned production schema step.

Known stale, not changed here (outside the approved lines): the
`.l9/deployment.yaml` migrations comment says the image entrypoint also runs
`alembic upgrade head`. After edit 3 that is false for the release image,
whose `Dockerfile.prod` runs uvicorn directly. Needs a follow-up approval.

## Edit 1 diff

`.l9/deployment.yaml`, the `environment` block, line 54:

```diff
-    GATE_REGISTRATION_ENABLED: "true"
+    # DG4a: Gate static registry; /v1/admin/register refused in staging/prod
+    GATE_REGISTRATION_ENABLED: "false"
```

The only other change in that file is edit 2, the lines 43-47 comment.

## Consequences

- The profile's `environment` block is environment-invariant (lines 43-47 of
  the profile), so every target released from it stops self-registering,
  dev included.
- Gate's static registry entry for `enrichment-engine` (actions `converge`,
  `enrich`) must be deployed before any release starts from this profile.
- This is a file edit, not a deploy.

## Exclusive write paths

- `.l9/deployment.yaml` (line 54 plus its comment line; the lines 43-47
  comment)
- `.github/workflows/l9-release.yml` (the `dockerfile` input and its comment)
- `AGENTS.md` (one appended line in §Forbidden Commands)
- this file

Plus the `CHANGELOG.md` [Unreleased] → Changed entry. Not touched: any other
file under `.l9/`, `infra/` (`infra/k8s/**` is deferred, K8S-DEFER),
`Dockerfile`, `Dockerfile.prod` or compose files.

## Acceptance

- `git diff origin/main` touches only the lines above.
- No test reads `.l9/deployment.yaml` (`tests/unit/test_deployment_topology.py`
  reads only the kustomize and helm manifests), so no test changes.
- CI green; the auditor confirms the diff is exactly the four edits above in
  their approved paths, plus this file and the `CHANGELOG.md` entry.

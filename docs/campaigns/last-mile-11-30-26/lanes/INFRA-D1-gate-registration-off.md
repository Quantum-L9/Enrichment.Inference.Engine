# Lane INFRA-D1 — deploy profile turns Gate self-registration off

- Implements: DG4a ([`../DECISIONS.md`](../DECISIONS.md) line 38)
- Status: PR open
- Merge method: squash, off `main`, not stacked

## Objective

DG4a: Gate serves a static registry and refuses `/v1/admin/register` in
staging/prod, so EIE runs `GATE_REGISTRATION_ENABLED=false` there. The deploy
profile `.l9/deployment.yaml` still sets it to `"true"`. Set it to `"false"`.

## Approval

Owner, verbatim, 2026-12-02 (relayed by the master to the EIE CTO):

> approve the .l9/deployment.yaml change

## Exact diff

`.l9/deployment.yaml`, the `environment` block, line 54:

```diff
-    GATE_REGISTRATION_ENABLED: "true"
+    # DG4a: Gate static registry; /v1/admin/register refused in staging/prod
+    GATE_REGISTRATION_ENABLED: "false"
```

Nothing else in that file changes.

## Consequences

- The profile's `environment` block is environment-invariant (lines 43-47 of
  the profile), so every target released from it stops self-registering,
  dev included.
- Gate's static registry entry for `enrichment-engine` (actions `converge`,
  `enrich`) must be deployed before any release starts from this profile.
- This is a file edit, not a deploy.

## Exclusive write paths

- `.l9/deployment.yaml` (line 54 only, plus the comment line)
- `CHANGELOG.md` ([Unreleased] → Changed entry)
- this file

Not touched: any other file under `.l9/`, `infra/` (`infra/k8s/**` is
deferred, K8S-DEFER), Docker or compose files.

## Acceptance

- `git diff origin/main -- .l9/deployment.yaml` shows the one changed value
  line plus the one comment line.
- No test reads `.l9/deployment.yaml` (`tests/unit/test_deployment_topology.py`
  reads only the kustomize and helm manifests), so no test changes.
- CI green; the auditor confirms the diff is that one line.

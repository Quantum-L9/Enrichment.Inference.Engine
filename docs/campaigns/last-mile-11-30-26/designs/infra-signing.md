# Gate registration and response signing — answer and lane proposal (held)

Status: answer delivered to the master 2026-11-30; lane held for explicit
operator approval (M-HOLD-INFRA). Touches protected `infra/k8s/**`.

## Facts on `main` (2026-11-30)

- `GATE_REGISTRATION_ENABLED` defaults to `True` in EIE code
  (`app/core/config.py:84-92`; EIE-002 changed it from `False`). Every
  deployment file sets it true: `infra/k8s/kustomize/base/deployment.yaml:57`,
  `infra/k8s/kustomize/base/kustomization.yaml:35`,
  `infra/k8s/helm/enrichment-api/values.yaml:68`, `.env.example:108`. Health
  reports `disabled` when it is false (`app/main.py:301,350,526`).
- EIE signs with `L9_SIGNING_ALGORITHM=hmac-sha256` in every environment,
  under its own key ids, never Gate's: `enrichment-engine-prod` (kustomize
  base; helm `values.yaml:72-73`), `enrichment-engine-staging`
  (`values-staging.yaml:18`), `enrichment-engine-dev` (`values-dev.yaml:34`),
  `enrichment-engine-v1` (`.env.example:133-135`). In the dev example
  `L9_REQUIRE_SIGNATURE=false` and the key is empty.
- EIE's node name is `enrichment-engine` (`app/main.py:222`,
  `app/services/gate_client.py:88`); the SDK stamps
  `provenance.original_source_node` with it and refuses a mismatch
  (`constellation_node_sdk/gate/client.py:254`, `gate/policy.py:53-56`).

## Gap against Gate's requirements

Gate asks for `GATE_REGISTRATION_ENABLED=false` in staging and prod, and
ed25519 signing of every worker response under EIE's caller-policy key id.
Neither is met.

## Proposed lane (not dispatched)

Set `GATE_REGISTRATION_ENABLED=false` in the staging and prod overlays; switch
signing to ed25519 under EIE's Gate caller-policy key id. Requires explicit
operator approval for protected `infra/k8s/**` files, and ed25519 key material
provisioned by ops, never committed.

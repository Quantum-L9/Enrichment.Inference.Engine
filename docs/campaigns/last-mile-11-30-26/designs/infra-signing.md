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

## Route that replaces runtime registration

Turning registration off removes EIE's runtime-registered routes, so the
replacement must exist first. Per the Gate CTO (relayed by the master,
2026-11-30): EIE's internal URL and actions are carried in Gate's static
registry, node `enrichment-engine`, owner `eie`, health `/api/v1/health`.
Source: CTO-DIRECTIVE from the master, 2026-11-30 ~23:20Z, relaying the Gate
CTO. The canonical record belongs in the Cursor-Governance
[`MASTER_LEDGER.md`](https://github.com/Quantum-L9/Cursor-Governance/blob/main/docs/campaigns/last-mile-11-30-26/MASTER_LEDGER.md);
its decision id is DG4a (§6 Gate: "static registry; `/v1/admin/register`
refused in staging/prod; EIE/CEG run `GATE_REGISTRATION_ENABLED=false`"). Verify
the ledger entry and the route's action scope there before approving this lane.
The code default of `gate_registration_enabled` is not changed in this campaign
(M-L10-ANS); only the staging/prod overlays change, in this held lane.

- Owner of the replacement route: the Gate CTO (static registry entry for
  node `enrichment-engine`, covering at least the `converge` and `enrich`
  actions EIE registers today, `app/engines/orchestration_layer.py`).
- Precondition before this lane is approved: the master confirms the static
  registry entry is deployed in staging and prod with every action EIE
  registers.
- Rollout check, per environment, after the overlay change: `/v1/ready`
  returns 200 (not DEGRADED); one `converge` and one `enrich` call sent
  through Gate reach EIE (EIE logs the request id; Gate returns the node's
  answer, not a routing error). On failure, revert the overlay change.

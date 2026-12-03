# N9 Converge e2e: an ed25519 keyring Gate can boot with

Campaign: `eie-capability-realization` · Lane: N9 · the last red stage of the deep tier.

## Spec

- Gate boots in the converge e2e compose.
- The e2e tests run.
- No assertion is weakened.
- No private key is in any verifying map.

## Evidence

**Failure.** Deep rerun `47101731331` ran on `main` `2278351`. The catalog, integration, both seam passes and the image builds are green. "Run converge e2e" fails with `container l9e2e-gate exited (3)`. Gate's log reports:

```
ValidationError: GateSettings — L9_VERIFYING_KEY_ALGORITHMS_JSON names key ids not in L9_VERIFYING_KEYS_JSON: ['ceg-e2e', 'gate-e2e']
```

**Cause.** `tests/e2e/run_converge_e2e.sh` still built Gate's keyring the HMAC way. It wrote `{"eie-e2e": L9E2E_EIE_KEY, "odoo-e2e": <random hex>}`: EIE's private signing key as a verifying entry, and a random hex consumer secret.

The Gate rail at pin `9e4d943` is ed25519 (operator decision DGR5 = A). Its `compose.yml` declares `L9_VERIFYING_KEY_ALGORITHMS_JSON` for `gate-e2e`, `eie-e2e` and `ceg-e2e`, and `GateSettings.validate_verifying_key_declarations` refuses a declaration whose key id is not in the ring. The rail's `scripts/gen_env.sh` already emits one ed25519 keypair per identity:

- the public map `L9E2E_VERIFYING_KEYS_JSON` for `gate-e2e`, `eie-e2e` and `ceg-e2e`;
- the consumer pair `L9E2E_ODOO_KEY` and `L9E2E_ODOO_VERIFYING_KEY`.

The e2e client also signed `hmac-sha256` and "verified" Gate with Gate's private key `L9E2E_GATE_KEY`.

## Fix (EIE e2e harness only)

- **`run_converge_e2e.sh`** derives Gate's ring from the rail's public keys only: `{"eie-e2e": L9E2E_VERIFYING_KEYS_JSON["eie-e2e"], "odoo-e2e": L9E2E_ODOO_VERIFYING_KEY}`.
  - It no longer generates an odoo key; it uses the rail's ed25519 pair.
  - It stops before any container if a required variable is missing. The message names variables, never values.
  - It refuses a ring that contains any private value from the rail env.
- **`compose.converge.yml`** overrides `L9_VERIFYING_KEY_ALGORITHMS_JSON` to `{"eie-e2e": "ed25519", "odoo-e2e": "ed25519"}`, matching that ring. The caller policies are unchanged: `odoo-e2e` is the consumer for `converge`, and `eie-e2e` is the worker for `sync`.
- **`test_converge_through_gate.py`** loads keys only:
  - the client signs `ed25519` with `L9E2E_ODOO_KEY`;
  - it verifies Gate with Gate's **public** key `L9E2E_VERIFYING_KEYS_JSON["gate-e2e"]`, declared `ed25519`, because raw 32-byte keys are ambiguous to the SDK.
  - No assertion changed. The forgery fixtures are untouched.

**Why not the whole rail map plus `odoo-e2e`.** The brief suggested that ring, and I checked it against the pinned `GateSettings`. Gate is staging in this proof, and `validate_caller_policy_coverage` requires a caller policy for every verifying key id. The converge overlay gives policies only to `odoo-e2e` and `eie-e2e`, so the full map is refused with `missing: ['ceg-e2e', 'gate-e2e']`. Adding policies for identities this proof does not have would widen Gate's admissions. Narrowing the algorithm declarations to the two-identity ring keeps the overlay's stated design: exactly the EIE worker and the one admitted consumer. Gate's own replies are signed `gate-e2e` with `L9_SIGNING_KEY`, which needs no verifying entry.

## Local runs

- **GateSettings at the pin.** Pinned Gate source (`git archive 9e4d943`), pinned `gen_env.sh`, the patched ring-derivation block, and the rail's static registry, with Gate's `compose.yml` env plus the converge overlay:

  | Ring | Result |
  |---|---|
  | old (`main`) | REFUSED: `names key ids not in L9_VERIFYING_KEYS_JSON: ['ceg-e2e', 'gate-e2e']`, the CI failure |
  | rail map + `odoo-e2e`, rail declarations | REFUSED: `staging and prod require a caller policy … missing: ['ceg-e2e', 'gate-e2e']` |
  | this fix | BOOTS; ring `eie-e2e`, `odoo-e2e`, both public; no private value in it |

- **Client side.** `GateClientConfig` built from the derived env reports no admission problems. A packet signed `ed25519` with the rail's Gate key verifies with the public `gate-e2e` key the test now uses.
- The derived env file is written mode `600`. `bash -n` on the script, plus `ruff check` and `ruff format --check` on `tests/e2e`: PASS.
- **Live converge e2e: NOT RUN.** A Docker daemon is now available, but the `l9e2e/gate:local` and `l9e2e/eie:local` images are not built here, and the Constellation.Gate checkout in this container is not at pin `9e4d943`. The CTO runs `bash tests/e2e/run_converge_e2e.sh` on the rail.

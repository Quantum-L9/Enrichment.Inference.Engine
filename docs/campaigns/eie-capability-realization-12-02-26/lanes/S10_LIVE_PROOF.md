# Lane S10: bounded live sweep proof through the gate_loop rail

Campaign `eie-capability-realization`. Acceptance row S10
([`ACCEPTANCE.md`](../ACCEPTANCE.md) line 15): *Bounded live proof: a real
consumer retrieves results; actual spend is reconciled where available; the
operator-approved cap is respected.*

Status: **BLOCKED before any Perplexity request**. The live sweep has not run
and nothing has been spent. See [Evidence](#evidence).

## Specification

Operator limits (decisions D11 and D12):

| Limit | Setting |
|---|---|
| Model | `sonar` only: `PERPLEXITY_MODEL=sonar`, `L9_SONAR_MODEL_CLAMP=sonar` ([`app/core/sonar_clamp.py`](../../../../app/core/sonar_clamp.py), #522). `sonar-pro`, `sonar-reasoning`, `sonar-reasoning-pro` and `sonar-deep-research` are never used. |
| Search context | `low`: `L9_SONAR_CONTEXT_CLAMP=low` |
| Cap | $1 per tenant per UTC day: `L9_SWEEP_MAX_DAILY_BUDGET_USD=1`, and the request's `daily_budget_usd=1.0` |
| Reservation rate | `TOKEN_RATE_USD_PER_1K=0.0025` (sonar's output price), so a reservation never underprices a token |
| Records | At most 10 plasticos `Facility` candidates. Each is a real, publicly documented plastics recycling or processing facility, sent with `facility_id` and `name` only. No private individuals. |
| Environment | The gate_loop rail only, with the real provider. The sweep flag is on only inside the rail. |

Acceptance:

- **S10a**: every outbound request is `sonar`/`low`, with no `reasoning_effort`.
- Total spend by EIE's ledger is at most $1. When reservations exhaust the cap,
  the remaining candidates are skipped with a budget reason, and the skip is
  reported.
- The consumer (`odoo-gl`) pages the results back through Gate.
- Replaying the same idempotency key spends nothing new.
- A read from the other tenant (`synthneutral`) is refused.
- Spend is reconciled three ways: the ledger, the summed per-result `cost_usd`,
  and per-request tokens at sonar prices. Any gap is explained.
- Real invoice spend is **UNKNOWN**: no billing source is available.

## Run recipe (no secrets)

1. Workspace `W`: put `Enrichment.Inference.Engine` (origin/main, containing
   #522 and #523), `Constellation.Gate` (at 9e4d9431) and
   `Cognitive.Engine.Graphs` (at `CEG_REVISION` 8e90ef0d) side by side, all
   clean. Gate_SDK goes at `/home/user/quantum-l9/gate_sdk` (12a0f0e2), the
   default path in `scripts/vendor_gate_sdk.sh`. Copy the sandbox egress CA to
   `Constellation.Gate/constellation-gate/tests/e2e/docker/ca/ca-bundle.crt`.
2. Build the images:
   `L9_E2E_WORKSPACE=W L9_E2E_BUILD_DIR=<dir> bash Constellation.Gate/constellation-gate/tests/e2e/docker/scripts/build_images.sh {gate,ceg,eie}`.
3. Set the rail environment and run S03 first, on the deterministic provider at
   no cost:
   `GL_GATE_RAIL=W/Constellation.Gate/constellation-gate/tests/e2e/docker GL_CEG_REPO=W/Cognitive.Engine.Graphs GL_STATE_DIR=<state> L9E2E_CEG_PACK_ROOT=W/Cognitive.Engine.Graphs/tests/fixtures/test_only_packs python3 tests/e2e/gate_loop/rail.py run --profile ed25519 --cases sweep_consumer`.
   The stack stays up.
4. Egress (D12): run a one-run TCP relay on the `l9e2e_eie_data` gateway
   (172.20.0.1) port 43812. It forwards to the sandbox egress proxy's loopback
   port. Before going further, check that a container on that network reaches
   `https://api.perplexity.ai` through `http://172.20.0.1:43812`.
5. EIE live override, a compose file in the state directory. It never touches a
   tracked compose file. It applies to service `enrichment-engine` only and
   sets:
   - `L9_ENRICHMENT_PROVIDER=perplexity`
   - `PERPLEXITY_API_KEY=${PERPLEXITY_API_KEY:?}`
   - `PERPLEXITY_MODEL=sonar`
   - `L9_SONAR_MODEL_CLAMP=sonar`
   - `L9_SONAR_CONTEXT_CLAMP=low`
   - `L9_SWEEP_MAX_DAILY_BUDGET_USD=1`
   - `TOKEN_RATE_USD_PER_1K=0.0025`
   - `HTTPS_PROXY` / `https_proxy` pointing at the relay
   - `NO_PROXY` covering every rail hostname

   Recreate that service with
   `docker compose -p l9-constellation-e2e -f <rail compose.yml> -f tests/e2e/gate_loop/compose.gate_loop.yml -f <override> up -d --no-deps enrichment-engine`,
   with `run.env` loaded. The key is bound in-process with governance
   `ops/secrets/capability_bind.py` `bind()`, and passed only in that
   subprocess's environment.
6. The live driver is modelled on `probes/sweep_consumer_probe.py` and runs the
   way `driver/sweep_probe.sh` runs it. It acts as `odoo-gl` for tenant
   `plasticos`, node `Facility`, cartridge 0.6.3. Steps: submit, wait, page,
   replay, then the cross-tenant read from `synthneutral`.
7. Reconcile using four sources:
   - the sweep's budget block and skips;
   - the `sweep_budget_ledger` row for (plasticos, UTC day);
   - the sum of `enrichment_sweep_results.cost_usd`;
   - the per-request `perplexity_request_effective` log lines.
8. Tear down: kill the relay, run `rail.sh down`, and delete the override file.

## Budget arithmetic (from code at 8cd64131)

- Each candidate reserves
  `reservation_estimate = max_budget_tokens × rate / 1000` = 50 000 × 0.0025 /
  1000 = **$0.125**
  ([`app/engines/enrichment_sweep.py`](../../../../app/engines/enrichment_sweep.py)
  `reservation_estimate`).
- Candidates run in sequence, and each reservation is settled before the next
  one. Ten candidates fit under $1 only while actual spend stays below about
  $0.875 before the last reservation. Otherwise the remaining candidates skip
  with `budget_exhausted`.
- Actual cost is `tokens_used × 0.0025 / 1000` (`actual_cost`). A per-request
  provider fee, if Perplexity charges one, is not part of `tokens_used`, so the
  ledger would not include it. This is a known reconciliation gap, to be
  quantified once the run produces evidence.

## Evidence

| Step | Result |
|---|---|
| Images | Built from clean pins. Gate 9e4d9431 (`sha256:6c630060…`), EIE 8cd64131 (`sha256:bd142b54…`), CEG 8e90ef0d (`sha256:21ee0db8…`). SDK code digest 1.3.4 `08b78717…` in all three processes. |
| S03 deterministic | **PASS** (rail evidence stamp `20261203T174618Z-ed25519`, leak check clean, $0). |
| Key binding | `capability_bind.py --check PERPLEXITY_API_KEY`: bound, source infisical. The value was never read into this session. |
| Relay (step 4) | **BLOCKED**. The session's permission classifier refused to start the relay process (`[Unauthorized Access]`). |
| Live sweep, reconciliation | NOT RUN. Spend: $0. |

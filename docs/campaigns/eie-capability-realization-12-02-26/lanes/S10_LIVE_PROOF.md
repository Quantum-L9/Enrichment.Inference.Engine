# Lane S10: bounded live sweep proof through the gate_loop rail

Campaign `eie-capability-realization`. Acceptance row S10
([`ACCEPTANCE.md`](../ACCEPTANCE.md) line 15): *Bounded live proof: a real
consumer retrieves results; actual spend is reconciled where available; the
operator-approved cap is respected.*

Status: **PROVEN (2026-12-03, sweep `ff4b685bc26053b1aa30dcc453595fc9`)**.
Ten real plasticos facilities were enriched through Gate on the real
provider. All 107 effective Perplexity calls, and so every HTTP attempt they
made, were `sonar`/`low`. EIE's
ledger records **$0.244863** against the $1 cap, and the invoice amount is
UNKNOWN. Receipt:
[`receipts/s10/s10_live_receipt.json`](../receipts/s10/s10_live_receipt.json).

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
6. The live driver runs the S03 probe's consumer flow (`run`) and its pure
   verdict (`judge`), retargeted to plasticos. The probe pins its tenant, node,
   cartridge version and cross-tenant reader as module constants, and its JSON
   argument cannot change them. The driver therefore imports the probe and
   reassigns those constants before calling `run`. It acts as `odoo-gl` for
   tenant `plasticos`, node `Facility`, cartridge 0.6.3. Steps: submit, wait,
   page, replay with the same key, then read the plasticos sweep as
   `synthneutral`. The driver, `s10_driver.py` in the state directory, is:

   ```python
   import asyncio, json, os, sys
   sys.path.insert(0, "/gl/driver"); sys.path.insert(0, "/gl/probes")
   import sweep_consumer_probe as p

   p.TENANT, p.OTHER_TENANT, p.NODE, p.CARTRIDGE_VERSION = (
       "plasticos", "synthneutral", "Facility", "0.6.3")
   FACILITIES = [  # facility_id, name: identity only
       ("s10-f-01", "KW Plastics, Troy, Alabama"),
       ("s10-f-02", "Envision Plastics, Reidsville, North Carolina"),
       ("s10-f-03", "PureCycle Technologies Ironton Purification Facility, Ironton, Ohio"),
       ("s10-f-04", "Clear Path Recycling, Fayetteville, North Carolina"),
       ("s10-f-05", "rPlanet Earth, Vernon, California"),
       ("s10-f-06", "Unifi Repreve Bottle Processing Center, Yadkinville, North Carolina"),
       ("s10-f-07", "Phoenix Technologies International, Bowling Green, Ohio"),
       ("s10-f-08", "Evergreen Plastics, Clyde, Ohio"),
       ("s10-f-09", "Merlin Plastics, Delta, British Columbia"),
       ("s10-f-10", "Plastipak Clean Tech, Jackson Center, Ohio"),
   ]
   args = {
       "candidates": [{"entity_id": f, "node_label": "Facility",
                       "entity": {"facility_id": f, "name": n}} for f, n in FACILITIES],
       "daily_budget_usd": 1.0,
       "idempotency_key": os.environ["S10_KEY"],
       "timeout_s": 1500,
   }
   sys.stdout.write(json.dumps(asyncio.run(p.run(args)), default=str) + "\n")
   ```

   Launch it the way `driver/sweep_probe.sh` launches the probe: a
   `docker run --rm --network l9e2e_control` of `l9e2e/gate:local` with
   `run.env` loaded. Mount `driver/gate_loop_driver.py` at `/gl/driver/`,
   `probes/sweep_consumer_probe.py` at `/gl/probes/`, and this file. Pass the
   same `GL_*` key variables plus `S10_KEY` (a fresh label per run) through the
   environment, and use `--entrypoint python ... /gl/s10_driver.py`.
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

Machine form:
[`receipts/s10/s10_live_receipt.json`](../receipts/s10/s10_live_receipt.json).
It contains no key material and no proxy credentials.

### Setup

| Step | Result |
|---|---|
| Images | Built from clean pins: Gate 9e4d9431 (`sha256:6c630060…`), EIE 8cd64131 (`sha256:bd142b54…`), CEG 8e90ef0d (`sha256:21ee0db8…`). SDK code digest 1.3.4 `08b78717…` in all three processes. |
| S03 deterministic | **PASS** twice, before and after a container restart (`20261203T174618Z-ed25519`, `20261203T182815Z-ed25519`). Leak check clean, $0. |
| Key binding | `capability_bind.py --check PERPLEXITY_API_KEY`: bound, source infisical. The value was bound in-process and passed only in the compose subprocess's environment. It was never printed or written to a file. |
| Relay | The first attempt was refused by the session's permission classifier. The operator then approved the relay in the executing session, for this run only. A container on `l9e2e_eie_data` reached `https://api.perplexity.ai/` through `172.20.0.1:43812` (HTTP 404 at the root, TLS OK). The relay carried 56 connections and was stopped right after the sweep. |
| EIE live settings | Read inside the recreated container: provider `perplexity`, model `sonar`, clamp `sonar`/`low`, cap 1.0, rate 0.0025, `max_budget_tokens` 50 000, key present. |
| Teardown | Relay stopped, `rail.sh down` run (containers and networks removed), override file deleted. |

### Sweep through Gate (consumer `odoo-gl`, tenant `plasticos`, node `Facility`)

| Check | Result |
|---|---|
| Submit | 10 accepted, 0 rejected |
| Completion | `completed` 18:33:24Z → 18:36:08Z. Stats `{"enriched": 10, "targets_dropped_undeclared": 160}`, 0 skips. |
| Paging | 1 page, 10 results. Each is `eie.converge.response/v2`, state `completed`, resolution `plasticos`/`Facility`/`0.6.3`, `cartridge_sha256` `55e337c9…` (non-null, equal to the EIE plasticos pack digest). |
| Replay, same key | Same answer as the submit. Exactly one sweep row exists for the key, and the ledger equals that sweep's summed cost, so the replay spent nothing. |
| Cross-tenant read (`synthneutral`) | Refused with `sweep_not_found` |
| S03 probe verdict, retargeted | **PASS**, no reasons |

### S10a: request shape

- 107 `perplexity_request_effective` lines, all `model=sonar`,
  `search_context_size=low`, `clamped=true`.
- The candidates' `variation_count` values sum to 107, so every converge
  variation is accounted for.
- 107 counts effective calls (one per `query_perplexity` call), not HTTP
  attempts. `_sync_call` retries a call on 429/500/502/503 and on non-provider
  exceptions, including transport timeouts, and logs no line per attempt. Each
  retry resends the same clamped payload, so S10a holds for every attempt. The
  line is written before `_sync_call` checks the deadline. One call was skipped
  at attempt 0 (`provider_attempt_skipped_deadline`, 18:35:02Z) and sent nothing
  over HTTP.
- **The number of HTTP attempts is UNKNOWN.** The log does not establish a
  lower bound. What it shows:
  - 107 effective lines and 5 `perplexity_call_failed` lines: 4
    `APITimeoutError`, and 1 `TimeoutError` from the attempt-0 deadline skip.
  - No `circuit_open`.
  - 7 `variation_short_circuit` lines. A call cancelled this way writes no
    `perplexity_call_failed` line. The log has no per-call completion record,
    so the other 102 calls are not proven to have completed or even to have
    sent a request.
  - The locked SDK wraps every `httpx.TimeoutException` as `APITimeoutError`,
    including `ConnectTimeout` and `PoolTimeout`, which can occur before a
    request is sent. The 4 timeouts are not proven to have sent a request.

  The figure 106 (= 102 + 4) holds only if the 102 calls not recorded as
  failed each sent a request and the 4 `APITimeoutError` were read timeouts.
  Neither is proven. Retries also log no line, so the count could be higher
  than 106 too.
- `reasoning_effort` appears in no log line. `clamp_payload` removes it whenever
  a model clamp is set.
- 5 calls failed on timeouts (4 `APITimeoutError`, 1 `TimeoutError`
  from the deadline skip). Those
  variations were dropped. Whether Perplexity billed them is UNKNOWN.
- Before the clamp, the optimizer resolved `sonar-pro`/`high` for these
  converges. The clamp in `perplexity_client` overrode that on every request,
  which is the purpose of #522.

### Spend reconciliation

| Source | USD |
|---|---|
| `sweep_budget_ledger` (plasticos, 2026-12-03) | spent **0.244863**, reserved 0.000000 |
| Σ `enrichment_sweep_results.cost_usd` (10 rows) | 0.244863 |
| Σ `tokens_used` (97 944) × $0.0025/1k | 0.244860 |
| EIE's own per-pass `sonar_cost` estimate (Σ `inferences[].sonar_cost`) | 0.1136 |
| Cap | 1.00, respected with no budget skip |
| Invoice | **UNKNOWN**: no billing source |

How the sources relate:

- The ledger equals the summed per-result cost exactly.
- Recomputing from tokens comes out $0.000003 lower. Each result's cost is
  rounded to six decimals before it is summed (`money()`); the total is not.
- The reservation rate prices every token at $0.0025/1k. The optimizer's
  estimate is lower ($0.1136), which suggests the rate is conservative for
  tokens.
- Per-request tokens are UNKNOWN. EIE records tokens per converge, not per
  request.
- Perplexity's per-request search fee, if one applies to `sonar`/`low`, is not
  part of `tokens_used`, so EIE's ledger does not include it. The official
  pricing pages (docs.perplexity.ai, read 2026-12-03) list no `sonar` token
  price and no per-request fee. The fee is UNKNOWN, and the gap between the
  ledger and the invoice cannot be quantified from here. For scale only: if a $5 per 1000
  requests fee applied, it would add $0.005 per billed request, about $0.53
  for 106 requests. The number of billed requests is UNKNOWN (see S10a above),
  so this is an illustration, not a bound.

### Per candidate (fields EIE produced)

| Candidate | Facility | Tokens | Cost USD | Passes / variations | Fields |
|---|---|---|---|---|---|
| s10-f-01 | KW Plastics, Troy AL | 5 009 | 0.012523 | 2 / 6 | capacity_tons_month, contamination_tolerance, max/min_density, max/min_mfi, processed_polymers, tier |
| s10-f-02 | Envision Plastics, Reidsville NC | 9 645 | 0.024113 | 3 / 11 | same 8 |
| s10-f-03 | PureCycle Ironton, OH | 857 | 0.002143 | 1 / 1 | same 8 |
| s10-f-04 | Clear Path Recycling, Fayetteville NC | 13 077 | 0.032693 | 3 / 15 | capacity_tons_month, processed_polymers, tier |
| s10-f-05 | rPlanet Earth, Vernon CA | 15 698 | 0.039245 | 3 / 15 | min_mfi, tier |
| s10-f-06 | Unifi Repreve BPC, Yadkinville NC | 9 930 | 0.024825 | 3 / 15 | the 8 except tier |
| s10-f-07 | Phoenix Technologies, Bowling Green OH | 6 630 | 0.016575 | 3 / 7 | same 8 |
| s10-f-08 | Evergreen Plastics, Clyde OH | 6 641 | 0.016603 | 3 / 7 | same 8 |
| s10-f-09 | Merlin Plastics, Delta BC | 15 637 | 0.039093 | 3 / 15 | processed_polymers |
| s10-f-10 | Plastipak Clean Tech, Jackson Center OH | 14 820 | 0.037050 | 3 / 15 | processed_polymers, tier |

### Observation outside S10's acceptance

EIE's graph leg for these results did not complete. There were 42
`graph_sync_failed` lines: Gate-routed `sync` to graph answered with a failure
packet (`ExecutionError`), and there were 42 `graph_sync_contract_unproven`
lines for plasticos. The intents stayed deferred or unacknowledged. S10
requires no graph write, so this is recorded as evidence and not judged
here.

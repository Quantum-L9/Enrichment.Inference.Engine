# S10a Perplexity spend clamp

Operator decision D11 (2026-12-03): approve the Phase 0 $1 spend cap, use the cheapest Perplexity model and depth setting, and never use the reasoning model during testing. This lane enforces the model and depth half in code: no request can use a model or context size the operator did not pin. It lowers the cost of each request. It does not cap billed spend, and neither does the sweep ceiling: that is an accounting budget (see Spend budget, not a billing cap).

## Objective

Two optional settings pin every outbound Perplexity request to one model and one search context size. Both default to `None`, so production behavior is unchanged.

| Setting | Env var | Values |
|---|---|---|
| `l9_sonar_model_clamp` | `L9_SONAR_MODEL_CLAMP` | `sonar`, `sonar-pro`, `sonar-reasoning`, `sonar-reasoning-pro`, `sonar-deep-research` |
| `l9_sonar_context_clamp` | `L9_SONAR_CONTEXT_CLAMP` | `low`, `medium`, `high` |

A value outside its set refuses at settings load. For the S10 proof set `L9_SONAR_MODEL_CLAMP=sonar` and `L9_SONAR_CONTEXT_CLAMP=low`.

## Spend budget, not a billing cap

Nothing in this lane or in the sweep guarantees that billed spend stays within $1. Two things bound the proof, and both are accounting, not billing:

- **The clamp** lowers what each request costs. It does not limit how many requests are made.
- **The sweep budget** is `min(request's daily_budget_usd, L9_SWEEP_MAX_DAILY_BUDGET_USD)` per tenant per day, and the ceiling's default is $5. For the S10 proof set `L9_SWEEP_MAX_DAILY_BUDGET_USD=1`, so a request asking for more is still held to a $1 budget (the caller can lower it, never raise it).

The sweep reserves each converge at `max_budget_tokens` × `token_rate_usd_per_1k` (50,000 × 0.005 / 1000 = $0.25 by default) and settles from `tokens_used` at the same rate. Under a $1 budget four converges is the worst case, when each uses its full reservation (a converge that reports no `tokens_used` is charged the full estimate). A converge that settles below its reservation frees headroom for the next admission, so the admitted count depends on the `tokens_used` each converge reports: converges that each settle at $0.05 let sixteen through. The S10 plan must therefore cap the number of converges directly, not derive that cap from the budget. Leave `TOKEN_RATE_USD_PER_1K` at its default for the proof. The reservation counts model tokens only: Perplexity's published pricing adds per-request search fees on top of tokens, so the budget is not a billing upper bound, and lowering the rate would admit more requests against the same budget. The proof's real spend is therefore bounded by how few converges it runs, which the S10 plan must keep small, and is to be read from the provider's invoice, not from the sweep's ledger.

## Where the clamp applies

One transport carries every Perplexity request: `query_perplexity` in `app/services/perplexity_client.py`. The clamp is applied there, so the model, the search context size and the dropped `reasoning_effort` cannot be bypassed by whatever built the payload. A request is logged per call as `perplexity_request_effective` with the model, the context size and whether it was clamped.

The same clamp is applied one layer up, to the resolved `SonarConfig` (`clamp_sonar_config`), so the cost the convergence loop tracks matches what is sent:

- the config's model and context are replaced, `reasoning_effort` is dropped, and `estimated_cost_per_call` is recomputed for the clamped model and context;
- the loop's `CostTracker` rate is the clamped model's per-1K rate times the clamped context's multiplier. On the settings-fallback path, which resolves no `SonarConfig`, the tracker is set to the same rate at creation.

Callers of the transport, all covered: `enrichment_orchestrator` (the `sonar_config` path and the settings fallback), `perplexity_adapter`, `waterfall_engine` consensus and `simulation_bridge`. `openai_client.py` calls OpenAI, not Perplexity, and is out of scope. A structural test fails if any other module imports the Perplexity SDK or calls `chat.completions`, or if a new caller of `query_perplexity` appears.

## Acceptance

- (a) With both clamps unset, request payloads are byte-identical to today for a representative set covering discovery, obscure, reasoning and trivial.
- (b) With clamps `sonar` and `low`, every one of those cases sends `model=sonar` and `web_search_options.search_context_size=low`, and no `reasoning_effort`.
- (c) A clamp value outside the enum refuses at settings load.
- (d) The cost estimate under the clamp uses the `sonar` rate and the `low` multiplier.
- (e) Tests cover every Perplexity egress point.
- `make test-fast` and `make check` pass at the PR's head.
- No paid calls: all tests use transport fakes.

## Evidence

All in `tests/contracts/tier2/test_sonar_clamp_contract.py`, over a fake of the SDK client's `chat.completions.create`:

| ID | Proof |
|---|---|
| (a) | the four cases (`sonar-pro`/high discovery, `sonar-pro`/high obscure, `sonar-reasoning`/medium reasoning, `sonar`/low trivial) send a payload equal to the independently built unclamped one; the settings-fallback payload is unchanged |
| (b) | the same four cases, and the fallback path, send `sonar` and `low` with no `reasoning_effort`; a model-only clamp leaves the context alone and a context-only clamp leaves the model alone |
| (c) | six invalid values refuse; every enum member is accepted; the env vars load; the allowed values equal `SonarModel` and `SearchContextSize` |
| (d) | the clamped estimate equals `estimate_call_cost(SONAR, LOW, …)` and a by-hand computation at 0.0005 × 0.6; the loop's tracker uses that rate on both the `sonar_config` and the fallback paths, and keeps its default rate when the clamp is unset |
| (e) | the adapter, the waterfall consensus and the simulation bridge are each driven through the fake and pinned; the structural tests above hold |

Two mutations were checked: removing the transport clamp fails nine tests, and removing the fallback-path tracker rate fails one.

## Not changed

The sweep reserves budget at the flat `token_rate_usd_per_1k` setting (0.005 per 1K tokens by default), independent of model and context, and settles from `tokens_used` at the same rate. That is a token-only estimate. It does not include per-request or tool fees, so it is not a billing upper bound. The clamped token rate, 0.0003 per 1K (`sonar` 0.0005 × `low` 0.6), is the internal estimate the convergence loop's `CostTracker` uses; it is not a value to set `TOKEN_RATE_USD_PER_1K` to. Unpinning the clamp later restores the optimizer's selection but would not restore a lowered sweep rate, which is a further reason to leave the rate alone.

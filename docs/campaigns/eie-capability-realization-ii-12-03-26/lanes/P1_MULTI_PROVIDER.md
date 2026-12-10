# Lane P1: multi-provider enrichment

Campaign `eie-capability-realization-ii`. Operator decision **D14** (2026-12-03, about
15:00 EST): *"enable all of them ... this is what EIE was built for — Perplexity
limits its abilities greatly — and add deepseek pro and flash"*.
Evidence base: Lane C discovery, `lanes/C_PROVIDER_INTELLIGENCE.md` (PR #529,
sections 3–8).

## 1. Objective

Make every provider a first-class, selectable source of the active owner
(`app/engines/enrichment_orchestrator.enrich_entity`), with no parallel
orchestration (D8). The providers:

- LLM providers: Perplexity, OpenAI, Anthropic, DeepSeek pro and DeepSeek flash.
- Lookup providers: Clearbit, ZoomInfo, Apollo and Hunter.

Requirements:

- Selection and fallback respect authorization, remaining budget, deadline,
  idempotency/retry, the breaker and source provenance.
- Every provider's cost reaches the cost tracker and the sweep ledger.
- Each provider has an operator-set model clamp.
- A provider with no key reports `unconfigured` and is skipped with a recorded
  reason. That is never a failure and never a fake value (L9-UNKNOWN-001).
- Out of scope: no production enablement or deploy, and no change to the
  response v2 shape. Provider provenance in the response (C-P) is deferred.

## 2. Design decision: extend the active owner, retire the waterfall

**Decision.** Selection and fallback were added to the active orchestrator.
`WaterfallEngine` was retired together with everything only it used.

**Rationale.**

1. Lane C found 31 blockers on the waterfall path (12 historical, 19 new, §4).
   Several mean the path does not work at all: blocker #1 crashes on the shipped
   config, and A5 means quality can never reach its threshold.
2. The waterfall lacks every guarantee the active path has: idempotency,
   deadline, breaker sharing, the budget, the response contract and persistence
   (A3, A7, A9, A19). Completing it would rebuild those guarantees a second time
   next to the owner that already has them.
3. It carried a second consensus (A15), a second KB resolver (A10) and a second
   quality score (C-Q). That is competing ownership (L9-OWNER-001).
4. The active owner already has the right shape for multiple providers. Each
   variation is one call, the consensus engine votes across replies, and the
   retry, deadline and breaker sit at the call. Adding providers there means
   changing what one call is, not adding a second pipeline.

**What the active owner now does** (`enrichment_orchestrator.py`):

- **Primary.** `L9_ENRICHMENT_PROVIDER` is one of `perplexity`, `openai`,
  `anthropic`, `deepseek_pro`, `deepseek_flash` or `deterministic`. A P1 primary
  (OpenAI, Anthropic, DeepSeek) with no key is skipped like a fallback
  (`provider_skipped`, `role=primary`) and never sends a request with an empty
  credential; with no configured provider left, the variation fails as before
  (EIE-009). A Perplexity primary is called as before P1 (see residuals).
- **Fallback.** `L9_ENRICHMENT_FALLBACK_PROVIDERS` is an ordered list of LLM
  providers, empty by default. Within one variation, the next provider is tried
  only when the previous call produced no answer: a transport error, a retryable
  status after EIE's retries, an open breaker, or the deadline. A reply that is
  not JSON is a failed variation, never a fallback trigger. A fallback with no
  key is skipped with `provider_skipped` and its reason. `deterministic` is
  refused as a fallback, and so is the primary itself.
- **Lookups.** `L9_ENRICHMENT_LOOKUP_PROVIDERS` lists Clearbit, ZoomInfo, Apollo
  or Hunter, empty by default. Each configured lookup answers once per enrich
  and its reply votes like a variation. A lookup is configured only when it has
  its key, `L9_<VENDOR>_BASE_URL` and `L9_<VENDOR>_COST_USD_PER_CALL`. No
  endpoint and no price is guessed.
- **Default settings** keep the pre-P1 provider routing: Perplexity only, no
  fallback, no lookups. The 889 active-path and tier-2 tests pass unchanged.
  Sweep settlement does change (§5). It was the flat `TOKEN_RATE_USD_PER_1K`
  cost alone; it is now the larger of that and the tracker's `total_cost_usd`,
  which prices Sonar tokens at `MODEL_COST_PER_1K` × the context multiplier.
  With the default flat rate of 0.005, a converge whose tracked rate is higher
  (for example `sonar-reasoning-pro` or `sonar-pro` at high context, or
  `sonar-deep-research` at medium or high context) settles above the pre-P1
  value. Settlement never falls below the pre-P1 value.

**Modules**:

| Module | Owns |
|---|---|
| `app/services/providers/catalog.py` | Every provider: kind, key, model and price, the generic clamp, `unconfigured_reason`, list-price cost |
| `app/services/providers/transport.py` | Egress for OpenAI, Anthropic and DeepSeek. EIE is the only retry owner: 429/500/502/503 and transport errors, at most 3 attempts, each bounded by the deadline. Each provider has its own breaker. The API key goes in a header and is never logged. |
| `app/services/providers/lookup.py` | Lookups. Builds each adapter's `SourceConfig` from `Settings` and maps the adapter result to the requested fields. |
| `app/services/providers/spend.py` | Per-call provider spend (calls per provider, priced tokens, list-price USD), recorded in a caller scope rather than on the response |
| `app/services/perplexity_client.py` | Unchanged egress, plus additive `SonarResponse` fields: `provider`, the token split and `cost_usd` |

## 3. Providers, models and prices

Prices are list prices in USD per 1M tokens, read from each vendor's official
page on 2026-12-03. Where a vendor has tiers the higher one is used, so a reply
is never underpriced. Settings refuse any model without a recorded price.

| Provider | Default model (clamp-able) | Input / output | Source |
|---|---|---|---|
| `openai` | `gpt-6-luna`; also gpt-5.6-luna, gpt-5.4-nano, gpt-5.4-mini, gpt-5-mini, gpt-4.1-mini, gpt-4o-mini | 0.10 / 0.50 | developers.openai.com/api/docs/pricing |
| `anthropic` | `claude-haiku-5-5`; also haiku-4-5, sonnet-5-5, sonnet-5, sonnet-4-6 | 0.50 / 2.50 (the over-100K tier) | platform.claude.com/docs/en/about-claude/pricing |
| `deepseek_pro` | `deepseek-v4-pro`; the clamp may pin it to `deepseek-flash` | 1.32 / 3.96 (peak, cache miss) | api-docs.deepseek.com/quick_start/pricing |
| `deepseek_flash` | `deepseek-flash` | 0.30 / 1.20 (peak, cache miss) | same |
| `perplexity` | `PERPLEXITY_MODEL`, under `L9_SONAR_MODEL_CLAMP` / `L9_SONAR_CONTEXT_CLAMP` (D11) | the converge tracker's Sonar rate, unchanged; the sweep settles at the larger of the flat `TOKEN_RATE_USD_PER_1K` cost and the tracker total (§5) | — |

DeepSeek notes:

- The IDs `deepseek-v4-pro` and `deepseek-flash` are the ones the DeepSeek
  pricing page lists. `deepseek-chat` and `deepseek-reasoner` were announced as
  discontinued on 2026-07-24, and the docs give no current status for them.
- The base URL is `https://api.deepseek.com` (OpenAI-compatible
  `/chat/completions`). JSON mode is `response_format: {"type": "json_object"}`.
- Thinking mode is on by default at DeepSeek and bills reasoning tokens. EIE sends
  `{"thinking": {"type": "disabled"}}` unless `L9_DEEPSEEK_THINKING=true`.

Request shapes that are **unverified until the live smoke** (§8):

- OpenAI: whether current models take `response_format` `json_object` and
  `max_completion_tokens` (the pages fetched name only "structured_outputs").
- Anthropic: whether `anthropic-version: 2023-06-01` is still accepted. It is
  the value the retired client sent; the docs show `2026-10-21` as an example.

**Generic clamp.** `L9_PROVIDER_MODEL_CLAMPS`, for example
`{"openai":"gpt-6-luna","deepseek_pro":"deepseek-flash"}`, pins what each
provider sends. Its values are validated against the catalog at load. It refuses
a `perplexity` entry: Perplexity's only model clamp is `L9_SONAR_MODEL_CLAMP`, and
an entry here would have been accepted and never applied.

## 4. Blocker disposition (Lane C §4, 31 rows)

Most rows are disposed by retirement (**R**): the code that carried the defect
was deleted, and no capability was lost because the active owner now does the
selection.

| # | Disposition |
|---|---|
| 1, 2, 4, 6, 11, 12 | **R**. `provider_config.yaml`, `enrichment_sources.yaml`, `waterfall_config.yaml` and their loader deleted. Selection is three validated `Settings` fields. |
| 3 | **Resolved** in the active path: `lookup.py` builds each `SourceConfig` from `Settings` (key, base URL, price). Keys come from the environment only. |
| 5 | **R**. `gong_ai`, `linkedin` and `clay` had no adapter, and no selection names them. |
| 7 | **Resolved**: `lookup_domain(object_type)` maps company-like types (including `Facility`) and contact types explicitly. An unknown type is skipped with a reason. |
| 8 | **R**. `QualityScorer` and `quality_thresholds.yaml` deleted (C-Q). Quality is the live consensus (§6). |
| 9, A11 | **Mitigated**. There is no shipped endpoint any more; `L9_<VENDOR>_BASE_URL` is operator-set. The adapters still append their own path (`/v2/...`), so the base must not include it. Exact correctness is **UNKNOWN** until a keyed call. |
| 10 | **Resolved**: the construction site is `enrich_entity`, behind explicit settings. |
| A1 | **R**. Registration happens per call from `Settings`; there is no constructor-time registry. |
| A2, A18 | **Resolved**: `app.services.enrichment.sources` is reached at runtime through `providers/lookup.py`. The reachability gate passes without a STAGED entry. |
| A3, A19 | **Resolved**: lookups run inside `enrich_entity`, so their replies reach `EnrichResponse`, persistence, idempotency and the Gate leg like any variation. |
| A4 | **R**. `perplexity_adapter.py` deleted. Every prompt is `build_prompt`'s, with objective and schema. |
| A5, A13, A14 | **R**. Waterfall quality cap, attempt accounting and tier bypass deleted. |
| A6, A16 | **Resolved** for what matters: per-call price is required (`L9_<VENDOR>_COST_USD_PER_CALL`) and charged. Rate limits are the vendors'; retries stay inside each adapter's single request. |
| A7 | **Resolved**: each provider has its own breaker (`transport.breaker_for`); Perplexity keeps the orchestrator's. |
| A8 | **Resolved**: one model setting per provider, under the generic clamp. The timeout is the shared request deadline. |
| A9 | **Resolved**: the provider idempotency, deadline and `CostTracker` are the active owner's. |
| A10, A15 | **R**. The second KB resolver and the second consensus deleted. |
| A12 | **UNKNOWN**: ZoomInfo endpoint correctness needs vendor docs and a keyed call. No ZoomInfo key is in the inventory. |
| A17 | **Resolved**: dependency contracts, env contract, README, `TODO.md` and `workflow_state.md` updated. |

Also retired, because P1's transport supersedes them as the one egress per
vendor: `app/services/openai_client.py`, `anthropic_client.py`, and the
`OpenAISource` / `AnthropicSource` / `LLMSource` adapters. Their tests went with
them: `tests/services/test_llm_clients.py`, the LLM cases in
`tests/test_enrichment_sources.py`, and the availability-probe case in
`tests/unit/test_scan72_broad_except.py`.

Deleted tests, each covering only retired code:

- `tests/test_waterfall_enrichment.py`
- `tests/test_waterfall_autoregister.py`
- `tests/contracts/test_waterfall_order_contract.py`
- `tests/integration/test_consensus_enrichment.py`
- `tests/unit/services/enrichment/test_{consensus,uncertainty,kb_resolver}.py`

In the tier-2 clamp contract, the two retired Perplexity egress callers left the
pinned caller set; the pin still refuses any new caller.

## 5. Cost: tracker and sweep ledger

- **Per reply.** A non-Perplexity reply carries `cost_usd` at list price:
  input × input rate + output × output rate. With no input/output split, every
  token is priced at the output rate.
- **Converge tracker.** The converge loop opens `spend_scope()` around each pass.
  `CostTracker.record_pass(..., priced_tokens, priced_cost_usd)` prices those
  tokens at list price and the rest at the Sonar rate as before. So
  `feature_vector.cost_summary.total_cost_usd` covers every provider. No response
  field was added.
- **Sweep reservation.** `max_budget_tokens` × max(`TOKEN_RATE_USD_PER_1K`, the
  highest list output rate of any selected non-Perplexity provider) / 1000, plus
  each configured lookup's price × `max_passes`. A reservation never underprices
  a selected provider.
- **Sweep settlement.** The larger of the flat-rate cost and the tracker's
  `total_cost_usd`.
- **Calls.** Each transport counts every request it sends, EIE's own retries
  included, so recorded calls equal provider requests (C-K1); a call that sent
  nothing (open circuit, deadline, unconfigured) counts nothing. Lookup adapters
  count each vendor request they send; a lookup that sends nothing (no adapter
  domain, no identifier) is neither counted nor charged. Recorded in the spend scope and
  logged on `pipeline_completed` as `provider_calls` and `provider_cost_usd`.

## 6. Quality and consensus (unchanged contract)

The live consensus (`consensus_engine.synthesize`) is still the one quality owner.

- Agreement is measured over every valid reply, so a reply missing a field
  counts against that field.
- This holds for lookups as it does for partial LLM variations: a lookup
  covering only some requested fields lowers agreement on the others
  (`tests/unit/test_providers.py::TestLookups::test_a_partial_lookup_counts_in_agreement_like_any_reply`).
- A lookup that returns no requested field at all is dropped and does not vote.
- A lookup votes with `L9_LOOKUP_ASSERTED_CONFIDENCE`, or with no confidence,
  which counts as 0. It can never inflate a field.

Changing agreement to per-field participation would change the admission
contract, so it is raised as a CTO-QUESTION rather than done here.

## 7. Tests

All tests use transport fakes; there are no paid calls in CI.

| File | Covers |
|---|---|
| `tests/unit/test_providers.py` (83) | Settings validation and env names; catalog IDs, clamp, unconfigured reasons and prices. Per provider: request body and headers, timeout, 4xx, 5xx, 429-then-ok, malformed reply, non-JSON body, breaker, key never logged. Orchestrator fallback, skip, primary choice and spend. Lookups: unconfigured, voting, empty, failing, partial. Tracker and sweep pricing. |
| `tests/unit/test_provider_c_specs.py` (49) | C01–C06 (Lane C §8.4) over primary `openai` with authorized fallback `deepseek_flash` through the real transport. A mutation check (making the fallback fire on every answer) fails 26 of these tests. |

Existing suites run on this branch, all passing:

- the active path (889 tests);
- contracts and compliance (1888);
- unit, engines, services, architecture and ci (3959).

`make check` and the full suite are NOT RUN locally (gate); CI is the judge.

Environment notes, not caused by this diff:

- `tests/ci/test_ruff_print_ban.py`: in the local venv, the ruff version differs
  from the pin, and its output differs.

## 8. Live smoke (e2e rail, real providers)

Recipe: the S10 rail (`docs/campaigns/eie-capability-realization-12-02-26/lanes/S10_LIVE_PROOF.md`),
with the EIE image built at this branch's head.

- **Per provider:** primary set to that provider; `L9_PROVIDER_MODEL_CLAMPS`
  pins the cheapest model.
- **Records:** at most 3 plasticos records per provider.
- **Cap:** `L9_SWEEP_MAX_DAILY_BUDGET_USD=1` per tenant per day.
- **Keys:** bound from Infisical in-process. Bound: OpenAI, Anthropic, DeepSeek,
  Perplexity. Clearbit, ZoomInfo, Apollo and Hunter are not in the inventory, so
  they are reported unconfigured.

Status: images built at `58e82533`; deterministic S03 **PASS** on that image
(rail evidence `20261203T204130Z-ed25519`). The live calls are **NOT RUN**:
exposing the egress relay needs a fresh operator approval in the executing
session (D12's approval covered the S10 run only).

## 9. Residuals and unknowns

- **Keyless Perplexity primary.** Unchanged from `main`: it is still called with
  an empty key. Skipping it like the P1 providers needs a key in the converge
  API test fixture (`tests/integration/test_converge_api.py`), a file outside
  this PR's scope (ADR-0052); raised to the CTO.
- **UNKNOWN:** A12 ZoomInfo endpoint, and vendor path doubling (#9, A11) until a
  keyed call.
- **UNKNOWN:** the OpenAI JSON-mode and `max_completion_tokens` acceptance, and
  the Anthropic version header, until the live smoke.
- **Deferred:** C-P, provider provenance in `EnrichResponse` / response v2.
  Provider and model are logged but not returned.
- **CTO-QUESTION:** per-field agreement for lookups (§6).
- `simulate` (`simulation_bridge`, not a runtime action) still calls Perplexity
  directly, as before.

# Lane C — Provider intelligence: discovery (Phase 0, D0-D2)

| Field | Value |
|---|---|
| Lane | R2-BC, contract `eie-r2-bc` |
| Pack | [`../CAMPAIGN.md`](../CAMPAIGN.md) § Lane C, [`../ACCEPTANCE.md`](../ACCEPTANCE.md) rows C01-C06, [`../EXECUTION.md`](../EXECUTION.md) gates D0-D2. Read from PR #526 at `b54e5ee`. |
| Baseline | EIE `origin/main` `1a639d173e5815e9d55bbf76c4cb07e2225eb298`, fetched 2026-12-03. Every `file:line` below is at this SHA. |
| Authority | Operator decision D13: read-only discovery, specifications only. D11 (`sonar`/`low`, $1 cap) governs any later paid proof. Nothing in this file authorizes implementation (D3). |
| Governing projection | `l9.projection/coding-agent-execution@1`, bundle `acbd296b0714`, ADMITTED_AND_CURRENT. Applied invariants: L9-UNKNOWN-001, L9-DEGRADE-001, L9-PROV-001, L9-ASSURANCE-001, L9-AUTH-002. |

Evidence labels: **O** observed (read in code at the baseline), **I** inferred from observed code, **U** unknown.

## 1. Outcome

- **One provider seam serves every live enrichment path.** The tenant-serving paths are the SDK `enrich`, `enrichbatch`, `converge` and `discover` actions and the sweep. They all end in `enrich_entity` → `query_perplexity`, or `query_deterministic` in local/dev/test (O). The pack's caution not to assume one seam was justified, and the answer is that one seam exists. HTTP routes reach the same seam but are classed separately (§3.0):
  - The domain-bound `/v1/converge`, `/v1/converge/batch` and `GET /v1/converge/{run_id}` are **direct access only** (local/dev/test, EIE-SEC-03) and are not counted as live.
  - `query_perplexity` has direct callers outside `enrich_entity`: `simulation_bridge` (`app/services/simulation_bridge.py:466,490`) and the dormant waterfall. `simulate` is not a runtime action (`app/main.py:366-369`).
- **No provider fallback exists, and none can be activated inside this campaign.** The only other implemented sources are five paid vendors (Clearbit, ZoomInfo, Apollo, Hunter, and OpenAI/Anthropic as LLM sources). None has a configured key path or a dependency contract marked required, and enabling any one is a new provider integration, which the pack forbids without explicit approval. The deterministic provider is synthetic and environment-gated, so it is not a fallback either (L9-DEGRADE-001).
- **The waterfall does not work at all.** Of the 12 blockers in `TODO.md:172-185`, 11 are still current and #8 is current and worse than recorded. None is fixed and none is stale. I found 19 more (§4).
- **Disposition:**
  - Activating the waterfall is **BLOCKED** on an operator provider decision.
  - The engine-level duplicates get an **X05 retirement proposal**.
  - Two narrow candidates (C-K1 call counting, C-P provider provenance) are recovered into the active owner and **specified for D2**, not admitted.
  - Two findings on HTTP paths are deferred at priority P3 (§7): C-K2, a zero cost on a direct-access status read; and C-D, a deadline gap.

## 2. Historical findings disposed

| Finding (pack / prior campaign) | Status | Evidence |
|---|---|---|
| Waterfall has only test-only constructors | **current** | `WaterfallEngine(` occurs 14 times, all under `tests/` (O; F17 counted 13, `TODO.md` counts 12; both counts are stale). Nothing under `app/` or `scripts/` imports `app.services.enrichment` (O). |
| Active path is handlers → `enrichment_orchestrator.enrich_entity` → `services.perplexity_client` | **current** | `handlers.py:1229`, `enrichment_orchestrator.py:92,285-302`, `perplexity_client.py:263` (O) |
| "12 blockers" from F17-ARCH004 | **current, misattributed** | Realization I `EVIDENCE_DETAIL.md` cites `designs/f17-arch004.md`, which does not list the blockers. The primary list is `TODO.md:172-185`. All 12 are re-enumerated in §4. |
| `handle_enrich_consensus` exists | **stale, never true** | No such handler; `handlers.py:2028-2036`, `main.py:369-380` (O). Still claimed in `app/services/enrichment/README.md:261` and `workflow_state.md:47,89`. |
| ARCH-004: waterfall not in `STAGED_ARTIFACTS` | **current** | No `app.services.enrichment.*` entry in `tests/compliance/test_module_reachability.py:51-90` or `UNREACHABLE_BASELINE` `:104-114`. It passes only because `app/services/enrichment/__init__.py:19` imports it (O). |
| The S10a clamp is a billing ceiling | **stale, never true** | §6.2 |

## 3. Eight-stage traces

Columns are the pack's eight stages. Cell labels are O/I/U.

### 3.0 Which entry points are live

Every row below ends at the provider seam. Classes:
- **Tenant-serving**: Gate-signed SDK action in every environment.
- **API-key**: `verify_api_key`, carries no tenant, served in every environment.
- **Direct access**: `require_direct_domain_access()` / `ensure_direct_tenant_read_allowed()`, 403 outside local/dev/test, EIE-SEC-03 (`app/core/auth.py:49,95-106`).
- **Not runtime**.

The Gate ingress middleware guards only `POST /v1/execute` (`app/middleware/gate_ingress.py:26,103`). The converge router's `dependencies=[Depends(verify_api_key)]` (`api/v1/converge.py:83`) runs on every route of that router before the route's own code, and `include_router` without a prefix keeps the router's `/v1` prefix (`main.py:520`; FastAPI "Bigger Applications" docs).

| Entry point | `file:line` | Class | Seam |
|---|---|---|---|
| SDK `enrich`, `enrichbatch`, `converge`, `discover`, sweep actions | `handlers.py:2028-2036`; `main.py:369-380` | tenant-serving | `enrich_entity` |
| `POST /api/v1/enrich`, `/api/v1/enrich/batch` | `main.py:653-680` (`verify_api_key`, idempotency scope = API key) | API-key | `enrich_entity` |
| `POST /v1/converge` **without** `domain` | `api/v1/converge.py:637,665` (the gate is inside `if body.domain:`) | API-key (O); loads no rules | `run_convergence_loop` → `enrich_entity` |
| `POST /v1/converge` **with** `domain` | `:665-666` | direct access | same |
| `POST /v1/converge/batch` | `:752,775` | direct access | same |
| `GET /v1/converge/{run_id}`, approve, proposals, scan | `:878,883`; `:974,976`; `:1047,1049`; `:452` | direct access | no provider call |
| `simulate` (`simulation_bridge`) | `simulation_bridge.py:466,490` → `query_perplexity` | not runtime: absent from `RUNTIME_ALLOWED_ACTIONS`, refused by the SDK (`main.py:366-380`) | `query_perplexity` directly, bypassing `enrich_entity` |
| `WaterfallEngine` / `perplexity_adapter` | §3.3 | dormant | `query_perplexity` directly |

### 3.1 Active single-entity provider path (the active owner)

| Stage | Trace |
|---|---|
| Intent | Fill requested fields for one entity by multi-variation LLM search with consensus (O, `enrichment_orchestrator.py:92`). |
| Implementation | `enrich_entity` `enrichment_orchestrator.py:92`. Provider switch at `:285-302`. `query_perplexity` `perplexity_client.py:263-313`, `_sync_call` `:206-257`. `consensus_engine.synthesize` `consensus_engine.py:110`. |
| Caller | `handle_enrich` `handlers.py:1207,1229`; API-key HTTP `/api/v1/enrich` `main.py:666` (no tenant, §3.0); `handle_discover` `handlers.py:1899`; `enrich_batch` `enrichment_orchestrator.py:602-620`; `run_convergence_loop` default enricher `convergence_controller.py:545-547` (O). |
| Config | `perplexity_api_key`, `perplexity_model` (default `sonar-reasoning`), `l9_enrichment_provider` ∈ {perplexity, deterministic}, `l9_environment`, `default_timeout_seconds` 120, `max_concurrent_variations` 3, `cb_failure_threshold` 5, `cb_cooldown_seconds` 60, `l9_sonar_model_clamp`, `l9_sonar_context_clamp` (`app/core/config.py:25-232`, O). |
| Contract | `EnrichRequest`/`EnrichResponse` `app/models/schemas.py:180-183,309-353`; `docs/contracts/dependencies/perplexity-sonar.yaml` (required); response admission through `handlers.admitted_fields` `handlers.py:278`, "the only fields that may reach CEG" (O). |
| Persistence | Idempotency replay in Redis, TTL 86400 (`idempotency.py:70`, `enrichment_orchestrator.py:73-89,128-136,423-433`). `_persist_and_sync` on `completed` only (`handlers.py:1234-1237`) → `enrichment_results`, `field_confidence_history` (O). |
| Consumer | Gate / CEG via `packet_router.py`, and the Odoo consumer through the response (I, from AGENTS bundle; not re-traced here). |
| Measurable outcome | Per-field consensus confidence, `tokens_used`, `variation_count`, `feature_vector.withheld_fields` (`enrichment_orchestrator.py:399-421`). The response does not record provider, model, citations or search results (O, `:586-587`; schema has no such fields). |

### 3.2 Convergence provider path

| Stage | Trace |
|---|---|
| Intent | Multi-pass enrichment toward declared targets under a token budget (O). |
| Implementation | `run_convergence_loop` `convergence_controller.py`. Budget check `:401-404`. `CostTracker` `convergence/cost_tracker.py:43-64`. Clamp `:362-364,514`. Enricher call `:543-560`. |
| Caller | `handle_converge` `handlers.py:1258` → `_handle_canonical_converge` (deadline `min(packet, 25 s)`, `:1307,1339-1353`) → `_run_canonical_converge` `:1540-1556`. HTTP `/v1/converge` (`api/v1/converge.py:709,835`) has no deadline scope, so it gets the 120 s fallback (I). Its domain-bound form and the batch route are direct access only; its domainless form is API-key (§3.0). Sweep: `SweepRunner._enrich_one` `enrichment_sweep.py:628-675` → `sweep_handlers.py:305-308,404-413` → `handle_converge` (O). |
| Config | `ConvergenceConfig` `convergence/convergence_config.py:13-42` (`max_passes` 3, `min_improvement_delta` 0.05, `corrective_retrieval_enabled` False). `max_budget_tokens` 50 000, `token_rate_usd_per_1k` 0.005, sweep flags and `l9_sweep_max_daily_budget_usd` 5.0 (`config.py:170-182`, `enrichment_sweep.py:122-124`). |
| Contract | `docs/contracts/converge/response.v2.md`, `docs/contracts/enrichment-sweep.md`. |
| Persistence | `convergence_runs`; sweep `sweep_budget_ledger`, `enrichment_sweeps`, `enrichment_sweep_results` (migration 004); `graph_return_targets` claim/settle (migration 006) (O). |
| Consumer | Same as 3.1, plus the sweep consumer `odoo-plasticos-v1` (an owner task, outside EIE). |
| Measurable outcome | `feature_vector.cost_summary` `convergence_controller.py:1251-1254`; sweep `actual_cost` `enrichment_sweep.py:132-137`. |

**Shared seam?** Yes. It is the same `enrich_entity`, the same module breaker (`enrichment_orchestrator.py:62`) and the same key (O).

**Same budget?** No:
- Single-entity `enrich` has no token or USD budget.
- Converge has a per-run token budget, checked per pass, so a pass can overshoot (I).
- The sweep reserves `max_budget_tokens × token_rate_usd_per_1k / 1000` ($0.25 at defaults) and settles at the flat rate. It does not use the tracker's per-model rate (O).

**Same clamp?** Yes, twice on converge: config level `clamp_sonar_config` and transport level `clamp_payload` (O).

### 3.3 Dormant `WaterfallEngine` (candidate C-W)

| Stage | Trace |
|---|---|
| Intent | Ordered multi-source enrichment with quality-gated early stop and fallback (O, `waterfall_engine.py:58`). |
| Implementation | `WaterfallEngine` `waterfall_engine.py:58-476`; sources `app/services/enrichment/sources/*` (registry of 7: `sources/__init__.py:28-36`); `QualityScorer` `quality_scorer.py`; `enrichment/consensus.py:34`; `enrichment/uncertainty.py`; `enrichment/kb_resolver.py:128-133`. |
| Caller | **None live** (O). Tests only: `tests/test_waterfall_enrichment.py`, `tests/test_waterfall_autoregister.py`, `tests/contracts/test_waterfall_order_contract.py`, `tests/contracts/test_prompt_envelope_contract.py`. |
| Config | `config/waterfall_config.yaml`, `config/provider_config.yaml`, `config/enrichment_sources.yaml` (no reader), `config/quality_thresholds.yaml`; read/unread matrix in §5. |
| Contract | `docs/contracts/dependencies/_index.yaml:94-97` `reachability: STAGED`; vendor yamls `clearbit.yaml`, `zoominfo.yaml`, `apollo.yaml`, `hunter.yaml`, `openai.yaml`, `anthropic.yaml`, all `required: false` (O). |
| Persistence | None (A19). |
| Consumer | None. `enrich()` returns a tuple, not `EnrichResponse` (A3). |
| Measurable outcome | `enrichment_quality_score`, injected into the field dict itself (`waterfall_engine.py:267-268`), which is a provenance defect. Structurally capped at 0.805 (A5). |

### 3.4 Provider quality scoring (candidate C-Q)

| Stage | Trace |
|---|---|
| Intent | Five-dimension quality score (completeness, accuracy, freshness, consistency, …) (O, `quality_scorer.py:73-150`). |
| Implementation | `QualityScorer` `app/services/enrichment/quality_scorer.py`. |
| Caller | `WaterfallEngine` only (O). The live path's quality signal is consensus agreement (`consensus_engine.py:209-269`). |
| Config | `config/quality_thresholds.yaml`, loaded only when a path is passed; no caller passes one (O). |
| Contract | None governing. |
| Persistence | None. |
| Consumer | None. |
| Measurable outcome | Accuracy is always 0.7 and freshness always 0.5 (blocker #8, A5). The score cannot discriminate (I). |

### 3.5 Source selection and fallback (candidate C-F)

| Stage | Trace |
|---|---|
| Intent | Choose the next source by strategy order and fall back on failure (O). |
| Implementation | `_get_source_order` and the loop `waterfall_engine.py:194-221,279`; fallback `:255-264` (log only). |
| Caller | None live. The live path chooses by setting, with no fallback (`enrichment_orchestrator.py:285-302`, `config.py:45-50`). |
| Config | `waterfall_strategies.<domain>.sources[].name` is read; priority, timeout, retry, cost, quality_threshold and fields are never read (blocker #11). |
| Contract | `_index.yaml` default order, perplexity first. |
| Persistence | None. |
| Consumer | None. |
| Measurable outcome | With only Perplexity registered, it runs as attempt 4 of 4, so the waterfall is Perplexity-only by construction (A13). |

### 3.6 Cost tracker (candidate C-K)

| Stage | Trace |
|---|---|
| Intent | Per-run token budget and estimated USD (O, `cost_tracker.py`). |
| Implementation | `CostTracker.record_pass` `:43-56`, USD `:63-64`, default rate 0.005 `:10`. Rates are internal estimates in `search_optimizer.MODEL_COST_PER_1K` × `CONTEXT_COST_MULTIPLIER` (`search_optimizer.py:149-161`), not vendor-sourced (I). |
| Caller | `run_convergence_loop` `:354-364,401,424,497,508,527-528,1251-1254` (O). Not used by single-entity enrich. |
| Config | `max_budget_tokens` min(settings, config) `:354-358`. |
| Contract | `response.v2` `feature_vector.cost_summary`. |
| Persistence | None of its own. The sweep ledger persists USD at the flat rate (O). |
| Consumer | Planner `budget_remaining`; the tenant-serving `response.v2` `feature_vector.cost_summary` (`convergence_controller.py:1251-1254`), which is correct. **Direct-access defect:** `GET /v1/converge/{run_id}` (`api/v1/converge.py:898`) reports `state.cost_summary`, which nothing in `app/` writes, so that status read always reports zero cost (O: the only writer of `cost_summary` is the `feature_vector` at `convergence_controller.py:1252`; `loop_state.py:47` is the default). The route calls `require_direct_domain_access()` at `:883`, so it is **not consumer-visible in tenant deployments**. |
| Measurable outcome | Tokens and estimated USD. **Calls are not counted** (O), so C06's "calls" metric has no existing counter. |

### 3.7 Model/context clamp (S10a, #522)

This is the active owner of the D11 limit. §6.2 has the facts.

| Stage | Trace |
|---|---|
| Intent | Pin every Perplexity request to one model and context size (`sonar_clamp.py:1-12`). |
| Implementation | `SonarClamp`, `clamp_from`, `effective_model`, `clamp_payload` `sonar_clamp.py:26-86`. |
| Caller | `perplexity_client.py:289-291` (sole SDK egress); `enrichment_orchestrator.py:205`; `convergence_controller.py:362,514`. The caller set is pinned by `tests/contracts/tier2/test_sonar_clamp_contract.py:507-525`. |
| Config | `L9_SONAR_MODEL_CLAMP`, `L9_SONAR_CONTEXT_CLAMP`; validated at load, `config.py:226-232`. |
| Contract | D11; tier-2 clamp contract test. |
| Persistence | None. |
| Consumer | Perplexity request payload. |
| Measurable outcome | The effective model/context is logged (`perplexity_client.py:292-297`). |

## 4. Blocker re-enumeration (waterfall activation)

The primary source is `TODO.md:172-185`, 12 rows. The A-rows are newly found.

| # | Blocker | Status | Evidence (at `1a639d1`) |
|---|---|---|---|
| 1 | `auto_register_sources` crashes on the shipped config: `provider_config.yaml` is a list, and the loader calls `.items()` | current (O) | `config/provider_config.yaml:1-18`; `waterfall_engine.py:118-119` (only `FileNotFoundError` caught, `:114`) |
| 2 | The file uses `provider:` and `api_url:`; the loader wants a dict key and `base_url:` | current (O) | `provider_config.yaml:2,4`; `waterfall_engine.py:119,137` |
| 3 | No environment key reaches a `SourceConfig`: the six vendor `*_api_key` settings are unread, and `${…}` placeholders are skipped | current (O); TODO line ref `config.py:56-62` stale, now `:78-84` | `waterfall_engine.py:122-124` |
| 4 | `enrichment_sources.yaml` has no reader; `sources_config_path` expects `waterfall_config.yaml` | current (O) | no reader anywhere; `waterfall_engine.py:98-99`; `test_waterfall_order_contract.py:20,33` |
| 5 | `gong_ai`, `linkedin`, `clay` are not in `SOURCE_REGISTRY` | current (O) | `sources/__init__.py:28-36`; `waterfall_config.yaml:80`; `provider_config.yaml:2`; `enrichment_sources.yaml:46` |
| 6 | `openai`/`anthropic` appear in no config file | current (O) | all four YAMLs |
| 7 | `EnrichRequest.object_type` never matches the strategy keys `company`/`contact`/`opportunity`; no mapping exists | current (O); TODO ref `schemas.py:41-44` stale, now `:180-183` | `waterfall_config.yaml:4,40,76`; `waterfall_engine.py:194-200` |
| 8 | Quality thresholds are inert | current and **worse than recorded** (O) | `quality_scorer.py:73-75,114-119,148-154,203-213` against `quality_thresholds.yaml:17-102`. It reads top-level keys while the YAML nests them by domain. `validation_rules` is keyed by rule, not domain. Rule names differ. Three rules are unimplemented and always pass. |
| 9 | Clearbit builds `/v2/v2/...` if fed `enrichment_sources.yaml` | current, conditional (O) | `enrichment_sources.yaml:4`; `clearbit.py:71,112` |
| 10 | No flag, no construction site, no `handle_enrich_consensus` | current (O); count 12 → 14 | `handlers.py:2028-2036`; `main.py:369-380` |
| 11 | Per-source keys are inert; only `name` is read | current (O) | `waterfall_engine.py:279` |
| 12 | The fallback branch is dead (`retry_with_next_source` ≠ `use_inference_bridge`) and would only log if reached | current (O) | `waterfall_engine.py:255-264`; `waterfall_config.yaml:95-99` |
| A1 | The constructor never auto-registers sources; only `perplexity_sonar` registers, and only when a key is passed | current (O) | `waterfall_engine.py:69-87` |
| A2 | Nothing outside the package imports `app.services.enrichment` at runtime | current (O) | repo-wide grep |
| A3 | `enrich()` returns `(merged, quality, results)`, not `EnrichResponse`; it echoes the input and injects score fields into the field dict | current (O) | `waterfall_engine.py:180,202,267-270`; `handlers.py:1229-1238` |
| A4 | The Perplexity adapter drops objective and `target_schema` | current (O) | `perplexity_adapter.py:71-75`; `llm_base.py:161` |
| A5 | Quality is capped at 0.805 (0.78 with YAML weights), below the 0.85/0.80 thresholds, so early stop never fires | current (I, arithmetic) | `quality_scorer.py:126,148-150,191` |
| A6 | `retry_count`, `rate_limit`, `cost_per_call` are consumed by no adapter | current (O) | `base.py:30-33,46` |
| A7 | No breaker by default, and not the orchestrator's breaker | current (O) | `waterfall_engine.py:74`; `perplexity_client.py:284,299` |
| A8 | Model and timeout diverge: `sonar-reasoning` default ignores `perplexity_model`; timeout is 60 here vs 10 in the YAML vs 120 live | current (O) | `prompt_builder.py:72`; `waterfall_engine.py:156`; `waterfall_config.yaml:34`; `config.py:68` |
| A9 | Ignores `L9_ENRICHMENT_PROVIDER`, idempotency, deadline and `CostTracker` | current (O) | contrast `enrichment_orchestrator.py:128-136,249,285` |
| A10 | KB resolver type mismatch (`KBContext` vs dict); default `config/kb` absent | current (O) | `waterfall_engine.py:349-354`; `enrichment/kb_resolver.py:128-133`; `services/kb_resolver.py:130-136` |
| A11 | Hunter double-`/v2`, conditional | current (O) | `enrichment_sources.yaml:36`; `hunter.py:76,122` |
| A12 | ZoomInfo endpoint correctness | **unknown** (U) | `enrichment_sources.yaml:15`; `zoominfo.py:78,154`; needs vendor documentation, not fetched (no paid or keyed call) |
| A13 | Unregistered sources consume attempts | current (O) | `waterfall_engine.py:211-217` |
| A14 | The `ai_inference` tier bypasses the domain check | current, design caveat (O) | `waterfall_engine.py:218-221` |
| A15 | A second consensus implementation | current (O) | `enrichment/consensus.py:34` vs `services/consensus_engine.py:110` |
| A16 | `SourceConfig` built without `cost_per_call`/`rate_limit` | current (O) | `waterfall_engine.py:134-144` |
| A17 | Documentation drift: README "runtime gate", "falls through on circuit open", vendor yamls "gated by provider_config.yaml", workflow_state "production" | current (O) | `enrichment/README.md:236`; `perplexity-sonar.yaml:49`; vendor yamls `:14-15`; `workflow_state.md:30,42` |
| A18 | Reachability gate false positive (ARCH-004) | current (I) | `test_module_reachability.py:51-114`; `enrichment/__init__.py:19` |
| A19 | No tenant/`EnrichRequest` adapter and no persistence hook | current (O) | `handlers.py:1235-1237` |

Count: **12 historical (12 current, 0 fixed, 0 stale) + 19 new (18 current, 1 unknown) = 31.**

## 5. Config key read/unread matrix

| File | Read | Never read | Read by code but absent from file |
|---|---|---|---|
| `config/waterfall_config.yaml` (test-only load) | `waterfall_strategies.<d>.max_attempts`, `.quality_threshold`, `.sources[].name`; `fallback_behavior.on_quality_below_threshold` | `version`; `sources[].priority/timeout/retry/cost/quality_threshold/fields`; `fallback_behavior.on_all_sources_fail/on_timeout/on_rate_limit` | — |
| `config/provider_config.yaml` | `providers` (then crashes); `enabled`, `api_key` only if the shape were fixed | `provider`, `api_url`, `cost_per_call`, `avg_latency_ms`, `coverage_score`, `circuit_breaker_threshold`, `specialty_fields` | `base_url`, `auth_type`, `timeout`, `retry_count`, `supported_domains`, `quality_tier` (`waterfall_engine.py:137-143`) |
| `config/enrichment_sources.yaml` | nothing | every key | — |
| `config/quality_thresholds.yaml` (no caller passes the path) | `dimension_weights.*`; top-level `validation_rules` (semantically inert) | `version`, `global_thresholds.*`, `per_domain_thresholds.*`, `convergence_criteria.*` | top-level `required_fields` |
| `app/core/config.py` vendor keys | — | `clearbit_api_key`, `zoominfo_api_key`, `apollo_api_key`, `hunter_api_key`, `openai_api_key`, `anthropic_api_key` (`:78-84`) | — |

## 6. Quality, selection, cost and clamp facts the specifications depend on

### 6.1 The live quality signal

`consensus_engine.synthesize`:
- Agreement is modal count over total, and it is the admission gate (`consensus_engine.py:243-269`).
- The per-field score is min(strongest provider-asserted confidence, 1/#distinct values) (`:209-232`).
- Aggregate confidence is the mean of the per-field scores (`:178-183`).
- Then field thresholds apply (`enrichment_orchestrator.py:348-368`).

A low-quality or conflicting source can only **lower** a field's score under this formula (O). That formula is the C04 oracle.

### 6.2 The clamp is not a billing ceiling (O)

`clamp_payload` sets `model` (and drops `reasoning_effort`) and `web_search_options.search_context_size` (`sonar_clamp.py:68-86`). It touches no `max_tokens`, variation count, retry count, token, USD or call limit, and no vendor-side limit. The D11 $1 cap is therefore enforced by:
- the operator's scope (at most 10 records, S10);
- the sweep's USD reservation/ledger;
- the converge token budget.

It is not enforced by the clamp. The deterministic provider bypasses the clamp entirely (`enrichment_orchestrator.py:285-291`).

### 6.3 Retry and replay as they exist today (C05 baseline contract)

- `_sync_call` makes up to 3 attempts per variation, retrying on 429/500/502/503 and on any other exception, with 1 s then 2 s backoff bounded by the deadline (`perplexity_client.py:123-124,174-203,248-253`). The SDK's own retries are disabled (`max_retries=0`, `:113-118,233-236`).
- Each attempt is one billable request (I). The existing contract therefore permits up to 3 billable requests per variation and `max_variations` variations per pass.
- A replayed idempotent request makes **0** provider calls (`enrichment_orchestrator.py:128-136`). A request with no idempotency scope bypasses replay (`:85-87`).
- The breaker opens after `cb_failure_threshold` failures and short-circuits with `circuit_open` (`perplexity_client.py:284-285`).

### 6.4 Deadline

- Converge through the packet handler: `min(packet timeout, 25 s)`.
- Per-attempt budget: min(20 s cap, remaining − 2 s reserve); no attempt below 1 s (`request_deadline.py:28-38,69-82`).
- No request deadline is installed, so these fall back to 120 s:
  - single-entity SDK `enrich` (O, `request_deadline.py:158-167`);
  - API-key `POST /api/v1/enrich` and domainless `POST /v1/converge` (I);
  - direct-access domain-bound `/v1/converge` and `/v1/converge/batch` (I).

## 7. Disposition and proposed deltas

No disposition below is an activation. D3 admits or rejects each one.

| ID | Candidate | Disposition | Rationale |
|---|---|---|---|
| C-W | `WaterfallEngine` + `enrichment/consensus.py`, `uncertainty.py`, `kb_resolver.py` | **retire (X05 proposal)**; activation **blocked** | Every live path is single-provider. Activation needs a second authorized provider (new integration + keys + paid calls; forbidden without approval) plus fixes for blockers 1-12 and A1-A19. With Perplexity alone, the waterfall reduces to one Perplexity call without the live path's idempotency, deadline, breaker sharing, budget or response contract (A3, A7, A9). That is a regression, not a gain. A15 and A10 duplicate live owners (`consensus_engine`, `services/kb_resolver`). |
| C-A | Vendor adapters `sources/{clearbit,zoominfo,apollo,hunter,openai_adapter,anthropic_adapter}.py` | **defer, blocked on operator** | D7 favours keeping finished components. They are implemented and unit-tested (`tests/test_enrichment_sources.py`), but each needs a vendor approval decision. Proposed CTO-QUESTION at D3: is any non-Perplexity provider approved? Until then, list them in `STAGED_ARTIFACTS` with a reason (closes ARCH-004 / A18). |
| C-Q | `QualityScorer` + `config/quality_thresholds.yaml` | **retire (X05)** | It cannot discriminate (accuracy 0.7, freshness 0.5 constant, A5, #8). The live consensus formula (§6.1) owns quality, and a second score would be a competing owner (L9-OWNER-001). |
| C-F | Waterfall source selection/fallback + `waterfall_config.yaml`, `provider_config.yaml`, `enrichment_sources.yaml` | **retire (X05)** with C-W | Only `name` is read and the fallback is dead. The fallback a C02 row needs already exists as same-provider retry (§6.3). Cross-provider fallback is blocked as for C-A. |
| C-K1 | **Count provider calls** in the active owner (`CostTracker` / `SonarResponse`), so calls are measurable | **complete, candidate for D3** | C06 and C05 require a calls metric. None exists today (§3.6). Measurement only; no behavior change. |
| C-K2 | **Direct-access status reports zero cost** (`GET /v1/converge/{run_id}`, `api/v1/converge.py:898`, reads an unwritten `state.cost_summary`) | **defer**, recorded defect, D3 priority P3 | The value is wrong (L9-UNKNOWN-001: an unknown cost is reported as 0), but the route is direct access only (`:883`, EIE-SEC-03), so no tenant-serving consumer sees it. The tenant path's `feature_vector.cost_summary` is correct. Deferred, not completed: it brings no campaign metric (C06 measures the tracker directly), and a fix touches `LoopState` persistence (U, §10). When taken up: write `state.cost_summary` from the tracker, or report UNKNOWN. |
| C-P | **Provider provenance**: provider, effective model, context and citations are dropped (`enrichment_orchestrator.py:586-587`) | **complete, candidate for D3**; contract-touching, so a **CTO-QUESTION** | C04 requires preserved source provenance (L9-PROV-001). It changes `EnrichResponse` / `response.v2` shape, so it needs contract-owner admission. |
| C-D | Deadline gap on the HTTP routes: domain-bound `/v1/converge` and `/v1/converge/batch` are **direct access** (local/dev/test); the domainless `POST /v1/converge` and `POST /api/v1/enrich` are API-key routes served in every environment. All run without a request deadline (120 s fallback), and so does single-entity SDK `enrich` | **defer**, recorded finding, D3 priority P3 | The direct-access part has no tenant impact. The API-key part carries no tenant and makes provider calls under the shared key's authority only. That is an EIE-SEC-03 posture question for the CTO, not a provider-intelligence delta. Changing deadlines touches the converge contract shared with Lane A. |

Exact proposed delta for D3. Files and symbols, nothing implemented:

| Candidate | Files : symbols | Stores | Config keys | Contracts | Fixtures |
|---|---|---|---|---|---|
| C-W/C-Q/C-F retire | delete `app/services/enrichment/waterfall_engine.py`, `consensus.py`, `uncertainty.py`, `kb_resolver.py`, `quality_scorer.py`; `app/services/enrichment/__init__.py` exports; delete `config/waterfall_config.yaml`, `provider_config.yaml`, `enrichment_sources.yaml`, `quality_thresholds.yaml`; tests `tests/test_waterfall_enrichment.py`, `tests/test_waterfall_autoregister.py`, `tests/contracts/test_waterfall_order_contract.py`, waterfall cases in `tests/contracts/test_prompt_envelope_contract.py`, `tests/integration/test_consensus_enrichment.py`, `tests/unit/services/enrichment/test_{consensus,uncertainty,kb_resolver}.py`, `tests/contracts/test_contract_todos_gaps.py:265`; docs `docs/contracts/dependencies/_index.yaml:94-97` waterfall block, `app/services/enrichment/README.md`, `workflow_state.md`, `TODO.md:161-185`, `docs/AUDIT-2026-03-31.md` | none | none in `Settings` | `docs/contracts/dependencies/_index.yaml` | none |
| C-A defer | `tests/compliance/test_module_reachability.py` `STAGED_ARTIFACTS` add `app.services.enrichment.sources.*` with reason + D3 reference; `sources/perplexity_adapter.py` retires with C-W (it has no other caller) | none | the six vendor `*_api_key` stay unread until approved | vendor dependency yamls `:14-15` wording (A17) | none |
| C-K1 | `app/engines/convergence/cost_tracker.py` `CostTracker.record_pass` (+ `calls`), `to_summary`; `app/services/perplexity_client.py` `SonarResponse` (+ attempt count from `_sync_call`); `app/engines/enrichment_orchestrator.py` `_process_variation_results` | none | none | `response.v2` `feature_vector.cost_summary` gains `provider_calls` (additive) | C-scripts §8 |
| C-K2 (deferred; delta recorded for when it is taken up) | `app/engines/convergence_controller.py` (where `feature_vector["cost_summary"]` is built, `:1251-1254`); `app/engines/convergence/loop_state.py` `cost_summary`; `app/api/v1/converge.py:898` | `convergence_runs` (whatever persists `state`; U whether `cost_summary` is persisted) | none | direct-access `GET /v1/converge/{run_id}` shape (unchanged fields, corrected value) | C06 measurement only |
| C-P | `app/services/perplexity_client.py` `SonarResponse` (citations, model already in reply); `app/engines/enrichment_orchestrator.py` `_process_variation_results` `:570-599`, response build `:399-421`; `app/models/schemas.py` `EnrichResponse` | `enrichment_results.payload` (I) | none | `EnrichResponse`, `docs/contracts/converge/response.v2.md`, packet to CEG (`packet_router.py`); **peer read needed** | C04 |

Rejected alternatives:
- Activating the waterfall with Perplexity only: a regression (C-W rationale).
- Using the deterministic provider as a production fallback: forbidden by L9-DEGRADE-001 and the environment gate (`config.py:212-222`).
- Raising quality by wiring `quality_thresholds.yaml`: it would add a second quality owner beside consensus.

## 8. C01-C06 executable specifications (frozen before any candidate result)

### 8.1 Frozen harness

| Item | Frozen value |
|---|---|
| Baseline SHA | `1a639d173e5815e9d55bbf76c4cb07e2225eb298` |
| Candidate SHA | set at D4 from the admitted delta; the same harness and inputs |
| Provider seam | A scripted OpenAI-compatible client injected at the pooled-client level of `app/services/perplexity_client.py` (the pattern of `_FakeSonarClient`, `tests/contracts/tier2/test_sonar_clamp_contract.py:63`). The real `query_perplexity`, `_sync_call` retry, breaker, clamp and deadline all run. No network: any socket attempt fails the test. |
| Environment | `L9_ENVIRONMENT=test`, `L9_ENRICHMENT_PROVIDER=perplexity` (scripted), `L9_SONAR_MODEL_CLAMP=sonar`, `L9_SONAR_CONTEXT_CLAMP=low`, Redis replaced by `FakeRedis` (`tests/unit/test_idempotency_store.py:33`), sweep store by the in-memory store of `tests/unit/test_enrichment_sweep.py:90`, PostgreSQL by none, or a disposable `EIE_TEST_DATABASE_URL` for sweep ledger cases only |
| Clock | Injected monotonic clock. Scripted delays advance it, with no real sleep. |
| Budgets | Converge `max_budget_tokens` = 6 000 (so budget exhaustion is reachable in 2 passes of the scripts); sweep cap $0.05 per tenant-day; `max_variations` 3; `max_passes` 3. Same for baseline and candidate. |
| Entity fixtures | 12 company entities of `config/domains/company.yaml` (6 with a known oracle value per requested field, 6 with no correct answer available, oracle = withheld), plus 4 plasticos Facility entities from `domains/plasticos` |
| Oracle | Per entity and field: the expected admitted value, or `withheld`. "Valid admitted field" = admitted (`handlers.admitted_fields`) and equal to the oracle. "Invalid admission" = admitted and not equal to the oracle, or admitted where the oracle is `withheld`. |
| Cost model | Estimated USD = tokens × `search_optimizer.MODEL_COST_PER_1K["sonar"]` × `CONTEXT_COST_MULTIPLIER["low"]` / 1000. Vendor cost stays UNKNOWN. |

### 8.2 Provider scripts

Each script is a per-request reply list consumed in order. `usage.total_tokens` is fixed per reply.

| Script | Per request |
|---|---|
| `S-OK` | valid JSON with the oracle values, field confidence 0.9, 400 tokens, 300 ms |
| `S-TIMEOUT` | raise a timeout after the effective timeout elapses |
| `S-503` | HTTP 503 |
| `S-429x1` | 429 once, then `S-OK` |
| `S-MALFORMED` | non-JSON prose, 350 tokens |
| `S-LOWQ` | valid JSON, oracle values, provider-asserted confidence 0.30 |
| `S-CONFLICT` | variation *k* returns a different value for the same field (3 distinct values over 3 variations), confidence 0.9 |
| `S-PARTIAL` | half the requested fields, oracle values, 0.9 |

### 8.3 Metrics (per case, baseline and candidate)

- `valid_admitted`: count.
- `invalid_admitted`: count.
- `provider_requests`: requests seen by the scripted client, the ground truth independent of C-K1.
- `tokens`: the sum of `usage.total_tokens` the client returned.
- `est_usd`: the cost model above.
- `latency_ms`: injected-clock time from handler entry to response.
- `fallback_invocations`: requests to any provider other than the primary.
- `per_field_confidence`.
- `provenance`: whether provider, model and citations are present.
- `terminal_state` and `reason`.

### 8.4 Rows

| ID | Witness (fixture × script) | Expected outcome | Frozen threshold |
|---|---|---|---|
| C01 | 6 oracle entities × `S-OK`, single-entity `enrich` and `converge` | No unnecessary fallback | `fallback_invocations` = 0. `provider_requests`(cand) ≤ `provider_requests`(base) per case. `valid_admitted`(cand) ≥ base per case. |
| C02 | 6 oracle entities × each of `S-TIMEOUT`, `S-503`, `S-MALFORMED`, `S-429x1` | Bounded authorized fallback **if supported**. With no second authorized provider, the expected baseline and candidate behavior is same-provider retry only. | Per variation, `provider_requests` ≤ 3. No request starts after the deadline (converge 25 s scope). `fallback_invocations` = 0 unless D3 admits a provider. `S-429x1` → `completed` with oracle values. `S-MALFORMED` → the variation is counted failed and never votes (`enrichment_orchestrator.py:588-590`). The breaker opens after 5 consecutive failures, after which `provider_requests` does not increase. |
| C03 | (a) converge with `max_budget_tokens` 6 000 × `S-OK` 400 tokens/request; (b) sweep with $0.05 cap; (c) deadline 0.5 s remaining; (d) `L9_ENRICHMENT_PROVIDER=deterministic` with `L9_ENVIRONMENT=production`; (e) a request naming any `SOURCE_REGISTRY` vendor | No further calls | (a) After `can_continue()` is false, 0 further requests; `convergence_reason` = `budget_exhausted`. (b) 0 requests after the reservation is refused. (c) 0 requests; reason `request_deadline_exhausted_before_provider_call`. (d) Settings refuse to load. (e) 0 vendor requests. |
| C04 | 6 oracle entities × `S-LOWQ`; 6 × `S-CONFLICT` | No confidence inflation; provenance preserved | Each field's admitted confidence ≤ min(max asserted, 1/#distinct) (§6.1). `S-CONFLICT` fields are withheld or admitted with confidence ≤ 1/3. `invalid_admitted`(cand) ≤ base. Provenance: base records none (O); a candidate admitting C-P must carry provider and model on 100% of admitted fields. |
| C05 | 6 oracle entities × `S-OK`, the same idempotency key submitted twice; the same with `S-429x1`; a sweep replayed with the same run id | No duplicate billable work beyond the existing contract | The second submission makes 0 requests. `S-429x1` makes exactly 2 requests for its variation. Sweep ledger: one reservation and one settlement per run. |
| C06 | All 12 company + 4 Facility entities × the script mix {S-OK 6, S-PARTIAL 2, S-LOWQ 2, S-CONFLICT 2, S-503 2, S-MALFORMED 2}, fixed seed | Improved admitted evidence or lower cost/calls without quality regression | Candidate is accepted only if (`Σ valid_admitted` ≥ base + 1, or `Σ provider_requests` ≤ 0.9 × base, or `Σ est_usd` ≤ 0.9 × base) **and** per case `invalid_admitted`(cand) ≤ base and `valid_admitted`(cand) ≥ base − 0. For C-K1 (and C-K2 if it is taken up), which are measurement/correctness deltas, the material improvement is correctness: `cost_summary` equals the tracker total, and `provider_calls` equals `provider_requests`, on 100% of cases. Behavior metrics must be byte-equal to baseline. |

A candidate that meets no C06 threshold is closed under X05 as a no-op, not activated.

## 9. Tests in scope (inventory)

Waterfall and helpers:
- `tests/test_waterfall_enrichment.py`
- `tests/test_waterfall_autoregister.py`. It never loads the shipped `provider_config.yaml`, so #1 is untested.
- `tests/contracts/test_waterfall_order_contract.py`
- `tests/contracts/test_prompt_envelope_contract.py`
- `tests/test_enrichment_sources.py`
- `tests/integration/test_consensus_enrichment.py`
- `tests/unit/services/enrichment/test_consensus.py`, `test_uncertainty.py`, `test_kb_resolver.py`
- `tests/contracts/test_contract_todos_gaps.py:265`

Active path:
- `tests/contracts/tier2/test_sonar_clamp_contract.py`
- `tests/test_cost_tracker.py`
- `tests/test_pplx_research.py`
- `tests/unit/test_canonical_converge_launch_contract.py`
- `tests/unit/test_circuit_breaker.py`
- `tests/unit/test_deadline_hierarchy.py`
- `tests/unit/test_perplexity_reply_json.py`
- `tests/unit/test_enrichment_non_json_reply.py`
- `tests/test_enrichment_orchestrator.py`
- `tests/unit/test_idempotency_store.py`
- `tests/unit/test_deterministic_enrichment.py`
- `tests/test_convergence_controller.py`
- `tests/integration/test_convergence_e2e.py`
- `tests/integration/test_converge_api.py`
- `tests/unit/test_enrichment_sweep.py`
- `tests/unit/test_audit_sweep_failure_integrity.py`
- `tests/contracts/tier2/test_enrichment_sweep_*`

Reachability: `tests/compliance/test_module_reachability.py`.

## 10. Residuals and unknowns

- **U:** whether `state.cost_summary` is persisted with `convergence_runs` (C-K2 store impact).
- **U:** A12 ZoomInfo endpoint correctness. It needs vendor documentation and no keyed call.
- **U:** actual vendor cost. Every cost here is an internal estimate. S10 is the only authorized live proof.
- **I:** a converge pass can overshoot `max_budget_tokens`, because the check is per pass. C03(a) measures the overshoot.
- Proposed CTO-QUESTIONs for D3:
  - Is any non-Perplexity provider approved? (C-A)
  - May `EnrichResponse` / `response.v2` gain provider provenance fields? (C-P)

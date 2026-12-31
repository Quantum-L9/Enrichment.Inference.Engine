"""
Settings — single source of truth for all configuration.
Loaded once at startup from env vars / .env file.

Platform integrations: Prefer the L9 Gate/SDK and TransportPacket actions
for third-party systems. Direct CRM/waterfall env fields below remain for legacy or
transitional code paths; new work should not add bespoke HTTP integrations here.

Integration fix applied (PR#21 merge pass):
    GAP-7: max_budget_tokens added as canonical field. convergence_controller.py
           reads getattr(settings, "max_budget_tokens", ...) and previously fell
           back to 30 000 because only max_budget_tokens_default existed.
           max_budget_tokens_default kept for backward compat.
"""

from __future__ import annotations

import json
from functools import lru_cache

import structlog
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .sonar_clamp import SONAR_CONTEXT_SIZES, SONAR_MODEL_IDS, validate_clamp_value

_logger = structlog.get_logger("config")

ENRICHMENT_PROVIDERS: frozenset[str] = frozenset(
    {"perplexity", "openai", "anthropic", "deepseek_pro", "deepseek_flash", "deterministic"}
)
# EIE-212-F002: the deterministic source invents numeric and boolean values that
# carry no marker, so the only place it can run is one that serves no real
# tenant. The set matches the SDK's unsigned `dev_mode` environments in
# app/main.py; staging and prod are signed, tenant-facing, and refused.
DETERMINISTIC_PROVIDER_ENVIRONMENTS: frozenset[str] = frozenset({"local", "dev", "test"})


class Settings(BaseSettings):
    perplexity_api_key: str = ""
    perplexity_model: str = "sonar-reasoning"
    # D11 operator spend clamp (app/core/sonar_clamp.py). When set, every
    # outbound Perplexity request uses exactly this model / search context size,
    # whatever the optimizer or the settings fallback chose. None (the default)
    # leaves requests unchanged. A value outside the Sonar model / low|medium|high
    # enums refuses at load. C-09: new controls, so the env names are
    # L9_SONAR_MODEL_CLAMP and L9_SONAR_CONTEXT_CLAMP.
    l9_sonar_model_clamp: str | None = None
    l9_sonar_context_clamp: str | None = None

    # EIE-009: which source `enrich` actually asks. "perplexity" is the live
    # paid provider. "deterministic" computes the answer locally from the entity
    # and the target schema (app/services/deterministic_provider.py), so the
    # whole business chain — enrich -> persist -> Gate -> CEG — is reproducible
    # in CI without provider egress. It is selected explicitly and never as a
    # fallback: a missing key, an outage, or an open circuit must still fail.
    # C-09 (EIE-212-F004): a new application control, so the env name is
    # L9_ENRICHMENT_PROVIDER.
    l9_enrichment_provider: str = "perplexity"
    # The SDK's runtime environment (local|dev|test|staging|prod). The SDK reads
    # it for its own preflight; Settings reads the same variable so the provider
    # guard below can refuse a synthetic source in a tenant-facing environment.
    l9_environment: str = "local"

    api_secret_key: str = ""
    api_key_hash: str = ""

    kb_dir: str = "/app/kb"

    redis_url: str = "redis://localhost:6379/0"

    default_consensus_threshold: float = 0.65
    default_max_variations: int = 5
    default_timeout_seconds: int = 120
    max_concurrent_variations: int = 3
    max_entities_per_batch: int = 50

    # CRM connectors carry no settings here. Credentials, mapping path and
    # activation for every provider live on the TrustedCRMConnector the
    # connector owner supplies (app/services/crm/writeback.py); the provider is
    # a registry key, not a settings field.

    # Legacy / direct enrichment providers (prefer gate/SDK for new integrations).
    clearbit_api_key: str = ""
    zoominfo_api_key: str = ""
    apollo_api_key: str = ""
    hunter_api_key: str = ""

    openai_api_key: str = ""
    anthropic_api_key: str = ""
    # P1 (D14): DeepSeek serves two providers, deepseek_pro and deepseek_flash.
    deepseek_api_key: str = ""
    # Models the llm providers send (app/services/providers/catalog.py). Each must
    # have a recorded list price; settings refuse one that has none.
    l9_openai_model: str = "gpt-6-luna"
    l9_anthropic_model: str = "claude-haiku-5-5"
    # DeepSeek's thinking mode (on by default at the vendor) bills reasoning
    # tokens. EIE sends it disabled unless the operator turns it on.
    l9_deepseek_thinking: bool = False
    # Generic operator model clamp, per provider: L9_PROVIDER_MODEL_CLAMPS as JSON,
    # e.g. {"openai": "gpt-6-luna", "deepseek_pro": "deepseek-flash"}. Pins what
    # that provider sends, whatever the setting above says. Perplexity keeps its
    # own clamp, L9_SONAR_MODEL_CLAMP / L9_SONAR_CONTEXT_CLAMP.
    l9_provider_model_clamps: dict[str, str] = Field(default_factory=dict)
    # Ordered llm providers tried when the primary (L9_ENRICHMENT_PROVIDER) fails a
    # call outright: transport error, retryable status after retries, open circuit.
    # Empty (the default) keeps single-provider behavior exactly. A listed provider
    # with no key is skipped with a recorded reason.
    l9_enrichment_fallback_providers: list[str] = Field(default_factory=list)
    # Vendor lookups (clearbit, zoominfo, apollo, hunter) asked once per enrich,
    # each contributing one reply. Empty by default.
    l9_enrichment_lookup_providers: list[str] = Field(default_factory=list)
    # A lookup is callable only with its base URL and per-call price set by the
    # operator (no endpoint or price is guessed; lanes/P1_MULTI_PROVIDER.md).
    l9_clearbit_base_url: str = ""
    l9_zoominfo_base_url: str = ""
    l9_apollo_base_url: str = ""
    l9_hunter_base_url: str = ""
    l9_clearbit_cost_usd_per_call: float | None = Field(default=None, ge=0)
    l9_zoominfo_cost_usd_per_call: float | None = Field(default=None, ge=0)
    l9_apollo_cost_usd_per_call: float | None = Field(default=None, ge=0)
    l9_hunter_cost_usd_per_call: float | None = Field(default=None, ge=0)
    # The confidence a lookup reply votes with. None: it carries none (counts 0).
    l9_lookup_asserted_confidence: float | None = Field(default=None, ge=0, le=1)

    # ── Constellation (Gate-only egress; seam audit 2026-09-02) ──────────
    # Gate is the only peer EIE addresses. There is no direct CEG / GRAPH /
    # SCORE / ROUTE URL and no inter-node shared secret: every outbound packet
    # goes to GATE_URL, signed with the SDK's L9_SIGNING_* material, and Gate
    # resolves the destination by action.
    gate_url: str = "http://localhost:8080"
    # Explicit Gate registration (TASK-003). Registration is non-fatal to process
    # startup; a rejection degrades readiness, it does not stop the node serving.
    #
    # EIE-002: this default read False while .env.example line 103 sets
    # GATE_REGISTRATION_ENABLED=true. A deployment that simply omitted the variable
    # therefore never registered — no Gate route resolved to it — while /health
    # stayed green, because an un-attempted registration is None and only an
    # explicit False degraded. A node that is not registered is not usable, so the
    # default now matches the documented deployment contract, and health reports
    # the registration state by name (see app/main.py health_check).
    gate_registration_enabled: bool = True
    gate_internal_url: str = ""  # URL the Gate dispatches to; empty → derived default
    gate_admin_token: str = ""
    # Seconds between re-registration attempts. Registration is reconciliation,
    # not a one-shot: a Gate that restarts, loses its registry, or was unreachable
    # at this node's startup leaves the node running and unroutable until someone
    # restarts the process. The loop closes that without a restart. 0 disables it.
    # C-09 (EIE-212-F004): env name L9_GATE_REREGISTRATION_INTERVAL_SECONDS.
    l9_gate_reregistration_interval_seconds: float = 300.0
    # GATE-KEY-01: comma-separated key ids Gate signs with. Applies only while
    # Gate-only ingress is enforced (L9_ENFORCE_GATE_ONLY_INGRESS, required in
    # staging/prod; switched off elsewhere, nothing below runs). When set,
    # /v1/execute refuses a packet signed under any other id, and in staging/prod
    # it also refuses an hmac-sha256 Gate signature. Unset in staging/prod refuses
    # startup: the node raises before it accepts connections. Unset in any other
    # environment runs the Gate claim checks only and logs a warning. Authority:
    # install_gate_only_ingress / resolve_gate_key_binding / gate_ingress_violation
    # in app/middleware/gate_ingress.py. Env L9_GATE_SIGNING_KEY_IDS.
    l9_gate_signing_key_ids: str = ""
    # GRAPH-IDENT-02: the CEG `sync` contract for post-enrichment graph sync is
    # read per tenant from the tenant's own spec (tenant id == domain spec id;
    # `sync.endpoints[]`, the owner-native `path` / `targetnode` / `idproperty`
    # keys of Cognitive.Engine.Graphs' SyncEndpointSpec) by
    # app/engines/packet_router.py. These two values are the clearly labeled
    # FALLBACK, used only when that spec declares no resolvable sync endpoint;
    # every use is logged as `graph_sync_contract_resolved` with
    # `source="settings_fallback"` and the id it stood in for. Both default to
    # "": a tenant without a spec-declared endpoint fails closed (no sync is
    # sent, `graph_sync_skipped_no_contract` names it). A fallback endpoint
    # declares no typed row (the row schema is the tenant spec's declared
    # types), so even a configured fallback sends nothing: every row is refused
    # as `graph_sync_refused_row_type`. plasticos declares its endpoint in
    # domains/plasticos/spec.yaml and needs no fallback.
    # D-9 (Cognitive.Engine.Graphs#386): send each observed relationship row's
    # provider association as `observed_association` so CEG cross-checks it
    # against its own tenant spec instead of trusting this node's mirror. Off
    # until the deployed CEG accepts the key (Cognitive.Engine.Graphs#422): an
    # older CEG refuses any unknown row key. Turn on before CEG's
    # OBSERVED_ASSOCIATION_REQUIRED.
    observed_association_send_enabled: bool = False
    # A completed canonical converge result is synced to CEG through the Gate
    # `sync` path, detached from the converge answer: the sync is scheduled
    # only after the answer is decided `completed`, runs outside the request
    # deadline, and its failure never changes the answer (the key stays pending
    # for the graph leg). Only the admitted `fields` of a completed result are
    # synced. Off restores the converge path with no graph sync at all. Env
    # CONVERGE_GRAPH_SYNC_ENABLED.
    converge_graph_sync_enabled: bool = True
    # Lane N17, joint retraction v1 (D15): a graph-inference-result output that
    # retracts a finding is recorded, and the converge values EIE derived purely
    # from that finding are withdrawn on the node sync row (`withdrawn_fields`;
    # app/engines/retraction_wire.py). Off: no retraction is read, no lineage is
    # stored and no withdrawal is sent; behaviour is byte-identical to before.
    # Env L9_GRAPH_RETRACTION_ENABLED.
    l9_graph_retraction_enabled: bool = False
    # Lane N20, joint conflict carrier v1 (D16 A): beside a provenance-governed
    # field F sent with no value, the node sync row carries F_state
    # (conflicting | unknown) and, when allowed, F_conflict (the candidates),
    # read from the converge's field_evidence (app/engines/sync_field_set.py).
    # Off: no marker key is built or sent; behaviour is byte-identical to before.
    # Env L9_GRAPH_CONFLICT_MARKER_ENABLED.
    l9_graph_conflict_marker_enabled: bool = False
    # Campaign eie-domain-neutral-dogfood E5 (OD-4): request v2.1 observations
    # are qualified (per-field `evidence_classes` admissibility; a value every
    # other value precedes in `observed_at` supersedes them, anything else stays
    # conflicting) and become inference premises; each derivation names every
    # input's source (A8), and an observation-bearing request runs one inference
    # pass with no provider pass. Off: byte-identical to before.
    # Env L9_OBSERVATION_PREMISES_ENABLED.
    l9_observation_premises_enabled: bool = False
    # Which tenants the flag above applies to, comma-separated tenant ids. Empty:
    # every tenant, as before. It only narrows: with the flag off it does nothing.
    # A tenant whose requests carry observations and also want provider research
    # must not be covered, because such a request then plans no provider pass.
    # Env L9_OBSERVATION_PREMISES_TENANTS.
    l9_observation_premises_tenants: str = ""
    # Campaign eie-domain-neutral-dogfood E5b (proposed, not yet a contract): a
    # rule condition may compare two fields of the same entity (`value_from`)
    # with EQUALS, GT, LT, GTE or LTE. Its own flag, not the observation one:
    # the comparator is generic, works with or without observations, and is
    # verified and rolled out on its own. Off: a `value_from` condition never
    # holds, and a literal-only rule set is byte-identical.
    # Env L9_RULE_FIELD_REFERENCES_ENABLED.
    l9_rule_field_references_enabled: bool = False
    graph_sync_entity_type: str = ""
    graph_sync_id_property: str = ""
    # Lane L5-GUARD bounds (values only; the guard itself has no switch). While
    # a tenant's CEG two-writer contract is not proven live, the intents whose
    # shared fields were held back stay `deferred`; per tenant at most this many
    # are kept, none older than this many days. Past either bound the oldest is
    # dropped (`failed_terminal`, `deferral_bound:count|age`), logged as
    # `graph_intent_deferred_dropped` and counted. Env
    # L9_GRAPH_SYNC_DEFERRED_MAX_COUNT, L9_GRAPH_SYNC_DEFERRED_MAX_AGE_DAYS.
    l9_graph_sync_deferred_max_count: int = Field(default=10_000, gt=0)
    l9_graph_sync_deferred_max_age_days: float = Field(default=30.0, gt=0, allow_inf_nan=False)

    database_url: str = "postgresql+asyncpg://enrich:changeme@localhost:5432/enrich"

    domains_dir: str = "./domains"
    # No built-in cartridge. Empty means "the tenant's own cartridge" (identity
    # contract: tenant id == spec id); an operator may still pin one cartridge
    # for a single-tenant deployment with DEFAULT_DOMAIN.
    default_domain: str = ""

    max_budget_tokens: int = 50_000
    max_budget_tokens_default: int = 50_000
    token_rate_usd_per_1k: float = 0.005

    # Enrichment sweep (docs/contracts/enrichment-sweep.md). Off by default:
    # with the flag off both sweep actions refuse with `disabled`. The ceiling
    # bounds whatever daily budget a consumer requests; the effective daily
    # budget per tenant per UTC day is min(request, ceiling). C-09: L9_ names.
    l9_enrichment_sweep_enabled: bool = False
    # Candidate member `focus_fields` (contract section 8, revision 1). Off by
    # default: the member is then an unknown candidate member and that
    # candidate is rejected `invalid_candidate`, as before the revision. On: a
    # candidate may name the fields it wants researched; they only narrow the
    # targets CEG's readiness named, never add one.
    l9_enrichment_sweep_focus_fields_enabled: bool = False
    l9_sweep_max_daily_budget_usd: float = Field(default=5.0, gt=0)
    l9_sweep_max_candidates_per_request: int = Field(default=500, gt=0)
    l9_sweep_result_ttl_hours: float = Field(default=72.0, gt=0)
    l9_sweep_results_page_size: int = Field(default=50, gt=0)

    # Observed-association ingest (docs/contracts/observed-association-ingest.md).
    # Off by default: with the flag off the action is not advertised to Gate and
    # a direct call answers `refused/DISABLED`. It is a separate advertise flag
    # (not the sweep's): turn it on only where Gate owns the action
    # (GATE-OWN-01). The action also requires observed_association_send_enabled.
    # C-09: L9_ names.
    l9_observed_association_ingest_enabled: bool = False
    # Provider -> the Gate-attested source nodes allowed to claim it, as JSON,
    # e.g. {"odoo": ["odoo"]}. Empty by default: no provider is bound and every
    # call answers `refused/PROVIDER_NOT_BOUND`. Read through
    # `observed_association_ingest_sources`; anything malformed reads as {}.
    l9_observed_association_ingest_sources_json: str = ""
    # Relationship-evidence withdrawal v1 (lane N21, N21 contract v1 acceptance;
    # docs/contracts/observed-association-ingest.md *Withdrawal*). Off by
    # default: the ingest action refuses `op`, `evidence_version` and `reason` as
    # unknown keys, no row carries them and nothing is recorded, byte-identical
    # to before.
    l9_relationship_withdrawal_enabled: bool = False

    cb_failure_threshold: int = 5
    cb_cooldown_seconds: int = 60

    log_level: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=(".env", ".env.local"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_enrichment_provider(self) -> Settings:
        """Refuse an unknown provider, and refuse the synthetic one where it could persist.

        EIE-212-F002: `deterministic` marks the strings and lists it invents, but
        an int, a float or a bool cannot carry a prefix, so a synthetic
        ``annual_tonnage`` or ``is_certified`` would be persisted and synced to
        CEG indistinguishable from a researched value. Rather than a convention
        nobody can check at read time, the configuration is rejected at startup
        for every environment that serves tenants.
        """
        if self.l9_enrichment_provider not in ENRICHMENT_PROVIDERS:
            msg = (
                f"L9_ENRICHMENT_PROVIDER={self.l9_enrichment_provider!r} "
                f"is not one of {sorted(ENRICHMENT_PROVIDERS)}"
            )
            raise ValueError(msg)
        if (
            self.l9_enrichment_provider == "deterministic"
            and self.l9_environment not in DETERMINISTIC_PROVIDER_ENVIRONMENTS
        ):
            msg = (
                f"L9_ENRICHMENT_PROVIDER='deterministic' is refused for "
                f"L9_ENVIRONMENT={self.l9_environment!r}: the deterministic source "
                "synthesizes unmarked numeric and boolean values and is permitted only "
                f"in {sorted(DETERMINISTIC_PROVIDER_ENVIRONMENTS)}"
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def validate_sonar_clamps(self) -> Settings:
        """Refuse a spend clamp that names no real Sonar model or context size."""
        validate_clamp_value("L9_SONAR_MODEL_CLAMP", self.l9_sonar_model_clamp, SONAR_MODEL_IDS)
        validate_clamp_value(
            "L9_SONAR_CONTEXT_CLAMP", self.l9_sonar_context_clamp, SONAR_CONTEXT_SIZES
        )
        return self

    @model_validator(mode="after")
    def validate_provider_selection(self) -> Settings:
        """Refuse a fallback or lookup that names no provider entry."""
        from ..services.providers.catalog import LLM_PROVIDERS, LOOKUP_PROVIDERS

        fallbacks = self.l9_enrichment_fallback_providers
        for name in fallbacks:
            if name not in LLM_PROVIDERS:
                msg = (
                    f"L9_ENRICHMENT_FALLBACK_PROVIDERS names {name!r}, not one of "
                    f"{sorted(LLM_PROVIDERS)} (the deterministic source is never a fallback)"
                )
                raise ValueError(msg)
        if len(set(fallbacks)) != len(fallbacks) or self.l9_enrichment_provider in fallbacks:
            msg = "L9_ENRICHMENT_FALLBACK_PROVIDERS repeats a provider or names the primary"
            raise ValueError(msg)
        for name in self.l9_enrichment_lookup_providers:
            if name not in LOOKUP_PROVIDERS:
                msg = (
                    f"L9_ENRICHMENT_LOOKUP_PROVIDERS names {name!r}, "
                    f"not one of {sorted(LOOKUP_PROVIDERS)}"
                )
                raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def validate_provider_models(self) -> Settings:
        """Refuse a model or model clamp that has no recorded price."""
        from ..services.providers.catalog import LLM_PROVIDERS, PROVIDERS

        for setting, provider in (
            ("l9_openai_model", "openai"),
            ("l9_anthropic_model", "anthropic"),
        ):
            value = getattr(self, setting)
            if value not in PROVIDERS[provider].models:
                msg = (
                    f"{setting.upper()}={value!r} has no recorded price; "
                    f"one of {sorted(PROVIDERS[provider].models)}"
                )
                raise ValueError(msg)
        for provider, model in self.l9_provider_model_clamps.items():
            if provider not in LLM_PROVIDERS:
                msg = f"L9_PROVIDER_MODEL_CLAMPS names unknown provider {provider!r}"
                raise ValueError(msg)
            if provider == "perplexity":
                # Perplexity's requests pass its own clamp only (D11); an entry
                # here would be accepted and never applied.
                msg = "L9_PROVIDER_MODEL_CLAMPS cannot clamp perplexity; use L9_SONAR_MODEL_CLAMP"
                raise ValueError(msg)
            if model not in PROVIDERS[provider].models:
                msg = (
                    f"L9_PROVIDER_MODEL_CLAMPS[{provider!r}]={model!r} is not one of "
                    f"{sorted(PROVIDERS[provider].models)}"
                )
                raise ValueError(msg)
        return self

    @property
    def observed_association_ingest_sources(self) -> dict[str, list[str]]:
        """``L9_OBSERVED_ASSOCIATION_INGEST_SOURCES_JSON`` parsed; malformed reads as {}.

        The only accepted shape is an object mapping a non-blank provider to a
        list of non-blank source node names. Anything else binds no provider and
        is logged as an error, so a typo fails closed instead of refusing startup.
        """
        raw = self.l9_observed_association_ingest_sources_json.strip()
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = None
        if isinstance(parsed, dict) and all(
            isinstance(provider, str)
            and provider.strip()
            and isinstance(nodes, list)
            and all(isinstance(node, str) and node.strip() for node in nodes)
            for provider, nodes in parsed.items()
        ):
            return {provider: list(nodes) for provider, nodes in parsed.items()}
        _logger.error(
            "observed_association_ingest_sources_malformed",
            setting="L9_OBSERVED_ASSOCIATION_INGEST_SOURCES_JSON",
            fix='a JSON object of provider -> list of source node names, e.g. {"odoo": ["odoo"]}',
        )
        return {}

    @model_validator(mode="after")
    def align_legacy_token_budget(self) -> Settings:
        """If only MAX_BUDGET_TOKENS_DEFAULT was customized, apply it to max_budget_tokens."""
        if self.max_budget_tokens == 50_000 and self.max_budget_tokens_default != 50_000:
            self.max_budget_tokens = self.max_budget_tokens_default
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()

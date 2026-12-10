"""Provider catalog: every enrichment source EIE can select, in one place (P1, D14).

Two kinds of provider feed the active owner, ``enrichment_orchestrator.enrich_entity``:

* ``llm``: a chat model answering the prompt ``prompt_builder.build_prompt`` builds.
  Each reply is one variation and votes in ``consensus_engine.synthesize``.
* ``lookup``: a vendor data API (Clearbit, ZoomInfo, Apollo, Hunter) keyed by an
  identifier on the entity. Its mapped fields form one extra reply.

Nothing here selects a provider. Selection is the operator's: ``L9_ENRICHMENT_PROVIDER``,
``L9_ENRICHMENT_FALLBACK_PROVIDERS`` and ``L9_ENRICHMENT_LOOKUP_PROVIDERS``
(``app.core.config``). A provider with no key, or a lookup with no operator price,
reports ``unconfigured`` and is skipped with that reason. That is never a failure,
and never a fake value (L9-UNKNOWN-001).

Prices are vendor list prices in USD per 1M tokens, read from each vendor's
official pricing page on 2026-12-03 (lanes/P1_MULTI_PROVIDER.md, "Prices"). Where a
vendor has tiers, the higher tier is used, so a reply is never priced below what it
could have cost. A model with no recorded price is not selectable: settings refuse
it, so no reply is ever priced at zero by omission.

Perplexity keeps its own clamp (``app.core.sonar_clamp``) and its own cost owner
(the converge tracker's Sonar rate, the sweep's flat ``TOKEN_RATE_USD_PER_1K``). The
generic model clamp refuses it: ``L9_SONAR_MODEL_CLAMP`` is its only model clamp.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from ...core.sonar_clamp import SONAR_MODEL_IDS

ProviderKind = Literal["llm", "lookup"]

PERPLEXITY = "perplexity"
OPENAI = "openai"
ANTHROPIC = "anthropic"
DEEPSEEK_PRO = "deepseek_pro"
DEEPSEEK_FLASH = "deepseek_flash"
CLEARBIT = "clearbit"
ZOOMINFO = "zoominfo"
APOLLO = "apollo"
HUNTER = "hunter"


@dataclass(frozen=True)
class ModelPrice:
    """USD per 1M tokens."""

    input_per_1m: float
    output_per_1m: float


@dataclass(frozen=True)
class ProviderSpec:
    """One selectable provider."""

    name: str
    kind: ProviderKind
    key_setting: str
    # Settings field holding the model this provider sends (llm only). None means
    # the model is fixed by the provider entry itself (`fixed_model`).
    model_setting: str | None = None
    fixed_model: str | None = None
    # Models the operator may name, with their price (llm only).
    prices: Mapping[str, ModelPrice] = field(default_factory=dict)
    # Settings field holding the operator's per-call price (lookup only).
    price_setting: str | None = None

    @property
    def models(self) -> frozenset[str]:
        if self.name == PERPLEXITY:
            return SONAR_MODEL_IDS
        return frozenset(self.prices)


# OpenAI: https://developers.openai.com/api/docs/pricing (Standard tier, short context).
_OPENAI_PRICES = {
    "gpt-6-luna": ModelPrice(0.10, 0.50),
    "gpt-5.6-luna": ModelPrice(0.20, 1.20),
    "gpt-5.4-nano": ModelPrice(0.20, 1.25),
    "gpt-5.4-mini": ModelPrice(0.75, 4.50),
    "gpt-5-mini": ModelPrice(0.25, 2.00),
    "gpt-4.1-mini": ModelPrice(0.40, 1.60),
    "gpt-4o-mini": ModelPrice(0.15, 0.60),
}
# Anthropic: https://platform.claude.com/docs/en/about-claude/pricing. Haiku 5.5 is
# priced at its over-100K-prompt tier, the higher one.
_ANTHROPIC_PRICES = {
    "claude-haiku-5-5": ModelPrice(0.50, 2.50),
    "claude-haiku-4-5": ModelPrice(1.00, 5.00),
    "claude-sonnet-5-5": ModelPrice(2.00, 10.00),
    "claude-sonnet-5": ModelPrice(2.00, 10.00),
    "claude-sonnet-4-6": ModelPrice(3.00, 15.00),
}
# DeepSeek: https://api-docs.deepseek.com/quick_start/pricing, peak price, cache miss.
_DEEPSEEK_FLASH_PRICE = ModelPrice(0.30, 1.20)
_DEEPSEEK_PRO_PRICE = ModelPrice(1.32, 3.96)

PROVIDERS: dict[str, ProviderSpec] = {
    PERPLEXITY: ProviderSpec(PERPLEXITY, "llm", "perplexity_api_key", "perplexity_model"),
    OPENAI: ProviderSpec(OPENAI, "llm", "openai_api_key", "l9_openai_model", prices=_OPENAI_PRICES),
    ANTHROPIC: ProviderSpec(
        ANTHROPIC, "llm", "anthropic_api_key", "l9_anthropic_model", prices=_ANTHROPIC_PRICES
    ),
    # Two models of one vendor, selectable separately (D14 "deepseek pro and flash").
    # The generic clamp may pin either entry to the cheaper flash model.
    DEEPSEEK_PRO: ProviderSpec(
        DEEPSEEK_PRO,
        "llm",
        "deepseek_api_key",
        fixed_model="deepseek-v4-pro",
        prices={"deepseek-v4-pro": _DEEPSEEK_PRO_PRICE, "deepseek-flash": _DEEPSEEK_FLASH_PRICE},
    ),
    DEEPSEEK_FLASH: ProviderSpec(
        DEEPSEEK_FLASH,
        "llm",
        "deepseek_api_key",
        fixed_model="deepseek-flash",
        prices={"deepseek-flash": _DEEPSEEK_FLASH_PRICE},
    ),
    CLEARBIT: ProviderSpec(
        CLEARBIT, "lookup", "clearbit_api_key", price_setting="l9_clearbit_cost_usd_per_call"
    ),
    ZOOMINFO: ProviderSpec(
        ZOOMINFO, "lookup", "zoominfo_api_key", price_setting="l9_zoominfo_cost_usd_per_call"
    ),
    APOLLO: ProviderSpec(
        APOLLO, "lookup", "apollo_api_key", price_setting="l9_apollo_cost_usd_per_call"
    ),
    HUNTER: ProviderSpec(
        HUNTER, "lookup", "hunter_api_key", price_setting="l9_hunter_cost_usd_per_call"
    ),
}

LLM_PROVIDERS: frozenset[str] = frozenset(n for n, s in PROVIDERS.items() if s.kind == "llm")
LOOKUP_PROVIDERS: frozenset[str] = frozenset(n for n, s in PROVIDERS.items() if s.kind == "lookup")


def provider_model(name: str, settings: Any) -> str:
    """The model `name` sends under the operator's generic model clamp."""
    spec = PROVIDERS[name]
    model = spec.fixed_model or str(getattr(settings, spec.model_setting or "", "") or "")
    clamps = getattr(settings, "l9_provider_model_clamps", None) or {}
    clamped = clamps.get(name) if isinstance(clamps, Mapping) else None
    return str(clamped) if isinstance(clamped, str) and clamped else model


def unconfigured_reason(name: str, settings: Any) -> str | None:
    """None when `name` can be called; otherwise why it is skipped."""
    spec = PROVIDERS[name]
    if not str(getattr(settings, spec.key_setting, "") or ""):
        return "unconfigured: no API key"
    if spec.kind == "lookup":
        if not str(getattr(settings, f"l9_{name}_base_url", "") or ""):
            return "unconfigured: no base URL"
        price = getattr(settings, spec.price_setting or "", None)
        if price is None:
            return "unconfigured: no operator price per call"
    return None


def reply_cost_usd(
    name: str,
    model: str,
    *,
    prompt_tokens: int | None,
    completion_tokens: int | None,
    total_tokens: int,
) -> float:
    """List-price USD of one llm reply (not Perplexity).

    With no input/output split, every token is priced at the output rate, the
    higher one, so an unknown split never lowers the cost.
    """
    price = PROVIDERS[name].prices[model]
    if prompt_tokens is None or completion_tokens is None:
        return total_tokens * price.output_per_1m / 1_000_000
    return (
        prompt_tokens * price.input_per_1m + completion_tokens * price.output_per_1m
    ) / 1_000_000


def selected_llm_providers(settings: Any) -> list[str]:
    """The primary then the fallbacks, in order (llm providers only)."""
    primary = getattr(settings, "l9_enrichment_provider", PERPLEXITY)
    # Settings refuse an unknown name; anything else (a test double) is read as
    # Perplexity, as every non-deterministic value was before P1.
    chain = [primary if isinstance(primary, str) and primary in LLM_PROVIDERS else PERPLEXITY]
    for name in getattr(settings, "l9_enrichment_fallback_providers", None) or []:
        if name in LLM_PROVIDERS and name not in chain:
            chain.append(name)
    return chain


def max_token_rate_per_1k(settings: Any) -> float:
    """The highest list output rate (USD per 1K tokens) any selected non-Perplexity
    provider can be charged at. 0.0 when none is selected."""
    rates = [0.0]
    for name in selected_llm_providers(settings):
        if name == PERPLEXITY:
            continue
        rates.append(PROVIDERS[name].prices[provider_model(name, settings)].output_per_1m / 1000)
    return max(rates)


def lookup_cost_per_call_total(settings: Any) -> float:
    """Sum of the per-call prices of the configured, selected lookups."""
    total = 0.0
    for name in getattr(settings, "l9_enrichment_lookup_providers", None) or []:
        if name in LOOKUP_PROVIDERS and unconfigured_reason(name, settings) is None:
            total += getattr(settings, PROVIDERS[name].price_setting or "", 0.0) or 0.0
    return total

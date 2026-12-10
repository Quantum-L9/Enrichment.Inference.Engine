"""
Vendor lookup sources.

Each source implements the BaseSource interface. They are called from the
active enrichment owner through app/services/providers/lookup.py when the
operator lists them in L9_ENRICHMENT_LOOKUP_PROVIDERS (P1, D14).

Available sources:
- ClearbitSource: Company + contact enrichment via Clearbit API
- ZoomInfoSource: Company + contact enrichment via ZoomInfo API
- ApolloSource: Company + contact enrichment via Apollo.io API
- HunterSource: Contact email verification via Hunter.io API

LLM providers (Perplexity, OpenAI, Anthropic, DeepSeek) are not sources: they
answer the prompt through app/services/providers/transport.py.
"""

from .apollo import ApolloSource
from .base import BaseSource, EnrichmentResult, SourceConfig
from .clearbit import ClearbitSource
from .hunter import HunterSource
from .zoominfo import ZoomInfoSource

# Source class registry — maps provider names to implementations
SOURCE_REGISTRY: dict[str, type[BaseSource]] = {
    "clearbit": ClearbitSource,
    "zoominfo": ZoomInfoSource,
    "apollo": ApolloSource,
    "hunter": HunterSource,
}

__all__ = [
    "ApolloSource",
    "BaseSource",
    "ClearbitSource",
    "EnrichmentResult",
    "HunterSource",
    "SOURCE_REGISTRY",
    "SourceConfig",
    "ZoomInfoSource",
]

"""Vendor lookup providers in the active path (P1, D14).

Clearbit, ZoomInfo, Apollo and Hunter answer a lookup by identifier (company domain,
company name, contact email) rather than a prompt. The existing, unit-tested adapters in
``app/services/enrichment/sources`` do the HTTP and field mapping. This module is
the bridge that was missing (F17-ARCH004 blockers #3, A2, A19): it builds each
adapter's ``SourceConfig`` from ``Settings``, which are environment only, and turns its
``EnrichmentResult`` into one reply for ``consensus_engine.synthesize``.

Configuration is explicit. A lookup is callable only with all three of the following,
otherwise it reports ``unconfigured`` and is skipped:

* its key,
* its base URL, ``L9_<VENDOR>_BASE_URL``. No endpoint is guessed: A12 (ZoomInfo) and
  #9/A11 (Clearbit/Hunter path doubling) are unknown or conditional,
* its per-call price, ``L9_<VENDOR>_COST_USD_PER_CALL``.

It is charged that price, and counted (C-K1), only when its adapter sent a request.

Its reply keeps only fields the request asked for. It votes with the confidence the
operator asserts for lookups, ``L9_LOOKUP_ASSERTED_CONFIDENCE``. Without one it
carries no confidence, which ``normalize_confidence`` reads as 0, so it can never
inflate a field. The vendor attaches no confidence of its own.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any

import structlog

from ..enrichment.sources import SOURCE_REGISTRY
from ..enrichment.sources.base import SourceConfig
from ..perplexity_client import SonarResponse
from .catalog import PROVIDERS
from .spend import RequestCounter, count_request, counting_requests

logger = structlog.get_logger("provider_lookup")

# object_type -> the adapter domain it is looked up as. Anything else is skipped.
_COMPANY_TYPES = frozenset(
    {"company", "account", "organization", "facility", "supplier", "customer"}
)
_CONTACT_TYPES = frozenset({"contact", "person", "lead"})


def lookup_domain(object_type: str) -> str | None:
    kind = (object_type or "").strip().lower()
    if kind in _COMPANY_TYPES:
        return "company"
    if kind in _CONTACT_TYPES:
        return "contact"
    return None


def _first(entity: Mapping[str, Any], *keys: str) -> str:
    for key in keys:
        value = entity.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _domain_of(url: str) -> str:
    text = url.lower().removeprefix("https://").removeprefix("http://").removeprefix("www.")
    return text.split("/", 1)[0]


def lookup_payload(entity: Mapping[str, Any]) -> dict[str, str]:
    """The identifiers the adapters read, taken from the entity as given."""
    site = _first(entity, "company_domain", "domain", "website", "Website", "url")
    return {
        "company_domain": _domain_of(site) if site else "",
        "company_name": _first(entity, "company_name", "name", "Name", "title"),
        "entity_name": _first(entity, "name", "Name", "title"),
        "contact_email": _first(entity, "contact_email", "email", "Email"),
        "contact_first_name": _first(entity, "contact_first_name", "first_name"),
        "contact_last_name": _first(entity, "contact_last_name", "last_name"),
    }


def base_url(name: str, settings: Any) -> str:
    return str(getattr(settings, f"l9_{name}_base_url", "") or "").rstrip("/")


async def query_lookup(
    name: str,
    *,
    entity: Mapping[str, Any],
    object_type: str,
    target_schema: Mapping[str, Any] | None,
    settings: Any,
    timeout: float,
) -> SonarResponse | None:
    """One vendor lookup. None when the vendor returned nothing to vote with.

    Never raises for a vendor failure: the adapters return an error result, which
    is logged and dropped. A dropped lookup takes no part in consensus.
    """
    domain = lookup_domain(object_type)
    if domain is None:
        logger.info("lookup_skipped", provider=name, reason="unsupported_object_type")
        return None
    spec = PROVIDERS[name]
    config = SourceConfig(
        name=name,
        enabled=True,
        api_endpoint=base_url(name, settings),
        api_key=str(getattr(settings, spec.key_setting, "") or ""),
        timeout=max(1, int(timeout)),
        cost_per_call=getattr(settings, spec.price_setting or "", 0.0) or 0.0,
    )
    source = SOURCE_REGISTRY[name](config)
    start = time.monotonic()
    logger.info("lookup_request_effective", provider=name, domain=domain)
    # Count this lookup's own requests, then pass them to the enclosing counter:
    # a lookup is charged only when it sent a request.
    sent = RequestCounter()
    with counting_requests(sent):
        result = await source.enrich(domain, lookup_payload(entity))
    requests = sent.counts.get(name, 0)
    for _ in range(requests):
        count_request(name)
    cost = config.cost_per_call if requests else 0.0
    if result.error:
        logger.warning("lookup_failed", provider=name, error=result.error)
        return SonarResponse(
            data={"_raw": ""},
            tokens_used=0,
            model=name,
            latency_ms=int((time.monotonic() - start) * 1000),
            provider=name,
            cost_usd=cost,
        )
    fields = {
        k: v
        for k, v in result.data.items()
        if v not in (None, "", [], {}) and (not target_schema or k in target_schema)
    }
    # A lookup that found nothing the request asked for does not vote: an empty
    # reply in consensus would count against every value the other replies agree on.
    if not fields:
        logger.info("lookup_no_requested_fields", provider=name)
        return SonarResponse(
            data={"_raw": ""},
            tokens_used=0,
            model=name,
            latency_ms=int((time.monotonic() - start) * 1000),
            provider=name,
            cost_usd=cost,
        )
    confidence = getattr(settings, "l9_lookup_asserted_confidence", None)
    if confidence is not None:
        fields["confidence"] = confidence
    return SonarResponse(
        data=fields,
        tokens_used=0,
        model=name,
        latency_ms=int((time.monotonic() - start) * 1000),
        provider=name,
        cost_usd=cost,
    )

"""A non-JSON Sonar reply never reaches consensus (perplexity_client's {"_raw": ...})."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.engines.enrichment_orchestrator import (
    _is_non_json_reply,
    _process_variation_results,
    _reply_is_sufficient,
    enrich_entity,
)
from app.models.schemas import EnrichRequest
from app.services.perplexity_client import SonarResponse


def test_non_json_reply_is_a_failed_variation_not_a_field() -> None:
    """A {"_raw": ...} fallback never reaches consensus as an enriched field."""
    raw = SonarResponse(data={"_raw": '```json\n{"x": 1}\n```'}, tokens_used=5)
    good = SonarResponse(data={"industry": "plastics", "confidence": 0.9}, tokens_used=7)

    valid, raw_payloads, errors, tokens = _process_variation_results([raw, good], None)

    assert len(valid) == 1
    assert all("_raw" not in v for v in valid)
    assert "validation: non_json_reply" in errors
    assert tokens == 12
    assert len(raw_payloads) == 2


def test_null_reply_fails_only_its_own_variation() -> None:
    """A JSON null reply is a failed variation; its valid sibling still counts."""
    null = SonarResponse(data=None, tokens_used=3)  # type: ignore[arg-type]
    good = SonarResponse(data={"industry": "plastics", "confidence": 0.9}, tokens_used=7)

    valid, _raw_payloads, errors, tokens = _process_variation_results([null, good], None)

    assert len(valid) == 1
    assert any(e.startswith("validation:") for e in errors)
    assert tokens == 10


def test_non_json_first_reply_never_stops_collection() -> None:
    """A {"_raw": ...} first reply is never sufficient, so the budget is still spent."""
    raw = SonarResponse(data={"_raw": "not json"}, tokens_used=5)
    assert _reply_is_sufficient(raw, None, 0.0) is False


def test_parsed_object_that_carries_a_raw_key_is_not_the_fallback() -> None:
    """Only the parser's exact {"_raw": text} fallback is a failed reply."""
    assert _is_non_json_reply({"_raw": "text"}) is True
    assert _is_non_json_reply({"_raw": "x", "industry": "plastics"}) is False
    assert _is_non_json_reply(None) is False
    assert _is_non_json_reply(3) is False


@pytest.mark.asyncio
async def test_all_non_json_replies_fail_and_keep_their_raw_payloads() -> None:
    """When every reply is the fallback, the failed response still carries them."""
    request = EnrichRequest(
        entity={"Name": "Acme Recycling"}, object_type="Account", objective="Enrich"
    )
    settings = MagicMock()
    settings.perplexity_api_key = "test-key"
    settings.perplexity_model = "sonar"
    settings.max_concurrent_variations = 1
    settings.default_timeout_seconds = 30
    resolver = MagicMock()
    resolver.resolve = MagicMock(
        return_value={"context_text": "", "content_hash": "h", "fragment_ids": [], "kb_files": []}
    )
    raw = SonarResponse(data={"_raw": "not json"}, tokens_used=5, model="sonar")
    with patch(
        "app.engines.enrichment_orchestrator.query_perplexity",
        new_callable=AsyncMock,
        return_value=raw,
    ):
        response = await enrich_entity(request, settings, resolver)

    assert response.state == "failed"
    assert "non_json_reply" in (response.failure_reason or "")
    assert response.enrichment_payload is not None
    assert {"_raw": "not json"} in response.enrichment_payload["raw"]

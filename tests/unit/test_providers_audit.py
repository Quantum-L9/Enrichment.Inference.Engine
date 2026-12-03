"""Auditor findings for P1 (PR #532): multi-provider enrichment.

Every case drives the real code through transport fakes only (httpx.MockTransport
for the P1 transport, a fake SDK client for Perplexity). No request reaches a
network and nothing is paid.

1. C-K1 (Lane C §8.4, C06, frozen): ``provider_calls`` must equal
   ``provider_requests`` on 100% of cases. P1 counts one call per orchestrator
   attempt, so EIE's own retries inside a call (S-503: three requests) are not
   counted. ``test_provider_c_specs.py`` relaxes the frozen equality to ``<=``
   for S-503; this case holds the row as frozen.
2. The generic model clamp (``L9_PROVIDER_MODEL_CLAMPS``) accepts a
   ``perplexity`` entry, but nothing applies it: a Perplexity request still sends
   the unclamped model. The settings must either refuse that entry or the
   request must carry the clamped model.
3. A primary with no key makes a request anyway, with an empty credential. An
   unconfigured provider must report and skip, never egress (P1 audit point d).
"""

from __future__ import annotations

import json
from collections import Counter
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.engines import enrichment_orchestrator as orch
from app.models.schemas import EnrichRequest
from app.services import perplexity_client
from app.services.providers import transport
from app.services.providers.spend import spend_scope

pytestmark = [pytest.mark.unit]

SCHEMA = {"industry": "string", "employee_count": "integer"}
ANSWER = {"confidence": 0.9, "industry": "Plastics Recycling", "employee_count": 120}


class _KB:
    def resolve(self, **_: Any) -> dict[str, Any]:
        return {"context_text": "", "content_hash": "h", "fragment_ids": [], "kb_files": []}


def _settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "_env_file": None,
        "l9_environment": "test",
        "perplexity_api_key": "pplx-test",
        "openai_api_key": "oa-test",
        "deepseek_api_key": "ds-test",
        "max_concurrent_variations": 3,
        "default_timeout_seconds": 30,
    }
    base.update(overrides)
    return Settings(**base)


def _request() -> EnrichRequest:
    return EnrichRequest(
        entity={"name": "Acme"},
        object_type="Account",
        objective="enrich",
        schema=SCHEMA,
        max_variations=3,
    )


def _chat_ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": json.loads(request.content)["model"],
            "choices": [{"message": {"content": json.dumps(ANSWER)}}],
            "usage": {"prompt_tokens": 300, "completion_tokens": 100, "total_tokens": 400},
        },
    )


class _Router:
    """Per-host scripted replies; counts every HTTP request per host."""

    def __init__(self, replies: dict[str, Any]) -> None:
        self.replies = replies
        self.requests: Counter[str] = Counter()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests[request.url.host] += 1
        reply = self.replies.get(request.url.host)
        if reply is None:
            raise AssertionError(f"unscripted request to {request.url.host}")
        return reply(request)


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch) -> None:
    transport.reset_breakers()
    monkeypatch.setattr(transport, "_sleep_within_deadline", lambda backoff: True)


def _route(monkeypatch: pytest.MonkeyPatch, router: _Router) -> _Router:
    monkeypatch.setattr(transport, "HTTP_TRANSPORT", httpx.MockTransport(router))
    return router


async def test_c_k1_provider_calls_equal_provider_requests_under_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    router = _route(
        monkeypatch,
        _Router(
            {
                "api.openai.com": lambda r: httpx.Response(503, json={"error": "scripted"}),
                "api.deepseek.com": _chat_ok,
            }
        ),
    )
    settings = _settings(
        l9_enrichment_provider="openai", l9_enrichment_fallback_providers=["deepseek_flash"]
    )
    with spend_scope() as spend:
        await orch.enrich_entity(_request(), settings, _KB())
    assert router.requests["api.openai.com"] > 0
    assert spend.calls.get("openai", 0) == router.requests["api.openai.com"], (
        "C-K1 (frozen): provider_calls must equal provider_requests; "
        f"recorded {spend.calls.get('openai', 0)} for {router.requests['api.openai.com']} requests"
    )
    assert spend.calls.get("deepseek_flash", 0) == router.requests["api.deepseek.com"]


class _FakeSonarClient:
    """Stands in for the Perplexity SDK client; records each payload it is sent."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def with_options(self, **_: Any) -> _FakeSonarClient:
        return self

    def _create(self, **payload: Any) -> Any:
        self.sent.append(payload)
        raise RuntimeError("scripted: no reply needed")


async def test_a_perplexity_generic_clamp_is_refused_or_applied(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clamps = {"perplexity": "sonar"}
    try:
        settings = _settings(
            l9_enrichment_provider="perplexity",
            perplexity_model="sonar-pro",
            l9_provider_model_clamps=clamps,
        )
    except ValidationError:
        return  # refused at load: no request can carry an unclamped model
    client = _FakeSonarClient()
    monkeypatch.setattr(perplexity_client, "_get_client", lambda api_key: client)
    monkeypatch.setattr(perplexity_client, "get_settings", lambda: settings)
    monkeypatch.setattr(perplexity_client, "_sleep_within_deadline", lambda backoff: False)
    await orch.enrich_entity(_request(), settings, _KB())
    assert client.sent, "no Perplexity request was made"
    models = {p.get("model") for p in client.sent}
    assert models == {"sonar"}, (
        f"L9_PROVIDER_MODEL_CLAMPS={clamps} was accepted but Perplexity sent {sorted(models)}"
    )


@pytest.mark.parametrize("primary", ["openai", "deepseek_pro", "deepseek_flash"])
async def test_an_unconfigured_primary_makes_no_request(
    monkeypatch: pytest.MonkeyPatch, primary: str
) -> None:
    router = _route(
        monkeypatch, _Router({"api.openai.com": _chat_ok, "api.deepseek.com": _chat_ok})
    )
    key = "openai_api_key" if primary == "openai" else "deepseek_api_key"
    settings = _settings(l9_enrichment_provider=primary, **{key: ""})
    resp = await orch.enrich_entity(_request(), settings, _KB())
    assert sum(router.requests.values()) == 0, (
        f"{primary} has no key, yet {sum(router.requests.values())} request(s) left EIE "
        "with an empty credential"
    )
    assert resp.state == "failed"


# ── Re-audit at e2c5dd2: C-K1 for lookups ────────────────────────────────────
#
# 4. The lookup arm counts one request per configured lookup before the adapter
#    runs. A lookup that sends nothing (an object type no adapter serves, or an
#    entity with no identifier the adapter needs) is still counted, so the
#    frozen C-K1 equality (provider_calls == provider_requests) fails for it.


def _apollo_settings() -> Settings:
    return _settings(
        apollo_api_key="ap-test",
        l9_apollo_base_url="https://apollo.example",
        l9_apollo_cost_usd_per_call=0.02,
        l9_enrichment_lookup_providers=["apollo"],
    )


class _AsyncRecorder:
    """Stands in for httpx.AsyncClient in the Apollo adapter; counts requests."""

    sent = 0

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self._client = httpx.AsyncClient(
            transport=httpx.MockTransport(self._reply), timeout=kwargs.get("timeout")
        )

    @classmethod
    def _reply(cls, request: httpx.Request) -> httpx.Response:
        cls.sent += 1
        return httpx.Response(200, json={"organization": {}})

    async def __aenter__(self) -> httpx.AsyncClient:
        return self._client

    async def __aexit__(self, *exc: Any) -> None:
        await self._client.aclose()


@pytest.mark.parametrize(
    ("object_type", "entity"),
    [
        ("Opportunity", {"name": "Acme", "website": "https://acme.example"}),  # no adapter domain
        ("Account", {"name": "Acme"}),  # company lookup with no domain to send
    ],
    ids=["unsupported-object-type", "no-identifier"],
)
async def test_c_k1_a_lookup_that_sends_nothing_counts_nothing(
    monkeypatch: pytest.MonkeyPatch, object_type: str, entity: dict[str, Any]
) -> None:
    from app.services.enrichment.sources import apollo

    _AsyncRecorder.sent = 0
    monkeypatch.setattr(apollo.httpx, "AsyncClient", _AsyncRecorder)
    _route(monkeypatch, _Router({}))

    async def sonar(**_: Any) -> Any:
        return perplexity_client.SonarResponse(data=dict(ANSWER), tokens_used=10)

    monkeypatch.setattr(orch, "query_perplexity", sonar)
    request = EnrichRequest(
        entity=entity, object_type=object_type, objective="enrich", schema=SCHEMA, max_variations=1
    )
    with spend_scope() as spend:
        await orch.enrich_entity(request, _apollo_settings(), _KB())
    assert spend.calls.get("apollo", 0) == _AsyncRecorder.sent, (
        f"C-K1 (frozen): apollo recorded {spend.calls.get('apollo', 0)} request(s), "
        f"sent {_AsyncRecorder.sent}"
    )

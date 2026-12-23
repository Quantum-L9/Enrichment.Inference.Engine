"""P1 (D14): every provider is a first-class, selectable source of the active owner.

Lane spec: docs/campaigns/eie-capability-realization-ii-12-03-26/lanes/P1_MULTI_PROVIDER.md.

No test here reaches the network. The non-Perplexity transports run for real
(retry loop, breaker, clamp, cost) behind ``httpx.MockTransport``; Perplexity is
scripted at ``enrichment_orchestrator.query_perplexity``.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from pydantic import ValidationError
from structlog.testing import capture_logs

from app.core.config import Settings
from app.engines import enrichment_orchestrator as orch
from app.engines.convergence.cost_tracker import CostTracker
from app.engines.enrichment_sweep import actual_cost, money, reservation_estimate
from app.models.schemas import EnrichRequest
from app.services import perplexity_client
from app.services.perplexity_client import SonarResponse
from app.services.providers import catalog, transport
from app.services.providers.lookup import lookup_domain, lookup_payload
from app.services.providers.spend import spend_scope
from app.services.request_deadline import Deadline, deadline_scope

SCHEMA = {"industry": "string", "employee_count": "integer"}
ANSWER = {"confidence": 0.9, "industry": "Plastics Recycling", "employee_count": 120}


def _settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "_env_file": None,
        "l9_environment": "test",
        "perplexity_api_key": "pplx-test",
        "openai_api_key": "oa-test",
        "anthropic_api_key": "an-test",
        "deepseek_api_key": "ds-test",
        "max_concurrent_variations": 3,
        "default_timeout_seconds": 30,
    }
    base.update(overrides)
    return Settings(**base)


# ── HTTP scripting ───────────────────────────────────────────────────────────


class Script:
    """A per-request reply list for httpx.MockTransport; records what was sent."""

    def __init__(self, *replies: Callable[[httpx.Request], httpx.Response]) -> None:
        self.replies = list(replies)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return reply(request)

    def bodies(self) -> list[dict[str, Any]]:
        return [json.loads(r.content) for r in self.requests]


def chat_ok(data: dict[str, Any] | str = ANSWER, prompt: int = 300, completion: int = 100):
    content = data if isinstance(data, str) else json.dumps(data)

    def reply(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.anthropic.com":
            return httpx.Response(
                200,
                json={
                    "model": json.loads(request.content)["model"],
                    "content": [{"type": "text", "text": content}],
                    "usage": {"input_tokens": prompt, "output_tokens": completion},
                },
            )
        return httpx.Response(
            200,
            json={
                "model": json.loads(request.content)["model"],
                "choices": [{"message": {"content": content}}],
                "usage": {
                    "prompt_tokens": prompt,
                    "completion_tokens": completion,
                    "total_tokens": prompt + completion,
                },
            },
        )

    return reply


def status(code: int):
    return lambda request: httpx.Response(code, json={"error": "scripted"})


def timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("scripted timeout", request=request)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    transport.reset_breakers()
    # Retries must not sleep in a unit test; the deadline logic is covered by
    # tests/unit/test_deadline_hierarchy.py.
    monkeypatch.setattr(transport, "_sleep_within_deadline", lambda backoff: True)
    monkeypatch.setattr(transport, "HTTP_TRANSPORT", httpx.MockTransport(_refuse))


def _refuse(request: httpx.Request) -> httpx.Response:
    raise AssertionError(f"unscripted request to {request.url}")


def _script(monkeypatch: pytest.MonkeyPatch, script: Script) -> Script:
    monkeypatch.setattr(transport, "HTTP_TRANSPORT", httpx.MockTransport(script))
    return script


async def _query(name: str, settings: Settings) -> SonarResponse:
    payload = {
        "model": "sonar",
        "messages": [
            {"role": "system", "content": "Return strictly valid JSON."},
            {"role": "user", "content": "ENTITY DATA: Acme. Return strictly valid JSON."},
        ],
        "max_tokens": 900,
        "temperature": 0.7,
        "web_search_options": {"search_context_size": "high"},
        "search_domain_filter": ["example.com"],
    }
    return await transport.query_llm(name, payload, settings, timeout=10.0)


# ── Settings: selection is explicit and validated ────────────────────────────


class TestSettings:
    def test_defaults_keep_single_provider_behavior(self) -> None:
        s = _settings()
        assert s.l9_enrichment_provider == "perplexity"
        assert s.l9_enrichment_fallback_providers == []
        assert s.l9_enrichment_lookup_providers == []
        assert catalog.selected_llm_providers(s) == ["perplexity"]

    @pytest.mark.parametrize("name", ["openai", "anthropic", "deepseek_pro", "deepseek_flash"])
    def test_every_llm_provider_is_selectable_as_primary(self, name: str) -> None:
        assert _settings(l9_enrichment_provider=name).l9_enrichment_provider == name

    def test_unknown_fallback_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="FALLBACK"):
            _settings(l9_enrichment_fallback_providers=["gemini"])

    def test_deterministic_is_never_a_fallback(self) -> None:
        with pytest.raises(ValidationError, match="never a fallback"):
            _settings(l9_enrichment_fallback_providers=["deterministic"])

    def test_fallback_naming_the_primary_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="names the primary"):
            _settings(l9_enrichment_fallback_providers=["perplexity"])

    def test_lookup_must_be_a_lookup_provider(self) -> None:
        with pytest.raises(ValidationError, match="LOOKUP"):
            _settings(l9_enrichment_lookup_providers=["openai"])

    def test_clamp_must_name_a_priced_model(self) -> None:
        with pytest.raises(ValidationError, match="L9_PROVIDER_MODEL_CLAMPS"):
            _settings(l9_provider_model_clamps={"openai": "gpt-unknown"})
        with pytest.raises(ValidationError, match="L9_PROVIDER_MODEL_CLAMPS"):
            _settings(l9_provider_model_clamps={"deepseek_flash": "deepseek-v4-pro"})

    def test_model_without_a_recorded_price_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="no recorded price"):
            _settings(l9_openai_model="gpt-4o")

    def test_the_controls_are_read_from_their_env_names(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("L9_ENRICHMENT_FALLBACK_PROVIDERS", '["deepseek_flash", "anthropic"]')
        monkeypatch.setenv("L9_PROVIDER_MODEL_CLAMPS", '{"deepseek_pro": "deepseek-flash"}')
        monkeypatch.setenv("DEEPSEEK_API_KEY", "ds-env")
        s = Settings(_env_file=None)
        assert s.l9_enrichment_fallback_providers == ["deepseek_flash", "anthropic"]
        assert catalog.provider_model("deepseek_pro", s) == "deepseek-flash"
        assert s.deepseek_api_key == "ds-env"


# ── Catalog: models, clamps, unconfigured reasons, prices ────────────────────


class TestCatalog:
    def test_deepseek_ids_are_the_documented_ones(self) -> None:
        # https://api-docs.deepseek.com/quick_start/pricing (2026-12-03).
        assert catalog.PROVIDERS["deepseek_pro"].fixed_model == "deepseek-v4-pro"
        assert catalog.PROVIDERS["deepseek_flash"].fixed_model == "deepseek-flash"

    def test_generic_clamp_pins_the_model(self) -> None:
        s = _settings(l9_provider_model_clamps={"openai": "gpt-4o-mini"})
        assert catalog.provider_model("openai", s) == "gpt-4o-mini"
        assert catalog.provider_model("anthropic", s) == "claude-haiku-5-5"

    @pytest.mark.parametrize("name", ["openai", "anthropic", "deepseek_pro", "deepseek_flash"])
    def test_llm_without_key_is_unconfigured(self, name: str) -> None:
        s = _settings(openai_api_key="", anthropic_api_key="", deepseek_api_key="")
        assert catalog.unconfigured_reason(name, s) == "unconfigured: no API key"

    @pytest.mark.parametrize("name", ["clearbit", "zoominfo", "apollo", "hunter"])
    def test_lookup_needs_key_base_url_and_price(self, name: str) -> None:
        assert catalog.unconfigured_reason(name, _settings()) == "unconfigured: no API key"
        keyed = _settings(**{f"{name}_api_key": "k"})
        assert catalog.unconfigured_reason(name, keyed) == "unconfigured: no base URL"
        based = _settings(**{f"{name}_api_key": "k", f"l9_{name}_base_url": "https://v.example"})
        assert (
            catalog.unconfigured_reason(name, based) == "unconfigured: no operator price per call"
        )
        priced = _settings(
            **{
                f"{name}_api_key": "k",
                f"l9_{name}_base_url": "https://v.example",
                f"l9_{name}_cost_usd_per_call": 0.01,
            }
        )
        assert catalog.unconfigured_reason(name, priced) is None

    def test_cost_with_split_uses_input_and_output_prices(self) -> None:
        cost = catalog.reply_cost_usd(
            "deepseek_flash",
            "deepseek-flash",
            prompt_tokens=1_000_000,
            completion_tokens=1_000_000,
            total_tokens=0,
        )
        assert cost == pytest.approx(0.30 + 1.20)

    def test_cost_without_split_prices_every_token_at_output(self) -> None:
        cost = catalog.reply_cost_usd(
            "openai",
            "gpt-6-luna",
            prompt_tokens=None,
            completion_tokens=None,
            total_tokens=1_000_000,
        )
        assert cost == pytest.approx(0.50)


# ── Transport: request shape, retry, errors, breaker, cost ───────────────────


class TestTransportRequests:
    async def test_openai_body(self, monkeypatch: pytest.MonkeyPatch) -> None:
        script = _script(monkeypatch, Script(chat_ok()))
        reply = await _query("openai", _settings())
        (sent,) = script.requests
        body = json.loads(sent.content)
        assert str(sent.url) == "https://api.openai.com/v1/chat/completions"
        assert sent.headers["authorization"] == "Bearer oa-test"
        assert body["model"] == "gpt-6-luna"
        assert body["response_format"] == {"type": "json_object"}
        assert body["max_completion_tokens"] == 900
        # Perplexity-only keys never leave for another vendor.
        for key in ("web_search_options", "search_domain_filter", "temperature", "max_tokens"):
            assert key not in body
        assert reply.provider == "openai"
        assert reply.data["industry"] == "Plastics Recycling"
        assert reply.tokens_used == 400
        assert reply.cost_usd == pytest.approx((300 * 0.10 + 100 * 0.50) / 1e6)

    @pytest.mark.parametrize(
        ("name", "model"),
        [("deepseek_pro", "deepseek-v4-pro"), ("deepseek_flash", "deepseek-flash")],
    )
    async def test_deepseek_body(
        self, monkeypatch: pytest.MonkeyPatch, name: str, model: str
    ) -> None:
        script = _script(monkeypatch, Script(chat_ok()))
        reply = await _query(name, _settings())
        (body,) = script.bodies()
        assert str(script.requests[0].url) == "https://api.deepseek.com/chat/completions"
        assert body["model"] == model
        assert body["thinking"] == {"type": "disabled"}
        assert body["response_format"] == {"type": "json_object"}
        assert body["max_tokens"] == 900
        assert reply.provider == name

    async def test_deepseek_thinking_only_when_the_operator_enables_it(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        script = _script(monkeypatch, Script(chat_ok()))
        await _query("deepseek_flash", _settings(l9_deepseek_thinking=True))
        assert "thinking" not in script.bodies()[0]

    async def test_deepseek_pro_clamped_to_flash(self, monkeypatch: pytest.MonkeyPatch) -> None:
        script = _script(monkeypatch, Script(chat_ok()))
        reply = await _query(
            "deepseek_pro", _settings(l9_provider_model_clamps={"deepseek_pro": "deepseek-flash"})
        )
        assert script.bodies()[0]["model"] == "deepseek-flash"
        assert reply.cost_usd == pytest.approx((300 * 0.30 + 100 * 1.20) / 1e6)

    async def test_anthropic_body(self, monkeypatch: pytest.MonkeyPatch) -> None:
        script = _script(monkeypatch, Script(chat_ok()))
        reply = await _query("anthropic", _settings())
        (sent,) = script.requests
        body = json.loads(sent.content)
        assert str(sent.url) == "https://api.anthropic.com/v1/messages"
        assert sent.headers["x-api-key"] == "an-test"
        assert sent.headers["anthropic-version"] == transport.ANTHROPIC_VERSION
        assert body["model"] == "claude-haiku-5-5"
        assert body["system"] == "Return strictly valid JSON."
        assert [m["role"] for m in body["messages"]] == ["user"]
        assert reply.tokens_used == 400
        assert reply.data["employee_count"] == 120


@pytest.mark.parametrize("name", ["openai", "anthropic", "deepseek_pro", "deepseek_flash"])
class TestTransportOutcomes:
    async def test_timeout_is_retried_then_fails(
        self, monkeypatch: pytest.MonkeyPatch, name: str
    ) -> None:
        script = _script(monkeypatch, Script(timeout))
        with pytest.raises(transport.ProviderError, match="transport error"):
            await _query(name, _settings())
        assert len(script.requests) == transport._MAX_RETRIES

    async def test_5xx_is_retried_then_fails(
        self, monkeypatch: pytest.MonkeyPatch, name: str
    ) -> None:
        script = _script(monkeypatch, Script(status(503)))
        with pytest.raises(transport.ProviderError) as info:
            await _query(name, _settings())
        assert info.value.status_code == 503
        assert len(script.requests) == transport._MAX_RETRIES

    async def test_429_once_then_ok(self, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
        script = _script(monkeypatch, Script(status(429), chat_ok()))
        reply = await _query(name, _settings())
        assert len(script.requests) == 2
        assert reply.data["industry"] == "Plastics Recycling"

    async def test_4xx_is_not_retried(self, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
        script = _script(monkeypatch, Script(status(401)))
        with pytest.raises(transport.ProviderError) as info:
            await _query(name, _settings())
        assert info.value.status_code == 401
        assert len(script.requests) == 1

    async def test_malformed_reply_is_kept_raw(
        self, monkeypatch: pytest.MonkeyPatch, name: str
    ) -> None:
        _script(monkeypatch, Script(chat_ok("I could not find this company, sorry.")))
        reply = await _query(name, _settings())
        assert reply.data == {"_raw": "I could not find this company, sorry."}
        assert reply.tokens_used == 400

    async def test_non_json_body_is_a_provider_error(
        self, monkeypatch: pytest.MonkeyPatch, name: str
    ) -> None:
        _script(monkeypatch, Script(lambda r: httpx.Response(200, text="<html>gateway</html>")))
        with pytest.raises(transport.ProviderError, match="not JSON"):
            await _query(name, _settings())

    async def test_breaker_opens_and_stops_requests(
        self, monkeypatch: pytest.MonkeyPatch, name: str
    ) -> None:
        script = _script(monkeypatch, Script(status(401)))
        settings = _settings(cb_failure_threshold=2)
        for _ in range(2):
            with pytest.raises(transport.ProviderError):
                await _query(name, settings)
        sent = len(script.requests)
        with pytest.raises(RuntimeError, match="circuit_open"):
            await _query(name, settings)
        assert len(script.requests) == sent

    async def test_an_attempt_cut_short_by_the_deadline_is_not_a_failure(
        self, monkeypatch: pytest.MonkeyPatch, name: str
    ) -> None:
        script = _script(monkeypatch, Script(timeout))
        settings = _settings(cb_failure_threshold=1)
        for budget, sent in ((8.0, 1), (2.5, 1)):  # cut short, then no room to start
            with deadline_scope(Deadline.start(budget)), pytest.raises(TimeoutError):
                await _query(name, settings)
            assert len(script.requests) == sent
        assert transport.breaker_for(name, settings).failures == 0

    @pytest.mark.parametrize(
        ("budget", "steps"),
        [
            (60.0, (timeout, timeout, timeout)),  # full attempts: the provider is slow
            (8.0, (status(503), status(503), status(503))),
            (8.0, (status(503), timeout)),  # the retry was cut short after a real 503
        ],
    )
    async def test_a_provider_failure_under_a_deadline_is_counted(
        self, monkeypatch: pytest.MonkeyPatch, name: str, budget: float, steps: tuple[Any, ...]
    ) -> None:
        _script(monkeypatch, Script(*steps))
        settings = _settings(cb_failure_threshold=1)
        with deadline_scope(Deadline.start(budget)), pytest.raises(transport.ProviderError):
            await _query(name, settings)
        assert transport.breaker_for(name, settings).state == "open"

    async def test_the_key_is_never_logged(
        self, monkeypatch: pytest.MonkeyPatch, name: str
    ) -> None:
        _script(monkeypatch, Script(status(500)))
        with capture_logs() as logs, pytest.raises(transport.ProviderError):
            await _query(name, _settings())
        assert "-test" not in json.dumps(logs, default=str)


# ── Orchestrator: selection, fallback, lookups, spend ────────────────────────


class _KB:
    def resolve(self, **_: Any) -> dict[str, Any]:
        return {"context_text": "", "content_hash": "h", "fragment_ids": [], "kb_files": []}


def _request(**overrides: Any) -> EnrichRequest:
    fields: dict[str, Any] = {
        "entity": {"name": "Acme Recycling", "website": "https://www.acme-recycling.example/about"},
        "object_type": "Account",
        "objective": "enrich",
        "schema": SCHEMA,
        "max_variations": 3,
    }
    fields.update(overrides)
    return EnrichRequest(**fields)


class _Perplexity:
    """Scripted stand-in for query_perplexity: each call pops one outcome."""

    def __init__(self, *outcomes: Any) -> None:
        self.outcomes = list(outcomes)
        self.calls = 0

    async def __call__(self, **_: Any) -> SonarResponse:
        self.calls += 1
        outcome = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def _sonar(data: dict[str, Any] = ANSWER, tokens: int = 400) -> SonarResponse:
    return SonarResponse(data=dict(data), tokens_used=tokens, model="sonar")


class _SonarSDK:
    """Fake Perplexity SDK client, so the real Perplexity transport runs (and
    counts its requests, C-K1) with no network."""

    def __init__(self, data: dict[str, Any] = ANSWER, tokens: int = 400) -> None:
        self.data = data
        self.tokens = tokens
        self.sent = 0
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def with_options(self, **_: Any) -> _SonarSDK:
        return self

    def _create(self, **payload: Any) -> Any:
        self.sent += 1
        message = SimpleNamespace(content=json.dumps(self.data))
        return SimpleNamespace(
            choices=[SimpleNamespace(message=message)],
            usage=SimpleNamespace(total_tokens=self.tokens),
            model=payload.get("model", "sonar"),
        )


def _sonar_sdk(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> _SonarSDK:
    client = _SonarSDK()
    monkeypatch.setattr(perplexity_client, "_get_client", lambda api_key: client)
    monkeypatch.setattr(perplexity_client, "get_settings", lambda: settings)
    return client


class TestOrchestrator:
    async def test_default_is_perplexity_only(self, monkeypatch: pytest.MonkeyPatch) -> None:
        pplx = _Perplexity(_sonar())
        monkeypatch.setattr(orch, "query_perplexity", pplx)
        resp = await orch.enrich_entity(_request(), _settings(), _KB())
        assert resp.state == "completed"
        assert pplx.calls == 1

    async def test_fallback_answers_when_the_primary_has_no_answer(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pplx = _Perplexity(RuntimeError("circuit_open"))
        monkeypatch.setattr(orch, "query_perplexity", pplx)
        script = _script(monkeypatch, Script(chat_ok()))
        settings = _settings(l9_enrichment_fallback_providers=["deepseek_flash"])
        with capture_logs() as logs:
            resp = await orch.enrich_entity(_request(max_variations=1), settings, _KB())
        assert resp.state == "completed"
        assert resp.fields["industry"] == "Plastics Recycling"
        assert pplx.calls == 1
        assert len(script.requests) == 1
        assert any(
            e["event"] == "provider_fallback" and e["next"] == "deepseek_flash" for e in logs
        )

    async def test_a_bad_answer_is_not_a_fallback_trigger(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pplx = _Perplexity(SonarResponse(data={"_raw": "prose"}, tokens_used=350, model="sonar"))
        monkeypatch.setattr(orch, "query_perplexity", pplx)
        settings = _settings(l9_enrichment_fallback_providers=["deepseek_flash"])
        resp = await orch.enrich_entity(_request(max_variations=1), settings, _KB())
        assert resp.state == "failed"
        assert "non_json_reply" in (resp.failure_reason or "")
        # _refuse would raise on any request to DeepSeek.

    async def test_unconfigured_fallback_is_skipped_with_a_reason(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pplx = _Perplexity(RuntimeError("down"))
        monkeypatch.setattr(orch, "query_perplexity", pplx)
        settings = _settings(
            deepseek_api_key="", l9_enrichment_fallback_providers=["deepseek_flash"]
        )
        with capture_logs() as logs:
            resp = await orch.enrich_entity(_request(max_variations=1), settings, _KB())
        assert resp.state == "failed"
        skipped = [e for e in logs if e["event"] == "provider_skipped"]
        assert skipped and skipped[0]["provider"] == "deepseek_flash"
        assert skipped[0]["reason"] == "unconfigured: no API key"

    async def test_every_fallback_failing_fails_the_variation(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(orch, "query_perplexity", _Perplexity(RuntimeError("down")))
        script = _script(monkeypatch, Script(status(503)))
        settings = _settings(l9_enrichment_fallback_providers=["openai"])
        resp = await orch.enrich_entity(_request(max_variations=1), settings, _KB())
        assert resp.state == "failed"
        assert len(script.requests) == transport._MAX_RETRIES

    async def test_non_perplexity_primary(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(orch, "query_perplexity", _Perplexity(AssertionError("not called")))
        script = _script(monkeypatch, Script(chat_ok()))
        settings = _settings(l9_enrichment_provider="anthropic")
        with spend_scope() as spend:
            resp = await orch.enrich_entity(_request(max_variations=1), settings, _KB())
        assert resp.state == "completed"
        assert script.requests[0].url.host == "api.anthropic.com"
        assert spend.calls == {"anthropic": 1}
        assert spend.priced_tokens == 400
        assert spend.cost_usd == pytest.approx((300 * 0.50 + 100 * 2.50) / 1e6)

    async def test_perplexity_spend_is_not_list_priced(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        settings = _settings()
        sdk = _sonar_sdk(monkeypatch, settings)
        with spend_scope() as spend:
            await orch.enrich_entity(_request(max_variations=1), settings, _KB())
        assert sdk.sent == 1
        assert spend.calls == {"perplexity": 1}
        assert spend.priced_tokens == 0
        assert spend.cost_usd == 0.0

    async def test_response_shape_is_unchanged(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(orch, "query_perplexity", _Perplexity(_sonar()))
        resp = await orch.enrich_entity(_request(max_variations=1), _settings(), _KB())
        assert "provider" not in resp.model_dump()
        assert set(resp.model_dump()) == set(type(resp)().model_dump())


class TestLookups:
    def test_object_type_maps_to_a_lookup_domain(self) -> None:
        assert lookup_domain("Account") == "company"
        assert lookup_domain("Facility") == "company"
        assert lookup_domain("Contact") == "contact"
        assert lookup_domain("Opportunity") is None

    def test_payload_reads_identifiers_from_the_entity(self) -> None:
        payload = lookup_payload({"name": "Acme", "website": "https://www.acme.example/x"})
        assert payload["company_domain"] == "acme.example"
        assert payload["company_name"] == "Acme"

    async def test_unconfigured_lookup_is_skipped(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(orch, "query_perplexity", _Perplexity(_sonar()))
        settings = _settings(l9_enrichment_lookup_providers=["clearbit"])
        with capture_logs() as logs, spend_scope() as spend:
            resp = await orch.enrich_entity(_request(max_variations=1), settings, _KB())
        assert resp.state == "completed"
        assert "clearbit" not in spend.calls
        assert any(
            e["event"] == "provider_skipped"
            and e["provider"] == "clearbit"
            and e["role"] == "lookup"
            for e in logs
        )

    @staticmethod
    def _apollo_settings() -> Settings:
        return _settings(
            apollo_api_key="ap-test",
            l9_apollo_base_url="https://apollo.example",
            l9_apollo_cost_usd_per_call=0.02,
            l9_lookup_asserted_confidence=0.9,
            l9_enrichment_lookup_providers=["apollo"],
        )

    async def test_configured_lookup_votes_and_is_charged(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The lookup covers the whole requested schema and agrees with the LLM.
        settings = self._apollo_settings()
        _sonar_sdk(monkeypatch, settings)
        schema = {"employee_count": "integer"}

        def apollo(request: httpx.Request) -> httpx.Response:
            assert request.url.host == "apollo.example"
            assert request.headers["X-Api-Key"] == "ap-test"
            return httpx.Response(200, json={"organization": {"estimated_num_employees": 120}})

        with respx_mock(apollo), spend_scope() as spend:
            resp = await orch.enrich_entity(
                _request(max_variations=1, schema=schema), settings, _KB()
            )
        assert resp.state == "completed"
        assert resp.fields == {"employee_count": 120}
        assert resp.variation_count == 1  # lookups are not variations
        assert spend.calls == {"perplexity": 1, "apollo": 1}
        assert spend.cost_usd == pytest.approx(0.02)

    async def test_a_partial_lookup_counts_in_agreement_like_any_reply(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The live consensus (consensus_engine.synthesize) measures agreement over
        every valid reply. A lookup covering only `employee_count` therefore halves
        agreement on `industry`, exactly as a partial LLM variation does. P1 keeps
        that admission contract unchanged (lanes/P1_MULTI_PROVIDER.md, section 6)."""
        monkeypatch.setattr(orch, "query_perplexity", _Perplexity(_sonar()))

        def apollo(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"organization": {"estimated_num_employees": 120}})

        with respx_mock(apollo):
            resp = await orch.enrich_entity(
                _request(max_variations=1), self._apollo_settings(), _KB()
            )
        assert resp.state == "completed"
        assert resp.fields == {"employee_count": 120}

    async def test_a_lookup_with_nothing_requested_does_not_vote(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An empty lookup reply would halve agreement on every field; it is dropped."""
        monkeypatch.setattr(orch, "query_perplexity", _Perplexity(_sonar()))

        def apollo(request: httpx.Request) -> httpx.Response:
            # `industry` maps to `company_industry`, which the request did not ask for.
            return httpx.Response(200, json={"organization": {"industry": "Plastics"}})

        with respx_mock(apollo), spend_scope() as spend:
            resp = await orch.enrich_entity(
                _request(max_variations=1), self._apollo_settings(), _KB()
            )
        assert resp.state == "completed"
        assert resp.fields == {"industry": "Plastics Recycling", "employee_count": 120}
        # The call was made, so it is still charged.
        assert spend.cost_usd == pytest.approx(0.02)

    async def test_a_failing_lookup_is_charged_and_does_not_vote(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(orch, "query_perplexity", _Perplexity(_sonar()))
        with respx_mock(status(500)), spend_scope() as spend:
            resp = await orch.enrich_entity(
                _request(max_variations=1), self._apollo_settings(), _KB()
            )
        assert resp.state == "completed"
        assert resp.fields["industry"] == "Plastics Recycling"
        assert spend.cost_usd == pytest.approx(0.02)


def respx_mock(handler: Callable[[httpx.Request], httpx.Response]):
    """Route the lookup adapters' httpx.AsyncClient to `handler`."""
    import respx

    router = respx.mock(assert_all_called=False)
    router.route().mock(side_effect=handler)
    return router


# ── PR #532 review findings ──────────────────────────────────────────────────


class TestReviewFindings:
    async def test_a_perplexity_fallback_sends_a_sonar_model(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Codex P2: the shared payload names the primary's model; Perplexity needs Sonar."""
        sent: list[dict[str, Any]] = []

        async def pplx(**kwargs: Any) -> SonarResponse:
            sent.append(kwargs["payload"])
            return _sonar()

        monkeypatch.setattr(orch, "query_perplexity", pplx)
        _script(monkeypatch, Script(status(503)))
        settings = _settings(
            l9_enrichment_provider="openai",
            l9_enrichment_fallback_providers=["perplexity"],
            perplexity_model="sonar",
        )
        resp = await orch.enrich_entity(_request(max_variations=1), settings, _KB())
        assert resp.state == "completed"
        (payload,) = sent
        assert payload["model"] == "sonar"

    async def test_no_lookup_starts_when_the_variations_used_the_deadline(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Codex P1: the lookup timeout is recomputed after the variations."""
        monkeypatch.setattr(orch, "query_perplexity", _Perplexity(_sonar()))
        budgets = iter([20.0, None])
        monkeypatch.setattr(orch, "provider_attempt_timeout", lambda fallback: next(budgets))
        settings = TestLookups._apollo_settings()
        with (
            respx_mock(lambda r: (_ for _ in ()).throw(AssertionError("lookup started"))),
            capture_logs() as logs,
            spend_scope() as spend,
        ):
            resp = await orch.enrich_entity(_request(max_variations=1), settings, _KB())
        assert resp.state == "completed"
        assert "apollo" not in spend.calls
        assert any(
            e["event"] == "provider_skipped"
            and e["provider"] == "apollo"
            and e["reason"] == "deadline"
            for e in logs
        )

    @pytest.mark.parametrize("vendor", ["hunter", "clearbit", "apollo", "zoominfo"])
    async def test_a_vendor_error_never_logs_the_key_or_identifiers(
        self, vendor: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Codex P1: Hunter puts api_key in the query string; the URL must not reach logs."""
        from app.services.enrichment.sources import SOURCE_REGISTRY
        from app.services.enrichment.sources.base import SourceConfig

        source = SOURCE_REGISTRY[vendor](
            SourceConfig(
                name=vendor,
                enabled=True,
                api_endpoint="https://vendor.example",
                api_key="sk-vendor-secret",
            )
        )
        domain = "contact" if vendor == "hunter" else "company"
        payload = {"contact_email": "jane@acme.example", "company_domain": "acme.example"}
        with respx_mock(status(401)), caplog.at_level("DEBUG"):
            result = await source.enrich(domain, payload)
        assert result.error
        # The key is never logged by anyone, httpx's own request line included
        # (Hunter sends it in X-API-KEY, never in the URL).
        assert "sk-vendor-secret" not in caplog.text
        # The adapter's own records carry no partner identifier.
        own = [r.getMessage() for r in caplog.records if r.name.startswith("app.")]
        assert own
        assert not any("jane@acme.example" in m or "acme.example" in m for m in own)


# ── Cost tracker and sweep ledger ────────────────────────────────────────────


class TestCost:
    def test_tracker_prices_non_perplexity_tokens_at_list_price(self) -> None:
        tracker = CostTracker(max_budget_tokens=10_000, rate_per_1k=0.0005)
        tracker.record_pass(1, 1000, priced_tokens=400, priced_cost_usd=0.002)
        assert tracker.total_tokens == 1000
        assert tracker.total_cost_usd == pytest.approx(600 * 0.0005 / 1000 + 0.002)

    def test_tracker_without_priced_spend_is_unchanged(self) -> None:
        tracker = CostTracker(max_budget_tokens=10_000, rate_per_1k=0.005)
        tracker.record_pass(1, 1000)
        assert tracker.total_cost_usd == pytest.approx(0.005)

    def test_tracker_refuses_priced_tokens_above_the_pass_total(self) -> None:
        with pytest.raises(ValueError):
            CostTracker(max_budget_tokens=10_000).record_pass(1, 10, priced_tokens=11)

    def test_reservation_never_underprices_a_selected_provider(self) -> None:
        flat = _settings(token_rate_usd_per_1k=0.0025)
        assert reservation_estimate(flat) == money(50_000 * 0.0025 / 1000)
        pro = _settings(token_rate_usd_per_1k=0.0025, l9_enrichment_provider="deepseek_pro")
        assert reservation_estimate(pro) == money(50_000 * 3.96 / 1_000_000)

    def test_reservation_includes_configured_lookups_per_pass(self) -> None:
        s = _settings(
            token_rate_usd_per_1k=0.0025,
            hunter_api_key="h",
            l9_hunter_base_url="https://h.example",
            l9_hunter_cost_usd_per_call=0.01,
            l9_enrichment_lookup_providers=["hunter"],
        )
        assert reservation_estimate(s) == money(50_000 * 0.0025 / 1000 + 0.01 * 3)

    def test_actual_cost_takes_the_larger_of_flat_and_tracked(self) -> None:
        s = _settings(token_rate_usd_per_1k=0.0025)
        est = money(1)
        flat_only = {"tokens_used": 1000}
        assert actual_cost(flat_only, s, est) == money(0.0025)
        tracked_higher = {
            "tokens_used": 1000,
            "feature_vector": {"cost_summary": {"total_cost_usd": 0.01}},
        }
        assert actual_cost(tracked_higher, s, est) == money(0.01)
        tracked_lower = {
            "tokens_used": 1000,
            "feature_vector": {"cost_summary": {"total_cost_usd": 0.0001}},
        }
        assert actual_cost(tracked_lower, s, est) == money(0.0025)
        malformed = {
            "tokens_used": 1000,
            "feature_vector": {"cost_summary": {"total_cost_usd": "x"}},
        }
        assert actual_cost(malformed, s, est) == money(0.0025)

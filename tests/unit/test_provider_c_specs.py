"""C01-C06 executable specifications over the P1 provider seam.

Lane C section 8 froze these rows before any candidate result
(docs/campaigns/eie-capability-realization-ii-12-03-26/lanes/C_PROVIDER_INTELLIGENCE.md).
P1 (D14) admits non-Perplexity providers, so C02's "bounded authorized fallback"
is now exercised for real: primary ``openai``, authorized fallback
``deepseek_flash``. Both run through the real transport (EIE's retry loop,
per-provider breaker, clamp, list-price cost) behind ``httpx.MockTransport``;
no request reaches the network.

Metrics per case, as frozen: ``provider_requests`` (requests the scripted
client saw, per host), ``fallback_invocations`` (requests to the fallback),
``valid_admitted`` / ``invalid_admitted`` against the oracle, and the spend the
orchestrator recorded (calls, list-price USD) against the scripted ground truth.

C03(a) converge token budget and C03(b) sweep reservation refusal are owned by
existing tests and are unchanged by P1:
``tests/test_cost_tracker.py`` / ``tests/test_convergence_controller.py``
(``budget_exhausted``) and
``tests/unit/test_enrichment_sweep.py::test_budget_stops_at_cap_and_ledger_persists_across_calls_in_one_day``.
P1's change to the reservation (never below a selected provider's list rate)
is asserted in ``tests/unit/test_providers.py::TestCost``.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.engines import enrichment_orchestrator as orch
from app.models.schemas import EnrichRequest
from app.services.idempotency import IdempotencyStore, tenant_scope
from app.services.providers import catalog, transport
from app.services.providers.spend import spend_scope
from app.services.request_deadline import Deadline, deadline_scope

pytestmark = [pytest.mark.unit]

PRIMARY = "api.openai.com"
FALLBACK = "api.deepseek.com"
SCHEMA = {"industry": "string", "employee_count": "integer"}

# Six oracle entities: the value each requested field must take when admitted.
ORACLE = {
    f"oracle-{i}": {"industry": industry, "employee_count": count}
    for i, (industry, count) in enumerate(
        [
            ("Plastics Recycling", 120),
            ("Polymer Compounding", 85),
            ("PET Reclamation", 240),
            ("HDPE Processing", 60),
            ("Film Recycling", 310),
            ("Resin Distribution", 45),
        ],
        start=1,
    )
}


class _KB:
    def resolve(self, **_: Any) -> dict[str, Any]:
        return {"context_text": "", "content_hash": "h", "fragment_ids": [], "kb_files": []}


def _settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "_env_file": None,
        "l9_environment": "test",
        "l9_enrichment_provider": "openai",
        "l9_enrichment_fallback_providers": ["deepseek_flash"],
        "openai_api_key": "oa-test",
        "deepseek_api_key": "ds-test",
        "max_concurrent_variations": 3,
        "default_timeout_seconds": 30,
    }
    base.update(overrides)
    return Settings(**base)


def _request(entity_id: str, **overrides: Any) -> EnrichRequest:
    fields: dict[str, Any] = {
        "entity": {"name": entity_id},
        "object_type": "Account",
        "objective": "enrich",
        "schema": SCHEMA,
        "max_variations": 3,
    }
    fields.update(overrides)
    return EnrichRequest(**fields)


# ── Provider scripts (section 8.2) ───────────────────────────────────────────

Reply = Callable[[httpx.Request], httpx.Response]


def _chat(content: str, prompt: int = 300, completion: int = 100) -> Reply:
    def reply(request: httpx.Request) -> httpx.Response:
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


def s_ok(entity_id: str, confidence: float = 0.9) -> Reply:
    return _chat(json.dumps({"confidence": confidence, **ORACLE[entity_id]}))


def s_lowq(entity_id: str) -> Reply:
    return s_ok(entity_id, confidence=0.30)


def s_partial(entity_id: str) -> Reply:
    return _chat(
        json.dumps({"confidence": 0.9, "industry": ORACLE[entity_id]["industry"]}), 300, 50
    )


def s_malformed(_: str) -> Reply:
    return _chat("I could not find structured data for this company.", 300, 50)


def s_503(_: str) -> Reply:
    return lambda request: httpx.Response(503, json={"error": "scripted"})


def s_timeout(_: str) -> Reply:
    def reply(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("scripted", request=request)

    return reply


class Router:
    """Routes by host to a per-host reply list; counts requests per host."""

    def __init__(self, primary: list[Reply], fallback: list[Reply] | None = None) -> None:
        self.scripts = {PRIMARY: list(primary), FALLBACK: list(fallback or [])}
        self.requests: Counter[str] = Counter()
        self.tokens: Counter[str] = Counter()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        self.requests[host] += 1
        replies = self.scripts.get(host) or []
        if not replies:
            raise AssertionError(f"unscripted request to {host}")
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        response = reply(request)
        if response.status_code == 200:
            self.tokens[host] += response.json()["usage"]["total_tokens"]
        return response

    @property
    def fallback_invocations(self) -> int:
        return self.requests[FALLBACK]


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch) -> None:
    transport.reset_breakers()
    monkeypatch.setattr(transport, "_sleep_within_deadline", lambda backoff: True)

    async def no_perplexity(**_: Any) -> Any:
        raise AssertionError("Perplexity is not part of these scripts")

    monkeypatch.setattr(orch, "query_perplexity", no_perplexity)


def _route(monkeypatch: pytest.MonkeyPatch, router: Router) -> Router:
    monkeypatch.setattr(transport, "HTTP_TRANSPORT", httpx.MockTransport(router))
    return router


def _admitted(entity_id: str, fields: dict[str, Any]) -> tuple[int, int]:
    """(valid_admitted, invalid_admitted) against the oracle."""
    oracle = ORACLE[entity_id]
    valid = sum(1 for k, v in fields.items() if k in oracle and v == oracle[k])
    return valid, len(fields) - valid


async def _enrich(request: EnrichRequest, settings: Settings, **kwargs: Any):
    with spend_scope() as spend:
        resp = await orch.enrich_entity(request, settings, _KB(), **kwargs)
    return resp, spend


# ── C01: no unnecessary fallback ─────────────────────────────────────────────


@pytest.mark.parametrize("entity_id", sorted(ORACLE))
async def test_c01_a_good_primary_never_invokes_the_fallback(
    monkeypatch: pytest.MonkeyPatch, entity_id: str
) -> None:
    router = _route(monkeypatch, Router([s_ok(entity_id)], [s_ok(entity_id)]))
    resp, _ = await _enrich(_request(entity_id), _settings())
    assert router.fallback_invocations == 0
    # The first complete reply short-circuits the rest of the variation budget.
    assert router.requests[PRIMARY] == 1
    assert _admitted(entity_id, resp.fields) == (2, 0)


# ── C02: bounded authorized fallback ─────────────────────────────────────────


@pytest.mark.parametrize("script", [s_timeout, s_503], ids=["S-TIMEOUT", "S-503"])
@pytest.mark.parametrize("entity_id", sorted(ORACLE)[:3])
async def test_c02_an_unanswered_primary_falls_back_within_bounds(
    monkeypatch: pytest.MonkeyPatch, entity_id: str, script: Callable[[str], Reply]
) -> None:
    router = _route(monkeypatch, Router([script(entity_id)], [s_ok(entity_id)]))
    resp, spend = await _enrich(_request(entity_id, max_variations=1), _settings())
    # Per variation: at most EIE's retry bound on the primary, then the fallback.
    assert router.requests[PRIMARY] == transport._MAX_RETRIES
    assert router.fallback_invocations == 1
    assert resp.state == "completed"
    assert _admitted(entity_id, resp.fields) == (2, 0)
    assert spend.calls == {"openai": 1, "deepseek_flash": 1}


async def test_c02_a_malformed_reply_is_a_failed_variation_not_a_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    router = _route(monkeypatch, Router([s_malformed("oracle-1")], [s_ok("oracle-1")]))
    resp, _ = await _enrich(_request("oracle-1", max_variations=1), _settings())
    assert router.fallback_invocations == 0
    assert resp.state == "failed"
    assert "non_json_reply" in (resp.failure_reason or "")


async def test_c02_429_once_completes_on_the_primary(monkeypatch: pytest.MonkeyPatch) -> None:
    router = _route(
        monkeypatch,
        Router([lambda r: httpx.Response(429, json={}), s_ok("oracle-2")], [s_ok("oracle-2")]),
    )
    resp, _ = await _enrich(_request("oracle-2", max_variations=1), _settings())
    assert router.requests[PRIMARY] == 2
    assert router.fallback_invocations == 0
    assert _admitted("oracle-2", resp.fields) == (2, 0)


async def test_c02_an_open_primary_breaker_stops_primary_requests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    router = _route(monkeypatch, Router([s_503("oracle-3")], [s_ok("oracle-3")]))
    settings = _settings(cb_failure_threshold=2)
    for _ in range(2):
        await _enrich(_request("oracle-3", max_variations=1), settings)
    sent = router.requests[PRIMARY]
    assert sent == 2 * transport._MAX_RETRIES
    resp, _ = await _enrich(_request("oracle-3", max_variations=1), settings)
    assert router.requests[PRIMARY] == sent  # the open circuit sends nothing
    assert resp.state == "completed"  # the fallback still answers
    assert router.fallback_invocations == 3


async def test_c02_without_an_authorized_fallback_there_is_no_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    router = _route(monkeypatch, Router([s_503("oracle-1")], [s_ok("oracle-1")]))
    resp, _ = await _enrich(
        _request("oracle-1", max_variations=1), _settings(l9_enrichment_fallback_providers=[])
    )
    assert router.fallback_invocations == 0
    assert resp.state == "failed"


# ── C03: no further calls past a limit ───────────────────────────────────────


async def test_c03c_an_exhausted_deadline_makes_no_request(monkeypatch: pytest.MonkeyPatch) -> None:
    router = _route(monkeypatch, Router([s_ok("oracle-1")], [s_ok("oracle-1")]))
    with deadline_scope(Deadline.start(budget_seconds=0.5)):
        resp, _ = await _enrich(_request("oracle-1"), _settings())
    assert sum(router.requests.values()) == 0
    assert resp.failure_reason == "request_deadline_exhausted_before_provider_call"


def test_c03d_the_deterministic_source_is_refused_in_production() -> None:
    with pytest.raises(ValidationError, match="deterministic"):
        Settings(_env_file=None, l9_enrichment_provider="deterministic", l9_environment="prod")


async def test_c03e_an_unlisted_vendor_is_never_called(monkeypatch: pytest.MonkeyPatch) -> None:
    import respx

    router = _route(monkeypatch, Router([s_ok("oracle-1")]))
    # Every vendor key is set, but no lookup is listed: nothing may reach a vendor.
    settings = _settings(
        clearbit_api_key="k",
        zoominfo_api_key="k",
        apollo_api_key="k",
        hunter_api_key="k",
        l9_enrichment_fallback_providers=[],
    )
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as vendors:
        resp, spend = await _enrich(
            _request("oracle-1", entity={"name": "oracle-1", "website": "https://acme.example"}),
            settings,
        )
    assert not vendors.calls
    assert set(spend.calls) == {"openai"}
    assert resp.state == "completed"
    assert router.fallback_invocations == 0


# ── C04: no confidence inflation ─────────────────────────────────────────────


@pytest.mark.parametrize("entity_id", sorted(ORACLE))
async def test_c04_low_asserted_confidence_is_never_raised(
    monkeypatch: pytest.MonkeyPatch, entity_id: str
) -> None:
    _route(monkeypatch, Router([s_lowq(entity_id)], [s_ok(entity_id)]))
    resp, _ = await _enrich(_request(entity_id), _settings())
    per_field = (resp.feature_vector or {}).get("per_field_confidence", {})
    assert per_field
    assert all(score <= 0.30 for score in per_field.values())


@pytest.mark.parametrize("entity_id", sorted(ORACLE))
async def test_c04_conflicting_variations_are_withheld(
    monkeypatch: pytest.MonkeyPatch, entity_id: str
) -> None:
    replies = [
        _chat(json.dumps({"confidence": 0.9, "industry": value}))
        for value in ("Alpha", "Beta", "Gamma")
    ]
    router = _route(monkeypatch, Router(replies))
    resp, _ = await _enrich(_request(entity_id), _settings(l9_enrichment_fallback_providers=[]))
    assert router.requests[PRIMARY] == 3
    # 1/3 agreement is below the consensus threshold: nothing is admitted.
    assert "industry" not in resp.fields
    assert _admitted(entity_id, resp.fields)[1] == 0


# ── C05: no duplicate billable work ──────────────────────────────────────────


class _FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    async def get(self, name: str) -> str | None:
        return self.data.get(name)

    async def set(
        self, name: str, value: str, ex: int | None = None, nx: bool = False
    ) -> bool | None:
        if nx and name in self.data:
            return None
        self.data[name] = value
        return True


@pytest.mark.parametrize("entity_id", sorted(ORACLE))
async def test_c05_a_replayed_request_makes_no_provider_request(
    monkeypatch: pytest.MonkeyPatch, entity_id: str
) -> None:
    router = _route(monkeypatch, Router([s_ok(entity_id)], [s_ok(entity_id)]))
    store = IdempotencyStore("redis://unused:6379/0", ttl=900)
    store.client = _FakeRedis()  # type: ignore[assignment]
    request = _request(entity_id, idempotency_key=f"c05-{entity_id}")
    first, _ = await _enrich(
        request, _settings(), idem_store=store, idempotency_scope=tenant_scope("t")
    )
    sent = sum(router.requests.values())
    second, spend = await _enrich(
        request, _settings(), idem_store=store, idempotency_scope=tenant_scope("t")
    )
    assert sum(router.requests.values()) == sent
    assert spend.calls == {}
    assert second == first


# ── C06: provider calls and cost are measured exactly ────────────────────────

MIX: list[tuple[str, Callable[[str], Reply]]] = [
    *[(e, s_ok) for e in sorted(ORACLE)],
    ("oracle-1", s_partial),
    ("oracle-2", s_partial),
    ("oracle-3", s_lowq),
    ("oracle-4", s_lowq),
    ("oracle-5", s_503),
    ("oracle-6", s_malformed),
]


@pytest.mark.parametrize(("entity_id", "script"), MIX, ids=[f"{e}-{s.__name__}" for e, s in MIX])
async def test_c06_recorded_calls_and_cost_equal_the_scripted_ground_truth(
    monkeypatch: pytest.MonkeyPatch, entity_id: str, script: Callable[[str], Reply]
) -> None:
    router = _route(monkeypatch, Router([script(entity_id)], [s_ok(entity_id)]))
    resp, spend = await _enrich(_request(entity_id), _settings())
    # One orchestrator call per variation per provider tried; EIE's retries stay
    # inside a call, so requests >= calls, equal when nothing was retried.
    assert spend.calls.get("openai", 0) <= router.requests[PRIMARY]
    if script is not s_503:
        assert spend.calls.get("openai", 0) == router.requests[PRIMARY]
    assert spend.calls.get("deepseek_flash", 0) == router.fallback_invocations
    expected = (
        router.tokens[PRIMARY] // 400 * (300 * 0.10 + 100 * 0.50) / 1e6
        if script in (s_ok, s_lowq)
        else None
    )
    if expected is not None and router.fallback_invocations == 0:
        assert spend.cost_usd == pytest.approx(expected)
    assert spend.priced_tokens == router.tokens[PRIMARY] + router.tokens[FALLBACK]
    assert spend.priced_tokens == resp.tokens_used
    _, invalid = _admitted(entity_id, resp.fields)
    assert invalid == 0
    assert catalog.unconfigured_reason("deepseek_flash", _settings()) is None

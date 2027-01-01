"""`converge` at its real limit of 25 s, with a provider that is slow.

One call may use all the time that is left, no call starts that cannot finish, and a
run that time stopped says so. The clock is a fake one, so nothing waits.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx
import pytest
from perplexity import Perplexity

from app.engines import handlers
from app.engines.domain_yaml_reader import DomainYamlReader
from app.services import perplexity_client
from app.services.kb_resolver import KBResolver
from app.services.providers import transport
from app.services.side_effect_coordinator import SideEffectReport
from tests.contracts.test_converge_request_v2_dispatch import _v2
from tests.contracts.test_failed_answer_status import V1
from tests.unit.test_enrich_deadline import (  # noqa: F401 (fixtures)
    FakeClock,
    SlowProvider,
    _packet,
    _provider,
    clock,
    saved,
)

pytestmark = [pytest.mark.unit]

FULL = {"confidence": 0.95, "website": "https://acme.example", "zip": "28202"}
HALF = {"confidence": 0.95, "zip": "28202"}


@pytest.fixture
def persisted(
    monkeypatch: pytest.MonkeyPatch,
    saved: list[dict[str, Any]],  # noqa: F811
) -> list[dict[str, Any]]:
    settings = handlers.get_settings()
    reader = DomainYamlReader(settings.domains_dir, require_published=False)
    monkeypatch.setattr(handlers, "_kb", KBResolver(settings.kb_dir))
    monkeypatch.setattr(handlers, "_domain_reader", reader)
    results: list[dict[str, Any]] = []

    async def persist(_tenant: str, _payload: Any, result: dict[str, Any], *_: Any, **__: Any):
        results.append(result)
        return SideEffectReport(key="k", persisted=True)

    monkeypatch.setattr(handlers, "_persist_and_sync", persist)
    return results


def _use_perplexity(monkeypatch: pytest.MonkeyPatch, provider: SlowProvider) -> None:
    settings = handlers.get_settings().model_copy(
        update={
            "l9_enrichment_provider": "perplexity",
            "l9_enrichment_fallback_providers": [],
            "perplexity_api_key": "k",
        }
    )
    client = Perplexity(
        api_key="k",
        max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(provider)),
    )
    monkeypatch.setattr(handlers, "get_settings", lambda: settings)
    monkeypatch.setattr(perplexity_client, "_get_client", lambda _key: client)


async def _converge(variations: int = 1, **overrides: Any) -> dict[str, Any]:
    payload = {**V1, "max_variations": variations, **overrides}
    return await handlers.handle_converge("plasticos", payload, _packet(25_000))


@pytest.mark.parametrize("perplexity", [True, False])
@pytest.mark.parametrize("variations", [1, 3])
@pytest.mark.parametrize("max_passes", [1, 3])
async def test_a_silent_provider_gets_one_call_and_the_stop_is_named(
    monkeypatch: pytest.MonkeyPatch,
    persisted: list[dict[str, Any]],
    clock: FakeClock,  # noqa: F811
    perplexity: bool,
    variations: int,
    max_passes: int,
) -> None:
    provider = _provider(monkeypatch, 60.0, FULL, clock=clock)
    if perplexity:
        _use_perplexity(monkeypatch, provider)
    answer = await _converge(variations, max_passes=max_passes)
    assert provider.timeouts == [pytest.approx(23.0, abs=0.1)]
    assert (answer["state"], answer["failure_reason"]) == ("degraded", "deadline_exhausted")
    assert answer["status"] == "failed", "it holds no value"
    assert persisted == []


@pytest.mark.parametrize("perplexity", [True, False])
async def test_an_error_without_time_for_its_retry_names_the_time_and_the_provider(
    monkeypatch: pytest.MonkeyPatch,
    persisted: list[dict[str, Any]],
    clock: FakeClock,  # noqa: F811
    perplexity: bool,
) -> None:
    """A 503 after 18.5 s: 4.5 s are left and a retry needs 5 s. `enrich` shows the text."""
    provider = _provider(monkeypatch, 18.5, FULL, 503, clock=clock)
    if perplexity:
        _use_perplexity(monkeypatch, provider)
    else:
        settings = handlers.get_settings().model_copy(
            update={"l9_enrichment_fallback_providers": []}
        )
        monkeypatch.setattr(handlers, "get_settings", lambda: settings)
    answer = await handlers.handle_enrich("acme", {**V1, "max_variations": 1}, _packet(25_000))
    assert len(provider.hosts) == 1
    assert answer["failure_reason"].startswith("request_deadline_exhausted: ")
    assert "no time left for a retry" in answer["failure_reason"]
    assert ("perplexity: " if perplexity else "openai: ") in answer["failure_reason"]


async def test_a_reply_shortly_before_the_end_is_an_answer(
    monkeypatch: pytest.MonkeyPatch,
    persisted: list[dict[str, Any]],
    clock: FakeClock,  # noqa: F811
) -> None:
    provider = _provider(monkeypatch, 21.5, FULL, clock=clock)
    answer = await _converge()
    assert len(provider.hosts) == 1
    assert answer["state"] == "completed"
    assert answer["fields"]["zip"] == "28202"
    assert len(persisted) == 1


async def test_a_pass_that_cannot_finish_is_not_started_and_what_was_found_is_kept(
    monkeypatch: pytest.MonkeyPatch,
    persisted: list[dict[str, Any]],
    clock: FakeClock,  # noqa: F811
) -> None:
    """After 19 s there are 4 s left for a second pass; it needs 5 s."""
    provider = _provider(monkeypatch, 19.0, HALF, clock=clock)
    answer = await _converge()
    assert len(provider.hosts) == 1
    assert (answer["state"], answer["failure_reason"]) == ("degraded", "deadline_exhausted")
    assert answer["fields"] == {"zip": "28202"}
    assert "status" not in answer, "a partial answer counts as answered"


@pytest.mark.parametrize("v2", [False, True])
async def test_a_completed_run_names_the_pass_that_time_cut(
    monkeypatch: pytest.MonkeyPatch,
    persisted: list[dict[str, Any]],
    clock: FakeClock,  # noqa: F811
    v2: bool,
) -> None:
    """The second pass had 13 s and got no answer. What the first one found stays usable."""
    provider = _provider(monkeypatch, 10.0, HALF, clock=clock)

    def silent_after_the_first(request: httpx.Request) -> httpx.Response:
        reply = provider(request)
        provider.seconds = 60.0
        return reply

    monkeypatch.setattr(transport, "HTTP_TRANSPORT", httpx.MockTransport(silent_after_the_first))
    found: dict[str, Any] = {"zip": "28202"}
    body = {**V1, "max_variations": 1}
    if v2:
        found = {"capacity_tons_month": 400.0}
        provider.reply = {"confidence": 0.95, **found}
        targets = [{"field": "capacity_tons_month"}, {"field": "contamination_tolerance"}]
        body = _v2(targets=targets, max_variations=1)
    answer = await handlers.handle_converge("plasticos", body, _packet(25_000))
    assert len(provider.hosts) == 2
    assert (answer["state"], answer["fields"]) == ("completed", found)
    assert ("contract_version" in answer) is v2
    assert answer["feature_vector"]["passes_cut_by_deadline"] == [2]
    assert len(persisted) == 1


async def test_the_answer_leaves_before_the_callers_timer(
    monkeypatch: pytest.MonkeyPatch, persisted: list[dict[str, Any]]
) -> None:
    async def stuck(**_: Any) -> None:
        await asyncio.sleep(30)

    monkeypatch.setattr(handlers, "run_convergence_loop", stuck)
    start = time.monotonic()
    answer = await handlers.handle_converge("plasticos", dict(V1), _packet(1_500))
    assert time.monotonic() - start < 1.4
    assert answer["state"] == "degraded"

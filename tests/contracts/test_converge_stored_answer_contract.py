"""Converge contract v1 rule 4: a repeated, completed operation is answered from the store.

Contract: ``docs/contracts/converge/v1.md`` rule 4 (it governs v2 requests too).
The real handler runs over the in-memory Redis of the store's own unit suite;
the loop is stubbed, so its call count is the number of paid researches.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock

import pytest

pytest.importorskip("perplexity", reason="app.engines.handlers needs the provider runtime")

from app.engines import handlers
from app.models.schemas import EnrichResponse
from app.services.idempotency import IdempotencyStore
from tests.contracts.test_converge_contract_v1 import _request, runtime, stub_loop
from tests.contracts.test_converge_request_v2_dispatch import TARGETS, _v2
from tests.unit.test_idempotency_store import FakeRedis

pytestmark = pytest.mark.asyncio

__all__ = ["runtime", "stub_loop"]  # the shared fixtures

KEY = "odoo:enrichment:plasticos:plasticos.enrichment.run:7"


@pytest.fixture
def redis(runtime: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> FakeRedis:
    fake = FakeRedis()
    store = IdempotencyStore("redis://unused:6379/0", ttl=900)
    store.client = fake  # type: ignore[assignment]
    monkeypatch.setattr(handlers, "_idem", store)
    return fake


@pytest.fixture
def research(stub_loop: AsyncMock) -> AsyncMock:
    """Each paid research finds another value, so a recomputed answer is visible."""
    found = iter(range(28000, 29000))

    async def run(**_: Any) -> EnrichResponse:
        return EnrichResponse(
            state="completed", fields={"zip": str(next(found))}, processing_time_ms=1
        )

    stub_loop.side_effect = run
    return stub_loop


async def test_a_repeated_operation_returns_the_stored_answer_without_research(
    redis: FakeRedis, research: AsyncMock, runtime: dict[str, Any]
) -> None:
    first = await handlers.handle_converge("plasticos", _request())
    second = await handlers.handle_converge("plasticos", _request())

    assert first["state"] == "completed"
    assert second == first
    assert research.await_count == 1, "a repeated request costs nothing"
    assert runtime["persist"].call_count == 1


async def test_what_the_record_says_now_does_not_make_it_another_operation(
    redis: FakeRedis, research: AsyncMock
) -> None:
    """The key names the operation; only record, cartridge and targets must agree."""
    first = await handlers.handle_converge("plasticos", _request())
    entity = {**_request()["entity"], "name": "Acme Recycling LLC", "phone": "+1 704 555 0100"}
    again = _request(entity=entity, consensus_threshold=0.6, max_variations=2)
    assert await handlers.handle_converge("plasticos", again) == first
    assert research.await_count == 1


@pytest.mark.parametrize(
    "change",
    [
        {"entity": {"name": "Other", "id": "res.partner:56"}},
        {"schema": {"zip": "string"}},
        {"schema": {**_request()["schema"], "zip": "integer"}},
        {"graph_only_targets": True},
        {"kb_context": "other-cartridge"},
    ],
    ids=["record", "fewer-targets", "target-type", "graph-only-targets", "cartridge"],
)
async def test_another_request_under_the_same_key_is_researched_not_answered(
    redis: FakeRedis, research: AsyncMock, change: dict[str, Any]
) -> None:
    first = await handlers.handle_converge("plasticos", _request())
    stored = dict(redis.data)
    other = await handlers.handle_converge("plasticos", _request(**change))

    assert research.await_count == 2
    assert other["state"] == "completed"
    assert other["fields"] != first["fields"]
    assert redis.data == stored, "the key keeps the answer of the operation that bound it"


async def test_another_tenants_or_another_key_is_another_operation(
    redis: FakeRedis, research: AsyncMock
) -> None:
    await handlers.handle_converge("plasticos", _request())
    await handlers.handle_converge("plasticos", _request(idempotency_key=f"{KEY}:attempt-2"))
    await handlers.handle_converge("synthco", _request())
    assert research.await_count == 3


@pytest.mark.parametrize("state", ["failed", "degraded"])
async def test_only_a_completed_answer_is_stored(
    redis: FakeRedis, stub_loop: AsyncMock, state: str
) -> None:
    stub_loop.return_value = EnrichResponse(state=state, failure_reason="no_valid_responses")
    for _ in range(2):
        result = await handlers.handle_converge("plasticos", _request())
        assert result["state"] == state
    assert stub_loop.await_count == 2
    assert redis.data == {}


async def test_an_answer_no_store_made_durable_is_not_stored(
    redis: FakeRedis, research: AsyncMock, runtime: dict[str, Any]
) -> None:
    runtime["persist"].side_effect = RuntimeError("db down")
    result = await handlers.handle_converge("plasticos", _request())
    assert result["state"] == "failed"
    assert redis.data == {}


@pytest.mark.parametrize("failure", ["absent", "raises", "hangs"])
async def test_without_a_working_store_the_request_runs_as_before(
    redis: FakeRedis,
    research: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
) -> None:
    async def broken(*_: Any, **__: Any) -> Any:
        if failure == "hangs":
            await asyncio.sleep(3600)
        raise ConnectionError("redis down")

    if failure == "absent":
        monkeypatch.setattr(handlers, "_idem", None)
    else:
        monkeypatch.setattr(handlers, "_ANSWER_STORE_SECONDS", 0.01)
        monkeypatch.setattr(redis, "get", broken)
        monkeypatch.setattr(redis, "set", broken)
    for _ in range(2):
        result = await handlers.handle_converge("plasticos", _request())
        assert result["state"] == "completed"
    assert research.await_count == 2


async def test_without_a_key_nothing_is_stored(redis: FakeRedis, research: AsyncMock) -> None:
    for _ in range(2):
        await handlers.handle_converge("plasticos", _request(idempotency_key=None))
    assert research.await_count == 2
    assert redis.data == {}


async def test_a_v2_answer_is_replayed_whole_and_never_to_a_v1_request(
    redis: FakeRedis, runtime: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Real loop: evidence, proposals and resolution come back exactly as answered."""
    loop = AsyncMock(side_effect=handlers.run_convergence_loop)
    monkeypatch.setattr(handlers, "run_convergence_loop", loop)

    first = await handlers.handle_converge("plasticos", _v2())
    assert first["state"] == "completed" and first["field_evidence"] and first["resolution"]
    assert await handlers.handle_converge("plasticos", _v2()) == first
    assert loop.await_count == 1

    await handlers.handle_converge("plasticos", _v2(targets=[dict(t) for t in TARGETS[:1]]))
    assert loop.await_count == 2
    v1 = await handlers.handle_converge("plasticos", _request(idempotency_key="run:7:attempt:1"))
    assert v1.get("field_evidence") is None
    assert loop.await_count == 3

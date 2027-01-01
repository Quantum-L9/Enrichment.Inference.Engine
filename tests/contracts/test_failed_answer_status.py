"""A failed answer says so where Gate and the Gate SDK read it (converge v1.md, rule 2).

Both count an answer by `status` and read no `state`. The answers here come from the live
handlers; only the convergence loop or the provider call is replaced where a case needs it.

Not marked `unit`: `app.engines.handlers` needs the provider runtime.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import jsonschema
import pytest
import yaml

pytest.importorskip("perplexity", reason="app.engines.handlers needs the provider runtime")

from constellation_node_sdk import NodeRuntimeConfig, create_node_app
from constellation_node_sdk.runtime.handlers import clear_handlers, register_handler
from constellation_node_sdk.transport import create_transport_packet
from constellation_node_sdk.transport.provenance import RoutingProvenance
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.engines import handlers
from app.engines.convergence_controller import DEADLINE_EXHAUSTED_REASON
from app.engines.domain_yaml_reader import DomainYamlReader
from app.models.schemas import EnrichResponse
from app.services.kb_resolver import KBResolver
from app.services.side_effect_coordinator import get_side_effect_coordinator
from tests.contracts.fixtures.odoo_consumer.gate_mappers_vendored import map_converge_response

ROOT = Path(__file__).resolve().parents[2]
NODE = "enrichment-engine"
ENTITY = {"name": "Acme Recycling", "city": "Charlotte", "id": "res.partner:55"}
V1 = {
    "entity": ENTITY,
    "object_type": "plasticos",
    "objective": "probe",
    "schema": {"website": "string", "zip": "string"},
}
WRONG_PIN = {
    "contract": "eie.converge.request/v2",
    "cartridge": {"id": "plasticos", "version": "9.9.9"},
    "node": "Facility",
    "targets": [{"field": "name"}],
    "entity": ENTITY,
    "object_type": "res.partner",
    "objective": "probe",
}
FAILED_LOOP = EnrichResponse(state="failed", failure_reason="all_passes_failed: no_valid_responses")
DEADLINE = {"state": "failed", "failure_reason": DEADLINE_EXHAUSTED_REASON}


@pytest.fixture
def loop(monkeypatch: pytest.MonkeyPatch) -> Iterator[AsyncMock]:
    """The live handlers with a replaceable convergence loop and no outside effect."""
    settings = Settings(l9_enrichment_provider="deterministic", l9_environment="test")
    reader = DomainYamlReader(settings.domains_dir, require_published=False)
    monkeypatch.setattr(handlers, "_kb", KBResolver(settings.kb_dir))
    monkeypatch.setattr(handlers, "_idem", None)
    monkeypatch.setattr(handlers, "_domain_reader", reader)
    with (
        patch("app.engines.handlers.get_settings", return_value=settings),
        patch("app.services.result_store.ResultStore.persist_enrich_response"),
        patch("app.engines.packet_router.get_router") as router,
        patch("app.services.event_emitter.get_emitter") as emitter,
        patch("app.engines.handlers.run_convergence_loop", new_callable=AsyncMock) as stub,
    ):
        router.return_value.notify_graph_sync = AsyncMock(return_value=None)
        router.return_value.notify_score_invalidate = AsyncMock(return_value=None)
        emitter.return_value.emit_enrichment_completed = AsyncMock(return_value=None)
        get_side_effect_coordinator().reset_for_tests()
        yield stub
        get_side_effect_coordinator().reset_for_tests()


def _contract() -> dict[str, Any]:
    """The published answer contract as JSON Schema: its `nullable` means "or null"."""

    def plain(node: Any) -> Any:
        if isinstance(node, list):
            return [plain(item) for item in node]
        if not isinstance(node, dict):
            return node
        out = {key: plain(value) for key, value in node.items() if key != "nullable"}
        if node.get("nullable") is True and isinstance(out.get("type"), str):
            out["type"] = [out["type"], "null"]
        return out

    text = (ROOT / "docs/contracts/api/openapi.yaml").read_text(encoding="utf-8")
    return dict(plain(yaml.safe_load(text)["components"]["schemas"]["EnrichResponse"]))


@pytest.mark.asyncio
async def test_a_refused_converge_is_marked_failed(loop: AsyncMock) -> None:
    answer = await handlers.handle_converge("plasticos", WRONG_PIN)
    assert answer["failure_reason"].startswith("cartridge_pin_mismatch")
    assert (answer["state"], answer["status"]) == ("failed", "failed")


@pytest.mark.asyncio
async def test_a_converge_whose_passes_all_failed_is_marked_failed(loop: AsyncMock) -> None:
    loop.return_value = FAILED_LOOP
    answer = await handlers.handle_converge("plasticos", V1)
    assert (answer["state"], answer["status"]) == ("failed", "failed")


@pytest.mark.asyncio
async def test_a_failed_enrich_is_marked_failed(loop: AsyncMock) -> None:
    with patch("app.engines.handlers.enrich_entity", new_callable=AsyncMock) as enrich:
        enrich.return_value = EnrichResponse(state="failed", failure_reason="no_valid_responses")
        answer = await handlers.handle_enrich("plasticos", V1)
    assert (answer["state"], answer["status"]) == ("failed", "failed")


@pytest.mark.asyncio
async def test_a_deadline_stop_without_a_value_is_marked_failed(loop: AsyncMock) -> None:
    loop.return_value = EnrichResponse(**DEADLINE)
    answer = await handlers.handle_converge("plasticos", V1)
    assert (answer["state"], answer["status"], answer["fields"]) == ("degraded", "failed", {})


@pytest.mark.asyncio
async def test_a_timeout_of_the_whole_request_is_marked_failed(loop: AsyncMock) -> None:
    loop.side_effect = TimeoutError
    answer = await handlers.handle_converge("plasticos", V1)
    assert (answer["state"], answer["status"]) == ("degraded", "failed")


@pytest.mark.asyncio
async def test_a_deadline_stop_with_a_value_stays_a_partial_answer(loop: AsyncMock) -> None:
    """The loop calls it `failed`; the contract calls it `degraded`, and its value is usable."""
    loop.return_value = EnrichResponse(**DEADLINE, fields={"zip": "28202"})
    answer = await handlers.handle_converge("plasticos", V1)
    assert (answer["state"], answer["fields"]) == ("degraded", {"zip": "28202"})
    assert "status" not in answer


@pytest.mark.asyncio
async def test_a_partial_answer_left_without_a_requested_value_is_marked_failed(
    loop: AsyncMock,
) -> None:
    loop.return_value = EnrichResponse(**DEADLINE, fields={"annual_tonnage": 4200})
    answer = await handlers.handle_converge("plasticos", V1)
    assert (answer["state"], answer["status"], answer["fields"]) == ("degraded", "failed", {})


@pytest.mark.asyncio
async def test_a_completed_answer_has_no_status(loop: AsyncMock) -> None:
    loop.return_value = EnrichResponse(state="completed", fields={"zip": "28202"})
    answer = await handlers.handle_converge("plasticos", V1)
    assert answer["state"] == "completed"
    assert "status" not in answer


@pytest.mark.asyncio
async def test_every_kind_of_answer_obeys_the_published_contract(loop: AsyncMock) -> None:
    contract = _contract()
    assert contract["additionalProperties"] is False, "the published answer is a closed object"
    for returned in (
        FAILED_LOOP,
        EnrichResponse(**DEADLINE),
        EnrichResponse(**DEADLINE, fields={"zip": "28202"}),
        EnrichResponse(state="completed", fields={"zip": "28202"}),
    ):
        loop.return_value = returned
        jsonschema.validate(await handlers.handle_converge("plasticos", V1), contract)
    refused = await handlers.handle_converge("plasticos", WRONG_PIN)
    jsonschema.validate(refused, contract)
    assert contract["properties"]["status"]["enum"] == [refused["status"]]


@pytest.mark.asyncio
async def test_the_crm_reads_a_marked_answer_as_it_reads_one_without_the_mark(
    loop: AsyncMock,
) -> None:
    answer = await handlers.handle_converge("plasticos", WRONG_PIN)
    unmarked = {key: value for key, value in answer.items() if key != "status"}
    assert unmarked != answer
    read, before = (map_converge_response(a) for a in (answer, unmarked))
    assert {k: v for k, v in read.items() if k != "raw"} == {
        k: v for k, v in before.items() if k != "raw"
    }
    assert read["failure_reason"] == answer["failure_reason"]


@pytest.mark.asyncio
async def test_the_key_is_left_out_or_says_failed_and_nothing_else(loop: AsyncMock) -> None:
    """Never null, which counts as unknown, and never a copy of `state`."""
    for state in ("completed", "degraded", "failed"):
        for fields in ({}, {"zip": "28202"}):
            loop.return_value = EnrichResponse(state=state, failure_reason=None, fields=fields)
            answer = await handlers.handle_converge("plasticos", V1)
            failure = state == "failed" or (state == "degraded" and not fields)
            assert ("status" in answer) is failure, (state, fields)
            assert answer.get("status", "failed") == "failed", (state, fields)
            assert answer["state"] == state


@pytest.mark.parametrize(
    ("states", "failure"),
    [
        (("failed", "failed"), True),
        (("failed", "degraded"), True),
        (("failed", "completed"), False),
        ((), False),
    ],
)
@pytest.mark.asyncio
async def test_a_batch_is_a_failure_only_when_every_entry_is(
    loop: AsyncMock, states: tuple[str, ...], failure: bool
) -> None:
    with patch("app.engines.handlers.enrich_batch", new_callable=AsyncMock) as batch:
        batch.return_value = [EnrichResponse(state=state) for state in states]
        answer = await handlers.handle_enrichbatch("plasticos", {"entities": [V1]})
    assert answer["failed"] == states.count("failed")
    assert answer.get("status") == ("failed" if failure else None)
    assert ("status" in answer) is failure
    text = (ROOT / "docs/contracts/api/openapi.yaml").read_text(encoding="utf-8")
    published = yaml.safe_load(text)["components"]["schemas"]["BatchEnrichResponse"]
    assert published["additionalProperties"] is False
    assert set(answer) <= set(published["properties"])


def test_the_locked_sdk_counts_a_partial_answer_as_answered(loop: AsyncMock) -> None:
    loop.return_value = EnrichResponse(**DEADLINE, fields={"zip": "28202"})
    body, failed = _through_the_sdk(V1)
    assert failed == 0
    assert body["hop_trace"][-1]["status"] == "completed"
    assert body["payload"]["state"] == "degraded"


def test_the_locked_sdk_counts_the_failure_and_returns_the_whole_answer(loop: AsyncMock) -> None:
    body, failed = _through_the_sdk(WRONG_PIN)
    assert failed == 1
    assert body["hop_trace"][-1]["status"] == "failed"
    # An answer, not the SDK's own error packet: state and reason arrive as EIE gave them.
    assert body["header"]["packet_type"] == "response"
    assert body["payload"]["state"] == "failed"
    assert body["payload"]["failure_reason"].startswith("cartridge_pin_mismatch")


def _through_the_sdk(payload: dict[str, Any]) -> tuple[dict[str, Any], float]:
    """One converge through the node runtime EIE locks: its answer, and how many it counts failed."""
    config = NodeRuntimeConfig(
        environment="test",
        node_name=NODE,
        service_name=NODE,
        service_version="test",
        dev_mode=True,
        allowed_actions=("converge",),
    )
    packet = create_transport_packet(
        action="converge",
        payload=payload,
        tenant="plasticos",
        source_node="gate",
        destination_node=NODE,
        reply_to="gate",
        provenance=RoutingProvenance(
            origin_kind="gate",
            requested_action="converge",
            resolved_by_gate=True,
            route_kind="external_ingress",
            original_source_node="client",
        ),
    )
    clear_handlers()
    register_handler("converge", handlers.handle_converge)
    try:
        client = TestClient(create_node_app(config=config, auto_register_with_gate=False))
        before = _failed(client)
        reply = client.post("/v1/execute", json=packet.model_dump_json_dict())
        counted = _failed(client) - before
    finally:
        clear_handlers()

    assert reply.status_code == 200, reply.text
    return dict(reply.json()), counted


def _failed(client: TestClient) -> float:
    """How many executions this node's own metrics count as failed."""
    lines = client.get("/metrics").text.splitlines()
    name = "constellation_node_requests_total{"
    return sum(
        float(line.rsplit(" ", 1)[1])
        for line in lines
        if line.startswith(name) and 'result="failed"' in line
    )

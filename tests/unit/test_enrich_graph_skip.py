"""ENRICH-GRAPH-SKIP: the `enrich` action writes no graph row to a two-writer endpoint.

Governed by docs/contracts/data/graph_sync_intents.md *Enrich graph leg on a
two-writer endpoint* and the lane spec amendment in
docs/campaigns/last-mile-11-30-26/lanes/L5-C-plasticos-0-6-3.md. The `enrich`
graph leg is unlabelled (``handlers._unlabelled_graph_fields``): on an endpoint
whose row declares ``line_provenance`` CEG would refuse it whole
(``line_provenance_absent``) and the intent would settle terminal. The leg is
not attempted: no intent, nothing sent, logged ``graph_write_requires_converge``
and counted ``eie_graph_write_skipped_total``. The answer and the stored result
are unchanged (until API 3.0.0 the skip is visible in logs and metrics only).
Without ``line_provenance``, and when the contract is unresolved, the leg runs
exactly as before. Converge is untouched.
"""

from __future__ import annotations

import copy
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.engines import handlers
from app.engines.domain_yaml_reader import DomainYamlReader
from app.engines.packet_router import resolve_graph_sync_contract
from app.models.schemas import EnrichResponse
from tests.unit.test_extension_capture_send import SPEC as DEPOT_SPEC

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
COUNTED = (1, {"tenant": "plasticos", "reason": handlers.GRAPH_WRITE_REQUIRES_CONVERGE})


def _plasticos_contract() -> Any:
    spec = DomainYamlReader(REPO / "domains").load("plasticos").raw_spec
    contract = resolve_graph_sync_contract(spec, node_label="Facility")
    assert contract is not None and "line_provenance" in (contract.row_schema or {})
    return contract


def _depot_contract() -> Any:
    contract = resolve_graph_sync_contract(DEPOT_SPEC, node_label="Depot")
    assert contract is not None and "line_provenance" not in (contract.row_schema or {})
    return contract


class _Router:
    """Stand-in for ``packet_router.get_router(settings)``: resolves one contract."""

    def __init__(self, contract: Any = None, error: Exception | None = None) -> None:
        self.contract = contract
        self.error = error
        self.calls = 0

    def graph_sync_contract(self, tenant: str, *, node_label: str | None = None) -> Any:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.contract


class _Coordinator:
    """Records what `_persist_and_sync` asks the coordinator to commit."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def commit_after_enrich(self, **kwargs: Any) -> SimpleNamespace:
        self.calls.append(copy.deepcopy(kwargs))
        return SimpleNamespace(graph_deferred=False, graph_skipped=not kwargs["graph_sync"])


ANSWER = EnrichResponse(
    fields={"name": "Plant A", "min_mfi": 1.5, "city": "Austin"},
    confidence=0.9,
    state="completed",
)


def _payload(object_type: str) -> dict[str, Any]:
    return {
        "entity_id": "F-1",
        "entity": {"id": "F-1", "name": "Plant A"},
        "object_type": object_type,
        "objective": "Fill the record",
    }


async def _enrich(router: _Router, object_type: str, *, via: str = "enrich") -> tuple:
    coordinator = _Coordinator()
    with (
        patch.object(handlers._GRAPH_WRITE_SKIPPED, "add") as add,
        patch.object(handlers, "enrich_entity", new=AsyncMock(return_value=ANSWER)),
        patch("app.engines.packet_router.get_router", return_value=router),
        patch(
            "app.services.side_effect_coordinator.get_side_effect_coordinator",
            return_value=coordinator,
        ),
    ):
        if via == "enrich-and-sync":
            from app.engines.orchestration_layer import _make_enrich_and_sync_handler

            result = await _make_enrich_and_sync_handler(MagicMock(), MagicMock())(
                "plasticos", _payload(object_type)
            )
        else:
            result = await handlers.handle_enrich("plasticos", _payload(object_type))
    return result, coordinator, add


# ── two-writer endpoint: skipped ─────────────────────────────────────────────


@pytest.mark.asyncio
async def test_two_writer_endpoint_creates_no_intent_and_counts_the_skip() -> None:
    result, coordinator, add = await _enrich(_Router(_plasticos_contract()), "Facility")
    add.assert_called_once_with(*COUNTED)
    (call,) = coordinator.calls
    # No intent: the coordinator records one only when a graph leg is asked for.
    assert call["graph_sync"] is False
    assert call["defer_graph_sync"] is False
    assert call["graph_fields"] is None
    # The result is still persisted (and invalidated, evented) exactly as before.
    assert call["response_dict"]["fields"] == ANSWER.fields


@pytest.mark.asyncio
async def test_the_stored_result_and_the_answer_are_byte_identical() -> None:
    result, coordinator, _ = await _enrich(_Router(_plasticos_contract()), "Facility")
    stored = coordinator.calls[0]["response_dict"]
    assert stored == ANSWER.model_dump()
    # Until API 3.0.0 the answer carries nothing new: no key on a skip.
    assert result == ANSWER.model_dump()
    assert EnrichResponse.model_validate(stored).model_dump() == ANSWER.model_dump()


@pytest.mark.asyncio
async def test_the_skip_is_logged() -> None:
    with patch.object(handlers, "logger") as log:
        await _enrich(_Router(_plasticos_contract()), "Facility")
    events = [c.args[0] for c in log.info.call_args_list]
    assert handlers.GRAPH_WRITE_REQUIRES_CONVERGE in events


@pytest.mark.asyncio
async def test_enrich_and_sync_goes_through_the_same_skip() -> None:
    result, coordinator, add = await _enrich(
        _Router(_plasticos_contract()), "Facility", via="enrich-and-sync"
    )
    add.assert_called_once_with(*COUNTED)
    assert result == ANSWER.model_dump()  # exactly EnrichResponse: no undeclared key
    (call,) = coordinator.calls
    assert call["graph_sync"] is False and call["graph_fields"] is None


# ── no line_provenance / unresolved: unchanged ───────────────────────────────


@pytest.mark.asyncio
async def test_without_line_provenance_the_leg_runs_exactly_as_before() -> None:
    router = _Router(_depot_contract())
    result, coordinator, add = await _enrich(router, "Depot")
    add.assert_not_called()
    (call,) = coordinator.calls
    assert call["graph_sync"] is True
    assert call["defer_graph_sync"] is False
    # Byte-identical field set: what `_unlabelled_graph_fields` built before.
    with patch("app.engines.packet_router.get_router", return_value=router):
        expected = handlers._unlabelled_graph_fields(
            "plasticos", ANSWER.fields, "Depot", MagicMock()
        )
    assert call["graph_fields"] == expected
    assert result == ANSWER.model_dump()


@pytest.mark.parametrize("router", [_Router(None), _Router(error=RuntimeError("no spec"))])
@pytest.mark.asyncio
async def test_an_unresolved_contract_is_unknown_and_the_leg_runs(router: _Router) -> None:
    result, coordinator, add = await _enrich(router, "Facility")
    add.assert_not_called()
    assert result == ANSWER.model_dump()
    (call,) = coordinator.calls
    assert call["graph_sync"] is True
    assert call["graph_fields"] is not None


# ── converge: untouched ──────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("defer", [True, False])
async def test_converge_never_consults_the_skip(defer: bool) -> None:
    coordinator = _Coordinator()
    response = ANSWER.model_dump()
    labelled = {"name": "Plant A", "name_provenance": "enriched", "line_provenance": "enriched"}
    with (
        patch.object(handlers, "_enrich_graph_skip_reason", side_effect=AssertionError),
        patch(
            "app.services.side_effect_coordinator.get_side_effect_coordinator",
            return_value=coordinator,
        ),
    ):
        await handlers._persist_and_sync(
            "plasticos",
            _payload("Facility"),
            response,
            "Facility",
            graph_sync=False,
            require_persistence=True,
            defer_graph_sync=defer,
            graph_fields=labelled if defer else None,
            graph_origin="converge",
        )
    assert response == ANSWER.model_dump()
    (call,) = coordinator.calls
    assert call["defer_graph_sync"] is defer
    assert call["graph_fields"] == (labelled if defer else None)
    assert call["graph_origin"] == "converge"

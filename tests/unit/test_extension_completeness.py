"""Lane L10-b2: extension keys reach the graph from line items, cut values and held history.

Spec: docs/campaigns/last-mile-11-30-26/lanes/L10-b2-extension-completeness.md
(M-L10-GO D10-1, M-A2, M-L10B-SCOPE; CEG addendum A2). One failing test per
scope item, each through the real converge path (``handle_converge`` /
``_run_canonical_converge`` with the loop stubbed, the real
``converge_graph_fields`` and the real row projection):

1. an admitted undeclared value on a line item travels flat on that item;
2. an admitted undeclared value the request schema cut travels as an extension
   key, on v1 and v2, while the answer is unchanged;
3. with an unreadable extension history the run's extension values are held in
   the intent's own field set, read back as pending, and sent by the next
   readable sync.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L10-b2 (M-L10B-SCOPE)
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.engines import packet_router
from app.engines.convergence.field_evidence import RESPONSE_CONTRACT_V2
from app.engines.handlers import handle_converge
from app.engines.packet_router import (
    EXTENSION_ATTESTATION,
    project_graph_sync_row,
    resolve_graph_sync_contract,
)
from app.models.schemas import EnrichRequest, EnrichResponse
from app.services import pg_store
from app.services.request_deadline import Deadline
from app.services.side_effect_coordinator import get_side_effect_coordinator

pytestmark = pytest.mark.unit

TENANT = "synthco"
ENTITY_ID = "d-1"
ACK = {"status": "success", "entity_type": "Depot", "synced_count": 1}
ENRICHED = ["observed", "enriched"]
#: The field-set records this lane adds (pinned to the router's constants below).
LINE_EXTENSION_ATTESTATION = "eie:line_extension_keys"
EXTENSION_HELD = "eie:extension_held"

#: A full-mode Depot: a declared enriched scalar, keyed line items that declare
#: their provenance, and ``line_provenance``. ``notes`` and ``grade_hint`` are
#: declared nowhere.
SPEC: dict[str, Any] = {
    "ontology": {
        "nodes": [
            {
                "label": "Depot",
                "properties": [
                    {"name": "depot_id", "type": "string", "required": True},
                    {"name": "capacity", "type": "float"},
                    {"name": "capacity_provenance", "type": "enum", "values": ENRICHED},
                    {"name": "line_provenance", "type": "enum", "values": ENRICHED},
                    {
                        "name": "handled_items",
                        "type": "list",
                        "items": {
                            "type": "map",
                            "properties": [
                                {"name": "code", "type": "string", "required": True},
                                {"name": "line_id", "type": "string"},
                                {"name": "provenance", "type": "enum", "values": ENRICHED},
                            ],
                        },
                    },
                ],
            },
            {"label": "Item", "properties": [{"name": "code", "type": "string"}]},
        ]
    },
    "sync": {
        "endpoints": [
            {
                "path": "/v1/sync/depots",
                "targetnode": "Depot",
                "idproperty": "depot_id",
                "childsync": [
                    {
                        "field": "handled_items",
                        "targetnode": "Item",
                        "targetid": "code",
                        "edgetype": "HANDLES",
                        "edgedirection": "parenttochild",
                        "edgeidentity": "line_id",
                    }
                ],
            }
        ]
    },
}
SCHEMA = {"capacity": "number", "handled_items": "array"}
ITEMS = [{"code": "PP", "line_id": "l-1", "grade_hint": "A"}]


def _contract() -> Any:
    contract = resolve_graph_sync_contract(SPEC, node_label="Depot")
    assert contract is not None and contract.row_schema is not None
    return contract


def _v1_answer(**extra: Any) -> EnrichResponse:
    return EnrichResponse(
        fields={"capacity": 2.5, "handled_items": copy.deepcopy(ITEMS), **extra},
        confidence=0.9,
        pass_count=1,
        state="completed",
        inferences=[],
    )


def _body(toggle: bool | None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "entity": {"id": ENTITY_ID, "name": "Depot 1"},
        "object_type": "Depot",
        "objective": "enrich",
        "schema": dict(SCHEMA),
    }
    if toggle is not None:
        body["graph_only_targets"] = toggle
    return body


@pytest.fixture
def probes() -> Iterator[dict[str, Any]]:
    coordinator = get_side_effect_coordinator()
    coordinator.reset_for_tests()
    state: dict[str, Any] = {"answer": _v1_answer(notes="n"), "capture": {}}

    async def loop(**kwargs: Any) -> EnrichResponse:
        sink = kwargs.get("graph_only_capture")
        if sink is not None:
            sink.update(state["capture"])
        return copy.deepcopy(state["answer"])

    with (
        patch("app.engines.handlers.run_convergence_loop", side_effect=loop),
        patch(
            "app.engines.handlers._load_domain_converge_bundle", new_callable=AsyncMock
        ) as bundle,
        patch("app.engines.handlers.attach_resolution"),
        patch("app.services.result_store.ResultStore.persist_enrich_response") as persist,
        patch("app.engines.packet_router.get_router") as router_factory,
        patch("app.services.event_emitter.get_emitter") as emitter_factory,
    ):
        bundle.return_value = ({}, [], SPEC, "Depot")
        persist.return_value = None
        router = router_factory.return_value
        router.notify_graph_sync = AsyncMock(return_value=ACK)
        emitter_factory.return_value.emit_enrichment_completed = AsyncMock(return_value=None)
        yield {"router": router, "coordinator": coordinator, "state": state}
    coordinator.reset_for_tests()


async def _sent(probes: dict[str, Any]) -> dict[str, Any]:
    await probes["coordinator"].drain_graph_legs()
    sync = probes["router"].notify_graph_sync
    assert sync.await_count == 1, "a completed converge syncs once"
    fields = dict(sync.await_args.kwargs["fields"])
    sync.reset_mock()
    probes["coordinator"].reset_for_tests()
    return fields


async def _converge_v1(probes: dict[str, Any], toggle: bool | None) -> tuple[dict, dict]:
    answer = await handle_converge(TENANT, _body(toggle))
    return answer, await _sent(probes)


async def _converge_v2(probes: dict[str, Any], toggle: bool | None) -> tuple[dict, dict]:
    from app.engines.handlers import _run_canonical_converge

    probes["state"]["answer"] = EnrichResponse(
        fields={"capacity": 2.5},
        confidence=0.9,
        pass_count=1,
        state="completed",
        contract_version=RESPONSE_CONTRACT_V2,
        field_evidence={"capacity": {"state": "external_claim", "admitted": True, "value": 2.5}},
        proposals=[],
        inferences=[],
    )
    probes["state"]["capture"] = {"notes": "n", "rating": {"nested": 1}}
    body = _body(toggle)
    after: list[Any] = []
    answer = await _run_canonical_converge(
        TENANT,
        body,
        EnrichRequest.model_validate(body),
        Deadline.start(),
        ENTITY_ID,
        resolved=SimpleNamespace(subject=None, observations=()),  # type: ignore[arg-type]
        after_completed=after,
    )
    for action in after:
        action()
    return answer, await _sent(probes)


def _project(fields: dict[str, Any]) -> Any:
    return project_graph_sync_row(
        entity_id=ENTITY_ID, fields=dict(fields), contract=_contract(), extensions_supported=True
    )


# ── scope 1: line items ──────────────────────────────────────────────────────


async def test_1_a_line_items_admitted_undeclared_value_travels_flat_on_it(probes):
    """Red on ``main``: rows only; the projection drops an item's undeclared key."""
    _, sent = await _converge_v1(probes, True)
    assert sent[LINE_EXTENSION_ATTESTATION] == {"handled_items": ["grade_hint"]}
    projection = _project(sent)
    assert projection.row is not None
    (item,) = projection.row["handled_items"]
    assert item["grade_hint"] == "A", f"the line item's extension key: {item}"
    assert "handled_items[].grade_hint" in projection.extensions


async def test_1_toggle_off_attests_no_line_item_key(probes):
    _, sent = await _converge_v1(probes, False)
    assert LINE_EXTENSION_ATTESTATION not in sent
    (item,) = _project(sent).row["handled_items"]
    assert "grade_hint" not in item


def test_1_an_observed_item_and_an_unsupported_tenant_carry_no_line_item_key():
    fields = {
        "capacity": 2.5,
        "capacity_provenance": "enriched",
        "line_provenance": "enriched",
        "handled_items": [
            {"code": "PP", "line_id": "l-1", "provenance": "observed", "grade_hint": "A"},
            {"code": "PE", "line_id": "l-2", "provenance": "enriched", "grade_hint": "B"},
        ],
        LINE_EXTENSION_ATTESTATION: {"handled_items": ["grade_hint"]},
    }
    projection = _project(fields)
    observed, enriched = projection.row["handled_items"]
    assert "grade_hint" not in observed, "an observed item never carries one"
    assert enriched["grade_hint"] == "B"
    unsupported = project_graph_sync_row(
        entity_id=ENTITY_ID, fields=dict(fields), contract=_contract(), extensions_supported=False
    )
    assert all("grade_hint" not in item for item in unsupported.row["handled_items"])
    assert unsupported.extensions_pending == ("handled_items[].grade_hint",)


def test_1_an_item_outside_the_bounds_drops_only_the_offending_key():
    big = "x" * 5000
    fields = {
        "capacity": 2.5,
        "capacity_provenance": "enriched",
        "line_provenance": "enriched",
        "handled_items": [
            {"code": "PP", "line_id": "l-1", "provenance": "enriched", "big": big, "ok": 1},
        ],
        LINE_EXTENSION_ATTESTATION: {"handled_items": ["big", "ok"]},
    }
    projection = _project(fields)
    (item,) = projection.row["handled_items"]
    assert item["ok"] == 1 and "big" not in item and item["code"] == "PP"
    assert ("handled_items[].big", "value_too_large") in projection.extensions_rejected


# ── scope 2: values the request schema cut ───────────────────────────────────


async def test_2_v1_a_cut_undeclared_value_is_sent_and_the_answer_is_unchanged(probes):
    """Red on ``main``: the cut drops ``notes`` before the graph leg sees it."""
    on, sent = await _converge_v1(probes, True)
    assert "notes" not in on["fields"], "the answer never carries a cut value"
    assert sent["notes"] == "n" and sent["notes_provenance"] == "enriched"
    assert "notes" in sent[EXTENSION_ATTESTATION]
    off, sent_off = await _converge_v1(probes, False)
    assert "notes" not in sent_off, "toggle OFF: nothing sent"
    assert json.dumps(on, sort_keys=True) == json.dumps(off, sort_keys=True)


async def test_2_v2_a_cut_undeclared_value_is_sent_and_the_answer_is_unchanged(probes):
    """Red on ``main``: the v2 cut capture reached only graph-only names."""
    on, sent = await _converge_v2(probes, True)
    assert sent["notes"] == "n" and "notes" in sent[EXTENSION_ATTESTATION]
    assert "rating" not in sent, "a non-scalar is never captured"
    off, sent_off = await _converge_v2(probes, False)
    assert "notes" not in sent_off
    assert json.dumps(on, sort_keys=True, default=str) == json.dumps(
        off, sort_keys=True, default=str
    )


# ── scope 3: retention when the history cannot be read ───────────────────────


async def test_3_an_unreadable_history_holds_the_values_then_the_next_sync_sends_them(probes):
    """Red on ``main``: the run's extension values were neither sent nor kept."""
    # ``_pending_graph_extensions`` answers None when a configured store cannot be
    # read (its contract; the read failure itself is covered below).
    with patch("app.engines.handlers._pending_graph_extensions", new=AsyncMock(return_value=None)):
        _, held = await _converge_v1(probes, True)
    assert "notes" not in held and EXTENSION_ATTESTATION not in held, "nothing is sent"
    assert LINE_EXTENSION_ATTESTATION not in held, "no line-item key without the history"
    assert held[EXTENSION_HELD] == {"notes": {"notes": "n"}}, "held in the intent's field set"
    assert "notes" not in (_project(held).row or {})

    declared = frozenset(_contract().row_schema) | {"depot_id"}
    history = pg_store.extension_history([(held, ACK)], declared, ENTITY_ID)
    assert history.pending == {"notes": {"notes": "n"}}, "read back as pending"

    probes["state"]["answer"] = _v1_answer()  # the next run does not admit it again
    with patch(
        "app.engines.handlers._pending_graph_extensions", new=AsyncMock(return_value=history)
    ):
        _, sent = await _converge_v1(probes, True)
    assert sent["notes"] == "n" and "notes" in sent[EXTENSION_ATTESTATION]


async def test_3_a_failing_history_read_is_unreadable_never_empty():
    """The configured store's read failure is None (unknown), never an empty history."""
    from app.engines.handlers import _pending_graph_extensions

    with (
        patch.object(pg_store, "_engine", MagicMock()),
        patch.object(
            pg_store,
            "graph_sync_extension_history",
            new=AsyncMock(side_effect=RuntimeError("history read failed")),
        ),
    ):
        assert await _pending_graph_extensions(TENANT, ENTITY_ID, _contract(), frozenset()) is None


def test_the_record_names_are_the_routers():
    assert getattr(packet_router, "LINE_EXTENSION_ATTESTATION", None) == LINE_EXTENSION_ATTESTATION
    assert getattr(packet_router, "EXTENSION_HELD", None) == EXTENSION_HELD


# ── #489 review: identity, nested confidence, item pending, guard restore ─────


def _row_fields(*items: dict[str, Any], attested: list[str]) -> dict[str, Any]:
    return {
        "capacity": 2.5,
        "capacity_provenance": "enriched",
        "line_provenance": "enriched",
        "handled_items": [dict(item) for item in items],
        LINE_EXTENSION_ATTESTATION: {"handled_items": attested},
    }


def test_review_an_item_without_its_edge_identity_reports_no_key():
    fields = _row_fields(
        {"code": "PP", "provenance": "enriched", "grade_hint": "A"},
        {"code": "PE", "line_id": "l-2", "provenance": "enriched"},
        attested=["grade_hint"],
    )
    projection = _project(fields)
    (item,) = projection.row["handled_items"]
    assert item["line_id"] == "l-2" and "grade_hint" not in item
    assert projection.extensions == (), "the dropped item's key was never sent"


def test_review_a_nested_item_confidence_is_never_sent():
    fields = _row_fields(
        {
            "code": "PP",
            "line_id": "l-1",
            "provenance": "enriched",
            "grade_hint": "A",
            "grade_hint_confidence": 0.99,
        },
        attested=["grade_hint"],
    )
    (item,) = _project(fields).row["handled_items"]
    assert item["grade_hint"] == "A" and "grade_hint_confidence" not in item


def _item_history(*attempts: tuple[dict[str, Any], Any]) -> Any:
    contract = _contract()
    declared = frozenset(contract.row_schema) | {contract.id_property}

    def sent_keys(fields: Any) -> Any:
        projection = project_graph_sync_row(
            entity_id=ENTITY_ID, fields=dict(fields), contract=contract, extensions_supported=True
        )
        return projection.extensions + projection.extensions_by_item

    return pg_store.extension_history(
        attempts, declared, ENTITY_ID, sent_keys, dict(contract.child_identities)
    )


def _captured_ack(*names: str) -> dict[str, Any]:
    return {
        "status": "success",
        "entity_type": "depots",
        "synced_count": 1,
        "ack_schema": "l9.ceg.sync-ack/v1",
        "rows": [],
        "rows_truncated": False,
        "lines": {},
        "ack_extensions": "l9.ceg.sync-ack/v1.1",
        "extensions": {"captured": dict.fromkeys(names, 1), "rejected_rows": 0},
    }


def test_review_an_uncaptured_item_value_stays_pending_per_item_until_captured():
    sent = _row_fields(
        {"code": "PP", "line_id": "l-1", "provenance": "enriched", "grade_hint": "A"},
        attested=["grade_hint"],
    )
    uncaptured = _item_history((sent, ACK))
    assert uncaptured.item_pending == {("handled_items", "l-1"): {"grade_hint": "A"}}
    captured = _item_history((sent, _captured_ack("handled_items[].grade_hint")))
    assert captured.item_pending == {}
    assert ("handled_items", "l-1", "grade_hint") in captured.item_captured


async def test_review_a_pending_item_value_rejoins_its_item_on_the_next_sync(probes):
    sent = _row_fields(
        {"code": "PP", "line_id": "l-1", "provenance": "enriched", "grade_hint": "A"},
        attested=["grade_hint"],
    )
    history = _item_history((sent, ACK))
    probes["state"]["answer"] = EnrichResponse(
        fields={"capacity": 2.5, "handled_items": [{"code": "PP", "line_id": "l-1"}]},
        confidence=0.9,
        pass_count=1,
        state="completed",
        inferences=[],
    )
    with patch(
        "app.engines.handlers._pending_graph_extensions", new=AsyncMock(return_value=history)
    ):
        _, fields = await _converge_v1(probes, True)
    (item,) = fields["handled_items"]
    assert item["grade_hint"] == "A", "the pending value rides its item again"
    assert fields[LINE_EXTENSION_ATTESTATION] == {"handled_items": ["grade_hint"]}


async def test_review_a_guard_suppressed_line_with_an_uncaptured_key_is_restored(probes):
    sent = _row_fields(
        {"code": "PP", "line_id": "l-1", "provenance": "enriched", "grade_hint": "A"},
        attested=["grade_hint"],
    )
    history = _item_history((sent, ACK))
    settled_items = [{"code": "PP", "line_id": "l-1", "provenance": "enriched", "grade_hint": "A"}]
    settled = {
        "handled_items": {"handled_items": settled_items},
        "capacity": {
            "capacity": 2.5,
            "capacity_provenance": "enriched",
            "capacity_confidence": None,
        },
    }
    probes["state"]["answer"] = _v1_answer()
    with (
        patch("app.engines.handlers._settled_graph_fields", new=AsyncMock(return_value=settled)),
        patch(
            "app.engines.handlers._pending_graph_extensions",
            new=AsyncMock(return_value=history),
        ),
    ):
        _, fields = await _converge_v1(probes, True)
    assert fields["handled_items"][0]["grade_hint"] == "A", "the suppressed line is restored"
    assert fields["line_provenance"] == "enriched"


async def test_review_an_unreadable_history_holds_line_item_keys(probes):
    with patch("app.engines.handlers._pending_graph_extensions", new=AsyncMock(return_value=None)):
        _, held = await _converge_v1(probes, True)
    assert LINE_EXTENSION_ATTESTATION not in held
    assert held["eie:line_extension_held"] == {"handled_items": ["grade_hint"]}
    history = _item_history((held, ACK))
    assert history.item_pending == {("handled_items", "l-1"): {"grade_hint": "A"}}


def test_review_a_sibling_items_capture_never_settles_a_key_the_bound_withheld():
    """CodeRabbit (98dcd29d): ``l-1``'s ``z_hint`` over its 32-key bound stays pending."""
    full = {f"k_{i:02d}": i for i in range(32)}
    sent = _row_fields(
        {"code": "PP", "line_id": "l-1", "provenance": "enriched", **full, "z_hint": "A"},
        {"code": "PE", "line_id": "l-2", "provenance": "enriched", "z_hint": "B"},
        attested=[*sorted(full), "z_hint"],
    )
    projection = _project(sent)
    first, second = projection.row["handled_items"]
    assert "z_hint" not in first and second["z_hint"] == "B"
    history = _item_history((sent, _captured_ack("handled_items[].z_hint")))
    assert history.item_pending[("handled_items", "l-1")]["z_hint"] == "A", "withheld: pending"
    assert ("handled_items", "l-2", "z_hint") in history.item_captured
    assert ("handled_items", "l-1", "z_hint") not in history.item_captured


async def test_review_a_suppressed_list_with_a_pending_value_its_item_dropped_is_restored(probes):
    """CodeRabbit (98dcd29d): a toggle-OFF sync settled the list; the value is still pending."""
    sent = _row_fields(
        {"code": "PP", "line_id": "l-1", "provenance": "enriched", "grade_hint": "A"},
        attested=["grade_hint"],
    )
    history = _item_history((sent, ACK))
    plain = [{"code": "PP", "line_id": "l-1", "provenance": "enriched"}]
    settled = {
        "handled_items": {"handled_items": plain},
        "capacity": {
            "capacity": 2.5,
            "capacity_provenance": "enriched",
            "capacity_confidence": None,
        },
    }
    probes["state"]["answer"] = EnrichResponse(
        fields={"capacity": 2.5, "handled_items": [{"code": "PP", "line_id": "l-1"}]},
        confidence=0.9,
        pass_count=1,
        state="completed",
        inferences=[],
    )
    with (
        patch("app.engines.handlers._settled_graph_fields", new=AsyncMock(return_value=settled)),
        patch(
            "app.engines.handlers._pending_graph_extensions",
            new=AsyncMock(return_value=history),
        ),
    ):
        _, fields = await _converge_v1(probes, True)
    (item,) = fields["handled_items"]
    assert item["grade_hint"] == "A", "the pending value rides its restored item"
    assert len(fields["handled_items"]) == 1, "no item is ever added"


# ── audit #489 (auditor tests, AUDIT-FLOW): defects found at 13dd9985 ─────────


async def test_audit_489_a_pending_item_value_of_a_now_declared_key_never_breaks_the_row(probes):
    """A pending line-item extension value whose key the endpoint now declares is
    never sent as a declared value, and never makes the row unprojectable."""
    sent = _row_fields(
        {"code": "PP", "line_id": "l-1", "provenance": "enriched", "grade_hint": "A"},
        attested=["grade_hint"],
    )
    history = _item_history((sent, ACK))  # uncaptured: pending per item
    spec2 = copy.deepcopy(SPEC)
    items = spec2["ontology"]["nodes"][0]["properties"][4]["items"]["properties"]
    items.append({"name": "grade_hint", "type": "float"})
    probes["state"]["answer"] = EnrichResponse(
        fields={"capacity": 2.5, "handled_items": [{"code": "PP", "line_id": "l-1"}]},
        confidence=0.9,
        pass_count=1,
        state="completed",
        inferences=[],
    )
    with (
        patch(
            "app.engines.handlers._load_domain_converge_bundle",
            new=AsyncMock(return_value=({}, [], spec2, "Depot")),
        ),
        patch(
            "app.engines.handlers._pending_graph_extensions", new=AsyncMock(return_value=history)
        ),
    ):
        _, fields = await _converge_v1(probes, True)
    contract2 = resolve_graph_sync_contract(spec2, node_label="Depot")
    projection = project_graph_sync_row(
        entity_id=ENTITY_ID, fields=dict(fields), contract=contract2, extensions_supported=True
    )
    assert projection.row is not None, f"row refused: {projection.defects}"
    (item,) = projection.row["handled_items"]
    assert "grade_hint" not in item, f"a stale extension value sent as declared: {item}"


async def test_audit_489_an_unsendable_item_key_never_defeats_the_echo_guard(probes):
    """An item key outside A2's bounds is never sent, so never captured; it must not
    restore the guard-suppressed line field on every later sync."""
    items = [{"code": "PP", "line_id": "l-1", "rating": {"nested": 1}}]
    probes["state"]["answer"] = EnrichResponse(
        fields={"capacity": 2.5, "handled_items": copy.deepcopy(items)},
        confidence=0.9,
        pass_count=1,
        state="completed",
        inferences=[],
    )
    _, first = await _converge_v1(probes, True)
    assert "rating" not in _project(first).row["handled_items"][0], "never sent (non_scalar)"
    history = _item_history((first, _captured_ack()))
    settled = {
        "handled_items": {"handled_items": first["handled_items"]},
        "capacity": {
            "capacity": 2.5,
            "capacity_provenance": "enriched",
            "capacity_confidence": None,
        },
    }
    with (
        patch("app.engines.handlers._settled_graph_fields", new=AsyncMock(return_value=settled)),
        patch(
            "app.engines.handlers._pending_graph_extensions", new=AsyncMock(return_value=history)
        ),
    ):
        await handle_converge(TENANT, _body(True))
        await probes["coordinator"].drain_graph_legs()
    # EMPTY-CONVERGE: the guard suppressed every value, so the converge records no
    # intent and sends nothing at all -- the suppressed list is never restored.
    sync = probes["router"].notify_graph_sync
    assert sync.await_count == 0, (
        f"the echo guard suppressed an unchanged list, restored for an unsendable key: "
        f"{sync.await_args}"
    )


async def test_audit_489_held_line_keys_are_within_bounds(probes):
    """Rows hold only keys within A2's bounds (_held_extensions); line items must too."""
    probes["state"]["answer"] = EnrichResponse(
        fields={
            "capacity": 2.5,
            "handled_items": [
                {"code": "PP", "line_id": "l-1", "rating": {"nested": 1}, "Bad Name": "x"}
            ],
        },
        confidence=0.9,
        pass_count=1,
        state="completed",
        inferences=[],
    )
    with patch("app.engines.handlers._pending_graph_extensions", new=AsyncMock(return_value=None)):
        _, held = await _converge_v1(probes, True)
    assert "eie:line_extension_held" not in held, held.get("eie:line_extension_held")

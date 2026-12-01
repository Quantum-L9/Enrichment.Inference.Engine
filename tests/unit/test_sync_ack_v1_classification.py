"""EIE classifies CEG's ``l9.ceg.sync-ack/v1`` sync result (campaign LAST-MILE-MATCHING, L5 D1).

Built to CEG's FROZEN two-writer contract v1. With ``ack_schema`` present, CEG
lists each row that is not a plain success as ``refused`` (fix and resend, never
a blind retry) or ``stale`` (a newer own write is stored: drop it). A row not
listed is acknowledged only when the list is complete; ``rows_truncated`` leaves
it UNKNOWN, hence retryable. A malformed block never confirms. Without
``ack_schema`` the classification is exactly the pre-v1 one.

Also covered: dropping line items that lack a declared edge identity
(childsync ``edgeidentity``) and omitting a field emptied that way -- inert
while no spec declares ``edgeidentity``.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L5 (eie-l5-D)
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
import yaml
from constellation_node_sdk.transport import create_transport_packet

from app.engines.domain_yaml_reader import DomainYamlReader
from app.engines.packet_router import (
    SYNC_ACK_REFUSED_REASONS,
    GraphSyncOutcome,
    GraphSyncOutcomeKind,
    PacketRouter,
    graph_sync_contract_digest,
    parse_sync_ack_v1,
    project_graph_sync_row,
    resolve_graph_sync_contract,
    sync_ack_row_outcome,
    sync_ack_settles_row,
)
from tests.unit.l5_guard_live import make_contract_live

pytestmark = pytest.mark.unit

GATE = "https://gate-node:8080"
TENANT = "synthco"
ROW_ID = "d-1"

SYNTH_SPEC: dict[str, Any] = {
    "name": TENANT,
    "version": "1.0.0",
    "ontology": {
        "nodes": [
            {
                "label": "Depot",
                "properties": [
                    {"name": "depot_id", "type": "string"},
                    {"name": "capacity", "type": "float"},
                    {
                        "name": "handled_items",
                        "type": "list",
                        "items": {
                            "type": "map",
                            "properties": [
                                {"name": "code", "type": "string", "required": True},
                                {"name": "line_id", "type": "string"},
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
                    }
                ],
            }
        ]
    },
}


def _with_identity(spec: dict[str, Any]) -> dict[str, Any]:
    declared = copy.deepcopy(spec)
    declared["sync"]["endpoints"][0]["childsync"][0]["edgeidentity"] = "line_id"
    return declared


def _router(tmp_path: Path, spec: dict[str, Any] = SYNTH_SPEC) -> PacketRouter:
    root = tmp_path / "domains"
    (root / TENANT).mkdir(parents=True, exist_ok=True)
    (root / TENANT / "spec.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    # L5-GUARD: the send path under test needs the tenant's contract live.
    return make_contract_live(
        PacketRouter(gate_url=GATE, domain_reader=DomainYamlReader(root)), TENANT
    )


def _answer(payload: dict[str, Any]) -> Any:
    return create_transport_packet(
        action="sync",
        payload=payload,
        tenant=TENANT,
        source_node="gate",
        destination_node="enrichment-engine",
        reply_to="gate",
    )


def _v1(
    *rows: dict[str, Any],
    truncated: bool = False,
    status: str = "success",
    synced: int | None = None,
) -> dict[str, Any]:
    refused = sum(1 for r in rows if r["outcome"] == "refused")
    stale = sum(1 for r in rows if r["outcome"] == "stale")
    return {
        "status": status,
        "entity_type": "depots",
        "synced_count": (1 - len(rows)) if synced is None else synced,
        "stale_count": stale,
        "rejected_count": refused,
        "ack_schema": "l9.ceg.sync-ack/v1",
        "rows": list(rows),
        "rows_truncated": truncated,
        "lines": {
            "upserted": 0,
            "removed_stale": 0,
            "retained_foreign": 0,
            "retained_legacy": 0,
            "unkeyed_skipped": 0,
        },
    }


def _row(outcome: str, reason: str, row_id: str = ROW_ID, **versions: Any) -> dict[str, Any]:
    return {
        "id": row_id,
        "outcome": outcome,
        "reason": reason,
        "stored_version": versions.get("stored_version"),
        "incoming_version": versions.get("incoming_version"),
    }


async def _sync(
    router: PacketRouter, ack: dict[str, Any], fields: dict[str, Any] | None = None
) -> tuple[dict[str, Any] | None, list[GraphSyncOutcome], AsyncMock]:
    outcomes: list[GraphSyncOutcome] = []
    with patch.object(
        router._client, "execute", new_callable=AsyncMock, return_value=_answer(ack)
    ) as execute:
        result = await router.notify_graph_sync(
            tenant_id=TENANT,
            entity_id=ROW_ID,
            fields=fields if fields is not None else {"capacity": 2.5},
            domain=TENANT,
            node_label="Depot",
            on_outcome=outcomes.append,
        )
    return result, outcomes, execute


# ── refused / stale / unlisted ──────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", sorted(SYNC_ACK_REFUSED_REASONS))
async def test_every_refused_reason_is_refused_and_never_confirmed(
    tmp_path: Path, reason: str
) -> None:
    ack, outcomes, _ = await _sync(
        _router(tmp_path), _v1(_row("refused", reason), status="all_rejected")
    )
    assert ack is None
    # L5-GUARD: an unmapped writer means the two-writer contract is not live for
    # the tenant, so the row is deferred (contract_unproven), not refused.
    expected = (
        (GraphSyncOutcomeKind.DEFERRED, "contract_unproven", None)
        if reason == "writer_node_unmapped"
        else (GraphSyncOutcomeKind.REFUSED, f"refused:{reason}", None)
    )
    assert [(o.kind, o.reason, o.ack) for o in outcomes] == [expected]


@pytest.mark.asyncio
async def test_a_stale_row_is_terminal_not_retried_and_not_a_confirmation(
    tmp_path: Path,
) -> None:
    ack, outcomes, execute = await _sync(
        _router(tmp_path),
        _v1(_row("stale", "stale_sync_version", stored_version=7, incoming_version=5)),
    )
    assert ack is None
    assert execute.await_count == 1  # one request: a stale answer is not retried in-claim
    assert [(o.kind, o.reason) for o in outcomes] == [
        (GraphSyncOutcomeKind.REFUSED, "stale:stale_sync_version")
    ]
    assert outcomes[0].kind is not GraphSyncOutcomeKind.RETRYABLE


@pytest.mark.asyncio
async def test_a_stale_row_is_not_acknowledged_even_when_the_counts_say_success(
    tmp_path: Path,
) -> None:
    """A success status with synced_count 1 does not hide a row listed stale."""
    ack, outcomes, _ = await _sync(
        _router(tmp_path), _v1(_row("stale", "stale_sync_version"), synced=1)
    )
    assert ack is None
    assert outcomes[0].kind is GraphSyncOutcomeKind.REFUSED


@pytest.mark.asyncio
async def test_unlisted_row_of_a_complete_list_is_acknowledged(tmp_path: Path) -> None:
    sent = _v1()
    ack, outcomes, _ = await _sync(_router(tmp_path), sent)
    assert ack is not None and sent.items() <= ack.items()
    assert [(o.kind, o.reason) for o in outcomes] == [
        (GraphSyncOutcomeKind.ACKNOWLEDGED, "acknowledged")
    ]
    assert outcomes[0].ack == ack


@pytest.mark.asyncio
async def test_unlisted_row_of_a_truncated_list_is_unknown_hence_retryable(
    tmp_path: Path,
) -> None:
    others = [_row("refused", "line_id_absent", row_id=f"other-{i}") for i in range(100)]
    ack, outcomes, _ = await _sync(_router(tmp_path), _v1(*others, truncated=True, synced=1))
    assert ack is None
    assert [(o.kind, o.reason) for o in outcomes] == [
        (GraphSyncOutcomeKind.RETRYABLE, "ack_rows_truncated")
    ]


@pytest.mark.asyncio
async def test_unlisted_row_whose_counts_do_not_confirm_it_is_retryable(tmp_path: Path) -> None:
    ack, outcomes, _ = await _sync(_router(tmp_path), _v1(synced=0))
    assert ack is None
    assert (outcomes[0].kind, outcomes[0].reason) == (
        GraphSyncOutcomeKind.RETRYABLE,
        "unacknowledged",
    )


@pytest.mark.asyncio
async def test_writer_node_unmapped_refuses_every_row_and_names_the_fix(
    tmp_path: Path,
) -> None:
    other = _row("refused", "writer_node_unmapped", row_id="other")
    with patch("app.engines.packet_router.logger") as log:
        ack, outcomes, _ = await _sync(_router(tmp_path), _v1(other, synced=0))
    assert ack is None
    # L5-GUARD: the sync is deferred as contract_unproven (not refused) and the
    # tenant is no longer live; the classifier below still refuses every row.
    assert [(o.kind, o.reason) for o in outcomes] == [
        (GraphSyncOutcomeKind.DEFERRED, "contract_unproven")
    ]
    (call,) = [
        c for c in log.error.call_args_list if c.args[0] == "graph_sync_writer_node_unmapped"
    ]
    assert "deployment configuration" in call.kwargs["fix"]
    # Pure classifier: every row of that sync is refused, listed or not.
    block = _v1(other, _row("refused", "writer_node_unmapped", row_id="x"), synced=0)
    for row_id in ("other", "x", "never-listed"):
        assert sync_ack_row_outcome(block, row_id, entity_type="depots", expected_count=3)[0] is (
            GraphSyncOutcomeKind.REFUSED
        )


# ── malformed blocks fail closed ────────────────────────────────────────────


def _mutated(**changes: Any) -> dict[str, Any]:
    ack = _v1()
    ack.update(changes)
    return ack


MALFORMED: list[tuple[str, dict[str, Any]]] = [
    ("unknown_schema", _mutated(ack_schema="l9.ceg.sync-ack/v2")),
    ("null_schema", _mutated(ack_schema=None)),
    ("rows_not_list", _mutated(rows={"id": ROW_ID})),
    (
        "rows_over_cap",
        _mutated(rows=[_row("refused", "line_id_absent", f"r{i}") for i in range(101)]),
    ),
    ("truncated_not_bool", _mutated(rows_truncated="false")),
    ("truncated_missing", {k: v for k, v in _v1().items() if k != "rows_truncated"}),
    ("lines_not_mapping", _mutated(lines=[])),
    ("unknown_outcome", _mutated(rows=[_row("ignored", "line_id_absent", "other")])),
    ("stale_wrong_reason", _mutated(rows=[_row("stale", "line_id_absent", "other")])),
    ("empty_id", _mutated(rows=[_row("refused", "line_id_absent", "")])),
    ("unhashable_reason_list", _mutated(rows=[_row("refused", [], "other")])),  # type: ignore[arg-type]
    ("unhashable_reason_map", _mutated(rows=[_row("refused", {}, "other")])),  # type: ignore[arg-type]
    ("unhashable_outcome", _mutated(rows=[_row([], "line_id_absent", "other")])),  # type: ignore[arg-type]
    (
        "bool_version",
        _mutated(rows=[_row("stale", "stale_sync_version", "o", stored_version=True)]),
    ),
    (
        "missing_key",
        _mutated(rows=[{"id": "o", "outcome": "stale", "reason": "stale_sync_version"}]),
    ),
    (
        "duplicate_id",
        _mutated(
            rows=[_row("refused", "line_id_absent", "o"), _row("refused", "line_id_absent", "o")]
        ),
    ),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(("name", "ack"), MALFORMED, ids=[m[0] for m in MALFORMED])
async def test_a_malformed_versioned_block_is_never_a_confirmation(
    tmp_path: Path, name: str, ack: dict[str, Any]
) -> None:
    assert parse_sync_ack_v1(ack) is None
    result, outcomes, _ = await _sync(_router(tmp_path), ack)
    assert result is None
    assert [(o.kind, o.reason) for o in outcomes] == [
        (GraphSyncOutcomeKind.RETRYABLE, "ack_malformed")
    ]


@pytest.mark.asyncio
async def test_an_unknown_refused_reason_is_a_refusal_not_a_malformed_block(
    tmp_path: Path,
) -> None:
    """Addendum A2: a v1 consumer treats an unknown refused reason as a refusal.

    This case was ``unknown_reason`` in MALFORMED (L5-D); A2 (Cognitive.Engine.Graphs
    ``two-writer-contract-v1-A2.md``) superseded that rule.
    """
    ack = _mutated(rows=[_row("refused", "made_up")], status="all_rejected", synced_count=0)
    assert parse_sync_ack_v1(ack) is not None
    with patch("app.engines.packet_router.logger") as log:
        result, outcomes, _ = await _sync(_router(tmp_path), ack)
    assert result is None
    assert [(o.kind, o.reason) for o in outcomes] == [
        (GraphSyncOutcomeKind.REFUSED, "refused:made_up")
    ]
    (call,) = [c for c in log.warning.call_args_list if c.args[0] == "graph_sync_row_refused"]
    assert call.kwargs["ceg_reason"] == "made_up"
    assert call.kwargs["reason_known"] is False


@pytest.mark.asyncio
async def test_a_versioned_answer_for_another_endpoint_does_not_confirm(tmp_path: Path) -> None:
    ack, outcomes, _ = await _sync(_router(tmp_path), _mutated(entity_type="other"))
    assert ack is None
    assert outcomes[0].kind is GraphSyncOutcomeKind.RETRYABLE


# ── no ack_schema: the pre-v1 classification exactly ────────────────────────

LEGACY: list[tuple[dict[str, Any], GraphSyncOutcomeKind, str]] = [
    (
        {"status": "success", "entity_type": "depots", "synced_count": 1},
        GraphSyncOutcomeKind.ACKNOWLEDGED,
        "acknowledged",
    ),
    (
        {"status": "all_rejected", "entity_type": "depots", "synced_count": 0},
        GraphSyncOutcomeKind.REFUSED,
        "all_rejected",
    ),
    (
        {"status": "success", "entity_type": "depots", "synced_count": 1, "rejected_count": 1},
        GraphSyncOutcomeKind.REFUSED,
        "rows_rejected",
    ),
    (
        # A pre-v1 ack is not read for rows: stale_count alone changes nothing.
        {"status": "success", "entity_type": "depots", "synced_count": 1, "stale_count": 1},
        GraphSyncOutcomeKind.ACKNOWLEDGED,
        "acknowledged",
    ),
    (
        {"status": "success", "entity_type": "depots", "synced_count": 2},
        GraphSyncOutcomeKind.RETRYABLE,
        "unacknowledged",
    ),
    ({"status": "partial"}, GraphSyncOutcomeKind.RETRYABLE, "unacknowledged"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(("ack", "kind", "reason"), LEGACY)
async def test_without_ack_schema_the_classification_is_unchanged(
    tmp_path: Path, ack: dict[str, Any], kind: GraphSyncOutcomeKind, reason: str
) -> None:
    result, outcomes, _ = await _sync(_router(tmp_path), ack)
    assert [(o.kind, o.reason) for o in outcomes] == [(kind, reason)]
    if kind is GraphSyncOutcomeKind.ACKNOWLEDGED:
        assert result is not None and ack.items() <= result.items()
    else:
        assert result is None
    assert sync_ack_settles_row(ack, ROW_ID) is True


# ── settled-history predicate (echo guard G4 input) ─────────────────────────


@pytest.mark.parametrize(
    ("ack", "settles"),
    [
        (None, True),
        ({"status": "success", "entity_type": "depots", "synced_count": 1}, True),
        (_v1(), True),
        (_v1(_row("refused", "line_id_absent", row_id="other"), synced=0), True),
        (_v1(_row("refused", "line_provenance_absent")), False),
        (_v1(_row("stale", "stale_sync_version")), False),
        (_v1(truncated=True), False),
        (_v1(_row("refused", "writer_node_unmapped", row_id="other"), synced=0), False),
        (_mutated(rows="bad"), False),
        (_mutated(rows=[_row("refused", [], ROW_ID)]), False),  # type: ignore[arg-type]
    ],
)
def test_sync_ack_settles_row(ack: Any, settles: bool) -> None:
    assert sync_ack_settles_row(ack, ROW_ID) is settles


# ── unkeyed line items (childsync edgeidentity) ─────────────────────────────

KEYED = {"code": "HDPE", "line_id": "411"}
UNKEYED = {"code": "PP"}


def _project(spec: dict[str, Any], lines: Any) -> Any:
    contract = resolve_graph_sync_contract(spec, node_label="Depot")
    assert contract is not None
    return project_graph_sync_row(
        entity_id=ROW_ID, fields={"capacity": 1.0, "handled_items": lines}, contract=contract
    )


def test_without_edgeidentity_unkeyed_items_ride_unchanged() -> None:
    contract = resolve_graph_sync_contract(SYNTH_SPEC, node_label="Depot")
    assert contract is not None and contract.child_identities == ()
    projection = _project(SYNTH_SPEC, [KEYED, UNKEYED])
    assert projection.row is not None
    assert projection.row["handled_items"] == [KEYED, UNKEYED]
    assert projection.unkeyed == ()


def test_edgeidentity_drops_unkeyed_items_and_counts_them() -> None:
    spec = _with_identity(SYNTH_SPEC)
    contract = resolve_graph_sync_contract(spec, node_label="Depot")
    assert contract is not None and contract.child_identities == (("handled_items", "line_id"),)
    projection = _project(spec, [KEYED, UNKEYED, {"code": "PE", "line_id": ""}])
    assert projection.row is not None
    assert projection.row["handled_items"] == [KEYED]
    assert projection.unkeyed == (("handled_items", 2),)


def test_edgeidentity_omits_a_field_left_with_no_items_never_sends_empty() -> None:
    projection = _project(_with_identity(SYNTH_SPEC), [UNKEYED])
    assert projection.row is not None
    assert "handled_items" not in projection.row
    assert projection.row["capacity"] == 1.0
    assert projection.unkeyed == (("handled_items", 1),)


def test_edgeidentity_keeps_an_explicit_empty_list() -> None:
    """``[]`` means "this writer has no lines": it is the sender's statement, kept."""
    projection = _project(_with_identity(SYNTH_SPEC), [])
    assert projection.row is not None
    assert projection.row["handled_items"] == []
    assert projection.unkeyed == ()


def test_edgeidentity_enters_the_digest_only_when_declared() -> None:
    plain = resolve_graph_sync_contract(SYNTH_SPEC, node_label="Depot")
    declared = resolve_graph_sync_contract(_with_identity(SYNTH_SPEC), node_label="Depot")
    assert plain is not None and declared is not None
    assert graph_sync_contract_digest(plain) != graph_sync_contract_digest(declared)
    # The digest of an undeclared contract is the pre-change material, unchanged.
    import hashlib
    import json

    legacy = json.dumps(
        {
            "entity_type": plain.entity_type,
            "id_property": plain.id_property,
            "target_node": plain.target_node,
            "row_schema": plain.row_schema,
        },
        sort_keys=True,
        default=str,
    )
    assert graph_sync_contract_digest(plain) == hashlib.sha256(legacy.encode()).hexdigest()


@pytest.mark.asyncio
async def test_unkeyed_drop_is_logged_and_the_sent_row_omits_the_field(tmp_path: Path) -> None:
    router = _router(tmp_path, _with_identity(SYNTH_SPEC))
    with patch("app.engines.packet_router.logger") as log:
        _, outcomes, execute = await _sync(
            router, _v1(), fields={"capacity": 2.5, "handled_items": [UNKEYED]}
        )
    assert outcomes[0].kind is GraphSyncOutcomeKind.ACKNOWLEDGED
    sent = execute.await_args.kwargs["payload"]
    assert sent["batch"] == [{"depot_id": ROW_ID, "capacity": 2.5}]
    (call,) = [
        c
        for c in log.warning.call_args_list
        if c.args[0] == "graph_sync_unkeyed_line_items_dropped"
    ]
    assert call.kwargs["dropped_count"] == 1

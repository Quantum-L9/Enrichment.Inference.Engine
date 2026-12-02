"""Addendum A3: the exact top-level member set of a two-writer sync ack.

Contract (M-A3, verbatim): "A v1 or v1.1 sync ack may also carry the legacy
summary members ``status``, ``entity_type``, ``synced_count``, ``stale_count``,
``undeclared_properties``, ``unmatched_count``, ``rejected_count``; consumers
ignore them when classifying rows. Under A2 (v1.1) it also carries
``ack_extensions`` and ``extensions``. Any other unknown member is refused. A
result without ``ack_schema`` is not a two-writer ack and is classified by
``status``."

Lane scope (spec ``ca1f8ae``): this changes only which top-level members are
permitted. ``ack_extensions`` and ``extensions`` are permitted names whatever
their values (L5-D2 handling of their values is unchanged), and row
classification is unchanged (A3-CLASSIFY is open). An ack whose versioned block
carries any other top-level member is malformed: it never confirms a row, and
the row stays retryable as ``ack_malformed``.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane SYNC-ACK-A3 (M-A3)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
import yaml
from constellation_node_sdk.transport import create_transport_packet

from app.engines.domain_yaml_reader import DomainYamlReader
from app.engines.packet_router import (
    SYNC_ACK_CORE_MEMBERS,
    SYNC_ACK_EXTENSION_MEMBERS,
    SYNC_ACK_LEGACY_SUMMARY_MEMBERS,
    GraphSyncOutcome,
    GraphSyncOutcomeKind,
    PacketRouter,
    parse_sync_ack_v1,
    sync_ack_row_outcome,
    sync_ack_settles_row,
)
from tests.unit.l5_guard_live import make_contract_live

pytestmark = pytest.mark.unit

GATE = "https://gate-node:8080"
TENANT = "synthco"
ROW_ID = "d-1"
ENTITY_TYPE = "depots"

LEGACY_VALUES: dict[str, Any] = {
    "status": "success",
    "entity_type": ENTITY_TYPE,
    "synced_count": 1,
    "stale_count": 0,
    "undeclared_properties": [],
    "unmatched_count": 0,
    "rejected_count": 0,
}

SPEC: dict[str, Any] = {
    "name": TENANT,
    "version": "1.0.0",
    "ontology": {
        "nodes": [
            {
                "label": "Depot",
                "properties": [
                    {"name": "depot_id", "type": "string"},
                    {"name": "capacity", "type": "float"},
                ],
            }
        ]
    },
    "sync": {
        "endpoints": [{"path": "/v1/sync/depots", "targetnode": "Depot", "idproperty": "depot_id"}]
    },
}


def _core() -> dict[str, Any]:
    return {
        "ack_schema": "l9.ceg.sync-ack/v1",
        "rows": [],
        "rows_truncated": False,
        "lines": {"upserted": 0, "removed_stale": 0},
    }


def _ack(**extra: Any) -> dict[str, Any]:
    """A well-formed v1 ack that confirms one plainly synced row."""
    return {**_core(), **LEGACY_VALUES, **extra}


def _v1_1(**extra: Any) -> dict[str, Any]:
    return _ack(
        ack_extensions="l9.ceg.sync-ack/v1.1",
        extensions={"captured": {"capacity": 1}, "rejected_rows": 0},
        **extra,
    )


def _outcome(ack: dict[str, Any]) -> tuple[GraphSyncOutcomeKind, str]:
    return sync_ack_row_outcome(ack, ROW_ID, entity_type=ENTITY_TYPE, expected_count=1)


# --- the member sets ------------------------------------------------------------


def test_member_sets_are_the_contract_sets() -> None:
    assert {"ack_schema", "rows", "rows_truncated", "lines"} == SYNC_ACK_CORE_MEMBERS
    assert set(LEGACY_VALUES) == SYNC_ACK_LEGACY_SUMMARY_MEMBERS
    assert {"ack_extensions", "extensions"} == SYNC_ACK_EXTENSION_MEMBERS


# --- an unknown member is refused (failing first on main) ------------------------


def test_an_unknown_top_level_member_makes_the_block_malformed() -> None:
    ack = _ack(surprise=1)
    assert parse_sync_ack_v1(ack) is None
    assert _outcome(ack) == (GraphSyncOutcomeKind.RETRYABLE, "ack_malformed")
    assert sync_ack_settles_row(ack, ROW_ID) is False


def test_an_unknown_member_never_confirms_even_with_a_success_summary() -> None:
    assert _outcome(_ack()) == (GraphSyncOutcomeKind.ACKNOWLEDGED, "acknowledged")
    assert _outcome(_ack(note="hello")) == (GraphSyncOutcomeKind.RETRYABLE, "ack_malformed")


@pytest.mark.parametrize("member", ["surprise", "errors", "created_count", "Status", ""])
def test_any_member_outside_the_sets_is_refused(member: str) -> None:
    assert parse_sync_ack_v1({**_ack(), member: 0}) is None


def test_an_unknown_member_is_refused_under_v1_1_too() -> None:
    assert parse_sync_ack_v1(_v1_1()) is not None
    assert _outcome(_v1_1(surprise=1)) == (GraphSyncOutcomeKind.RETRYABLE, "ack_malformed")


# --- the legacy summary members are permitted; classification is unchanged -------


@pytest.mark.parametrize("member", sorted(LEGACY_VALUES))
def test_each_legacy_summary_member_alone_is_accepted(member: str) -> None:
    block = parse_sync_ack_v1({**_core(), member: LEGACY_VALUES[member]})
    assert block is not None
    assert block == parse_sync_ack_v1(_core())


def test_all_legacy_summary_members_together_classify_as_before() -> None:
    """Classification still reads entity_type and status/synced_count (unchanged)."""
    block = parse_sync_ack_v1(_ack())
    assert block is not None
    assert block.rows == {}
    assert _outcome(_ack()) == (GraphSyncOutcomeKind.ACKNOWLEDGED, "acknowledged")


def test_legacy_members_do_not_change_a_listed_row() -> None:
    row = {
        "id": ROW_ID,
        "outcome": "refused",
        "reason": "line_id_absent",
        "stored_version": None,
        "incoming_version": None,
    }
    ack = _ack(rows=[row], synced_count=0, rejected_count=1)
    assert _outcome(ack) == (GraphSyncOutcomeKind.REFUSED, "refused:line_id_absent")


# --- ack_extensions / extensions: permitted names, any value ----------------------


def test_extensions_members_are_accepted_under_v1_1() -> None:
    block = parse_sync_ack_v1(_v1_1())
    assert block is not None
    assert block.extensions is not None
    assert block.extensions.captured == {"capacity": 1}
    assert _outcome(_v1_1()) == (GraphSyncOutcomeKind.ACKNOWLEDGED, "acknowledged")


@pytest.mark.parametrize(
    "members",
    [
        {"extensions": {"captured": {"capacity": 1}, "rejected_rows": 0}},
        {"extensions": "not-a-block"},
        {"ack_extensions": "l9.ceg.sync-ack/v9"},
        {"ack_extensions": "l9.ceg.sync-ack/v9", "extensions": None},
        {"ack_extensions": None},
    ],
    ids=["extensions_alone", "extensions_malformed", "unknown_version", "unknown_and_null", "null"],
)
def test_extension_member_names_are_permitted_whatever_their_values(
    members: dict[str, Any],
) -> None:
    ack = _ack(**members)
    block = parse_sync_ack_v1(ack)
    assert block is not None
    assert block.extensions is None
    assert _outcome(ack) == _outcome(_ack())


# --- results without ack_schema are classified by status, as today ----------------


def _router(tmp_path: Path) -> PacketRouter:
    root = tmp_path / "domains"
    (root / TENANT).mkdir(parents=True, exist_ok=True)
    (root / TENANT / "spec.yaml").write_text(yaml.safe_dump(SPEC), encoding="utf-8")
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


async def _sync(router: PacketRouter, answer: dict[str, Any]) -> list[GraphSyncOutcome]:
    outcomes: list[GraphSyncOutcome] = []
    with patch.object(
        router._client, "execute", new_callable=AsyncMock, return_value=_answer(answer)
    ):
        await router.notify_graph_sync(
            tenant_id=TENANT,
            entity_id=ROW_ID,
            fields={"capacity": 2.5},
            domain=TENANT,
            node_label="Depot",
            on_outcome=outcomes.append,
        )
    return outcomes


@pytest.mark.asyncio
async def test_a_routed_ack_with_only_permitted_members_confirms(tmp_path: Path) -> None:
    """route() annotates the answer with ``packet_id``; that is not a CEG member."""
    outcomes = await _sync(_router(tmp_path), _ack())
    assert [(o.kind, o.reason) for o in outcomes] == [
        (GraphSyncOutcomeKind.ACKNOWLEDGED, "acknowledged")
    ]


@pytest.mark.asyncio
async def test_a_routed_ack_with_an_unknown_member_is_malformed(tmp_path: Path) -> None:
    outcomes = await _sync(_router(tmp_path), _ack(surprise=1))
    assert [(o.kind, o.reason) for o in outcomes] == [
        (GraphSyncOutcomeKind.RETRYABLE, "ack_malformed")
    ]


@pytest.mark.asyncio
async def test_all_rejected_without_ack_schema_is_a_refused_batch(tmp_path: Path) -> None:
    rejected = {
        "status": "all_rejected",
        "entity_type": ENTITY_TYPE,
        "synced_count": 0,
        "rejected_count": 1,
    }
    outcomes = await _sync(_router(tmp_path), rejected)
    assert [(o.kind, o.reason) for o in outcomes] == [
        (GraphSyncOutcomeKind.REFUSED, "all_rejected")
    ]


@pytest.mark.asyncio
async def test_success_without_ack_schema_is_classified_as_today(tmp_path: Path) -> None:
    ok = {"status": "success", "entity_type": ENTITY_TYPE, "synced_count": 1, "surprise": 1}
    outcomes = await _sync(_router(tmp_path), ok)
    assert [(o.kind, o.reason) for o in outcomes] == [
        (GraphSyncOutcomeKind.ACKNOWLEDGED, "acknowledged")
    ]

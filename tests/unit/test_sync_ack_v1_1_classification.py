"""EIE reads CEG's ``l9.ceg.sync-ack/v1.1`` extensions and unknown refusal reasons (lane L5-D2).

Built to CEG addendum A2 of the FROZEN two-writer contract v1 (Cognitive.Engine.Graphs
PR #609, ``two-writer-contract-v1-A2.md``): ``ack_schema`` stays
``l9.ceg.sync-ack/v1``; A2 adds ``ack_extensions: "l9.ceg.sync-ack/v1.1"`` with
``extensions: {captured: {<key>: <count>}, rejected_rows: <int>}`` and two refusal
reasons, ``extension_property_rejected`` and ``confidence_invalid``. "v1 consumers
must treat an unknown reason as a refusal": a refused row with any non-empty
string reason is refused and the reason is logged verbatim. A malformed
extensions block is logged and never changes the row classification. v1-only
and no-``ack_schema`` answers classify as in lane L5-D.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L5-D2 (eie-l5-d2)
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
    SYNC_ACK_CONFIDENCE_INVALID,
    SYNC_ACK_EXTENSION_PROPERTY_REJECTED,
    SYNC_ACK_KNOWN_REFUSED_REASONS,
    SYNC_ACK_REFUSED_REASONS,
    SYNC_ACK_V1_1_REFUSED_REASONS,
    GraphSyncOutcome,
    GraphSyncOutcomeKind,
    PacketRouter,
    escape_ack_reason,
    parse_sync_ack_v1,
    sync_ack_captured_keys,
    sync_ack_row_outcome,
    sync_ack_settles_row,
)
from tests.unit.l5_guard_live import make_contract_live

pytestmark = pytest.mark.unit

GATE = "https://gate-node:8080"
TENANT = "synthco"
ROW_ID = "d-1"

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

EXTENSIONS = {
    "ack_extensions": "l9.ceg.sync-ack/v1.1",
    "extensions": {"captured": {"shift_pattern": 1, "dock_count": 1}, "rejected_rows": 0},
}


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


def _row(outcome: Any, reason: Any, row_id: str = ROW_ID) -> dict[str, Any]:
    return {
        "id": row_id,
        "outcome": outcome,
        "reason": reason,
        "stored_version": None,
        "incoming_version": None,
    }


def _ack(*rows: dict[str, Any], synced: int | None = None, **extra: Any) -> dict[str, Any]:
    ack = {
        "status": "success" if not rows else "all_rejected",
        "entity_type": "depots",
        "synced_count": (1 - len(rows)) if synced is None else synced,
        "stale_count": sum(1 for r in rows if r["outcome"] == "stale"),
        "rejected_count": sum(1 for r in rows if r["outcome"] == "refused"),
        "ack_schema": "l9.ceg.sync-ack/v1",
        "rows": list(rows),
        "rows_truncated": False,
        "lines": {},
    }
    ack.update(extra)
    return ack


async def _sync(
    router: PacketRouter, ack: dict[str, Any]
) -> tuple[dict[str, Any] | None, list[GraphSyncOutcome]]:
    outcomes: list[GraphSyncOutcome] = []
    with patch.object(router._client, "execute", new_callable=AsyncMock, return_value=_answer(ack)):
        result = await router.notify_graph_sync(
            tenant_id=TENANT,
            entity_id=ROW_ID,
            fields={"capacity": 2.5},
            domain=TENANT,
            node_label="Depot",
            on_outcome=outcomes.append,
        )
    return result, outcomes


def _refused_calls(log: Any) -> list[Any]:
    return [c for c in log.warning.call_args_list if c.args[0] == "graph_sync_row_refused"]


# ── refusal reasons ──────────────────────────────────────────────────────────


def test_the_a2_reasons_are_named_and_known() -> None:
    assert SYNC_ACK_EXTENSION_PROPERTY_REJECTED == "extension_property_rejected"
    assert SYNC_ACK_CONFIDENCE_INVALID == "confidence_invalid"
    assert {"extension_property_rejected", "confidence_invalid"} == SYNC_ACK_V1_1_REFUSED_REASONS
    assert (
        SYNC_ACK_KNOWN_REFUSED_REASONS == SYNC_ACK_REFUSED_REASONS | SYNC_ACK_V1_1_REFUSED_REASONS
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", sorted(SYNC_ACK_V1_1_REFUSED_REASONS))
async def test_an_a2_reason_is_refused(tmp_path: Path, reason: str) -> None:
    with patch("app.engines.packet_router.logger") as log:
        ack, outcomes = await _sync(_router(tmp_path), _ack(_row("refused", reason), **EXTENSIONS))
    assert ack is None
    assert [(o.kind, o.reason) for o in outcomes] == [
        (GraphSyncOutcomeKind.REFUSED, f"refused:{reason}")
    ]
    (call,) = _refused_calls(log)
    assert (call.kwargs["ceg_reason"], call.kwargs["reason_known"]) == (reason, True)


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["property_quota_exceeded", "Line ID absent (v3)"])
async def test_an_unknown_refused_reason_is_a_refusal_logged_verbatim(
    tmp_path: Path, reason: str
) -> None:
    """A2: v1 consumers must treat an unknown reason as a refusal, never a malformed block."""
    with patch("app.engines.packet_router.logger") as log:
        ack, outcomes = await _sync(_router(tmp_path), _ack(_row("refused", reason)))
    assert ack is None
    assert [(o.kind, o.reason) for o in outcomes] == [
        (GraphSyncOutcomeKind.REFUSED, f"refused:{reason}")
    ]
    (call,) = _refused_calls(log)
    assert call.kwargs["ceg_reason"] == reason
    assert call.kwargs["reason_known"] is False


def test_an_unknown_refused_reason_on_another_row_does_not_refuse_this_one() -> None:
    ack = _ack(_row("refused", "brand_new_reason", row_id="other"), synced=1)
    block = parse_sync_ack_v1(ack)
    assert block is not None
    assert block.rows["other"].outcome == "refused"
    assert block.rows["other"].reason == "brand_new_reason"
    kind, _ = sync_ack_row_outcome(ack, ROW_ID, entity_type="depots", expected_count=2)
    assert kind is not GraphSyncOutcomeKind.REFUSED


def test_a_row_refused_for_an_unknown_reason_is_never_settled() -> None:
    assert sync_ack_settles_row(_ack(_row("refused", "brand_new_reason")), ROW_ID) is False


# ── unchanged fail-closed rules ─────────────────────────────────────────────


@pytest.mark.parametrize(
    "row",
    [
        _row("refused", ""),  # a refusal must say why
        _row("refused", None),
        _row("refused", ["line_id_absent"]),
        _row("rejected", "line_id_absent"),  # unknown outcome
        _row("deferred", "brand_new_reason"),
        _row("stale", "line_id_absent"),  # stale still requires stale_sync_version
        _row("stale", "brand_new_reason"),
    ],
)
def test_unknown_outcomes_and_bad_reasons_stay_malformed(row: dict[str, Any]) -> None:
    ack = _ack(row)
    assert parse_sync_ack_v1(ack) is None
    assert sync_ack_row_outcome(ack, ROW_ID, entity_type="depots", expected_count=1) == (
        GraphSyncOutcomeKind.RETRYABLE,
        "ack_malformed",
    )


@pytest.mark.asyncio
async def test_stale_classification_is_unchanged(tmp_path: Path) -> None:
    _, outcomes = await _sync(_router(tmp_path), _ack(_row("stale", "stale_sync_version")))
    assert [(o.kind, o.reason) for o in outcomes] == [
        (GraphSyncOutcomeKind.REFUSED, "stale:stale_sync_version")
    ]


# ── ack_extensions (v1.1) ───────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_extensions_are_parsed_and_captured_keys_exposed(tmp_path: Path) -> None:
    with patch("app.engines.packet_router.logger") as log:
        ack, outcomes = await _sync(_router(tmp_path), _ack(**EXTENSIONS))
    assert ack is not None
    (outcome,) = outcomes
    assert outcome.kind is GraphSyncOutcomeKind.ACKNOWLEDGED
    assert outcome.captured_keys == ("dock_count", "shift_pattern")
    block = parse_sync_ack_v1(_ack(**EXTENSIONS))
    assert block is not None and block.extensions is not None
    assert block.extensions.captured == {"shift_pattern": 1, "dock_count": 1}
    assert block.extensions.rejected_rows == 0
    assert block.extensions_malformed is False
    (info,) = [c for c in log.info.call_args_list if c.args[0] == "graph_sync_ack_extensions"]
    assert info.kwargs["captured"] == {"shift_pattern": 1, "dock_count": 1}


@pytest.mark.asyncio
async def test_captured_keys_are_exposed_on_a_refused_row_too(tmp_path: Path) -> None:
    _, outcomes = await _sync(
        _router(tmp_path),
        _ack(_row("refused", "confidence_invalid"), **EXTENSIONS),
    )
    assert outcomes[0].kind is GraphSyncOutcomeKind.REFUSED
    assert outcomes[0].captured_keys == ("dock_count", "shift_pattern")


MALFORMED_EXTENSIONS: list[tuple[str, dict[str, Any]]] = [
    (
        "unknown_version",
        {"ack_extensions": "l9.ceg.sync-ack/v1.2", "extensions": EXTENSIONS["extensions"]},
    ),
    ("extensions_missing", {"ack_extensions": "l9.ceg.sync-ack/v1.1"}),
    ("extensions_not_mapping", {"ack_extensions": "l9.ceg.sync-ack/v1.1", "extensions": []}),
    (
        "captured_not_mapping",
        {
            "ack_extensions": "l9.ceg.sync-ack/v1.1",
            "extensions": {"captured": [], "rejected_rows": 0},
        },
    ),
    (
        "count_negative",
        {
            "ack_extensions": "l9.ceg.sync-ack/v1.1",
            "extensions": {"captured": {"k": -1}, "rejected_rows": 0},
        },
    ),
    (
        "count_bool",
        {
            "ack_extensions": "l9.ceg.sync-ack/v1.1",
            "extensions": {"captured": {"k": True}, "rejected_rows": 0},
        },
    ),
    (
        "empty_key",
        {
            "ack_extensions": "l9.ceg.sync-ack/v1.1",
            "extensions": {"captured": {"": 1}, "rejected_rows": 0},
        },
    ),
    (
        "rejected_rows_missing",
        {"ack_extensions": "l9.ceg.sync-ack/v1.1", "extensions": {"captured": {}}},
    ),
    (
        "rejected_rows_negative",
        {
            "ack_extensions": "l9.ceg.sync-ack/v1.1",
            "extensions": {"captured": {}, "rejected_rows": -2},
        },
    ),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "extra"), MALFORMED_EXTENSIONS, ids=[m[0] for m in MALFORMED_EXTENSIONS]
)
async def test_a_malformed_extensions_block_leaves_row_classification_intact(
    tmp_path: Path, name: str, extra: dict[str, Any]
) -> None:
    block = parse_sync_ack_v1(_ack(**extra))
    assert block is not None and block.extensions is None and block.extensions_malformed
    assert sync_ack_captured_keys(_ack(**extra)) == ()
    # acknowledged row stays acknowledged
    with patch("app.engines.packet_router.logger") as log:
        ack, outcomes = await _sync(_router(tmp_path), _ack(**extra))
    assert ack is not None
    assert [(o.kind, o.captured_keys) for o in outcomes] == [
        (GraphSyncOutcomeKind.ACKNOWLEDGED, ())
    ]
    assert [
        c for c in log.warning.call_args_list if c.args[0] == "graph_sync_ack_extensions_malformed"
    ]
    # refused row stays refused
    _, refused = await _sync(_router(tmp_path), _ack(_row("refused", "line_id_absent"), **extra))
    assert [(o.kind, o.reason) for o in refused] == [
        (GraphSyncOutcomeKind.REFUSED, "refused:line_id_absent")
    ]
    assert sync_ack_settles_row(_ack(**extra), ROW_ID) is True


# ── v1-only and no ack_schema: as in lane L5-D ───────────────────────────────


@pytest.mark.asyncio
async def test_a_v1_only_ack_reports_no_captured_keys(tmp_path: Path) -> None:
    ack, outcomes = await _sync(_router(tmp_path), _ack())
    assert ack is not None
    assert [(o.kind, o.reason, o.captured_keys) for o in outcomes] == [
        (GraphSyncOutcomeKind.ACKNOWLEDGED, "acknowledged", ())
    ]
    block = parse_sync_ack_v1(_ack())
    assert block is not None and block.extensions is None and not block.extensions_malformed


@pytest.mark.asyncio
async def test_without_ack_schema_extensions_are_not_read(tmp_path: Path) -> None:
    legacy = {"status": "success", "entity_type": "depots", "synced_count": 1, **EXTENSIONS}
    ack, outcomes = await _sync(_router(tmp_path), legacy)
    assert ack is not None
    assert [(o.kind, o.reason, o.captured_keys) for o in outcomes] == [
        (GraphSyncOutcomeKind.ACKNOWLEDGED, "acknowledged", ())
    ]
    assert sync_ack_captured_keys(legacy) == ()


# ── control characters in a free-text reason (M-D2-NUL) ─────────────────────


@pytest.mark.parametrize(
    ("raw", "escaped"),
    [
        ("line_id_absent", "line_id_absent"),
        ("bad\x00reason", "bad\\u0000reason"),
        ("tab\there\nnew", "tab\\u0009here\\u000anew"),
        ("del\x7fc1\x85", "del\\u007fc1\\u0085"),
        ("back\\slash", "back\\u005cslash"),
        ("ünïcode ok", "ünïcode ok"),
    ],
)
def test_escape_ack_reason_is_deterministic_and_unambiguous(raw: str, escaped: str) -> None:
    assert escape_ack_reason(raw) == escaped
    assert escape_ack_reason(raw) == escape_ack_reason(raw)
    assert not any(ord(ch) < 0x20 or 0x7F <= ord(ch) <= 0x9F for ch in escape_ack_reason(raw))


@pytest.mark.asyncio
async def test_a_nul_in_the_reason_stays_refused_and_never_reaches_storage(tmp_path: Path) -> None:
    """A reason with NUL is refused; the outcome string (stored as ``last_error``) holds no NUL."""
    raw = "bad\x00reason"
    with patch("app.engines.packet_router.logger") as log:
        ack, outcomes = await _sync(_router(tmp_path), _ack(_row("refused", raw)))
    assert ack is None
    (outcome,) = outcomes
    assert outcome.kind is GraphSyncOutcomeKind.REFUSED
    assert outcome.reason == "refused:bad\\u0000reason"
    # What the side-effect coordinator persists for a refusal (``refused:<reason>``).
    stored = f"refused:{outcome.reason}"
    assert "\x00" not in stored
    stored.encode("utf-8").decode("utf-8")  # a plain text value
    (call,) = _refused_calls(log)
    assert call.kwargs["ceg_reason"] == "bad\\u0000reason"
    assert "\x00" not in call.kwargs["reason"]
    assert call.kwargs["reason_known"] is False
    # Classification and settled history use the raw reason, unchanged.
    block = parse_sync_ack_v1(_ack(_row("refused", raw)))
    assert block is not None and block.rows[ROW_ID].reason == raw
    assert sync_ack_settles_row(_ack(_row("refused", raw)), ROW_ID) is False

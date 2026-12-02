"""Admitted undeclared enriched values reach CEG as A2 extension keys (lane L10-b).

CEG addendum A2 (a): an undeclared key travelling flat on an *enriched* row is
captured by CEG as ``xenr_<name>``; on an observed row it is dropped; a key that
matches a declared property is never captured; a row whose extension keys break
the bounds (more than 32 keys, a value over 4 KiB, a bad name, a non-scalar) is
refused whole with ``extension_property_rejected``.

EIE therefore:

* puts an extension key in the field set only when the run's graph-only toggle
  is ON, and only for an admitted, non-null scalar value of a name the endpoint
  does not declare (never an observation, never a value CEG seeded, never a
  declared name); the labeller marks it ``X_provenance: enriched`` in the
  durable field set and is its only ``X_confidence`` source;
* sends it only once it has seen CEG's ``ack_extensions`` support for the
  tenant, and only on a row that carries a declared enriched value; until then
  it stays pending in the durable intent and the next sync carries it, so
  nothing is lost;
* pre-filters to A2's bounds, so a bad key is logged and never sent rather than
  refusing the row.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L10-b (eie-l10-b)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import yaml
from constellation_node_sdk.transport import create_transport_packet

from app.engines.domain_yaml_reader import DomainYamlReader
from app.engines.packet_router import (
    EXTENSION_ATTESTATION,
    EXTENSION_MAX_KEYS,
    EXTENSION_MAX_VALUE_BYTES,
    GraphSyncContract,
    GraphSyncOutcome,
    PacketRouter,
    extension_key_defect,
    project_graph_sync_row,
    resolve_graph_sync_contract,
)
from app.services import pg_store
from tests.unit.l5_guard_live import make_contract_live

pytestmark = pytest.mark.unit

GATE = "https://gate-node:8080"
TENANT = "synthco"
ROW_ID = "d-1"
V1_1 = "l9.ceg.sync-ack/v1.1"

SPEC: dict[str, Any] = {
    "name": TENANT,
    "version": "1.0.0",
    "ontology": {
        "nodes": [
            {
                "label": "Depot",
                "properties": [
                    {"name": "depot_id", "type": "string"},
                    {"name": "capacity", "type": "float"},  # legacy (no provenance)
                    {"name": "city", "type": "string"},  # full mode
                    {"name": "city_provenance", "type": "string"},
                ],
            },
        ]
    },
    "sync": {
        "endpoints": [
            {"path": "/v1/sync/depots", "targetnode": "Depot", "idproperty": "depot_id"},
        ]
    },
}


def _contract() -> GraphSyncContract:
    contract = resolve_graph_sync_contract(SPEC, node_label="Depot")
    assert contract is not None and contract.row_schema is not None
    return contract


ENRICHED_ROW = {"city": "Austin", "city_provenance": "enriched"}


def _ext(name: str, value: Any, confidence: float | None = None) -> dict[str, Any]:
    """An extension key as the labeller writes it into the durable field set.

    With its attestation (``EXTENSION_ATTESTATION``); a field set merging
    several is attested once with :func:`_attest`.
    """
    out: dict[str, Any] = {name: value, f"{name}_provenance": "enriched"}
    if confidence is not None:
        out[f"{name}_confidence"] = confidence
    out[EXTENSION_ATTESTATION] = [name]
    return out


def _attest(fields: dict[str, Any]) -> dict[str, Any]:
    """``fields`` attested for every key the labeller marked in it (several ``_ext``)."""
    marked = [
        name
        for name in fields
        if fields.get(f"{name}_provenance") == "enriched"
        and not name.endswith(("_provenance", "_confidence"))
    ]
    return {**fields, EXTENSION_ATTESTATION: sorted(marked)}


def _project(fields: dict[str, Any], *, supported: bool = True) -> Any:
    return project_graph_sync_row(
        entity_id=ROW_ID, fields=fields, contract=_contract(), extensions_supported=supported
    )


# ── the bounds (A2 (a), D21) ────────────────────────────────────────────────


def test_the_a2_bounds_are_the_frozen_ones() -> None:
    assert EXTENSION_MAX_KEYS == 32
    assert EXTENSION_MAX_VALUE_BYTES == 4096


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("fleet_size", 12),
        ("fleet_size", 1.5),
        ("hazmat_certified", True),
        ("website", "https://example.com"),
        ("note", "x" * EXTENSION_MAX_VALUE_BYTES),
    ],
)
def test_a_bounded_scalar_with_a_valid_name_has_no_defect(name: str, value: Any) -> None:
    assert extension_key_defect(name, value) is None


@pytest.mark.parametrize(
    ("name", "value", "defect"),
    [
        ("tags", ["a"], "non_scalar"),
        ("address", {"street": "x"}, "non_scalar"),
        ("missing", None, "non_scalar"),
        ("ratio", float("nan"), "non_scalar"),
        ("note", "x" * (EXTENSION_MAX_VALUE_BYTES + 1), "value_too_large"),
        ("note", "é" * (EXTENSION_MAX_VALUE_BYTES // 2 + 1), "value_too_large"),
        ("Fleet Size", 1, "bad_name"),
        ("FleetSize", 1, "bad_name"),
        ("1st", 1, "bad_name"),
        ("", 1, "bad_name"),
        ("xenr_fleet", 1, "bad_name"),
        ("fleet_provenance", "enriched", "bad_name"),
        ("fleet_confidence", 0.5, "bad_name"),
        ("sync_version", 3, "bad_name"),
        ("line_provenance", "enriched", "bad_name"),
        ("a" * 65, 1, "bad_name"),
    ],
)
def test_anything_outside_the_bounds_has_a_defect(name: str, value: Any, defect: str) -> None:
    assert extension_key_defect(name, value) == defect


# ── the projection (packet_router.project_graph_sync_row) ───────────────────


def test_an_extension_key_is_sent_flat_on_an_enriched_row_once_supported() -> None:
    projection = _project({**ENRICHED_ROW, **_ext("fleet_size", 12, 0.7)})
    assert projection.row == {
        "depot_id": ROW_ID,
        "city": "Austin",
        "city_provenance": "enriched",
        "fleet_size": 12,
        "fleet_size_confidence": 0.7,
    }
    # The marker is EIE's own label: never on the wire, never reported as dropped.
    assert "fleet_size_provenance" not in projection.row
    assert projection.extensions == ("fleet_size",)
    assert projection.dropped == ()


def test_before_support_is_seen_nothing_is_sent_and_the_key_is_pending() -> None:
    projection = _project({**ENRICHED_ROW, **_ext("fleet_size", 12, 0.7)}, supported=False)
    assert projection.row == {"depot_id": ROW_ID, "city": "Austin", "city_provenance": "enriched"}
    assert projection.extensions == ()
    assert projection.extensions_pending == ("fleet_size",)


def test_a_row_without_a_declared_enriched_value_never_carries_extension_keys() -> None:
    observed = {"city": "Dallas", "city_provenance": "observed", **_ext("fleet_size", 12)}
    projection = _project(observed)
    assert "fleet_size" not in (projection.row or {})
    assert projection.extensions_pending == ("fleet_size",)

    legacy_only = {"capacity": 2.5, **_ext("fleet_size", 12)}
    projection = _project(legacy_only)
    assert "fleet_size" not in (projection.row or {})


def test_an_unlabelled_undeclared_key_is_still_dropped_as_before() -> None:
    projection = _project({**ENRICHED_ROW, "fleet_size": 12})
    assert "fleet_size" not in (projection.row or {})
    assert projection.dropped == ("fleet_size",)
    assert projection.extensions == ()


def test_more_than_32_candidates_sends_32_in_name_order_and_reports_the_rest() -> None:
    fields: dict[str, Any] = dict(ENRICHED_ROW)
    names = [f"ext_{i:02d}" for i in range(EXTENSION_MAX_KEYS + 3)]
    for name in names:
        fields.update(_ext(name, 1))
    projection = _project(_attest(fields))
    assert projection.extensions == tuple(names[:EXTENSION_MAX_KEYS])
    assert projection.extensions_overflow == tuple(names[EXTENSION_MAX_KEYS:])
    assert all(name not in projection.row for name in names[EXTENSION_MAX_KEYS:])


def test_undeclared_companions_count_against_the_32_key_budget() -> None:
    """Every undeclared key on the wire counts, so CEG never sees more than 32."""
    fields: dict[str, Any] = {**ENRICHED_ROW, "city_confidence": 0.9}  # undeclared companion
    for i in range(EXTENSION_MAX_KEYS):
        fields.update(_ext(f"ext_{i:02d}", 1, 0.5))
    projection = _project(_attest(fields))
    assert projection.row is not None
    schema = _contract().row_schema or {}
    undeclared = [key for key in projection.row if key not in schema]
    assert len(undeclared) <= EXTENSION_MAX_KEYS
    assert projection.row["city_confidence"] == 0.9
    assert projection.extensions_overflow


def test_a_value_outside_the_bounds_is_never_sent_and_never_refuses_the_row() -> None:
    fields = {
        **ENRICHED_ROW,
        **_ext("tags", ["a", "b"]),
        **_ext("note", "x" * (EXTENSION_MAX_VALUE_BYTES + 1)),
        **_ext("fleet_size", 12),
    }
    projection = _project(_attest(fields))
    assert projection.row is not None
    assert projection.row["fleet_size"] == 12
    assert "tags" not in projection.row and "note" not in projection.row
    assert dict(projection.extensions_rejected) == {
        "note": "value_too_large",
        "tags": "non_scalar",
    }


def test_a_declared_name_is_never_sent_twice() -> None:
    # `city` is declared: its label is the declared path's, never an extension.
    projection = _project({**ENRICHED_ROW, "capacity": 2.5})
    assert projection.extensions == ()
    assert projection.row is not None
    assert list(projection.row).count("city") == 1


def test_an_extension_companion_is_kept_only_when_valid() -> None:
    projection = _project({**ENRICHED_ROW, **_ext("fleet_size", 12, 1.5)})
    assert projection.row is not None
    assert projection.row["fleet_size"] == 12
    assert "fleet_size_confidence" not in projection.row


def test_the_l10c_companion_rule_is_unchanged() -> None:
    projection = _project({"city": "Austin", "city_provenance": "observed", "city_confidence": 0.9})
    assert projection.row is not None
    assert "city_confidence" not in projection.row


# ── the field set (handlers.converge_graph_fields) ──────────────────────────


def _v2(**evidence: dict[str, Any]) -> dict[str, Any]:
    return {"response_contract": "v2", "field_evidence": evidence}


def _admitted(value: Any, confidence: float | None = None) -> dict[str, Any]:
    entry: dict[str, Any] = {"state": "inferred", "admitted": True, "value": value}
    if confidence is not None:
        entry["confidence"] = confidence
    return entry


async def _field_set(
    result: dict[str, Any],
    *,
    toggle: bool,
    request_entity: dict[str, Any] | None = None,
    pending: dict[str, dict[str, Any]] | None = None,
    refused: frozenset[str] | None = None,
    settled: dict[str, dict[str, Any]] | None = None,
    confidences: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from app.engines.handlers import converge_graph_fields

    with (
        patch(
            "app.engines.handlers._settled_graph_fields",
            new=AsyncMock(return_value=settled or {}),
        ),
        patch(
            "app.engines.handlers._pending_graph_extensions",
            new=AsyncMock(
                return_value=pg_store.ExtensionHistory(
                    pending=pending or {}, refused=refused or frozenset()
                )
            ),
        ),
    ):
        return await converge_graph_fields(
            tenant=TENANT,
            entity_id=ROW_ID,
            domain=TENANT,
            result=result,
            request_entity=request_entity or {},
            domain_spec=SPEC,
            node_label="Depot",
            shape=lambda _domain, values: values,
            include_graph_only=toggle,
            confidences=confidences,
        )


@pytest.mark.asyncio
async def test_toggle_on_labels_an_admitted_undeclared_scalar_as_an_extension() -> None:
    # M-XCONF (lane L10-c3): the companion is the captured consensus field score,
    # on v2 as on v1, never the ``field_evidence`` confidence.
    fields = await _field_set(
        _v2(city=_admitted("Austin"), fleet_size=_admitted(12)),
        toggle=True,
        confidences={"city": 0.8, "fleet_size": 0.6},
    )
    assert fields["fleet_size"] == 12
    assert fields["fleet_size_provenance"] == "enriched"
    assert fields["fleet_size_confidence"] == 0.6
    assert fields["city_provenance"] == "enriched"


@pytest.mark.asyncio
async def test_toggle_off_sends_no_extension_key() -> None:
    fields = await _field_set(
        _v2(city=_admitted("Austin"), fleet_size=_admitted(12, 0.6)),
        toggle=False,
        pending={"hours": {"hours": "24/7"}},
    )
    assert "fleet_size_provenance" not in fields
    assert "fleet_size_confidence" not in fields
    assert "hours" not in fields


@pytest.mark.asyncio
async def test_only_admitted_bounded_values_become_extension_keys() -> None:
    result = _v2(
        city=_admitted("Austin"),
        tags=_admitted(["a"]),
        note=_admitted("x" * (EXTENSION_MAX_VALUE_BYTES + 1)),
        rumour={"state": "inferred", "admitted": False, "value": "maybe", "confidence": 0.9},
    )
    with patch("app.engines.handlers.logger") as log:
        fields = await _field_set(result, toggle=True, request_entity={"phone": "555"})
    assert "tags_provenance" not in fields
    assert "note_provenance" not in fields
    assert "rumour" not in fields
    assert "phone_provenance" not in fields  # an observation is never an extension
    rejected = [
        c.kwargs
        for c in log.info.call_args_list
        if c.args[0] == "graph_sync_extension_key_rejected"
    ]
    assert {r["field"]: r["reason"] for r in rejected} == {
        "note": "value_too_large",
        "tags": "non_scalar",
    }


@pytest.mark.asyncio
async def test_a_value_ceg_seeded_is_never_echoed_as_an_extension() -> None:
    result = _v2(city=_admitted("Austin"), fleet_size=_admitted(12))
    with patch("app.engines.handlers.graph_origin_fields", return_value=frozenset({"fleet_size"})):
        fields = await _field_set(result, toggle=True)
    assert "fleet_size_provenance" not in fields


@pytest.mark.asyncio
async def test_an_incoming_extension_confidence_never_passes_through() -> None:
    """The labeller is the only ``X_confidence`` source (A2 (b), lane L10-c)."""
    result = _v2(city=_admitted("Austin"), fleet_size=_admitted(12))
    result["field_evidence"]["fleet_size_confidence"] = _admitted(0.99)
    fields = await _field_set(result, toggle=True)
    assert fields["fleet_size_provenance"] == "enriched"
    assert "fleet_size_confidence" not in fields or fields.get("fleet_size_confidence") != 0.99


@pytest.mark.asyncio
async def test_a_pending_extension_rides_the_next_sync_and_the_current_value_wins() -> None:
    pending = {
        "hours": {"hours": "24/7", "hours_confidence": 0.4},
        "fleet_size": {"fleet_size": 3, "fleet_size_confidence": 0.9},
    }
    fields = await _field_set(
        _v2(city=_admitted("Austin"), fleet_size=_admitted(12)), toggle=True, pending=pending
    )
    assert fields["hours"] == "24/7"
    assert fields["hours_provenance"] == "enriched"
    assert fields["hours_confidence"] == 0.4
    # Confidence moves with its value: the current value carries no stale one.
    assert fields["fleet_size"] == 12
    assert "fleet_size_confidence" not in fields


@pytest.mark.asyncio
async def test_extension_keys_keep_their_row_enriched_when_the_echo_guard_settles_it() -> None:
    """CodeRabbit #454: a guard-emptied row would strand the extension pending forever."""
    # L10-c4 (M-L10C4-C): the recorded companion state (none sent) rides in the entry.
    settled = {"city": {"city": "Austin", "city_provenance": "enriched", "city_confidence": None}}
    guarded_only = await _field_set(_v2(city=_admitted("Austin")), toggle=False, settled=settled)
    assert "city" not in guarded_only  # the guard still suppresses with no extension
    fields = await _field_set(
        _v2(city=_admitted("Austin"), fleet_size=_admitted(12)), toggle=True, settled=settled
    )
    assert fields["city_provenance"] == "enriched"
    assert fields["fleet_size_provenance"] == "enriched"
    projection = _project(fields)
    assert projection.extensions == ("fleet_size",)


@pytest.mark.asyncio
async def test_a_restored_unguarded_field_set_still_records_its_companion_state() -> None:
    """L10-c4 (#485 review): the record survives the extension step's restore."""
    from app.engines.sync_field_set import COMPANION_STATE

    settled = {"city": {"city": "Austin", "city_provenance": "enriched", "city_confidence": None}}
    guarded = await _field_set(_v2(city=_admitted("Dallas")), toggle=False, settled=settled)
    assert guarded[COMPANION_STATE] == {"city": None}, "the normal guarded case records"
    restored = await _field_set(
        _v2(city=_admitted("Austin"), fleet_size=_admitted(12)), toggle=True, settled=settled
    )
    assert restored["city"] == "Austin", "the guard-emptied row was restored for the extension"
    assert restored[COMPANION_STATE] == {"city": None}, "the restored field set keeps its record"
    assert "fleet_size" not in restored[COMPANION_STATE], "an extension key records nothing"


@pytest.mark.asyncio
async def test_a_key_on_a_row_ceg_refused_for_extensions_is_not_sent_again() -> None:
    with patch("app.engines.handlers.logger") as log:
        fields = await _field_set(
            _v2(city=_admitted("Austin"), fleet_size=_admitted(12)),
            toggle=True,
            refused=frozenset({"fleet_size"}),
        )
    assert "fleet_size_provenance" not in fields
    rejected = [
        c.kwargs
        for c in log.info.call_args_list
        if c.args[0] == "graph_sync_extension_key_rejected"
    ]
    assert rejected[0]["reason"] == "refused_by_ceg"


# ── retention (pg_store.pending_extension_values) ───────────────────────────


def _v11_ack(captured: dict[str, int], *rows: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": "success" if not rows else "all_rejected",
        "entity_type": "depots",
        "synced_count": 1 - len(rows),
        "stale_count": 0,
        "rejected_count": len(rows),
        "ack_schema": "l9.ceg.sync-ack/v1",
        "rows": list(rows),
        "rows_truncated": False,
        "lines": {},
        "ack_extensions": V1_1,
        "extensions": {"captured": captured, "rejected_rows": 0},
    }


DECLARED = frozenset({"depot_id", "capacity", "city", "city_provenance"})


def test_an_extension_not_yet_captured_stays_pending() -> None:
    intents = [
        ({**ENRICHED_ROW, **_ext("hours", "24/7", 0.4)}, None),
        ({**ENRICHED_ROW, **_ext("fleet_size", 3)}, {"status": "success", "synced_count": 1}),
    ]
    assert pg_store.pending_extension_values(intents, DECLARED, ROW_ID) == {
        "hours": {"hours": "24/7", "hours_confidence": 0.4},
        "fleet_size": {"fleet_size": 3},
    }


@pytest.mark.parametrize("key", ["fleet_size", "xenr_fleet_size"])
def test_a_captured_extension_is_no_longer_pending(key: str) -> None:
    intents = [({**ENRICHED_ROW, **_ext("fleet_size", 3)}, _v11_ack({key: 1}))]
    assert pg_store.pending_extension_values(intents, DECLARED, ROW_ID) == {}


def test_a_capture_on_a_refused_row_does_not_count() -> None:
    refused = {
        "id": ROW_ID,
        "outcome": "refused",
        "reason": "line_id_absent",
        "stored_version": None,
        "incoming_version": None,
    }
    intents = [({**ENRICHED_ROW, **_ext("fleet_size", 3)}, _v11_ack({"fleet_size": 1}, refused))]
    assert pg_store.pending_extension_values(intents, DECLARED, ROW_ID) == {
        "fleet_size": {"fleet_size": 3}
    }


def test_the_latest_value_wins_and_declared_or_unlabelled_names_are_never_pending() -> None:
    intents = [
        ({**ENRICHED_ROW, **_ext("fleet_size", 3)}, None),
        ({**ENRICHED_ROW, **_ext("fleet_size", 5), "loose": 1}, None),
    ]
    assert pg_store.pending_extension_values(intents, DECLARED, ROW_ID) == {
        "fleet_size": {"fleet_size": 5}
    }


def test_a_row_refused_for_extensions_marks_its_keys_refused_until_captured() -> None:
    refused = {
        "id": ROW_ID,
        "outcome": "refused",
        "reason": "extension_property_rejected",
        "stored_version": None,
        "incoming_version": None,
    }
    sent = {**ENRICHED_ROW, **_ext("fleet_size", 3)}
    history = pg_store.extension_history([(sent, _v11_ack({}, refused))], DECLARED, ROW_ID)
    assert history.refused == frozenset({"fleet_size"}) and history.pending == {}
    later = pg_store.extension_history(
        [(sent, _v11_ack({}, refused)), (sent, _v11_ack({"xenr_fleet_size": 1}))],
        DECLARED,
        ROW_ID,
    )
    assert later.refused == frozenset() and later.pending == {}


# ── end to end through the router (support is learnt from CEG's ack) ────────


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


async def _send(router: PacketRouter, ack: dict[str, Any]) -> dict[str, Any]:
    outcomes: list[GraphSyncOutcome] = []
    fields = {**ENRICHED_ROW, **_ext("fleet_size", 12, 0.7)}
    with (
        patch.object(
            router._client, "execute", new_callable=AsyncMock, return_value=_answer(ack)
        ) as ex,
        patch.object(pg_store, "_engine", None),
    ):
        await router.notify_graph_sync(
            tenant_id=TENANT,
            entity_id=ROW_ID,
            fields=fields,
            domain=TENANT,
            node_label="Depot",
            on_outcome=outcomes.append,
        )
    (row,) = ex.await_args.kwargs["payload"]["batch"]
    return dict(row)


@pytest.mark.asyncio
async def test_support_is_learnt_from_a_v1_1_ack_and_the_next_sync_sends(tmp_path: Path) -> None:
    router = _router(tmp_path)
    v1_only = {k: v for k, v in _v11_ack({}).items() if k not in ("ack_extensions", "extensions")}
    with patch("app.engines.packet_router.logger") as log:
        first = await _send(router, v1_only)
    assert "fleet_size" not in first
    assert any(c.args[0] == "graph_sync_extension_unsupported" for c in log.info.call_args_list)
    second = await _send(router, _v11_ack({}))
    assert "fleet_size" not in second  # support is seen on this answer, not before it
    third = await _send(router, _v11_ack({"fleet_size": 1}))
    assert third["fleet_size"] == 12
    assert third["fleet_size_confidence"] == 0.7
    assert "fleet_size_provenance" not in third


@pytest.mark.asyncio
async def test_a_malformed_extensions_block_is_not_support(tmp_path: Path) -> None:
    router = _router(tmp_path)
    bad = {**_v11_ack({}), "extensions": {"captured": "x", "rejected_rows": 0}}
    await _send(router, bad)
    assert "fleet_size" not in await _send(router, _v11_ack({}) | {"extensions": "x"})


@pytest.mark.asyncio
async def test_support_recorded_durably_is_read_once_per_tenant(tmp_path: Path) -> None:
    router = _router(tmp_path)
    seen = AsyncMock(return_value=True)
    fields = {**ENRICHED_ROW, **_ext("fleet_size", 12)}
    ok = {"status": "success", "entity_type": "depots", "synced_count": 1}
    for _ in range(2):
        make_contract_live(router, TENANT)  # L5-GUARD: ok (no ack_schema) demotes
        with (
            patch.object(
                router._client, "execute", new_callable=AsyncMock, return_value=_answer(ok)
            ) as ex,
            patch.object(pg_store, "_engine", MagicMock()),
            patch.object(pg_store, "graph_sync_extension_support_seen", seen),
        ):
            await router.notify_graph_sync(
                tenant_id=TENANT, entity_id=ROW_ID, fields=fields, node_label="Depot"
            )
        (row,) = ex.await_args.kwargs["payload"]["batch"]
        assert row["fleet_size"] == 12
    seen.assert_awaited_once_with(TENANT)


@pytest.mark.asyncio
async def test_a_v1_answer_after_support_turns_extension_egress_off(tmp_path: Path) -> None:
    router = _router(tmp_path)
    await _send(router, _v11_ack({}))
    assert (await _send(router, _v11_ack({})))["fleet_size"] == 12
    v1_only = {k: v for k, v in _v11_ack({}).items() if k not in ("ack_extensions", "extensions")}
    await _send(router, v1_only)
    assert "fleet_size" not in await _send(router, _v11_ack({}))


# ── CodeRabbit #454 second review ───────────────────────────────────────────


def test_a_terminal_refusal_recorded_only_in_last_error_quarantines_its_keys() -> None:
    """A terminal refusal stores no answer, only ``refused:<reason>`` in ``last_error``."""
    sent = {**ENRICHED_ROW, **_ext("fleet_size", 3)}
    error = "refused:refused:extension_property_rejected;retried_in_claim"
    history = pg_store.extension_history([(sent, None, error)], DECLARED, ROW_ID)
    assert history.refused == frozenset({"fleet_size"}) and history.pending == {}
    other = pg_store.extension_history([(sent, None, "refused:line_id_absent")], DECLARED, ROW_ID)
    assert other.refused == frozenset() and "fleet_size" in other.pending


def test_a_refusal_quarantines_only_the_keys_the_row_carried() -> None:
    """Keys the projection held back over the 32-key bound were never sent."""
    fields: dict[str, Any] = dict(ENRICHED_ROW)
    names = [f"ext_{i:02d}" for i in range(EXTENSION_MAX_KEYS + 2)]
    for name in names:
        fields.update(_ext(name, 1))
    fields = _attest(fields)

    def sent_keys(f: Any) -> tuple[str, ...]:
        return _project(dict(f)).extensions

    history = pg_store.extension_history(
        [(fields, None, "refused:refused:extension_property_rejected")],
        DECLARED,
        ROW_ID,
        sent_keys,
    )
    assert history.refused == frozenset(names[:EXTENSION_MAX_KEYS])
    assert set(history.pending) == set(names[EXTENSION_MAX_KEYS:])


@pytest.mark.asyncio
async def test_a_malformed_extension_block_never_turns_support_off(tmp_path: Path) -> None:
    router = _router(tmp_path)
    await _send(router, _v11_ack({}))
    unknown = {**_v11_ack({}), "ack_extensions": "l9.ceg.sync-ack/v9"}
    await _send(router, unknown)
    assert (await _send(router, _v11_ack({})))["fleet_size"] == 12


@pytest.mark.asyncio
async def test_a_newer_answer_wins_over_a_durable_lookup_in_flight(tmp_path: Path) -> None:
    router = _router(tmp_path)
    v1_only = {k: v for k, v in _v11_ack({}).items() if k not in ("ack_extensions", "extensions")}

    async def stale_lookup(_tenant: str) -> bool:
        router._note_extension_support(TENANT, v1_only)  # a rollback answer lands meanwhile
        return True

    with (
        patch.object(pg_store, "_engine", MagicMock()),
        patch.object(pg_store, "graph_sync_extension_support_seen", stale_lookup),
    ):
        assert await router._extensions_supported(TENANT) is False
    assert TENANT not in router._extension_support


# ── CodeRabbit #454 third review ────────────────────────────────────────────


def test_history_remembers_the_value_ceg_captured() -> None:
    sent = {**ENRICHED_ROW, **_ext("fleet_size", 3, 0.5)}
    history = pg_store.extension_history([(sent, _v11_ack({"fleet_size": 1}))], DECLARED, ROW_ID)
    assert history.captured == {"fleet_size": {"fleet_size": 3, "fleet_size_confidence": 0.5}}
    assert history.pending == {}


@pytest.mark.asyncio
async def test_an_unchanged_captured_value_never_starves_a_pending_key() -> None:
    captured = {f"ext_{i:02d}": {f"ext_{i:02d}": 1} for i in range(EXTENSION_MAX_KEYS)}
    evidence = {f"ext_{i:02d}": _admitted(1) for i in range(EXTENSION_MAX_KEYS)}
    evidence["ext_00"] = _admitted(2)  # changed since CEG captured it
    from app.engines.handlers import converge_graph_fields

    history = pg_store.ExtensionHistory(
        pending={"ext_99": {"ext_99": 7}}, refused=frozenset(), captured=captured
    )
    with (
        patch("app.engines.handlers._settled_graph_fields", new=AsyncMock(return_value={})),
        patch(
            "app.engines.handlers._pending_graph_extensions", new=AsyncMock(return_value=history)
        ),
    ):
        fields = await converge_graph_fields(
            tenant=TENANT,
            entity_id=ROW_ID,
            domain=TENANT,
            result=_v2(city=_admitted("Austin"), **evidence),
            request_entity={},
            domain_spec=SPEC,
            node_label="Depot",
            shape=lambda _domain, values: values,
            include_graph_only=True,
        )
    projection = _project(fields)
    assert "ext_99" in projection.extensions  # the pending key goes out
    assert "ext_00" in projection.extensions  # a changed captured value is resent
    # An unchanged captured value gets no extension label, so it never reaches the row.
    assert "ext_01_provenance" not in fields
    assert projection.row is not None and "ext_01" not in projection.row


@pytest.mark.asyncio
async def test_a_live_negative_answer_is_never_overturned_by_the_store(tmp_path: Path) -> None:
    router = _router(tmp_path)
    v1_only = {k: v for k, v in _v11_ack({}).items() if k not in ("ack_extensions", "extensions")}
    router._note_extension_support(TENANT, v1_only)
    seen = AsyncMock(return_value=True)
    with (
        patch.object(pg_store, "_engine", MagicMock()),
        patch.object(pg_store, "graph_sync_extension_support_seen", seen),
    ):
        assert await router._extensions_supported(TENANT) is False
    seen.assert_not_awaited()


# ── CodeRabbit #454 fourth review ───────────────────────────────────────────


@pytest.mark.parametrize(("held", "value"), [(1, True), (True, 1), (1, 1.0)])
def test_a_captured_value_of_another_wire_type_is_not_the_same(held: Any, value: Any) -> None:
    from app.engines.handlers import _already_captured

    assert _already_captured({"flag": held}, "flag", value, None) is False
    assert _already_captured({"flag": value}, "flag", value, None) is True


def test_a_newer_pending_value_supersedes_the_captured_one() -> None:
    captured = ({**ENRICHED_ROW, **_ext("fleet_size", 3)}, _v11_ack({"fleet_size": 1}))
    newer = ({**ENRICHED_ROW, **_ext("fleet_size", 7)}, None)
    history = pg_store.extension_history([captured, newer], DECLARED, ROW_ID)
    assert history.pending == {"fleet_size": {"fleet_size": 7}}
    assert "fleet_size" not in history.captured


def test_an_admitted_companion_named_value_never_passes_through_as_one() -> None:
    """The labeller is the only source of ``X_provenance`` / ``X_confidence`` (audit #464).

    An admitted value named like a companion of another admitted value is dropped
    before selection; one with no admitted base value, and every other value, is
    kept unchanged.
    """
    from app.engines.handlers import _without_companion_values

    admitted = {
        "city": "Austin",
        "fleet_size": 12,
        "fleet_size_provenance": "enriched",
        "fleet_size_confidence": 0.9,
        "orphan_provenance": "enriched",
    }
    assert _without_companion_values(admitted) == {
        "city": "Austin",
        "fleet_size": 12,
        "orphan_provenance": "enriched",
    }


def _unlabelled(fields: dict[str, Any], contract: Any) -> dict[str, Any]:
    from app.engines.handlers import _unlabelled_graph_fields

    router = MagicMock()
    router.graph_sync_contract.return_value = contract
    with patch("app.engines.packet_router.get_router", return_value=router):
        return _unlabelled_graph_fields(TENANT, fields, "Depot", MagicMock())


def _row(fields: dict[str, Any]) -> dict[str, Any]:
    return dict(_project(fields, supported=True).row)


def _companions(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if k.endswith(("_provenance", "_confidence"))}


# Every path into a graph sync payload (CTO DIRECTIVE 454): a key named
# X_provenance / X_confidence / line_provenance written by a provider, admitted,
# or sent by the consumer never reaches the row; only the labeller's do.
FORGED = {
    "city_provenance": "observed",
    "city_confidence": 0.1,
    "capacity_confidence": 0.2,
    "fleet_size_provenance": "enriched",
    "fleet_size_confidence": 0.3,
    "line_provenance": "enriched",
}


@pytest.mark.asyncio
@pytest.mark.parametrize("toggle", [True, False])
async def test_path_converge_v2_admitted_companions_never_reach_the_row(toggle: bool) -> None:
    """Converge v2: admitted values named like companions are dropped before selection."""
    result = _v2(
        city=_admitted("Austin"),
        capacity=_admitted(2.0),
        fleet_size=_admitted(12),
        **{name: _admitted(value) for name, value in FORGED.items()},
    )
    fields = await _field_set(result, toggle=toggle)
    row = _row(fields)
    assert _companions(row) == {"city_provenance": "enriched"}
    # ON: fleet_size is the labeller's own extension key (no admitted confidence,
    # so no companion); OFF: an unmarked undeclared value, dropped.
    assert _project(fields, supported=True).extensions == (("fleet_size",) if toggle else ())
    assert fields.get("fleet_size_confidence") is None


@pytest.mark.asyncio
@pytest.mark.parametrize("toggle", [True, False])
async def test_path_converge_v1_admitted_companions_never_reach_the_row(toggle: bool) -> None:
    """Converge v1: the answer's ``fields`` are admitted; companion names are dropped."""
    result = {"fields": {"city": "Austin", "capacity": 2.0, "fleet_size": 12, **FORGED}}
    fields = await _field_set(result, toggle=toggle)
    row = _row(fields)
    assert _companions(row) == {"city_provenance": "enriched"}
    # ON: fleet_size is the labeller's own extension key (no admitted confidence,
    # so no companion); OFF: an unmarked undeclared value, dropped.
    assert _project(fields, supported=True).extensions == (("fleet_size",) if toggle else ())
    assert fields.get("fleet_size_confidence") is None


@pytest.mark.asyncio
async def test_path_converge_observed_companions_never_reach_the_row() -> None:
    """Converge, consumer-observed values: the request entity's companion names are dropped."""
    row = _row(
        await _field_set(
            _v2(capacity=_admitted(2.0)),
            toggle=True,
            request_entity={"city": "X", "fleet_size": 2, **FORGED},
        )
    )
    assert _companions(row) == {"city_provenance": "observed"}
    assert "fleet_size" not in row


def _unlabelled(fields: dict[str, Any], contract: Any) -> dict[str, Any]:
    from app.engines.handlers import _unlabelled_graph_fields

    router = MagicMock()
    router.graph_sync_contract.return_value = contract
    with patch("app.engines.packet_router.get_router", return_value=router):
        return _unlabelled_graph_fields(TENANT, fields, "Depot", MagicMock())


def test_path_enrich_raw_fields_carry_no_companion() -> None:
    """Enrich (no labeller): every provider companion is dropped, declared or not (F2).

    No row from this path carries provenance or confidence, so none can forge
    the extension mark or an ``X_confidence``.
    """
    raw = {"city": "Austin", "capacity": 2.0, "fleet_size": 12, **FORGED}
    fields = _unlabelled(raw, _contract())
    assert fields == {"city": "Austin", "capacity": 2.0, "fleet_size": 12}
    assert _project(fields, supported=True).extensions == ()


def test_path_enrich_with_no_contract_drops_every_companion_beside_its_value() -> None:
    """No contract: companions of present values go; an unrelated *_provenance stays."""
    raw = {**ENRICHED_ROW, **_ext("fleet_size", 12, 0.9), "orphan_provenance": "enriched"}
    assert _unlabelled(raw, None) == {
        "city": "Austin",
        "fleet_size": 12,
        "orphan_provenance": "enriched",
    }


def test_path_replayed_or_stored_field_set_needs_the_labellers_attestation() -> None:
    """Replay and recovery (audit #464, F3): the router reads only attested marks.

    A stored field set with a provider-written mark (enrich-origin, or written
    before lane L10-b) projects no extension key and leaves none pending; the
    same field set as the labeller attests it does. The attestation never
    reaches the wire.
    """
    forged = {**ENRICHED_ROW, "fleet_size": 12, "fleet_size_provenance": "enriched"}
    assert _project(forged, supported=True).extensions == ()
    assert "fleet_size" not in (_project(forged, supported=True).row or {})
    schema = frozenset(_contract().row_schema or {})
    assert pg_store.pending_extension_values([(forged, None)], schema, ROW_ID) == {}
    attested = {**forged, EXTENSION_ATTESTATION: ["fleet_size"]}
    projection = _project(attested, supported=True)
    assert projection.extensions == ("fleet_size",)
    assert EXTENSION_ATTESTATION not in (projection.row or {})
    assert EXTENSION_ATTESTATION not in projection.dropped


@pytest.mark.asyncio
async def test_path_input_cannot_supply_the_attestation() -> None:
    """An admitted or observed value named like the attestation is dropped before selection."""
    result = _v2(
        city=_admitted("Austin"),
        fleet_size=_admitted(12),
        fleet_size_provenance=_admitted("enriched"),
        **{EXTENSION_ATTESTATION: _admitted(["fleet_size"])},
    )
    fields = await _field_set(result, toggle=False, request_entity={EXTENSION_ATTESTATION: ["x"]})
    assert EXTENSION_ATTESTATION not in fields
    assert _project(fields, supported=True).extensions == ()

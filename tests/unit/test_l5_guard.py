"""Lane L5-GUARD: EIE writes no shared field until CEG's two-writer contract is live.

Red tests written by the auditor before the build (CTO AUDIT-8, GATE L5-GUARD;
M16 = BOTH, approved by the operator via the master 2026-12-01 21:19Z). Each
test that fails on ``main`` fails because the guard does not exist there yet;
tests that pass on ``main`` pin behaviour the lane must keep (their docstrings
say so).

Design (CTO brief, AUDIT-8 and its addenda):

* "Contract live" for a tenant: EIE received a sync answer carrying
  ``ack_schema: "l9.ceg.sync-ack/v1"`` that refused no row
  ``writer_node_unmapped``. It is learned per tenant from every answer and is
  not sticky: an answer without ``ack_schema`` (a legacy ack, a failure packet)
  or a malformed v1 block clears it at once (L9-UNKNOWN-001).
* Bootstrap: an unproven tenant's sync first sends one probe, batch ``[{}]``
  (no id; CEG writes nothing in either configuration). Flags-off CEG refuses it
  as ``SyncRowRejectedError`` (a failure packet): not live. Writer-scoped CEG
  refuses it at admission with a v1 ack (``line_provenance_absent`` or
  ``writer_node_unmapped``): live only without ``writer_node_unmapped``.
* Until live, the row carries the identity and the non-shared declared fields
  only. Shared fields (every provenance-declared field of the domain; on legacy
  PlasticOS ``processed_polymers`` and the governed Facility scalars) are
  omitted, never sent as null or ``[]``, and the intent is kept deferred with
  reason ``contract_unproven``.
* A failure packet whose ``error`` is exactly ``"TwoWriterContractNotLiveError"``
  (CEG lane l-unlive-contract-refusal) is not retried: the tenant is not live
  and its intents are deferred. Every other failure packet stays retryable.
  Only ``error`` is read, never ``message`` (GAR A5 carve-out).

Interface the tests fix (CTO-accepted pattern; a builder who needs a different
name raises a CTO-QUESTION, never edits this file):

* ``GraphSyncOutcomeKind.DEFERRED`` with reason ``"contract_unproven"``;
* ``SideEffectCoordinator`` settles a deferred outcome as ``"deferred"``;
* ``packet_router.shared_fields(domain_spec, node_label=...)`` returns the
  domain's shared (two-writer governed) property names, derived from the spec
  as the app loads it.
* ``SideEffectCoordinator.reprobe_deferred_tenants(settings, *, now)`` probes
  every unproven tenant that has deferred intents and whose probe backoff is
  due, and returns the tenants it probed. ``start_graph_recovery`` awaits it
  once at process start, before the first interval, and every
  ``recover_graph_intents`` pass awaits it (the graph-intent dispatch cycle).

Ordering (pack #472 at ``b84c687``, design 1): each tenant carries a demotion
epoch that every demotion increments; a request records the epoch when it is
sent; a demoting answer always applies; a promoting answer applies only when
its recorded epoch is still the tenant's current one.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L5-GUARD (auditor red tests, AUDIT-8)
"""

from __future__ import annotations

import asyncio
import copy
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
import yaml
from constellation_node_sdk.transport import create_transport_packet

from app.engines.domain_yaml_reader import DomainYamlReader
from app.engines.packet_router import (
    SYNC_ACK_SCHEMA_V1,
    GraphSyncOutcome,
    GraphSyncOutcomeKind,
    PacketRouter,
    resolve_graph_sync_contract,
)
from app.services import pg_store
from tests.unit.test_extension_capture_send import SPEC as DEPOT_SPEC

pytestmark = pytest.mark.unit

GATE = "https://gate-node:8080"
REPO = Path(__file__).resolve().parents[2]
TENANT = "synthco"
OTHER = "synthco-b"
ROW_ID = "d-1"
NOT_LIVE = "TwoWriterContractNotLiveError"
SETTLED = (
    GraphSyncOutcomeKind.ACKNOWLEDGED,
    GraphSyncOutcomeKind.RETRYABLE,
    GraphSyncOutcomeKind.REFUSED,
)

#: Depot fields: ``depot_id`` identity, ``capacity`` declared without
#: provenance (not shared), ``city`` full mode (shared, with its companions).
DEPOT_FIELDS: dict[str, Any] = {
    "capacity": 2.5,
    "city": "Austin",
    "city_provenance": "enriched",
    "city_confidence": 0.8,
}
SHARED_DEPOT = ("city", "city_provenance", "city_confidence")


# ── answers as Gate relays them ──────────────────────────────────────────────


def _packet(payload: dict[str, Any], tenant: str = TENANT) -> Any:
    return create_transport_packet(
        action="sync",
        payload=payload,
        tenant=tenant,
        source_node="gate",
        destination_node="enrichment-engine",
        reply_to="gate",
    )


def _failure(error: Any, message: str = "refused", tenant: str = TENANT) -> Any:
    """A worker ``failure`` packet, SDK 1.3.4 ``runtime/execution.py:278-308`` shape."""
    payload: dict[str, Any] = {"status": "failed", "message": message}
    if error is not _MISSING:
        payload["error"] = error
    return _packet({}, tenant).derive(
        packet_type="failure",
        source_node="graph-engine",
        destination_node="enrichment-engine",
        reply_to="graph-engine",
        payload=payload,
    )


_MISSING = object()


def _v1(*rows: dict[str, Any], entity_type: str = "depots", synced: int = 1) -> dict[str, Any]:
    return {
        "status": "success" if not rows else "all_rejected",
        "entity_type": entity_type,
        "synced_count": synced if not rows else 0,
        "stale_count": 0,
        "rejected_count": len(rows),
        "ack_schema": SYNC_ACK_SCHEMA_V1,
        "rows": list(rows),
        "rows_truncated": False,
        "lines": {},
    }


def _probe_row(reason: str) -> dict[str, Any]:
    return {"id": "", "outcome": "refused", "reason": reason}


def _legacy(entity_type: str = "depots") -> dict[str, Any]:
    return {"status": "success", "entity_type": entity_type, "synced_count": 1}


def PROBE_FLAGS_OFF(tenant: str = TENANT) -> Any:  # noqa: N802 — an answer, named as one
    return _failure(
        "SyncRowRejectedError",
        "row 0 facility_id: expected string (required id), got missing",
        tenant,
    )


def PROBE_LIVE(tenant: str = TENANT, entity_type: str = "depots") -> Any:  # noqa: N802
    return _packet(_v1(_probe_row("line_provenance_absent"), entity_type=entity_type), tenant)


def PROBE_UNMAPPED(tenant: str = TENANT) -> Any:  # noqa: N802
    return _packet(_v1(_probe_row("writer_node_unmapped")), tenant)


def ROW_V1(tenant: str = TENANT, entity_type: str = "depots") -> Any:  # noqa: N802
    return _packet(_v1(entity_type=entity_type), tenant)


def ROW_LEGACY(tenant: str = TENANT, entity_type: str = "depots") -> Any:  # noqa: N802
    return _packet(_legacy(entity_type), tenant)


def MALFORMED_V1(tenant: str = TENANT) -> Any:  # noqa: N802
    return _packet({"ack_schema": SYNC_ACK_SCHEMA_V1, "rows": "not-a-list"}, tenant)


# ── routers ──────────────────────────────────────────────────────────────────


def _depot_router(tmp_path: Path, *tenants: str) -> PacketRouter:
    root = tmp_path / "domains"
    for tenant in tenants or (TENANT,):
        (root / tenant).mkdir(parents=True, exist_ok=True)
        spec = copy.deepcopy(DEPOT_SPEC)
        spec["name"] = tenant
        (root / tenant / "spec.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    return PacketRouter(gate_url=GATE, domain_reader=DomainYamlReader(root))


def _plasticos_router() -> PacketRouter:
    return PacketRouter(gate_url=GATE, domain_reader=DomainYamlReader(REPO / "domains"))


def _plasticos_spec() -> dict[str, Any]:
    """The PlasticOS spec exactly as the app loads it (``DomainEnrichmentConfig.raw_spec``).

    ``packet_router`` reads ``config.raw_spec`` for the sync contract; this reads
    the same mapping.
    """
    return dict(DomainYamlReader(REPO / "domains").load("plasticos").raw_spec)


async def _sync(
    router: PacketRouter,
    answers: list[Any],
    *,
    tenant: str = TENANT,
    fields: dict[str, Any] | None = None,
    node_label: str = "Depot",
    entity_id: str = ROW_ID,
) -> tuple[list[list[dict[str, Any]]], list[GraphSyncOutcome], AsyncMock]:
    """One ``notify_graph_sync``: the batches Gate received, the outcomes, the stub."""
    outcomes: list[GraphSyncOutcome] = []
    execute = AsyncMock(side_effect=list(answers))
    with (
        patch.object(router._client, "execute", new=execute),
        patch.object(pg_store, "_engine", None),
    ):
        await router.notify_graph_sync(
            tenant_id=tenant,
            entity_id=entity_id,
            fields=dict(DEPOT_FIELDS if fields is None else fields),
            domain=tenant,
            node_label=node_label,
            on_outcome=outcomes.append,
        )
    batches = [list(call.kwargs["payload"]["batch"]) for call in execute.await_args_list]
    return batches, outcomes, execute


async def _make_live(router: PacketRouter, tenant: str = TENANT) -> None:
    """Bring ``tenant`` live: a v1 probe answer, then a v1 ack of its row.

    Asserts nothing itself (the probe tests do), so a test pinning behaviour
    that exists on ``main`` still reaches its own assertion there.
    """
    await _sync(router, [PROBE_LIVE(tenant), ROW_V1(tenant)], tenant=tenant)


def _assert_probe_first(batches: list[list[dict[str, Any]]]) -> None:
    assert batches, "nothing was sent"
    assert batches[0] == [{}], f"the first packet was not the probe [{{}}]: {batches[0]}"


def _assert_reduced(row: dict[str, Any], shared: tuple[str, ...] | frozenset[str]) -> None:
    for name in shared:
        assert name not in row, f"shared field {name!r} reached an unproven row: {row}"


def _assert_deferred(outcomes: list[GraphSyncOutcome]) -> None:
    assert outcomes, "no outcome was reported"
    last = outcomes[-1]
    assert last.reason == "contract_unproven", f"outcome {last}"
    assert last.kind not in SETTLED, f"a contract_unproven row is deferred, not {last.kind}"


# ── live / unproven transitions ──────────────────────────────────────────────


@pytest.mark.asyncio
async def test_a_tenant_is_unproven_until_it_answers(tmp_path: Path) -> None:
    """A fresh router probes first; on a not-live answer the row omits shared fields."""
    router = _depot_router(tmp_path)
    batches, outcomes, _ = await _sync(router, [PROBE_FLAGS_OFF(), ROW_LEGACY()])
    _assert_probe_first(batches)
    _assert_reduced(batches[-1][0], SHARED_DEPOT)
    _assert_deferred(outcomes)


@pytest.mark.asyncio
async def test_a_v1_ack_without_unmapped_refusal_makes_the_tenant_live(tmp_path: Path) -> None:
    router = _depot_router(tmp_path)
    batches, outcomes, _ = await _sync(router, [PROBE_LIVE(), ROW_V1()])
    _assert_probe_first(batches)
    row = batches[-1][0]
    assert row.get("city") == "Austin", "a live tenant's row carries its shared fields"
    assert outcomes[-1].kind is GraphSyncOutcomeKind.ACKNOWLEDGED


@pytest.mark.asyncio
async def test_an_ackless_response_clears_live_at_once(tmp_path: Path) -> None:
    router = _depot_router(tmp_path)
    await _make_live(router)
    await _sync(router, [ROW_LEGACY()])  # an answer without ack_schema
    batches, outcomes, _ = await _sync(router, [PROBE_FLAGS_OFF(), ROW_LEGACY()])
    _assert_probe_first(batches)
    _assert_reduced(batches[-1][0], SHARED_DEPOT)
    _assert_deferred(outcomes)


@pytest.mark.asyncio
async def test_a_writer_node_unmapped_refusal_clears_live(tmp_path: Path) -> None:
    router = _depot_router(tmp_path)
    await _make_live(router)
    unmapped = _packet(_v1({"id": ROW_ID, "outcome": "refused", "reason": "writer_node_unmapped"}))
    await _sync(router, [unmapped])
    batches, outcomes, _ = await _sync(router, [PROBE_FLAGS_OFF(), ROW_LEGACY()])
    _assert_probe_first(batches)
    _assert_reduced(batches[-1][0], SHARED_DEPOT)
    _assert_deferred(outcomes)


@pytest.mark.asyncio
async def test_live_is_per_tenant(tmp_path: Path) -> None:
    router = _depot_router(tmp_path, TENANT, OTHER)
    await _make_live(router, TENANT)
    batches, outcomes, _ = await _sync(
        router, [PROBE_FLAGS_OFF(OTHER), ROW_LEGACY(OTHER)], tenant=OTHER
    )
    _assert_probe_first(batches)
    _assert_reduced(batches[-1][0], SHARED_DEPOT)
    _assert_deferred(outcomes)


@pytest.mark.asyncio
async def test_a_malformed_v1_ack_never_makes_live_and_clears_it(tmp_path: Path) -> None:
    """Question 1, answered: an unknown answer is not live (L9-UNKNOWN-001)."""
    router = _depot_router(tmp_path)
    batches, outcomes, _ = await _sync(router, [MALFORMED_V1(), ROW_LEGACY()])
    _assert_probe_first(batches)
    _assert_reduced(batches[-1][0], SHARED_DEPOT)
    _assert_deferred(outcomes)

    live = _depot_router(tmp_path / "second")
    await _make_live(live)
    await _sync(live, [MALFORMED_V1()])
    batches, outcomes, _ = await _sync(live, [PROBE_FLAGS_OFF(), ROW_LEGACY()])
    _assert_probe_first(batches)
    _assert_reduced(batches[-1][0], SHARED_DEPOT)


@pytest.mark.asyncio
async def test_live_is_not_carried_across_restart(tmp_path: Path) -> None:
    await _make_live(_depot_router(tmp_path))
    restarted = _depot_router(tmp_path)
    batches, _, _ = await _sync(restarted, [PROBE_FLAGS_OFF(), ROW_LEGACY()])
    _assert_probe_first(batches)


# ── what an unproven row carries ─────────────────────────────────────────────


@pytest.mark.asyncio
async def test_unproven_row_omits_every_provenance_declared_field(tmp_path: Path) -> None:
    from app.engines.packet_router import shared_fields

    shared = shared_fields(DEPOT_SPEC, node_label="Depot")
    assert "city" in shared and "capacity" not in shared
    router = _depot_router(tmp_path)
    batches, _, _ = await _sync(router, [PROBE_FLAGS_OFF(), ROW_LEGACY()])
    row = batches[-1][0]
    for name in shared:
        for key in (name, f"{name}_provenance", f"{name}_confidence"):
            assert key not in row, f"{key!r} reached an unproven row"


@pytest.mark.asyncio
async def test_unproven_row_that_would_lose_a_shared_field_sends_only_the_probe(
    tmp_path: Path,
) -> None:
    """Question 2, re-answered by L5-GUARD-2 (X-CEG-ROWREFUSE option 1).

    A cut row is never sent: only the probe reaches Gate, and the whole intent
    is deferred (it keeps its full field set for the replay once live).
    """
    router = _depot_router(tmp_path)
    batches, outcomes, _ = await _sync(router, [PROBE_FLAGS_OFF(), ROW_LEGACY()])
    assert batches == [[{}]], f"something beyond the probe was sent: {batches}"
    _assert_deferred(outcomes)


def _facility_fields(polymers: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "name": "Acme Recycling",
        "min_density": 0.91,
        "max_density": 0.97,
        "capacity_tons_month": 1200.0,
        "tier": "A",
    }
    if polymers is not _MISSING:
        fields["processed_polymers"] = polymers
    return fields


async def _plasticos_unproven_row(polymers: Any) -> dict[str, Any]:
    router = _plasticos_router()
    batches, outcomes, _ = await _sync(
        router,
        [PROBE_FLAGS_OFF("plasticos"), ROW_LEGACY("plasticos", "facilities")],
        tenant="plasticos",
        fields=_facility_fields(polymers),
        node_label="Facility",
        entity_id="fac-1",
    )
    _assert_probe_first(batches)
    _assert_deferred(outcomes)
    # L5-GUARD-2: every PlasticOS Facility value is shared, so only the probe is
    # sent; without this the callers' "not in row" checks would read the probe.
    assert batches == [[{}]], f"something beyond the probe was sent: {batches}"
    return batches[-1][0]


@pytest.mark.asyncio
async def test_flags_off_row_never_carries_processed_polymers() -> None:
    row = await _plasticos_unproven_row([{"code": "HDPE", "line_id": "l-1"}])
    assert "processed_polymers" not in row
    assert "facility_id" not in row, "an identity-only row reached the wire (L5-GUARD-2)"


@pytest.mark.asyncio
async def test_flags_off_row_never_carries_governed_facility_scalars() -> None:
    """Question 3, answered: the governed set is derived from the spec the app loads.

    Never a literal list: ``shared_fields`` reads it from the domain spec. On
    ``main`` the accessor does not exist (part of the red).
    """
    from app.engines.packet_router import shared_fields

    governed = shared_fields(_plasticos_spec(), node_label="Facility")
    assert "processed_polymers" in governed
    assert governed - {"processed_polymers"}, "the governed Facility scalars resolve to none"
    row = await _plasticos_unproven_row([{"code": "HDPE"}])
    _assert_reduced(row, governed)


@pytest.mark.asyncio
@pytest.mark.parametrize("polymers", [[], None], ids=["empty-list", "null"])
async def test_an_omitted_shared_list_is_absent_never_empty_or_null(polymers: Any) -> None:
    row = await _plasticos_unproven_row(polymers)
    assert "processed_polymers" not in row, "an omitted list is absent, never [] or null"


@pytest.mark.asyncio
async def test_legacy_and_full_mode_rows_are_guarded_identically(tmp_path: Path) -> None:
    """Legacy (PlasticOS 0.6.2 on ``main``) and full-mode (Depot) rows: same rule.

    Each unproven row omits exactly its domain's ``shared_fields`` and is
    deferred with the same reason.
    """
    from app.engines.packet_router import shared_fields

    legacy = await _plasticos_unproven_row([{"code": "HDPE"}])
    _assert_reduced(legacy, shared_fields(_plasticos_spec(), node_label="Facility"))
    router = _depot_router(tmp_path)
    batches, outcomes, _ = await _sync(router, [PROBE_FLAGS_OFF(), ROW_LEGACY()])
    _assert_reduced(batches[-1][0], shared_fields(DEPOT_SPEC, node_label="Depot"))
    _assert_deferred(outcomes)


@pytest.mark.asyncio
async def test_live_row_is_unchanged_by_the_guard(tmp_path: Path) -> None:
    """Once live, the row is exactly the pre-lane projection. Passes on ``main``."""
    from app.engines.packet_router import project_graph_sync_row

    router = _depot_router(tmp_path)
    batches, _, _ = await _sync(router, [PROBE_LIVE(), ROW_V1()])
    contract = resolve_graph_sync_contract(DEPOT_SPEC, node_label="Depot")
    assert contract is not None
    expected = project_graph_sync_row(
        entity_id=ROW_ID, fields=dict(DEPOT_FIELDS), contract=contract
    )
    assert batches[-1][0] == expected.row


# ── the probe ────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_the_probe_is_one_row_with_no_identity(tmp_path: Path) -> None:
    """``[{}]``, never ``{facility_id}`` (that shape creates a stub node, CEG generator.py:421-426)."""
    router = _plasticos_router()
    batches, _, execute = await _sync(
        router,
        [PROBE_FLAGS_OFF("plasticos"), ROW_LEGACY("plasticos", "facilities")],
        tenant="plasticos",
        fields=_facility_fields(_MISSING),
        node_label="Facility",
        entity_id="fac-1",
    )
    assert batches[0] == [{}]
    assert execute.await_args_list[0].kwargs["payload"]["entity_type"] == "facilities"


@pytest.mark.asyncio
async def test_a_v1_ack_to_the_probe_makes_the_tenant_live(tmp_path: Path) -> None:
    router = _depot_router(tmp_path)
    first, _, _ = await _sync(router, [PROBE_LIVE(), ROW_V1()])
    _assert_probe_first(first)
    batches, _, _ = await _sync(router, [ROW_V1()])
    assert batches == [[batches[0][0]]] and batches[0][0].get("city") == "Austin", (
        "a live tenant sends its row directly, with its shared fields, and no probe"
    )


@pytest.mark.asyncio
async def test_a_writer_node_unmapped_refusal_of_the_probe_is_not_live(tmp_path: Path) -> None:
    router = _depot_router(tmp_path)
    batches, outcomes, _ = await _sync(router, [PROBE_UNMAPPED(), ROW_LEGACY()])
    _assert_probe_first(batches)
    _assert_reduced(batches[-1][0], SHARED_DEPOT)
    _assert_deferred(outcomes)


@pytest.mark.asyncio
async def test_a_sync_row_rejected_answer_to_the_probe_is_not_live(tmp_path: Path) -> None:
    router = _depot_router(tmp_path)
    batches, outcomes, _ = await _sync(router, [PROBE_FLAGS_OFF(), ROW_LEGACY()])
    _assert_probe_first(batches)
    _assert_deferred(outcomes)
    batches, _, _ = await _sync(router, [PROBE_FLAGS_OFF(), ROW_LEGACY()])
    _assert_probe_first(batches)  # still unproven: probes again


@pytest.mark.asyncio
async def test_writer_node_unmapped_on_the_first_real_rows_clears_live_and_defers(
    tmp_path: Path,
) -> None:
    """Live from a ``line_provenance_absent`` probe, then the real row is refused unmapped."""
    router = _depot_router(tmp_path)
    unmapped = _packet(_v1({"id": ROW_ID, "outcome": "refused", "reason": "writer_node_unmapped"}))
    batches, outcomes, _ = await _sync(router, [PROBE_LIVE(), unmapped])
    _assert_probe_first(batches)
    _assert_deferred(outcomes)
    batches, _, _ = await _sync(router, [PROBE_FLAGS_OFF(), ROW_LEGACY()])
    _assert_probe_first(batches)


# ── the failure-packet carve-out (GAR A5 exception) ──────────────────────────


@pytest.mark.asyncio
async def test_a_two_writer_contract_not_live_failure_is_not_retried(tmp_path: Path) -> None:
    router = _depot_router(tmp_path)
    await _make_live(router)
    _, outcomes, execute = await _sync(router, [_failure(NOT_LIVE)])
    assert execute.await_count == 1, "a failure packet is sent once, never retried in-route"
    _assert_deferred(outcomes)


@pytest.mark.asyncio
async def test_not_live_failure_defers_the_tenants_later_rows(tmp_path: Path) -> None:
    router = _depot_router(tmp_path)
    await _make_live(router)
    await _sync(router, [_failure(NOT_LIVE)])
    batches, outcomes, _ = await _sync(router, [PROBE_FLAGS_OFF(), ROW_LEGACY()])
    _assert_probe_first(batches)
    _assert_reduced(batches[-1][0], SHARED_DEPOT)
    _assert_deferred(outcomes)


@pytest.mark.asyncio
async def test_the_not_live_state_ends_only_on_a_v1_ack(tmp_path: Path) -> None:
    router = _depot_router(tmp_path)
    await _make_live(router)
    await _sync(router, [_failure(NOT_LIVE)])
    for answer in (ROW_LEGACY(), MALFORMED_V1()):
        batches, _, _ = await _sync(router, [answer, ROW_LEGACY()])
        _assert_probe_first(batches)
        _assert_reduced(batches[-1][0], SHARED_DEPOT)
    batches, _, _ = await _sync(router, [PROBE_LIVE(), ROW_V1()])
    assert batches[-1][0].get("city") == "Austin", "a v1 ack ends the not-live state"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        "SyncRowRejectedError",
        "RuntimeError",
        "",
        _MISSING,
        NOT_LIVE + "X",
        NOT_LIVE.lower(),
        " " + NOT_LIVE,
    ],
    ids=["other-class", "runtime", "empty", "missing", "suffix", "lowercase", "leading-space"],
)
async def test_every_other_failure_packet_stays_retryable(tmp_path: Path, error: Any) -> None:
    """Exact, case-sensitive match only; everything else is RETRYABLE as on ``main``."""
    router = _depot_router(tmp_path)
    await _make_live(router)
    _, outcomes, execute = await _sync(router, [_failure(error)])
    assert execute.await_count == 1
    assert outcomes[-1].kind is GraphSyncOutcomeKind.RETRYABLE, outcomes[-1]


@pytest.mark.asyncio
async def test_only_error_is_read_never_message(tmp_path: Path) -> None:
    router = _depot_router(tmp_path)
    await _make_live(router)
    lookalike = _failure("RuntimeError", message=f"{NOT_LIVE}: two-writer contract not live")
    _, outcomes, _ = await _sync(router, [lookalike])
    assert outcomes[-1].kind is GraphSyncOutcomeKind.RETRYABLE, (
        "a class name inside message must never match; only error is read"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    ["RuntimeError", "SyncRowRejectedError", NOT_LIVE],
    ids=["runtime", "rejected", "not-live"],
)
async def test_no_failure_packet_becomes_a_retry_storm(tmp_path: Path, error: str) -> None:
    """Master requirement: any SDK failure packet is bounded.

    Within one sync a failure packet is never re-sent (one request per answer);
    across attempts a retryable intent backs off on a non-decreasing schedule
    from 2 s to the 300 s cap and stops after the bounded attempt budget; the
    carve-out spends no attempt at all (it defers). The in-route and budget
    parts pass on ``main`` and are pinned; the carve-out part is red there.
    """
    router = _depot_router(tmp_path)
    await _make_live(router)
    for _ in range(3):
        _, outcomes, execute = await _sync(router, [_failure(error), ROW_LEGACY()])
        sent_rows = [c for c in execute.await_args_list if c.kwargs["payload"]["batch"] != [{}]]
        assert len(sent_rows) <= 1, "a failure packet was answered by re-sending the row"
    delays = [
        pg_store.graph_intent_backoff(n, base_seconds=2.0, cap_seconds=300.0)
        for n in range(1, pg_store.GRAPH_INTENT_DEFAULT_MAX_ATTEMPTS + 1)
    ]
    assert delays[0] >= 2.0 and delays == sorted(delays) and max(delays) <= 300.0
    assert pg_store.GRAPH_INTENT_DEFAULT_MAX_ATTEMPTS <= 8
    if error == NOT_LIVE:
        _assert_deferred(outcomes)


# ── the coordinator keeps a deferred intent deferred ─────────────────────────


def test_the_coordinator_settles_a_contract_unproven_outcome_as_deferred() -> None:
    """Not ``retry`` (no attempt spent, no backoff) and not ``terminal`` (never lost)."""
    from app.services.side_effect_coordinator import SideEffectCoordinator, SideEffectReport

    outcome = GraphSyncOutcome(kind=GraphSyncOutcomeKind.DEFERRED, reason="contract_unproven")
    report = SideEffectReport(key="op-1")
    coordinator = SideEffectCoordinator.__new__(SideEffectCoordinator)
    disposition, error = coordinator._classify_graph_outcome(
        "op-1", ROW_ID, None, outcome, False, report
    )
    assert disposition == "deferred"
    assert error == "contract_unproven"
    assert not report.graph_terminal and not report.graph_synced


# ── no production kill switch ────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_the_guard_has_no_kill_switch(tmp_path: Path) -> None:
    """No setting disables the guard: ``Settings`` has no field that could switch it off."""
    from app.core.config import Settings

    switches = [
        name
        for name in Settings.model_fields
        if any(word in name for word in ("guard", "contract_live", "two_writer", "unproven"))
    ]
    assert not switches, f"a setting can switch the guard: {switches}"
    router = _depot_router(tmp_path)
    batches, outcomes, _ = await _sync(router, [PROBE_FLAGS_OFF(), ROW_LEGACY()])
    _assert_probe_first(batches)
    _assert_deferred(outcomes)


# ── ordering: the send-time demotion epoch (pack #472, design 1) ─────────────


class _HeldGate:
    """A Gate stub whose answers the test releases one at a time, in any order."""

    def __init__(self) -> None:
        self.batches: list[list[dict[str, Any]]] = []
        self._answers: list[asyncio.Future[Any]] = []

    async def execute(self, *args: Any, **kwargs: Any) -> Any:
        self.batches.append(list(kwargs["payload"]["batch"]))
        answer: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._answers.append(answer)
        return await answer

    async def in_flight(self, count: int) -> None:
        for _ in range(200):  # event-loop turns, never a real sleep
            if len(self.batches) >= count:
                return
            await asyncio.sleep(0)
        raise AssertionError(f"{count} requests of one tenant were not in flight at once")

    def answer(self, index: int, packet: Any) -> None:
        self._answers[index].set_result(packet)


def _notify(router: PacketRouter, entity_id: str) -> Any:
    return router.notify_graph_sync(
        tenant_id=TENANT,
        entity_id=entity_id,
        fields=dict(DEPOT_FIELDS),
        domain=TENANT,
        node_label="Depot",
        on_outcome=lambda _outcome: None,
    )


async def _answer_out_of_order(router: PacketRouter, late: Any, early: Any) -> _HeldGate:
    """Send request A (``d-1``), then B (``d-2``); answer B with ``early``, then A with ``late``."""
    gate = _HeldGate()

    def notify(entity_id: str) -> Any:
        return _notify(router, entity_id)

    with (
        patch.object(router._client, "execute", new=gate.execute),
        patch.object(pg_store, "_engine", None),
    ):
        request_a = asyncio.create_task(notify("d-1"))
        await gate.in_flight(1)
        request_b = asyncio.create_task(notify("d-2"))
        await gate.in_flight(2)
        gate.answer(1, early)
        await request_b
        gate.answer(0, late)
        await request_a
    for batch in gate.batches:
        assert batch != [{}] and batch[0].get("city") == "Austin", (
            "both requests were sent while the tenant was live"
        )
    return gate


def _unmapped(entity_id: str) -> Any:
    return _packet(_v1({"id": entity_id, "outcome": "refused", "reason": "writer_node_unmapped"}))


@pytest.mark.asyncio
async def test_a_late_promoting_answer_sent_before_a_demotion_cannot_restore_live(
    tmp_path: Path,
) -> None:
    """A is sent, B is sent, B's answer demotes, then A's promoting answer arrives late."""
    router = _depot_router(tmp_path)
    await _make_live(router)
    await _answer_out_of_order(router, late=ROW_V1(), early=_unmapped("d-2"))
    batches, outcomes, _ = await _sync(router, [PROBE_FLAGS_OFF(), ROW_LEGACY()])
    _assert_probe_first(batches)
    _assert_reduced(batches[-1][0], SHARED_DEPOT)
    _assert_deferred(outcomes)


@pytest.mark.asyncio
async def test_a_late_demoting_answer_always_applies(tmp_path: Path) -> None:
    """A is sent, B is sent, B's answer promotes, then A's demoting answer arrives late."""
    router = _depot_router(tmp_path)
    await _make_live(router)
    await _answer_out_of_order(router, late=_unmapped("d-1"), early=ROW_V1())
    batches, outcomes, _ = await _sync(router, [PROBE_FLAGS_OFF(), ROW_LEGACY()])
    _assert_probe_first(batches)
    _assert_reduced(batches[-1][0], SHARED_DEPOT)
    _assert_deferred(outcomes)


# ── re-probe trigger (pack #472, design 3): when the cycle probes ────────────


def _coordinator_reprobe() -> Any:
    from app.services.side_effect_coordinator import SideEffectCoordinator

    assert hasattr(SideEffectCoordinator, "reprobe_deferred_tenants"), (
        "the coordinator has no re-probe step for unproven tenants with deferred intents"
    )
    return SideEffectCoordinator


@pytest.mark.asyncio
async def test_deferred_tenants_are_reprobed_once_at_process_start() -> None:
    coordinator_class = _coordinator_reprobe()
    coordinator = coordinator_class(intents=SimpleNamespace(configured=lambda: True))
    reprobe = AsyncMock(return_value=[])
    with patch.object(coordinator_class, "reprobe_deferred_tenants", new=reprobe):
        assert coordinator.start_graph_recovery(
            SimpleNamespace(gate_url=GATE), interval_seconds=3600
        )
        for _ in range(50):  # event-loop turns; the first interval never elapses
            if reprobe.await_count:
                break
            await asyncio.sleep(0)
        await coordinator.stop_graph_recovery()
    assert reprobe.await_count == 1, "probed once at start, without waiting for an interval"


@pytest.mark.asyncio
async def test_every_dispatch_cycle_runs_the_reprobe_step() -> None:
    coordinator_class = _coordinator_reprobe()
    intents = SimpleNamespace(configured=lambda: True, claim_due=AsyncMock(return_value=[]))
    coordinator = coordinator_class(intents=intents)
    reprobe = AsyncMock(return_value=[])
    settings = SimpleNamespace(gate_url=GATE)
    with patch.object(coordinator_class, "reprobe_deferred_tenants", new=reprobe):
        await coordinator.recover_graph_intents(settings)
        await coordinator.recover_graph_intents(settings)
    assert reprobe.await_count == 2, "each recovery pass is a re-probe opportunity"


@pytest.mark.asyncio
async def test_a_demoting_answer_from_an_older_epoch_still_applies(tmp_path: Path) -> None:
    """A is held; B demotes; a new probe promotes in the new epoch; then A's demotion lands.

    Only promotions are epoch-checked. A demoting answer sent in an older epoch
    still demotes the tenant, even after it was promoted again.
    """
    router = _depot_router(tmp_path)
    await _make_live(router)
    gate = _HeldGate()
    with (
        patch.object(router._client, "execute", new=gate.execute),
        patch.object(pg_store, "_engine", None),
    ):
        request_a = asyncio.create_task(_notify(router, "d-1"))
        await gate.in_flight(1)
        request_b = asyncio.create_task(_notify(router, "d-2"))
        await gate.in_flight(2)
        gate.answer(1, _unmapped("d-2"))  # demotion: a new epoch
        await request_b
        request_c = asyncio.create_task(_notify(router, "d-3"))
        await gate.in_flight(3)
        assert gate.batches[2] == [{}], "after a demotion the next sync probes first"
        gate.answer(2, PROBE_LIVE())  # promoted in the new epoch
        await gate.in_flight(4)
        assert gate.batches[3][0].get("city") == "Austin", "live again in the new epoch"
        gate.answer(3, ROW_V1())
        await request_c
        gate.answer(0, _unmapped("d-1"))  # the old epoch's demotion arrives last
        await request_a
    batches, outcomes, _ = await _sync(router, [PROBE_FLAGS_OFF(), ROW_LEGACY()])
    _assert_probe_first(batches)
    _assert_reduced(batches[-1][0], SHARED_DEPOT)
    _assert_deferred(outcomes)

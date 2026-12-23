"""Lane L5-GUARD contract: no shared field reaches a CEG whose two-writer contract is not live.

Contract: ``docs/contracts/data/graph_sync_intents.md`` *Two-writer guard*.
The builder's contract tests, beside the auditor's red tests
(``tests/unit/test_l5_guard.py``, ``test_l5_guard_carve_out_contract.py``,
``tests/integration/test_l5_guard_deferral_pg.py``). They pin what those do
not: the shared-field set derived from the shipped PlasticOS spec, the exact
cut ``project_graph_sync_row`` makes, the liveness reading of each answer
shape, the outcome-to-state mapping, and the recovery pass that bounds,
probes and releases deferred intents.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L5-GUARD (M16, addendum A1.1)
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import Settings
from app.engines.domain_yaml_reader import DomainYamlReader
from app.engines.packet_router import (
    GRAPH_SYNC_CONTRACT_UNPROVEN,
    SYNC_ACK_SCHEMA_V1,
    TWO_WRITER_CONTRACT_NOT_LIVE,
    GraphSyncOutcomeKind,
    NodeOperationFailedError,
    graph_sync_failure_kind,
    probe_answer_proves_contract,
    project_graph_sync_row,
    resolve_graph_sync_contract,
    shared_fields,
    sync_answer_proves_contract,
)
from app.services import pg_store
from app.services.side_effect_coordinator import (
    SideEffectCoordinator,
)
from tests.unit.test_extension_capture_send import SPEC as DEPOT_SPEC
from tests.unit.test_l5_guard import (
    ROW_LEGACY,
    SHARED_DEPOT,
    TENANT,
    _assert_deferred,
    _assert_probe_first,
    _assert_reduced,
    _depot_router,
    _make_live,
    _packet,
    _sync,
)

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[3]


def _plasticos_raw_spec() -> dict[str, Any]:
    return DomainYamlReader(REPO / "domains").load("plasticos").raw_spec


def _v1(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "status": "all_rejected" if rows else "success",
        "entity_type": "depots",
        "synced_count": 0 if rows else 1,
        "ack_schema": SYNC_ACK_SCHEMA_V1,
        "rows": rows,
        "rows_truncated": False,
        "lines": {},
    }


def _row(row_id: str, reason: str) -> dict[str, Any]:
    return {
        "id": row_id,
        "outcome": "refused",
        "reason": reason,
        "stored_version": None,
        "incoming_version": None,
    }


# ── shared fields come from the spec the app loads ───────────────────────────


def test_plasticos_shared_fields_are_every_provenance_declared_facility_value_field() -> None:
    """PlasticOS 0.6.3 is full mode: every provenance-declared Facility value field is shared."""
    from app.engines import sync_field_set

    spec = _plasticos_raw_spec()
    contract = resolve_graph_sync_contract(spec, node_label="Facility")
    assert contract is not None and contract.row_schema is not None
    shared = shared_fields(spec, node_label="Facility")
    row_schema = contract.row_schema
    meta = {contract.id_property, sync_field_set.SYNC_VERSION, sync_field_set.LINE_PROVENANCE}
    meta |= sync_field_set.provenance_properties(row_schema)
    declared = {n for n in row_schema if n not in meta and sync_field_set.full_mode(n, row_schema)}
    assert shared == frozenset(declared)
    assert "processed_polymers" in shared
    assert {"name", "min_density", "capacity_tons_month", "tier"} <= shared
    assert "facility_id" not in shared


def test_a_full_mode_endpoint_shares_only_its_provenance_declared_fields() -> None:
    assert shared_fields(DEPOT_SPEC, node_label="Depot") == frozenset({"city"})


def test_no_endpoint_shares_nothing() -> None:
    assert shared_fields({"name": "x"}, node_label="Depot") == frozenset()


# ── the cut ──────────────────────────────────────────────────────────────────


def test_the_cut_removes_each_shared_field_with_its_companions_and_line_provenance() -> None:
    contract = resolve_graph_sync_contract(DEPOT_SPEC, node_label="Depot")
    assert contract is not None
    fields = {
        "capacity": 2.5,
        "city": "Austin",
        "city_provenance": "enriched",
        "city_confidence": 0.8,
        "line_provenance": "enriched",
    }
    full = project_graph_sync_row(entity_id="d-1", fields=dict(fields), contract=contract)
    cut = project_graph_sync_row(
        entity_id="d-1", fields=dict(fields), contract=contract, withhold_shared=True
    )
    assert full.row is not None and full.row["city"] == "Austin"
    assert cut.row == {"depot_id": "d-1", "capacity": 2.5}
    assert set(cut.withheld) == {
        "city",
        "city_provenance",
        "city_confidence",
        "line_provenance",
    }
    assert full.withheld == ()


@pytest.mark.parametrize("polymers", [[{"code": "HDPE"}], [], None])
def test_an_unproven_plasticos_row_is_its_identity_only(polymers: Any) -> None:
    spec = _plasticos_raw_spec()
    contract = resolve_graph_sync_contract(spec, node_label="Facility")
    assert contract is not None
    # The endpoint declares ``refnamespace``: a Facility id is its graph ref.
    facility_id = f"{contract.ref_namespace}:1"
    projection = project_graph_sync_row(
        entity_id=facility_id,
        fields={"name": "Acme", "tier": "A", "processed_polymers": polymers},
        contract=contract,
        withhold_shared=True,
    )
    assert projection.row == {"facility_id": facility_id}


# ── what each answer says about liveness ─────────────────────────────────────


@pytest.mark.parametrize(
    ("answer", "live"),
    [
        (_v1([]), True),
        (_v1([_row("d-1", "line_provenance_absent")]), True),
        (_v1([_row("d-1", "writer_node_unmapped")]), False),
        ({"status": "success", "entity_type": "depots", "synced_count": 1}, False),
        ({"ack_schema": SYNC_ACK_SCHEMA_V1, "rows": "not-a-list"}, False),
        ({**_v1([]), "unexpected": 1}, False),
        (None, False),
    ],
    ids=["v1", "v1-refused", "unmapped", "legacy", "malformed", "a3-member", "none"],
)
def test_a_sync_answer_proves_the_contract_only_as_a_clean_v1_block(
    answer: Any, live: bool
) -> None:
    assert sync_answer_proves_contract(answer) is live


@pytest.mark.parametrize(
    ("answer", "live"),
    [
        (_v1([{"id": "", "outcome": "refused", "reason": "line_provenance_absent"}]), True),
        (_v1([{"id": "", "outcome": "refused", "reason": "writer_node_unmapped"}]), False),
        (_v1([{"id": "", "outcome": "refused", "reason": ""}]), False),
        (_v1([{"id": "", "outcome": "created", "reason": "x"}]), False),
        (_v1([{"outcome": "refused", "reason": "line_provenance_absent"}]), False),
        ({**_v1([]), "ack_schema": "l9.ceg.sync-ack/v2"}, False),
        ({"status": "success", "entity_type": "depots", "synced_count": 1}, False),
        (_v1([{"id": "", "outcome": "stale", "reason": "stale_sync_version"}]), True),
        (_v1([{"id": "", "outcome": "stale", "reason": "line_provenance_absent"}]), False),
    ],
    ids=[
        "refused",
        "unmapped",
        "empty-reason",
        "bad-outcome",
        "no-id",
        "other-schema",
        "legacy",
        "stale",
        "stale-wrong-reason",
    ],
)
def test_a_probe_answer_proves_the_contract_only_without_an_unmapped_writer(
    answer: Any, live: bool
) -> None:
    assert probe_answer_proves_contract(answer) is live


# ── outcome and state names ──────────────────────────────────────────────────


def test_the_deferred_outcome_settles_as_the_deferred_state() -> None:
    assert GraphSyncOutcomeKind.DEFERRED.value == pg_store.GRAPH_INTENT_DEFERRED == "deferred"
    assert pg_store.GRAPH_INTENT_DEFERRED not in pg_store.GRAPH_INTENT_TERMINAL_STATES
    assert GRAPH_SYNC_CONTRACT_UNPROVEN == "contract_unproven"


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (TWO_WRITER_CONTRACT_NOT_LIVE, GraphSyncOutcomeKind.DEFERRED),
        (None, GraphSyncOutcomeKind.RETRYABLE),
        ([TWO_WRITER_CONTRACT_NOT_LIVE], GraphSyncOutcomeKind.RETRYABLE),
        (TWO_WRITER_CONTRACT_NOT_LIVE + " ", GraphSyncOutcomeKind.RETRYABLE),
    ],
    ids=["exact", "absent", "non-string", "trailing-space"],
)
def test_the_carve_out_matches_the_error_value_exactly(
    error: Any, kind: GraphSyncOutcomeKind
) -> None:
    exc = NodeOperationFailedError(f"failure packet: {TWO_WRITER_CONTRACT_NOT_LIVE}", error=error)
    assert graph_sync_failure_kind(exc) is kind


def test_the_deferral_bounds_are_values_with_positive_defaults() -> None:
    settings = Settings()
    assert settings.l9_graph_sync_deferred_max_count > 0
    assert settings.l9_graph_sync_deferred_max_age_days > 0


# ── the recovery pass bounds, re-probes on a backoff and releases ────────────


class _Intents:
    def __init__(self, subjects: list[tuple[str, str | None]]) -> None:
        self.subjects = subjects
        self.calls: list[tuple[str, str]] = []

    def configured(self) -> bool:
        return True

    async def deferred_subjects(self) -> list[tuple[str, str | None]]:
        return list(self.subjects)

    async def bound_deferred(self, tenant_id: str, *, max_count: int, max_age: timedelta) -> int:
        self.calls.append(("bound", tenant_id))
        return 0

    async def release_deferred(self, tenant_id: str) -> int:
        self.calls.append(("release", tenant_id))
        return 0

    async def claim_due(self, **_: Any) -> list[Any]:
        return []


class _Router:
    def __init__(self, live: set[str], answers: dict[str, bool]) -> None:
        self.live = set(live)
        self.answers = answers
        self.probes: list[str] = []
        self.demotions = 0

    def contract_live(self, tenant_id: str) -> bool:
        return tenant_id in self.live

    def gate_admits(self, tenant_id: str) -> bool:
        return False

    def contract_demotions(self, tenant_id: str) -> int:
        return self.demotions

    async def probe_graph_sync_contract(self, tenant_id: str, *, node_label: str | None) -> bool:
        self.probes.append(tenant_id)
        if self.answers.get(tenant_id):
            self.live.add(tenant_id)
        return tenant_id in self.live


SETTINGS = SimpleNamespace(
    l9_graph_sync_deferred_max_count=5, l9_graph_sync_deferred_max_age_days=1
)
T0 = datetime(2026, 12, 1, tzinfo=UTC)


def _reprobe(coordinator: SideEffectCoordinator, router: _Router, at: datetime) -> list[str]:
    with patch("app.engines.packet_router.get_router", return_value=router):
        return asyncio.run(coordinator.reprobe_deferred_tenants(SETTINGS, now=at))


def test_the_recovery_pass_bounds_then_releases_only_live_tenants() -> None:
    intents = _Intents([("live", "Depot"), ("goes-live", "Depot"), ("stays-off", "Depot")])
    router = _Router({"live"}, {"goes-live": True})
    with patch("app.engines.packet_router.get_router", return_value=router):
        asyncio.run(SideEffectCoordinator(intents=intents).recover_graph_intents(SETTINGS))
    assert router.probes == ["goes-live", "stays-off"], "a live tenant is not probed"
    # Every tenant is bounded first; a live tenant is bounded again right
    # before its release, so nothing past the bound is ever released.
    assert intents.calls == [
        ("bound", "live"),
        ("bound", "goes-live"),
        ("bound", "stays-off"),
        ("bound", "live"),
        ("release", "live"),
        ("bound", "goes-live"),
        ("release", "goes-live"),
    ]


def test_an_unproven_tenant_is_reprobed_on_the_retry_backoff() -> None:
    intents = _Intents([("off", "Depot")])
    router = _Router(set(), {})
    coordinator = SideEffectCoordinator(intents=intents)
    assert _reprobe(coordinator, router, T0) == ["off"]
    assert _reprobe(coordinator, router, T0 + timedelta(seconds=1)) == []
    assert _reprobe(coordinator, router, T0 + timedelta(seconds=2)) == ["off"]
    assert _reprobe(coordinator, router, T0 + timedelta(seconds=5)) == []
    assert _reprobe(coordinator, router, T0 + timedelta(seconds=6)) == ["off"]
    router.demotions += 1  # a demotion restarts the schedule
    assert _reprobe(coordinator, router, T0 + timedelta(seconds=7)) == ["off"]
    assert _reprobe(coordinator, router, T0 + timedelta(seconds=9)) == ["off"]
    assert [c for c in intents.calls if c[0] == "release"] == []


def test_a_tenant_with_nothing_deferred_is_not_probed() -> None:
    router = _Router(set(), {})
    assert _reprobe(SideEffectCoordinator(intents=_Intents([])), router, T0) == []
    assert router.probes == []


def test_each_replayed_intent_is_logged_with_its_seq_and_sync_version() -> None:
    record = SimpleNamespace(
        effect_key="op-1",
        tenant_id="synthco",
        entity_id="d-1",
        seq=42,
        last_error="contract_unproven",
        fields={},
        domain="synthco",
        node_label="Depot",
        contract_digest="c" * 64,
        enrichment_result_id=None,
    )
    batches = [[record], []]

    async def claim_due(**_: Any) -> list[Any]:
        return batches.pop(0)

    intents = SimpleNamespace(configured=lambda: True, claim_due=claim_due)
    coordinator = SideEffectCoordinator(intents=intents)
    with (
        patch.object(SideEffectCoordinator, "_graph_leg", new=AsyncMock()),
        patch("app.services.side_effect_coordinator.logger") as log,
    ):
        asyncio.run(coordinator._dispatch_due(SETTINGS, limit=5, held=frozenset()))
    replayed = [c for c in log.info.call_args_list if c.args[0] == "graph_intent_deferred_replayed"]
    assert len(replayed) == 1
    assert {
        k: replayed[0].kwargs[k] for k in ("tenant_id", "entity_id", "seq", "sync_version")
    } == {
        "tenant_id": "synthco",
        "entity_id": "d-1",
        "seq": 42,
        "sync_version": 42,
    }


# ── malformed, unexpected-type and partial acks never raise and are never live ─


def _v1_base() -> dict[str, Any]:
    return {
        "status": "success",
        "entity_type": "depots",
        "synced_count": 1,
        "ack_schema": SYNC_ACK_SCHEMA_V1,
        "rows": [],
        "rows_truncated": False,
        "lines": {},
    }


def _with(**changes: Any) -> dict[str, Any]:
    answer = _v1_base()
    for key, value in changes.items():
        if value is _DROP:
            answer.pop(key)
        else:
            answer[key] = value
    return answer


_DROP = object()
_ENTRY = {"id": "", "outcome": "refused", "reason": "line_provenance_absent"}
MALFORMED_ACKS: dict[str, dict[str, Any]] = {
    "rows-missing": _with(rows=_DROP),
    "rows-null": _with(rows=None),
    "rows-map": _with(rows={"0": _ENTRY}),
    "rows-string": _with(rows="refused"),
    "row-not-a-map": _with(rows=["refused"]),
    "row-null": _with(rows=[None]),
    "row-id-int": _with(rows=[{**_ENTRY, "id": 7}]),
    "row-id-missing": _with(rows=[{"outcome": "refused", "reason": "x"}]),
    "row-reason-list": _with(rows=[{**_ENTRY, "reason": ["writer_node_unmapped"]}]),
    "row-reason-map": _with(rows=[{**_ENTRY, "reason": {"r": 1}}]),
    "row-reason-empty": _with(rows=[{**_ENTRY, "reason": ""}]),
    "row-outcome-map": _with(rows=[{**_ENTRY, "outcome": {"refused": True}}]),
    "row-outcome-list": _with(rows=[{**_ENTRY, "outcome": ["stale"]}]),
    "row-outcome-null": _with(rows=[{**_ENTRY, "outcome": None}]),
    "row-outcome-unknown": _with(rows=[{**_ENTRY, "outcome": "created"}]),
    "row-stale-wrong-reason": _with(rows=[{**_ENTRY, "outcome": "stale", "reason": "x"}]),
    "too-many-rows": _with(rows=[dict(_ENTRY) for _ in range(101)]),
    "truncated-missing": _with(rows_truncated=_DROP),
    "truncated-string": _with(rows_truncated="false"),
    "truncated-int": _with(rows_truncated=0),
    "lines-missing": _with(lines=_DROP),
    "lines-list": _with(lines=[]),
    "lines-null": _with(lines=None),
    "schema-list": _with(ack_schema=[SYNC_ACK_SCHEMA_V1]),
    "schema-map": _with(ack_schema={"v": 1}),
    "schema-other": _with(ack_schema="l9.ceg.sync-ack/v9"),
    "schema-null": _with(ack_schema=None),
    "extra-member": _with(unexpected={"a": [1]}),
    "status-list": _with(status=["success"], rows=[{**_ENTRY, "outcome": []}]),
    "synced-count-map": _with(synced_count={"n": 1}, lines=[]),
    "entity-type-list": _with(entity_type=["depots"], rows=None),
    "extensions-list": _with(ack_extensions=["v1.1"], extensions=[1], rows="x"),
    "only-schema": {"ack_schema": SYNC_ACK_SCHEMA_V1},
    "empty": {},
}


@pytest.mark.parametrize("shape", sorted(MALFORMED_ACKS))
def test_a_malformed_ack_is_never_live_and_never_raises(shape: str) -> None:
    answer = MALFORMED_ACKS[shape]
    assert probe_answer_proves_contract(answer) is False
    assert sync_answer_proves_contract(answer) is False


@pytest.mark.asyncio
@pytest.mark.parametrize("shape", sorted(MALFORMED_ACKS))
async def test_a_malformed_probe_answer_keeps_the_tenant_unproven(
    tmp_path: Path, shape: str
) -> None:
    router = _depot_router(tmp_path)
    batches, outcomes, _ = await _sync(router, [_packet(MALFORMED_ACKS[shape]), ROW_LEGACY()])
    _assert_probe_first(batches)
    _assert_reduced(batches[-1][0], SHARED_DEPOT)
    _assert_deferred(outcomes)
    assert not router.contract_live(TENANT)


@pytest.mark.asyncio
@pytest.mark.parametrize("shape", sorted(MALFORMED_ACKS))
async def test_a_malformed_row_answer_demotes_a_live_tenant_without_raising(
    tmp_path: Path, shape: str
) -> None:
    router = _depot_router(tmp_path)
    await _make_live(router)
    assert router.contract_live(TENANT)
    _, outcomes, _ = await _sync(router, [_packet(MALFORMED_ACKS[shape])])
    assert outcomes, "an outcome is reported"
    assert outcomes[-1].kind is not GraphSyncOutcomeKind.ACKNOWLEDGED
    assert not router.contract_live(TENANT), "a malformed answer demotes the tenant"


def test_due_probes_run_concurrently_up_to_the_bound() -> None:
    """A slow tenant does not hold the others: probes overlap, never past the bound."""
    from app.services.side_effect_coordinator import REPROBE_CONCURRENCY, REPROBE_PER_CYCLE

    tenants = [f"t{n}" for n in range(REPROBE_PER_CYCLE + 4)]
    intents = _Intents([(t, "Depot") for t in tenants])
    running = {"now": 0, "peak": 0}

    class _Slow(_Router):
        async def probe_graph_sync_contract(
            self, tenant_id: str, *, node_label: str | None
        ) -> bool:
            running["now"] += 1
            running["peak"] = max(running["peak"], running["now"])
            await asyncio.sleep(0.01)
            running["now"] -= 1
            return False

    router = _Slow(set(), {})
    coordinator = SideEffectCoordinator(intents=intents)
    first = _reprobe(coordinator, router, T0)
    assert len(first) == REPROBE_PER_CYCLE, "one wave per cycle"
    assert 1 < running["peak"] <= REPROBE_CONCURRENCY
    second = _reprobe(coordinator, router, T0)
    assert sorted(first + second) == sorted(tenants), "the rest are probed next cycle"


def test_due_intents_are_dispatched_before_any_probe_of_the_cycle() -> None:
    """A slow re-probe never delays an intent that is already due."""
    order: list[str] = []
    record = SimpleNamespace(
        effect_key="op-healthy",
        tenant_id="healthy",
        entity_id="d-1",
        seq=1,
        last_error=None,
        fields={},
        domain="healthy",
        node_label="Depot",
        contract_digest="c" * 64,
        enrichment_result_id=None,
    )
    queue = [record]

    class _Due(_Intents):
        async def claim_due(self, **_: Any) -> list[Any]:
            return [queue.pop(0)] if queue else []

    class _SlowProbe(_Router):
        async def probe_graph_sync_contract(
            self, tenant_id: str, *, node_label: str | None
        ) -> bool:
            order.append(f"probe:{tenant_id}")
            await asyncio.sleep(0.01)
            return False

    async def leg(*_: Any, **kwargs: Any) -> None:
        order.append(f"send:{kwargs['key']}")

    intents = _Due([("unproven", "Depot")])
    with (
        patch("app.engines.packet_router.get_router", return_value=_SlowProbe(set(), {})),
        patch.object(SideEffectCoordinator, "_graph_leg", new=leg),
    ):
        sent = asyncio.run(SideEffectCoordinator(intents=intents).recover_graph_intents(SETTINGS))
    assert sent == 1
    assert order == ["send:op-healthy", "probe:unproven"]


def test_a_replay_spends_the_recovery_budget_and_is_counted() -> None:
    records = [
        SimpleNamespace(
            effect_key=f"op-{n}",
            tenant_id="live",
            entity_id=f"d-{n}",
            seq=n,
            last_error="contract_unproven",
            fields={},
            domain="live",
            node_label="Depot",
            contract_digest="c" * 64,
            enrichment_result_id=None,
        )
        for n in range(5)
    ]

    class _Releasing(_Intents):
        released = False

        async def release_deferred(self, tenant_id: str) -> int:
            self.calls.append(("release", tenant_id))
            self.released = True
            return len(records)

        async def claim_due(self, **_: Any) -> list[Any]:
            # Deferred until released: only the replay can claim them, so the
            # count below is the replay's, not the ordinary due pass's.
            return [records.pop(0)] if self.released and records else []

    intents = _Releasing([("live", "Depot")])
    router = _Router({"live"}, {})
    coordinator = SideEffectCoordinator(intents=intents)
    with (
        patch("app.engines.packet_router.get_router", return_value=router),
        patch.object(SideEffectCoordinator, "_graph_leg", new=AsyncMock()),
    ):
        attempted = asyncio.run(coordinator.recover_graph_intents(SETTINGS, limit=3))
    assert intents.released and ("release", "live") in intents.calls
    assert coordinator._replay_dispatched == 3, "the replay spent the whole budget"
    assert attempted == 3, "the replay is part of the pass and never exceeds its limit"
    assert len(records) == 2, "the rest waits for the next pass"


def test_the_backoff_never_overflows() -> None:
    from app.services import pg_store as store

    assert store.graph_intent_backoff(2_000, base_seconds=2.0, cap_seconds=300.0) == 300.0
    assert store.graph_intent_backoff(1, base_seconds=2.0, cap_seconds=300.0) == 2.0


def test_the_age_bound_refuses_a_non_finite_value() -> None:
    from pydantic import ValidationError

    from app.core.config import Settings

    with pytest.raises(ValidationError):
        Settings(l9_graph_sync_deferred_max_age_days=float("inf"))


# ── lane L5-GUARD-2 (X-CEG-ROWREFUSE option 1): the whole intent is deferred ──

GRAPH_SYNC_INTENTS_DOC = (
    Path(__file__).resolve().parents[3] / "docs" / "contracts" / "data" / "graph_sync_intents.md"
)


def test_the_contract_states_the_whole_intent_deferral() -> None:
    doc = " ".join(GRAPH_SYNC_INTENTS_DOC.read_text(encoding="utf-8").split())
    assert "**Whole-intent deferral (lane L5-GUARD-2, X-CEG-ROWREFUSE option 1).**" in doc
    assert "No identity-only row is ever built for the wire." in doc
    assert "no new EIE value reaches the graph for a guarded tenant from any intent" in doc
    assert "such an intent sends nothing, its non-shared values included" in doc


def test_a_row_carrying_a_shared_value_is_the_deferral_trigger() -> None:
    """Decided from the fields and the spec's shared set, before any cut row is built."""
    from app.engines.packet_router import _shared_values_withheld

    spec = _plasticos_raw_spec()
    contract = resolve_graph_sync_contract(spec, node_label="Facility")
    assert contract is not None
    assert set(_shared_values_withheld({"name": "Acme", "tier": "A"}, contract)) == {
        "name",
        "tier",
    }
    depot = resolve_graph_sync_contract(DEPOT_SPEC, node_label="Depot")
    assert depot is not None
    assert _shared_values_withheld({"capacity": 2.5}, depot) == (), "no shared field: sent"
    stamp_only = {"capacity": 2.5, "line_provenance": "enriched"}
    assert _shared_values_withheld(stamp_only, depot) == (), "line_provenance is not shared"
    shared = {"capacity": 2.5, "city": "Austin", "city_provenance": "enriched"}
    assert set(_shared_values_withheld(shared, depot)) == {"city", "city_provenance"}

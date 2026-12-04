"""Lane N17 store logic without a database: what `pg_store` decides for a retraction.

The PostgreSQL behaviour (one transaction, the uniqueness that makes a replay a
no-op, ordering of the withdrawal after its source) is proven in
tests/integration/test_n17_retraction_pg.py. This module pins the decisions made
in Python, so they are checked on every PR, where no database runs:

- which recorded state a retraction ends in;
- which fields a per-field resolution withdraws;
- when a converge reconciles recorded retractions;
- the flag-off claim columns;
- the settled history.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings
from app.engines import retraction_wire as wire
from app.services import pg_store
from app.services.pg_store import GraphIntentSpec, GraphRetractionIntake, GraphReturnIntake

pytestmark = pytest.mark.unit

T0 = datetime(2026, 12, 4, 2, 0, tzinfo=UTC)
TENANT = "synthco"
K = "emission-k1"
K2 = "emission-k2"
SENT = {"line_provenance": "enriched", "region": "north", "region_provenance": "enriched"}
NEEDS_K = {"region": {"findings": [K], "provider_evidence": False}}


class _Result:
    def __init__(self, value: Any = None, rows: list[Any] | None = None) -> None:
        self._value = value
        self._rows = rows or []

    def scalar_one(self) -> Any:
        return self._value

    def scalar_one_or_none(self) -> Any:
        return self._value

    def all(self) -> list[Any]:
        return self._rows


class _Session:
    def __init__(self, answers: list[_Result] | None = None) -> None:
        self.answers = list(answers or [])
        self.statements: list[Any] = []

    async def execute(self, statement: Any, *args: Any) -> _Result:
        self.statements.append(statement)
        return self.answers.pop(0) if self.answers else _Result()


def _dml(statement: Any, kind: str, table: str) -> bool:
    """Whether ``statement`` is an INSERT or UPDATE of ``table``."""
    target = getattr(statement, "table", None)
    return statement.__visit_name__ == kind and getattr(target, "name", None) == table


def _sql(statement: Any) -> str:
    return str(statement.compile(dialect=postgresql.dialect()))


@pytest.fixture
def flag_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "l9_graph_retraction_enabled", True)


@pytest.fixture
def flag_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "l9_graph_retraction_enabled", False)


def _retraction(**over: Any) -> GraphRetractionIntake:
    values: dict[str, Any] = {
        "tenant_id": TENANT,
        "entity_id": "d-1",
        "field_name": "a",
        "rule": "r1",
        "retracts_key": K,
        "producer_key": "p-2",
        "origin_packet_id": "pkt-2",
    }
    values.update(over)
    return GraphRetractionIntake(**values)


def _row(seq: int, fields: dict[str, Any], lineage: Any = None, **over: Any) -> Any:
    values: dict[str, Any] = {
        "seq": seq,
        "origin": "converge",
        "endpoint": "depots",
        "node_label": "Depot",
        "domain": TENANT,
        "contract_digest": "c" * 64,
        "cartridge_revision": None,
        "state": "acknowledged",
        "fields": fields,
        "field_lineage": lineage,
    }
    values.update(over)
    return SimpleNamespace(**values)


def _inserted_intents(session: _Session) -> list[dict[str, Any]]:
    """The `graph_sync_intents` rows a session inserted, as compiled parameters."""
    found = []
    for statement in session.statements:
        if _dml(statement, "insert", "graph_sync_intents"):
            found.append(dict(statement.compile(dialect=postgresql.dialect()).params))
    return found


# ── withdrawable_fields / _withdraws ─────────────────────────────────────────


@pytest.mark.parametrize(
    ("lineage", "expected"),
    [
        (NEEDS_K, ["region"]),
        ({"region": {"findings": [K2], "provider_evidence": False}}, []),
        ({"region": {"findings": [K], "provider_evidence": True}}, []),
        ({"region": {"findings": K, "provider_evidence": False}}, []),
        ({"region": "malformed"}, []),
        (None, []),
        ([], []),
    ],
)
def test_withdrawable_fields(lineage: Any, expected: list[str]) -> None:
    assert pg_store.withdrawable_fields(lineage, K) == expected


# ── per-field resolution (_withdraw_findings) ────────────────────────────────


async def _withdraw(rows: list[Any], keys: frozenset[str] = frozenset({K})) -> _Session:
    session = _Session([_Result(rows=rows)] + [_Result(value=uuid.uuid4()) for _ in range(4)])
    queued = await pg_store._withdraw_findings(session, TENANT, "d-1", keys, "retraction:x")  # type: ignore[arg-type]
    assert queued == len(_inserted_intents(session))
    return session


@pytest.mark.asyncio
async def test_the_fields_own_latest_write_decides_it() -> None:
    session = await _withdraw(
        [
            _row(2, {"line_provenance": "enriched", "capacity": 3.0}, {}),
            _row(1, dict(SENT), NEEDS_K),
        ]
    )
    (intent,) = _inserted_intents(session)
    assert intent["origin"] == "retraction"
    assert intent["fields"] == {wire.WITHDRAWN_FIELDS: ["region"], "line_provenance": "enriched"}
    assert intent["effect_key"] == "retraction:x:depots"


@pytest.mark.asyncio
async def test_a_later_write_without_the_finding_keeps_the_field() -> None:
    session = await _withdraw([_row(2, dict(SENT), {}), _row(1, dict(SENT), NEEDS_K)])
    assert _inserted_intents(session) == []


@pytest.mark.asyncio
async def test_a_later_withdrawal_already_decided_the_field() -> None:
    withdrawal = {wire.WITHDRAWN_FIELDS: ["region"], "line_provenance": "enriched"}
    session = await _withdraw(
        [_row(2, withdrawal, None, origin="retraction"), _row(1, dict(SENT), NEEDS_K)]
    )
    assert _inserted_intents(session) == []


@pytest.mark.asyncio
async def test_a_write_that_never_reached_the_graph_decides_nothing() -> None:
    session = await _withdraw(
        [_row(2, dict(SENT), {}, state="failed_terminal"), _row(1, dict(SENT), NEEDS_K)]
    )
    assert len(_inserted_intents(session)) == 1


@pytest.mark.parametrize(
    "fields",
    [
        {**SENT, "line_provenance": "observed"},
        {"line_provenance": "enriched", "region": "north"},
    ],
)
@pytest.mark.asyncio
async def test_only_a_governed_enriched_write_is_withdrawn(fields: dict[str, Any]) -> None:
    session = await _withdraw([_row(1, fields, NEEDS_K)])
    assert _inserted_intents(session) == []


@pytest.mark.asyncio
async def test_each_endpoint_gets_its_own_withdrawal() -> None:
    session = await _withdraw(
        [_row(2, dict(SENT), NEEDS_K, endpoint="yards"), _row(1, dict(SENT), NEEDS_K)]
    )
    assert sorted(i["effect_key"] for i in _inserted_intents(session)) == [
        "retraction:x:depots",
        "retraction:x:yards",
    ]


# ── recording a retraction (_apply_graph_retractions) ────────────────────────


@pytest.mark.asyncio
async def test_a_replayed_delivery_changes_nothing() -> None:
    session = _Session([_Result(value=None)])
    assert await pg_store._apply_graph_retractions(session, [_retraction()], at=T0) == 0  # type: ignore[arg-type]
    assert len(session.statements) == 1


@pytest.mark.asyncio
async def test_one_delivery_naming_a_key_twice_is_recorded_once() -> None:
    session = _Session([_Result(value=uuid.uuid4())])
    await pg_store._apply_graph_retractions(session, [_retraction(), _retraction()], at=T0)  # type: ignore[arg-type]
    inserts = [s for s in session.statements if s.__visit_name__ == "insert"]
    assert len(inserts) == 1


def _final_state(session: _Session) -> dict[str, Any]:
    update = [s for s in session.statements if _dml(s, "update", "graph_retractions")][-1]
    return dict(update.compile(dialect=postgresql.dialect()).params)


@pytest.mark.asyncio
async def test_an_unknown_key_is_recorded_no_match() -> None:
    session = _Session(
        [
            _Result(value=uuid.uuid4()),  # recorded
            _Result(value=None),  # nothing consumed
            _Result(rows=[]),  # nothing rejected
        ]
    )
    assert await pg_store._apply_graph_retractions(session, [_retraction()], at=T0) == 1  # type: ignore[arg-type]
    params = _final_state(session)
    assert params["state"] == pg_store.GRAPH_RETRACTION_NO_MATCH
    assert params["targets_rejected"] == 0 and params["withdrawals"] == 0


@pytest.mark.asyncio
async def test_a_pending_target_is_rejected_and_nothing_withdrawn() -> None:
    session = _Session(
        [_Result(value=uuid.uuid4()), _Result(value=None), _Result(rows=[(uuid.uuid4(),)])]
    )
    await pg_store._apply_graph_retractions(session, [_retraction()], at=T0)  # type: ignore[arg-type]
    reject = next(s for s in session.statements if _dml(s, "update", "graph_return_targets"))
    assert "retracted" in reject.compile(dialect=postgresql.dialect()).params.values()
    assert _final_state(session)["state"] == pg_store.GRAPH_RETRACTION_RECORDED


@pytest.mark.asyncio
async def test_a_consumed_finding_queues_its_withdrawal() -> None:
    session = _Session(
        [
            _Result(value=uuid.uuid4()),
            _Result(value=uuid.uuid4()),  # a consumed target holds the key
            _Result(rows=[(uuid.uuid4(),)]),
            _Result(rows=[_row(1, dict(SENT), NEEDS_K)]),
            _Result(value=uuid.uuid4()),  # the withdrawal intent
        ]
    )
    await pg_store._apply_graph_retractions(session, [_retraction()], at=T0)  # type: ignore[arg-type]
    params = _final_state(session)
    assert params["state"] == pg_store.GRAPH_RETRACTION_WITHDRAWAL_QUEUED
    assert params["withdrawals"] == 1


# ── reconciling an in-flight converge (_reconcile_recorded_retractions) ──────


def _spec(lineage: Any) -> GraphIntentSpec:
    return GraphIntentSpec(
        tenant_id=TENANT,
        effect_key="op-1",
        entity_id="d-1",
        fields=dict(SENT),
        endpoint="depots",
        contract_digest="c" * 64,
        origin="converge",
        field_lineage=lineage,
    )


@pytest.mark.asyncio
async def test_a_lineage_naming_no_finding_reads_nothing() -> None:
    session = _Session()
    await pg_store._reconcile_recorded_retractions(session, _spec({"region": "x"}))  # type: ignore[arg-type]
    assert session.statements == []


@pytest.mark.asyncio
async def test_no_recorded_retraction_withdraws_nothing() -> None:
    session = _Session([_Result(rows=[])])
    await pg_store._reconcile_recorded_retractions(session, _spec(NEEDS_K))  # type: ignore[arg-type]
    assert len(session.statements) == 1


@pytest.mark.asyncio
async def test_a_recorded_retraction_is_reconciled_at_commit() -> None:
    retraction_id = uuid.uuid4()
    session = _Session(
        [
            _Result(rows=[(retraction_id, K)]),
            _Result(rows=[_row(1, dict(SENT), NEEDS_K)]),
            _Result(value=uuid.uuid4()),
        ]
    )
    await pg_store._reconcile_recorded_retractions(session, _spec(NEEDS_K))  # type: ignore[arg-type]
    (intent,) = _inserted_intents(session)
    assert intent["effect_key"].startswith("retraction:reconcile:")
    assert _final_state(session)["state"] == pg_store.GRAPH_RETRACTION_WITHDRAWAL_QUEUED


@pytest.mark.asyncio
async def test_an_intent_with_lineage_reconciles_when_inserted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[GraphIntentSpec] = []

    async def reconcile(session: Any, spec: GraphIntentSpec) -> None:
        seen.append(spec)

    monkeypatch.setattr(pg_store, "_reconcile_recorded_retractions", reconcile)
    session = _Session([_Result(value=uuid.uuid4()), _Result(value=uuid.uuid4())])
    await pg_store._insert_graph_intent(session, _spec(NEEDS_K), None)  # type: ignore[arg-type]
    await pg_store._insert_graph_intent(session, _spec(None), None)  # type: ignore[arg-type]
    assert [s.field_lineage for s in seen] == [NEEDS_K]
    first, second = _inserted_intents(session)
    assert first["field_lineage"] == NEEDS_K
    assert "field_lineage" not in second


# ── intake: retractions ride the packet's transaction ────────────────────────


@asynccontextmanager
async def _one(session: _Session) -> AsyncIterator[_Session]:
    yield session


def _intake(**over: Any) -> GraphReturnIntake:
    values: dict[str, Any] = {
        "tenant_id": TENANT,
        "entity_id": "d-1",
        "field_name": "a",
        "rule": "r1",
        "value": 1.0,
        "confidence": 0.9,
        "producer_key": "p-1",
        "origin_packet_id": "pkt-1",
    }
    values.update(over)
    return GraphReturnIntake(**values)


@pytest.mark.asyncio
async def test_a_packet_of_retractions_only_is_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    session = _Session()
    monkeypatch.setattr(pg_store, "get_session", lambda: _one(session))
    applied: list[Any] = []

    async def apply(s: Any, retractions: list[Any], *, at: datetime) -> int:
        applied.extend(retractions)
        return len(retractions)

    monkeypatch.setattr(pg_store, "_apply_graph_retractions", apply)
    result = await pg_store.retain_graph_return_targets(
        [], capacity=10, ttl_seconds=60, retractions=[_retraction()], now=T0
    )
    assert result.retractions == 1 and applied == [_retraction()]


def test_retractions_of_two_tenants_are_not_one_packet() -> None:
    with pytest.raises(ValueError, match="one tenant"):
        pg_store._retraction_tenant([_retraction(), _retraction(tenant_id="other")])


@pytest.mark.asyncio
async def test_a_finding_key_is_written_only_when_an_output_carries_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def run(intakes: list[GraphReturnIntake]) -> dict[str, Any]:
        session = _Session([_Result(), _Result(rows=[]), _Result(rows=[]), _Result(value=0)])
        monkeypatch.setattr(pg_store, "get_session", lambda: _one(session))
        await pg_store.retain_graph_return_targets(intakes, capacity=10, ttl_seconds=60, now=T0)
        insert = next(s for s in session.statements if s.__visit_name__ == "insert")
        return dict(insert.compile(dialect=postgresql.dialect()).params)

    assert not any(k.startswith("finding_key") for k in await run([_intake()]))
    params = await run([_intake(finding_key=K)])
    assert K in params.values()


# ── flag-off reads ───────────────────────────────────────────────────────────


def test_a_claim_names_the_finding_key_only_with_the_flag_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "l9_graph_retraction_enabled", False)
    assert "finding_key" not in {c.name for c in pg_store._target_columns()}
    monkeypatch.setattr(get_settings(), "l9_graph_retraction_enabled", True)
    assert "finding_key" in {c.name for c in pg_store._target_columns()}


def test_no_intent_record_names_the_lineage() -> None:
    assert "field_lineage" not in {c.name for c in pg_store._INTENT_RECORD_COLUMNS}


def test_a_retraction_record_keeps_the_finding_key() -> None:
    row = SimpleNamespace(
        id=uuid.uuid4(),
        seq=1,
        tenant_id=TENANT,
        entity_id="d-1",
        field_name="a",
        rule="r1",
        value={"value": 1},
        confidence=0.9,
        producer_key="p",
        origin_packet_id="pkt",
        state="retained",
        attempts=0,
        max_attempts=5,
        lease_owner=None,
        lease_expires_at=None,
        expires_at=T0,
        created_at=T0,
        finding_key=K,
    )
    assert pg_store._return_record(row).finding_key == K


@pytest.mark.asyncio
async def test_the_operator_view_counts_retractions_by_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _Session([_Result(rows=[("no_match", 2), ("withdrawal_queued", 1)])])
    monkeypatch.setattr(pg_store, "get_session", lambda: _one(session))
    assert await pg_store.graph_retraction_status_counts(TENANT) == {
        "no_match": 2,
        "withdrawal_queued": 1,
    }
    assert "graph_retractions" in _sql(session.statements[0])


# ── settled history ──────────────────────────────────────────────────────────


def test_a_pending_withdrawal_already_unsettles_its_fields(flag_on: None) -> None:
    sent = ("acknowledged", 1, dict(SENT))
    pending = ("pending", 0, {wire.WITHDRAWN_FIELDS: ["region"], "line_provenance": "enriched"})
    assert "region" not in pg_store.settled_graph_fields([sent, pending])


def test_flag_off_history_reads_every_key_as_before(flag_off: None) -> None:
    named = ("acknowledged", 1, {wire.WITHDRAWN_FIELDS: ["region"], **SENT})
    settled = pg_store.settled_graph_fields([named])
    assert "region" in settled and wire.WITHDRAWN_FIELDS in settled

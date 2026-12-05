"""Lane N21 (contract v1 acceptance): relationship-evidence withdrawal through observed-association ingest.

docs/contracts/observed-association-ingest.md §7. Reuses the W3 handler's
synthetic tenants, router and Gate spy
(tests/unit/test_observed_association_ingest_handler.py); the relationship
evidence ledger is an in-memory fake, and the PostgreSQL ledger's statements
are checked without a database at the end. No CRM, Gate, CEG or database is
contacted.
"""

from __future__ import annotations

import copy
from collections.abc import Iterator, MutableMapping
from dataclasses import replace
from typing import Any
from unittest.mock import patch

import pytest
from constellation_node_sdk.gate import GateConnectionError
from constellation_node_sdk.transport import create_transport_packet
from sqlalchemy.dialects import postgresql

from app.engines import observed_association_ingest as ingest_module
from app.engines import relationship_withdrawal_wire as relwire
from app.engines.packet_router import (
    PacketRouter,
    RelationshipAssertion,
    relationship_assertion_defects,
    relationship_row_outcome,
)
from app.services import relationship_evidence_ledger as ledger_module
from app.services.relationship_evidence_ledger import (
    STATE_CARRIED,
    STATE_WITHDRAWN,
    CarriedEvidence,
    PgRelationshipEvidenceLedger,
)
from tests.unit.test_observed_association_ingest_handler import (
    TENANT,
    VOCABULARIES,
    call,
    env,  # noqa: F401  (fixture)
    golden_request,
    router,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit

WITHDRAWAL_ON = {"L9_RELATIONSHIP_WITHDRAWAL_ENABLED": "true"}
ENTITY_TYPE = VOCABULARIES[TENANT][3]
RELATION = VOCABULARIES[TENANT][1]


LedgerKey = tuple[str, str, str]  # (tenant_id, relation_type, evidence_ref): contract v1 D-4


class _RowsByRef(MutableMapping[tuple[str, str], CarriedEvidence]):
    """``(tenant_id, evidence_ref)`` view of the keyed rows, for single-type tenants.

    A lookup must name exactly one stored relationship type; a write keys by the
    evidence's own ``relation_type``.
    """

    def __init__(self, keyed: dict[LedgerKey, CarriedEvidence]) -> None:
        self._keyed = keyed

    def _key(self, pair: tuple[str, str]) -> LedgerKey:
        found = [key for key in self._keyed if (key[0], key[2]) == pair]
        if len(found) != 1:
            raise KeyError(pair)
        return found[0]

    def __getitem__(self, pair: tuple[str, str]) -> CarriedEvidence:
        return self._keyed[self._key(pair)]

    def __setitem__(self, pair: tuple[str, str], evidence: CarriedEvidence) -> None:
        self._keyed[(pair[0], evidence.relation_type, pair[1])] = evidence

    def __delitem__(self, pair: tuple[str, str]) -> None:
        del self._keyed[self._key(pair)]

    def __iter__(self) -> Iterator[tuple[str, str]]:
        return iter([(key[0], key[2]) for key in self._keyed])

    def __len__(self) -> int:
        return len(self._keyed)


class FakeLedger:
    """In-memory RelationshipEvidenceLedger keyed like CEG, with switchable failures."""

    def __init__(self) -> None:
        self.keyed: dict[LedgerKey, CarriedEvidence] = {}
        self.rows = _RowsByRef(self.keyed)
        self.answers: list[tuple[str, str, int, str]] = []
        self.reads = 0
        self.fail_get = self.fail_record = self.fail_answer = False

    async def get(
        self, tenant_id: str, relation_type: str, evidence_ref: str
    ) -> CarriedEvidence | None:
        self.reads += 1
        if self.fail_get:
            raise RuntimeError("store down")
        return self.keyed.get((tenant_id, relation_type, evidence_ref))

    async def record_carried(self, evidence: CarriedEvidence) -> None:
        if self.fail_record:
            raise RuntimeError("store down")
        key = (evidence.tenant_id, evidence.relation_type, evidence.evidence_ref)
        prior = self.keyed.get(key)
        if prior is not None:
            versions = [
                v for v in (prior.evidence_version, evidence.evidence_version) if v is not None
            ]
            evidence = replace(prior, evidence_version=max(versions, default=None))
        self.keyed[key] = replace(evidence, state=STATE_CARRIED)

    async def record_withdrawal_answer(
        self,
        tenant_id: str,
        relation_type: str,
        evidence_ref: str,
        evidence_version: int,
        status: str,
    ) -> None:
        if self.fail_answer:
            raise RuntimeError("store down")
        self.answers.append((tenant_id, evidence_ref, evidence_version, status))
        key = (tenant_id, relation_type, evidence_ref)
        if status == relwire.ACK_WITHDRAWN and key in self.keyed:
            self.keyed[key] = replace(
                self.keyed[key], state=STATE_WITHDRAWN, evidence_version=evidence_version
            )


class _NoLedger:
    def __getattr__(self, name: str) -> Any:
        # AttributeError, as the data model expects: any use still fails the test.
        raise AttributeError(f"the ledger must not be used with the flag off ({name})")


def _assert_request(version: int | None = None) -> dict[str, Any]:
    request = golden_request()
    if version is not None:
        request[relwire.EVIDENCE_VERSION] = version
    return request


def _withdraw_request(version: Any = 4, reason: Any = "partner_merged") -> dict[str, Any]:
    request = golden_request()
    request[relwire.OP] = relwire.OP_WITHDRAW
    request[relwire.EVIDENCE_VERSION] = version
    request[relwire.REASON] = reason
    return request


def row_entry(evidence_ref: str, outcome: str, op: str = relwire.OP_WITHDRAW) -> dict[str, Any]:
    """One CEG M2-L9 ``relationship_rows`` entry for batch index 0."""
    return {
        relwire.ACK_INDEX: 0,
        relwire.ACK_EVIDENCE_REF: evidence_ref,
        relwire.ACK_OP: op,
        relwire.ACK_OUTCOME: outcome,
        relwire.ACK_STORED_VERSION: 3,
        relwire.ACK_INCOMING_VERSION: 4,
    }


def withdrawal_ack(
    evidence_ref: str, outcome: str, *, op: str = relwire.OP_WITHDRAW, **overrides: Any
) -> Any:
    payload: dict[str, Any] = {
        "status": "success",
        "entity_type": ENTITY_TYPE,
        "synced_count": 1,
        "created_count": 0,
        "replayed_count": 0,
        relwire.ACK_SCHEMA_KEY: relwire.ACK_SCHEMA,
        relwire.ACK_ROWS: [row_entry(evidence_ref, outcome, op)],
    }
    payload.update(overrides)
    return create_transport_packet(
        action="sync",
        payload=payload,
        tenant=TENANT,
        source_node="gate",
        destination_node="enrichment-engine",
        reply_to="gate",
    )


async def run(
    gate_router: PacketRouter,
    base_env: dict[str, str],
    payload: Any,
    ledger: Any,
    *,
    withdrawal: bool = True,
    **kwargs: Any,
) -> tuple[dict[str, Any], Any]:
    merged = {**base_env, **(WITHDRAWAL_ON if withdrawal else {})}
    with patch.object(ingest_module, "_ledger", lambda: ledger):
        return await call(gate_router, merged, payload, **kwargs)


def _sent_row(spy: Any) -> dict[str, Any]:
    payload = spy.execute.await_args.kwargs.get("payload") or spy.execute.await_args.args[1]
    (row,) = payload["batch"]
    return dict(row)


def _idempotency_key(spy: Any) -> str:
    return str(spy.execute.await_args.kwargs["idempotency_key"])


async def _carried(
    gate_router: PacketRouter,
    base_env: dict[str, str],
    ledger: FakeLedger,
    version: int | None = 3,
) -> str:
    result, _ = await run(gate_router, base_env, _assert_request(version), ledger)
    assert result["status"] == "SYNCED", result
    return str(result["evidence_ref"])


# ── Flag off: byte-identical to W3 ───────────────────────────────────────────


@pytest.mark.parametrize(
    "extra",
    [
        {relwire.OP: relwire.OP_WITHDRAW},
        {relwire.OP: relwire.OP_ASSERT},
        {relwire.EVIDENCE_VERSION: 3},
        {relwire.REASON: "partner_merged"},
    ],
)
async def test_flag_off_refuses_every_withdrawal_key_as_unknown(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
    extra: dict[str, Any],
) -> None:
    result, spy = await run(
        router, env, {**golden_request(), **extra}, _NoLedger(), withdrawal=False
    )
    (key,) = extra
    assert (result["outcome"], result["status"]) == ("refused", "INVALID_INPUT")
    assert f"request.{key}: unknown key" in result["detail"]
    assert spy.sends == 0


async def test_flag_off_sends_no_op_version_or_relationship_type(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    off, off_spy = await run(router, env, golden_request(), _NoLedger(), withdrawal=False)
    on, on_spy = await run(router, env, golden_request(), FakeLedger())
    assert off == on
    off_row, on_row = _sent_row(off_spy), _sent_row(on_spy)
    assert not {relwire.OP, relwire.EVIDENCE_VERSION, relwire.RELATIONSHIP_TYPE} & set(off_row)
    assert on_row == {**off_row, relwire.OP: relwire.OP_ASSERT}


async def test_flag_off_ignores_relationship_rows_in_the_ack(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    gate = withdrawal_ack("anything", relwire.ACK_STALE, op=relwire.OP_ASSERT, created_count=1)
    result, _ = await run(router, env, golden_request(), _NoLedger(), withdrawal=False, gate=gate)
    assert (result["outcome"], result["status"]) == ("synced", "SYNCED")


# ── Assert with the flag on ──────────────────────────────────────────────────


async def test_assert_carries_the_version_unchanged_and_records_the_evidence(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    plain, plain_spy = await run(router, env, golden_request(), FakeLedger())
    result, spy = await run(router, env, _assert_request(7), ledger)
    assert (result["outcome"], result["status"]) == ("synced", "SYNCED")
    assert result["evidence_ref"] == plain["evidence_ref"]  # the version is not hashed in
    row = _sent_row(spy)
    assert row[relwire.EVIDENCE_VERSION] == 7
    assert {k: v for k, v in row.items() if k != relwire.EVIDENCE_VERSION} == _sent_row(plain_spy)
    assert row[relwire.OP] == relwire.OP_ASSERT and relwire.RELATIONSHIP_TYPE not in row
    assert _idempotency_key(spy) != _idempotency_key(plain_spy)
    (carried,) = ledger.rows.values()
    assert (carried.provider, carried.source_node, carried.evidence_version) == ("odoo", "odoo", 7)
    assert (carried.relation_type, carried.entity_type, carried.state) == (
        RELATION,
        ENTITY_TYPE,
        STATE_CARRIED,
    )


async def test_assert_without_a_version_records_none(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    await _carried(router, env, ledger, version=None)
    (carried,) = ledger.rows.values()
    assert carried.evidence_version is None


async def test_a_ledger_write_failure_after_an_ack_is_retryable(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    ledger.fail_record = True
    result, spy = await run(router, env, _assert_request(3), ledger)
    assert (result["outcome"], result["status"]) == ("retryable", "NOT_ACKNOWLEDGED")
    assert spy.sends == 1


# ── Withdraw: the row and the success ────────────────────────────────────────


async def test_withdraw_sends_the_v1_row_and_records_withdrawn(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    ref = await _carried(router, env, ledger, version=3)
    result, spy = await run(
        router, env, _withdraw_request(4), ledger, gate=withdrawal_ack(ref, relwire.ACK_WITHDRAWN)
    )
    assert (result["outcome"], result["status"]) == ("synced", "WITHDRAWN")
    assert (result["evidence_ref"], result["created"], result["replayed"]) == (ref, False, False)
    row = _sent_row(spy)
    assert list(row) == list(relwire.WITHDRAW_ROW_KEYS)
    assert row == {
        relwire.RELATIONSHIP_TYPE: RELATION,
        "evidence_ref": ref,
        "from_id": "res.partner:101",
        "to_id": "res.partner:202",
        relwire.EVIDENCE_VERSION: 4,
        relwire.OP: relwire.OP_WITHDRAW,
        relwire.REASON: "partner_merged",
    }
    assert _idempotency_key(spy).startswith(f"eie:relwithdraw:{TENANT}:{ref}:")
    assert ledger.answers == [(TENANT, ref, 4, relwire.ACK_WITHDRAWN)]
    assert ledger.rows[(TENANT, ref)].state == STATE_WITHDRAWN


async def test_a_retried_withdrawal_reuses_its_idempotency_key(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    ref = await _carried(router, env, ledger, version=3)
    gate = withdrawal_ack(ref, relwire.ACK_NOT_OWNER)
    _, first = await run(router, env, _withdraw_request(5), ledger, gate=gate)
    _, second = await run(router, env, _withdraw_request(5), ledger, gate=gate)
    assert _idempotency_key(first) == _idempotency_key(second)


# ── Withdraw: refused locally, nothing sent ──────────────────────────────────


async def test_unknown_evidence_is_refused_locally(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    result, spy = await run(router, env, _withdraw_request(4), FakeLedger())
    assert (result["outcome"], result["status"]) == ("refused", "WITHDRAWAL_EVIDENCE_NOT_FOUND")
    assert spy.sends == 0


@pytest.mark.parametrize("field", ["provider", "source_node"])
async def test_evidence_carried_for_another_provider_or_source_is_refused_locally(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
    field: str,
) -> None:
    ledger = FakeLedger()
    ref = await _carried(router, env, ledger)
    prior = ledger.rows[(TENANT, ref)]
    ledger.rows[(TENANT, ref)] = (
        replace(prior, provider="elsewhere")
        if field == "provider"
        else replace(prior, source_node="elsewhere")
    )
    result, spy = await run(router, env, _withdraw_request(4), ledger)
    assert (result["outcome"], result["status"]) == ("refused", "WITHDRAWAL_NOT_OWNER")
    assert spy.sends == 0


@pytest.mark.parametrize(
    ("recorded", "incoming", "status"),
    [
        (None, 4, "EVIDENCE_VERSION_NOT_RECORDED"),
        (4, 4, "WITHDRAWAL_NOT_NEWER"),
        (5, 4, "STALE_EVIDENCE_VERSION"),
    ],
)
async def test_a_version_not_strictly_greater_is_refused_locally(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
    recorded: int | None,
    incoming: int,
    status: str,
) -> None:
    ledger = FakeLedger()
    await _carried(router, env, ledger, version=recorded)
    result, spy = await run(router, env, _withdraw_request(incoming), ledger)
    assert (result["outcome"], result["status"]) == ("refused", status)
    assert spy.sends == 0


async def test_an_unreadable_ledger_sends_nothing_and_is_retryable(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    ledger.fail_get = True
    result, spy = await run(router, env, _withdraw_request(4), ledger)
    assert (result["outcome"], result["status"]) == ("retryable", "LEDGER_UNAVAILABLE")
    assert spy.sends == 0


async def test_a_withdrawal_from_an_unbound_caller_never_reads_the_ledger(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    result, spy = await run(router, env, _withdraw_request(4), ledger, attested="hubspot")
    assert (result["outcome"], result["status"]) == ("refused", "PROVIDER_NOT_BOUND")
    assert (spy.sends, ledger.reads) == (0, 0)


# ── Withdraw: CEG's answer ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("ack_status", "status"),
    [
        (relwire.ACK_NOT_NEWER, "WITHDRAWAL_NOT_NEWER"),
        (relwire.ACK_STALE, "STALE_EVIDENCE_VERSION"),
        (relwire.ACK_NOT_FOUND, "WITHDRAWAL_EVIDENCE_NOT_FOUND"),
        (relwire.ACK_NOT_OWNER, "WITHDRAWAL_NOT_OWNER"),
        (relwire.ACK_ROW_INVALID, "WITHDRAWAL_ROW_INVALID"),
    ],
)
async def test_every_ceg_refusal_is_recorded_and_never_synced(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
    ack_status: str,
    status: str,
) -> None:
    ledger = FakeLedger()
    ref = await _carried(router, env, ledger, version=3)
    result, spy = await run(
        router, env, _withdraw_request(4), ledger, gate=withdrawal_ack(ref, ack_status)
    )
    assert (result["outcome"], result["status"]) == ("refused", status)
    assert spy.sends == 1
    assert ledger.answers == [(TENANT, ref, 4, ack_status)]
    assert ledger.rows[(TENANT, ref)].state == STATE_CARRIED


def _member(name: str, value: Any) -> dict[str, Any]:
    return {name: value}


def _malformed_acks(ref: str) -> list[Any]:
    entry = row_entry(ref, relwire.ACK_WITHDRAWN)
    return [
        withdrawal_ack(ref, relwire.ACK_WITHDRAWN, **_member(relwire.ACK_ROWS, [])),
        withdrawal_ack(ref, relwire.ACK_WITHDRAWN, **_member(relwire.ACK_ROWS, [entry, entry])),
        withdrawal_ack("evidence:odoo:association:" + "0" * 24, relwire.ACK_WITHDRAWN),
        withdrawal_ack(ref, "deleted"),
        withdrawal_ack(ref, relwire.ACK_WITHDRAWN, entity_type="nodes"),
        withdrawal_ack(ref, relwire.ACK_WITHDRAWN, **_member(relwire.ACK_ROWS, "withdrawn")),
        withdrawal_ack(ref, relwire.ACK_WITHDRAWN, **{relwire.ACK_SCHEMA_KEY: "v0"}),
        withdrawal_ack(ref, relwire.ACK_WITHDRAWN, op=relwire.OP_ASSERT),
        withdrawal_ack(
            ref,
            relwire.ACK_WITHDRAWN,
            **_member(relwire.ACK_ROWS, [{**entry, relwire.ACK_INDEX: 1}]),
        ),
        withdrawal_ack(
            ref,
            relwire.ACK_WITHDRAWN,
            **_member(relwire.ACK_ROWS, [{**entry, relwire.ACK_INDEX: True}]),
        ),
        withdrawal_ack(ref, relwire.ACK_REINSTATED),
    ]


@pytest.mark.parametrize("case", range(11))
async def test_an_ack_without_exactly_one_recognised_answer_is_retryable(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
    case: int,
) -> None:
    ledger = FakeLedger()
    ref = await _carried(router, env, ledger, version=3)
    result, _ = await run(
        router, env, _withdraw_request(4), ledger, gate=_malformed_acks(ref)[case]
    )
    assert (result["outcome"], result["status"]) == ("retryable", "NOT_ACKNOWLEDGED")
    assert ledger.answers == []


async def test_a_gate_outage_on_withdrawal_is_retryable(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    await _carried(router, env, ledger, version=3)
    result, _ = await run(
        router, env, _withdraw_request(4), ledger, gate=GateConnectionError("gate down")
    )
    assert (result["outcome"], result["status"]) == ("retryable", "TRANSPORT_UNAVAILABLE")


async def test_ceg_withdrawn_stands_when_the_answer_cannot_be_recorded(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    ref = await _carried(router, env, ledger, version=3)
    ledger.fail_answer = True
    result, _ = await run(
        router, env, _withdraw_request(4), ledger, gate=withdrawal_ack(ref, relwire.ACK_WITHDRAWN)
    )
    assert (result["outcome"], result["status"]) == ("synced", "WITHDRAWN")


# ── Input negatives (flag on) ────────────────────────────────────────────────


def _without(key: str) -> dict[str, Any]:
    request = _withdraw_request()
    del request[key]
    return request


INVALID: dict[str, dict[str, Any]] = {
    "missing version": _without(relwire.EVIDENCE_VERSION),
    "bool version": _withdraw_request(True),
    "float version": _withdraw_request(1.0),
    "string version": _withdraw_request("2"),
    "negative version": _withdraw_request(-1),
    "unknown reason": _withdraw_request(reason="no_longer_liked"),
    "missing reason": _without(relwire.REASON),
    "reason on an assert": {**_assert_request(3), relwire.REASON: "partner_merged"},
    "string version on an assert": _assert_request("3"),  # type: ignore[arg-type]
    "version above int64": _withdraw_request(2**63),
    "list reason": _withdraw_request(reason=["partner_merged"]),
    "object reason": _withdraw_request(reason={"code": "partner_merged"}),
    "list op": {**_withdraw_request(), relwire.OP: ["withdraw"]},
    "unknown op": {**_withdraw_request(), relwire.OP: "delete"},
    "empty op": {**_withdraw_request(), relwire.OP: ""},
    "int op": {**_withdraw_request(), relwire.OP: 1},
    "null op": {**_withdraw_request(), relwire.OP: None},
    "caller-chosen evidence_ref": {**_withdraw_request(), "evidence_ref": "evidence:x"},
    "expiry on a withdrawal": {**_withdraw_request(), "expires_at": "2027-01-01T00:00:00Z"},
}


@pytest.mark.parametrize("case", sorted(INVALID))
async def test_malformed_withdrawal_input_is_refused_before_anything_runs(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
    case: str,
) -> None:
    ledger = FakeLedger()
    result, spy = await run(router, env, copy.deepcopy(INVALID[case]), ledger)
    assert (result["outcome"], result["status"]) == ("refused", "INVALID_INPUT")
    assert (spy.sends, ledger.reads) == (0, 0)


# ── Router-level rules ───────────────────────────────────────────────────────


def _assertion(**changes: Any) -> RelationshipAssertion:
    base = RelationshipAssertion(
        subject_label="A",
        subject_id="a:1",
        relation_type="R",
        object_label="B",
        object_id="b:2",
        evidence_ref="evidence:x",
        source_ref="odoo:x/1#a->b",
        confidence=1.0,
        assertion_status="observed",
        polarity="positive",
    )
    return replace(base, **changes)


@pytest.mark.parametrize(
    ("changes", "defect"),
    [
        ({"evidence_version": -1}, "evidence_version must be an integer in [0, 2**63 - 1]"),
        ({"evidence_version": True}, "evidence_version must be an integer in [0, 2**63 - 1]"),
        ({"evidence_version": 2**63}, "evidence_version must be an integer in [0, 2**63 - 1]"),
        ({"op": ["withdraw"]}, "op must be one of"),
        (
            {"op": relwire.OP_WITHDRAW, "evidence_version": 1, "withdraw_reason": ["a"]},
            "withdraw_reason must be one of",
        ),
        ({"op": "delete"}, "op must be one of"),
        (
            {"op": relwire.OP_WITHDRAW, "withdraw_reason": "partner_merged"},
            "requires evidence_version",
        ),
        ({"op": relwire.OP_WITHDRAW, "evidence_version": 2}, "withdraw_reason must be one of"),
        ({"withdraw_reason": "partner_merged"}, "only with a withdrawal"),
    ],
)
def test_assertion_defects_cover_the_withdrawal_rules(changes: dict[str, Any], defect: str) -> None:
    assert any(defect in d for d in relationship_assertion_defects(_assertion(**changes)))


def test_a_complete_withdrawal_and_a_plain_assertion_have_no_defects() -> None:
    assert relationship_assertion_defects(_assertion()) == []
    withdrawal = _assertion(
        op=relwire.OP_WITHDRAW, evidence_version=2, withdraw_reason="source_invalidated"
    )
    assert relationship_assertion_defects(withdrawal) == []


def test_row_outcome_reads_only_this_endpoint_schema_index_ref_and_op() -> None:
    row = {"evidence_ref": "e1", relwire.OP: relwire.OP_WITHDRAW}
    ack = {
        "entity_type": "t",
        relwire.ACK_SCHEMA_KEY: relwire.ACK_SCHEMA,
        relwire.ACK_ROWS: [row_entry("e1", relwire.ACK_STALE), "noise"],
    }
    assert relationship_row_outcome(ack, entity_type="t", row=row) == relwire.ACK_STALE
    assert relationship_row_outcome(ack, entity_type="u", row=row) is None
    assert relationship_row_outcome(ack, entity_type="t", row={**row, "evidence_ref": "e2"}) is None
    assert relationship_row_outcome(ack, entity_type="t", row={**row, relwire.OP: "assert"}) is None
    assert relationship_row_outcome(["not", "a", "dict"], entity_type="t", row=row) is None


# ── PostgreSQL ledger statements (no database) ───────────────────────────────


class _Result:
    def __init__(self, value: Any) -> None:
        self._value = value

    def scalar_one_or_none(self) -> Any:
        return self._value


class _Session:
    def __init__(self, value: Any = None) -> None:
        self.value = value
        self.statements: list[Any] = []

    async def execute(self, statement: Any) -> _Result:
        self.statements.append(statement)
        return _Result(self.value)


def _session_factory(session: _Session) -> Any:
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def get_session() -> Any:
        yield session

    return get_session


def _sql(statement: Any) -> str:
    return str(statement.compile(dialect=postgresql.dialect()))


EVIDENCE = CarriedEvidence(
    tenant_id=TENANT,
    evidence_ref="evidence:odoo:association:" + "a" * 24,
    provider="odoo",
    source_node="odoo",
    relation_type=RELATION,
    entity_type=ENTITY_TYPE,
    evidence_version=3,
    state=STATE_CARRIED,
)


async def test_pg_record_carried_upserts_and_only_raises_the_version() -> None:
    session = _Session()
    with patch.object(ledger_module.pg_store, "get_session", _session_factory(session)):
        await PgRelationshipEvidenceLedger().record_carried(EVIDENCE)
    sql = _sql(session.statements[0])
    assert "INSERT INTO relationship_evidence_ledger" in sql
    assert "ON CONFLICT (tenant_id, relation_type, evidence_ref) DO UPDATE" in sql
    assert (
        "greatest(relationship_evidence_ledger.evidence_version, excluded.evidence_version)" in sql
    )
    assert "provider" not in sql.split("DO UPDATE", 1)[1]  # the first carrier is kept


async def test_pg_get_maps_a_row_and_a_miss() -> None:
    row = ledger_module.RelationshipEvidenceRecord(
        tenant_id=TENANT,
        evidence_ref=EVIDENCE.evidence_ref,
        provider="odoo",
        source_node="odoo",
        relation_type=RELATION,
        entity_type=ENTITY_TYPE,
        evidence_version=3,
        state=STATE_CARRIED,
        last_withdrawal_status=None,
    )
    for value, expected in ((row, EVIDENCE), (None, None)):
        session = _Session(value)
        with patch.object(ledger_module.pg_store, "get_session", _session_factory(session)):
            got = await PgRelationshipEvidenceLedger().get(TENANT, RELATION, EVIDENCE.evidence_ref)
        assert got == expected
        sql = _sql(session.statements[0])
        assert "WHERE relationship_evidence_ledger.tenant_id" in sql
        assert "relationship_evidence_ledger.relation_type = " in sql


@pytest.mark.parametrize(
    ("status", "withdrawn"),
    [(relwire.ACK_WITHDRAWN, True), (relwire.ACK_NOT_OWNER, False)],
)
async def test_pg_answer_moves_state_only_on_withdrawn(status: str, withdrawn: bool) -> None:
    session = _Session()
    with patch.object(ledger_module.pg_store, "get_session", _session_factory(session)):
        await PgRelationshipEvidenceLedger().record_withdrawal_answer(
            TENANT, RELATION, EVIDENCE.evidence_ref, 4, status
        )
    sql = _sql(session.statements[0])
    assert "relationship_evidence_ledger.relation_type = " in sql
    assert "last_withdrawal_status" in sql
    assert ("state=" in sql and "evidence_version=" in sql) is withdrawn


# ── The core's own guards (the adapter normally refuses first) ───────────────


def _fact(**changes: Any) -> Any:
    from app.services.crm.observed_association_core import ObservedAssociationFact

    base = ObservedAssociationFact(
        provider="odoo",
        from_object_type="res_partner",
        from_record_id="101",
        to_object_type="res_partner",
        to_record_id="202",
        category="PLASTICOS_LOAD",
        type_id=1,
        evidence_version=4,
    )
    return replace(base, **changes)


@pytest.mark.parametrize(
    "changes",
    [{"evidence_version": None}, {"evidence_version": True}, {"provider": " "}],
)
async def test_core_withdraw_refuses_malformed_facts(
    router: PacketRouter,  # noqa: F811
    changes: dict[str, Any],
) -> None:
    from app.services.crm.observed_association_core import (
        CarrierRecord,
        ProducerStatus,
        withdraw_observed_association,
    )

    ledger = FakeLedger()
    result = await withdraw_observed_association(
        tenant_id=TENANT,
        fact=_fact(**changes),
        reason="partner_merged",
        source_ref="odoo:x/1#a->b",
        router=router,
        correlation_id=None,
        carrier=CarrierRecord(ledger, "odoo"),
    )
    assert result.status is ProducerStatus.INVALID_INPUT
    assert ledger.reads == 0


async def test_core_withdraw_refuses_an_unknown_reason_and_an_undeclared_mapping(
    router: PacketRouter,  # noqa: F811
) -> None:
    from app.services.crm.observed_association_core import (
        CarrierRecord,
        ProducerStatus,
        withdraw_observed_association,
    )

    carrier = CarrierRecord(FakeLedger(), "odoo")
    common: dict[str, Any] = {
        "tenant_id": TENANT,
        "source_ref": "odoo:x/1#a->b",
        "router": router,
        "correlation_id": None,
        "carrier": carrier,
    }
    bad_reason = await withdraw_observed_association(fact=_fact(), reason="whim", **common)
    assert bad_reason.status is ProducerStatus.INVALID_INPUT
    undeclared = await withdraw_observed_association(
        fact=_fact(category="OTHER_MODEL"), reason="partner_merged", **common
    )
    assert undeclared.status is ProducerStatus.CONTRACT_NOT_DECLARED


async def test_core_resolved_withdraw_refuses_a_missing_version(
    router: PacketRouter,  # noqa: F811
) -> None:
    from app.services.crm.observed_association_core import (
        CarrierRecord,
        ObservedRelationshipResult,
        ProducerStatus,
        resolve_observed_contract,
        withdraw_resolved_association,
    )

    contract = resolve_observed_contract(
        tenant_id=TENANT,
        provider="odoo",
        from_object_type="res_partner",
        to_object_type="res_partner",
        association_category="PLASTICOS_LOAD",
        association_type_id=1,
        router=router,
    )
    assert not isinstance(contract, ObservedRelationshipResult)
    ledger = FakeLedger()
    result = await withdraw_resolved_association(
        tenant_id=TENANT,
        contract=contract,
        fact=_fact(evidence_version=None),
        reason="partner_merged",
        source_ref="odoo:x/1#a->b",
        router=router,
        correlation_id=None,
        carrier=CarrierRecord(ledger, "odoo"),
    )
    assert result.status is ProducerStatus.INVALID_INPUT
    assert ledger.reads == 0


def test_the_handler_ledger_is_the_postgresql_ledger() -> None:
    assert isinstance(ingest_module._ledger(), PgRelationshipEvidenceLedger)


# ── CEG M2-L9 specifics: the >= 0 bound, reinstated, refused versioned asserts ──


async def test_version_zero_is_carried_and_ordered(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    ref = await _carried(router, env, ledger, version=0)
    assert ledger.rows[(TENANT, ref)].evidence_version == 0
    same, spy = await run(router, env, _withdraw_request(0), ledger)
    assert (same["status"], spy.sends) == ("WITHDRAWAL_NOT_NEWER", 0)
    newer, spy = await run(
        router, env, _withdraw_request(1), ledger, gate=withdrawal_ack(ref, relwire.ACK_WITHDRAWN)
    )
    assert (newer["status"], _sent_row(spy)[relwire.EVIDENCE_VERSION]) == ("WITHDRAWN", 1)


async def test_a_reasserted_withdrawn_evidence_is_reinstated_and_carried_again(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    ref = await _carried(router, env, ledger, version=3)
    await run(
        router, env, _withdraw_request(4), ledger, gate=withdrawal_ack(ref, relwire.ACK_WITHDRAWN)
    )
    assert ledger.rows[(TENANT, ref)].state == STATE_WITHDRAWN
    gate = withdrawal_ack(ref, relwire.ACK_REINSTATED, op=relwire.OP_ASSERT)
    result, _ = await run(router, env, _assert_request(5), ledger, gate=gate)
    assert (result["outcome"], result["status"]) == ("synced", "REINSTATED")
    carried = ledger.rows[(TENANT, ref)]
    assert (carried.state, carried.evidence_version) == (STATE_CARRIED, 5)


@pytest.mark.parametrize(
    ("ack_outcome", "status"),
    [
        (relwire.ACK_STALE, "STALE_EVIDENCE_VERSION"),
        (relwire.ACK_ROW_INVALID, "WITHDRAWAL_ROW_INVALID"),
    ],
)
async def test_a_refused_versioned_assert_is_permanent_and_not_recorded(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
    ack_outcome: str,
    status: str,
) -> None:
    ledger = FakeLedger()
    ref = await _carried(router, env, ledger, version=3)
    gate = withdrawal_ack(ref, ack_outcome, op=relwire.OP_ASSERT, status="all_rejected")
    result, _ = await run(router, env, _assert_request(2), ledger, gate=gate)
    assert (result["outcome"], result["status"]) == ("refused", status)
    assert ledger.rows[(TENANT, ref)].evidence_version == 3


async def test_a_versioned_assert_without_a_row_outcome_uses_the_counts(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    gate = withdrawal_ack("other", relwire.ACK_WITHDRAWN, created_count=1)
    result, _ = await run(router, env, _assert_request(3), FakeLedger(), gate=gate)
    assert (result["outcome"], result["status"]) == ("synced", "SYNCED")


async def test_an_assert_row_answered_withdrawn_falls_back_to_the_counts(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    ref = await _carried(router, env, ledger, version=3)
    gate = withdrawal_ack(ref, relwire.ACK_WITHDRAWN, op=relwire.OP_ASSERT, replayed_count=1)
    result, _ = await run(router, env, _assert_request(3), ledger, gate=gate)
    assert (result["outcome"], result["status"], result["replayed"]) == ("synced", "SYNCED", True)


async def test_a_version_beyond_32_bits_is_carried_and_withdrawn(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    big = 2**31
    ref = await _carried(router, env, ledger, version=big)
    assert ledger.rows[(TENANT, ref)].evidence_version == big
    top = relwire.EVIDENCE_VERSION_MAX
    result, spy = await run(
        router, env, _withdraw_request(top), ledger, gate=withdrawal_ack(ref, relwire.ACK_WITHDRAWN)
    )
    assert (result["status"], _sent_row(spy)[relwire.EVIDENCE_VERSION]) == ("WITHDRAWN", top)


async def test_core_refuses_a_non_string_reason_without_raising(
    router: PacketRouter,  # noqa: F811
) -> None:
    from app.services.crm.observed_association_core import (
        CarrierRecord,
        ProducerStatus,
        withdraw_observed_association,
    )

    result = await withdraw_observed_association(
        tenant_id=TENANT,
        fact=_fact(),
        reason=["partner_merged"],  # type: ignore[arg-type]
        source_ref="odoo:x/1#a->b",
        router=router,
        correlation_id=None,
        carrier=CarrierRecord(FakeLedger(), "odoo"),
    )
    assert result.status is ProducerStatus.INVALID_INPUT


def test_the_pg_ledger_stores_versions_as_bigint() -> None:
    column = ledger_module.RelationshipEvidenceRecord.__table__.c.evidence_version
    assert column.type.compile(dialect=postgresql.dialect()) == "BIGINT"


# ── Contract v1 (N21 acceptance D-2, D-3, D-4) ───────────────────────────────


async def test_d2_a_versioned_assert_refused_for_ownership_records_its_reason(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    ref = await _carried(router, env, ledger, version=3)
    gate = withdrawal_ack(ref, relwire.ACK_NOT_OWNER, op=relwire.OP_ASSERT)
    result, spy = await run(router, env, _assert_request(4), ledger, gate=gate)
    # The reason is the answer, not the counts fallback (retryable/NOT_ACKNOWLEDGED).
    assert (result["outcome"], result["status"]) == ("refused", "WITHDRAWAL_NOT_OWNER")
    assert spy.sends == 1
    assert ledger.rows[(TENANT, ref)].evidence_version == 3  # a refusal is not recorded
    assert relwire.ACK_NOT_OWNER in relwire.ASSERT_OUTCOMES
    assert relwire.ACK_NOT_OWNER not in relwire.ASSERT_SUCCESS_OUTCOMES


async def test_d3_an_unversioned_assert_of_versioned_evidence_is_never_sent(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    ref = await _carried(router, env, ledger, version=3)
    result, spy = await run(router, env, _assert_request(None), ledger)
    assert (result["outcome"], result["status"]) == ("refused", "EVIDENCE_VERSION_REQUIRED")
    assert result["evidence_ref"] == ref
    assert spy.sends == 0
    assert ledger.rows[(TENANT, ref)].evidence_version == 3


async def test_d3_a_versioned_assert_of_versioned_evidence_carries_its_version(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    ref = await _carried(router, env, ledger, version=3)
    reads = ledger.reads
    gate = withdrawal_ack(ref, relwire.ACK_VERSION_ADVANCED, op=relwire.OP_ASSERT)
    result, spy = await run(router, env, _assert_request(5), ledger, gate=gate)
    assert result["status"] == "VERSION_ADVANCED", result
    assert _sent_row(spy)[relwire.EVIDENCE_VERSION] == 5
    assert ledger.reads == reads  # a versioned assert reads nothing first


async def test_d3_unversioned_evidence_may_still_be_asserted_unversioned(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    await _carried(router, env, ledger, version=None)
    result, spy = await run(router, env, _assert_request(None), ledger)
    assert result["status"] == "SYNCED", result
    assert relwire.EVIDENCE_VERSION not in _sent_row(spy)


async def test_d3_an_unreadable_ledger_sends_no_unversioned_assert(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    ledger.fail_get = True
    result, spy = await run(router, env, _assert_request(None), ledger)
    assert (result["outcome"], result["status"]) == ("retryable", "LEDGER_UNAVAILABLE")
    assert spy.sends == 0


async def test_d4_one_evidence_ref_under_two_relationship_types_holds_two_versions(
    router: PacketRouter,  # noqa: F811
) -> None:
    from app.services.crm.observed_association_core import (
        CarrierRecord,
        ObservedRelationshipResult,
        _record_carried,
        resolve_observed_contract,
    )

    contract = resolve_observed_contract(
        tenant_id=TENANT,
        provider="odoo",
        from_object_type="res_partner",
        to_object_type="res_partner",
        association_category="PLASTICOS_LOAD",
        association_type_id=1,
        router=router,
    )
    assert not isinstance(contract, ObservedRelationshipResult)
    other = replace(contract, sync=replace(contract.sync, relation_type="OTHER_RELATION"))
    ledger = FakeLedger()
    carrier = CarrierRecord(ledger, "odoo")
    ref = "evidence:odoo:association:" + "b" * 24
    assert await _record_carried(carrier, TENANT, contract, _fact(evidence_version=3), ref)
    assert await _record_carried(carrier, TENANT, other, _fact(evidence_version=7), ref)
    first = await ledger.get(TENANT, RELATION, ref)
    second = await ledger.get(TENANT, "OTHER_RELATION", ref)
    assert first is not None and second is not None
    assert (first.evidence_version, second.evidence_version) == (3, 7)
    await ledger.record_withdrawal_answer(TENANT, RELATION, ref, 4, relwire.ACK_WITHDRAWN)
    assert (await ledger.get(TENANT, RELATION, ref)).state == STATE_WITHDRAWN  # type: ignore[union-attr]
    unchanged = await ledger.get(TENANT, "OTHER_RELATION", ref)
    assert unchanged is not None
    assert (unchanged.state, unchanged.evidence_version) == (STATE_CARRIED, 7)


def test_d4_the_pg_ledger_is_unique_per_relationship_type() -> None:
    table = ledger_module.RelationshipEvidenceRecord.__table__
    unique = {
        tuple(column.name for column in constraint.columns)
        for constraint in table.constraints
        if constraint.__class__.__name__ == "UniqueConstraint"
    }
    assert unique == {("tenant_id", "relation_type", "evidence_ref")}


def test_d4_migration_009_replaces_only_the_unique_constraint() -> None:
    import importlib.util
    from pathlib import Path
    from unittest.mock import MagicMock

    path = Path(__file__).resolve().parents[2] / (
        "migrations/versions/009_relationship_evidence_type_key.py"
    )
    spec = importlib.util.spec_from_file_location("migration_009", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert (module.revision, module.down_revision) == ("009", "008")
    for step, expected in (
        (
            module.upgrade,
            [
                ("drop_constraint", "uq_relationship_evidence_ref"),
                ("create_unique_constraint", "uq_relationship_evidence_type_ref"),
            ],
        ),
        (
            module.downgrade,
            [
                ("drop_constraint", "uq_relationship_evidence_type_ref"),
                ("create_unique_constraint", "uq_relationship_evidence_ref"),
            ],
        ),
    ):
        op = MagicMock()
        with patch.object(module, "op", op):
            step()
        assert [(made[0], made[1][0]) for made in op.method_calls] == expected
        for made in op.method_calls:
            assert made[1][1] == "relationship_evidence_ledger"
    op = MagicMock()
    with patch.object(module, "op", op):
        module.upgrade()
    assert op.create_unique_constraint.call_args[0][2] == [
        "tenant_id",
        "relation_type",
        "evidence_ref",
    ]


def test_d4_the_idempotency_key_already_separates_relationship_types() -> None:
    from app.engines.packet_router import (
        RelationshipSyncContract,
        _relationship_idempotency_key,
    )

    first, second = (
        RelationshipSyncContract(
            entity_type=ENTITY_TYPE, relation_type=relation, from_label="A", to_label="B"
        )
        for relation in ("REL_A", "REL_B")
    )
    row = {"evidence_ref": "evidence:odoo:association:" + "c" * 24}
    assert _relationship_idempotency_key(TENANT, first, row) != _relationship_idempotency_key(
        TENANT, second, row
    )


# ── Auditor findings for #548 (N21): CEG M2-L9 assert-row outcomes ───────────
#
# CEG #666 (054b37f, engine/handlers.py:5629-5754) answers a versioned assert row
# with one of created, replayed, version_advanced, reinstated or
# assertion_not_newer, and counts only `created` and `replayed` in
# created_count / replayed_count. A strictly newer assert of live evidence is
# `version_advanced` with both counts 0: the graph changed (the edge's version
# moved), so it is a success, and the ledger must carry the new version.
# `assertion_not_newer` (an equal-version assert of withdrawn evidence) changes
# nothing and must be recorded as a refusal, never left retryable.


async def test_audit_a_newer_assert_of_live_evidence_is_acknowledged_and_recorded(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    ref = await _carried(router, env, ledger, version=3)
    gate = withdrawal_ack(ref, "version_advanced", op=relwire.OP_ASSERT)
    result, _ = await run(router, env, _assert_request(4), ledger, gate=gate)
    assert result["outcome"] == "synced", result
    assert ledger.rows[(TENANT, ref)].evidence_version == 4


async def test_audit_an_equal_version_assert_of_withdrawn_evidence_is_refused(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    ref = await _carried(router, env, ledger, version=3)
    await run(
        router, env, _withdraw_request(4), ledger, gate=withdrawal_ack(ref, relwire.ACK_WITHDRAWN)
    )
    gate = withdrawal_ack(ref, "assertion_not_newer", op=relwire.OP_ASSERT)
    result, _ = await run(router, env, _assert_request(4), ledger, gate=gate)
    assert result["outcome"] == "refused", result
    assert ledger.rows[(TENANT, ref)].state == STATE_WITHDRAWN


# ── Builder follow-up to the auditor findings: the outcome sets stay per op ──


@pytest.mark.parametrize(
    "outcome", [relwire.ACK_CREATED, relwire.ACK_VERSION_ADVANCED, relwire.ACK_ASSERTION_NOT_NEWER]
)
async def test_a_withdraw_row_answered_with_an_assert_outcome_is_retryable(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
    outcome: str,
) -> None:
    ledger = FakeLedger()
    ref = await _carried(router, env, ledger, version=3)
    result, _ = await run(
        router, env, _withdraw_request(4), ledger, gate=withdrawal_ack(ref, outcome)
    )
    assert (result["outcome"], result["status"]) == ("retryable", "NOT_ACKNOWLEDGED")
    assert ledger.answers == []


async def test_an_assert_row_answered_created_is_decided_by_the_counts(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    ref = await _carried(router, env, ledger, version=None)
    gate = withdrawal_ack(ref, relwire.ACK_CREATED, op=relwire.OP_ASSERT, created_count=1)
    result, _ = await run(router, env, _assert_request(1), ledger, gate=gate)
    assert (result["outcome"], result["status"], result["created"]) == ("synced", "SYNCED", True)
    assert ledger.rows[(TENANT, ref)].evidence_version == 1


async def test_a_version_advanced_assert_answers_its_own_status(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    ledger = FakeLedger()
    ref = await _carried(router, env, ledger, version=3)
    gate = withdrawal_ack(ref, relwire.ACK_VERSION_ADVANCED, op=relwire.OP_ASSERT)
    result, _ = await run(router, env, _assert_request(9), ledger, gate=gate)
    assert (result["outcome"], result["status"]) == ("synced", "VERSION_ADVANCED")

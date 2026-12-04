"""Lane N17, joint retraction v1 (D15): the EIE half, without a database.

SPEC: docs/campaigns/eie-capability-realization-ii-12-03-26/lanes/N17_RETRACTION_EMITTER.md.
Wire names come only from app/engines/retraction_wire.py (W1-W4). The durable
cases (T2, T4-T6, T9 and the flag-off column proof) are in
tests/integration/test_n17_retraction_pg.py.
"""

from __future__ import annotations

import copy
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
import yaml
from constellation_node_sdk.transport import TransportPacket, create_transport_packet

from app.core.config import get_settings
from app.engines import retraction_wire as wire
from app.engines.domain_yaml_reader import DomainYamlReader
from app.engines.handlers import field_lineage
from app.engines.packet_router import (
    GraphSyncOutcome,
    GraphSyncOutcomeKind,
    PacketRouter,
    carries_row_values,
    parse_sync_ack_v1,
    resolve_graph_sync_contract,
    sync_ack_row_outcome,
)
from app.services import graph_return_channel as grc
from app.services.graph_return_channel import (
    REJECT_CROSS_TENANT,
    REJECT_MALFORMED,
    GraphReturnChannel,
    classify_packet,
    classify_retractions,
)
from app.services.pg_store import withdrawable_fields
from tests.unit.l5_guard_live import make_contract_live

pytestmark = pytest.mark.unit

TENANT = "synthco"
K = "emission-k1"
K2 = "emission-k2"
V1 = "l9.ceg.sync-ack/v1"

SPEC: dict[str, Any] = {
    "name": TENANT,
    "version": "1.0.0",
    "ontology": {
        "nodes": [
            {
                "label": "Depot",
                "properties": [
                    {"name": "depot_id", "type": "string"},
                    {"name": "sync_version", "type": "int"},
                    {"name": "line_provenance", "type": "enum", "values": ["observed", "enriched"]},
                    {"name": "region", "type": "string"},
                    {
                        "name": "region_provenance",
                        "type": "enum",
                        "values": ["observed", "enriched"],
                    },
                    {"name": "capacity", "type": "float"},
                ],
            }
        ]
    },
    "sync": {
        "endpoints": [{"path": "/v1/sync/depots", "targetnode": "Depot", "idproperty": "depot_id"}]
    },
}


@pytest.fixture
def flag_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "l9_graph_retraction_enabled", True)


@pytest.fixture
def flag_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "l9_graph_retraction_enabled", False)


@pytest.fixture(autouse=True)
def in_process(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(grc, "_durable_store", lambda: None)
    GraphReturnChannel.reset_instance()
    yield
    GraphReturnChannel.reset_instance()


def _assert(field: str = "region", value: Any = "north") -> dict[str, Any]:
    """An assert output. Its finding key is its packet's idempotency key (N17b)."""
    return {
        "entity_id": "d-1",
        "field": field,
        "value": value,
        "confidence": 0.9,
        "rule": "r1",
    }


def _retract(**over: Any) -> dict[str, Any]:
    out: dict[str, Any] = {
        "entity_id": "d-1",
        "field": "region",
        "rule": "r1",
        wire.OP: wire.OP_RETRACT,
        "value": None,
        wire.RETRACTS_KEY: K,
        wire.REASON: "premise_superseded",
        "confidence": 1.0,
        "provenance": "inference",
    }
    out.update(over)
    return {k: v for k, v in out.items() if v is not _DROP}


_DROP = object()


def _packet(outputs: list[dict[str, Any]], key: str = "p-1") -> TransportPacket:
    return create_transport_packet(
        action="graph-inference-result",
        payload={"inference_outputs": outputs},
        tenant=TENANT,
        source_node="gate",
        destination_node="enrichment-engine",
        reply_to="gate",
        idempotency_key=key,
    )


# ── N17-T1 (intake half): flag off, everything is classified as before ──────


def test_t1_flag_off_a_retraction_is_classified_as_an_ordinary_output(flag_off: None) -> None:
    packet = _packet([_assert(), _retract()])
    targets, rejections, recordable = classify_packet(packet)
    assert classify_retractions(packet) == ([], [])
    # The retract output is bound like any output (value None, confidence 1.0).
    assert [(t.field_name, t.seed_value) for t in targets] == [
        ("region", "north"),
        ("region", None),
    ]
    assert rejections == []
    assert all("finding_key" not in item for item in recordable)
    assert all(t.finding_key is None for t in targets)


@pytest.mark.asyncio
async def test_t1_flag_off_answer_is_unchanged(flag_off: None) -> None:
    packet = _packet([_assert(), _retract()])
    answer = await grc.handle_graph_inference_result(TENANT, packet.payload, packet)
    assert answer["targets_queued"] == 2


# ── W1: a retraction is `op: retract`; a defective one is refused ─────────────


def test_flag_on_a_retraction_is_not_a_target(flag_on: None) -> None:
    packet = _packet([_assert(), _retract()], key=K)
    targets, _, _ = classify_packet(packet)
    retractions, refused = classify_retractions(packet)
    assert [t.field_name for t in targets] == ["region"]
    # N17b: the finding is CEG's wire key (the packet's idempotency key) plus
    # the output's entity, field and rule.
    assert targets[0].finding_key == grc.finding_identity(K, "d-1", "region", "r1")
    assert [(r.retracts_key, r.entity_id, r.field_name, r.rule) for r in retractions] == [
        (K, "d-1", "region", "r1")
    ]
    assert refused == []


@pytest.mark.parametrize(
    "defect",
    [
        {wire.RETRACTS_KEY: _DROP},
        {wire.RETRACTS_KEY: ""},
        {"field": _DROP},
        {"field": ""},
        {"rule": _DROP},
        {"rule": ""},
        {"entity_id": _DROP},
        {wire.REASON: "because"},
        {wire.REASON: _DROP},
    ],
)
def test_a_defective_retraction_is_refused_malformed(flag_on: None, defect: dict) -> None:
    retractions, refused = classify_retractions(_packet([_retract(**defect)]))
    assert retractions == []
    assert [r.reason for r in refused] == [REJECT_MALFORMED]


def test_t8_a_retraction_naming_another_tenant_is_cross_tenant(flag_on: None) -> None:
    retractions, refused = classify_retractions(_packet([_retract(tenant_id="other")]))
    assert retractions == []
    assert [r.reason for r in refused] == [REJECT_CROSS_TENANT]


@pytest.mark.asyncio
async def test_t9_in_process_a_queued_target_is_dropped_by_its_retraction(flag_on: None) -> None:
    channel = GraphReturnChannel.get_instance()
    await channel.submit(_packet([_assert()], key=K))
    await channel.submit(_packet([_assert("capacity", 3.0)], key=K2))
    await channel.submit(_packet([_retract()], key="b"))
    taken = channel.take_for_entity(TENANT, "d-1")
    assert [t.field_name for t in taken] == ["capacity"]


# ── §4.3: what each sent value was derived from ──────────────────────────────


def _result(*passes: dict[str, Any]) -> dict[str, Any]:
    return {"inferences": list(passes)}


def _pass(**kw: Any) -> dict[str, Any]:
    entry = {"enriched": [], "inferred": [], "graph_seeded": [], "inference_provenance": {}}
    entry.update(kw)
    return entry


def _prov(*inputs: str) -> dict[str, Any]:
    return {"rule_id": "r", "inputs": dict.fromkeys(inputs, 1)}


SENT = {
    "line_provenance": "enriched",
    "region": "north",
    "region_provenance": "enriched",
}


def test_t2_a_value_derived_only_from_a_seed_needs_its_finding() -> None:
    result = _result(
        _pass(graph_seeded=["a"]),
        _pass(inferred=["region"], inference_provenance={"region": _prov("a")}),
    )
    lineage = field_lineage(result, {"a": K}, SENT, None)
    assert lineage == {"region": {"findings": [K], "provider_evidence": False}}
    assert withdrawable_fields(lineage, K) == ["region"]


def test_t2_findings_reach_through_an_intermediate_derivation() -> None:
    result = _result(
        _pass(graph_seeded=["a"]),
        _pass(inference_provenance={"b": _prov("a", "x")}),
        _pass(inference_provenance={"region": _prov("b")}),
    )
    assert field_lineage(result, {"a": K}, SENT, {"x": 1})["region"]["findings"] == [K]


def test_t3_provider_evidence_keeps_the_value() -> None:
    result = _result(
        _pass(graph_seeded=["a"]),
        _pass(enriched=["region"], inference_provenance={"region": _prov("a")}),
    )
    assert field_lineage(result, {"a": K}, SENT, None) == {}


def test_t3_an_observation_of_the_field_keeps_the_value() -> None:
    result = _result(_pass(graph_seeded=["a"], inference_provenance={"region": _prov("a")}))
    assert field_lineage(result, {"a": K}, SENT, {"region": "south"}) == {}


def test_t3_a_second_independent_finding_keeps_the_value() -> None:
    result = _result(
        _pass(graph_seeded=["a", "c"]),
        _pass(inference_provenance={"region": _prov("a")}),
        _pass(inference_provenance={"region": _prov("c")}),
    )
    lineage = field_lineage(result, {"a": K, "c": K2}, SENT, None)
    assert lineage == {}
    assert withdrawable_fields(lineage, K) == []


def test_an_input_of_unknown_origin_is_never_withdrawn() -> None:
    result = _result(_pass(graph_seeded=["a"], inference_provenance={"region": _prov("a")}))
    assert field_lineage(result, {}, SENT, None) == {}


def test_an_observed_writer_row_records_no_lineage() -> None:
    result = _result(_pass(graph_seeded=["a"], inference_provenance={"region": _prov("a")}))
    observed = {**SENT, "line_provenance": "observed"}
    assert field_lineage(result, {"a": K}, observed, None) == {}


def test_an_ungoverned_value_records_no_lineage() -> None:
    result = _result(_pass(graph_seeded=["a"], inference_provenance={"capacity": _prov("a")}))
    sent = {"line_provenance": "enriched", "capacity": 2.0}
    assert field_lineage(result, {"a": K}, sent, None) == {}


# ── §4.4: the withdrawal row (W2, W4) ────────────────────────────────────────


def _router(tmp_path: Path, spec: dict[str, Any] = SPEC) -> PacketRouter:
    root = tmp_path / "domains"
    (root / TENANT).mkdir(parents=True)
    (root / TENANT / "spec.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    return make_contract_live(
        PacketRouter(gate_url="https://gate-node:8080", domain_reader=DomainYamlReader(root)),
        TENANT,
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


OK = {"status": "success", "entity_type": "depots", "synced_count": 1}


async def _sync(
    router: PacketRouter, fields: dict[str, Any], version: int | None, *answers: Any
) -> tuple[AsyncMock, list[GraphSyncOutcome]]:
    outcomes: list[GraphSyncOutcome] = []
    execute = AsyncMock(side_effect=list(answers) or [_answer(OK)])
    with (
        patch.object(router._client, "execute", execute),
        patch("app.engines.packet_router.asyncio.sleep", new_callable=AsyncMock),
    ):
        await router.notify_graph_sync(
            tenant_id=TENANT,
            entity_id="d-1",
            fields=fields,
            domain=TENANT,
            node_label="Depot",
            on_outcome=outcomes.append,
            operation_key="w-1",
            sync_version=version,
        )
    return execute, outcomes


def _sent(execute: AsyncMock) -> list[dict[str, Any]]:
    return [c.kwargs["payload"]["batch"][0] for c in execute.await_args_list]


WITHDRAW = {wire.WITHDRAWN_FIELDS: ["region"], "line_provenance": "enriched"}


@pytest.mark.asyncio
async def test_t2_the_withdrawal_row_names_the_field_and_carries_no_value(
    tmp_path: Path, flag_on: None
) -> None:
    execute, outcomes = await _sync(_router(tmp_path), dict(WITHDRAW), 42)
    assert _sent(execute) == [
        {
            "depot_id": "d-1",
            "line_provenance": "enriched",
            "sync_version": 42,
            wire.WITHDRAWN_FIELDS: ["region"],
        }
    ]
    assert outcomes[-1].kind is GraphSyncOutcomeKind.ACKNOWLEDGED


@pytest.mark.asyncio
async def test_t7_no_member_of_a_withdrawal_row_is_null(tmp_path: Path, flag_on: None) -> None:
    execute, _ = await _sync(_router(tmp_path), dict(WITHDRAW), 42)
    assert all(v is not None for row in _sent(execute) for v in row.values())


@pytest.mark.asyncio
async def test_a_non_governed_field_is_never_withdrawn(tmp_path: Path, flag_on: None) -> None:
    fields = {wire.WITHDRAWN_FIELDS: ["capacity"], "line_provenance": "enriched"}
    execute, outcomes = await _sync(_router(tmp_path), fields, 42)
    assert execute.await_count == 0
    assert outcomes[-1].kind is GraphSyncOutcomeKind.REFUSED
    assert outcomes[-1].reason == wire.REFUSED_FIELD_NOT_GOVERNED


@pytest.mark.asyncio
async def test_an_observed_writer_row_never_withdraws(tmp_path: Path, flag_on: None) -> None:
    fields = {wire.WITHDRAWN_FIELDS: ["region"], "line_provenance": "observed"}
    execute, outcomes = await _sync(_router(tmp_path), fields, 42)
    assert execute.await_count == 0
    assert outcomes[-1].reason == wire.REFUSED_REQUIRES_ENRICHED_ROW


@pytest.mark.asyncio
async def test_a_single_writer_endpoint_never_withdraws(tmp_path: Path, flag_on: None) -> None:
    spec = copy.deepcopy(SPEC)
    props = spec["ontology"]["nodes"][0]["properties"]
    spec["ontology"]["nodes"][0]["properties"] = [
        p for p in props if p["name"] != "line_provenance"
    ]
    execute, outcomes = await _sync(_router(tmp_path, spec), dict(WITHDRAW), 42)
    assert execute.await_count == 0
    assert outcomes[-1].reason == wire.REFUSED_REQUIRES_ENRICHED_ROW


@pytest.mark.asyncio
async def test_w4_a_withdrawal_without_a_durable_version_is_never_sent(
    tmp_path: Path, flag_on: None
) -> None:
    execute, outcomes = await _sync(_router(tmp_path), dict(WITHDRAW), None)
    assert execute.await_count == 0
    assert outcomes[-1].kind is GraphSyncOutcomeKind.REFUSED


@pytest.mark.asyncio
async def test_flag_off_no_row_carries_the_withdrawal_member(
    tmp_path: Path, flag_off: None
) -> None:
    execute, _ = await _sync(_router(tmp_path), {**dict(WITHDRAW), "region": "x"}, 42)
    assert execute.await_count == 1
    assert all(wire.WITHDRAWN_FIELDS not in row for row in _sent(execute))


def test_carries_row_values_counts_a_withdrawal_only_when_on(
    flag_on: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    contract = resolve_graph_sync_contract(SPEC, node_label="Depot")
    assert carries_row_values({wire.WITHDRAWN_FIELDS: ["region"]}, contract)
    assert not carries_row_values({wire.WITHDRAWN_FIELDS: []}, contract)


# ── W3: the ack is parsed and recorded, never taken for success when untouched ──


def _ack(rows: list[dict[str, Any]], withdrawals: dict[str, Any] | None = None) -> dict:
    ack: dict[str, Any] = {
        "ack_schema": V1,
        "rows": rows,
        "rows_truncated": False,
        "lines": {},
        **OK,
    }
    if withdrawals is not None:
        ack[wire.ACK_WITHDRAWALS] = withdrawals
    return ack


def _na(reason: str, field: str = "region") -> dict[str, Any]:
    return {
        "id": "d-1",
        "outcome": wire.ROW_OUTCOME_NOT_APPLICABLE,
        "reason": reason,
        "stored_version": 5,
        "incoming_version": 6,
        "field": field,
    }


def test_w3_a_withdrawn_field_is_acknowledged_and_its_block_kept(flag_on: None) -> None:
    ack = _ack([], {wire.ACK_WITHDRAWN: [{"id": "d-1", "field": "region"}]})
    block = parse_sync_ack_v1(ack)
    assert block is not None and block.withdrawals == ack[wire.ACK_WITHDRAWALS]
    kind, _ = sync_ack_row_outcome(ack, "d-1", entity_type="depots", expected_count=1)
    assert kind is GraphSyncOutcomeKind.ACKNOWLEDGED


@pytest.mark.parametrize("reason", [wire.REASON_NOT_APPLICABLE_OBSERVED, wire.REASON_NOT_NEWER])
def test_w3_w4_an_untouched_withdrawal_is_recorded_not_success(flag_on: None, reason: str) -> None:
    ack = _ack(
        [_na(reason), _na(reason, "city")],
        {wire.ACK_NOT_APPLICABLE_OBSERVED: [{"id": "d-1", "field": "region"}]},
    )
    kind, recorded = sync_ack_row_outcome(ack, "d-1", entity_type="depots", expected_count=1)
    assert kind is GraphSyncOutcomeKind.REFUSED
    assert recorded == f"{wire.ROW_OUTCOME_NOT_APPLICABLE}:{reason}"


@pytest.mark.parametrize(
    "reason", [wire.REFUSED_FIELD_NOT_GOVERNED, wire.REFUSED_REQUIRES_ENRICHED_ROW]
)
def test_w3_a_whole_row_refusal_is_a_refusal(flag_on: None, reason: str) -> None:
    row = {"id": "d-1", "outcome": "refused", "reason": reason}
    ack = _ack([{**row, "stored_version": None, "incoming_version": 6}])
    kind, recorded = sync_ack_row_outcome(ack, "d-1", entity_type="depots", expected_count=1)
    assert kind is GraphSyncOutcomeKind.REFUSED and reason in recorded


def test_w4_a_lower_version_is_stale(flag_on: None) -> None:
    row = {"id": "d-1", "outcome": "stale", "reason": "stale_sync_version"}
    ack = _ack([{**row, "stored_version": 9, "incoming_version": 6}])
    kind, recorded = sync_ack_row_outcome(ack, "d-1", entity_type="depots", expected_count=1)
    assert kind is GraphSyncOutcomeKind.REFUSED and recorded.startswith("stale:")


def test_a_malformed_withdrawals_block_never_confirms(flag_on: None) -> None:
    assert parse_sync_ack_v1(_ack([], {wire.ACK_WITHDRAWN: [{"id": "d-1"}]})) is None


def test_flag_off_the_withdrawal_members_are_not_part_of_the_ack(flag_off: None) -> None:
    assert parse_sync_ack_v1(_ack([], {wire.ACK_WITHDRAWN: []})) is None
    assert parse_sync_ack_v1(_ack([_na(wire.REASON_NOT_APPLICABLE_OBSERVED)])) is None


# ── Codex review on #541: the echo guard reads a withdrawal ──────────────────


def test_settled_history_drops_a_withdrawn_field(flag_on: None) -> None:
    from app.services.pg_store import settled_graph_fields

    sent = ("acknowledged", 1, dict(SENT))
    withdrawal = ("acknowledged", 1, {wire.WITHDRAWN_FIELDS: ["region"], **SENT_LINE})
    assert "region" in settled_graph_fields([sent])
    settled = settled_graph_fields([sent, withdrawal])
    assert "region" not in settled and wire.WITHDRAWN_FIELDS not in settled
    # A write after the withdrawal settles again.
    assert "region" in settled_graph_fields([sent, withdrawal, sent])


def test_settled_history_is_unchanged_with_the_flag_off(flag_off: None) -> None:
    from app.services.pg_store import settled_graph_fields

    history = [("acknowledged", 1, dict(SENT))]
    assert "region" in settled_graph_fields(history)


SENT_LINE = {"line_provenance": "enriched"}


# ── Auditor findings for #541 (N17), CTO check 8 ─────────────────────────────
#
# W1 defines exactly two operations: no `op` (assert) and `op: "retract"`. With
# the flag on, an output whose `op` is anything else (a case or whitespace
# variant of "retract", or an unknown operation) is a malformed element. It is
# neither a retraction nor an assert, so it must be refused (or recorded as a
# no-op) and never retained as a target: today it is classified as an ordinary
# assert and retained, with `value: None` or whatever value it carries, as a
# fact to seed. Flag off is unaffected: `op` is then not read at all.


@pytest.mark.parametrize(
    ("op", "value"),
    [("Retract", None), ("retract ", None), ("RETRACT", "west"), ("withdraw", "west")],
)
def test_audit_an_unknown_op_is_never_retained_as_a_target(
    flag_on: None, op: str, value: Any
) -> None:
    output = _retract(**{wire.OP: op, "value": value})
    targets, rejections, recordable = classify_packet(_packet([output]))
    retractions, refused = classify_retractions(_packet([output]))
    assert targets == [], f"op={op!r} was retained as an assert target"
    assert not retractions
    assert all(row.get("reason") is not None for row in recordable), recordable
    assert REJECT_MALFORMED in {r.reason for r in [*rejections, *refused]}


# Auditor finding for #541: test_n17_retraction_contract.py parametrizes over
# `*wire.RETRACTION_REASONS`, a frozenset, so the order of its test ids depends
# on the interpreter's hash seed. Under pytest-xdist every worker has its own
# seed, and a run aborts with "Different tests were collected between gw0 and
# gwN" before any test runs. Collection must be the same under any hash seed.


def _collected_ids(seed: str) -> list[str]:
    import os
    import subprocess
    import sys

    target = "tests/contracts/tier2/test_n17_retraction_contract.py"
    env = {k: v for k, v in os.environ.items() if k != "PYTEST_ADDOPTS"}
    env["PYTHONHASHSEED"] = seed
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "-o",
            "addopts=",
            "-p",
            "no:cacheprovider",
            target,
        ],
        cwd=Path(__file__).resolve().parents[2],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return [line for line in done.stdout.splitlines() if line.startswith(target)]


def test_audit_the_contract_collects_in_the_same_order_under_any_hash_seed() -> None:
    first, second = _collected_ids("1"), _collected_ids("2")
    assert first, "nothing collected"
    assert first == second, "test ids depend on the hash seed (xdist collection mismatch)"


# ── N17b: retracts_key is the asserting packet's idempotency key ─────────────


@pytest.mark.asyncio
async def test_n17b_a_retraction_naming_the_asserts_packet_key_matches(flag_on: None) -> None:
    channel = GraphReturnChannel.get_instance()
    await channel.submit(_packet([_assert()], key="ceg-wire-key-1"))
    await channel.submit(_packet([_retract(**{wire.RETRACTS_KEY: "ceg-wire-key-1"})], key="r"))
    assert channel.take_for_entity(TENANT, "d-1") == []


@pytest.mark.asyncio
async def test_n17b_an_output_finding_key_member_is_not_the_finding(flag_on: None) -> None:
    """A key carried only as an output member (CEG sends none) never matches a retraction."""
    channel = GraphReturnChannel.get_instance()
    output = {**_assert(), "finding_key": "member-key"}
    await channel.submit(_packet([output], key="ceg-wire-key-2"))
    (target,) = classify_packet(_packet([output], key="ceg-wire-key-2"))[0]
    assert target.finding_key == grc.finding_identity("ceg-wire-key-2", "d-1", "region", "r1")
    await channel.submit(_packet([_retract(**{wire.RETRACTS_KEY: "member-key"})], key="r"))
    assert [t.field_name for t in channel.take_for_entity(TENANT, "d-1")] == ["region"]


@pytest.mark.asyncio
async def test_n17b_a_retraction_reaches_only_its_own_output_of_a_shared_packet(
    flag_on: None,
) -> None:
    """Codex P1 on #545: two outputs share one wire key; retracting one leaves the other."""
    channel = GraphReturnChannel.get_instance()
    await channel.submit(_packet([_assert(), _assert("capacity", 3.0)], key="ceg-wire-key-3"))
    await channel.submit(_packet([_retract(**{wire.RETRACTS_KEY: "ceg-wire-key-3"})], key="r"))
    assert [t.field_name for t in channel.take_for_entity(TENANT, "d-1")] == ["capacity"]

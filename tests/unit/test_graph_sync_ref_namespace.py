"""A node row whose id is outside its endpoint's declared ref namespace is never sent.

A node sync endpoint may declare ``refnamespace``; its rows' ids are then graph
refs ``<namespace>:<id>``. Cognitive.Engine.Graphs refuses any other id on such
an endpoint every time (``engine/sync/generator.py`` ``_ref_defect``: a string
of at most 256 characters that starts with ``<namespace>:``, has a non-empty
remainder and holds no whitespace), as a failure packet the durable intent
would retry to its attempt bound. EIE applies the same rule at the one send of
an entity row (``PacketRouter.notify_graph_sync``): such a row is refused there
and never reaches Gate. The outcome is REFUSED, reason
``id_outside_ref_namespace``: terminal, never retried.

The two-writer guard keeps its place before that send (lane L5-GUARD): an
unproven tenant is still probed, and an intent that would lose a shared field
is still deferred, whatever its id. An endpoint that declares no
``refnamespace`` is unconstrained, as in CEG.

The tenant here is synthetic (``synthco``): the rule is the endpoint's own
declaration, never a shipped cartridge's name. One test reads the shipped
PlasticOS cartridge to prove its declaration reaches the contract.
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
    GRAPH_REF_MAX_LENGTH,
    GRAPH_SYNC_CONTRACT_UNPROVEN,
    GRAPH_SYNC_ID_OUTSIDE_REF_NAMESPACE,
    GRAPH_SYNC_IDENTITY_ONLY_ROW,
    GraphSyncOutcome,
    GraphSyncOutcomeKind,
    PacketRouter,
    graph_ref_defect,
    graph_sync_contract_digest,
    resolve_graph_sync_contract,
)
from app.services import pg_store
from tests.unit.l5_guard_live import make_contract_live
from tests.unit.test_graph_sync_outcome import SYNTH_SPEC
from tests.unit.test_l5_guard import PROBE_FLAGS_OFF, PROBE_LIVE

pytestmark = pytest.mark.unit

GATE = "https://gate-node:8080"
REPO = Path(__file__).resolve().parents[2]
TENANT = "synthco"
NAMESPACE = "crm.account"
OK = {"status": "success", "entity_type": "depots", "synced_count": 1}


def _spec(namespace: Any = NAMESPACE) -> dict[str, Any]:
    """The synthetic Depot spec; its one endpoint declares ``namespace`` unless None."""
    spec = copy.deepcopy(SYNTH_SPEC)
    if namespace is not None:
        spec["sync"]["endpoints"][0]["refnamespace"] = namespace
    return spec


def _router(tmp_path: Path, spec: dict[str, Any], *, live: bool = True) -> PacketRouter:
    root = tmp_path / "domains"
    (root / TENANT).mkdir(parents=True, exist_ok=True)
    (root / TENANT / "spec.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    router = PacketRouter(gate_url=GATE, domain_reader=DomainYamlReader(root))
    return make_contract_live(router, TENANT) if live else router


def _answer(payload: dict[str, Any]) -> Any:
    return create_transport_packet(
        action="sync",
        payload=payload,
        tenant=TENANT,
        source_node="gate",
        destination_node="enrichment-engine",
        reply_to="gate",
    )


async def _sync(
    router: PacketRouter,
    entity_id: Any,
    *,
    fields: dict[str, Any] | None = None,
    answers: list[Any] | None = None,
) -> tuple[dict[str, Any] | None, list[GraphSyncOutcome], AsyncMock]:
    """One ``notify_graph_sync``: its answer, its outcomes and the Gate stub."""
    outcomes: list[GraphSyncOutcome] = []
    execute = (
        AsyncMock(return_value=_answer(OK)) if answers is None else AsyncMock(side_effect=answers)
    )
    with (
        patch.object(router._client, "execute", new=execute),
        patch.object(pg_store, "_engine", None),
    ):
        ack = await router.notify_graph_sync(
            tenant_id=TENANT,
            entity_id=entity_id,
            fields={"capacity": 2.5} if fields is None else fields,
            domain=TENANT,
            node_label="Depot",
            on_outcome=outcomes.append,
        )
    return ack, outcomes, execute


def _batches(execute: AsyncMock) -> list[list[dict[str, Any]]]:
    return [list(call.kwargs["payload"]["batch"]) for call in execute.await_args_list]


# ── the rule itself (CEG's ``_ref_defect``, boundary by boundary) ─────────────


@pytest.mark.parametrize(
    "value",
    [
        f"{NAMESPACE}:55",
        f"{NAMESPACE}:a",
        f"{NAMESPACE}:0042-x_y.z",
        f"{NAMESPACE}:nested:colon",
        f"{NAMESPACE}:" + "x" * (GRAPH_REF_MAX_LENGTH - len(NAMESPACE) - 1),
    ],
    ids=["number", "one-char", "punctuation", "inner-colon", "exactly-256-chars"],
)
def test_a_graph_ref_in_the_namespace_has_no_defect(value: str) -> None:
    assert len(value) <= GRAPH_REF_MAX_LENGTH
    assert graph_ref_defect(value, NAMESPACE) is None


@pytest.mark.parametrize(
    "value",
    [
        55,
        None,
        True,
        f"{NAMESPACE}:55".encode(),
        [f"{NAMESPACE}:55"],
        f"{NAMESPACE}:" + "x" * (GRAPH_REF_MAX_LENGTH - len(NAMESPACE)),
        "55",
        "d-1",
        "other.namespace:55",
        f"{NAMESPACE}x:55",
        f"{NAMESPACE.upper()}:55",
        f"x{NAMESPACE}:55",
        NAMESPACE,
        f"{NAMESPACE}:",
        "",
        f"{NAMESPACE}:5 5",
        f"{NAMESPACE}:55 ",
        f" {NAMESPACE}:55",
        f"{NAMESPACE}:5\t5",
        f"{NAMESPACE}:55\n",
        f"{NAMESPACE}:5\u00a05",
    ],
    ids=[
        "int",
        "none",
        "bool",
        "bytes",
        "list",
        "257-chars",
        "bare-record-id",
        "unprefixed",
        "another-namespace",
        "namespace-is-a-prefix-only",
        "namespace-other-case",
        "namespace-inside",
        "no-separator",
        "empty-remainder",
        "empty",
        "inner-space",
        "trailing-space",
        "leading-space",
        "tab",
        "newline",
        "no-break-space",
    ],
)
def test_anything_else_is_not_a_graph_ref(value: Any) -> None:
    defect = graph_ref_defect(value, NAMESPACE)
    assert defect is not None
    assert f"{NAMESPACE}:<id>" in defect, "the defect names the declared namespace"


def test_the_defect_never_repeats_the_id() -> None:
    assert "secret-id" not in str(graph_ref_defect("secret-id", NAMESPACE))


def test_the_bound_is_cegs_bound() -> None:
    """Cognitive.Engine.Graphs ``engine/sync/generator.py`` ``MAX_GRAPH_REF_LENGTH``."""
    assert GRAPH_REF_MAX_LENGTH == 256


# ── the endpoint's declaration reaches the contract ──────────────────────────


def test_the_contract_carries_the_endpoints_declared_namespace() -> None:
    contract = resolve_graph_sync_contract(_spec(), node_label="Depot")
    assert contract is not None
    assert contract.ref_namespace == NAMESPACE


@pytest.mark.parametrize("namespace", [None, "", 7, ["crm.account"]])
def test_an_endpoint_without_a_namespace_declares_none(namespace: Any) -> None:
    """Absent, or not a non-empty string: no namespace is declared (publication refuses the rest)."""
    spec = _spec(None)
    if namespace is not None:
        spec["sync"]["endpoints"][0]["refnamespace"] = namespace
    contract = resolve_graph_sync_contract(spec, node_label="Depot")
    assert contract is not None
    assert contract.ref_namespace is None


def test_the_namespace_is_read_from_the_chosen_endpoint_only() -> None:
    """Two endpoints, two labels: each contract reads its own endpoint's declaration."""
    spec = _spec()
    spec["ontology"]["nodes"].append(
        {"label": "Yard", "properties": [{"name": "yard_id", "type": "string"}]}
    )
    spec["sync"]["endpoints"].append(
        {"path": "/v1/sync/yards", "targetnode": "Yard", "idproperty": "yard_id"}
    )
    depot = resolve_graph_sync_contract(spec, node_label="Depot")
    yard = resolve_graph_sync_contract(spec, node_label="Yard")
    assert depot is not None and depot.ref_namespace == NAMESPACE
    assert yard is not None and yard.ref_namespace is None


def test_the_namespace_does_not_move_the_pinned_contract_digest() -> None:
    """An intent pinned before this check keeps its pin: the id is checked at every send."""
    with_namespace = resolve_graph_sync_contract(_spec(), node_label="Depot")
    without = resolve_graph_sync_contract(_spec(None), node_label="Depot")
    assert with_namespace is not None and without is not None
    assert graph_sync_contract_digest(with_namespace) == graph_sync_contract_digest(without)


def test_the_shipped_plasticos_cartridge_declares_its_facility_namespace() -> None:
    """The declaration is the cartridge's (``domains/plasticos/spec.yaml``), never a literal here."""
    spec = DomainYamlReader(REPO / "domains").load("plasticos").raw_spec
    declared = spec["sync"]["endpoints"][0]["refnamespace"]
    contract = resolve_graph_sync_contract(spec, node_label="Facility")
    assert contract is not None
    assert contract.ref_namespace == declared
    assert graph_ref_defect(f"{declared}:55", declared) is None
    assert graph_ref_defect("55", declared) is not None


# ── the send: the row never reaches Gate ─────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "entity_id",
    [
        "d-1",
        "55",
        "other.namespace:55",
        f"{NAMESPACE}:",
        f"{NAMESPACE}:5 5",
        f"{NAMESPACE}:" + "x" * GRAPH_REF_MAX_LENGTH,
    ],
    ids=[
        "unprefixed",
        "bare-record-id",
        "another-namespace",
        "empty-remainder",
        "whitespace",
        "too-long",
    ],
)
async def test_an_id_outside_the_namespace_is_refused_and_nothing_is_sent(
    tmp_path: Path, entity_id: str
) -> None:
    router = _router(tmp_path, _spec())
    ack, outcomes, execute = await _sync(router, entity_id)
    assert ack is None
    execute.assert_not_awaited()
    assert [(o.kind, o.reason) for o in outcomes] == [
        (GraphSyncOutcomeKind.REFUSED, GRAPH_SYNC_ID_OUTSIDE_REF_NAMESPACE)
    ]


@pytest.mark.asyncio
async def test_a_non_string_id_is_refused_by_its_declared_type_and_nothing_is_sent(
    tmp_path: Path,
) -> None:
    """The non-string boundary of CEG's rule: the id's own declaration refuses it first."""
    router = _router(tmp_path, _spec())
    ack, outcomes, execute = await _sync(router, 55)
    assert ack is None
    execute.assert_not_awaited()
    assert [(o.kind, o.reason) for o in outcomes] == [(GraphSyncOutcomeKind.REFUSED, "row_type")]


@pytest.mark.asyncio
async def test_an_identity_only_row_keeps_its_own_refusal(tmp_path: Path) -> None:
    """An earlier local refusal keeps its reason; nothing is sent either way."""
    router = _router(tmp_path, _spec())
    ack, outcomes, execute = await _sync(router, "d-1", fields={})
    assert ack is None
    execute.assert_not_awaited()
    assert [(o.kind, o.reason) for o in outcomes] == [
        (GraphSyncOutcomeKind.REFUSED, GRAPH_SYNC_IDENTITY_ONLY_ROW)
    ]


@pytest.mark.asyncio
async def test_the_refusal_leaves_a_live_tenant_live(tmp_path: Path) -> None:
    """Nothing was sent, so no answer re-decides the tenant's two-writer liveness."""
    router = _router(tmp_path, _spec())
    epoch = router.contract_epoch(TENANT)
    await _sync(router, "d-1")
    assert router.contract_live(TENANT)
    assert router.contract_epoch(TENANT) == epoch


@pytest.mark.asyncio
async def test_a_graph_ref_in_the_namespace_is_sent_as_today(tmp_path: Path) -> None:
    router = _router(tmp_path, _spec())
    ack, outcomes, execute = await _sync(router, f"{NAMESPACE}:55")
    assert ack is not None and ack["synced_count"] == 1
    assert execute.await_count == 1
    payload = execute.await_args.kwargs["payload"]
    assert payload == {
        "entity_type": "depots",
        "batch": [{"depot_id": f"{NAMESPACE}:55", "capacity": 2.5}],
    }
    assert outcomes[-1].kind is GraphSyncOutcomeKind.ACKNOWLEDGED


@pytest.mark.asyncio
@pytest.mark.parametrize("entity_id", ["d-1", "55", "other.namespace:55", "has space"])
async def test_an_endpoint_without_a_namespace_is_unconstrained(
    tmp_path: Path, entity_id: str
) -> None:
    router = _router(tmp_path, _spec(None))
    ack, outcomes, execute = await _sync(router, entity_id)
    assert ack is not None
    assert execute.await_args.kwargs["payload"]["batch"] == [
        {"depot_id": entity_id, "capacity": 2.5}
    ]
    assert outcomes[-1].kind is GraphSyncOutcomeKind.ACKNOWLEDGED


# ── an unproven tenant: the two-writer guard keeps its place (lane L5-GUARD) ──


@pytest.mark.asyncio
async def test_an_unproven_tenant_is_probed_and_the_row_still_never_reaches_gate(
    tmp_path: Path,
) -> None:
    """The probe ``[{}]`` proves the tenant live; the row it cleared is refused at the send."""
    router = _router(tmp_path, _spec(), live=False)
    ack, outcomes, execute = await _sync(router, "d-1", answers=[PROBE_LIVE(TENANT)])
    assert ack is None
    assert _batches(execute) == [[{}]], "only the probe reached Gate, never the row"
    assert [(o.kind, o.reason) for o in outcomes] == [
        (GraphSyncOutcomeKind.REFUSED, GRAPH_SYNC_ID_OUTSIDE_REF_NAMESPACE)
    ]


@pytest.mark.asyncio
async def test_an_unproven_tenants_intent_is_deferred_first_then_refused_once_live(
    tmp_path: Path,
) -> None:
    """Unknown is never live: the deferral comes first, and the replay never sends the row."""
    router = _router(tmp_path, _spec(), live=False)
    _, outcomes, execute = await _sync(router, "d-1", answers=[PROBE_FLAGS_OFF(TENANT)])
    assert _batches(execute) == [[{}]]
    assert [(o.kind, o.reason) for o in outcomes] == [
        (GraphSyncOutcomeKind.DEFERRED, GRAPH_SYNC_CONTRACT_UNPROVEN)
    ]
    make_contract_live(router, TENANT)
    _, replayed, execute = await _sync(router, "d-1")
    execute.assert_not_awaited()
    assert [(o.kind, o.reason) for o in replayed] == [
        (GraphSyncOutcomeKind.REFUSED, GRAPH_SYNC_ID_OUTSIDE_REF_NAMESPACE)
    ]

"""Tier-2 contract: an empty field set writes nothing to the graph (EMPTY-CONVERGE).

Contract: docs/contracts/data/graph_sync_intents.md *Empty field set*. The value
definition, both parts of the rule (no intent from converge; no identity-only
row from the router) and their signals are pinned here against the code and
the PlasticOS spec the app loads.
"""

from __future__ import annotations

import ast
import importlib
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from app.engines import handlers, packet_router
from app.engines.domain_yaml_reader import DomainYamlReader
from app.engines.packet_router import (
    GraphSyncOutcome,
    GraphSyncOutcomeKind,
    PacketRouter,
    carries_row_values,
    resolve_graph_sync_contract,
)

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[3]
DOC = REPO / "docs" / "contracts" / "data" / "graph_sync_intents.md"
HEADING = "### Empty field set (EMPTY-CONVERGE)"


def _section() -> str:
    text = DOC.read_text(encoding="utf-8")
    assert HEADING in text
    body = text.split(HEADING, 1)[1]
    return body.split("\n## ", 1)[0].split("\n### ", 1)[0]


def _plasticos() -> dict[str, Any]:
    return DomainYamlReader(REPO / "domains").load("plasticos").raw_spec


def test_the_contract_states_both_parts_and_their_signals() -> None:
    section = _section()
    assert "records **no intent** for a field set" in section
    assert "never sends a row that carries nothing but the identity" in section
    assert "`eie_graph_write_skipped_total`" in section
    assert "`graph_sync_refused_identity_only_row`" in section
    assert "No legitimate identity-only" in section
    assert "C-13 lockstep" in section


def test_the_code_reasons_are_the_documented_reasons() -> None:
    assert handlers.NO_FIELDS_TO_WRITE == "no_fields_to_write"
    assert packet_router.GRAPH_SYNC_IDENTITY_ONLY_ROW == "identity_only_row"
    section = _section()
    assert f"`{handlers.NO_FIELDS_TO_WRITE}`" in section
    assert f"`{packet_router.GRAPH_SYNC_IDENTITY_ONLY_ROW}`" in section


@pytest.mark.parametrize(
    ("fields", "carries"),
    [
        ({}, False),
        ({"line_provenance": "enriched"}, False),
        ({"facility_id": "fac-1", "sync_version": 3}, False),
        ({"eie:companion_state": {"name": None}}, False),
        ({"name": "Acme"}, True),
        ({"name": None}, True),
        ({"processed_polymers": []}, True),
        ({"line_provenance": "enriched", "processed_polymers": [{"line_id": "l-1"}]}, True),
    ],
)
def test_a_value_is_anything_beyond_the_identity_and_its_metadata(
    fields: dict[str, Any], carries: bool
) -> None:
    contract = resolve_graph_sync_contract(_plasticos(), node_label="Facility")
    assert contract is not None and contract.id_property == "facility_id"
    assert carries_row_values(fields, contract) is carries


def test_converge_records_no_intent_for_an_empty_field_set() -> None:
    with patch.object(handlers, "_GRAPH_WRITE_SKIPPED") as counter:
        assert handlers._no_fields_to_write("plasticos", "fac-1", {}, _plasticos(), "Facility")
        assert not handlers._no_fields_to_write(
            "plasticos", "fac-1", {"name": "Acme"}, _plasticos(), "Facility"
        )
    counter.add.assert_called_once_with(
        1, {"tenant": "plasticos", "reason": handlers.NO_FIELDS_TO_WRITE}
    )


@pytest.mark.parametrize(
    "held",
    [
        {"eie:extension_held": {"fleet_size": {"fleet_size": 12}}},
        {"eie:line_extension_held": {"processed_polymers": ["grade_hint"]}},
    ],
)
def test_held_extension_values_keep_their_intent(held: dict[str, Any]) -> None:
    """Held values live only in the intent (pg_store.extension_history): it is recorded."""
    fields = {"line_provenance": "enriched", **held}
    assert not carries_row_values(fields, None)  # the row is still the identity alone
    with patch.object(handlers, "_GRAPH_WRITE_SKIPPED") as counter:
        assert not handlers._no_fields_to_write(
            "plasticos", "fac-1", fields, _plasticos(), "Facility"
        )
        assert (
            handlers._writable_graph_fields("plasticos", "fac-1", fields, _plasticos(), "Facility")
            == fields
        )
    counter.add.assert_not_called()


async def test_the_router_refuses_an_identity_only_row_before_the_probe() -> None:
    router = PacketRouter(
        gate_url="https://gate-node:8080", domain_reader=DomainYamlReader(REPO / "domains")
    )
    outcomes: list[GraphSyncOutcome] = []
    with patch.object(router._client, "execute", new_callable=AsyncMock) as execute:
        result = await router.notify_graph_sync(
            tenant_id="plasticos",
            # A PlasticOS Facility id is the graph ref its endpoint's refnamespace declares.
            entity_id="res.partner:1",
            fields={"line_provenance": "enriched"},
            node_label="Facility",
            on_outcome=outcomes.append,
        )
    assert result is None
    execute.assert_not_awaited()  # no probe, no row
    assert [(o.kind, o.reason) for o in outcomes] == [
        (GraphSyncOutcomeKind.REFUSED, packet_router.GRAPH_SYNC_IDENTITY_ONLY_ROW)
    ]


# ── the single choke point (master ruling EMPTY-CONVERGE-TESTS (b)) ──────────

APP = REPO / "app"
#: Every function that puts a graph ``sync`` packet on the wire, and what it sends.
GRAPH_SYNC_SENDS = {
    "probe_graph_sync_contract": "the probe, batch [{}]: no id, never an entity row",
    "notify_graph_sync": "every entity row: guarded",
    "_send_relationship": "one relationship row (_relationship_sync_row), never an entity row",
}


def _functions(tree: ast.AST) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    return [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


def _action(call: ast.Call, module: str) -> object:
    """The action a route call names: a literal, or a module constant resolved by import."""
    action = call.args[1]
    if isinstance(action, ast.Constant):
        return action.value
    if isinstance(action, ast.Name):
        resolved = getattr(importlib.import_module(module), action.id, None)
        if isinstance(resolved, str):
            return resolved
    return None


def _sync_sends() -> dict[str, list[int]]:
    """``function -> [line]`` of every ``route(..., "sync", ...)`` call in app/."""
    found: dict[str, list[int]] = {}
    for path in sorted(APP.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        module = ".".join(path.relative_to(REPO).with_suffix("").parts)
        for fn in _functions(tree):
            for call in ast.walk(fn):
                if not (
                    isinstance(call, ast.Call)
                    and isinstance(call.func, ast.Attribute)
                    and call.func.attr in {"route", "route_fire_and_forget"}
                    and len(call.args) > 1
                ):
                    continue
                action = _action(call, module)
                if action == "sync":
                    found.setdefault(fn.name, []).append(call.lineno)
                elif action is None:
                    # A forwarded action: only the fire-and-forget wrapper (its
                    # nested _safe_route) does it, and no caller passes it "sync".
                    assert fn.name in {"route_fire_and_forget", "_safe_route"}, (
                        f"{path}:{call.lineno} routes an unresolved action"
                    )
    # The nested _safe_route is walked from its enclosing method too.
    return {name: sorted(set(lines)) for name, lines in found.items()}


def test_every_graph_sync_send_is_known_and_entity_rows_have_one() -> None:
    sends = _sync_sends()
    assert set(sends) == set(GRAPH_SYNC_SENDS), sends
    assert all(len(lines) == 1 for lines in sends.values()), sends


def test_no_other_door_puts_a_sync_packet_on_the_wire() -> None:
    from tests.compliance.test_module_reachability import STAGED_ARTIFACTS

    keyword_senders: set[str] = set()
    for path in sorted(APP.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        module = ".".join(path.relative_to(REPO).with_suffix("").parts)
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call):
                continue
            name = (
                call.func.attr
                if isinstance(call.func, ast.Attribute)
                else getattr(call.func, "id", None)
            )
            # build_graph_sync_packet: defined, never called.
            assert name != "build_graph_sync_packet", f"{path}:{call.lineno}"
            if name == "route_fire_and_forget":
                assert not any(
                    isinstance(a, ast.Constant) and a.value == "sync" for a in call.args
                ), f"{path}:{call.lineno}"
            if any(
                k.arg == "action" and isinstance(k.value, ast.Constant) and k.value.value == "sync"
                for k in call.keywords
            ):
                keyword_senders.add(module)
    # The staged client builds a sync request but has no reachable method (EIE-006).
    assert keyword_senders <= {"app.engines.graph_sync_client"}
    assert "app.engines.graph_sync_client" in STAGED_ARTIFACTS


def test_the_guard_precedes_the_probe_and_the_send_in_notify_graph_sync() -> None:
    tree = ast.parse((APP / "engines" / "packet_router.py").read_text(encoding="utf-8"))
    (fn,) = [f for f in _functions(tree) if f.name == "notify_graph_sync"]
    guards = sorted(
        n.lineno
        for n in ast.walk(fn)
        if isinstance(n, ast.If)
        and isinstance(n.test, ast.Attribute)
        and n.test.attr == "identity_only"
    )
    probe = min(
        n.lineno
        for n in ast.walk(fn)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and n.func.attr == "probe_graph_sync_contract"
    )
    send = min(
        n.lineno
        for n in ast.walk(fn)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "route"
    )
    assert len(guards) == 2, guards
    assert guards[0] < probe < send
    assert guards[1] < send

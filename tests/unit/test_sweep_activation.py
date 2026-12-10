"""L1 sweep activation: acceptance S01, S02, S04, S06, S07, S08 and the seam checks.

Lane spec: docs/campaigns/eie-capability-realization-12-02-26/lanes/L1_SWEEP_ACTIVATION.md.
Contract: docs/contracts/enrichment-sweep.md.

The doubles are the ones `test_enrichment_sweep` already uses (an in-memory store
with PostgreSQL's ledger semantics, a CEG double, a converge double). Where a
case is about the production wiring, the real `_gate_assess` runs and only the
PacketRouter under it is replaced, so the action and target EIE sends to Gate
are the ones observed, never assumed.
"""

from __future__ import annotations

import ast
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from app.core.config import get_settings
from app.engines import sweep_handlers
from app.engines.enrichment_sweep import (
    ASSESS_ACTION,
    SweepRefusedError,
    reservation_estimate,
)
from app.engines.packet_router import NodeOperationFailedError, NodeTarget
from app.main import (
    ADVERTISED_ACTIONS,
    OBSERVED_ASSOCIATION_INGEST_ACTIONS,
    RUNTIME_ALLOWED_ACTIONS,
    SWEEP_ACTIONS,
    advertised_actions,
    build_node_registration,
)
from app.services.sweep_store import COMPLETED
from tests.unit.test_enrichment_sweep import (
    FIELDS,
    NOW,
    READER,
    TENANT,
    Converge,
    Graph,
    MemoryStore,
    _env,  # noqa: F401 -- the autouse settings fixture (flag on, $1.00 per converge)
    candidates,
    fetch_all,
    healthy,
    sweep,
    wire,
)

REPO = Path(__file__).resolve().parents[2]
SWEEP_MODULES = (
    REPO / "app/engines/sweep_handlers.py",
    REPO / "app/engines/enrichment_sweep.py",
    REPO / "app/services/sweep_store.py",
)
# The registration EIE sent before the sweep existed (contract section 2).
CONVERGE_ONLY = ("converge", "graph-inference-result", "enrich", "enrich-and-sync")


class CountingStore(MemoryStore):
    """MemoryStore that records every reservation request."""

    def __init__(self) -> None:
        super().__init__()
        self.reservations: list[tuple[str, date, Decimal]] = []

    async def reserve(self, tenant_id: str, day: date, amount: Decimal, cap: Decimal) -> bool:
        self.reservations.append((tenant_id, day, amount))
        return await super().reserve(tenant_id, day, amount, cap)


@contextmanager
def _flag(value: str) -> Iterator[None]:
    """The sweep flag set, the observed-association ingest flag unset (its default)."""
    with patch.dict(os.environ, {"L9_ENRICHMENT_SWEEP_ENABLED": value}):
        os.environ.pop("L9_OBSERVED_ASSOCIATION_INGEST_ENABLED", None)
        yield


# ── S01 / S02: flag off ────────────────────────────────────────────────────


async def test_s01_flag_off_both_actions_reply_disabled_and_nothing_runs() -> None:
    store, graph, converge = CountingStore(), Graph(), Converge()
    wire(store, graph, converge)
    with _flag("false"):
        get_settings.cache_clear()
        codes = []
        for call, payload in (
            (
                sweep_handlers.handle_enrichment_sweep,
                {"candidates": candidates(1), "daily_budget_usd": 1, "idempotency_key": "s01"},
            ),
            (sweep_handlers.handle_enrichment_sweep_results, {"sweep_id": "s01"}),
        ):
            with pytest.raises(SweepRefusedError) as refused:
                await call(TENANT, payload)
            codes.append(refused.value.code)
    assert codes == ["disabled", "disabled"]
    assert graph.calls == [] and converge.bodies == [] and store.reservations == []
    assert store.sweeps == {}


def test_s01_flag_off_advertises_neither_action_and_converge_stays_registered() -> None:
    from app.engines.handlers import get_handler_map

    with _flag("false"):
        get_settings.cache_clear()
        advertised = advertised_actions(get_settings())
    assert not set(SWEEP_ACTIONS) & set(advertised)
    assert "converge" in advertised
    handlers = get_handler_map()
    assert not set(OBSERVED_ASSOCIATION_INGEST_ACTIONS) & set(advertised)
    # Registration is unconditional; only advertisement follows the flag.
    for action in ("converge", *SWEEP_ACTIONS, *OBSERVED_ASSOCIATION_INGEST_ACTIONS):
        assert action in handlers
        assert action in RUNTIME_ALLOWED_ACTIONS


def test_s02_flag_off_registration_is_exactly_the_converge_only_set() -> None:
    with _flag("false"):
        get_settings.cache_clear()
        registration = build_node_registration(get_settings())
    assert tuple(registration.supported_actions) == CONVERGE_ONLY


def test_s02_flag_on_registration_adds_exactly_the_sweep_pair() -> None:
    with _flag("true"):
        get_settings.cache_clear()
        registration = build_node_registration(get_settings())
    # The observed-association ingest action has its own flag (off here).
    assert tuple(registration.supported_actions) == (*CONVERGE_ONLY, *SWEEP_ACTIONS)
    assert set(registration.supported_actions) - set(CONVERGE_ONLY) == set(SWEEP_ACTIONS)
    # advertised ⊆ implemented ⊆ runtime_allowed
    assert set(registration.supported_actions) <= set(RUNTIME_ALLOWED_ACTIONS)


def test_s02_both_flags_on_registration_is_every_advertised_action() -> None:
    with patch.dict(
        os.environ,
        {"L9_ENRICHMENT_SWEEP_ENABLED": "true", "L9_OBSERVED_ASSOCIATION_INGEST_ENABLED": "true"},
    ):
        get_settings.cache_clear()
        registration = build_node_registration(get_settings())
    get_settings.cache_clear()
    assert tuple(registration.supported_actions) == ADVERTISED_ACTIONS
    assert set(registration.supported_actions) - set(CONVERGE_ONLY) == set(SWEEP_ACTIONS) | set(
        OBSERVED_ASSOCIATION_INGEST_ACTIONS
    )
    assert set(registration.supported_actions) <= set(RUNTIME_ALLOWED_ACTIONS)


def test_the_ingest_flag_alone_adds_exactly_the_ingest_action() -> None:
    with patch.dict(
        os.environ,
        {"L9_ENRICHMENT_SWEEP_ENABLED": "false", "L9_OBSERVED_ASSOCIATION_INGEST_ENABLED": "true"},
    ):
        get_settings.cache_clear()
        registration = build_node_registration(get_settings())
    get_settings.cache_clear()
    assert OBSERVED_ASSOCIATION_INGEST_ACTIONS == ("observed-association-ingest",)
    assert tuple(registration.supported_actions) == (
        *CONVERGE_ONLY,
        *OBSERVED_ASSOCIATION_INGEST_ACTIONS,
    )


def test_the_sweep_flag_never_advertises_observed_association_ingest() -> None:
    with _flag("true"):
        get_settings.cache_clear()
        advertised = advertised_actions(get_settings())
    get_settings.cache_clear()
    assert not set(OBSERVED_ASSOCIATION_INGEST_ACTIONS) & set(advertised)


def test_s01_the_code_default_stays_off() -> None:
    env = {k: v for k, v in os.environ.items() if k != "L9_ENRICHMENT_SWEEP_ENABLED"}
    with patch.dict(os.environ, env, clear=True):
        get_settings.cache_clear()
        assert get_settings().l9_enrichment_sweep_enabled is False


# ── S04: not ready means no converge ───────────────────────────────────────


def _no_gaps(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "entities": [
            healthy(e["entity_id"], gaps=[], targets=[], score=0.95) for e in payload["entities"]
        ]
    }


def _absent(payload: dict[str, Any]) -> dict[str, Any]:
    return {"entities": []}


@pytest.mark.parametrize(
    ("reply", "reason"),
    [(_no_gaps, "no_readiness_gaps"), (_absent, "readiness_absent")],
    ids=["no-gap", "absent-entity"],
)
async def test_s04_not_ready_candidates_are_skipped_with_zero_converge(
    reply: Any, reason: str
) -> None:
    store, converge = CountingStore(), Converge()
    wire(store, Graph(reply), converge)
    out = await sweep(3, budget=50, key=f"s04-{reason}")
    page = await fetch_all(out["sweep_id"])
    assert converge.bodies == []
    assert store.reservations == []
    assert page["state"] == COMPLETED
    assert page["results"] == []
    assert {s["reason"] for s in page["skipped"]} == {reason}
    assert page["stats"][reason] == 3
    assert page["stats"]["enriched"] == 0


# ── CEG failure is a named skip, never silent zero enrichment ──────────────


@dataclass
class _Router:
    """The one PacketRouter, replaced: records every route and answers or fails."""

    reply: Any = None
    fails: Exception | None = None

    def __post_init__(self) -> None:
        self.routes: list[tuple[Any, str, str, str | None]] = []

    async def route(
        self,
        target: Any,
        action: str,
        tenant: str,
        payload: dict[str, Any],
        *,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        self.routes.append((target, action, tenant, idempotency_key))
        if self.fails is not None:
            raise self.fails
        return self.reply(payload) if callable(self.reply) else self.reply


def _wire_production_assess(store: MemoryStore, converge: Converge) -> None:
    """Production `_gate_assess` (assess=None); only the store and converge are doubles."""
    sweep_handlers.init_sweep(
        reader=READER, store=store, assess=None, converge=converge, clock=lambda: NOW
    )


async def test_a_ceg_failure_packet_is_readiness_failed_in_the_results() -> None:
    store, converge = CountingStore(), Converge()
    router = _Router(fails=NodeOperationFailedError("Gate-routed 'health-assess' answered failure"))
    _wire_production_assess(store, converge)
    with patch("app.engines.packet_router.get_router", return_value=router):
        out = await sweep(2, budget=50, key="ceg-refused")
    page = await fetch_all(out["sweep_id"])
    assert [r[1] for r in router.routes] == [ASSESS_ACTION]
    assert {s["reason"] for s in page["skipped"]} == {"readiness_failed"}
    assert page["stats"]["readiness_failed"] == 2
    assert converge.bodies == [] and store.reservations == []


async def test_the_production_assess_sends_only_health_assess_to_the_graph_node() -> None:
    store, converge = CountingStore(), Converge()
    router = _Router(reply=_gaps)
    _wire_production_assess(store, converge)
    with patch("app.engines.packet_router.get_router", return_value=router):
        out = await sweep(2, budget=50, key="prod-assess")
    page = await fetch_all(out["sweep_id"])
    assert {(r[0], r[1], r[2]) for r in router.routes} == {
        (NodeTarget.GRAPH, ASSESS_ACTION, TENANT)
    }
    assert all(r[3] and r[3].startswith(f"{out['sweep_id']}:assess:") for r in router.routes)
    assert page["stats"]["enriched"] == 2 == len(converge.bodies)


def _gaps(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "entities": [
            healthy(e["entity_id"], gaps=[FIELDS[-1]], targets=[], score=0.4)
            for e in payload["entities"]
        ]
    }


# ── S06: replay ────────────────────────────────────────────────────────────


async def test_s06_replay_returns_the_original_answer_with_no_new_reservation() -> None:
    store, converge = CountingStore(), Converge()
    wire(store, Graph(), converge)
    first = await sweep(2, budget=50, key="s06")
    reserved = list(store.reservations)
    ledger = dict(store.ledgers)
    # A different body under the same key: the original answer, nothing new.
    replay = await sweep(4, budget=1, key="s06")
    assert replay == first
    assert store.reservations == reserved and store.ledgers == ledger
    assert len(converge.bodies) == 2


# ── S07: unknown spend charges the reservation ─────────────────────────────


class _Tokens(Converge):
    def __init__(self, tokens: Any, *, present: bool = True) -> None:
        super().__init__()
        self.value, self.present = tokens, present

    async def __call__(self, tenant: str, body: dict[str, Any]) -> dict[str, Any]:
        reply = await super().__call__(tenant, body)
        if self.present:
            reply["tokens_used"] = self.value
        else:
            reply.pop("tokens_used")
        return reply


@pytest.mark.parametrize(
    "converge",
    [_Tokens(None, present=False), _Tokens(None), _Tokens(True), _Tokens(-1), _Tokens("10")],
    ids=["absent", "null", "bool", "negative", "string"],
)
async def test_s07_a_reply_without_valid_tokens_used_charges_the_reservation(
    converge: _Tokens,
) -> None:
    store = CountingStore()
    wire(store, Graph(), converge)
    with patch.dict(os.environ, {"MAX_BUDGET_TOKENS": "2000"}):  # reservation = $2.00
        get_settings.cache_clear()
        estimate = reservation_estimate(get_settings())
        out = await sweep(1, budget=50, key="s07")
    page = await fetch_all(out["sweep_id"])
    ledger = store.ledgers[(TENANT, NOW.date())]
    assert estimate == Decimal("2.000000")
    assert ledger.spent_usd == estimate and ledger.reserved_usd == 0
    assert page["budget"]["spent_usd"] == float(estimate)


async def test_s07_a_valid_tokens_used_charges_only_what_was_spent() -> None:
    store = CountingStore()
    wire(store, Graph(), _Tokens(250))
    out = await sweep(1, budget=50, key="s07-valid")
    await fetch_all(out["sweep_id"])
    assert store.ledgers[(TENANT, NOW.date())].spent_usd == Decimal("0.25")


# ── S08: partial failure is never counted completed ────────────────────────


class _Mixed(Converge):
    """completed, degraded, raises, failed -- in candidate order."""

    async def __call__(self, tenant: str, body: dict[str, Any]) -> dict[str, Any]:
        reply = await super().__call__(tenant, body)
        n = len(self.bodies) - 1
        if n == 2:
            raise RuntimeError("converge crashed")
        reply["state"] = ("completed", "degraded", None, "failed")[n]
        return reply


async def test_s08_a_partial_failure_counts_only_completed_replies_as_enriched() -> None:
    wire(CountingStore(), Graph(), _Mixed())
    out = await sweep(4, budget=50, key="s08")
    page = await fetch_all(out["sweep_id"])
    assert page["state"] == COMPLETED
    assert page["stats"]["enriched"] == 1
    assert page["stats"]["converge_state_degraded"] == 1
    assert page["stats"]["converge_state_failed"] == 1
    assert page["stats"]["converge_failed"] == 1
    assert [s["reason"] for s in page["skipped"]] == ["converge_failed"]
    assert len(page["results"]) == 3


async def test_s08_a_stale_sweep_is_closed_and_its_unhandled_candidates_fail() -> None:
    store = CountingStore()
    wire(store, Graph(), Converge())
    record_id = "s08-stale"
    from app.services.sweep_store import RUNNING, SweepRecord

    store.sweeps[record_id] = SweepRecord(
        sweep_id=record_id,
        tenant_id=TENANT,
        idempotency_key=record_id,
        day=NOW.date(),
        effective_budget_usd=Decimal(5),
        candidates=tuple(candidates(2)),
        state=RUNNING,
    )
    store.stale.add(record_id)
    assert await sweep_handlers.close_stale_sweeps() == [record_id]
    closed = store.sweeps[record_id]
    assert closed.state == COMPLETED
    assert closed.stats.get("enriched", 0) == 0
    assert {s["reason"] for s in closed.skipped} == {"sweep_failed"}


# ── Seams: no CRM mutation, F4 ─────────────────────────────────────────────


def _imports_and_names(path: Path) -> tuple[set[str], set[str]]:
    tree = ast.parse(path.read_text())
    modules: set[str] = set()
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            modules.add(("." * node.level) + (node.module or ""))
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.Import):
            modules.update(a.name for a in node.names)
        elif isinstance(node, ast.Name | ast.Attribute):
            names.add(node.id if isinstance(node, ast.Name) else node.attr)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            names.add(node.value)
    return modules, names


_CRM = ("writeback", "odoo", "crm", "salesforce", "hubspot")


@pytest.mark.parametrize("path", SWEEP_MODULES, ids=lambda p: p.name)
def test_no_crm_mutation_path_is_reachable_from_the_sweep(path: Path) -> None:
    modules, names = _imports_and_names(path)
    text = " ".join(sorted(modules | names)).lower()
    assert not [word for word in _CRM if word in text]


def test_the_sweep_handlers_reach_only_health_assess_and_canonical_converge() -> None:
    modules, names = _imports_and_names(REPO / "app/engines/sweep_handlers.py")
    # Lazy imports: the one router (for health-assess) and the canonical converge.
    assert ".packet_router" in modules and ".handlers" in modules
    assert "handle_converge" in names
    routed = {n for n in names if n in RUNTIME_ALLOWED_ACTIONS}
    assert routed <= {"converge"}, routed


def test_graph_return_never_starts_a_converge_sweep_or_provider_call() -> None:
    """F4: graph-return intake retains outputs; it starts nothing."""
    modules, names = _imports_and_names(REPO / "app/services/graph_return_channel.py")
    started = {
        "handle_converge",
        "handle_enrichment_sweep",
        "SweepRunner",
        "enrich_entity",
        "run_convergence",
    }
    assert not names & started
    assert not {m for m in modules if "sweep" in m or m.endswith("handlers")}

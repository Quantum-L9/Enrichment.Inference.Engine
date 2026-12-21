"""Enrichment sweep: budget, readiness fail-closed, batching, results, flag.

docs/contracts/enrichment-sweep.md. The graph engine (through Gate), the
converge path and the database are replaced by in-process doubles; the
cartridge reader, request validation, ranking, budget arithmetic and the v2
converge resolution of the bodies the sweep builds are real.

The cartridge is the existing test-only fixture under tests/fixtures/cartridges.
Its tenant id, node labels and field names are read from it, never spelled here.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from sqlalchemy import UniqueConstraint

from app.core.config import get_settings
from app.engines import sweep_handlers
from app.engines.converge_request_v2 import resolve_converge_request_v2
from app.engines.domain_yaml_reader import DomainYamlReader
from app.engines.enrichment_sweep import (
    ASSESS_BATCH_LIMIT,
    SweepRefusedError,
    assessment_payload,
    converge_idempotency_key,
    effective_budget,
    focused_targets,
    parse_assessment,
    rank,
)
from app.engines.packet_router import NodeUnreachableError
from app.engines.spec_types import node_properties
from app.services.pg_models import (
    EnrichmentSweepRecord,
    EnrichmentSweepResult,
    SweepBudgetLedger,
)
from app.services.sweep_store import (
    COMPLETED,
    LedgerState,
    SweepRecord,
    SweepResultRow,
    interrupted_progress,
)

REPO = Path(__file__).resolve().parents[2]
CARTRIDGES = REPO / "tests/fixtures/cartridges"
TENANT = sorted(p.name for p in CARTRIDGES.iterdir() if (p / "spec.yaml").exists())[0]
READER = DomainYamlReader(CARTRIDGES)
CONFIG = READER.load(TENANT)
NODE = sorted(CONFIG.node_schemas)[0]
FIELDS = [p["name"] for p in node_properties(CONFIG.raw_spec, NODE) or []]
NOW = datetime(2026, 11, 15, 9, 0, tzinfo=UTC)

# One converge reserves max_budget_tokens * rate / 1000 = $1.00.
_ENV = {
    "PERPLEXITY_API_KEY": "test-key",
    "API_SECRET_KEY": "test-secret-key-32-chars-long!!",
    "KB_DIR": "./kb",
    "L9_ENRICHMENT_SWEEP_ENABLED": "true",
    "MAX_BUDGET_TOKENS": "1000",
    "TOKEN_RATE_USD_PER_1K": "1.0",
    "L9_SWEEP_MAX_DAILY_BUDGET_USD": "100",
    "L9_SWEEP_MAX_CANDIDATES_PER_REQUEST": "500",
}


@pytest.fixture(autouse=True)
def _env() -> Iterator[None]:
    with patch.dict(os.environ, _ENV):
        get_settings.cache_clear()
        try:
            yield
        finally:
            get_settings.cache_clear()


# ── Doubles ────────────────────────────────────────────────────────────────


class MemoryStore:
    """SweepStore with PostgreSQL's ledger semantics, held in memory."""

    def __init__(self) -> None:
        self.sweeps: dict[str, SweepRecord] = {}
        self.results: dict[str, list[SweepResultRow]] = {}
        self.ledgers: dict[tuple[str, date], LedgerState] = {}
        self.fail_ledger = False
        self.stale: set[str] = set()

    async def create_sweep(self, record: SweepRecord) -> tuple[SweepRecord, bool]:
        for existing in self.sweeps.values():
            if (existing.tenant_id, existing.idempotency_key) == (
                record.tenant_id,
                record.idempotency_key,
            ):
                return existing, False
        self.sweeps[record.sweep_id] = record
        return record, True

    async def get_sweep(self, tenant_id: str, sweep_id: str) -> SweepRecord | None:
        record = self.sweeps.get(sweep_id)
        return record if record is not None and record.tenant_id == tenant_id else None

    async def reserve(self, tenant_id: str, day: date, amount: Decimal, cap: Decimal) -> bool:
        if self.fail_ledger:
            raise ConnectionError("ledger down")
        state = self.ledgers.get((tenant_id, day), LedgerState(Decimal(0), Decimal(0)))
        if state.spent_usd + state.reserved_usd + amount > cap:
            return False
        self.ledgers[(tenant_id, day)] = LedgerState(state.spent_usd, state.reserved_usd + amount)
        return True

    async def settle(self, tenant_id: str, day: date, reserved: Decimal, actual: Decimal) -> None:
        state = self.ledgers[(tenant_id, day)]
        self.ledgers[(tenant_id, day)] = LedgerState(
            state.spent_usd + actual, state.reserved_usd - reserved
        )

    async def ledger(self, tenant_id: str, day: date) -> LedgerState:
        return self.ledgers.get((tenant_id, day), LedgerState(Decimal(0), Decimal(0)))

    async def add_result(
        self, sweep_id: str, seq: int, entity_id: str, response: dict[str, Any], cost: Decimal
    ) -> None:
        self.results.setdefault(sweep_id, []).append(SweepResultRow(seq, entity_id, response))

    async def save_progress(
        self,
        sweep_id: str,
        skipped: Any,
        stats: dict[str, Any],
        *,
        completed_at: datetime | None = None,
    ) -> None:
        record = self.sweeps[sweep_id]
        changes: dict[str, Any] = {"skipped": tuple(skipped), "stats": dict(stats)}
        if completed_at is not None:
            changes.update(state=COMPLETED, completed_at=completed_at)
        self.sweeps[sweep_id] = replace(record, **changes)

    async def results_page(self, sweep_id: str, after_seq: int, limit: int) -> list[SweepResultRow]:
        rows = [r for r in self.results.get(sweep_id, []) if r.seq > after_seq]
        return sorted(rows, key=lambda r: r.seq)[:limit]

    async def purge_expired(self, now: datetime, ttl: timedelta) -> int:
        expired = [
            k
            for k, r in self.sweeps.items()
            if r.completed_at is not None and r.completed_at < now - ttl
        ]
        for key in expired:
            del self.sweeps[key]
            self.results.pop(key, None)
        return len(expired)

    async def close_stale_sweeps(
        self, now: datetime, stale_after: timedelta, exclude: Any = ()
    ) -> list[str]:
        """Closes the running sweeps a test marked stale (`self.stale`)."""
        closed = []
        for sweep_id in sorted(self.stale - set(exclude)):
            record = self.sweeps.get(sweep_id)
            if record is None or record.state == COMPLETED:
                continue
            rows = self.results.get(sweep_id, [])
            handled = {r.entity_id for r in rows}
            skipped, stats = interrupted_progress(record, handled, [r.response for r in rows])
            self.sweeps[sweep_id] = replace(
                record, skipped=tuple(skipped), stats=stats, state=COMPLETED, completed_at=now
            )
            closed.append(sweep_id)
        return closed


def target(name: str, priority: float = 50.0) -> dict[str, Any]:
    """CEG's EnrichmentTarget, as engine/health/field_health.py serialises it."""
    return {
        "field_name": name,
        "priority_score": priority,
        "is_gate_critical": False,
        "unlocks_rules": [],
        "estimated_tokens": 0,
    }


def healthy(entity_id: str, *, gaps: list[str], targets: list[str], score: float) -> dict[str, Any]:
    """One EntityHealthResponse in CEG's real shape: gaps are names, targets objects.

    CEG has no top-level ``entity_id``; the id is ``entity_health.entity_id``.
    """
    return {
        "entity_health": {
            "entity_id": entity_id,
            "critical_gaps": gaps,
            "enrichment_targets": [target(name) for name in targets],
            "readiness_score": score,
            "grade": "C",
            "gate_completeness": 0.5,
            # Fields the sweep must ignore.
            "enrichment_priority": 99,
            "enrichment_dispatch": {"x": 1},
        },
        "upgrade_prompt": "ignored",
    }


class Graph:
    """CEG health_batch_assess double: every candidate has one critical gap."""

    def __init__(self, reply: Any = None, *, raises: Exception | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.reply = reply
        self.raises = raises

    async def __call__(self, tenant: str, payload: dict[str, Any], key: str) -> dict[str, Any]:
        self.calls.append(payload)
        if self.raises is not None:
            raise self.raises
        if self.reply is not None:
            return self.reply(payload) if callable(self.reply) else self.reply
        # CEG's BatchHealthReport has no `status` field: a successful batch
        # answer carries none (only the disabled API answers {"status": "disabled"}).
        return {
            "entities": [
                healthy(e["entity_id"], gaps=[FIELDS[-1]], targets=[], score=0.4)
                for e in payload["entities"]
            ],
        }


class Converge:
    """Canonical converge double: answers a v2-shaped body and records the request."""

    def __init__(self, tokens: int = 1000) -> None:
        self.bodies: list[dict[str, Any]] = []
        self.tokens = tokens

    async def __call__(self, tenant: str, body: dict[str, Any]) -> dict[str, Any]:
        self.bodies.append(body)
        return {
            "state": "completed",
            "contract_version": "eie.converge.response/v2",
            "fields": {},
            "field_evidence": {t["field"]: {"status": "unresolved"} for t in body["targets"]},
            "proposals": [],
            "tokens_used": self.tokens,
            "entity_ref": body["entity_id"],
        }


def candidates(n: int) -> list[dict[str, Any]]:
    return [
        {"entity_id": f"rec-{i:04d}", "node_label": NODE, "entity": {"id": f"rec-{i:04d}"}}
        for i in range(n)
    ]


def wire(store: MemoryStore, graph: Graph, converge: Converge) -> None:
    sweep_handlers.init_sweep(
        reader=READER, store=store, assess=graph, converge=converge, clock=lambda: NOW
    )


async def sweep(n: int, budget: float, key: str) -> dict[str, Any]:
    reply = await sweep_handlers.handle_enrichment_sweep(
        TENANT, {"candidates": candidates(n), "daily_budget_usd": budget, "idempotency_key": key}
    )
    await sweep_handlers.wait_for_background_sweeps()
    return reply


async def fetch_all(sweep_id: str) -> dict[str, Any]:
    page = await sweep_handlers.handle_enrichment_sweep_results(TENANT, {"sweep_id": sweep_id})
    results = list(page["results"])
    while page["next_cursor"] is not None:
        page = await sweep_handlers.handle_enrichment_sweep_results(
            TENANT, {"sweep_id": sweep_id, "cursor": page["next_cursor"]}
        )
        results.extend(page["results"])
    return {**page, "results": results}


# ── Budget ─────────────────────────────────────────────────────────────────


async def test_budget_stops_at_cap_and_ledger_persists_across_calls_in_one_day() -> None:
    store, converge = MemoryStore(), Converge(tokens=1000)  # $1.00 each
    wire(store, Graph(), converge)

    first = await sweep(5, budget=2.5, key="day-1-a")
    assert len(converge.bodies) == 2
    page = await fetch_all(first["sweep_id"])
    assert page["budget"] == {"effective_usd": 2.5, "spent_usd": 2.0, "remaining_usd": 0.5}
    assert [s["reason"] for s in page["skipped"]].count("budget_exhausted") == 3

    second = await sweep(5, budget=2.5, key="day-1-b")
    assert len(converge.bodies) == 2, "the day's ledger, not the request, bounds the second sweep"
    page = await fetch_all(second["sweep_id"])
    assert page["results"] == []
    assert {s["reason"] for s in page["skipped"]} == {"budget_exhausted"}


async def test_effective_budget_is_min_of_request_and_deployment_ceiling() -> None:
    assert effective_budget(Decimal("10"), 1.5) == Decimal("1.500000")
    assert effective_budget(Decimal("1.2"), 5.0) == Decimal("1.200000")

    with patch.dict(os.environ, {"L9_SWEEP_MAX_DAILY_BUDGET_USD": "1.5"}):
        get_settings.cache_clear()
        store, converge = MemoryStore(), Converge()
        wire(store, Graph(), converge)
        reply = await sweep(4, budget=10.0, key="ceiling")
        assert len(converge.bodies) == 1
        page = await fetch_all(reply["sweep_id"])
        assert page["budget"]["effective_usd"] == 1.5


async def test_ledger_unavailable_enriches_nothing() -> None:
    store, converge = MemoryStore(), Converge()
    store.fail_ledger = True
    wire(store, Graph(), converge)
    reply = await sweep(3, budget=50, key="ledger-down")
    assert converge.bodies == []
    page = await fetch_all(reply["sweep_id"])
    assert {s["reason"] for s in page["skipped"]} == {"budget_ledger_unavailable"}


async def test_actual_cost_is_recorded_after_each_enrichment() -> None:
    store, converge = MemoryStore(), Converge(tokens=250)  # reserve $1, spend $0.25
    wire(store, Graph(), converge)
    reply = await sweep(2, budget=50, key="actual")
    page = await fetch_all(reply["sweep_id"])
    assert page["budget"]["spent_usd"] == 0.5
    assert store.ledgers[(TENANT, NOW.date())].reserved_usd == 0


# ── Readiness fail-closed ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("graph", "reason"),
    [
        (Graph({"status": "disabled"}), "readiness_disabled"),
        (Graph({"status": "refused", "entities": []}), "readiness_refused"),
        (Graph(raises=NodeUnreachableError("gate down")), "readiness_failed"),
        (Graph({"status": "success", "entities": []}), "readiness_absent"),
        (Graph({"status": "success", "entities": "nope"}), "readiness_malformed"),
    ],
    ids=["disabled", "refused", "failed", "absent", "malformed"],
)
async def test_unassessed_candidates_are_never_enriched(graph: Graph, reason: str) -> None:
    store, converge = MemoryStore(), Converge()
    wire(store, graph, converge)
    reply = await sweep(3, budget=50, key=f"readiness-{reason}")
    assert converge.bodies == []
    page = await fetch_all(reply["sweep_id"])
    assert {s["reason"] for s in page["skipped"]} == {reason}


async def test_candidate_absent_from_reply_is_not_enriched_while_others_are() -> None:
    def reply(payload: dict[str, Any]) -> dict[str, Any]:
        present = payload["entities"][1:]  # CEG truncated the first one
        return {
            "status": "success",
            "total_truncated": 1,
            "entities": [
                healthy(e["entity_id"], gaps=[FIELDS[-1]], targets=[], score=0.3) for e in present
            ],
        }

    store, converge = MemoryStore(), Converge()
    wire(store, Graph(reply), converge)
    out = await sweep(3, budget=50, key="partial")
    assert sorted(b["entity_id"] for b in converge.bodies) == ["rec-0001", "rec-0002"]
    page = await fetch_all(out["sweep_id"])
    assert page["skipped"] == [{"entity_id": "rec-0000", "reason": "readiness_absent"}]


async def test_candidates_without_gaps_are_not_enriched() -> None:
    def reply(payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "entities": [
                healthy(e["entity_id"], gaps=[], targets=[], score=0.9) for e in payload["entities"]
            ]
        }

    store, converge = MemoryStore(), Converge()
    wire(store, Graph(reply), converge)
    out = await sweep(2, budget=50, key="no-gaps")
    assert converge.bodies == []
    assert {s["reason"] for s in (await fetch_all(out["sweep_id"]))["skipped"]} == {
        "no_readiness_gaps"
    }


# ── The readiness request ──────────────────────────────────────────────────


async def test_batch_payload_uses_data_and_omits_domain_and_tier() -> None:
    graph = Graph()
    wire(MemoryStore(), graph, Converge())
    await sweep(2, budget=50, key="payload")
    payload = graph.calls[0]
    assert payload["subaction"] == "health_batch_assess"
    assert payload["max_entities"] == 2
    assert "domain" not in payload and "tier" not in payload
    for entity in payload["entities"]:
        assert set(entity) == {"entity_id", "node_label", "data", "field_confidences"}
        assert "entity_data" not in entity
        assert entity["data"] == {"id": entity["entity_id"]}


async def test_candidates_beyond_the_batch_limit_are_split() -> None:
    graph = Graph()
    wire(MemoryStore(), graph, Converge())
    await sweep(2 * ASSESS_BATCH_LIMIT + 5, budget=0.5, key="batches")
    sizes = [len(call["entities"]) for call in graph.calls]
    assert sizes == [ASSESS_BATCH_LIMIT, ASSESS_BATCH_LIMIT, 5]
    assert all(call["max_entities"] <= ASSESS_BATCH_LIMIT for call in graph.calls)
    with pytest.raises(ValueError, match="at most"):
        assessment_payload(candidates(ASSESS_BATCH_LIMIT + 1))


def test_only_the_named_readiness_fields_are_read() -> None:
    batch = candidates(1)
    found, skipped = parse_assessment(
        {"entities": [healthy("rec-0000", gaps=["a"], targets=["b"], score=0.2)]}, batch, 0
    )
    assert skipped == []
    readiness = found["rec-0000"]
    assert (readiness.critical_gaps, readiness.enrichment_targets) == (("a",), ("b",))
    assert not hasattr(readiness, "enrichment_priority")


def test_ranking_puts_critical_gaps_first_then_ceg_order_then_lower_score() -> None:
    reply = {
        "entities": [
            healthy("a", gaps=[], targets=["x"], score=0.1),
            healthy("b", gaps=["x"], targets=[], score=0.9),
            healthy("c", gaps=["x"], targets=[], score=0.2),
        ]
    }
    batch = [{"entity_id": e} for e in "abc"]
    found, _ = parse_assessment(reply, batch, 0)
    assert [r.entity_id for r in rank(list(found.values()))] == ["b", "c", "a"]

    other_batch, _ = parse_assessment(
        {"entities": [healthy("d", gaps=["x"], targets=[], score=0.5)]}, [{"entity_id": "d"}], 1
    )
    ranked = rank([*found.values(), *other_batch.values()])
    # b and d share CEG position 0 in their batches; the lower score goes first.
    assert [r.entity_id for r in ranked] == ["d", "b", "c", "a"]


# ── Converge requests and results ──────────────────────────────────────────


async def test_converge_gets_a_resolvable_v2_request_and_undeclared_targets_are_dropped() -> None:
    def reply(payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "entities": [
                healthy(
                    e["entity_id"],
                    gaps=[FIELDS[-1], "not_a_declared_field"],
                    targets=[FIELDS[-2], FIELDS[-1]],
                    score=0.4,
                )
                for e in payload["entities"]
            ]
        }

    converge = Converge()
    wire(MemoryStore(), Graph(reply), converge)
    out = await sweep(1, budget=50, key="v2")
    body = converge.bodies[0]
    assert [t["field"] for t in body["targets"]] == [FIELDS[-1], FIELDS[-2]]
    assert body["idempotency_key"] == converge_idempotency_key(out["sweep_id"], "rec-0000")
    resolved = resolve_converge_request_v2(TENANT, body, READER)
    assert resolved is not None and resolved.node == NODE
    page = await fetch_all(out["sweep_id"])
    assert page["stats"]["targets_dropped_undeclared"] == 1


async def test_results_expose_the_converge_body_unchanged() -> None:
    converge = Converge()
    wire(MemoryStore(), Graph(), converge)
    out = await sweep(2, budget=50, key="bodies")
    page = await fetch_all(out["sweep_id"])
    assert page["state"] == "completed"
    expected = [await Converge()(TENANT, body) for body in converge.bodies]
    assert [r["response"] for r in page["results"]] == expected
    assert [r["entity_id"] for r in page["results"]] == [b["entity_id"] for b in converge.bodies]


async def test_same_idempotency_key_returns_the_same_sweep_without_rerunning() -> None:
    converge = Converge()
    wire(MemoryStore(), Graph(), converge)
    first = await sweep(2, budget=50, key="same")
    second = await sweep(2, budget=50, key="same")
    assert first["sweep_id"] == second["sweep_id"]
    assert len(converge.bodies) == 2


async def test_invalid_candidates_are_rejected_and_the_cap_applies() -> None:
    with patch.dict(os.environ, {"L9_SWEEP_MAX_CANDIDATES_PER_REQUEST": "2"}):
        get_settings.cache_clear()
        wire(MemoryStore(), Graph(), Converge())
        rows = [*candidates(3), {"entity_id": "bad", "entity": "x"}]
        rows.append({"entity_id": "rec-0000", "node_label": "UndeclaredNode", "entity": {}})
        reply = await sweep_handlers.handle_enrichment_sweep(
            TENANT, {"candidates": rows, "daily_budget_usd": 5, "idempotency_key": "caps"}
        )
        await sweep_handlers.wait_for_background_sweeps()
    assert reply["accepted"] == ["rec-0000", "rec-0001"]
    assert {r["reason"] for r in reply["rejected"]} == {"candidate_cap_exceeded"}


async def test_sweeps_expire_ttl_after_completion_and_are_deleted_by_the_sweep_action() -> None:
    store = MemoryStore()
    wire(store, Graph(), Converge())
    out = await sweep(1, budget=50, key="ttl")
    later = NOW + timedelta(hours=get_settings().l9_sweep_result_ttl_hours + 1)
    sweep_handlers.init_sweep(
        reader=READER, store=store, assess=Graph(), converge=Converge(), clock=lambda: later
    )
    with pytest.raises(SweepRefusedError) as refused:
        await sweep_handlers.handle_enrichment_sweep_results(TENANT, {"sweep_id": out["sweep_id"]})
    assert refused.value.code == "sweep_not_found"
    assert out["sweep_id"] in store.sweeps, "the read-only results action deletes nothing"
    await sweep(1, budget=50, key="later")
    assert out["sweep_id"] not in store.sweeps


# ── Idempotency and read-only results (CTO directive) ──────────────────────


def _snapshot(store: MemoryStore) -> tuple[Any, ...]:
    return (
        dict(store.sweeps),
        {k: list(v) for k, v in store.results.items()},
        dict(store.ledgers),
    )


async def test_sweep_replay_returns_the_original_answer_without_new_work_or_budget() -> None:
    store, graph, converge = MemoryStore(), Graph(), Converge()
    wire(store, graph, converge)
    rows = [*candidates(2), {"entity_id": "bad", "entity": "x"}]
    body = {"candidates": rows, "daily_budget_usd": 50, "idempotency_key": "replay"}
    first = await sweep_handlers.handle_enrichment_sweep(TENANT, body)
    await sweep_handlers.wait_for_background_sweeps()
    before = (_snapshot(store), len(graph.calls), len(converge.bodies))

    changed = {"candidates": candidates(5), "daily_budget_usd": 1, "idempotency_key": "replay"}
    for replay in (body, changed):
        again = await sweep_handlers.handle_enrichment_sweep(TENANT, replay)
        assert sweep_handlers._background == set(), "a replay starts no work"
        await sweep_handlers.wait_for_background_sweeps()
        assert again == first
    assert (_snapshot(store), len(graph.calls), len(converge.bodies)) == before


async def test_sweep_replay_with_nothing_accepted_keeps_its_original_answer() -> None:
    store = MemoryStore()
    wire(store, Graph(), Converge())
    body = {"candidates": [{"entity_id": "bad"}], "daily_budget_usd": 5, "idempotency_key": "none"}
    first = await sweep_handlers.handle_enrichment_sweep(TENANT, body)
    assert first["accepted"] == [] and first["rejected"]
    other = {"candidates": candidates(1), "daily_budget_usd": 5, "idempotency_key": "none"}
    assert await sweep_handlers.handle_enrichment_sweep(TENANT, other) == first
    assert sweep_handlers._background == set()


async def test_results_are_read_only_and_a_replayed_page_is_the_same_page() -> None:
    store = MemoryStore()
    wire(store, Graph(), Converge())
    with patch.dict(os.environ, {"L9_SWEEP_RESULTS_PAGE_SIZE": "2"}):
        get_settings.cache_clear()
        out = await sweep(3, budget=50, key="pages")
        before = _snapshot(store)
        request = {"sweep_id": out["sweep_id"]}
        first = await sweep_handlers.handle_enrichment_sweep_results(TENANT, request)
        assert await sweep_handlers.handle_enrichment_sweep_results(TENANT, request) == first
        cursor = {"sweep_id": out["sweep_id"], "cursor": first["next_cursor"]}
        second = await sweep_handlers.handle_enrichment_sweep_results(TENANT, cursor)
        assert await sweep_handlers.handle_enrichment_sweep_results(TENANT, cursor) == second
    assert len(first["results"]) == 2 and len(second["results"]) == 1
    assert second["next_cursor"] is None
    assert _snapshot(store) == before
    assert sweep_handlers._background == set()


async def test_results_of_a_running_sweep_never_start_or_resume_it() -> None:
    store, converge = MemoryStore(), Converge()
    wire(store, Graph(), converge)
    record = SweepRecord(
        sweep_id="s" * 32,
        tenant_id=TENANT,
        idempotency_key="interrupted",
        day=NOW.date(),
        effective_budget_usd=Decimal("50"),
        candidates=tuple(candidates(2)),
    )
    await store.create_sweep(record)
    page = await sweep_handlers.handle_enrichment_sweep_results(TENANT, {"sweep_id": "s" * 32})
    assert page["state"] == "running" and page["results"] == []
    assert page["next_cursor"] == "0"
    assert sweep_handlers._background == set() and converge.bodies == []
    with pytest.raises(SweepRefusedError) as refused:
        await sweep_handlers.handle_enrichment_sweep_results(
            TENANT, {"sweep_id": "s" * 32, "idempotency_key": "k"}
        )
    assert refused.value.code == "invalid_request"


# ── Flag ───────────────────────────────────────────────────────────────────


async def test_flag_off_refuses_both_actions() -> None:
    converge, graph = Converge(), Graph()
    wire(MemoryStore(), graph, converge)
    with patch.dict(os.environ, {"L9_ENRICHMENT_SWEEP_ENABLED": "false"}):
        get_settings.cache_clear()
        assert get_settings().l9_enrichment_sweep_enabled is False
        with pytest.raises(SweepRefusedError) as sweep_refused:
            await sweep_handlers.handle_enrichment_sweep(
                TENANT,
                {"candidates": candidates(1), "daily_budget_usd": 1, "idempotency_key": "off"},
            )
        with pytest.raises(SweepRefusedError) as results_refused:
            await sweep_handlers.handle_enrichment_sweep_results(TENANT, {"sweep_id": "x"})
    assert sweep_refused.value.code == results_refused.value.code == "disabled"
    assert graph.calls == [] and converge.bodies == []


def test_flag_is_off_by_default() -> None:
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("L9_ENRICHMENT_SWEEP_ENABLED", None)
        get_settings.cache_clear()
        assert get_settings().l9_enrichment_sweep_enabled is False


def test_both_actions_are_registered_in_lockstep() -> None:
    from app.engines.handlers import get_handler_map
    from app.main import ADVERTISED_ACTIONS, RUNTIME_ALLOWED_ACTIONS

    handlers = get_handler_map()
    for action in ("enrichment-sweep", "enrichment-sweep-results"):
        assert action in ADVERTISED_ACTIONS
        assert action in RUNTIME_ALLOWED_ACTIONS
        assert action in handlers
    # advertised ⊆ implemented ⊆ runtime_allowed
    assert set(ADVERTISED_ACTIONS) <= set(RUNTIME_ALLOWED_ACTIONS)


# ── Persistence shape ──────────────────────────────────────────────────────


def test_ledger_is_one_row_per_tenant_per_day_and_sweeps_are_unique_per_key() -> None:
    assert [c.name for c in SweepBudgetLedger.__table__.primary_key.columns] == [
        "tenant_id",
        "day",
    ]
    uniques = {
        tuple(sorted(col.name for col in c.columns))
        for c in EnrichmentSweepRecord.__table__.constraints
        if isinstance(c, UniqueConstraint)
    }
    assert ("idempotency_key", "tenant_id") in uniques
    result_uniques = {
        tuple(sorted(col.name for col in c.columns))
        for c in EnrichmentSweepResult.__table__.constraints
        if isinstance(c, UniqueConstraint)
    }
    assert ("entity_id", "sweep_id") in result_uniques


def test_migration_creates_the_sweep_tables_after_003() -> None:
    source = (REPO / "migrations/versions/004_enrichment_sweep.py").read_text()
    assert re.search(r'^down_revision = "003"$', source, re.M)
    for table in ("sweep_budget_ledger", "enrichment_sweeps", "enrichment_sweep_results"):
        assert f'"{table}"' in source


# ── Domain-agnostic guard ──────────────────────────────────────────────────

_NEW_MODULES = (
    "app/engines/enrichment_sweep.py",
    "app/engines/sweep_handlers.py",
    "app/services/sweep_store.py",
    "migrations/versions/004_enrichment_sweep.py",
)


def _cartridge_vocabulary() -> set[str]:
    """Every tenant id and node label any cartridge in the repository declares."""
    words: set[str] = set()
    for root in (REPO / "domains", CARTRIDGES):
        reader = DomainYamlReader(root)
        for path in sorted(root.iterdir()):
            if not (path / "spec.yaml").exists():
                continue
            words.add(path.name)
            try:
                words.update(reader.load(path.name).node_schemas)
            except Exception:  # an unloadable cartridge still names its tenant
                continue
    return {w for w in words if len(w) > 2}


def test_new_modules_name_no_tenant_domain_or_node() -> None:
    vocabulary = _cartridge_vocabulary()
    assert TENANT in vocabulary and NODE in vocabulary
    for module in _NEW_MODULES:
        text = (REPO / module).read_text()
        hits = sorted(w for w in vocabulary if re.search(rf"\b{re.escape(w)}\b", text))
        assert hits == [], f"{module} names cartridge vocabulary {hits}"


def test_ceg_shapes_parse_and_a_wrong_target_shape_is_malformed() -> None:
    """Targets are EnrichmentTarget objects keyed `field_name`; gaps are names.

    A target object without `field_name` (e.g. keyed `field`) is not CEG's shape:
    the candidate is skipped as malformed, never enriched on a guessed field.
    """
    batch = candidates(2)
    ok = healthy("rec-0000", gaps=["a"], targets=["b", "c"], score=0.2)
    wrong = healthy("rec-0001", gaps=[], targets=[], score=0.2)
    wrong["entity_health"]["enrichment_targets"] = [{"field": "b"}]
    found, skipped = parse_assessment({"entities": [ok, wrong]}, batch, 0)
    assert found["rec-0000"].critical_gaps == ("a",)
    assert found["rec-0000"].enrichment_targets == ("b", "c")
    assert "rec-0001" not in found
    assert [s["entity_id"] for s in skipped] == ["rec-0001"]


def ceg_entry(entity_id: object, **health: Any) -> dict[str, Any]:
    """One health_batch_assess entry in CEG's real EntityHealthResponse shape.

    CEG has no top-level ``entity_id``: the only id is ``entity_health.entity_id``.
    """
    body: dict[str, Any] = {
        "critical_gaps": ["a"],
        "enrichment_targets": [target("b")],
        "readiness_score": 0.4,
        "grade": "C",
        "gate_completeness": 0.5,
    }
    if entity_id is not None:
        body["entity_id"] = entity_id
    body.update(health)
    return {"entity_health": body, "upgrade_prompt": "ignored"}


def test_real_ceg_shape_yields_a_readiness_for_every_requested_candidate() -> None:
    """Gate live seam rail b2: the id is read from ``entity_health.entity_id``."""
    batch = candidates(3)
    reply = {"status": "success", "entities": [ceg_entry(c["entity_id"]) for c in batch]}
    for entry in reply["entities"]:
        assert "entity_id" not in entry
    found, skipped = parse_assessment(reply, batch, 0)
    assert sorted(found) == [c["entity_id"] for c in batch]
    assert skipped == []
    assert found["rec-0000"].critical_gaps == ("a",)
    assert found["rec-0000"].enrichment_targets == ("b",)


def test_duplicate_id_keeps_the_first_readiness() -> None:
    batch = candidates(1)
    reply = {"entities": [ceg_entry("rec-0000"), ceg_entry("rec-0000", critical_gaps=["z"])]}
    found, skipped = parse_assessment(reply, batch, 0)
    assert found["rec-0000"].critical_gaps == ("a",)
    assert found["rec-0000"].position == 0
    assert skipped == []


def test_unknown_id_is_ignored_and_the_requested_one_is_absent() -> None:
    batch = candidates(1)
    found, skipped = parse_assessment({"entities": [ceg_entry("not-requested")]}, batch, 0)
    assert found == {}
    assert skipped == [{"entity_id": "rec-0000", "reason": "readiness_absent"}]


@pytest.mark.parametrize(
    "entry",
    [
        ceg_entry(None),
        ceg_entry(7),
        {"entity_health": "nope"},
        {"entity_health": None},
        {"entity_health": {}},
        {"upgrade_prompt": "no entity_health at all"},
    ],
    ids=[
        "missing-id",
        "non-string-id",
        "health-not-a-mapping",
        "health-null",
        "health-empty-mapping",
        "no-health",
    ],
)
def test_an_entry_without_a_readable_id_matches_no_candidate(entry: dict[str, Any]) -> None:
    batch = candidates(1)
    found, skipped = parse_assessment({"entities": [entry]}, batch, 0)
    assert found == {}
    assert skipped == [{"entity_id": "rec-0000", "reason": "readiness_absent"}]


def test_a_top_level_entity_id_is_not_ceg_contract_and_is_not_read() -> None:
    batch = candidates(1)
    entry = ceg_entry(None)
    entry["entity_id"] = "rec-0000"
    found, skipped = parse_assessment({"entities": [entry]}, batch, 0)
    assert found == {}
    assert skipped == [{"entity_id": "rec-0000", "reason": "readiness_absent"}]


def test_malformed_health_with_a_readable_id_is_readiness_malformed() -> None:
    batch = candidates(1)
    entry = ceg_entry("rec-0000", critical_gaps="not-a-list")
    found, skipped = parse_assessment({"entities": [entry]}, batch, 0)
    assert found == {}
    assert skipped == [{"entity_id": "rec-0000", "reason": "readiness_malformed"}]


def test_an_unmatchable_entry_does_not_stop_a_later_entry_naming_the_candidate() -> None:
    # Deliberate change from the top-level-id reading: an entry whose
    # entity_health is unreadable no longer makes its candidate
    # readiness_malformed. It matches nothing, so another entry may still name it.
    batch = candidates(1)
    reply = {"entities": [{"entity_health": "nope"}, ceg_entry("rec-0000")]}
    found, skipped = parse_assessment(reply, batch, 0)
    assert found["rec-0000"].position == 1
    assert skipped == []


@pytest.mark.parametrize(
    ("health", "old_outcome"),
    [
        ({}, "a readiness"),
        ("nope", "readiness_malformed"),
        ({"critical_gaps": "not-a-list"}, "readiness_malformed"),
    ],
    ids=["empty-health", "non-mapping-health", "invalid-readiness-fields"],
)
def test_an_entry_without_a_matchable_nested_id_is_unmatched(
    health: object, old_outcome: str
) -> None:
    """Deliberate change (spec b955ca0), shown with the old double's top-level id.

    Today an entry with no matchable entity_health.entity_id is matched by its
    top-level id and gets whatever its entity_health yields (``old_outcome``).
    Under the fix every such entry is unmatched, so its candidate is
    readiness_absent.
    """
    batch = candidates(1)
    entry = {"entity_id": "rec-0000", "entity_health": health}
    found, skipped = parse_assessment({"entities": [entry]}, batch, 0)
    assert found == {}, old_outcome
    assert skipped == [{"entity_id": "rec-0000", "reason": "readiness_absent"}]


@pytest.mark.parametrize("malformed_first", [False, True], ids=["good-first", "malformed-first"])
def test_a_well_formed_entry_wins_over_a_malformed_one_for_the_same_candidate(
    malformed_first: bool,
) -> None:
    """readiness_malformed applies only when no well-formed entry names the candidate."""
    batch = candidates(1)
    good = ceg_entry("rec-0000")
    bad = ceg_entry("rec-0000", critical_gaps="not-a-list")
    entries = [bad, good] if malformed_first else [good, bad]
    found, skipped = parse_assessment({"entities": entries}, batch, 0)
    assert found["rec-0000"].critical_gaps == ("a",)
    assert skipped == []


# ── focus_fields (contract section 8, revision 1) ──────────────────────────

UNDECLARED = "not_a_declared_field"
# Names CEG's readiness reports below, and one declared name it never reports.
GAP, WANTED, UNREPORTED = FIELDS[-1], FIELDS[-2], FIELDS[0]


@pytest.fixture
def focus_on() -> Iterator[None]:
    """The deployment setting that makes `focus_fields` a known candidate member."""
    with patch.dict(os.environ, {"L9_ENRICHMENT_SWEEP_FOCUS_FIELDS_ENABLED": "true"}):
        get_settings.cache_clear()
        try:
            yield
        finally:
            get_settings.cache_clear()


def reports(gaps: list[str], targets: list[str]) -> Graph:
    """CEG reports the same gaps and targets for every candidate."""
    return Graph(
        lambda payload: {
            "entities": [
                healthy(e["entity_id"], gaps=gaps, targets=targets, score=0.4)
                for e in payload["entities"]
            ]
        }
    )


def focused(n: int, focus: object) -> list[dict[str, Any]]:
    return [{**candidate, "focus_fields": focus} for candidate in candidates(n)]


async def sweep_rows(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    reply = await sweep_handlers.handle_enrichment_sweep(
        TENANT, {"candidates": rows, "daily_budget_usd": 50, "idempotency_key": key}
    )
    await sweep_handlers.wait_for_background_sweeps()
    return reply


def test_focus_flag_is_off_by_default() -> None:
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("L9_ENRICHMENT_SWEEP_FOCUS_FIELDS_ENABLED", None)
        get_settings.cache_clear()
        assert get_settings().l9_enrichment_sweep_focus_fields_enabled is False


async def test_focus_fields_is_an_unknown_candidate_member_while_the_flag_is_off() -> None:
    store, converge = MemoryStore(), Converge()
    wire(store, reports([GAP], [WANTED]), converge)
    rows = [{**candidates(2)[0], "focus_fields": [WANTED]}, candidates(2)[1]]
    reply = await sweep_rows(rows, "focus-off")
    assert reply["accepted"] == ["rec-0001"]
    assert reply["rejected"] == [{"entity_id": "rec-0000", "reason": "invalid_candidate"}]
    # The candidate that went on is enriched on every readiness target, as before.
    assert [[t["field"] for t in b["targets"]] for b in converge.bodies] == [[GAP, WANTED]]
    assert all("focus_fields" not in c for c in store.sweeps[reply["sweep_id"]].candidates)


def test_focused_targets_is_a_filter_that_keeps_the_targets_own_order() -> None:
    assert focused_targets(["a", "b", "c"], ["c", "a", "zzz"]) == (["a", "c"], ["b"])
    assert focused_targets(["a"], ["b"]) == ([], ["a"])
    assert focused_targets([], ["a"]) == ([], [])


@pytest.mark.usefixtures("focus_on")
async def test_focus_narrows_the_readiness_targets_and_never_adds_one() -> None:
    converge = Converge()
    wire(MemoryStore(), reports([GAP, UNDECLARED], [WANTED]), converge)
    # WANTED is a readiness target. UNREPORTED is declared but CEG did not name
    # it; UNDECLARED is named by CEG but not declared. Neither is ever a target.
    out = await sweep_rows(focused(1, [UNREPORTED, WANTED, UNDECLARED]), "focus-narrow")
    assert [t["field"] for t in converge.bodies[0]["targets"]] == [WANTED]
    assert resolve_converge_request_v2(TENANT, converge.bodies[0], READER) is not None
    page = await fetch_all(out["sweep_id"])
    assert page["skipped"] == []
    assert page["stats"]["targets_dropped_undeclared"] == 1  # UNDECLARED
    assert page["stats"]["targets_dropped_unfocused"] == 1  # GAP
    assert page["stats"]["enriched"] == 1


@pytest.mark.usefixtures("focus_on")
async def test_focus_order_means_nothing_the_readiness_order_is_kept() -> None:
    converge = Converge()
    wire(MemoryStore(), reports([GAP], [WANTED]), converge)
    out = await sweep_rows(focused(1, [WANTED, GAP]), "focus-order")
    assert [t["field"] for t in converge.bodies[0]["targets"]] == [GAP, WANTED]
    # A focus was used and dropped nothing: the counter is present, at zero.
    assert (await fetch_all(out["sweep_id"]))["stats"]["targets_dropped_unfocused"] == 0


@pytest.mark.usefixtures("focus_on")
async def test_an_empty_intersection_is_skipped_no_focus_targets_and_spends_nothing() -> None:
    store, converge = MemoryStore(), Converge()
    wire(store, reports([GAP], [WANTED]), converge)
    out = await sweep_rows(focused(2, [UNREPORTED]), "focus-empty")
    assert converge.bodies == []
    assert store.ledgers == {}, "nothing is reserved for a candidate with no focus target"
    page = await fetch_all(out["sweep_id"])
    assert page["results"] == []
    assert page["skipped"] == [
        {"entity_id": "rec-0000", "reason": "no_focus_targets"},
        {"entity_id": "rec-0001", "reason": "no_focus_targets"},
    ]
    assert page["stats"]["no_focus_targets"] == 2
    assert page["stats"]["targets_dropped_unfocused"] == 4


@pytest.mark.usefixtures("focus_on")
async def test_no_declared_target_stays_no_declared_targets_even_with_a_focus() -> None:
    converge = Converge()
    wire(MemoryStore(), reports([UNDECLARED], []), converge)
    out = await sweep_rows(focused(1, [UNDECLARED]), "focus-undeclared")
    assert converge.bodies == []
    page = await fetch_all(out["sweep_id"])
    assert page["skipped"] == [{"entity_id": "rec-0000", "reason": "no_declared_targets"}]
    assert "no_focus_targets" not in page["stats"]


@pytest.mark.usefixtures("focus_on")
async def test_only_the_candidates_that_sent_a_focus_are_narrowed() -> None:
    converge = Converge()
    wire(MemoryStore(), reports([GAP], [WANTED]), converge)
    rows = candidates(3)
    rows[1] = {**rows[1], "focus_fields": [WANTED]}
    rows[2] = {**rows[2], "focus_fields": [UNREPORTED]}
    out = await sweep_rows(rows, "focus-mixed")
    targets = {b["entity_id"]: [t["field"] for t in b["targets"]] for b in converge.bodies}
    assert targets == {"rec-0000": [GAP, WANTED], "rec-0001": [WANTED]}
    page = await fetch_all(out["sweep_id"])
    assert page["skipped"] == [{"entity_id": "rec-0002", "reason": "no_focus_targets"}]


@pytest.mark.usefixtures("focus_on")
@pytest.mark.parametrize(
    "focus",
    [None, "name", {}, {"name": True}, [], [7], [None], [""], ["   "], [GAP, GAP], [[GAP]]],
    ids=[
        "null",
        "string",
        "empty-object",
        "object",
        "empty-list",
        "number-entry",
        "null-entry",
        "empty-entry",
        "blank-entry",
        "duplicate-entry",
        "nested-list",
    ],
)
async def test_a_malformed_focus_rejects_that_candidate_and_the_rest_go_on(focus: object) -> None:
    converge = Converge()
    wire(MemoryStore(), reports([GAP], [WANTED]), converge)
    rows = [{**candidates(2)[0], "focus_fields": focus}, candidates(2)[1]]
    reply = await sweep_rows(rows, "focus-malformed")
    assert reply["accepted"] == ["rec-0001"]
    assert reply["rejected"] == [{"entity_id": "rec-0000", "reason": "invalid_candidate"}]
    assert [b["entity_id"] for b in converge.bodies] == ["rec-0001"]


@pytest.mark.usefixtures("focus_on")
async def test_the_focus_is_stored_as_received_and_is_not_sent_to_ceg() -> None:
    store, graph = MemoryStore(), reports([GAP], [WANTED])
    wire(store, graph, Converge())
    focus = [WANTED, UNDECLARED, UNREPORTED]
    rows = [{**candidates(2)[0], "focus_fields": focus}, candidates(2)[1]]
    out = await sweep_rows(rows, "focus-stored")
    with_focus, without = store.sweeps[out["sweep_id"]].candidates
    assert with_focus["focus_fields"] == focus
    assert "focus_fields" not in without
    # The stored candidates are the JSON document the sweep record holds.
    assert json.loads(json.dumps([with_focus, without])) == [with_focus, without]
    for entity in graph.calls[0]["entities"]:
        assert set(entity) == {"entity_id", "node_label", "data", "field_confidences"}


async def _unfocused_run(key: str) -> tuple[Any, ...]:
    """Everything a sweep without `focus_fields` produces, for comparison."""
    store, graph, converge = MemoryStore(), reports([GAP, UNDECLARED], [WANTED]), Converge()
    wire(store, graph, converge)
    reply = await sweep_rows(candidates(3), key)
    page = await fetch_all(reply["sweep_id"])
    record = store.sweeps[reply["sweep_id"]]
    return reply, page, converge.bodies, graph.calls, record, store.results, store.ledgers


async def test_a_request_without_focus_fields_is_the_same_with_the_flag_on_or_off() -> None:
    assert get_settings().l9_enrichment_sweep_focus_fields_enabled is False
    off = await _unfocused_run("no-focus")
    with patch.dict(os.environ, {"L9_ENRICHMENT_SWEEP_FOCUS_FIELDS_ENABLED": "true"}):
        get_settings.cache_clear()
        assert get_settings().l9_enrichment_sweep_focus_fields_enabled is True
        on = await _unfocused_run("no-focus")
    assert on == off
    reply, page, bodies, _, record, _, _ = on
    # And it is today's answer: every readiness target, no focus member anywhere.
    assert [[t["field"] for t in b["targets"]] for b in bodies] == [[GAP, WANTED]] * 3
    assert all(
        set(c) == {"entity_id", "node_label", "entity", "field_confidences"}
        for c in record.candidates
    )
    assert set(page["stats"]) == {"enriched", "targets_dropped_undeclared"}
    assert page["skipped"] == [] and reply["rejected"] == []


@pytest.mark.usefixtures("focus_on")
async def test_a_replay_cannot_change_the_focus_of_an_accepted_sweep() -> None:
    store, graph, converge = MemoryStore(), reports([GAP], [WANTED]), Converge()
    wire(store, graph, converge)
    first = await sweep_rows(focused(2, [WANTED]), "focus-replay")
    assert [[t["field"] for t in b["targets"]] for b in converge.bodies] == [[WANTED]] * 2
    before = (_snapshot(store), len(graph.calls), len(converge.bodies))

    wider = focused(2, [GAP, WANTED])
    for replay in (wider, candidates(2), focused(2, "malformed")):
        again = await sweep_handlers.handle_enrichment_sweep(
            TENANT,
            {"candidates": replay, "daily_budget_usd": 50, "idempotency_key": "focus-replay"},
        )
        assert sweep_handlers._background == set(), "a replay starts no work"
        assert again == first
    # With the setting turned off afterwards, the replay still answers as first accepted.
    with patch.dict(os.environ, {"L9_ENRICHMENT_SWEEP_FOCUS_FIELDS_ENABLED": "false"}):
        get_settings.cache_clear()
        assert await sweep_rows(focused(2, [WANTED]), "focus-replay") == first
    assert (_snapshot(store), len(graph.calls), len(converge.bodies)) == before
    assert [c["focus_fields"] for c in store.sweeps[first["sweep_id"]].candidates] == [[WANTED]] * 2

"""Lane L10-c4: the echo guard resyncs a confidence companion (M-XCONF-2, M-L10C4-C).

Red tests written by the auditor before the build (CTO AUDIT-7; master
directive: the auditor writes the failing tests first).

Spec: docs/campaigns/last-mile-11-30-26/lanes/L10-c4-echo-guard-companion-resync.md
(rulings M-XCONF, M-XCONF-2, M-L10C4-C; CEG addendum A2 (b)).

CEG removes a stored ``X_confidence`` when an enriched write changes or re-sends
X without its companion (M-XCONF-2). EIE's echo guard compared an unscored X on
value and provenance alone, and the settled history kept ``X_confidence`` as a
field of its own, so EIE either never re-sent X (the stale companion survives)
or suppressed a restored score (the graph never regains it). Option C: the
settled history derives the graph's companion state from EIE's own
acknowledged writes, and the guard suppresses X only when value, provenance and
companion state (present and equal, or absent on both sides) all match.

How the history is modelled here. Every run's field set is the real output of
``handlers.converge_graph_fields`` (real labeller, real echo guard). The
coordinator stores that field set verbatim as the intent
(``SideEffectCoordinator``: ``GraphIntentSpec(fields=dict(synced_fields))``), so
a *post-lane* intent here is exactly that output. A *pre-lane* intent is a field
set written by hand in the shape ``main`` stores today. The settled history is
the real ``pg_store.settled_graph_fields`` over ``(state, attempts, fields)``
rows, as ``pg_store.graph_sync_settled_fields`` builds it.

Tests that already pass on ``main`` pin a fail-toward-resend behaviour this lane
must keep (their docstrings say so); every other test fails on ``main`` for the
reason its docstring states.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L10-c4 (auditor red tests, AUDIT-7)
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services import pg_store
from tests.unit.test_extension_capture_send import ROW_ID, SPEC, TENANT

pytestmark = pytest.mark.unit

V = "Austin"
W = "Dallas"
ACKED = pg_store.GRAPH_INTENT_ACKNOWLEDGED
#: A row carried by an intent that was sent (claimed once) and never acknowledged.
UNACKED = pg_store.GRAPH_INTENT_FAILED_TERMINAL

Intent = tuple[str, int, dict[str, Any]]


def _acked(fields: dict[str, Any]) -> Intent:
    return (ACKED, 1, dict(fields))


def _unacked(fields: dict[str, Any]) -> Intent:
    return (UNACKED, 1, dict(fields))


def _answer(value: str) -> dict[str, Any]:
    """A completed converge v1 answer admitting ``city``.

    v1 because its ``X_confidence`` source is the captured consensus field score
    (``confidences``, L10-c2, M-XCONF) both on ``main`` and after L10-c3; the
    guard under test is the same for v1 and v2.
    """
    return {"state": "completed", "fields": {"city": value}}


def _pre_lane(value: str, confidence: float | None) -> dict[str, Any]:
    """A field set exactly as ``main`` stores one: no recorded companion state."""
    fields: dict[str, Any] = {"city": value, "city_provenance": "enriched"}
    if confidence is not None:
        fields["city_confidence"] = confidence
    return fields


async def _run(history: list[Intent] | None, value: str, score: float | None) -> dict[str, Any]:
    """One converge run's graph field set, guarded against ``history``.

    ``score`` is the run's consensus field score for ``city`` (M-XCONF); None
    means the run has none, so it sends no companion. ``history`` None means
    the subject has no history at all.
    """
    from app.engines.handlers import converge_graph_fields

    settled = pg_store.settled_graph_fields(history or [])
    with patch("app.engines.handlers._settled_graph_fields", new=AsyncMock(return_value=settled)):
        return await converge_graph_fields(
            tenant=TENANT,
            entity_id=ROW_ID,
            domain=TENANT,
            result=_answer(value),
            request_entity={},
            domain_spec=SPEC,
            node_label="Depot",
            shape=lambda _domain, values: values,
            confidences=None if score is None else {"city": score},
        )


def _sent(fields: dict[str, Any], value: str, confidence: float | None) -> None:
    """``city`` is in the field set as ``value``, enriched, with exactly ``confidence``."""
    assert fields.get("city") == value, f"city was not sent (field set: {fields})"
    assert fields.get("city_provenance") == "enriched"
    if confidence is None:
        assert "city_confidence" not in fields, "an unscored run must send no companion"
    else:
        assert fields.get("city_confidence") == confidence


def _suppressed(fields: dict[str, Any]) -> None:
    assert "city" not in fields, f"city was sent again (field set: {fields})"
    assert "city_confidence" not in fields


# ── the sequences (spec *Sequences*) ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_sequence_a_an_unscored_repeat_after_a_scored_write_is_sent() -> None:
    """(a) Run 1 sends X=v with 0.8 (acknowledged); run 2 admits X=v with no score.

    Red on ``main``: the guard compares an unscored X on value and provenance
    only, finds them settled and drops X, so CEG's M-XCONF-2 cleanup never runs
    and the graph keeps 0.8 for a run that stated none. The branch sends X=v
    without a companion.
    """
    run1 = await _run(None, V, 0.8)
    _sent(run1, V, 0.8)
    run2 = await _run([_acked(run1)], V, None)
    _sent(run2, V, None)


@pytest.mark.asyncio
async def test_sequence_b_a_restored_score_after_a_cleanup_is_sent() -> None:
    """(b) Run 1 X=v, 0.8; run 2 X=w, no score (CEG clears the companion); run 3 X=w, 0.8.

    Red on ``main``: ``settled_graph_fields`` keeps ``X_confidence`` as its own
    field from the latest intent carrying it, so run 1's 0.8 stays settled after
    run 2; run 3's value, provenance and confidence all look settled and X is
    dropped, and the graph never regains the companion. The branch sends X=w
    with 0.8.
    """
    run1 = await _run(None, V, 0.8)
    run2 = await _run([_acked(run1)], W, None)
    _sent(run2, W, None)
    run3 = await _run([_acked(run1), _acked(run2)], W, 0.8)
    _sent(run3, W, 0.8)


# ── condition 1: fail toward re-send ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_condition_1_no_history_sends() -> None:
    """No history: scored and unscored runs both send.

    Passes on ``main`` (no history suppresses nothing); pinned so the lane
    keeps it.
    """
    _sent(await _run(None, V, None), V, None)
    _sent(await _run(None, V, 0.8), V, 0.8)


@pytest.mark.asyncio
async def test_condition_1_unreadable_history_sends() -> None:
    """Unreadable history: the guard suppresses nothing.

    Passes on ``main`` (``handlers._settled_graph_fields`` answers {} on a read
    failure); pinned so the lane keeps it.
    """
    from app.engines.handlers import converge_graph_fields

    with (
        patch.object(pg_store, "_engine", MagicMock()),
        patch.object(
            pg_store,
            "graph_sync_settled_fields",
            new=AsyncMock(side_effect=RuntimeError("history read failed")),
        ),
    ):
        fields = await converge_graph_fields(
            tenant=TENANT,
            entity_id=ROW_ID,
            domain=TENANT,
            result=_answer(V),
            request_entity={},
            domain_spec=SPEC,
            node_label="Depot",
            shape=lambda _domain, values: values,
            confidences=None,
        )
    _sent(fields, V, None)


@pytest.mark.asyncio
async def test_condition_1_pre_lane_scored_history_resends_then_settles() -> None:
    """Pre-lane history (no recorded companion state) never settles "none".

    History: one acknowledged intent written before this lane, X=v with 0.8. A
    run admitting X=v with no score must send X (the graph may hold 0.8); once
    that post-lane write is acknowledged, the same unscored repeat is
    suppressed (M-L10C4-C: "later matching repeats are suppressed").

    Red on ``main``: the unscored repeat is dropped on value and provenance.
    """
    history = [_acked(_pre_lane(V, 0.8))]
    first = await _run(history, V, None)
    _sent(first, V, None)
    repeat = await _run([*history, _acked(first)], V, None)
    _suppressed(repeat)


@pytest.mark.asyncio
async def test_condition_1_pre_lane_unscored_history_resends() -> None:
    """Pre-lane history of an *unscored* acknowledged write is still "unknown".

    Before the upgrade an unscored write was recorded as acknowledged while the
    graph could still hold an older companion, so the first post-upgrade write
    of the field is sent (M-L10C4-C).

    Red on ``main``: X=v unscored matches the settled value and provenance and
    is dropped.
    """
    history = [_acked(_pre_lane(V, None))]
    _sent(await _run(history, V, None), V, None)


@pytest.mark.asyncio
async def test_condition_1_unacknowledged_write_resends() -> None:
    """A write whose ack was not received does not establish the companion state.

    History: run 1 X=v with 0.8 (acknowledged), run 2 X=v unscored, sent and
    never acknowledged. Run 3 admits X=v unscored: it must be sent.

    Run 2's intent is the field set the lane sends for X=v unscored (it is not
    suppressed after run 1: sequence (a)), built unguarded so this test does
    not depend on sequence (a) being fixed.

    Passes on ``main`` (an unacknowledged sent intent makes X uncertain, so the
    guard never suppresses it); pinned so the lane keeps it.
    """
    run1 = await _run(None, V, 0.8)
    run2 = await _run(None, V, None)
    _sent(run2, V, None)
    history = [_acked(run1), _unacked(run2)]
    _sent(await _run(history, V, None), V, None)


# ── condition 2: settled means acknowledged by CEG ───────────────────────────


@pytest.mark.asyncio
async def test_condition_2_an_unacknowledged_companion_change_does_not_settle() -> None:
    """A sent, unacknowledged change of the companion never becomes the settled state.

    History: run 1 X=v with 0.8 (acknowledged), run 2 X=v with 0.5, sent and
    never acknowledged. Run 3 admits X=v with 0.5: the 0.5 is not settled, so X
    is sent with it.

    Passes on ``main`` (the unacknowledged sent intent makes X uncertain);
    pinned so the lane keeps it.
    """
    run1 = await _run(None, V, 0.8)
    run2 = await _run([_acked(run1)], V, 0.5)
    _sent(run2, V, 0.5)
    history = [_acked(run1), _unacked(run2)]
    _sent(await _run(history, V, 0.5), V, 0.5)


# ── no regression in L10-c's guard ───────────────────────────────────────────


@pytest.mark.asyncio
async def test_an_equal_scored_repeat_is_still_suppressed() -> None:
    """X=v with 0.8 acknowledged, then X=v with 0.8 again: suppressed.

    Passes on ``main``; it must keep passing once post-lane intents carry their
    companion state.
    """
    run1 = await _run(None, V, 0.8)
    _suppressed(await _run([_acked(run1)], V, 0.8))

"""Audit of PR #459 (lane L10-c2) at head a08eca92d134.

Governed by: lane spec docs/campaigns/last-mile-11-30-26/lanes/L10-c2-v1-confidence.md
scope 1 (L10-c's rules unchanged: a valid finite value in [0.0, 1.0], an invalid
one omitted and logged, never clamped) and scope 2 (the overall response
``confidence`` is never used per field: that would be fabrication); CEG
addendum A2 (b); L9-UNKNOWN-001.

FINDING (red at a08eca9): ``_capture_v1_confidences`` hands the graph leg the
confidence tracker's value, and the tracker stores ``normalize_confidence`` of
what the loop gave it: out-of-range values clamped to [0, 1], non-numeric ones
turned into 0.0, and a field with no per-field confidence given the pass's
overall ``confidence`` (``convergence_controller`` merge step,
``per_field_conf.get(field_name, pass_response.confidence)``). So through the
real loop a v1 run sends a clamped, fabricated or overall-derived
``X_confidence``. The PR's own invalid-value tests inject values into a stubbed
capture, which the real loop never produces. Each case below runs the real
``run_convergence_loop``.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.models.schemas import EnrichResponse
from tests.unit.test_v1_confidence_companion import CRM, _loop

pytestmark = pytest.mark.unit


def _pass(per_field: dict[str, Any], overall: float = 0.9) -> EnrichResponse:
    return EnrichResponse(
        fields=dict(CRM),
        confidence=overall,
        tokens_used=10,
        state="completed",
        feature_vector={"per_field_confidence": per_field},
    )


async def _captured(per_field: dict[str, Any], overall: float = 0.9) -> dict[str, Any]:
    capture: dict[str, Any] = {}
    response = await _loop(_pass(per_field, overall), field_confidence_capture=capture)
    assert response.state == "completed" and response.fields == CRM
    return capture


async def test_finding_the_overall_confidence_never_stands_in_for_a_missing_per_field_one():
    """Scope 2: a field with no per-field confidence gets no companion, not 0.77."""
    capture = await _captured({}, overall=0.77)
    assert "website" not in capture, "the pass's overall confidence was used per field"
    assert "size" not in capture, "the pass's overall confidence was used per field"


async def test_finding_an_out_of_range_confidence_is_never_clamped():
    """Scope 1: 1.3 is invalid; it is omitted (by the labeller), never sent as 1.0."""
    capture = await _captured({"website": 1.3, "size": 0.6})
    assert capture.get("website") != 1.0, "an out-of-range confidence was clamped to 1.0"
    assert capture.get("size") == pytest.approx(0.6), "a valid confidence still passes"


async def test_finding_a_non_numeric_confidence_is_never_turned_into_zero():
    """Scope 1: "high" is invalid; it is omitted, never sent as a fabricated 0.0."""
    capture = await _captured({"website": "high", "size": 0.6})
    assert capture.get("website") != 0.0, "a non-numeric confidence became 0.0"

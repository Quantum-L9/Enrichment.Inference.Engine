"""Audit of PR #466 (lane L10-c3) at head 1e31ed63fee1.

Governed by: lane spec docs/campaigns/last-mile-11-30-26/lanes/L10-c3-v2-raw-confidence.md
(*Scope* 1: on a completed v2 run the graph leg's confidence for *each admitted
field* is the M-XCONF consensus field score; *Finding*: "This lane makes v2
match v1"; *Acceptance*: "An admitted provider value with consensus score 0.8
sends 0.8 on v1 and v2 alike"), ruling M-XCONF, and L10-a2 (M-L10A-SCOPE):
with the graph-only toggle ON, an admitted graph-only value reaches CEG as
``enriched`` on v2 exactly as on v1.

FINDING (red at 1e31ed6): ``convergence_controller._capture_v1_confidences``
reads only ``response.fields``. On v1 that is the loop's uncut answer, so an
admitted ``graphonly: true`` value outside the request schema gets its
consensus score. On v2 the loop has already cut ``response.fields`` to the
schema (``_as_response_v2``) when the capture runs, so the same admitted
provider value, which L10-a2 still hands to the graph leg from the cut, reaches
CEG labelled ``enriched`` with no ``X_confidence``. v2 does not match v1.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from tests.unit import test_v2_consensus_confidence_companion as base
from tests.unit.test_v2_consensus_confidence_companion import probes  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit

GRAPH_ONLY = "fleet_note"


def _spec_with_graph_only() -> dict[str, Any]:
    spec = copy.deepcopy(base.SPEC)
    spec["ontology"]["nodes"][0]["properties"] += [
        {"name": GRAPH_ONLY, "type": "string", "graphonly": True},
        {"name": f"{GRAPH_ONLY}_provenance", "type": "enum", "values": ["observed", "enriched"]},
    ]
    return spec


@pytest.mark.asyncio
async def test_finding_v2_sends_the_same_companion_as_v1_for_an_admitted_graph_only_value(
    probes,  # noqa: F811  (the imported fixture, requested by name)
    monkeypatch,
):
    spec = _spec_with_graph_only()
    bundle_return = ({}, base.RULES, spec, "Account")

    real_pass = base._pass

    def provider_pass(scores: dict[str, Any]) -> Any:
        response = real_pass(scores)
        response.fields[GRAPH_ONLY] = "two depots"
        return response

    monkeypatch.setattr(base, "_pass", provider_pass)
    probes["state"]["scores"] = {"city": 0.8, GRAPH_ONLY: 0.7}

    import app.engines.handlers as handlers

    original = handlers._load_domain_converge_bundle
    original.return_value = bundle_return  # the harness patches it with an AsyncMock

    async def converge(*, v2: bool) -> dict[str, Any]:
        from unittest.mock import patch

        real_validate = handlers.EnrichRequest.model_validate

        def with_toggle(body: Any, *args: Any, **kwargs: Any) -> Any:
            return real_validate({**body, "graph_only_targets": True}, *args, **kwargs)

        with patch.object(handlers.EnrichRequest, "model_validate", side_effect=with_toggle):
            _answer, fields = await base._converge(probes, v2=v2)
        return fields

    v1 = await converge(v2=False)
    v2 = await converge(v2=True)
    assert v1.get(GRAPH_ONLY) == "two depots", "probe: the graph-only value must reach v1"
    assert v2.get(GRAPH_ONLY) == "two depots", "probe: the graph-only value must reach v2"
    assert v1.get(f"{GRAPH_ONLY}_confidence") == pytest.approx(0.7)
    assert v2.get(f"{GRAPH_ONLY}_confidence") == v1.get(f"{GRAPH_ONLY}_confidence"), (
        "v2 sends the admitted graph-only value as enriched without the consensus "
        "score v1 sends for it"
    )

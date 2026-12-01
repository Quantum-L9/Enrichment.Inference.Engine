"""Audit of PR #453 (lane L10-a2) at head 8de7f790f0ac.

Governed by: lane spec docs/campaigns/last-mile-11-30-26/lanes/L10-a2-graph-only-v2.md
(scope 1 and 3, acceptance "v1 tests pass unchanged"), M-L10-GO D10-1 / D10-3,
M-L10A-SCOPE, and graph_sync_intents.md *Field set and provenance* ("Converge
v2 behaves the same ... captured exactly as on v1") and rule 9.

The first test is a finding (red at the audited head). The others record what the
audit verified and must stay green.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.engines.convergence.convergence_config import ConvergenceConfig
from app.engines.convergence.field_evidence import RESPONSE_CONTRACT_V2
from app.engines.convergence_controller import run_convergence_loop
from app.engines.handlers import converge_graph_fields
from app.models.schemas import EnrichRequest, EnrichResponse
from app.services.pg_store import (
    GraphIntentReplayMismatchError,
    GraphIntentSpec,
    _require_verified_replay,
)
from tests.unit.test_converge_v2_graph_only_field_set import (
    CRM,
    SCHEMA,
    SPEC,
    _resolver,
    _settings,
)

pytestmark = pytest.mark.unit


def _reply(fields: dict[str, Any], withheld: dict[str, Any] | None = None) -> EnrichResponse:
    feature_vector: dict[str, Any] = {"per_field_confidence": dict.fromkeys(fields, 0.9)}
    if withheld is not None:
        feature_vector["withheld_fields"] = withheld
    return EnrichResponse(
        fields=fields,
        confidence=0.9,
        tokens_used=10,
        state="completed",
        feature_vector=feature_vector,
    )


async def _two_pass_loop(**loop: Any) -> EnrichResponse:
    """Pass 1 withholds `segment_score` (two conflicting replies); pass 2 admits it."""
    passes = iter(
        [
            _reply(
                {"website": CRM["website"]},
                {
                    "segment_score": {
                        "candidates": [
                            {"value": 0.1, "confidence": 0.4},
                            {"value": 0.9, "confidence": 0.4},
                        ]
                    }
                },
            ),
            _reply({**CRM, "segment_score": 0.42}),
        ]
    )

    async def enricher(pass_request, settings, kb_resolver, idem_store, sonar_config=None):
        return next(passes)

    request = EnrichRequest(
        entity={"id": "rec:1", "name": "Acme"},
        object_type="Account",
        objective="Fill the record",
        schema=SCHEMA,
        max_variations=1,
        graph_only_targets=True,
    )
    return await run_convergence_loop(
        request=request,
        settings=_settings(),
        kb_resolver=_resolver(),
        enricher=enricher,
        domain_spec=SPEC,
        node_label="Account",
        convergence_config=ConvergenceConfig(max_passes=2),
        **loop,
    )


async def test_finding_v2_captures_a_value_a_later_pass_admitted_after_an_earlier_withhold():
    """FINDING (red at 8de7f79): v2 drops an admitted value v1 sends.

    `_capture_cut` excludes every name withheld in ANY pass, so a graph-only value
    withheld in pass 1 and admitted in pass 2 is never captured on v2. v1 captures
    it from the uncut result (L10-a), and v2's own evidence would admit it
    (`build_field_evidence` gives a produced value precedence over a withhold).
    Spec scope 1 requires the admitted, non-null values to be captured; the
    contract doc says v2 captures "exactly as on v1". A withheld name with no
    admitted value is already absent from the loop's `fields`.
    """
    v1 = await _two_pass_loop()
    assert v1.fields.get("segment_score") == 0.42, "precondition: the run admitted it"

    capture: dict[str, Any] = {}
    v2 = await _two_pass_loop(response_contract=RESPONSE_CONTRACT_V2, graph_only_capture=capture)
    assert v2.state == "completed"
    assert "segment_score" not in v2.fields, "the v2 answer stays cut to its schema"
    assert capture.get("segment_score") == 0.42, (
        "an admitted graph-only value must be captured on v2 as on v1"
    )


def test_rule9_replay_pinning_a_v2_graph_only_value_is_a_mismatch():
    """Rule 9 (CTO directive): the stored v2 result does not hold the graph-only
    value the replay pins, so attaching the intent raises (fails closed)."""
    stored = type("Stored", (), {"entity_id": "acct:1", "fields": dict(CRM)})()
    spec = GraphIntentSpec(
        tenant_id="tenant-a",
        effect_key="k",
        entity_id="acct:1",
        fields={**CRM, "segment_score": 0.42, "segment_score_provenance": "enriched"},
    )
    with pytest.raises(GraphIntentReplayMismatchError):
        _require_verified_replay(stored, dict(CRM), spec)  # type: ignore[arg-type]


TWO_NODES: dict[str, Any] = {
    "ontology": {
        "nodes": [
            *SPEC["ontology"]["nodes"],
            {
                "label": "Rival",
                "properties": [
                    {"name": "rival_id", "type": "string", "required": True},
                    {"name": "rival_score", "type": "float", "graphonly": True},
                ],
            },
        ]
    },
    "sync": {
        "endpoints": [
            *SPEC["sync"]["endpoints"],
            {"path": "/v1/sync/rivals", "targetnode": "Rival", "idproperty": "rival_id"},
        ]
    },
}


async def test_only_the_delivered_nodes_graphonly_declarations_count_on_v2():
    """Another node's `graphonly` marker never admits a v2-captured value."""
    from app.engines.converge_contract import graph_only_fields

    result = {
        "state": "completed",
        "contract_version": RESPONSE_CONTRACT_V2,
        "fields": dict(CRM),
        "field_evidence": {
            name: {"state": "external_claim", "admitted": True, "value": value}
            for name, value in CRM.items()
        },
        "inferences": [],
    }
    sent = await converge_graph_fields(
        tenant="tenant-a",
        entity_id="acct:1",
        domain="d",
        result=result,
        request_entity={"id": "acct:1"},
        domain_spec=TWO_NODES,
        node_label="Account",
        shape=lambda _endpoint, fields: fields,
        graph_only=graph_only_fields(TWO_NODES, None),
        include_graph_only=True,
        graph_only_extra={"segment_score": 0.42, "rival_score": 0.7},
        delivery_node_label="Account",
    )
    assert sent.get("segment_score") == 0.42
    assert "rival_score" not in sent

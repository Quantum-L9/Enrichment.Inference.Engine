"""Graph-only fields in the converge graph field set (lane L10-a).

Contract docs/contracts/data/graph_sync_intents.md *Field set and provenance*,
paragraph "Graph-only fields". Pins the rule at the field-set builder
``handlers.converge_graph_fields``:

- toggle ON: an admitted graph-only value outside the request schema is sent,
  labelled ``enriched`` in full mode;
- toggle OFF: no graph-only name reaches the field set;
- an observed value is never sent for a graph-only field, ON or OFF.

L9_META:
  tier: 2
  domain: graph-sync
  authority: CTO ANSWER eie-l10-a (PR #448)
  pr_class: tier2_test
"""

from __future__ import annotations

import importlib.util
from typing import Any

import pytest

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        importlib.util.find_spec("perplexity") is None,
        reason="app.engines.handlers needs the Perplexity SDK; not installed in the contract gate env",
    ),
]

SPEC: dict[str, Any] = {
    "ontology": {
        "nodes": [
            {
                "label": "Account",
                "properties": [
                    {"name": "account_id", "type": "string", "required": True},
                    {"name": "website", "type": "string"},
                    {"name": "segment_score", "type": "float", "graphonly": True},
                    {
                        "name": "segment_score_provenance",
                        "type": "enum",
                        "values": ["observed", "enriched"],
                    },
                ],
            }
        ]
    },
    "sync": {
        "endpoints": [
            {"path": "/v1/sync/accounts", "targetnode": "Account", "idproperty": "account_id"}
        ]
    },
}
SCHEMA = {"website": "string"}


def _identity(_domain: str, fields: dict[str, Any]) -> dict[str, Any]:
    return dict(fields)


async def _field_set(
    *, toggle: bool, loop_fields: dict[str, Any], entity: dict[str, Any] | None = None
) -> dict[str, Any]:
    from app.engines.converge_contract import graph_only_admitted, graph_only_fields
    from app.engines.handlers import converge_graph_fields

    graph_only = graph_only_fields(SPEC, "Account")
    assert graph_only == frozenset({"segment_score"})
    # The answer the v1 cut keeps: the schema's fields only.
    result: dict[str, Any] = {"fields": dict(loop_fields), "inferences": []}
    extra = graph_only_admitted(result, SCHEMA, graph_only) if toggle else {}
    result["fields"] = {k: v for k, v in loop_fields.items() if k in SCHEMA}
    return await converge_graph_fields(
        tenant="tenant-a",
        entity_id=None,
        domain="generic",
        result=result,
        request_entity=entity,
        domain_spec=SPEC,
        node_label="Account",
        shape=_identity,
        graph_only=graph_only,
        include_graph_only=toggle,
        graph_only_extra=extra,
    )


async def test_toggle_on_sends_admitted_graph_only_value_as_enriched():
    sent = await _field_set(
        toggle=True, loop_fields={"website": "https://a.test", "segment_score": 0.42}
    )
    assert sent["segment_score"] == 0.42
    assert sent["segment_score_provenance"] == "enriched"
    assert sent["website"] == "https://a.test"


async def test_toggle_off_excludes_graph_only_names():
    sent = await _field_set(
        toggle=False, loop_fields={"website": "https://a.test", "segment_score": 0.42}
    )
    assert "segment_score" not in sent
    assert "segment_score_provenance" not in sent
    assert sent["website"] == "https://a.test"


@pytest.mark.parametrize("toggle", [True, False])
async def test_observed_value_never_sent_for_graph_only_field(toggle):
    sent = await _field_set(
        toggle=toggle,
        loop_fields={"website": "https://a.test"},
        entity={"id": "acct:1", "segment_score": 0.9},
    )
    assert "segment_score" not in sent
    assert "segment_score_provenance" not in sent

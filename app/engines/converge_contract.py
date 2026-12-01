"""
--- L9_META ---
l9_schema: 1
origin: engine-specific
engine: enrichment
layer: [engines]
tags: [convergence, contract, converge-v1]
owner: engine-team
status: active
--- /L9_META ---

Converge contract v1 (docs/contracts/converge/v1.md): the two response rules
the convergence loop does not enforce itself. The loop seeds its working set
from the request entity and inference derives further fields, so `fields` must
be cut back to the request `schema`; and its deadline stop is `degraded`, not
`failed`.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..models.schemas import EnrichResponse
from .convergence_controller import DEADLINE_EXHAUSTED_REASON
from .convergence_controller import _graph_only_fields as _planned_graph_only_fields

CONVERGE_CONTRACT_VERSION = "v1"
COMPLETED_STATE = "completed"
DEGRADED_STATE = "degraded"
FAILED_STATE = "failed"


def restrict_fields_to_schema(
    result: dict[str, Any], schema: Mapping[str, object] | None
) -> list[str]:
    """Drop every `fields` entry the request `schema` did not name.

    Returns the dropped names, sorted. A request with no `schema` at all is
    outside contract v1 (the Odoo producer always sends one) and is left
    untouched; an empty `schema` names no field, so nothing is returned.
    """
    if schema is None:
        return []
    fields = result.get("fields") or {}
    dropped = sorted(name for name in fields if name not in schema)
    result["fields"] = {name: value for name, value in fields.items() if name in schema}
    return dropped


def graph_only_fields(
    domain_spec: Mapping[str, Any] | None, node_label: str | None
) -> frozenset[str]:
    """The node's properties declared ``graphonly: true`` (lanes L10-d, L10-a).

    Resolved exactly as the convergence loop resolves them for planning (lane
    L10-e), so the fields a run plans and the fields it may send never differ.
    """
    return _planned_graph_only_fields(domain_spec, node_label)


def graph_only_admitted(
    result: Mapping[str, Any],
    schema: Mapping[str, object] | None,
    graph_only: frozenset[str],
) -> dict[str, Any]:
    """Admitted graph-only values the request ``schema`` does not name (lane L10-a).

    Call before :func:`restrict_fields_to_schema`, which drops them from the
    answer. These are values the loop itself admitted into ``fields``: provider
    evidence that passed admission and its own derivations. Nothing unadmitted
    reaches ``fields``, and a ``None`` is never returned (no value is no
    evidence, and it must not clear a graph property). A request with no
    ``schema`` is never cut, so its graph-only values stay in ``fields`` and
    nothing is captured here. A v2 answer states admission per field in
    ``field_evidence`` and is already cut to its targets by the loop, so a field
    it did not target has no admitted evidence: nothing is captured from it.
    """
    if schema is None or not graph_only or result.get("field_evidence") is not None:
        return {}
    fields = result.get("fields") or {}
    return {
        name: value
        for name, value in fields.items()
        if name in graph_only and name not in schema and value is not None
    }


def degraded_response(reason: str) -> dict[str, Any]:
    """A deadline-stopped EnrichResponse that carries no result."""
    return EnrichResponse(state=DEGRADED_STATE, failure_reason=reason).model_dump()


def mark_deadline_degraded(result: dict[str, Any]) -> bool:
    """Relabel the loop's deadline stop from `failed` to `degraded`.

    The loop reports its own deadline stop as `failed` with
    `failure_reason == DEADLINE_EXHAUSTED_REASON`. Only that exact pair is
    relabelled; any other failure stays `failed`.
    """
    if (
        result.get("state") == FAILED_STATE
        and result.get("failure_reason") == DEADLINE_EXHAUSTED_REASON
    ):
        result["state"] = DEGRADED_STATE
        return True
    return False

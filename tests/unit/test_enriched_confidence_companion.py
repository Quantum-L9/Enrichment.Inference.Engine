"""Enriched values carry ``X_confidence`` (lane L10-c, CEG addendum A2 (b)).

A2 (b): an optional companion ``X_confidence`` -- a finite float with
``0.0 <= v <= 1.0`` -- for any enriched value X, declared or not; an invalid one
makes CEG refuse the whole row with ``confidence_invalid``. EIE therefore sends
it only for an enriched value whose admitted evidence states a valid confidence:
never for an observed value, never fabricated, never clamped (an invalid one is
omitted and logged, and the row is still sent). The row projection keeps the
companion although the domain spec does not declare it.

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L10-c (eie-l10-c)
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
import yaml
from constellation_node_sdk.transport import create_transport_packet

from app.engines import sync_field_set
from app.engines.domain_yaml_reader import DomainYamlReader
from app.engines.packet_router import (
    GraphSyncContract,
    GraphSyncOutcome,
    GraphSyncOutcomeKind,
    PacketRouter,
    project_graph_sync_row,
    resolve_graph_sync_contract,
)
from tests.unit.l5_guard_live import make_contract_live

pytestmark = pytest.mark.unit

GATE = "https://gate-node:8080"
TENANT = "synthco"
ROW_ID = "d-1"

SPEC: dict[str, Any] = {
    "name": TENANT,
    "version": "1.0.0",
    "ontology": {
        "nodes": [
            {
                "label": "Depot",
                "properties": [
                    {"name": "depot_id", "type": "string"},
                    {"name": "capacity", "type": "float"},  # legacy (no provenance)
                    {"name": "city", "type": "string"},  # full mode
                    {"name": "city_provenance", "type": "string"},
                    {
                        "name": "handled_items",
                        "type": "list",
                        "items": {
                            "type": "map",
                            "properties": [
                                {"name": "code", "type": "string", "required": True},
                                {"name": "provenance", "type": "string"},
                            ],
                        },
                    },
                ],
            },
            {"label": "Item", "properties": [{"name": "code", "type": "string"}]},
        ]
    },
    "sync": {
        "endpoints": [
            {
                "path": "/v1/sync/depots",
                "targetnode": "Depot",
                "idproperty": "depot_id",
                "childsync": [
                    {
                        "field": "handled_items",
                        "targetnode": "Item",
                        "targetid": "code",
                        "edgetype": "HANDLES",
                        "edgedirection": "parenttochild",
                    }
                ],
            }
        ]
    },
}


def _contract() -> GraphSyncContract:
    contract = resolve_graph_sync_contract(SPEC, node_label="Depot")
    assert contract is not None and contract.row_schema is not None
    return contract


def _label(
    values: dict[str, Any], provenance: dict[str, str], confidences: dict[str, Any] | None
) -> dict[str, Any]:
    return sync_field_set.label(values, provenance, _contract().row_schema, confidences)


# ── labelling (sync_field_set) ──────────────────────────────────────────────


def test_an_admitted_value_with_confidence_carries_its_companion_in_range() -> None:
    fields = _label({"city": "Austin"}, {"city": "enriched"}, {"city": 1})
    assert fields["city_confidence"] == 1.0
    assert isinstance(fields["city_confidence"], float)
    assert fields["city_provenance"] == "enriched"
    assert sync_field_set.valid_confidence(fields["city_confidence"])


def test_a_legacy_unlabelled_value_carries_no_companion() -> None:
    """Only a value labelled ``enriched`` carries one (the projection keeps nothing else)."""
    assert _label({"capacity": 2.5}, {}, {"capacity": 0.8}) == {"capacity": 2.5}


def test_no_confidence_evidence_sends_no_companion() -> None:
    enriched = {"city": "enriched"}
    expected = {"city": "Austin", "city_provenance": "enriched"}
    assert _label({"city": "Austin"}, enriched, None) == expected
    assert _label({"city": "Austin"}, enriched, {}) == expected
    assert _label({"city": "Austin"}, enriched, {"city": None}) == expected
    # A confidence for a field that is not sent invents nothing.
    assert _label({"city": "Austin"}, enriched, {"capacity": 0.9}) == expected


@pytest.mark.parametrize(
    ("evidence", "expected"),
    [(0.7, {"city_confidence": 0.7}), (None, {})],
    ids=["replaced_by_evidence", "dropped_without_evidence"],
)
def test_an_incoming_companion_never_passes_through(
    evidence: float | None, expected: dict[str, float]
) -> None:
    """The labeller is the only source of ``X_confidence`` (CTO Q3 (b))."""
    fields = _label(
        {"city": "Austin", "city_confidence": 0.99},
        {"city": "enriched"},
        {"city": evidence} if evidence is not None else {},
    )
    assert fields == {"city": "Austin", "city_provenance": "enriched", **expected}


@pytest.mark.parametrize("bad", [1.5, -0.1, math.nan, math.inf, -math.inf, True, "0.9"])
def test_an_invalid_confidence_is_omitted_and_logged_never_clamped(bad: Any) -> None:
    with patch.object(sync_field_set, "logger") as log:
        fields = _label({"city": "Austin"}, {"city": "enriched"}, {"city": bad})
    assert fields == {"city": "Austin", "city_provenance": "enriched"}
    (call,) = log.warning.call_args_list
    assert call.args[0] == "sync_confidence_companion_omitted"
    assert call.kwargs["field"] == "city"


def test_an_observed_value_never_carries_a_companion() -> None:
    fields = _label({"city": "Austin"}, {"city": "observed"}, {"city": 0.9})
    assert fields == {"city": "Austin", "city_provenance": "observed"}


def test_a_container_value_has_no_row_level_companion() -> None:
    fields = _label(
        {"handled_items": [{"code": "PP"}]}, {"handled_items": "enriched"}, {"handled_items": 0.7}
    )
    assert "handled_items_confidence" not in fields


@pytest.mark.parametrize(
    ("settled_confidence", "resent"),
    [(0.9, False), (0.5, True), (None, True)],
    ids=["same", "changed", "never_sent"],
)
def test_the_echo_guard_resends_a_value_whose_confidence_the_graph_does_not_hold(
    settled_confidence: float | None, resent: bool
) -> None:
    """Codex P1: an unchanged value with a new or first confidence is resent with it."""
    fields = _label({"city": "Austin"}, {"city": "enriched"}, {"city": 0.9})
    settled: dict[str, dict[str, Any]] = {"city": {"city": "Austin", "city_provenance": "enriched"}}
    if settled_confidence is not None:
        # L10-c4 (M-L10C4-C): the recorded companion state rides in the field's entry.
        settled["city"]["city_confidence"] = settled_confidence
    kept = sync_field_set.apply_echo_guard(fields, {"city": "enriched"}, settled)
    if resent:
        assert kept == fields
    else:
        assert kept == {}


def test_the_echo_guard_drops_the_companion_with_its_value() -> None:
    fields = _label({"city": "Austin"}, {"city": "enriched"}, {"city": 0.9})
    settled = {
        # L10-c4 (M-L10C4-C): the recorded companion state rides in the field's entry.
        "city": {"city": "Austin", "city_provenance": "enriched", "city_confidence": 0.9},
    }
    assert sync_field_set.apply_echo_guard(fields, {"city": "enriched"}, settled) == {}


# ── row projection (packet_router) ───────────────────────────────────────────


def test_the_projection_keeps_an_undeclared_companion_of_an_enriched_value() -> None:
    projection = project_graph_sync_row(
        entity_id=ROW_ID,
        fields={"city": "Austin", "city_provenance": "enriched", "city_confidence": 0.6},
        contract=_contract(),
    )
    assert projection.row is not None
    assert projection.row["city_confidence"] == 0.6
    assert "city_confidence" not in projection.dropped


def test_the_projection_applies_the_rule_to_a_declared_companion_too() -> None:
    declared = {
        **SPEC,
        "ontology": {"nodes": [dict(SPEC["ontology"]["nodes"][0]), SPEC["ontology"]["nodes"][1]]},
    }
    node = declared["ontology"]["nodes"][0]
    node["properties"] = [*node["properties"], {"name": "city_confidence", "type": "float"}]
    contract = resolve_graph_sync_contract(declared, node_label="Depot")
    assert contract is not None and contract.row_schema is not None
    assert "city_confidence" in contract.row_schema
    kept = project_graph_sync_row(
        entity_id=ROW_ID,
        fields={"city": "Austin", "city_provenance": "enriched", "city_confidence": 0.6},
        contract=contract,
    )
    observed = project_graph_sync_row(
        entity_id=ROW_ID,
        fields={"city": "Austin", "city_provenance": "observed", "city_confidence": 0.6},
        contract=contract,
    )
    assert kept.row is not None and kept.row["city_confidence"] == 0.6
    assert observed.row is not None and "city_confidence" not in observed.row


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"city": "Austin", "city_provenance": "observed", "city_confidence": 0.6}, "observed"),
        ({"capacity": 2.5, "capacity_confidence": 0.8}, "base not labelled enriched"),
        ({"city_provenance": "enriched", "city_confidence": 0.8}, "value not in the row"),
        ({"city": "A", "city_provenance": "enriched", "city_confidence": 1.2}, "out of range"),
        ({"city": "A", "city_provenance": "enriched", "city_confidence": math.nan}, "not finite"),
        ({"city": None, "city_provenance": "enriched", "city_confidence": 0.5}, "null clear"),
        (
            {
                "handled_items": [{"code": "PP"}],
                "handled_items_provenance": "enriched",
                "handled_items_confidence": 0.5,
            },
            "container base",
        ),
        ({"undeclared": 1, "undeclared_confidence": 0.5}, "value undeclared"),
    ],
)
def test_the_projection_drops_any_other_confidence_key(fields: dict[str, Any], reason: str) -> None:
    projection = project_graph_sync_row(entity_id=ROW_ID, fields=fields, contract=_contract())
    assert projection.row is not None, reason
    assert not [k for k in projection.row if k.endswith("_confidence")], reason
    assert [k for k in projection.dropped if k.endswith("_confidence")], reason


# ── end to end: the row is still sent ────────────────────────────────────────


def _router(tmp_path: Path) -> PacketRouter:
    root = tmp_path / "domains"
    (root / TENANT).mkdir(parents=True, exist_ok=True)
    (root / TENANT / "spec.yaml").write_text(yaml.safe_dump(SPEC), encoding="utf-8")
    # L5-GUARD: the send path under test needs the tenant's contract live.
    return make_contract_live(
        PacketRouter(gate_url=GATE, domain_reader=DomainYamlReader(root)), TENANT
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(("confidence", "expected"), [(0.75, 0.75), (2.0, None), (math.inf, None)])
async def test_the_row_is_sent_with_or_without_its_companion(
    tmp_path: Path, confidence: float, expected: float | None
) -> None:
    fields = _label({"city": "Austin"}, {"city": "enriched"}, {"city": confidence})
    router = _router(tmp_path)
    outcomes: list[GraphSyncOutcome] = []
    answer = create_transport_packet(
        action="sync",
        payload={"status": "success", "entity_type": "depots", "synced_count": 1},
        tenant=TENANT,
        source_node="gate",
        destination_node="enrichment-engine",
        reply_to="gate",
    )
    with patch.object(router._client, "execute", new_callable=AsyncMock, return_value=answer) as ex:
        await router.notify_graph_sync(
            tenant_id=TENANT,
            entity_id=ROW_ID,
            fields=fields,
            domain=TENANT,
            node_label="Depot",
            on_outcome=outcomes.append,
        )
    assert outcomes[0].kind is GraphSyncOutcomeKind.ACKNOWLEDGED
    (row,) = ex.await_args.kwargs["payload"]["batch"]
    assert row["city"] == "Austin"
    assert row.get("city_confidence") == expected


# ── end to end through the converge graph leg (handlers.converge_graph_fields) ──


@pytest.mark.asyncio
async def test_converge_graph_fields_sends_the_admitted_evidence_confidence() -> None:
    """An admitted value with a consensus score gets ``X_confidence``; an observed one never does.

    M-XCONF (lane L10-c3): the source is the captured consensus field score
    (``confidences``), on v2 as on v1; the ``field_evidence`` confidence alone
    sends no companion.
    """
    from app.engines.handlers import converge_graph_fields

    result = {
        "response_contract": "v2",
        "field_evidence": {
            "city": {"state": "inferred", "admitted": True, "value": "Austin", "confidence": 0.9},
            "capacity": {"state": "inferred", "admitted": True, "value": 2.5, "confidence": 0.4},
        },
    }

    async def graph_fields(confidences: dict[str, Any] | None) -> dict[str, Any]:
        with patch("app.engines.handlers._settled_graph_fields", new=AsyncMock(return_value={})):
            return await converge_graph_fields(
                tenant=TENANT,
                entity_id=ROW_ID,
                domain=TENANT,
                result=result,
                request_entity={},
                domain_spec=SPEC,
                node_label="Depot",
                shape=lambda _domain, values: values,
                confidences=confidences,
            )

    fields = await graph_fields({"city": 0.82, "capacity": 0.4})
    assert fields["city"] == "Austin"
    assert fields["city_provenance"] == "enriched"
    assert fields["city_confidence"] == 0.82
    assert "capacity_confidence" not in fields  # legacy (unlabelled): no companion
    assert "city_confidence" not in await graph_fields(None), "field_evidence alone sends none"

    observed_result = {
        "response_contract": "v2",
        "field_evidence": {
            "city": {"state": "observed", "admitted": False, "value": "Dallas", "confidence": 0.9},
        },
    }
    with patch("app.engines.handlers._settled_graph_fields", new=AsyncMock(return_value={})):
        observed = await converge_graph_fields(
            tenant=TENANT,
            entity_id=ROW_ID,
            domain=TENANT,
            result=observed_result,
            request_entity={"city": "Dallas"},
            domain_spec=SPEC,
            node_label="Depot",
            shape=lambda _domain, values: values,
        )
    assert observed.get("city_provenance") == "observed"
    assert "city_confidence" not in observed

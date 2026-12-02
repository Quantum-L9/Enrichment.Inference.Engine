"""Tier-2 contract: an empty field set writes nothing to the graph (EMPTY-CONVERGE).

Contract: docs/contracts/data/graph_sync_intents.md *Empty field set*. The value
definition, both parts of the rule (no intent from converge; no identity-only
row from the router) and their signals are pinned here against the code and
the PlasticOS spec the app loads.
"""

from __future__ import annotations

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


async def test_the_router_refuses_an_identity_only_row_before_the_probe() -> None:
    router = PacketRouter(
        gate_url="https://gate-node:8080", domain_reader=DomainYamlReader(REPO / "domains")
    )
    outcomes: list[GraphSyncOutcome] = []
    with patch.object(router._client, "execute", new_callable=AsyncMock) as execute:
        result = await router.notify_graph_sync(
            tenant_id="plasticos",
            entity_id="fac-1",
            fields={"line_provenance": "enriched"},
            node_label="Facility",
            on_outcome=outcomes.append,
        )
    assert result is None
    execute.assert_not_awaited()  # no probe, no row
    assert [(o.kind, o.reason) for o in outcomes] == [
        (GraphSyncOutcomeKind.REFUSED, packet_router.GRAPH_SYNC_IDENTITY_ONLY_ROW)
    ]

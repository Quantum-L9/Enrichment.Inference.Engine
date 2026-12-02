"""L5-C-F1: an echoed request line list is never sent as EIE's own ``enriched`` lines.

Lane spec docs/campaigns/last-mile-11-30-26/lanes/L5-C-F1-echo-admission.md.
Contract: docs/contracts/data/graph_sync_intents.md *Field set and provenance*.

On a two-writer line field (``processed_polymers`` on PlasticOS 0.6.3, CEG
``edgeidentity: line_id``) the request entity's own lines are Odoo's
``observed`` contribution. A provider that returns them (an echo) must not get
them sent on the graph leg labelled ``enriched``. Only lines EIE derived from
other evidence are sent; when every line is an echo the field is omitted, never
sent as ``[]``. The converge answer is unchanged; other domains are unchanged.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.engines.domain_yaml_reader import DomainYamlReader
from app.engines.handlers import converge_graph_fields
from app.engines.polymer_capability import shape_graph_fields

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
PLASTICOS = DomainYamlReader(ROOT / "domains", require_published=True).load("plasticos").raw_spec
SYNTH = (
    DomainYamlReader(ROOT / "tests/e2e/gate_loop/cartridges", require_published=False)
    .load("synthneutral")
    .raw_spec
)

# Odoo material profiles (plasticos.material.profile) the request entity carries.
ODOO = [
    {"id": 411, "polymer": "HDPE", "direction": "in", "form": "Regrind"},
    {"id": 412, "polymer_id": {"code": "PP"}, "direction": "in"},
]
NEW = {"id": 413, "polymer": "LDPE", "direction": "in"}


async def _graph(result: dict[str, Any], entity: dict[str, Any]) -> dict[str, Any]:
    return await converge_graph_fields(
        tenant="plasticos",
        entity_id=None,
        domain="plasticos",
        result=result,
        request_entity=entity,
        domain_spec=PLASTICOS,
        node_label="Facility",
        shape=shape_graph_fields,
    )


def _ids(fields: dict[str, Any]) -> list[str]:
    return [line["line_id"] for line in fields.get("processed_polymers", [])]


@pytest.mark.asyncio
async def test_an_echoed_list_is_never_sent_as_enriched() -> None:
    """Failing first on main: the provider returns the request's own list."""
    entity = {"id": "F-1", "processed_polymers": ODOO}
    fields = await _graph({"fields": {"processed_polymers": ODOO}}, entity)
    assert "processed_polymers" not in fields  # Q-L5-1: omitted, never []


@pytest.mark.asyncio
async def test_all_lines_echoed_leaves_no_row_value_but_other_fields_still_go() -> None:
    entity = {"id": "F-1", "processed_polymers": ODOO}
    result = {"fields": {"processed_polymers": ODOO, "capacity_tons_month": 3.0}}
    fields = await _graph(result, entity)
    assert "processed_polymers" not in fields
    assert fields["capacity_tons_month"] == 3.0
    assert fields["capacity_tons_month_provenance"] == "enriched"
    assert fields["line_provenance"] == "enriched"


@pytest.mark.asyncio
async def test_mixed_echo_and_new_line_sends_only_the_new_line_enriched() -> None:
    entity = {"id": "F-1", "processed_polymers": ODOO}
    fields = await _graph({"fields": {"processed_polymers": [*ODOO, NEW]}}, entity)
    assert _ids(fields) == ["413"]
    (line,) = fields["processed_polymers"]
    assert line == {"code": "LDPE", "line_id": "413", "direction": "in", "provenance": "enriched"}


@pytest.mark.asyncio
async def test_a_changed_line_with_an_echoed_identity_is_eies_own_claim() -> None:
    """Same ``line_id``, different value: EIE derived it, so it is sent."""
    entity = {"id": "F-1", "processed_polymers": ODOO}
    changed = {**ODOO[0], "form": "Pellet"}
    fields = await _graph({"fields": {"processed_polymers": [changed, ODOO[1]]}}, entity)
    assert _ids(fields) == ["411"]
    assert fields["processed_polymers"][0]["form"] == "Pellet"


@pytest.mark.asyncio
async def test_v2_admitted_evidence_echo_is_not_sent() -> None:
    entity = {"id": "F-1", "processed_polymers": ODOO}
    result = {
        "field_evidence": {
            "processed_polymers": {"admitted": True, "state": "enriched", "value": [*ODOO, NEW]},
        }
    }
    fields = await _graph(result, entity)
    assert _ids(fields) == ["413"]


@pytest.mark.asyncio
async def test_no_row_carries_observed_provenance() -> None:
    entity = {"id": "F-1", "processed_polymers": ODOO, "min_mfi": 2.0}
    result = {"fields": {"processed_polymers": [*ODOO, NEW], "max_mfi": 9.0}}
    fields = await _graph(result, entity)
    assert all(v != "observed" for n, v in fields.items() if n.endswith("_provenance"))
    assert all(line["provenance"] == "enriched" for line in fields["processed_polymers"])


@pytest.mark.asyncio
async def test_an_admitted_empty_list_is_still_sent_as_empty() -> None:
    """``[]`` removes no echo: it still says "EIE has no lines" and clears EIE's own."""
    entity = {"id": "F-1", "processed_polymers": ODOO}
    fields = await _graph({"fields": {"processed_polymers": []}}, entity)
    assert fields["processed_polymers"] == []


@pytest.mark.asyncio
async def test_duplicate_request_line_ids_still_catch_every_echo() -> None:
    """Every request line counts, not only the last one per ``line_id``."""
    first = {"code": "HDPE", "line_id": "411", "direction": "in"}
    second = {"code": "HDPE", "line_id": "411", "direction": "out"}
    entity = {"id": "F-1", "processed_polymers": [first, second]}
    fields = await _graph({"fields": {"processed_polymers": [first, second]}}, entity)
    assert "processed_polymers" not in fields


@pytest.mark.asyncio
async def test_a_non_scalar_request_identity_does_not_interrupt_the_converge() -> None:
    """An unhashable identity is compared by equality, never used as a key."""
    odd = {"code": "HDPE", "line_id": {"nested": "411"}, "direction": "in"}
    entity = {"id": "F-1", "processed_polymers": [odd]}
    fields = await _graph({"fields": {"processed_polymers": ODOO, "max_mfi": 9.0}}, entity)
    assert fields["max_mfi"] == 9.0
    assert _ids(fields) == ["411", "412"]


@pytest.mark.asyncio
async def test_no_request_list_means_nothing_is_an_echo() -> None:
    fields = await _graph({"fields": {"processed_polymers": ODOO}}, {"id": "F-1"})
    assert _ids(fields) == ["411", "412"]


@pytest.mark.asyncio
async def test_a_domain_without_a_two_writer_line_field_is_unchanged() -> None:
    """Synthneutral declares no ``line_provenance``: its observed fallback is untouched."""
    kinds = [{"code": "K1", "slot_id": "st-1-s1", "direction": "in"}]
    fields = await converge_graph_fields(
        tenant="synthneutral",
        entity_id=None,
        domain="synthneutral",
        result={"fields": {"handled_kinds": kinds}},
        request_entity={"id": "st-1", "station_id": "st-1", "handled_kinds": kinds},
        domain_spec=SYNTH,
        node_label="Station",
        shape=shape_graph_fields,
    )
    assert [{k: v for k, v in i.items() if k != "provenance"} for i in fields["handled_kinds"]] == (
        kinds
    )

"""PlasticOS 0.6.3 syncs its buyer lines in full mode under the two-writer contract.

Operator decision D1 (campaign LAST-MILE-MATCHING-2026-11-30, slice L5): Odoo and
EIE both write buyer lines to CEG. CEG's FROZEN two-writer contract v1 asks every
facility row to name its writer in ``line_provenance`` (EIE is ``enriched``),
every ``processed_polymers`` item to carry ``provenance`` equal to it and
``line_id`` = the bare decimal Odoo material profile id, and the row to carry
``sync_version``. PlasticOS 0.6.3 declares exactly that, and opts
``processed_polymers`` out of the observed fallback (``syncobserved: false``):
an Odoo profile list EIE only observed in the request entity is Odoo's to write,
never EIE's.

Master decision (2026-11-30, CTO ANSWER eie-l5-C) reverses the 2026-11-24 F11
observed fallback for PlasticOS only: Odoo is the only writer of the facts it
holds, so EIE writes to CEG only the fields EIE itself produced and an
``enrichment-engine`` row never carries an ``observed`` value. Every PlasticOS
full-mode field opts out. Cartridges that do not opt out (synthneutral) keep F11.

Each case runs the published revision (``domains/plasticos/current.json``)
through the converge field set (``handlers.converge_graph_fields``) and then
the router's sync (``PacketRouter.notify_graph_sync``) to the packet it hands
the Gate SDK, so the assertions hold for the row CEG would receive.

L9_META:
  tier: 2
  domain: graph-sync
  authority: CTO ASSIGN eie-l5-C; CEG two-writer contract v1 (FROZEN)
  pr_class: tier2_test
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
import yaml
from constellation_node_sdk.transport import create_transport_packet

from app.engines import sync_field_set
from app.engines.domain_yaml_reader import DomainYamlReader
from app.engines.handlers import converge_graph_fields
from app.engines.packet_router import PacketRouter, resolve_graph_sync_contract
from app.engines.polymer_capability import shape_graph_fields
from app.services.gate_client import EIE_NODE_NAME
from tests.unit.l5_guard_live import make_contract_live

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
DOMAINS = ROOT / "domains"
PLASTICOS = DomainYamlReader(DOMAINS, require_published=True).load("plasticos").raw_spec
SYNTH = ROOT / "tests/e2e/gate_loop/cartridges/synthneutral"
GATE = "http://gate.test"
ENRICHED = "enriched"

# Facility ids below are graph refs ``res.partner:<record id>``: the cartridge's
# endpoint declares ``refnamespace: res.partner``, and a row with any other id
# is refused before sending (tests/unit/test_graph_sync_ref_namespace.py).
#
# Two Odoo material profiles (plasticos.material.profile) with their record ids.
PROFILES = [
    {"id": 411, "polymer": "HDPE", "direction": "in", "form": "Regrind"},
    {"id": 412, "polymer_id": {"code": "PP"}, "direction": "in"},
]


def _synth_without_line_provenance() -> dict[str, Any]:
    """The rail cartridge with only ``line_provenance`` removed (N11, M-F11).

    The domain that does not opt out, derived at test time so it cannot drift from
    the cartridge, which declares the two-writer row marker since N11.
    """
    spec = yaml.safe_load((SYNTH / "spec.yaml").read_bytes())
    station = next(n for n in spec["ontology"]["nodes"] if n["label"] == "Station")
    kept = [p for p in station["properties"] if p["name"] != "line_provenance"]
    assert len(kept) == len(station["properties"]) - 1, (
        "the rail cartridge declares line_provenance"
    )
    station["properties"] = kept
    return spec


def _reader(tmp_path: Path, specs: dict[str, dict[str, Any]]) -> DomainYamlReader:
    root = tmp_path / "domains"
    for tenant, spec in specs.items():
        (root / tenant).mkdir(parents=True)
        (root / tenant / "spec.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    return DomainYamlReader(root)


async def _field_set(
    tenant: str, spec: dict[str, Any], node: str, result: dict[str, Any], entity: dict[str, Any]
) -> dict[str, Any]:
    """The converge graph field set, exactly as ``handle_converge`` computes it."""
    return await converge_graph_fields(
        tenant=tenant,
        entity_id=None,
        domain=tenant,
        result=result,
        request_entity=entity,
        domain_spec=spec,
        node_label=node,
        shape=shape_graph_fields,
    )


async def _sent(
    tmp_path: Path,
    tenant: str,
    spec: dict[str, Any],
    entity_id: str,
    fields: dict[str, Any],
    *,
    sync_version: int | None = None,
) -> Any:
    """The one TransportPacket the router hands the Gate SDK for this sync."""
    router = PacketRouter(gate_url=GATE, domain_reader=_reader(tmp_path, {tenant: spec}))
    # L5-GUARD: this file proves the row that reaches CEG, so the send path
    # needs a live two-writer contract (the guard itself is tested elsewhere).
    make_contract_live(router, tenant)
    ack = create_transport_packet(
        action="sync",
        payload={"status": "success", "entity_type": "facilities", "synced_count": 1},
        tenant=tenant,
        source_node="gate",
        destination_node=EIE_NODE_NAME,
        reply_to="gate",
    )
    with patch.object(router._client, "_exchange", new_callable=AsyncMock, return_value=ack) as ex:
        await router.notify_graph_sync(
            tenant_id=tenant, entity_id=entity_id, fields=fields, sync_version=sync_version
        )
    assert ex.await_count == 1
    return ex.await_args.args[0]


def test_published_revision_declares_the_two_writer_row() -> None:
    # The two-writer row arrived in 0.6.3; 0.6.4 changes only the capacity unit (ADR-013)
    # and 0.6.5 only adds the relationship mapping (OD-29 item 1). 0.6.6 adds what
    # a line accepts, and leaves the tier to its rule.
    assert PLASTICOS["version"] == "0.6.6"
    facility = next(n for n in PLASTICOS["ontology"]["nodes"] if n["label"] == "Facility")
    props = {p["name"]: p for p in facility["properties"]}
    assert props["sync_version"]["type"] == "int"
    assert props["line_provenance"]["values"] == ["observed", ENRICHED]
    polymers = props["processed_polymers"]
    assert polymers["syncobserved"] is False
    items = {p["name"]: p for p in polymers["items"]["properties"]}
    assert items["provenance"]["values"] == ["observed", ENRICHED]
    child = PLASTICOS["sync"]["endpoints"][0]["childsync"][0]
    assert child["edgeidentity"] == "line_id"
    bounds = ["mfi_min", "mfi_max", "density_min", "density_max"]
    assert child["edgeproperties"] == ["line_id", "direction", "form", *bounds, "provenance"]


@pytest.mark.asyncio
async def test_enriched_lines_carry_profile_ids_and_enriched_provenance(tmp_path: Path) -> None:
    fields = await _field_set(
        "plasticos", PLASTICOS, "Facility", {"fields": {"processed_polymers": PROFILES}}, {}
    )
    packet = await _sent(tmp_path, "plasticos", PLASTICOS, "res.partner:1", fields, sync_version=7)
    (row,) = packet.payload["batch"]
    assert row["facility_id"] == "res.partner:1"
    assert row["sync_version"] == 7
    assert row["line_provenance"] == ENRICHED
    assert row["processed_polymers"] == [
        {
            "code": "HDPE",
            "line_id": "411",
            "direction": "in",
            "form": "Regrind",
            "provenance": ENRICHED,
        },
        {"code": "PP", "line_id": "412", "direction": "in", "provenance": ENRICHED},
    ]


@pytest.mark.asyncio
async def test_every_facility_row_names_eie_as_the_enriched_writer(tmp_path: Path) -> None:
    """A row with no line in it still carries ``line_provenance``: the writer, not a line."""
    fields = await _field_set(
        "plasticos", PLASTICOS, "Facility", {"fields": {"capacity_tons_month": 4.76}}, {}
    )
    packet = await _sent(tmp_path, "plasticos", PLASTICOS, "res.partner:2", fields)
    (row,) = packet.payload["batch"]
    assert row["line_provenance"] == ENRICHED
    assert row["capacity_tons_month"] == 4.76
    assert "processed_polymers" not in row


@pytest.mark.asyncio
async def test_a_profile_list_only_in_the_request_entity_is_never_sent(tmp_path: Path) -> None:
    """``syncobserved: false``: Odoo writes its own observed lines; EIE never echoes them."""
    entity = {"id": "res.partner:3", "processed_polymers": PROFILES}
    fields = await _field_set(
        "plasticos", PLASTICOS, "Facility", {"fields": {"capacity_tons_month": 2.0}}, entity
    )
    assert "processed_polymers" not in fields
    packet = await _sent(tmp_path, "plasticos", PLASTICOS, "res.partner:3", fields)
    (row,) = packet.payload["batch"]
    assert "processed_polymers" not in row
    assert row["line_provenance"] == ENRICHED


@pytest.mark.asyncio
async def test_graph_sync_packet_originates_at_the_enrichment_engine(tmp_path: Path) -> None:
    fields = await _field_set(
        "plasticos", PLASTICOS, "Facility", {"fields": {"processed_polymers": PROFILES}}, {}
    )
    packet = await _sent(tmp_path, "plasticos", PLASTICOS, "res.partner:4", fields)
    assert packet.header.action == "sync"
    assert packet.provenance.original_source_node == "enrichment-engine"
    assert packet.address.source_node == "enrichment-engine"


@pytest.mark.asyncio
async def test_synthneutral_tenant_is_unchanged(tmp_path: Path) -> None:
    """A cartridge that declares no ``line_provenance`` gets no writer label and keeps its observed lines."""
    spec = _synth_without_line_provenance()
    kinds = [{"code": "K1", "slot_id": "st-1-s1", "direction": "in"}]
    entity = {"id": "st-1", "station_id": "st-1", "handled_kinds": kinds}
    fields = await _field_set("synthneutral", spec, "Station", {"fields": {"band": "B"}}, entity)
    assert fields == {
        "band": "B",
        "band_provenance": ENRICHED,
        "handled_kinds": [{**kinds[0], "provenance": "observed"}],
    }
    assert "line_provenance" not in fields


@pytest.mark.asyncio
async def test_synthneutral_rail_cartridge_is_writer_scoped() -> None:
    """N11: the rail cartridge declares line_provenance (CEG #652): its Station row is
    labelled ``enriched`` and the request entity's observed lines are not sent."""
    spec = yaml.safe_load((SYNTH / "spec.yaml").read_bytes())
    kinds = [{"code": "K1", "slot_id": "st-1-s1", "direction": "in"}]
    entity = {"id": "st-1", "station_id": "st-1", "handled_kinds": kinds}
    fields = await _field_set("synthneutral", spec, "Station", {"fields": {"band": "B"}}, entity)
    assert fields == {"band": "B", "band_provenance": ENRICHED, "line_provenance": ENRICHED}


@pytest.mark.asyncio
@pytest.mark.skipif(
    importlib.util.find_spec("perplexity") is None,
    reason="app.engines.handlers needs the Perplexity SDK; not installed in the contract gate env",
)
async def test_flag_off_computes_and_syncs_no_plasticos_field_set() -> None:
    """``converge_graph_sync_enabled`` off: no graph field set, no deferred graph leg."""
    from app.core.config import Settings
    from app.engines import handlers
    from app.services.kb_resolver import KBResolver
    from app.services.side_effect_coordinator import SideEffectReport, get_side_effect_coordinator

    settings = Settings(
        l9_enrichment_provider="deterministic",
        l9_environment="test",
        converge_graph_sync_enabled=False,
    )
    sink: dict[str, Any] = {}

    async def persist(*_args: Any, **kwargs: Any) -> SideEffectReport:
        sink.update(kwargs)
        return SideEffectReport(key="captured")

    payload = {
        "entity": {"id": "facility:1", "processed_polymers": PROFILES},
        "object_type": "facility",
        "domain_id": "plasticos",
        "node_label": "Facility",
        "objective": "Enrich the facility",
        "schema": {"capacity_tons_month": "float"},
        "max_passes": 2,
    }
    with (
        patch.object(handlers, "_domain_reader", DomainYamlReader(DOMAINS, require_published=True)),
        patch.object(handlers, "_kb", KBResolver(settings.kb_dir)),
        patch.object(handlers, "_idem", None),
        patch("app.engines.handlers.get_settings", return_value=settings),
        patch("app.engines.handlers._persist_and_sync", AsyncMock(side_effect=persist)),
    ):
        get_side_effect_coordinator().reset_for_tests()
        try:
            result = await handlers.handle_converge("plasticos", payload)
        finally:
            get_side_effect_coordinator().reset_for_tests()
    assert result["state"] == "completed"
    assert sink["defer_graph_sync"] is False
    assert sink["graph_fields"] is None


def test_every_plasticos_full_mode_field_opts_out_of_the_observed_fallback() -> None:
    """F11 is reversed for PlasticOS: no governed field may fall back to an observation."""
    contract = resolve_graph_sync_contract(PLASTICOS, node_label="Facility")
    assert contract is not None and contract.row_schema is not None
    schema = contract.row_schema
    full = [name for name in schema if sync_field_set.full_mode(name, schema)]
    assert full  # processed_polymers at least
    assert all(not sync_field_set.syncs_observed(schema[name]) for name in full), full


@pytest.mark.asyncio
async def test_request_entity_values_never_reach_the_row_as_observed(tmp_path: Path) -> None:
    """A PlasticOS row carrying request-entity values emits no observed companion or item."""
    entity = {
        "id": "res.partner:5",
        "name": "Odoo Facility",
        "capacity_tons_month": 9.0,
        "tier": "gold",
        "processed_polymers": PROFILES,
    }
    fields = await _field_set(
        "plasticos", PLASTICOS, "Facility", {"fields": {"min_mfi": 1.5}}, entity
    )
    packet = await _sent(tmp_path, "plasticos", PLASTICOS, "res.partner:5", fields)
    (row,) = packet.payload["batch"]
    observed_companions = [
        name for name, value in row.items() if name.endswith("_provenance") and value == "observed"
    ]
    assert observed_companions == []
    assert all(item.get("provenance") != "observed" for item in row.get("processed_polymers") or [])
    # Entity-only values are Odoo's to write: none of them is on EIE's row.
    assert {"name", "capacity_tons_month", "tier", "processed_polymers"}.isdisjoint(row)
    assert row["min_mfi"] == 1.5
    assert row["line_provenance"] == ENRICHED


@pytest.mark.asyncio
async def test_no_plasticos_row_carries_any_observed_provenance(tmp_path: Path) -> None:
    """CEG addendum A1.1: an `enriched` row with any `X_provenance: "observed"` is refused whole.

    Every value the Facility row can carry is offered both in the request entity and
    as v2 ``observed`` evidence, beside one admitted value; the row EIE hands the Gate
    SDK still carries no ``observed`` companion and no ``observed`` item.
    """
    contract = resolve_graph_sync_contract(PLASTICOS, node_label="Facility")
    assert contract is not None and contract.row_schema is not None
    samples = {"string": "odoo", "float": 3.0, "int": 2, "bool": True}
    observed: dict[str, Any] = {
        name: samples[decl["type"]]
        for name, decl in contract.row_schema.items()
        if decl.get("type") in samples and name not in ("facility_id", "sync_version", "max_mfi")
    }
    observed["processed_polymers"] = PROFILES
    result = {
        "fields": {"max_mfi": 9.5},
        "field_evidence": {
            "max_mfi": {"state": "converged", "admitted": True, "value": 9.5},
            **{
                name: {"state": "observed", "admitted": False, "value": value}
                for name, value in observed.items()
            },
        },
    }
    fields = await _field_set(
        "plasticos", PLASTICOS, "Facility", result, {"id": "res.partner:6", **observed}
    )
    packet = await _sent(tmp_path, "plasticos", PLASTICOS, "res.partner:6", fields, sync_version=1)
    (row,) = packet.payload["batch"]
    assert not [n for n, v in row.items() if n.endswith("_provenance") and v == "observed"]
    assert all(item.get("provenance") != "observed" for item in row.get("processed_polymers") or [])
    assert row["max_mfi"] == 9.5
    assert row["line_provenance"] == ENRICHED

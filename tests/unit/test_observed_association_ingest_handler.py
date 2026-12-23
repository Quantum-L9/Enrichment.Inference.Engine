"""
tests/unit/test_observed_association_ingest_handler.py

The ``observed-association-ingest`` handler (docs/contracts/observed-association-ingest.md):
flag gating (E03), provider binding to the Gate-attested caller (E04), tenant
from the packet only (E06), resolution before any send (E07), outcome mapping
(E08), no time fields on the row (E09) and idempotent replay.

Everything here is SYNTHETIC: the tenant specs, labels and record ids are made
up for the test, Gate is a patched ``execute`` on the one PacketRouter's client,
and the request is the pack's golden example. No CRM, Gate or CEG is contacted.
"""

from __future__ import annotations

import copy
import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
import yaml
from constellation_node_sdk.gate import GateConnectionError, GateHTTPError
from constellation_node_sdk.transport import create_transport_packet
from constellation_node_sdk.transport.provenance import RoutingProvenance

from app.core.config import get_settings
from app.engines import observed_association_ingest as ingest_module
from app.engines.domain_yaml_reader import DomainYamlReader
from app.engines.observed_association_ingest import (
    ACTION,
    handle_observed_association_ingest,
)
from app.engines.packet_router import PacketRouter

pytestmark = pytest.mark.unit

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "observed_association_ingest"
GOLDEN_REQUEST = FIXTURES / "observed-association-ingest.v1.request.example.json"

TENANT = "orbit-yard"
OTHER_TENANT = "cave-works"
# Synthetic vocabularies: the same Odoo-shaped key, different meanings per tenant.
VOCABULARIES: dict[str, tuple[str, str, str, str]] = {
    TENANT: ("OrbitalDepot", "TRANSFERS_TO", "OrbitalDepot", "transfers-to"),
    OTHER_TENANT: ("AgingCave", "SUPPLIES", "AgingCave", "supplies"),
}
NAMESPACE = "res.partner"
KEY = {
    "provider": "odoo",
    "fromobjecttype": "res_partner",
    "toobjecttype": "res_partner",
    "associationcategory": "PLASTICOS_LOAD",
    "associationtypeid": 1,
}


def golden_request() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(GOLDEN_REQUEST.read_text(encoding="utf-8"))
    return loaded


def tenant_spec(tenant: str, *, key: dict[str, Any] | None = None) -> dict[str, Any]:
    subject, relation, obj, entity_type = VOCABULARIES[tenant]
    return {
        "domain": {"id": tenant, "name": "synthetic", "version": "0.1.0"},
        "ontology": {
            "nodes": [{"label": subject, "properties": [{"name": "node_id", "required": True}]}],
            "edges": [
                {
                    "type": relation,
                    "from": subject,
                    "to": obj,
                    "direction": "DIRECTED",
                    "managedby": "sync",
                }
            ],
        },
        "sync": {
            "endpoints": [
                {
                    "path": "/v1/sync/nodes",
                    "targetnode": subject,
                    "idproperty": "node_id",
                    "batchstrategy": "UNWINDMERGE",
                    "refnamespace": NAMESPACE,
                },
                {
                    "path": f"/v1/sync/{entity_type}",
                    "targetedge": relation,
                    "fromnode": subject,
                    "tonode": obj,
                    "batchstrategy": "UNWINDMERGE",
                    "observedfrom": [key or KEY],
                },
            ]
        },
    }


def router_over(root: Path, specs: dict[str, dict[str, Any]]) -> PacketRouter:
    for tenant, spec in specs.items():
        (root / tenant).mkdir(parents=True)
        (root / tenant / "spec.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    return PacketRouter(gate_url="https://gate-node:8080", domain_reader=DomainYamlReader(root))


def ack(tenant: str, *, created: int = 1, replayed: int = 0) -> Any:
    return create_transport_packet(
        action="sync",
        payload={
            "status": "success",
            "entity_type": VOCABULARIES[tenant][3],
            "synced_count": 1,
            "created_count": created,
            "replayed_count": replayed,
        },
        tenant=tenant,
        source_node="gate",
        destination_node="enrichment-engine",
        reply_to="gate",
    )


def inbound(payload: Any, *, tenant: str = TENANT, attested: str | None = "odoo") -> Any:
    """The child packet Gate dispatches: re-authored by Gate, naming the attested caller."""
    base = create_transport_packet(
        action=ACTION,
        payload=payload if isinstance(payload, dict) else {"body": payload},
        tenant=tenant,
        source_node="gate",
        destination_node="enrichment-engine",
        reply_to="gate",
    )
    return base.derive(
        provenance=RoutingProvenance(
            origin_kind="gate",
            requested_action=ACTION,
            resolved_by_gate=True,
            original_source_node=attested,
        )
    )


class Spy:
    """Counts mapping resolutions and Gate sends through the real router."""

    def __init__(self, router: PacketRouter, gate: Any) -> None:
        self.router = router
        self.resolutions = 0
        original = router.observed_association_contract

        def counting(*args: Any, **kwargs: Any) -> Any:
            self.resolutions += 1
            return original(*args, **kwargs)

        router.observed_association_contract = counting  # type: ignore[method-assign]
        self.execute = AsyncMock(
            side_effect=gate if isinstance(gate, Exception) else None,
            return_value=None if isinstance(gate, Exception) else gate,
        )

    @property
    def sends(self) -> int:
        return self.execute.await_count


ENABLED_ENV = {
    "L9_OBSERVED_ASSOCIATION_INGEST_ENABLED": "true",
    "OBSERVED_ASSOCIATION_SEND_ENABLED": "true",
    "L9_OBSERVED_ASSOCIATION_INGEST_SOURCES_JSON": '{"odoo": ["odoo"]}',
}


@pytest.fixture
def env() -> Iterator[dict[str, str]]:
    """Each test edits a copy of the fully-enabled environment; settings re-read."""
    values = dict(ENABLED_ENV)
    with patch.dict(os.environ, {}, clear=False):
        for name in ENABLED_ENV:
            os.environ.pop(name, None)
        yield values
    get_settings.cache_clear()


async def call(
    router: PacketRouter,
    env: dict[str, str],
    payload: Any,
    *,
    tenant: str = TENANT,
    attested: str | None = "odoo",
    gate: Any = None,
    packet: Any = "default",
) -> tuple[dict[str, Any], Spy]:
    spy = Spy(router, gate if gate is not None else ack(tenant))
    with (
        patch.dict(os.environ, env),
        patch.object(router._client, "execute", spy.execute),
        patch.object(ingest_module, "_router", lambda: router),
        patch("app.engines.packet_router.asyncio.sleep", new_callable=AsyncMock),
    ):
        get_settings.cache_clear()
        if packet == "default":
            packet = inbound(payload, tenant=tenant, attested=attested)
        result = await handle_observed_association_ingest(tenant, payload, packet)
    get_settings.cache_clear()
    return result, spy


@pytest.fixture
def router(tmp_path: Path) -> PacketRouter:
    return router_over(tmp_path / "domains", {t: tenant_spec(t) for t in VOCABULARIES})


# ── Positive path and replay ──────────────────────────────────────────────────


async def test_the_callers_correlation_id_is_sent_on_not_the_packet_id(
    router: PacketRouter, env: dict[str, str]
) -> None:
    packet = inbound(golden_request())
    header = packet.header
    assert header.correlation_id != str(header.packet_id), "each hop has a packet id of its own"
    _, spy = await call(router, env, golden_request(), packet=packet)
    assert spy.execute.await_args.kwargs["correlation_id"] == header.correlation_id


async def test_the_golden_request_syncs_with_ceg_verification(
    router: PacketRouter, env: dict[str, str]
) -> None:
    result, spy = await call(router, env, golden_request())
    assert result["outcome"] == "synced"
    assert result["status"] == "SYNCED"
    assert result["mapping_verification"] == "MAPPING_VERIFIED_BY_CEG"
    assert (result["created"], result["replayed"]) == (True, False)
    assert result["source_ref"] == "odoo:plasticos.load/42#pickup_partner_id->delivery_partner_id"
    assert result["evidence_ref"].startswith("evidence:odoo:association:")
    assert spy.resolutions == 1 and spy.sends == 1
    (row,) = spy.execute.await_args.kwargs["payload"]["batch"]
    assert row["from_id"] == "res.partner:101" and row["to_id"] == "res.partner:202"
    assert row["observed_association"] == KEY
    assert row["confidence"] == 1.0
    assert (row["assertion_status"], row["polarity"]) == ("observed", "positive")


async def test_e09_the_row_carries_no_time_or_revision_field(
    router: PacketRouter, env: dict[str, str]
) -> None:
    _result, spy = await call(router, env, golden_request())
    (row,) = spy.execute.await_args.kwargs["payload"]["batch"]
    for name in ("source_revision", "observed_at", "expires_at"):
        assert row.get(name) is None


async def test_a_replay_sends_the_identical_row_and_reports_replayed(
    router: PacketRouter, env: dict[str, str]
) -> None:
    first, first_spy = await call(router, env, golden_request())
    again, again_spy = await call(
        router, env, golden_request(), gate=ack(TENANT, created=0, replayed=1)
    )
    assert again["outcome"] == "synced"
    assert (again["created"], again["replayed"]) == (False, True)
    assert again["evidence_ref"] == first["evidence_ref"]
    assert again["source_ref"] == first["source_ref"]
    first_call = first_spy.execute.await_args.kwargs
    again_call = again_spy.execute.await_args.kwargs
    assert again_call["payload"] == first_call["payload"]
    assert again_call["idempotency_key"] == first_call["idempotency_key"]


# ── E03: flags ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "off",
    ["L9_OBSERVED_ASSOCIATION_INGEST_ENABLED", "OBSERVED_ASSOCIATION_SEND_ENABLED"],
)
async def test_e03_either_flag_off_refuses_disabled_and_sends_nothing(
    router: PacketRouter, env: dict[str, str], off: str
) -> None:
    env[off] = "false"
    result, spy = await call(router, env, golden_request())
    assert (result["outcome"], result["status"]) == ("refused", "DISABLED")
    assert spy.resolutions == 0 and spy.sends == 0


def test_e03_both_flags_and_the_source_map_default_off() -> None:
    from app.core.config import Settings

    fields = Settings.model_fields
    assert fields["l9_observed_association_ingest_enabled"].default is False
    assert fields["observed_association_send_enabled"].default is False
    assert fields["l9_observed_association_ingest_sources_json"].default == ""
    with patch.dict(os.environ, {}, clear=False):
        for name in ENABLED_ENV:
            os.environ.pop(name, None)
        assert Settings().observed_association_ingest_sources == {}


@pytest.mark.parametrize(
    "raw",
    ["not json", '["odoo"]', '{"odoo": "odoo"}', '{"odoo": [1]}', '{"": ["odoo"]}'],
    ids=["not-json", "list", "string-nodes", "int-node", "blank-provider"],
)
def test_a_malformed_source_map_binds_no_provider(raw: str) -> None:
    from app.core.config import Settings

    assert (
        Settings(
            l9_observed_association_ingest_sources_json=raw
        ).observed_association_ingest_sources
        == {}
    )


# ── E04: provider binding ─────────────────────────────────────────────────────


async def test_e04_an_attested_odoo_caller_is_admitted(
    router: PacketRouter, env: dict[str, str]
) -> None:
    result, spy = await call(router, env, golden_request(), attested="odoo")
    assert result["status"] == "SYNCED" and spy.sends == 1


@pytest.mark.parametrize(
    ("sources", "attested", "packet"),
    [
        ('{"odoo": ["odoo"]}', "odoo-gl", "default"),
        ('{"odoo": ["odoo"]}', None, "default"),
        ('{"odoo": ["odoo"]}', "odoo", None),
        ("", "odoo", "default"),
        ('{"other": ["odoo"]}', "odoo", "default"),
    ],
    ids=["other-node", "no-original-source", "no-packet", "empty-map", "provider-not-in-map"],
)
async def test_e04_an_unbound_caller_is_refused_before_resolution_or_send(
    router: PacketRouter,
    env: dict[str, str],
    sources: str,
    attested: str | None,
    packet: Any,
) -> None:
    env["L9_OBSERVED_ASSOCIATION_INGEST_SOURCES_JSON"] = sources
    result, spy = await call(router, env, golden_request(), attested=attested, packet=packet)
    assert (result["outcome"], result["status"]) == ("refused", "PROVIDER_NOT_BOUND")
    assert spy.resolutions == 0 and spy.sends == 0


async def test_a_missing_provider_is_invalid_input_before_binding(
    router: PacketRouter, env: dict[str, str]
) -> None:
    payload = golden_request()
    del payload["provider"]
    result, spy = await call(router, env, payload)
    assert (result["outcome"], result["status"]) == ("refused", "INVALID_INPUT")
    assert spy.resolutions == 0 and spy.sends == 0


async def test_a_malformed_request_is_invalid_input_with_nothing_sent(
    router: PacketRouter, env: dict[str, str]
) -> None:
    payload = golden_request()
    payload["association"]["from"]["record_id"] = 0
    result, spy = await call(router, env, payload)
    assert (result["outcome"], result["status"]) == ("refused", "INVALID_INPUT")
    assert "record_id" in result["detail"]
    assert spy.resolutions == 0 and spy.sends == 0


# ── E06 / E07: tenant and mapping ─────────────────────────────────────────────


async def test_e06_the_tenant_is_the_packets_never_the_payloads(
    tmp_path: Path, env: dict[str, str]
) -> None:
    # Only the other tenant declares the key; a call for TENANT cannot reach it.
    only_other = router_over(tmp_path / "domains", {OTHER_TENANT: tenant_spec(OTHER_TENANT)})
    payload = golden_request()
    result, spy = await call(only_other, env, payload, tenant=TENANT)
    assert result["status"] == "CONTRACT_NOT_DECLARED" and spy.sends == 0
    # The same body under the other tenant resolves that tenant's own relation.
    other, other_spy = await call(only_other, env, payload, tenant=OTHER_TENANT)
    assert other["status"] == "SYNCED"
    assert other_spy.execute.await_args.kwargs["tenant"] == OTHER_TENANT


@pytest.mark.parametrize(
    "spec_key",
    [
        {**KEY, "associationcategory": "OTHER_LOAD"},
        {**KEY, "associationtypeid": 2},
        {**KEY, "provider": "other"},
    ],
    ids=["other-category", "other-type-id", "other-provider"],
)
async def test_e07_an_undeclared_mapping_is_refused_before_any_send(
    tmp_path: Path, env: dict[str, str], spec_key: dict[str, Any]
) -> None:
    router = router_over(tmp_path / "domains", {TENANT: tenant_spec(TENANT, key=spec_key)})
    result, spy = await call(router, env, golden_request())
    assert (result["outcome"], result["status"]) == ("refused", "CONTRACT_NOT_DECLARED")
    assert spy.resolutions == 1 and spy.sends == 0


async def test_e07_an_ambiguous_mapping_is_refused_before_any_send(
    tmp_path: Path, env: dict[str, str]
) -> None:
    spec = tenant_spec(TENANT)
    duplicate = copy.deepcopy(spec["sync"]["endpoints"][1])
    duplicate["path"] = "/v1/sync/transfers-to-again"
    spec["sync"]["endpoints"].append(duplicate)
    router = router_over(tmp_path / "domains", {TENANT: spec})
    result, spy = await call(router, env, golden_request())
    assert result["status"] == "CONTRACT_NOT_DECLARED" and spy.sends == 0


# ── E08: outcome mapping ──────────────────────────────────────────────────────


def _failure(error: str) -> Any:
    return ack(TENANT).derive(
        packet_type="failure",
        source_node="graph-engine",
        destination_node="enrichment-engine",
        reply_to="graph-engine",
        payload={"status": "failed", "error": error, "message": error},
    )


@pytest.mark.parametrize(
    ("gate", "outcome", "status"),
    [
        (GateConnectionError("gate down"), "retryable", "TRANSPORT_UNAVAILABLE"),
        (GateHTTPError("overloaded", status_code=503), "retryable", "TRANSPORT_UNAVAILABLE"),
        (GateHTTPError("unprocessable", status_code=422), "retryable", "NOT_ACKNOWLEDGED"),
        (_failure("AnyWorkerError"), "retryable", "NOT_ACKNOWLEDGED"),
        (
            create_transport_packet(
                action="sync",
                payload={"status": "success", "entity_type": "transfers-to", "synced_count": 1},
                tenant=TENANT,
                source_node="gate",
                destination_node="enrichment-engine",
                reply_to="gate",
            ),
            "retryable",
            "NOT_ACKNOWLEDGED",
        ),
        (_failure("ObservedAssociationRejectedError"), "refused", "MAPPING_REJECTED_BY_CEG"),
    ],
    ids=["unreachable", "gate-5xx", "gate-4xx", "failure-packet", "node-ack", "ceg-rejected"],
)
async def test_e08_only_a_full_cross_checked_ack_is_synced(
    router: PacketRouter, env: dict[str, str], gate: Any, outcome: str, status: str
) -> None:
    result, _spy = await call(router, env, golden_request(), gate=gate)
    assert (result["outcome"], result["status"]) == (outcome, status)
    assert result["created"] is False and result["replayed"] is False
    assert result["mapping_verification"] != "MAPPING_VERIFIED_BY_CEG"
    assert result["evidence_ref"] is not None


def test_a_synced_core_answer_without_exactly_one_row_is_not_delivered() -> None:
    from app.engines.observed_association_contract import MAPPING_VERIFIED_BY_CEG
    from app.services.crm.observed_association_core import (
        ObservedRelationshipResult,
        ProducerStatus,
    )

    core = ObservedRelationshipResult(
        ProducerStatus.SYNCED,
        "acknowledged by CEG",
        "evidence:odoo:association:x",
        "odoo:a/1#b->c",
        {"created_count": 1, "replayed_count": 1},
        mapping_verification=MAPPING_VERIFIED_BY_CEG,
    )
    answer = ingest_module._from_core(core, "odoo:a/1#b->c")
    assert (answer["outcome"], answer["status"]) == ("retryable", "NOT_ACKNOWLEDGED")


def test_the_handler_never_emits_the_pull_path_statuses() -> None:
    statuses = set(ingest_module._OUTCOME_BY_STATUS)
    assert "PROVIDER_UNAVAILABLE" not in statuses
    assert "SOURCE_NOT_AVAILABLE" not in statuses

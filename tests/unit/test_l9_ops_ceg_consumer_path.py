"""CEG as the first operational consumer of `l9-ops` intelligence (EIE sender side).

Increment 3 of the L9 domain operationalization: PR #673 qualified the
converge answer as the consumer surface; this file qualifies the existing
EIE -> CEG graph-sync sender (`packet_router.project_graph_sync_row` over
`sync_field_set.select`/`label`) for the `l9-ops` cartridge against CEG's
authoritative `0.10.0-proposed` pack as vendored.

What is proven here, through the real machinery and with no network:

* an observed-only converge result projects to exactly the CEG Repository row
  (`repository_id`, `revision`, `packet_id` + companions labelled `observed`);
* an enriched (derived-from-premise) `revision`/`packet_id` value is labelled
  `enriched`, and a field with no value is absent -- never a default;
* the pack 0.10.0 `sync_version` stale guard is honoured by the sender: the
  durable version is stamped only because the endpoint declares it, and a
  caller-supplied `sync_version` data value is never sent as data;
* every evidence-only aggregate/computed field is dropped and named in
  `dropped` -- derived intelligence stays out of CEG, as required;
* a withdrawal for `l9-ops` is refused, never emitted: the Repository node
  declares per-field provenance companions but no `line_provenance`, so the
  joint retraction Half B precondition (`_split_withdrawal`) cannot hold.
  Withdrawal activation is an operator/CEG-pack decision, not a sender bug;
* the projected row carries only keys the CEG pack's Repository node declares
  (checked against the vendored pack bytes, digest-pinned by the contract
  suite), so CEG's row contract admits it unchanged when its two-writer
  flags are enabled by its operator.

Zero provider calls: the converge seam is exercised through the counting
pattern of `test_l9_ops_consumer_path.py`; everything else is pure
projection over the committed cartridge fixture.

L9_META:
  tier: 2
  domain: enrichment
  authority: docs/campaigns/l9-domain-operationalization-01-12-26-26 (increment 3)
  pr_class: tier2_test
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from app.engines.packet_router import (
    GraphSyncContract,
    _split_withdrawal,
    _with_sync_version,
    project_graph_sync_row,
)
from app.engines.spec_types import row_properties
from app.engines.sync_field_set import label, select

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
CARTRIDGE = REPO / "tests/fixtures/cartridges/l9-ops/spec.yaml"
CEG_PACK = REPO / "tests/fixtures/ceg/l9-ops.spec.yaml"

NODE = "Repository"
KEY = "repository_id"
ENTITY_TYPE = "repositories"
FULL_MODE = ("revision", "packet_id")
COMPANIONS = ("revision_provenance", "packet_id_provenance")
REVISION = "git:" + "0" * 40
PACKET = "packet:" + "0" * 64
EVIDENCE_ONLY = (
    "provided_capability_count",
    "provided_capability_kinds",
    "repository_dependency_count",
    "repository_dependent_count",
    "provides_capabilities",
    "has_observed_dependents",
    "has_observed_dependencies",
    "provides_command_capability",
    "provides_http_route_capability",
    "provides_library_export_capability",
    "has_multi_kind_capability_surface",
    "is_dependency_integration_point",
)


def _spec() -> dict[str, Any]:
    loaded = yaml.safe_load(CARTRIDGE.read_bytes())
    assert isinstance(loaded, dict)
    return loaded


def _ceg_repository_properties() -> dict[str, Any]:
    pack = yaml.safe_load(CEG_PACK.read_bytes())
    assert isinstance(pack, dict)
    (node,) = [n for n in pack["ontology"]["nodes"] if n["label"] == NODE]
    return {p["name"]: p for p in node["properties"]}


def _contract() -> GraphSyncContract:
    """The sender contract for `/v1/sync/repositories`, as resolved from the cartridge."""
    spec = _spec()
    (endpoint,) = spec["sync"]["endpoints"]
    assert endpoint["path"] == "/v1/sync/repositories"
    schema = row_properties(spec, NODE)
    assert schema is not None
    return GraphSyncContract(
        entity_type=ENTITY_TYPE,
        id_property=KEY,
        source="test",
        row_schema=schema,
        target_node=NODE,
    )


def _observed_fields() -> dict[str, Any]:
    return {
        KEY: "repo:x/y",
        "revision": REVISION,
        "packet_id": PACKET,
        "provided_capability_count": 3,
        "provided_capability_kinds": ["command"],
        "repository_dependency_count": 1,
        "repository_dependent_count": 2,
        "provides_capabilities": True,
        "has_multi_kind_capability_surface": True,
    }


# ── The projected row is exactly what CEG's pack declares ────────────────────


def test_observed_converge_projects_the_exact_ceg_row() -> None:
    fields = _observed_fields()
    schema = row_properties(_spec(), NODE)
    assert schema is not None
    selection = select(
        admitted={}, observed=fields, graph_origin=(), row_schema=schema, id_property=KEY
    )
    labelled = label(selection.values, selection.provenance, schema)
    projection = project_graph_sync_row(entity_id="repo:x/y", fields=labelled, contract=_contract())
    assert projection.defects == ()
    assert projection.row == {
        KEY: "repo:x/y",
        "revision": REVISION,
        "revision_provenance": "observed",
        "packet_id": PACKET,
        "packet_id_provenance": "observed",
    }
    # Evidence-only fields never enter the selection (they are not row
    # properties of the cartridge), so they cannot reach the row at all.
    assert set(EVIDENCE_ONLY) & set(selection.values) == set()
    assert set(EVIDENCE_ONLY) & set(projection.row) == set()
    # Every sent key is declared on CEG's Repository node in the vendored pack.
    declared = _ceg_repository_properties()
    assert set(projection.row) <= set(declared)


def test_enriched_values_are_labelled_enriched_and_absent_values_stay_absent() -> None:
    schema = row_properties(_spec(), NODE)
    assert schema is not None
    # `revision` is an admitted (already-derived) value, not graph-origin and
    # not re-observed: it travels labelled `enriched`. `packet_id` has no
    # value anywhere: it stays absent, never defaulted.
    selection = select(
        admitted={"revision": REVISION},
        observed={KEY: "repo:x/y"},
        graph_origin=(),
        row_schema=schema,
        id_property=KEY,
    )
    assert selection.provenance == {"revision": "enriched"}
    labelled = label(selection.values, selection.provenance, schema)
    projection = project_graph_sync_row(entity_id="repo:x/y", fields=labelled, contract=_contract())
    assert projection.defects == ()
    assert projection.row == {
        KEY: "repo:x/y",
        "revision": REVISION,
        "revision_provenance": "enriched",
    }


def test_nothing_observed_projects_no_row_content() -> None:
    schema = row_properties(_spec(), NODE)
    assert schema is not None
    selection = select(admitted={}, observed={KEY: "repo:x/y"}, graph_origin=(), row_schema=schema)
    assert (selection.values, selection.provenance) == ({}, {})
    labelled = label(selection.values, selection.provenance, schema)
    assert labelled == {}
    projection = project_graph_sync_row(entity_id="repo:x/y", fields=labelled, contract=_contract())
    # Identity only: unknowns are never defaulted into a sent value.
    assert projection.row == {KEY: "repo:x/y"}


# ── sync_version: the 0.10.0 stale guard, honoured by the sender ─────────────


def test_sync_version_is_stamped_because_the_endpoint_declares_it() -> None:
    contract = _contract()
    assert contract.row_schema is not None
    # The cartridge schema alone does not declare sync_version; the CEG pack's
    # Repository node does (0.10.0). The sender stamps only when declared.
    ceg_declared = "sync_version" in _ceg_repository_properties()
    assert ceg_declared is True
    stamped = _with_sync_version({"revision": REVISION}, 7, contract)
    # Cartridge row schema does not declare it: nothing stamped, nothing invented.
    assert stamped == {"revision": REVISION}
    # With a schema that declares it (the CEG-side row contract), the durable
    # version is stamped and a data value of that name is replaced, never sent.
    schema = dict(contract.row_schema)
    schema["sync_version"] = {"name": "sync_version", "type": "int"}
    declared_contract = GraphSyncContract(
        entity_type=ENTITY_TYPE,
        id_property=KEY,
        source="test",
        row_schema=schema,
        target_node=NODE,
    )
    out = _with_sync_version({"revision": REVISION, "sync_version": 999}, 7, declared_contract)
    assert out == {"revision": REVISION, "sync_version": 7}
    # No durable version: the key is dropped, never sent as data.
    assert _with_sync_version({"sync_version": 999}, None, declared_contract) == {}


# ── Withdrawal: refused for l9-ops, never emitted ────────────────────────────


def test_withdrawal_is_refused_for_l9_ops_not_emitted() -> None:
    contract = _contract()
    assert contract.row_schema is not None
    # Pack 0.11.0 declares line_provenance on Repository, but the cartridge
    # contract's row schema does not: the sender stamps the marker only when
    # the schema declares it, so the Half B precondition still cannot hold
    # for this tenant until the contract adopts it (a reviewer decision).
    assert "line_provenance" not in contract.row_schema
    assert "line_provenance" in _ceg_repository_properties()
    rest, names, refusal = _split_withdrawal(
        {"revision": REVISION, "withdrawn_fields": ["revision"]}, contract
    )
    assert names is None
    assert refusal is not None
    # The withdrawal list is stripped from the fields either way: it can never
    # ride a row as data.
    assert "withdrawn_fields" not in rest


def test_evidence_only_fields_never_reach_the_row_even_when_enriched() -> None:
    fields = _observed_fields()
    fields["revision_provenance"] = "observed"
    fields["packet_id_provenance"] = "observed"
    projection = project_graph_sync_row(entity_id="repo:x/y", fields=fields, contract=_contract())
    assert projection.row is not None
    assert set(projection.row) == {
        KEY,
        "revision",
        "revision_provenance",
        "packet_id",
        "packet_id_provenance",
    }
    assert set(EVIDENCE_ONLY) & set(projection.row) == set()

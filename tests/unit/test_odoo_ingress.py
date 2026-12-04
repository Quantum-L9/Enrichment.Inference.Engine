"""
tests/unit/test_odoo_ingress.py

The Odoo ingress adapter (app/services/crm/odoo_ingress.py): the golden
request translates to exactly the contract's fact and source ref (E12), every
malformed request is refused (E05), the golden fixtures are the pack's bytes,
and the adapter is structural only (no Odoo client, grammar imported not
copied; P02). The fixtures are the campaign's synthetic golden examples.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app.engines import observed_association_contract as key_grammar
from app.services.crm import odoo_ingress
from app.services.crm.observed_association_core import ObservedAssociationFact
from app.services.crm.odoo_ingress import OdooIngressRefusedError, translate

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "tests/fixtures/observed_association_ingest"
REQUEST = FIXTURES / "observed-association-ingest.v1.request.example.json"
RESULT = FIXTURES / "observed-association-ingest.v1.result.example.json"
# The campaign pack's SHA256SUMS for the two golden files (CONTRACTS.md).
GOLDEN_SHA256 = {
    REQUEST: "b5deaecbb5d3675e0c5e856d5cabad1707016fe32d8783bcfc29631c2fb67b5e",
    RESULT: "4235bd0e225b2fb6aa490beeb21aff8ae9ef0bc82442b1d50fdf53237b8e00a0",
}


def _golden() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(REQUEST.read_text(encoding="utf-8"))
    return loaded


@pytest.mark.parametrize("path", sorted(GOLDEN_SHA256), ids=lambda p: p.name)
def test_e12_the_golden_fixtures_are_the_packs_bytes(path: Path) -> None:
    assert hashlib.sha256(path.read_bytes()).hexdigest() == GOLDEN_SHA256[path]


def test_e12_the_golden_request_translates_to_the_contract_fact() -> None:
    fact, source_ref = translate(_golden())
    assert fact == ObservedAssociationFact(
        provider="odoo",
        from_object_type="res_partner",
        from_record_id="101",
        to_object_type="res_partner",
        to_record_id="202",
        category="PLASTICOS_LOAD",
        type_id=1,
    )
    assert (
        fact.provider,
        fact.from_object_type,
        fact.to_object_type,
        fact.category,
        fact.type_id,
    ) == (
        "odoo",
        "res_partner",
        "res_partner",
        "PLASTICOS_LOAD",
        1,
    )
    assert source_ref == "odoo:plasticos.load/42#pickup_partner_id->delivery_partner_id"


def test_translation_is_data_driven_not_a_model_list() -> None:
    request = _golden()
    request["association"]["source_model"] = "x.y_z"
    request["association"]["from"]["model"] = "a.b"
    request["association"]["to"]["model"] = "c"
    fact, source_ref = translate(request)
    assert (fact.from_object_type, fact.to_object_type, fact.category) == ("a_b", "c", "X_Y_Z")
    assert source_ref.startswith("odoo:x.y_z/42#")


Mutation = Callable[[dict[str, Any]], None]


def _set(path: tuple[str, ...], value: Any) -> Mutation:
    def mutate(request: dict[str, Any]) -> None:
        target = request
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value

    return mutate


def _drop(path: tuple[str, ...]) -> Mutation:
    def mutate(request: dict[str, Any]) -> None:
        target = request
        for key in path[:-1]:
            target = target[key]
        del target[path[-1]]

    return mutate


MALFORMED: dict[str, Mutation] = {
    "unknown-top-key": _set(("extra",), 1),
    "unknown-association-key": _set(("association", "extra"), 1),
    "unknown-endpoint-key": _set(("association", "from", "extra"), 1),
    "tenant-key": _set(("tenant",), "orbit-yard"),
    "tenant-id-key": _set(("association", "tenant_id"), "orbit-yard"),
    "org-id-key": _set(("association", "from", "org_id"), "x"),
    "observed-at": _set(("association", "observed_at"), "2026-01-01T00:00:00Z"),
    "source-revision": _set(("source_revision",), 3),
    "list-for-association": _set(("association",), []),
    "list-for-endpoint": _set(
        ("association", "to"), [{"model": "a", "record_id": 2, "field": "b"}]
    ),
    "bool-record-id": _set(("association", "from", "record_id"), True),
    "zero-record-id": _set(("association", "to", "record_id"), 0),
    "string-record-id": _set(("association", "to", "record_id"), "202"),
    "bool-source-record-id": _set(("association", "source_record_id"), True),
    "zero-source-record-id": _set(("association", "source_record_id"), 0),
    "dotted-field": _set(("association", "from", "field"), "a.b"),
    "upper-field": _set(("association", "from", "field"), "Field"),
    "bad-model": _set(("association", "from", "model"), "Res.Thing"),
    "source-model-over-63": _set(("association", "source_model"), "a" * 65),
    "from-equals-to": _set(
        ("association", "to"), {"model": "res.partner", "record_id": 101, "field": "b"}
    ),
    "wrong-contract": _set(("contract",), "l9.observed_association_ingest/v2"),
    "missing-contract": _drop(("contract",)),
    "missing-to": _drop(("association", "to")),
    "bad-provider": _set(("provider",), "Odoo!"),
}


@pytest.mark.parametrize("name", sorted(MALFORMED))
def test_e05_a_malformed_request_is_refused_whole(name: str) -> None:
    request = copy.deepcopy(_golden())
    MALFORMED[name](request)
    with pytest.raises(OdooIngressRefusedError) as refused:
        translate(request)
    assert refused.value.code == "INVALID_INPUT"
    assert refused.value.detail


@pytest.mark.parametrize("payload", [[_golden()], "x", None])
def test_e05_a_batch_or_non_object_is_refused(payload: Any) -> None:
    with pytest.raises(OdooIngressRefusedError):
        translate(payload)


def test_a_tenant_key_is_refused_with_the_reason() -> None:
    request = _golden()
    request["tenant"] = "orbit-yard"
    with pytest.raises(OdooIngressRefusedError, match="tenant comes from the packet"):
        translate(request)


def test_a_category_over_64_characters_fails_the_key_grammar() -> None:
    # A source model is capped at 63 characters, so the adapter cannot build a
    # longer category; the grammar it checks against refuses one regardless.
    assert key_grammar.PROVIDER_ASSOCIATION_CATEGORY.fullmatch("A" * 64) is not None
    assert key_grammar.PROVIDER_ASSOCIATION_CATEGORY.fullmatch("A" * 65) is None


def test_the_key_grammar_is_imported_not_copied() -> None:
    assert odoo_ingress.PROVIDER_TOKEN is key_grammar.PROVIDER_TOKEN
    assert odoo_ingress.PROVIDER_OBJECT_TYPE is key_grammar.PROVIDER_OBJECT_TYPE
    assert odoo_ingress.PROVIDER_ASSOCIATION_CATEGORY is key_grammar.PROVIDER_ASSOCIATION_CATEGORY


def test_p02_the_adapter_never_imports_the_odoo_client_or_writeback() -> None:
    tree = ast.parse((REPO / "app/services/crm/odoo_ingress.py").read_text(encoding="utf-8"))
    imported = {
        node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
    } | {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    assert not any("odoo_client" in name or "writeback" in name for name in imported)


def test_p01_the_crm_registry_is_unchanged() -> None:
    from app.services.crm import registered_crm_providers

    # The adapter is not a CRM client: the registry keeps exactly its three keys.
    assert tuple(registered_crm_providers()) == ("hubspot", "odoo", "salesforce")

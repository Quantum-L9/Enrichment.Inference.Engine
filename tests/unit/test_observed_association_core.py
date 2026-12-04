"""
tests/unit/test_observed_association_core.py

The provider-neutral observed-association core (app/services/crm/observed_association_core.py):
HubSpot's evidence identity is byte-identical after the move (E01), the moved
symbols are the producer's (re-export, not copies), the core and the ingest
handler never load the HubSpot producer (E02), and the new modules carry no
provider or business vocabulary (E10). Synthetic values only.
"""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.engines.observed_association_contract import ObservedRelationshipContract
from app.engines.packet_router import RelationshipSyncContract
from app.services.crm import observed_association_core as core
from app.services.crm import observed_relationship_producer as producer
from app.services.crm.hubspot_client import HubSpotAssociation

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
CORE = REPO / "app/services/crm/observed_association_core.py"
ADAPTER = REPO / "app/services/crm/odoo_ingress.py"
HANDLER = REPO / "app/engines/observed_association_ingest.py"


def _contract(**overrides: Any) -> ObservedRelationshipContract:
    fields: dict[str, Any] = {
        "sync": RelationshipSyncContract("stocks", "STOCKS", "OrbitalDepot", "PropellantGrade"),
        "provider": "hubspot",
        "from_object_type": "companies",
        "to_object_type": "deals",
        "association_category": "HUBSPOT_DEFINED",
        "association_type_id": 342,
        "subject_ref_namespace": "orbit-yard.subject",
        "object_ref_namespace": "orbit-yard.object",
        "mapping_fingerprint": "sha256:synthetic",
    }
    fields.update(overrides)
    return ObservedRelationshipContract(**fields)


def _pre_move_evidence_ref(tenant: str, contract: ObservedRelationshipContract, a: Any) -> str:
    """The digest exactly as the producer computed it before the core existed."""
    identity = {
        "tenant": tenant,
        "provider": "hubspot",
        "from": [a.from_object_type, a.from_record_id],
        "to": [a.to_object_type, a.to_record_id],
        "category": contract.association_category,
        "type_id": contract.association_type_id,
        "ref_namespaces": [contract.subject_ref_namespace, contract.object_ref_namespace],
    }
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode("utf-8")).hexdigest()
    return f"evidence:hubspot:association:{digest[:24]}"


@pytest.mark.parametrize("tenant", ["orbit-yard", "cave-works"])
def test_e01_hubspot_evidence_ref_is_byte_identical_after_the_move(tenant: str) -> None:
    association = HubSpotAssociation(
        "companies", "1001", "deals", "2002", "HUBSPOT_DEFINED", 342, None
    )
    contract = _contract()
    expected = _pre_move_evidence_ref(tenant, contract, association)
    assert producer.observed_evidence_ref(tenant, contract, association) == expected
    fact = core.ObservedAssociationFact(
        "hubspot", "companies", "1001", "deals", "2002", "HUBSPOT_DEFINED", 342
    )
    assert core.observed_evidence_ref(tenant, contract, fact) == expected


def test_the_evidence_ref_is_scoped_by_provider() -> None:
    contract = _contract()
    hub = core.ObservedAssociationFact("hubspot", "a", "1", "b", "2", "C", 1)
    other = core.ObservedAssociationFact("odoo", "a", "1", "b", "2", "C", 1)
    assert core.observed_evidence_ref("t", contract, hub).startswith(
        "evidence:hubspot:association:"
    )
    assert core.observed_evidence_ref("t", contract, other).startswith("evidence:odoo:association:")
    assert (
        core.observed_evidence_ref("t", contract, hub).split(":")[-1]
        != core.observed_evidence_ref("t", contract, other).split(":")[-1]
    )


def test_moved_symbols_are_defined_once_and_re_exported_by_the_producer() -> None:
    assert producer.ProducerStatus is core.ProducerStatus
    assert producer.ObservedRelationshipResult is core.ObservedRelationshipResult
    assert producer.OBSERVED_MEMBERSHIP_CONFIDENCE == core.OBSERVED_MEMBERSHIP_CONFIDENCE == 1.0


@pytest.mark.parametrize(
    ("fact", "tenant"),
    [
        (core.ObservedAssociationFact("p", "", "1", "b", "2", "C", 1), "t"),
        (core.ObservedAssociationFact("p", "a", "1", "b", "2", "C", 0), "t"),
        (core.ObservedAssociationFact("p", "a", "1", "b", "2", "C", True), "t"),
        (core.ObservedAssociationFact("p", "a", " ", "b", "2", "C", 1), "t"),
        (core.ObservedAssociationFact("p", "a", "1", "b", "2", "C", 1), " "),
        (core.ObservedAssociationFact("", "a", "1", "b", "2", "C", 1), "t"),
    ],
    ids=[
        "blank-type",
        "zero-type-id",
        "bool-type-id",
        "blank-record",
        "blank-tenant",
        "blank-provider",
    ],
)
async def test_a_defective_fact_is_invalid_input_and_reaches_nothing(
    fact: core.ObservedAssociationFact, tenant: str
) -> None:
    router = AsyncMock()
    router.observed_association_contract = AsyncMock()
    result = await core.assert_observed_association(
        tenant_id=tenant,
        fact=fact,
        source_ref="src",
        router=router,
        correlation_id=None,
        send_observed_association=True,
    )
    assert result.status is core.ProducerStatus.INVALID_INPUT
    router.observed_association_contract.assert_not_called()
    router.notify_relationship_sync.assert_not_called()


def _imports(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            names.add(node.module or "")
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
        elif isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
    return names


@pytest.mark.parametrize("path", [CORE, ADAPTER, HANDLER], ids=lambda p: p.name)
def test_e02_the_new_modules_never_load_the_hubspot_producer_or_client(path: Path) -> None:
    imported = _imports(path)
    assert not any("observed_relationship_producer" in name for name in imported)
    assert not any("hubspot" in name for name in imported)
    assert "produce_observed_relationship" not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", [CORE, ADAPTER, HANDLER], ids=lambda p: p.name)
def test_e10_the_new_modules_hold_no_business_vocabulary(path: Path) -> None:
    source = path.read_text(encoding="utf-8").lower()
    for word in ("exclusion", "facility", "supplier", "buyer", "plasticos", "partner"):
        assert word not in source, (path.name, word)


def test_e10_the_core_names_no_provider() -> None:
    source = CORE.read_text(encoding="utf-8").lower()
    assert "odoo" not in source
    assert "hubspot" not in source

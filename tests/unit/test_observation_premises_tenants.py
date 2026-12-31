"""L9_OBSERVATION_PREMISES_TENANTS narrows the observation-premise flag to named tenants.

Odoo sends a PlasticOS request with both targets to research and observations of
what it already holds. With the flag on for its tenant such a request asks no
provider. These tests run that request through the real handler, loop, rules and
published cartridge; persistence and the provider are doubles.
"""

from __future__ import annotations

import copy
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import Settings, get_settings
from app.engines import handlers
from app.engines.convergence.observation_premises import premises_enabled
from app.engines.domain_yaml_reader import DomainYamlReader
from app.models.schemas import EnrichResponse
from app.services.side_effect_coordinator import get_side_effect_coordinator

pytestmark = pytest.mark.unit

FLAG = "l9_observation_premises_enabled"
TENANTS = "l9_observation_premises_tenants"
READER = DomainYamlReader(Path(__file__).resolve().parents[2] / "domains", require_published=True)
# As Odoo's `plasticos_gate` builds it: an empty mapped field is a target, a held one an observation.
REQUEST = {
    "contract": "eie.converge.request/v2",
    "cartridge": {"id": "plasticos", "version": READER.load("plasticos").version},
    "node": "Facility",
    "targets": [{"field": "contamination_tolerance", "type": {"type": "float"}}],
    "observations": [
        {
            "field": "capacity_tons_month",
            "value": 900.0,
            "unit": "short_ton/month",
            "source_kind": "odoo.field",
            "source_ref": "plasticos.facility.profile:1#capacity_tons_month",
        }
    ],
    "entity": {"id": "res.partner:1", "name": "Synthetic Recycling"},
    "object_type": "res.partner",
    "objective": "Research the empty fields",
    "max_passes": 1,
}


async def _provider_calls(
    enabled: bool, tenants: str, monkeypatch: pytest.MonkeyPatch
) -> tuple[int, dict[str, Any]]:
    monkeypatch.setattr(get_settings(), FLAG, enabled)
    monkeypatch.setattr(get_settings(), TENANTS, tenants)
    provider = AsyncMock(
        side_effect=lambda *_, **__: EnrichResponse(
            state="completed", fields={}, confidence=0.0, tokens_used=0
        )
    )
    get_side_effect_coordinator().reset_for_tests()
    with (
        patch("app.engines.handlers._domain_reader", READER),
        patch("app.engines.enrichment_orchestrator.enrich_entity", provider),
        patch("app.engines.handlers._persist_and_sync", AsyncMock()),
    ):
        try:
            result = await handlers.handle_converge("plasticos", copy.deepcopy(REQUEST))
        finally:
            get_side_effect_coordinator().reset_for_tests()
    return provider.await_count, result


async def test_naming_another_tenant_leaves_plasticos_exactly_as_with_the_flag_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls_off, off = await _provider_calls(False, "", monkeypatch)
    calls_named, named = await _provider_calls(True, "l9-ops", monkeypatch)
    assert calls_off == calls_named == 1
    assert named["convergence_reason"] == off["convergence_reason"] != "observation_premises_only"
    assert named["field_evidence"] == off["field_evidence"]
    assert named["fields"] == off["fields"]


async def test_the_flag_alone_would_stop_plasticos_research(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Why the list exists. If this ever passes a provider call, the list may be unnecessary."""
    calls, result = await _provider_calls(True, "", monkeypatch)
    assert calls == 0
    assert result["convergence_reason"] == "observation_premises_only"


@pytest.mark.parametrize(
    ("enabled", "listed", "tenant", "expected"),
    [
        (False, "acme", "acme", False),
        (True, "", "acme", True),
        (True, "  ", None, True),
        (True, "acme", "acme", True),
        (True, " beta , acme ", "acme", True),
        (True, "acme-2", "acme", False),
        (True, "acme", None, False),
        (True, ",", "acme", False),
    ],
)
def test_a_list_covers_exactly_the_tenants_it_names(
    enabled: bool, listed: str, tenant: str | None, expected: bool
) -> None:
    assert premises_enabled(SimpleNamespace(**{FLAG: enabled, TENANTS: listed}), tenant) is expected


def test_the_list_is_empty_by_default() -> None:
    assert Settings.model_fields[TENANTS].default == ""

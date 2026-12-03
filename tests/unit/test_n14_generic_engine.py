"""N14 (operator decision D14): the engine is generic; domain rules come from the cartridge.

Pins, in the PR-fast selection, the generic behavior that replaced removed
domain logic:

* the KB resolver indexes and injects no KB "rules" (``kb_rules`` stays 0 for
  the health contract);
* ``prompt_builder`` names no model of its own and no industry in its example.

The simulation demo (``simulation_bridge``) that held hard-coded plastics rules
was retired after N14, with its tests. ``NAryInferenceEngine``
(staged; it imports numpy, which is not a dependency) lost its default rules
without replacement.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock

import pytest
import yaml
from constellation_node_sdk.runtime.execution import execute_transport_packet
from constellation_node_sdk.runtime.handlers import clear_handlers, register_handler
from constellation_node_sdk.transport import create_transport_packet
from constellation_node_sdk.transport.errors import TransportAuthorizationError

from app.core.config import get_settings
from app.services.kb_resolver import KBResolver
from app.services.prompt_builder import SYSTEM_TEMPLATE, build_prompt

pytestmark = pytest.mark.unit


# ── kb_resolver ──────────────────────────────────────────────────────────────


def test_kb_resolver_injects_grades_never_rules(tmp_path: Path) -> None:
    (tmp_path / "ref.yaml").write_text(
        yaml.safe_dump(
            {
                "metadata": {"kbname": "ref"},
                "materialgrades": [{"gradeid": "g1", "description": "reference fragment"}],
                "inferencerules": [{"ruleid": "x", "confidence": 0.99, "conclusion": "c"}],
                "inference_rules": [{"name": "y"}],
            }
        ),
        encoding="utf-8",
    )
    resolver = KBResolver(tmp_path)
    out = resolver.resolve(kb_context="ref")
    assert resolver.index.total_rules == 0
    assert out["fragment_ids"] == ["grade:g1"]
    assert "c" not in out["context_text"].split()


def test_kb_resolver_with_no_yaml_is_empty(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("not a KB file", encoding="utf-8")
    resolver = KBResolver(tmp_path)
    assert resolver.index.is_loaded is False
    assert resolver.resolve(kb_context="anything")["context_text"] == ""


# ── prompt_builder ───────────────────────────────────────────────────────────


def test_build_prompt_model_defaults_to_settings() -> None:
    payload = build_prompt({"name": "x"}, "Thing", "enrich")
    assert payload["model"] == get_settings().perplexity_model


def test_build_prompt_keeps_an_explicit_model() -> None:
    assert build_prompt({"name": "x"}, "Thing", "enrich", model="sonar")["model"] == "sonar"


def test_system_prompt_names_no_industry() -> None:
    assert "plastic" not in SYSTEM_TEMPLATE.lower()
    assert "recycl" not in SYSTEM_TEMPLATE.lower()


# ── PREVIEW-01 / C-13 lockstep: `simulate` stays absent (auditor, #537) ──────
#
# Restored from the retired tests/test_simulation_bridge.py. Its
# TestSimulateIsNotARuntimeAction class was the only pin that `simulate` stays out
# of RUNTIME_ALLOWED_ACTIONS, get_handler_map() and the live SDK registry, and that
# the runtime refuses it even with a stale registration. Retiring the demo keeps
# that invariant (app/main.py, handlers.py and orchestration_layer.py still assert
# it); deleting its guards would leave it unpinned. The class body is unchanged.


class TestSimulateIsNotARuntimeAction:
    @pytest.fixture(autouse=True)
    def _clean_registry(self):
        clear_handlers()
        yield
        clear_handlers()

    def test_simulate_absent_from_runtime_allowed_actions(self):
        from app.main import RUNTIME_ALLOWED_ACTIONS, _build_runtime_config

        assert "simulate" not in RUNTIME_ALLOWED_ACTIONS
        assert "simulate" not in _build_runtime_config().allowed_actions

    def test_simulate_absent_from_handler_map(self):
        from app.engines.handlers import get_handler_map

        assert "simulate" not in get_handler_map()

    def test_orchestration_registry_does_not_register_simulate(self):
        """C-13 lockstep: the live SDK registry built at startup holds no `simulate`.

        Removing the action from RUNTIME_ALLOWED_ACTIONS and get_handler_map()
        is not enough on its own: orchestration_layer.register() is what the
        lifespan runs, so it must stop registering the handler too.
        """
        from constellation_node_sdk.runtime.handlers import registered_actions

        from app.engines.orchestration_layer import register as register_orchestration

        register_orchestration(kb=None, idem_store=None)
        assert "simulate" not in registered_actions()
        assert {"enrich", "converge", "discover", "writeback", "enrich-and-sync"} <= set(
            registered_actions()
        )

    @pytest.mark.asyncio
    async def test_sdk_runtime_refuses_simulate_even_with_a_registered_handler(self):
        """Allowed-actions is checked before dispatch: a stale registration cannot route it."""
        from app.main import NODE_NAME, RUNTIME_ALLOWED_ACTIONS

        handler = AsyncMock(return_value={"status": "completed"})
        register_handler("simulate", handler)
        packet = create_transport_packet(
            action="simulate",
            payload={"crm_field_names": ["name"], "customer_name": "Acme"},
            tenant="acme",
            source_node="gate",
            destination_node=NODE_NAME,
            reply_to="gate",
        )
        with pytest.raises(TransportAuthorizationError, match="action not allowed: simulate"):
            await execute_transport_packet(
                packet,
                node_name=NODE_NAME,
                dev_mode=True,
                allowed_actions=RUNTIME_ALLOWED_ACTIONS,
            )
        handler.assert_not_awaited()

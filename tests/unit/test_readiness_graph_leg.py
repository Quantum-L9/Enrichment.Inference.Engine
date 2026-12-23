"""Lane L10-g (H8): readiness while the converge graph leg cannot send.

The converge graph leg (``converge_graph_sync_enabled``, default on) sends
every graph sync through Gate at ``GATE_URL``. ``Settings.gate_url`` defaults
to a localhost placeholder, so before this lane a deployment that never set
``GATE_URL`` started Ready with a graph leg that could not send. Readiness now
answers 503 with ``status: not_ready`` and logs the reason
(``readiness_graph_leg_unsendable``, ``reason=graph_leg_enabled_gate_url_unset``).
With the graph leg off, or ``GATE_URL`` set, nothing is withheld.

Registration is disabled in every case, so registration alone would answer
Ready (``test_gate_registration.test_readiness_is_ready_when_registration_is_disabled``):
the graph-leg check is the only thing that can withhold readiness here.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from structlog.testing import capture_logs

from app import main as main_module
from app.core.config import Settings, get_settings

GATE_URL = "http://gate.test:8080"
#: Registration off, so only the graph-leg check can withhold readiness.
_MODULE_ENV = {"GATE_REGISTRATION_ENABLED": "false"}


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """This module's environment, with no GATE_URL and no graph-leg override.

    ``Settings`` also reads ``.env`` and ``.env.local``; a developer's dotenv
    file must not decide these cases, so no dotenv file is read here.
    """
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    # PostgreSQL and the provider key have their own cases (test_readiness_dependencies.py).
    monkeypatch.setattr(main_module, "unready_reasons", AsyncMock(return_value=[]))
    with patch.dict(os.environ, _MODULE_ENV):
        monkeypatch.delenv("GATE_URL", raising=False)
        monkeypatch.delenv("CONVERGE_GRAPH_SYNC_ENABLED", raising=False)
        get_settings.cache_clear()
        try:
            yield
        finally:
            get_settings.cache_clear()


def _ready() -> tuple[int, dict, list[dict]]:
    get_settings.cache_clear()
    with capture_logs() as logs:
        response = TestClient(main_module.app).get(main_module.READINESS_ENDPOINT)
    return response.status_code, response.json(), logs


def _reasons(logs: list[dict]) -> list[str]:
    return [e.get("reason") for e in logs if e.get("event") == "readiness_graph_leg_unsendable"]


def test_graph_leg_on_with_gate_url_unset_is_not_ready_and_says_why():
    """Red on ``main``: the node answered 200 Ready with a graph leg that cannot send."""
    status, body, logs = _ready()
    assert status == 503
    assert body["ready"] is False and body["status"] == "not_ready"
    assert body["gate_registration"] == "disabled", "registration is not the cause"
    assert _reasons(logs) == [main_module.GRAPH_LEG_GATE_URL_UNSET]
    assert main_module.GRAPH_LEG_GATE_URL_UNSET == "graph_leg_enabled_gate_url_unset"


def test_graph_leg_on_with_a_blank_gate_url_is_not_ready(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GATE_URL", "  ")
    status, body, logs = _ready()
    assert status == 503 and body["status"] == "not_ready"
    assert _reasons(logs) == [main_module.GRAPH_LEG_GATE_URL_UNSET]


def test_graph_leg_on_with_gate_url_set_is_ready(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GATE_URL", GATE_URL)
    status, body, logs = _ready()
    assert status == 200 and body["ready"] is True and body["status"] == "ready"
    assert _reasons(logs) == []


def test_graph_leg_off_with_gate_url_unset_is_ready(monkeypatch: pytest.MonkeyPatch):
    """Nothing is sent with the graph leg off, so nothing is withheld."""
    monkeypatch.setenv("CONVERGE_GRAPH_SYNC_ENABLED", "false")
    status, body, logs = _ready()
    assert status == 200 and body["ready"] is True and body["status"] == "ready"
    assert _reasons(logs) == []

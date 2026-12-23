"""Gate registration boundary: EIE owns the values, Gate_SDK owns the transport.

EIE's bespoke registration client is gone. What remains testable here is the
half EIE still owns — node identity, advertised actions, health endpoint, owner,
and the node cap it advertises — plus proof that the wire body the SDK renders
from it is semantically what the Gate previously accepted.

Hermetic: all HTTP is mocked via respx. No real network is contacted.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from app import main as main_module
from app.core.config import Settings, get_settings
from app.main import (
    ADVERTISED_ACTIONS,
    NODE_TIMEOUT_MS,
    _register_with_gate,
    build_node_registration,
    start_reregistration_loop,
    stop_reregistration_loop,
)
from app.services.request_deadline import CANONICAL_CONVERGE_BUDGET_SECONDS

GATE_URL = "http://gate.test"
REGISTER_URL = f"{GATE_URL}/v1/admin/register"

_MODULE_ENV = {
    "PERPLEXITY_API_KEY": "test-key",
    "API_SECRET_KEY": "test-secret-key-32-chars-long!!",
    # SHA-256 of the test key "pass" (app.core.auth), computed so no digest literal sits in the file.
    "API_KEY_HASH": hashlib.sha256(b"pass").hexdigest(),
    "KB_DIR": "./kb",
    "REDIS_URL": "redis://localhost:6379/0",
}


@pytest.fixture(scope="module", autouse=True)
def _module_env() -> Iterator[None]:
    """Scope this module's environment to this module's tests.

    This was a module-level ``os.environ.update``. pytest imports every test
    module during collection, so those values were set for the whole session
    and every other module ran against them -- REDIS_URL included, which hid the
    phase5 readiness test's own missing-environment defect (PR #261).
    ``patch.dict`` restores the caller's environment on teardown, and the
    settings cache is cleared on both sides so neither this module nor the next
    reads a ``Settings`` built from the other's environment.
    """
    with patch.dict(os.environ, _MODULE_ENV):
        get_settings.cache_clear()
        try:
            yield
        finally:
            get_settings.cache_clear()


def _settings(**overrides) -> Settings:
    base = {
        "gate_registration_enabled": True,
        "gate_url": GATE_URL,
        "gate_internal_url": "http://enrichment-engine:8000",
    }
    base.update(overrides)
    return Settings(**base)


# --------------------------------------------------------------------------
# EIE's half: the values
# --------------------------------------------------------------------------


def test_registration_carries_eie_semantics():
    reg = build_node_registration(_settings())
    assert reg.node_name == "enrichment-engine"
    assert reg.owner == "eie"
    assert reg.node_type == "enrichment"
    assert reg.version == "3.1.0"
    assert reg.health_endpoint == "/api/v1/ready"
    assert "converge" in reg.supported_actions
    assert reg.internal_url == "http://enrichment-engine:8000"


def test_advertised_node_cap_equals_eie_operation_ceiling():
    """Gate bounds a worker with min(remaining budget, node cap).

    Advertising a cap larger than EIE's own complete-operation ceiling would
    tell Gate to wait on time EIE has already given up on — a second clock.
    """
    reg = build_node_registration(_settings())
    assert reg.timeout_ms == NODE_TIMEOUT_MS
    assert reg.timeout_ms == int(CANONICAL_CONVERGE_BUDGET_SECONDS * 1000) == 25_000


def test_advertised_actions_are_a_subset_of_runtime_allowed():
    """advertised ⊆ runtime_allowed — never auto-advertise everything permitted."""
    from app.main import _build_runtime_config

    allowed = set(_build_runtime_config().allowed_actions)
    advertised = set(ADVERTISED_ACTIONS)
    assert advertised <= allowed, f"advertised beyond runtime: {advertised - allowed}"
    assert advertised < allowed, "advertising every runtime-allowed action is the drift"


def test_advertised_actions_are_all_implemented():
    """advertised ⊆ implemented — never advertise an action EIE cannot serve."""
    from constellation_node_sdk.runtime.handlers import clear_handlers, registered_actions

    from app.engines.orchestration_layer import register as register_orchestration
    from app.services.chassis_handlers import register_all_handlers

    clear_handlers()
    try:
        register_orchestration(kb=None, idem_store=None)
        register_all_handlers()
        implemented = set(registered_actions())
    finally:
        clear_handlers()

    missing = set(ADVERTISED_ACTIONS) - implemented
    assert not missing, f"advertised but not implemented: {sorted(missing)}"


# --------------------------------------------------------------------------
# The SDK's half: the wire body, and semantic equivalence with the old client
# --------------------------------------------------------------------------

# The body the deleted bespoke client sent, and the Gate accepted. One value has
# moved on purpose since: Gate now probes readiness, not liveness.
_LEGACY_NODE_BODY = {
    "internal_url": "http://enrichment-engine:8000",
    "supported_actions": ["converge", "graph-inference-result", "enrich", "enrich-and-sync"],
    "health_endpoint": "/api/v1/ready",
    "metadata": {"owner": "eie", "version": "3.1.0", "type": "enrichment"},
}


def test_sdk_payload_is_semantically_equivalent_to_the_deleted_client():
    """Every field the Gate resolved identity/routing from is unchanged.

    Byte equality is not required: the SDK legitimately adds control-plane
    metadata (`generated_by`) and explicit routing defaults the old body left
    to the Gate. What must not move is anything Gate reads to decide *who owns
    which action and where to reach them*.
    """
    node = build_node_registration(_settings()).to_payload()["enrichment-engine"]

    for key in ("internal_url", "supported_actions", "health_endpoint"):
        assert node[key] == _LEGACY_NODE_BODY[key], f"{key} drifted"
    for key in ("owner", "version", "type"):
        assert node["metadata"][key] == _LEGACY_NODE_BODY["metadata"][key], (
            f"metadata.{key} drifted"
        )

    # SDK-added control-plane metadata is permitted, and identified.
    assert node["metadata"]["generated_by"] == "constellation-node-sdk"

    # Fields the Gate rejects outright must still be absent.
    assert "execute_path" not in node
    assert "health_path" not in node
    assert "owner" not in node  # owner is metadata.owner, never top-level


@respx.mock
async def test_register_posts_canonical_payload():
    route = respx.post(REGISTER_URL).mock(return_value=httpx.Response(200))
    assert await _register_with_gate(_settings()) is True

    request = route.calls.last.request
    assert request.url.params.get("overwrite") == "true"
    node = json.loads(request.content)["enrichment-engine"]
    assert node["metadata"]["owner"] == "eie"
    assert node["health_endpoint"] == "/api/v1/ready"
    assert "converge" in node["supported_actions"]
    assert node["timeout_ms"] == 25_000


@respx.mock
async def test_admin_token_header_sent_when_configured():
    route = respx.post(REGISTER_URL).mock(return_value=httpx.Response(200))
    await _register_with_gate(_settings(gate_admin_token="secret-token"))
    assert route.calls.last.request.headers.get("X-Admin-Token") == "secret-token"


async def test_disabled_returns_none_and_no_http():
    # No respx router active; a real POST would raise, proving no call is made.
    assert await _register_with_gate(_settings(gate_registration_enabled=False)) is None


async def test_no_gate_url_returns_none_and_no_http():
    assert await _register_with_gate(_settings(gate_url="")) is None


@respx.mock
async def test_rejection_returns_false():
    respx.post(REGISTER_URL).mock(return_value=httpx.Response(422))
    assert await _register_with_gate(_settings()) is False


@respx.mock
async def test_transport_error_is_non_fatal():
    """Gate unreachable degrades readiness; it never raises into startup."""
    respx.post(REGISTER_URL).mock(side_effect=httpx.ConnectError("boom"))
    assert await _register_with_gate(_settings()) is False


@pytest.mark.parametrize(
    ("registered", "expected_state", "expected_status"),
    [
        (None, "not_attempted", "degraded"),
        (True, "registered", "ok"),
        (False, "failed", "degraded"),
    ],
)
def test_health_surfaces_gate_registered(monkeypatch, registered, expected_state, expected_status):
    """Liveness is not routability: an unregistered node reports degraded.

    EIE-002: `None` used to report "ok" here, so a deployment that never
    attempted registration — the common case, because the code default was
    False while .env.example set true — looked healthy while Gate held no
    route to it. With registration enabled, an un-attempted registration is
    now `not_attempted` and degrades.
    """
    monkeypatch.setattr(main_module, "_gate_registered", registered)
    monkeypatch.setenv("GATE_REGISTRATION_ENABLED", "true")
    monkeypatch.setenv("GATE_URL", GATE_URL)
    get_settings.cache_clear()
    try:
        client = TestClient(main_module.app)
        body = client.get("/api/v1/health").json()
    finally:
        get_settings.cache_clear()
    assert body["gate_registered"] is registered
    assert body["gate_registration"] == expected_state
    assert body["status"] == expected_status


# --------------------------------------------------------------------------
# EIE-212-F003: readiness is a status code a probe can read, liveness stays 200
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("registered", "expected_state", "expected_http", "expected_ready"),
    [
        (None, "not_attempted", 503, False),
        (False, "failed", 503, False),
        (True, "registered", 200, True),
    ],
)
def test_readiness_fails_at_http_level_while_liveness_stays_up(
    monkeypatch, registered, expected_state, expected_http, expected_ready
):
    """The audit's counterexample: a readinessProbe reads the status code, not the body.

    With registration enabled, `failed` and `not_attempted` must be non-2xx on
    the readiness endpoint so Kubernetes stops routing to a pod Gate cannot
    reach — while /api/v1/health keeps answering 200, because the process is
    alive and a Gate outage must not become a restart loop.
    """
    monkeypatch.setattr(main_module, "_gate_registered", registered)
    # PostgreSQL and the provider key have their own cases (test_readiness_dependencies.py).
    monkeypatch.setattr(main_module, "unready_reasons", AsyncMock(return_value=[]))
    monkeypatch.setenv("GATE_REGISTRATION_ENABLED", "true")
    monkeypatch.setenv("GATE_URL", GATE_URL)
    get_settings.cache_clear()
    try:
        client = TestClient(main_module.app)
        ready = client.get(main_module.READINESS_ENDPOINT)
        live = client.get(main_module.HEALTH_ENDPOINT)
    finally:
        get_settings.cache_clear()

    assert ready.status_code == expected_http
    body = ready.json()
    assert body["ready"] is expected_ready
    assert body["status"] == ("ready" if expected_ready else "not_ready")
    assert body["gate_registration"] == expected_state

    assert live.status_code == 200
    assert live.json()["gate_registration"] == expected_state


@pytest.mark.parametrize("registered", [None, True, False])
def test_readiness_is_ready_when_registration_is_disabled(monkeypatch, registered):
    """Switched off is not failed: a node that never registers is ready to serve."""
    monkeypatch.setattr(main_module, "_gate_registered", registered)
    monkeypatch.setenv("GATE_REGISTRATION_ENABLED", "false")
    # A deployed node sets GATE_URL; without it the converge graph leg cannot
    # send and readiness is withheld (L10-g, tests/unit/test_readiness_graph_leg.py).
    monkeypatch.setenv("GATE_URL", GATE_URL)
    # PostgreSQL and the provider key have their own cases (test_readiness_dependencies.py).
    monkeypatch.setattr(main_module, "unready_reasons", AsyncMock(return_value=[]))
    get_settings.cache_clear()
    try:
        client = TestClient(main_module.app)
        ready = client.get(main_module.READINESS_ENDPOINT)
    finally:
        get_settings.cache_clear()
    assert ready.status_code == 200
    assert ready.json() == {
        "ready": True,
        "status": "ready",
        "gate_registration": "disabled",
        "version": main_module.NODE_VERSION,
    }


def test_gate_is_given_the_readiness_endpoint_not_the_liveness_one():
    """Gate takes a node out of rotation by the path it registered.

    Liveness always answers 200, so registering it kept a node with no database
    in rotation. The two stay distinct: a container probe on readiness would
    restart the process for an outage a restart cannot fix.
    """
    assert main_module.READINESS_ENDPOINT == "/api/v1/ready"
    assert main_module.READINESS_ENDPOINT != main_module.HEALTH_ENDPOINT
    assert build_node_registration(_settings()).health_endpoint == main_module.READINESS_ENDPOINT


@respx.mock
async def test_readiness_opens_as_soon_as_gate_accepts_the_registration(monkeypatch):
    """No deadlock: readiness reads Gate's answer to the registration, nothing later.

    Gate probes only nodes it holds, and marks a node healthy when it accepts
    it. Were readiness to wait for Gate's health flag, neither would go first.
    """
    settings = _settings()
    route = respx.post(REGISTER_URL).mock(return_value=httpx.Response(200))
    monkeypatch.setattr(main_module, "unready_reasons", AsyncMock(return_value=[]))
    monkeypatch.setitem(main_module.app.dependency_overrides, get_settings, lambda: settings)
    client = TestClient(main_module.app)

    monkeypatch.setattr(main_module, "_gate_registered", None)
    assert client.get(main_module.READINESS_ENDPOINT).status_code == 503

    monkeypatch.setattr(main_module, "_gate_registered", await _register_with_gate(settings))
    assert client.get(main_module.READINESS_ENDPOINT).status_code == 200
    assert route.call_count == 1, "Gate is asked nothing but to accept the registration"


@pytest.mark.parametrize("registered", [None, True, False])
def test_health_reports_disabled_registration_as_ok(monkeypatch, registered):
    """A node with registration switched off is not a node that failed to register."""
    monkeypatch.setattr(main_module, "_gate_registered", registered)
    monkeypatch.setenv("GATE_REGISTRATION_ENABLED", "false")
    get_settings.cache_clear()
    try:
        client = TestClient(main_module.app)
        body = client.get("/api/v1/health").json()
    finally:
        get_settings.cache_clear()
    assert body["gate_registration"] == "disabled"
    assert body["status"] == "ok"


def test_registration_default_matches_the_documented_contract():
    """EIE-002: the code default and .env.example must not disagree.

    They did — config said False, .env.example line 103 said true — so a
    deployment that omitted the variable silently never registered.
    """
    env_example = Path(__file__).resolve().parents[2] / ".env.example"
    assert "GATE_REGISTRATION_ENABLED=true" in env_example.read_text(encoding="utf-8")
    assert Settings.model_fields["gate_registration_enabled"].default is True


# --------------------------------------------------------------------------
# Periodic re-registration: routing recovery without a process restart
# --------------------------------------------------------------------------


def test_reregistration_loop_is_off_when_registration_is_off():
    assert start_reregistration_loop(_settings(gate_registration_enabled=False)) is None
    assert start_reregistration_loop(_settings(gate_url="")) is None


@pytest.mark.asyncio
async def test_reregistration_loop_is_off_at_zero_interval():
    assert start_reregistration_loop(_settings(l9_gate_reregistration_interval_seconds=0)) is None


@pytest.mark.asyncio
async def test_reregistration_loop_reregisters_and_updates_readiness(monkeypatch):
    """Each cycle re-runs the SDK registration and the verdict feeds readiness."""
    verdicts = iter([False, True, True, True, True])
    fake = AsyncMock(side_effect=lambda settings: next(verdicts))
    monkeypatch.setattr(main_module, "_register_with_gate", fake)
    monkeypatch.setattr(main_module, "_gate_registered", None)

    task = start_reregistration_loop(_settings(l9_gate_reregistration_interval_seconds=0.01))
    assert task is not None
    monkeypatch.setattr(main_module, "_reregistration_task", task)
    try:
        for _ in range(200):
            if fake.await_count >= 2:
                break
            await asyncio.sleep(0.01)
    finally:
        await stop_reregistration_loop()

    assert fake.await_count >= 2
    assert task.done()
    assert main_module._gate_registered is True


@pytest.mark.asyncio
async def test_reregistration_loop_survives_a_raising_attempt(monkeypatch):
    calls = {"n": 0}

    async def flaky(settings):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("gate exploded")
        return True

    monkeypatch.setattr(main_module, "_register_with_gate", flaky)
    monkeypatch.setattr(main_module, "_gate_registered", None)
    task = start_reregistration_loop(_settings(l9_gate_reregistration_interval_seconds=0.01))
    assert task is not None
    monkeypatch.setattr(main_module, "_reregistration_task", task)
    try:
        for _ in range(200):
            if calls["n"] >= 2:
                break
            await asyncio.sleep(0.01)
    finally:
        await stop_reregistration_loop()

    assert calls["n"] >= 2
    assert main_module._gate_registered is True


# --------------------------------------------------------------------------
# Node-runtime signing posture comes from the environment (SDK L9_* names)
# --------------------------------------------------------------------------


@pytest.fixture
def fresh_runtime_config():
    """Make the environment -> config mapping observable.

    The SDK's ``get_runtime_config`` is ``@lru_cache``d, and ``app/main.py``
    warms it at import time (``create_node_app(config=_build_runtime_config())``),
    so the first call in the process pins the config for every later one and the
    ``monkeypatch.setenv`` calls below would be read against a config built
    before they ran. Caching is the intended production behaviour -- the runtime
    must not re-read the environment per packet -- so the cache is cleared here
    rather than removed there.
    """
    from constellation_node_sdk.runtime.config import get_runtime_config

    get_runtime_config.cache_clear()
    yield
    get_runtime_config.cache_clear()


def test_runtime_signs_responses_when_key_material_is_present(monkeypatch, fresh_runtime_config):
    from app.main import _build_runtime_config

    monkeypatch.setenv("L9_SIGNING_KEY", "worker-material")
    monkeypatch.setenv("L9_SIGNING_KEY_ID", "eie-k1")
    monkeypatch.setenv("L9_VERIFYING_KEYS_JSON", '{"gate-k1": "gate-material"}')
    monkeypatch.setenv("L9_REQUIRE_SIGNATURE", "true")
    monkeypatch.delenv("L9_SIGNING_ALGORITHM", raising=False)
    config = _build_runtime_config()
    assert config.signing_key == "worker-material"
    assert config.signing_key_id == "eie-k1"
    assert config.signing_algorithm == "hmac-sha256"
    assert config.require_signature is True
    assert config.verifying_keys == {"gate-k1": "gate-material"}


def test_runtime_is_unsigned_without_key_material(monkeypatch, fresh_runtime_config):
    from app.main import _build_runtime_config

    for name in (
        "L9_SIGNING_KEY",
        "L9_SIGNING_SECRET",
        "L9_SIGNING_KEY_ID",
        "L9_VERIFYING_KEYS_JSON",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("L9_REQUIRE_SIGNATURE", "false")
    config = _build_runtime_config()
    assert config.signing_key is None
    assert config.signing_key_id is None
    assert config.require_signature is False
    assert config.verifying_keys == {}


def test_malformed_verifying_keys_fail_closed(monkeypatch, fresh_runtime_config):
    from app.main import _build_runtime_config

    monkeypatch.setenv("L9_VERIFYING_KEYS_JSON", '["not", "a", "map"]')
    with pytest.raises(ValueError, match="L9_VERIFYING_KEYS_JSON"):
        _build_runtime_config()


def test_sweep_actions_are_advertised_only_while_the_sweep_is_enabled():
    """Gate refuses a registration naming an action it does not own, whole
    (GATE-OWN-01), so the sweep is advertised only once a deployment enables
    it: off, the registration is exactly the legacy one; on, the two sweep
    actions follow it.
    """
    off = build_node_registration(_settings()).to_payload()["enrichment-engine"]
    assert off["supported_actions"] == _LEGACY_NODE_BODY["supported_actions"]

    on = _settings(l9_enrichment_sweep_enabled=True)
    node = build_node_registration(on).to_payload()["enrichment-engine"]
    assert node["supported_actions"] == [
        *_LEGACY_NODE_BODY["supported_actions"],
        "enrichment-sweep",
        "enrichment-sweep-results",
    ]

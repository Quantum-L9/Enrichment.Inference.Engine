# --- L9_META ---
# l9_schema: 1
# origin: engine-specific
# engine: enrichment
# layer: [config]
# tags: [l9-deploy, deployment-profile, c2]
# owner: platform
# status: active
# --- /L9_META ---
"""EIE's first deploy goes to C2 (EIE-C2; Quantum-L9/l9-deploy ADR 0013).

C1 stays the internal platform and hosts the deployment runner; EIE, CEG and
Constellation.Gate run on C2, server ``c2`` at 10.90.20.10. These tests pin the
contract's target so it cannot drift back to C1 or open a port, and pin C2's
host key as delivered after Provision Apply.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.core.config import Settings
from app.core.sonar_clamp import clamp_from

ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / ".l9" / "deployment.yaml"
PROD_DOCKERFILE = ROOT / "Dockerfile.prod"
C1_ADDRESS = "46.62.243.82"
C2_PRIVATE_ADDRESS = "10.90.20.10"
C2_HOST_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIC1P2wkkpRvjFt/96wUZpYADc7B+lTMAC9zeMJaeidwv"
# The v2 profile's host-key pattern (l9-deploy schemas/v2/deployment-profile.schema.json).
HOST_KEY_PATTERN = re.compile(
    r"^(ssh-ed25519|ecdsa-sha2-nistp256|ecdsa-sha2-nistp384|ecdsa-sha2-nistp521|ssh-rsa)"
    r" [A-Za-z0-9+/]+={0,3}$"
)


def _profile() -> dict[str, Any]:
    return yaml.safe_load(PROFILE.read_text(encoding="utf-8"))


def _deployed_settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    """The settings the node loads from the contract's own environment block."""
    for name, value in _profile()["runtime"]["environment"].items():
        monkeypatch.setenv(name, value)
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    return Settings()


def test_production_and_staging_are_the_targets_and_both_are_c2() -> None:
    """What sets staging apart on that host: tests/unit/test_deployment_staging.py."""
    targets = _profile()["targets"]
    assert list(targets) == ["production", "staging"]
    for target in targets.values():
        assert target["server"]["address"] == C2_PRIVATE_ADDRESS
        assert target["server"]["ssh"] == {"user": "l9deploy", "port": 22}
    assert targets["production"]["secrets_environment"] == "prod"


def test_no_target_names_c1() -> None:
    assert C1_ADDRESS not in PROFILE.read_text(encoding="utf-8")


def test_host_key_is_c2s_pinned_key() -> None:
    """The recreated, hardened C2's ed25519 host key, delivered after Provision Apply."""
    host_key = _profile()["targets"]["production"]["server"]["host_key"]
    assert HOST_KEY_PATTERN.fullmatch(host_key)
    assert host_key == C2_HOST_KEY


def test_unknown_never_satisfies_the_host_key_pattern() -> None:
    """The placeholder this target held before Provision Apply was refused by l9-deploy."""
    assert not HOST_KEY_PATTERN.fullmatch("UNKNOWN")


def test_ingress_publishes_no_port() -> None:
    ingress = _profile()["targets"]["production"]["ingress"]
    assert ingress == {"mode": "none", "hostnames": []}


def test_sweep_stays_off() -> None:
    assert _profile()["runtime"]["environment"]["L9_ENRICHMENT_SWEEP_ENABLED"] == "false"


def test_unreviewed_values_stay_out_of_the_graph(monkeypatch: pytest.MonkeyPatch) -> None:
    """The setting defaults to on, so the deployment must say no by name."""
    assert _deployed_settings(monkeypatch).converge_graph_sync_enabled is False


def test_provider_spend_is_clamped_to_the_cheapest_setting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clamp = clamp_from(_deployed_settings(monkeypatch))
    assert (clamp.model, clamp.context) == ("sonar", "low")


def test_startup_probes_liveness_and_post_deploy_probes_readiness() -> None:
    """A release whose database or provider key is missing must not be promoted."""
    health = _profile()["health"]
    assert "/api/v1/health'" in health["startup"]["command"][-1]
    assert "/api/v1/ready'" in health["post_deploy"]["command"][-1]


def test_production_image_names_a_numeric_user() -> None:
    """l9-deploy cannot check the uid behind a user name and refuses the image."""
    assert _profile()["runtime"]["user"] == "non_root"
    users = re.findall(r"^USER (\S+)$", PROD_DOCKERFILE.read_text(encoding="utf-8"), re.M)
    assert users and users[-1].isdecimal() and int(users[-1]) != 0

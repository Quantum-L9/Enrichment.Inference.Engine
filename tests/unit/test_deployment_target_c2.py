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
contract's target so it cannot drift back to C1 or open a port, and pin that
the host key fails closed until Provision Apply supplies the real one.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / ".l9" / "deployment.yaml"
C1_ADDRESS = "46.62.243.82"
C2_PRIVATE_ADDRESS = "10.90.20.10"
# The v2 profile's host-key pattern (l9-deploy schemas/v2/deployment-profile.schema.json).
HOST_KEY_PATTERN = re.compile(
    r"^(ssh-ed25519|ecdsa-sha2-nistp256|ecdsa-sha2-nistp384|ecdsa-sha2-nistp521|ssh-rsa)"
    r" [A-Za-z0-9+/]+={0,3}$"
)


def _profile() -> dict[str, Any]:
    return yaml.safe_load(PROFILE.read_text(encoding="utf-8"))


def test_the_only_target_is_production_on_c2() -> None:
    targets = _profile()["targets"]
    assert list(targets) == ["production"], "staging is not declared (see the profile comment)"
    server = targets["production"]["server"]
    assert server["address"] == C2_PRIVATE_ADDRESS
    assert server["ssh"] == {"user": "l9deploy", "port": 22}
    assert targets["production"]["secrets_environment"] == "prod"


def test_no_target_names_c1() -> None:
    assert C1_ADDRESS not in PROFILE.read_text(encoding="utf-8")


def test_host_key_fails_closed_until_it_is_pinned() -> None:
    """UNKNOWN never matches the v2 host-key pattern, so l9-deploy refuses the target.

    When Provision Apply supplies C2's key, it replaces UNKNOWN and must match the
    pattern; a key that is neither is refused here.
    """
    host_key = _profile()["targets"]["production"]["server"]["host_key"]
    assert host_key == "UNKNOWN" or HOST_KEY_PATTERN.fullmatch(host_key)
    if host_key == "UNKNOWN":
        assert not HOST_KEY_PATTERN.fullmatch(host_key)


def test_ingress_publishes_no_port() -> None:
    ingress = _profile()["targets"]["production"]["ingress"]
    assert ingress == {"mode": "none", "hostnames": []}


def test_sweep_stays_off() -> None:
    assert _profile()["runtime"]["environment"]["L9_ENRICHMENT_SWEEP_ENABLED"] == "false"

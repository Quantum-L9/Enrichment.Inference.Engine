"""Auditor findings for lane L1 (sweep activation), PR #505.

S03 requires the `odoo-gl` consumer to run the sweep on the e2e gate_loop rail
with the sweep flag on inside the rail only (D9.3). Two seams the builder's own
tests do not hold:

1. The rail's EIE service never turns the flag on, so the probe can only ever
   observe `disabled` (BLOCKED). The rail compose files are inside L1's frozen
   write set (PHASE0_FREEZE section 6.1, build step 6).
2. Nothing runs the probe. `driver/sweep_probe.sh` is referenced by no rail
   runner, script or workflow, so "runs in CI's deep tier" has no mechanism.

The code default of `l9_enrichment_sweep_enabled` must stay false (D9.3); that
guard is held here too, so turning the flag on in the rail cannot be done by
changing the default.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from app.core.config import Settings

ROOT = Path(__file__).resolve().parents[2]
RAIL = ROOT / "tests" / "e2e" / "gate_loop"
PROBE_NAMES = ("sweep_probe.sh", "sweep_consumer_probe")


def _eie_env(compose: Path) -> dict[str, object]:
    services = yaml.safe_load(compose.read_text())["services"]
    env = services["enrichment-engine"].get("environment") or {}
    assert isinstance(env, dict), f"{compose.name}: environment is not a mapping"
    return env


def test_sweep_code_default_stays_false() -> None:
    assert Settings.model_fields["l9_enrichment_sweep_enabled"].default is False


def test_rail_eie_service_turns_the_sweep_on() -> None:
    env = _eie_env(RAIL / "compose.gate_loop.yml")
    assert str(env.get("L9_ENRICHMENT_SWEEP_ENABLED", "")).lower() == "true", (
        "S03: the rail EIE service does not enable the sweep; the odoo-gl probe "
        "can only observe `disabled`"
    )


def test_hmac_overlay_does_not_turn_the_sweep_off() -> None:
    env = _eie_env(RAIL / "compose.gate_loop.hmac.yml")
    assert str(env.get("L9_ENRICHMENT_SWEEP_ENABLED", "true")).lower() == "true"


def test_a_rail_runner_invokes_the_sweep_probe() -> None:
    probe_files = {
        RAIL / "driver" / "sweep_probe.sh",
        RAIL / "probes" / "sweep_consumer_probe.py",
    }
    candidates = [
        RAIL / "rail.py",
        RAIL / "test_gate_loop.py",
        *sorted((RAIL / "scripts").glob("*")),
        *sorted((RAIL / "driver").glob("*")),
        *sorted((ROOT / "tests" / "e2e").glob("*.sh")),
        *sorted((ROOT / ".github" / "workflows").glob("*.yml")),
        ROOT / "Repo.mk",
    ]
    callers = [
        str(path.relative_to(ROOT))
        for path in candidates
        if path.is_file()
        and path not in probe_files
        and any(name in path.read_text(errors="replace") for name in PROBE_NAMES)
    ]
    assert callers, (
        "S03: no rail runner, script, workflow or make target invokes the sweep "
        "consumer probe; it never runs"
    )

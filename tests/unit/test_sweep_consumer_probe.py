"""The S03 rail probe's verdict, held to the L1 acceptance text.

The probe (tests/e2e/gate_loop/probes/sweep_consumer_probe.py) is the `odoo-gl` consumer
on the real-Gate rail; it only runs there. Its `judge` is pure, so this suite checks that
a PASS needs every part of S03 and that each missing part is a named FAIL, never a PASS.
These cases are fixtures of the verdict, not proof of S03: the proof is the rail run.
"""

from __future__ import annotations

import copy
import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

PROBE = Path(__file__).resolve().parents[2] / "tests/e2e/gate_loop/probes/sweep_consumer_probe.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("sweep_consumer_probe", PROBE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(spec.name, module)
    spec.loader.exec_module(module)
    return module


probe = _load()


def _ok(payload: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True, "payload": payload}


def _reply(entity_id: str) -> dict[str, Any]:
    return {
        "state": "completed",
        "contract_version": probe.RESPONSE_CONTRACT,
        "resolution": {
            "cartridge_id": probe.TENANT,
            "cartridge_version": "0.1.0",
            "cartridge_sha256": "ab" * 32,
            "node": probe.NODE,
        },
    }


def _evidence() -> dict[str, Any]:
    candidates = probe.default_candidates()
    ids = [c["entity_id"] for c in candidates]
    answer = {"sweep_id": "sw-1", "accepted": ids, "rejected": []}
    page_1 = {
        "sweep_id": "sw-1",
        "state": "completed",
        "results": [{"entity_id": ids[0], "response": _reply(ids[0])}],
        "next_cursor": "1",
        "skipped": [],
        "stats": {"enriched": 2},
    }
    page_2 = {
        **page_1,
        "results": [{"entity_id": ids[1], "response": _reply(ids[1])}],
        "next_cursor": None,
    }
    return {
        "candidates": candidates,
        "submit": _ok(answer),
        "pages": [_ok(page_1), _ok(page_2)],
        "replay": _ok(dict(answer)),
        "other_tenant": {"ok": False, "error": "WorkerError: sweep_not_found: sw-1"},
    }


def test_the_full_consumer_loop_passes() -> None:
    verdict = probe.judge(_evidence())
    assert verdict["verdict"] == probe.PASS, verdict["reasons"]
    assert (verdict["results"], verdict["pages"]) == (2, 2)


def test_a_disabled_sweep_on_the_rail_is_blocked_not_passed() -> None:
    evidence = _evidence()
    evidence["submit"] = {
        "ok": False,
        "error": "WorkerError: disabled: enrichment sweep is disabled",
    }
    assert probe.judge(evidence)["verdict"] == probe.BLOCKED


def _break(path: str, value: Any) -> dict[str, Any]:
    evidence = copy.deepcopy(_evidence())
    target: Any = evidence
    *parents, leaf = path.split(".")
    for part in parents:
        target = target[int(part)] if part.isdigit() else target[part]
    key: Any = int(leaf) if leaf.isdigit() else leaf
    if value is KeyError:
        del target[key]
    else:
        target[key] = value
    return evidence


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("submit", {"ok": False, "error": "TransportError: refused"}),
        ("submit.payload.rejected", [{"entity_id": "x", "reason": "invalid_candidate"}]),
        ("pages.1.payload.state", "running"),
        ("pages.1", {"ok": False, "error": "timeout"}),
        ("pages.1.payload.skipped", [{"entity_id": "gl-sweep-st-2", "reason": "readiness_failed"}]),
        ("pages.1.payload.results.0.response.contract_version", "eie.converge.response/v1"),
        ("pages.1.payload.results.0.response.resolution.cartridge_id", "plasticos"),
        ("pages.1.payload.results.0.response.resolution.cartridge_sha256", KeyError),
        ("pages.1.payload.results.0.response.resolution", KeyError),
        ("pages.1.payload.stats", {"enriched": 7}),
        ("replay.payload.sweep_id", "sw-2"),
        ("other_tenant", {"ok": True, "payload": {"state": "completed"}}),
    ],
)
def test_each_missing_part_of_s03_fails(path: str, value: Any) -> None:
    verdict = probe.judge(_break(path, value))
    assert verdict["verdict"] == probe.FAIL
    assert verdict["reasons"]


def test_a_dropped_candidate_is_a_fail_even_when_the_stats_agree() -> None:
    evidence = _evidence()
    evidence["pages"] = evidence["pages"][:1]
    page = evidence["pages"][0]["payload"]
    page["next_cursor"] = None
    page["stats"] = {"enriched": 1}
    verdict = probe.judge(evidence)
    assert verdict["verdict"] == probe.FAIL
    assert any("accepted" in reason for reason in verdict["reasons"])


def test_a_skipped_candidate_is_a_fail() -> None:
    evidence = _evidence()
    evidence["pages"][1]["payload"]["skipped"] = [
        {"entity_id": "gl-sweep-st-2", "reason": "no_declared_targets"}
    ]
    assert probe.judge(evidence)["verdict"] == probe.FAIL


def test_no_stored_result_is_a_fail_even_when_the_sweep_completed() -> None:
    evidence = _evidence()
    for call in evidence["pages"]:
        call["payload"]["results"] = []
        call["payload"]["stats"] = {"enriched": 0, "no_readiness_gaps": 2}
    evidence["pages"] = evidence["pages"][-1:]
    assert probe.judge(evidence)["verdict"] == probe.FAIL


@pytest.mark.parametrize("row", [{"response": {}}, {"entity_id": 7, "response": {}}, "not-a-row"])
def test_a_malformed_result_row_is_a_fail_never_a_crash(row: Any) -> None:
    evidence = _evidence()
    evidence["pages"][1]["payload"]["results"].append(row)
    verdict = probe.judge(evidence)
    assert verdict["verdict"] == probe.FAIL
    assert any("entity_id" in reason for reason in verdict["reasons"])


def test_a_cursor_that_never_ends_is_not_completed() -> None:
    evidence = _evidence()
    evidence["pages"][1]["payload"].update(state="running", next_cursor="1")
    verdict = probe.judge(evidence)
    assert verdict["verdict"] == probe.FAIL


def test_the_launcher_exits_non_zero_unless_the_verdict_is_pass() -> None:
    launcher = PROBE.parents[1] / "driver" / "sweep_probe.sh"
    text = launcher.read_text()
    assert "set -Eeuo pipefail" in text
    assert 'sys.exit(0 if verdict == "PASS" else 1)' in text


# ── The rail case that runs the probe (rail.py `sweep_consumer` -> S03) ────


def _rail() -> ModuleType:
    sys.path.insert(0, str(PROBE.parents[1]))
    try:
        import rail
    finally:
        sys.path.pop(0)
    return rail


def test_the_rail_registers_the_sweep_consumer_case_as_s03() -> None:
    rail = _rail()
    assert rail.CASES["sweep_consumer"] is rail.c_sweep_consumer
    assert rail.CASE_IDS["sweep_consumer"] == ("S03",)


@pytest.mark.parametrize(
    ("probe_verdict", "rc", "expected"),
    [("PASS", 0, "PASS"), ("FAIL", 1, "FAIL"), ("BLOCKED", 1, "BLOCKED"), (None, 1, "NOT_RUN")],
)
def test_the_rail_case_maps_the_probe_verdict_one_to_one(
    monkeypatch: pytest.MonkeyPatch, probe_verdict: str | None, rc: int, expected: str
) -> None:
    import json
    import subprocess

    rail = _rail()
    calls: list[list[str]] = []
    document = (
        "" if probe_verdict is None else json.dumps({"verdict": probe_verdict, "reasons": []})
    )

    def fake_sh(cmd: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, rc, "", f"noise\n{document}\n")

    # PASS also needs the observed target signing profile; that check reads live
    # containers, so here it is replaced by the plain ok -> PASS / not ok -> FAIL.
    monkeypatch.setattr(rail, "sh", fake_sh)
    monkeypatch.setattr(rail, "verdict", lambda ok, p, signed_claim: "PASS" if ok else "FAIL")
    [result] = rail.c_sweep_consumer("ed25519")
    assert (result.id, result.verdict) == ("S03", expected)
    assert calls and calls[0][1].endswith("driver/sweep_probe.sh")


# ── L1b: what the rail run of S03 showed (cartridge digest, cross-tenant refusal) ──


def test_the_probe_pins_the_version_the_rail_cartridge_declares() -> None:
    import yaml

    spec = PROBE.parents[1] / "cartridges" / "synthneutral" / "spec.yaml"
    assert yaml.safe_load(spec.read_text())["version"] == probe.CARTRIDGE_VERSION


def test_a_null_digest_for_the_unpublished_rail_cartridge_passes() -> None:
    evidence = _evidence()
    for call in evidence["pages"]:
        for row in call["payload"]["results"]:
            row["response"]["resolution"]["cartridge_sha256"] = None
    assert probe.judge(evidence)["verdict"] == probe.PASS


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("cartridge_sha256", "not-a-digest"),
        ("cartridge_sha256", ""),
        ("cartridge_version", "9.9.9"),
    ],
)
def test_a_wrong_cartridge_pin_fails(key: str, value: Any) -> None:
    evidence = _evidence()
    evidence["pages"][0]["payload"]["results"][0]["response"]["resolution"][key] = value
    assert probe.judge(evidence)["verdict"] == probe.FAIL


def _returned_failure(error: str, message: str) -> dict[str, Any]:
    """A worker refusal returned by Gate as a failure packet rather than raised."""
    return {
        "ok": True,
        "response": {"packet_type": "failure"},
        "payload": {"status": "failed", "error": error, "message": message},
    }


def test_a_cross_tenant_refusal_returned_as_a_failure_packet_passes() -> None:
    evidence = _evidence()
    evidence["other_tenant"] = _returned_failure("sweep_not_found", "sweep_not_found: sw-1")
    assert probe.judge(evidence)["verdict"] == probe.PASS


def test_a_cross_tenant_refusal_without_its_code_fails_as_unattributed_not_as_a_read() -> None:
    evidence = _evidence()
    evidence["other_tenant"] = _returned_failure("SweepRefusedError", "SweepRefusedError")
    reasons = probe.judge(evidence)["reasons"]
    assert any("without sweep_not_found" in reason for reason in reasons)
    assert not any("could read" in reason for reason in reasons)


def test_a_disabled_refusal_returned_as_a_failure_packet_is_blocked() -> None:
    evidence = _evidence()
    evidence["submit"] = _returned_failure("disabled", "disabled: enrichment sweep is disabled")
    assert probe.judge(evidence)["verdict"] == probe.BLOCKED


def test_stored_replies_that_are_all_failed_or_degraded_are_not_a_pass() -> None:
    evidence = _evidence()
    for state, call in zip(("failed", "degraded"), evidence["pages"], strict=True):
        call["payload"]["results"][0]["response"]["state"] = state
    for call in evidence["pages"]:
        call["payload"]["stats"] = {
            "enriched": 0,
            "converge_state_failed": 1,
            "converge_state_degraded": 1,
        }
    verdict = probe.judge(evidence)
    assert verdict["verdict"] == probe.FAIL
    assert any("completed" in reason for reason in verdict["reasons"])


def test_a_returned_failure_is_judged_by_its_code_not_a_token_in_its_message() -> None:
    evidence = _evidence()
    evidence["other_tenant"] = _returned_failure(
        "invalid_request", "invalid_request: sweep_not_found was expected"
    )
    reasons = probe.judge(evidence)["reasons"]
    assert any("without sweep_not_found" in reason for reason in reasons)


def test_a_raised_cross_tenant_refusal_naming_the_code_passes() -> None:
    evidence = _evidence()
    evidence["other_tenant"] = {"ok": False, "error": "GateResponseError: sweep_not_found: sw-1"}
    assert probe.judge(evidence)["verdict"] == probe.PASS

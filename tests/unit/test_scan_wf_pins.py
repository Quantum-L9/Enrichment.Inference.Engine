"""SCAN-WF pins: the code-scanning fixes stay fixed.

- ``actions/missing-workflow-permissions`` (alerts #6, #7, #9, #10, #1753,
  #1754): both L9 contract workflows declare a read-only GITHUB_TOKEN at the
  workflow root, and no job widens it.
- semgrep ``dangerous-subprocess-use-tainted-env-args`` (alert #1264): the
  argv run by local_pr_pipeline/run_pr_select_gates.py is split from the CI
  gate contract's own command string; the gates file only selects.
"""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path

import pytest
import yaml

from local_pr_pipeline import run_pr_select_gates
from scripts import l9_contract_control

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("workflow", ["l9-contract-control.yml", "l9-constitution-gate.yml"])
def test_contract_workflow_token_is_read_only(workflow: str) -> None:
    spec = yaml.safe_load((WORKFLOWS / workflow).read_text(encoding="utf-8"))
    assert spec.get("permissions") == {"contents": "read"}, workflow
    for job_id, job in spec["jobs"].items():
        # A job-level block would replace the root one; none may add a write scope.
        perms = job.get("permissions", {})
        assert not any(value == "write" for value in perms.values()), f"{workflow}:{job_id}"


def _gates_file(tmp_path: Path, commands: list[str]) -> Path:
    gates = ROOT / f".gates-under-test-{tmp_path.name}.json"
    gates.write_text(json.dumps({"gate_ids": ["x"], "commands": commands}))
    return gates


def test_selected_command_runs_the_contract_argv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    declared = sorted(l9_contract_control.declared_gate_commands())
    command = declared[0]
    ran: list[list[str]] = []

    class _Done:
        returncode = 0

    def fake_run(argv, **kwargs):
        ran.append(argv)
        assert kwargs == {"cwd": run_pr_select_gates.REPO_ROOT}
        return _Done()

    gates = _gates_file(tmp_path, [command, command])
    monkeypatch.setattr(run_pr_select_gates.subprocess, "run", fake_run)
    monkeypatch.setattr(sys, "argv", ["run_pr_select_gates.py", str(gates)])
    try:
        assert run_pr_select_gates.main() == 0
    finally:
        gates.unlink()
    # Order and repetition come from the gates file; the bytes from the contract.
    assert ran == [shlex.split(command), shlex.split(command)]


def test_failing_selected_command_still_fails_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    command = sorted(l9_contract_control.declared_gate_commands())[0]

    class _Failed:
        returncode = 3

    gates = _gates_file(tmp_path, [command])
    monkeypatch.setattr(run_pr_select_gates.subprocess, "run", lambda *_a, **_k: _Failed())
    monkeypatch.setattr(sys, "argv", ["run_pr_select_gates.py", str(gates)])
    try:
        assert run_pr_select_gates.main() == 1
    finally:
        gates.unlink()

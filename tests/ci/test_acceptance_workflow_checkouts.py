# --- L9_META ---
# l9_schema: 1
# origin: native
# engine: enrichment
# layer: [ci]
# tags: [ci, node-mesh, untrusted-checkout, regression]
# owner: platform
# status: active
# --- /L9_META ---
"""NODE-MESH acceptance producers check out only proven revisions.

CodeQL actions/untrusted-checkout flagged every checkout in accept-eie-ceg.yml
and accept-gate-seam.yml (alerts #2069-#2074): each read a caller-chosen or
caller-derived revision directly, so a fork or refs/pull head could run beside
SDK_TOKEN. The fix (same pattern as l9-constellation-topology #177): before
each checkout, a step in the same job proves the revision is this run's own
commit in that repository or reachable from that repository's main, and the
checkout reads only that step's output.

The contract is pinned structurally, and the real proof script is executed
against a stub ``gh`` to show what it admits and refuses.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ("accept-eie-ceg.yml", "accept-gate-seam.yml")
PROOF_REF = re.compile(r"^\$\{\{ steps\.(trusted_[a-z]+)\.outputs\.revision \}\}$")
SHA_A = "a" * 40
SHA_B = "b" * 40


def _steps(name: str) -> list[dict]:
    doc = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text("utf-8"))
    (job,) = doc["jobs"].values()
    return job["steps"]


def _checkouts(steps: list[dict]) -> list[tuple[int, dict]]:
    return [
        (i, s)
        for i, s in enumerate(steps)
        if str(s.get("uses", "")).startswith("actions/checkout@")
    ]


@pytest.mark.parametrize("name", WORKFLOWS)
def test_every_checkout_reads_a_proof_that_precedes_it(name: str) -> None:
    steps = _steps(name)
    checkouts = _checkouts(steps)
    assert len(checkouts) == 3, f"{name}: expected EIE, CEG and Gate checkouts"
    for index, step in checkouts:
        ref = step["with"]["ref"]
        found = PROOF_REF.match(ref)
        assert found, f"{name}: {step['name']} ref {ref!r} does not read a proof output"
        proof_ids = [i for i, s in enumerate(steps[:index]) if s.get("id") == found.group(1)]
        assert proof_ids, (
            f"{name}: {step['name']} reads {found.group(1)}, which no earlier step defines"
        )
        assert step["with"].get("persist-credentials") is False
        assert "inputs." not in ref and "env." not in ref and "github." not in ref


@pytest.mark.parametrize("name", WORKFLOWS)
def test_every_proof_step_runs_the_full_proof(name: str) -> None:
    proofs = [s for s in _steps(name) if str(s.get("id", "")).startswith("trusted_")]
    assert {s["id"] for s in proofs} == {"trusted_eie", "trusted_ceg", "trusted_gate"}
    first = proofs[0]["run"]
    for step in proofs:
        run = step["run"]
        assert run == first, f"{name}: {step['id']} differs from the shared proof script"
        assert set(step["env"]) == {"PROOF_REPOSITORY", "PROOF_REVISION", "GH_TOKEN"}
    for fragment in (
        "^[0-9a-f]{40}$",
        '"$PROOF_REVISION" == "$GITHUB_SHA"',
        "compare/main...$PROOF_REVISION",
        "identical|behind)",
        'echo "revision=$PROOF_REVISION" >> "$GITHUB_OUTPUT"',
    ):
        assert fragment in first, f"{name}: proof script lacks {fragment!r}"


@pytest.mark.parametrize("name", WORKFLOWS)
def test_no_step_before_the_eie_proof_holds_the_token(name: str) -> None:
    steps = _steps(name)
    proof = next(i for i, s in enumerate(steps) if s.get("id") == "trusted_eie")
    for step in steps[:proof]:
        assert "secrets." not in yaml.safe_dump(step), step.get("name")


def _run_proof(
    tmp_path: Path, *, revision: str, repository: str, status: str | None
) -> tuple[int, str]:
    """Execute the real proof script; ``status=None`` makes the compare call fail."""
    (proof,) = [s for s in _steps("accept-eie-ceg.yml") if s.get("id") == "trusted_eie"]
    bindir = tmp_path / "bin"
    bindir.mkdir()
    gh = bindir / "gh"
    if status is None:
        gh.write_text("#!/usr/bin/env bash\nexit 1\n", "utf-8")
    else:
        gh.write_text(f"#!/usr/bin/env bash\nprintf '%s\\n' '{status}'\n", "utf-8")
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    output = tmp_path / "out"
    output.write_text("", "utf-8")
    env = {
        "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}",
        "PROOF_REPOSITORY": "Quantum-L9/Enrichment.Inference.Engine",
        "PROOF_REVISION": revision,
        "GITHUB_REPOSITORY": repository,
        "GITHUB_SHA": SHA_A,
        "GITHUB_OUTPUT": str(output),
    }
    result = subprocess.run(
        ["bash", "-c", proof["run"]], env=env, capture_output=True, text=True, check=False
    )
    return result.returncode, output.read_text("utf-8")


@pytest.mark.parametrize("status", ["identical", "behind"])
def test_proof_admits_a_revision_reachable_from_main(tmp_path: Path, status: str) -> None:
    code, out = _run_proof(
        tmp_path, revision=SHA_B, repository="Quantum-L9/Cognitive.Engine.Graphs", status=status
    )
    assert code == 0
    assert out == f"revision={SHA_B}\n"


@pytest.mark.parametrize("status", ["ahead", "diverged", ""])
def test_proof_refuses_a_revision_not_on_main(tmp_path: Path, status: str) -> None:
    code, out = _run_proof(
        tmp_path, revision=SHA_B, repository="Quantum-L9/Cognitive.Engine.Graphs", status=status
    )
    assert code == 2
    assert out == ""


def test_proof_fails_closed_when_the_compare_call_fails(tmp_path: Path) -> None:
    code, out = _run_proof(
        tmp_path, revision=SHA_B, repository="Quantum-L9/Cognitive.Engine.Graphs", status=None
    )
    assert code == 2
    assert out == ""


def test_proof_admits_this_runs_own_commit_without_the_api(tmp_path: Path) -> None:
    code, out = _run_proof(
        tmp_path,
        revision=SHA_A,
        repository="quantum-l9/enrichment.inference.engine",
        status=None,
    )
    assert code == 0
    assert out == f"revision={SHA_A}\n"


def test_proof_does_not_extend_own_commit_trust_to_another_commit(tmp_path: Path) -> None:
    code, out = _run_proof(
        tmp_path,
        revision=SHA_B,
        repository="Quantum-L9/Enrichment.Inference.Engine",
        status="ahead",
    )
    assert code == 2
    assert out == ""


@pytest.mark.parametrize("revision", ["", "main", "a" * 39, "A" * 40, "refs/pull/1/head"])
def test_proof_refuses_a_revision_that_is_not_an_exact_sha(tmp_path: Path, revision: str) -> None:
    code, out = _run_proof(
        tmp_path,
        revision=revision,
        repository="Quantum-L9/Cognitive.Engine.Graphs",
        status="identical",
    )
    assert code == 2
    assert out == ""

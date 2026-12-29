"""POST-MERGE-REUSE: a push to main skips Test Suite only when its pull request passed it
on that exact tree. Record: docs/ci/CI-DEDUP-EIE.md "Post-merge reuse"."""

from __future__ import annotations

import copy
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CI_PATH = ROOT / ".github" / "workflows" / "ci.yml"
SCRIPT = ROOT / "tools" / "post_merge_reuse.py"
_spec = importlib.util.spec_from_file_location("post_merge_reuse", SCRIPT)
assert _spec is not None and _spec.loader is not None
reuse = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(reuse)

REPO = "Quantum-L9/Enrichment.Inference.Engine"
LANDED, BEFORE, HEAD = "a" * 40, "b" * 40, "c" * 40
JOB = "Test Suite"
ARTIFACTS = f"repos/{REPO}/actions/runs/1/artifacts?name=coverage-pr-fast"
RUNS = (
    f"repos/{REPO}/actions/workflows/ci.yml/runs"
    f"?event=pull_request&status=success&head_sha={HEAD}&per_page=5"
)
JOBS = f"repos/{REPO}/actions/runs/1/jobs?per_page=100"
PULLS = f"repos/{REPO}/commits/{LANDED}/pulls"
COMPARE = f"repos/{REPO}/compare/{BEFORE}...{HEAD}"


def _world() -> dict[str, Any]:
    """GitHub's answers for a squash merge whose pull request passed on the same tree."""

    return {
        f"repos/{REPO}/git/commits/{LANDED}": {"tree": {"sha": "t"}, "parents": [{"sha": BEFORE}]},
        f"repos/{REPO}/git/commits/{HEAD}": {"tree": {"sha": "t"}, "parents": [{"sha": BEFORE}]},
        PULLS: [
            {
                "number": 7,
                "merge_commit_sha": LANDED,
                "merged_at": "2026-12-29T00:00:00Z",
                "head": {"sha": HEAD, "repo": {"full_name": REPO}},
                "base": {"ref": "main", "repo": {"full_name": REPO}},
            }
        ],
        COMPARE: {"behind_by": 0, "ahead_by": 2},
        RUNS: {
            "workflow_runs": [
                {
                    "id": 1,
                    "html_url": "https://run/1",
                    "head_sha": HEAD,
                    "event": "pull_request",
                    "status": "completed",
                    "conclusion": "success",
                    "head_repository": {"full_name": REPO},
                }
            ]
        },
        JOBS: {
            "jobs": [
                {
                    "name": JOB,
                    "conclusion": "success",
                    "steps": [
                        {"name": "Install Dependencies", "conclusion": "success"},
                        {"name": "Run PR-fast tests", "conclusion": "success"},
                    ],
                },
                {"name": "PostgreSQL Integration Tests", "conclusion": "success", "steps": []},
            ]
        },
        ARTIFACTS: {"artifacts": [{"name": "coverage-pr-fast", "expired": False}]},
    }


def _decide(world: dict[str, Any], before: str = BEFORE) -> dict[str, str]:
    return reuse.decide(world.__getitem__, REPO, LANDED, before, "main")["test"]


def test_a_merge_of_the_tested_tree_is_proven_and_names_its_evidence() -> None:
    decision = _decide(_world())
    assert decision["decision"] == "proven"
    assert decision["pull"] == "7" and decision["run"] == "1"
    assert decision["why"] == "reused from pull request #7 run 1: https://run/1"


def _pull(world: dict[str, Any]) -> dict[str, Any]:
    return world[PULLS][0]


def _run(world: dict[str, Any]) -> dict[str, Any]:
    return world[RUNS]["workflow_runs"][0]


def _job(world: dict[str, Any]) -> dict[str, Any]:
    return world[JOBS]["jobs"][0]


DOUBTS = {
    "a direct push, no pull request": lambda w: w.update({PULLS: []}),
    "a pull request this commit only belongs to": lambda w: _pull(w).update(
        merge_commit_sha="e" * 40
    ),
    "a pull request that is not merged": lambda w: _pull(w).update(merged_at=None),
    "a pull request from a fork": lambda w: _pull(w)["head"].update(repo={"full_name": "x/y"}),
    "a fork that was deleted": lambda w: _pull(w)["head"].update(repo=None),
    "a pull request into another branch": lambda w: _pull(w)["base"].update(ref="release"),
    "a different tree": lambda w: w[f"repos/{REPO}/git/commits/{HEAD}"].update(
        tree={"sha": "other"}
    ),
    "a head behind the previous tip": lambda w: w[COMPARE].update(behind_by=1),
    "no successful run": lambda w: w[RUNS].update(workflow_runs=[]),
    "a run of another head": lambda w: _run(w).update(head_sha="f" * 40),
    "a run of another event": lambda w: _run(w).update(event="push"),
    "a run still going": lambda w: _run(w).update(status="in_progress", conclusion=None),
    "a failed run": lambda w: _run(w).update(conclusion="failure"),
    "a cancelled run": lambda w: _run(w).update(conclusion="cancelled"),
    "a run from a fork": lambda w: _run(w).update(head_repository={"full_name": "x/y"}),
    "a run without the job": lambda w: _job(w).update(name="other"),
    "a job listed twice": lambda w: w[JOBS]["jobs"].append(copy.deepcopy(_job(w))),
    "a skipped job": lambda w: _job(w).update(conclusion="skipped"),
    "a failed job": lambda w: _job(w).update(conclusion="failure"),
    "a failed step": lambda w: _job(w)["steps"][1].update(conclusion="failure"),
    "a skipped step": lambda w: _job(w)["steps"][0].update(conclusion="skipped"),
    "an expired coverage report": lambda w: w[ARTIFACTS]["artifacts"][0].update(expired=True),
    "no coverage report": lambda w: w[ARTIFACTS].update(artifacts=[]),
    "an unreadable commit": lambda w: w.update({f"repos/{REPO}/git/commits/{LANDED}": {}}),
    "an unreadable run list": lambda w: w.update({RUNS: {}}),
    "an unreadable job list": lambda w: w.update({JOBS: []}),
    "a missing answer": lambda w: w.pop(COMPARE),
}


@pytest.mark.parametrize("doubt", sorted(DOUBTS))
def test_any_doubt_runs_the_job(doubt: str) -> None:
    world = _world()
    DOUBTS[doubt](world)
    decision = _decide(world)
    assert decision["decision"] == "run", doubt
    assert decision["why"] and "pull" not in decision and "run" not in decision


def test_a_push_of_more_than_the_landing_commit_runs() -> None:
    assert _decide(_world(), before="9" * 40)["decision"] == "run"
    assert _decide(_world(), before="")["decision"] == "run"


def test_an_api_error_runs() -> None:
    def api(path: str) -> Any:
        raise subprocess.CalledProcessError(1, ["gh", "api", path])

    assert reuse.decide(api, REPO, LANDED, BEFORE, "main")["test"]["decision"] == "run"


def test_a_later_good_run_proves_it_after_an_unusable_one() -> None:
    world = _world()
    bad = dict(_run(world), id=2, head_repository={"full_name": "x/y"})
    world[RUNS]["workflow_runs"].insert(0, bad)
    assert _decide(world)["run"] == "1"


def test_the_script_writes_the_decision_and_its_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _world()
    monkeypatch.setattr(reuse, "gh", world.__getitem__)
    output, summary = tmp_path / "output", tmp_path / "summary"
    for name, value in {
        "GITHUB_REPOSITORY": REPO,
        "GITHUB_SHA": LANDED,
        "BEFORE_SHA": BEFORE,
        "GITHUB_REF_NAME": "main",
        "GITHUB_OUTPUT": str(output),
        "GITHUB_STEP_SUMMARY": str(summary),
    }.items():
        monkeypatch.setenv(name, value)
    assert reuse.main() == 0
    assert output.read_text().splitlines() == [
        "test=proven",
        "test-pull=7",
        "test-run=1",
    ]
    assert "reused from pull request #7 run 1" in summary.read_text()

    monkeypatch.setenv("BEFORE_SHA", "")
    output.write_text("")
    assert reuse.main() == 0
    assert output.read_text().splitlines() == ["test=run", "test-pull=", "test-run="]


# --- agreement with ci.yml ------------------------------------------------------


def _jobs() -> dict[str, dict[str, Any]]:
    return yaml.safe_load(CI_PATH.read_text(encoding="utf-8"))["jobs"]


def _needs(job: dict[str, Any]) -> list[str]:
    needs = job.get("needs") or []
    return [needs] if isinstance(needs, str) else list(needs)


def test_the_deciding_job_runs_on_a_push_only_and_reads_nothing_it_may_not() -> None:
    jobs = _jobs()
    job = jobs["reuse"]
    assert job["if"] == "github.event_name == 'push'"
    assert job["permissions"] == {"contents": "read", "actions": "read", "pull-requests": "read"}
    assert job["timeout-minutes"] <= 5
    assert "needs" not in job
    expected = {
        name: f"${{{{ steps.reuse.outputs.{name} }}}}"
        for check in reuse.CHECKS
        for name in (check, f"{check}-pull", f"{check}-run")
    }
    assert job["outputs"] == expected
    checkout, decide = job["steps"]
    assert checkout["with"] == {"persist-credentials": False}
    assert decide["id"] == "reuse"
    assert decide["run"] == "python3 tools/post_merge_reuse.py"
    # Event data reaches the script through the environment, never the shell text.
    assert decide["env"] == {
        "GH_TOKEN": "${{ github.token }}",
        "BEFORE_SHA": "${{ github.event.before }}",
    }


def test_the_new_jobs_use_only_actions_this_repository_already_pins() -> None:
    pinned = set()
    for path in sorted(CI_PATH.parent.glob("*.yml")):
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        for name, job in document["jobs"].items():
            if path.name == "ci.yml" and name in ("reuse", "coverage-reuse"):
                continue
            pinned |= {step["uses"] for step in job.get("steps", []) if "uses" in step}
    jobs = _jobs()
    mine = [
        s["uses"]
        for name in ("reuse", "coverage-reuse")
        for s in jobs[name]["steps"]
        if "uses" in s
    ]
    assert len(mine) == 3 and set(mine) <= pinned


def test_a_reusable_job_is_gated_on_that_answer_and_runs_on_every_other_event() -> None:
    jobs = _jobs()
    assert set(reuse.CHECKS) == {"test"}
    job = jobs["test"]
    assert reuse.CHECKS["test"] == (job["name"],)
    assert job["needs"] == ["validate", "reuse"]
    # `reuse` is skipped off a push and leaves its output empty when it fails, so
    # only its `proven` skips the job; `!cancelled()` keeps a skipped need from
    # skipping it, and `validate` must still have succeeded.
    assert job["if"] == (
        "${{ !cancelled() && needs.validate.result == 'success' && "
        "needs.reuse.outputs.test != 'proven' }}"
    )
    # Every step runs on both events, so a pull request pass proves the push.
    assert not [step.get("name") for step in job["steps"] if "if" in step]
    assert "github.event_name" not in json.dumps(job["steps"])
    assert reuse.CHOSEN_BY_THE_CHANGE == {}


def test_no_other_job_is_gated() -> None:
    """Scanners, push-only jobs, the PostgreSQL tests and the deep plan never read the answer."""

    jobs = _jobs()
    readers = {
        name
        for name, job in jobs.items()
        if "reuse" in _needs(job) or "needs.reuse" in json.dumps(job)
    }
    assert readers == {"test", "coverage-reuse", "ci-gate"}
    # PG-IN-CI: every *_pg.py module on every event.
    assert "if" not in jobs["pg-integration"]
    assert "if" not in jobs["validate"] and "if" not in jobs["scorecard"]
    # Main's only per-push lint, type check and SDK channel check.
    assert jobs["lint"]["if"] == "github.event_name != 'pull_request'"
    assert jobs["sdk-channel"]["if"] == "github.event_name != 'pull_request'"


def test_main_still_gets_its_sonar_analysis_from_the_reused_coverage() -> None:
    jobs = _jobs()
    job = jobs["coverage-reuse"]
    assert job["needs"] == "reuse"
    assert job["if"] == "${{ needs.reuse.outputs.test == 'proven' }}"
    assert job["permissions"] == {"contents": "read", "actions": "read"}
    assert job["timeout-minutes"] <= 5
    download, require, upload = job["steps"]
    assert download["uses"].startswith("actions/download-artifact@")
    assert download["with"] == {
        "name": "coverage-pr-fast",
        "path": ".",
        "run-id": "${{ needs.reuse.outputs.test-run }}",
        "github-token": "${{ github.token }}",
    }
    assert "${{" not in require["run"] and "exit 1" in require["run"]
    [produced] = [
        s for s in jobs["test"]["steps"] if s.get("uses", "").startswith("actions/upload")
    ]
    assert upload["uses"] == produced["uses"] and upload["with"] == produced["with"]
    assert {"test": (upload["with"]["name"],)} == reuse.ARTIFACTS
    assert _needs(jobs["sonar"]) == ["test", "coverage-reuse"]


def _gate(needs: dict[str, dict[str, Any]], event: str, tmp_path: Path) -> tuple[int, str, str]:
    [step] = _jobs()["ci-gate"]["steps"]
    assert step["env"]["NEEDS_JSON"] == "${{ toJSON(needs) }}"
    script = step["run"].split("<<'PY'\n", 1)[1].rsplit("PY", 1)[0]
    summary = tmp_path / "summary"
    summary.write_text("")
    env = {
        **os.environ,
        "NEEDS_JSON": json.dumps(needs),
        "EVENT_NAME": event,
        "GITHUB_STEP_SUMMARY": str(summary),
    }
    done = subprocess.run(
        [sys.executable, "-c", script], env=env, capture_output=True, text=True, check=False
    )
    return done.returncode, done.stdout, summary.read_text()


def _push(test: str, **decided: Any) -> dict[str, dict[str, Any]]:
    results = {
        "validate": "success",
        "sdk-channel": "success",
        "lint": "success",
        "semgrep": "skipped",
        "test": test,
        "pg-integration": "success",
        "changed-select": "skipped",
        "scorecard": "success",
    }
    needs: dict[str, dict[str, Any]] = {
        job: {"result": r, "outputs": {}} for job, r in results.items()
    }
    needs["reuse"] = {"result": "success", "outputs": {}, **decided}
    return needs


PROOF = {"test": "proven", "test-pull": "7", "test-run": "1"}


def test_ci_gate_reports_a_reused_job_and_never_counts_it_as_passed(tmp_path: Path) -> None:
    assert "reuse" in _jobs()["ci-gate"]["needs"]
    code, printed, summary = _gate(_push("skipped", outputs=PROOF), "push", tmp_path)
    assert code == 0
    assert "reused from pull request #7 run 1" in printed
    assert "`test` did not run on this push: reused from pull request #7 run 1" in summary
    # Proven, yet it ran or failed: not what was decided.
    assert _gate(_push("success", outputs=PROOF), "push", tmp_path)[0] == 1
    assert _gate(_push("failure", outputs=PROOF), "push", tmp_path)[0] == 1
    # A reuse never covers another job.
    other = _push("skipped", outputs=PROOF)
    other["pg-integration"]["result"] = "skipped"
    assert _gate(other, "push", tmp_path)[0] == 1


@pytest.mark.parametrize(
    "decided",
    [
        {"outputs": {"test": "run", "test-pull": "", "test-run": ""}},
        {"outputs": {}},
        {"outputs": {"test": "proven", "test-pull": "", "test-run": "1"}},
        {"outputs": {"test": "proven", "test-pull": "7", "test-run": ""}},
        {"result": "failure", "outputs": PROOF},
        {"result": "skipped", "outputs": PROOF},
        {"result": "cancelled", "outputs": PROOF},
    ],
)
def test_a_job_skipped_for_any_other_reason_still_fails_the_gate(
    decided: dict[str, Any], tmp_path: Path
) -> None:
    code, printed, summary = _gate(_push("skipped", **decided), "push", tmp_path)
    assert code == 1 and "test=skipped" in printed and summary == ""
    # The same push passes once the job itself ran, whatever `reuse` did.
    if decided["outputs"].get("test") != "proven":
        assert _gate(_push("success", **decided), "push", tmp_path)[0] == 0


def test_a_pull_request_is_never_reused(tmp_path: Path) -> None:
    needs = _push("skipped", result="skipped", outputs=PROOF)
    needs.update(
        {name: {"result": "skipped", "outputs": {}} for name in ("sdk-channel", "lint")},
    )
    needs["changed-select"]["result"] = "success"
    assert _gate(needs, "pull_request", tmp_path)[0] == 1
    needs["reuse"]["result"] = "success"
    assert _gate(needs, "pull_request", tmp_path)[0] == 1
    needs["test"]["result"] = "success"
    assert _gate(needs, "pull_request", tmp_path)[0] == 0

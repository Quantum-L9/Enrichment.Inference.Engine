"""One owner per check on a pull request (CI-DEDUP-EIE, docs/ci/CI-DEDUP-EIE.md).

Core's required `Analyze (central Core)` workflow (Quantum-L9/l9-ci-core
.github/workflows/org-ci.yml, triggers pull_request and merge_group) runs
`make check`, `make test-fast`, gitleaks, CodeQL and pip-audit on every pull
request. A repository workflow that runs one of them again on a pull request
spends runner minutes and proves nothing new. Within this repository, each
remaining check has exactly one pull-request job.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"
PR_EVENTS = {"pull_request", "pull_request_target", "merge_group"}


def _triggers(data: dict) -> set[str]:
    on = data.get("on", data.get(True))
    if isinstance(on, str):
        return {on}
    if isinstance(on, list):
        return set(on)
    return set(on or {})


def _load(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def _pr_steps() -> list[tuple[str, str, dict]]:
    """Every step of every job that can run on a pull-request event."""
    found = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not _triggers(data) & PR_EVENTS:
            continue
        for job_id, job in (data.get("jobs") or {}).items():
            condition = str(job.get("if") or "")
            # A job whose condition excludes pull_request cannot run on one.
            if re.search(r"github\.event_name\s*!=\s*'pull_request'", condition):
                continue
            # A job confined to non-PR branches (refactor/**) is still a PR job
            # when its workflow triggers on pull_request: no exception here.
            for step in job.get("steps", []):
                found.append((path.name, job_id, step))
    return found


def _pr_jobs_running(pattern: str) -> list[str]:
    regex = re.compile(pattern)
    jobs = {
        f"{workflow}:{job_id}"
        for workflow, job_id, step in _pr_steps()
        if regex.search(f"{step.get('run') or ''} {step.get('uses') or ''}")
    }
    return sorted(jobs)


def test_the_pull_request_step_scan_finds_jobs() -> None:
    """Guard the discovery: an empty scan would pass every check below."""
    jobs = {f"{w}:{j}" for w, j, _ in _pr_steps()}
    assert "pr-pipeline.yml:semgrep" in jobs
    assert "compliance.yml:architecture-compliance" in jobs


@pytest.mark.parametrize(
    "pattern",
    [r"\bruff (check|format)\b", r"\bmypy\b", r"\bmake check\b"],
)
def test_lint_and_type_check_run_only_in_core(pattern: str) -> None:
    assert _pr_jobs_running(pattern) == []


def test_make_test_fast_runs_in_at_most_one_repository_job() -> None:
    assert len(_pr_jobs_running(r"\bmake test-fast\b")) <= 1


def test_one_sbom_per_pull_request() -> None:
    assert _pr_jobs_running(r"anchore/sbom-action|cyclonedx") == ["supply-chain.yml:cyclonedx-sbom"]


# Steps of `make setup` / `make validate` / `make test-fast` (Repo.mk), which
# Core's required `Analyze (central Core)` runs on every pull request and merge
# group. No repository job runs them again on a pull request.
CORE_OWNED = [
    r"tools/verify_contracts\.py",
    r"tools/audit_engine\.py --strict",
    r"check_compliance_terminology\.py",
    r"python scripts/verify_node_constitution\.py",
    r"l9_contract_control\.py verify-constitution",
    r"l9_contract_control\.py verify-attestation",
    r"validate_sdk_pin\.py --verify-tag",
    r"\buv lock --check\b",
    r"tests/contracts/tier2/",
    r"local_pr_pipeline/compliance_kb_validate\.py",
]


@pytest.mark.parametrize("command", CORE_OWNED)
def test_core_owned_repository_checks_do_not_rerun_on_pull_requests(command: str) -> None:
    assert _pr_jobs_running(command) == []


# Checks only this repository runs on a pull request: exactly one job each.
REPOSITORY_OWNED = {
    r"--config \.semgrep/": "pr-pipeline.yml:semgrep",
    r"docs_link_check_local\.py|docs_consistency_local\.sh": "pr-pipeline.yml:docs",
    r"from fastapi import": "compliance.yml:architecture-compliance",
    r"l9_contract_control\.py select-gates": "pr-pipeline.yml:l9",
    r"l9_contract_control\.py review-signal|contract_bound_local\.py": (
        "l9-contract-control.yml:review-signal"
    ),
}


@pytest.mark.parametrize(("command", "owner"), sorted(REPOSITORY_OWNED.items()))
def test_each_repository_check_has_one_pull_request_owner(command: str, owner: str) -> None:
    assert _pr_jobs_running(command) == [owner]


@pytest.mark.parametrize("workflow", ["codeql.yml", "gitleaks.yml"])
def test_core_owned_scans_keep_their_default_branch_runs_only(workflow: str) -> None:
    triggers = _triggers(_load(workflow))
    assert not triggers & PR_EVENTS, triggers
    on = _load(workflow).get("on", _load(workflow).get(True))
    assert "main" in on["push"]["branches"]


def test_codeql_still_runs_on_its_schedule() -> None:
    assert "schedule" in _triggers(_load("codeql.yml"))


def test_architecture_compliance_runs_on_every_base_for_python_changes() -> None:
    """It replaces pr-pipeline's compliance job, which ran on every base.

    No branches filter, so stacked pull requests keep the check. Its paths
    filter must still admit every Python file, the only files its two checks
    read.
    """
    data = _load("compliance.yml")
    trigger = data.get("on", data.get(True))["pull_request"] or {}
    assert not {"branches", "branches-ignore", "paths-ignore"} & set(trigger)
    assert "**/*.py" in trigger.get("paths", ["**/*.py"])


def test_semgrep_owner_runs_for_pull_requests_to_every_base() -> None:
    """ci.yml's pull_request trigger is main-only; the owner must not be."""
    data = _load("pr-pipeline.yml")
    trigger = data.get("on", data.get(True))["pull_request"] or {}
    assert not {"branches", "branches-ignore", "paths", "paths-ignore"} & set(trigger)
    assert "semgrep" in data["jobs"]

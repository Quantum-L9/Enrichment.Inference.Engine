"""One owner per check on a pull request (CI-DEDUP-EIE, docs/ci/CI-DEDUP-EIE.md).

Core's required `Analyze (central Core)` workflow (Quantum-L9/l9-ci-core
.github/workflows/org-ci.yml, triggers pull_request and merge_group) runs
`make check`, `make test-fast`, gitleaks, CodeQL and pip-audit on every pull
request. A repository workflow that runs one of them again on a pull request
spends runner minutes and proves nothing new. Within this repository, each
remaining check has exactly one pull-request job.
"""

from __future__ import annotations

import fnmatch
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


NON_DEFAULT_BASE_ONLY = "github.base_ref != github.event.repository.default_branch"


def _runs_on_a_default_base_pull_request(job: dict) -> bool:
    """Whether a job can run on a pull request into the default branch.

    That is where Core's org CI runs (ruleset 21895545 targets ~DEFAULT_BRANCH),
    so it is the event on which a repository copy of a Core check is a
    duplicate. A job confined to other bases is the only run for its event.
    """
    condition = str(job.get("if") or "")
    if re.search(r"github\.event_name\s*!=\s*'pull_request'", condition):
        return False
    # Confined to named non-PR events (`event_name == 'schedule' || ...`).
    events = re.findall(r"github\.event_name\s*==\s*'([a-z_]+)'", condition)
    if events and "||" in condition and not set(events) & PR_EVENTS:
        return False
    if events and "||" not in condition and "&&" not in condition and not set(events) & PR_EVENTS:
        return False
    return NON_DEFAULT_BASE_ONLY not in condition


DEFAULT_BRANCH = "main"


def _glob(pattern: str, ref: str) -> bool:
    """GitHub filter-pattern match (workflow syntax "Filter pattern cheat sheet").

    `**` crosses `/`, `*` does not; `?` and `+` make the preceding character
    optional or repeated; `[...]` is a character class. Anything else is literal.
    """
    regex, i = "", 0
    while i < len(pattern):
        char = pattern[i]
        if pattern.startswith("**", i):
            regex, i = regex + ".*", i + 2
            continue
        if char == "*":
            regex += "[^/]*"
        elif char in "?+":
            regex += char
        elif char == "[":
            end = pattern.find("]", i + 1)
            if end == -1:
                regex += re.escape(char)
            else:
                regex, i = regex + pattern[i : end + 1], end + 1
                continue
        else:
            regex += re.escape(char)
        i += 1
    return re.fullmatch(regex, ref) is not None


def _admits(filters: list[str], ref: str) -> bool:
    """Ordered GitHub branch filter: the last matching pattern decides; `!` negates."""
    admitted = False
    for pattern in filters:
        if pattern.startswith("!"):
            if _glob(pattern[1:], ref):
                admitted = False
        elif _glob(pattern, ref):
            admitted = True
    return admitted


def _excludes_default_base(data: dict) -> bool:
    """A pull_request trigger whose branch filter does not admit the default branch."""
    on = data.get("on", data.get(True))
    if not isinstance(on, dict) or set(on) & PR_EVENTS != {"pull_request"}:
        return False
    trigger = on["pull_request"] or {}
    if "branches-ignore" in trigger:
        return any(_glob(p, DEFAULT_BRANCH) for p in trigger["branches-ignore"])
    if "branches" in trigger:
        return not _admits(trigger["branches"], DEFAULT_BRANCH)
    return False


@pytest.mark.parametrize(
    ("trigger", "excluded"),
    [
        ({"branches": ["**"]}, False),
        ({"branches": ["main"]}, False),
        ({"branches": ["develop"]}, True),
        ({"branches": ["**", "!main"]}, True),
        ({"branches-ignore": ["main"]}, True),
        ({"branches-ignore": ["l10/**"]}, False),
        ({"branches": ["ma[i]n"]}, False),
        ({"branches": ["mai?n"]}, False),
        ({"branches": ["m+ain"]}, False),
        ({"branches": ["release/*"]}, True),
        ({"branches-ignore": ["[m]ain"]}, True),
        ({}, False),
    ],
)
def test_branch_filter_semantics(trigger: dict, excluded: bool) -> None:
    assert _excludes_default_base({"on": {"pull_request": trigger}}) is excluded


def _pr_steps() -> list[tuple[str, str, dict]]:
    """Every step of every job that can run on a pull request into the default branch."""
    found = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not _triggers(data) & PR_EVENTS or _excludes_default_base(data):
            continue
        for job_id, job in (data.get("jobs") or {}).items():
            if not _runs_on_a_default_base_pull_request(job):
                continue
            # A job confined to non-PR branches (refactor/**) is still a PR job
            # when its workflow triggers on pull_request: no exception here.
            for step in job.get("steps", []):
                # A step whose condition excludes pull_request does not run on one.
                if re.search(
                    r"github\.event_name\s*!=\s*'pull_request'", str(step.get("if") or "")
                ):
                    continue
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
def test_core_owned_scans_skip_default_base_pull_requests(workflow: str) -> None:
    data = _load(workflow)
    if _triggers(data) & PR_EVENTS and not _excludes_default_base(data):
        assert all(not _runs_on_a_default_base_pull_request(job) for job in data["jobs"].values())
    on = data.get("on", data.get(True))
    assert "main" in on["push"]["branches"]


def test_core_parity_job_runs_only_where_core_does_not() -> None:
    job = _load("pr-pipeline.yml")["jobs"]["core-parity"]
    assert NON_DEFAULT_BASE_ONLY in job["if"]
    runs = [step.get("run") or "" for step in job["steps"]]
    for target in ("make setup", "make validate", "make check", "make test-fast"):
        assert any(target in run for run in runs), target


def test_codeql_still_runs_on_its_schedule() -> None:
    assert "schedule" in _triggers(_load("codeql.yml"))


def test_contract_verification_still_runs_on_push_to_main() -> None:
    """Core does not run on push; compliance.yml keeps the contract steps there."""
    data = _load("compliance.yml")
    on = data.get("on", data.get(True))
    assert on["push"] == {"branches": ["main"]}
    steps = data["jobs"]["architecture-compliance"]["steps"]
    verify = [s for s in steps if "tools/verify_contracts.py" in str(s.get("run") or "")]
    assert len(verify) == 1
    assert verify[0]["if"] == "github.event_name != 'pull_request'"
    assert "||" not in verify[0]["run"] and not verify[0].get("continue-on-error")
    # The KB step is the schema validator make validate uses, not a parse-only check.
    kb = [s for s in steps if "kb" in str(s.get("name") or "").lower()]
    assert [s["run"].strip() for s in kb] == ["python3 tools/validate_kb_rules.py"]
    assert kb[0]["if"] == "github.event_name != 'pull_request'"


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


STACKED_EXAMPLE_BASE = "l10/b-extension-capture"


def _admits_base(data: dict, base: str) -> bool:
    on = data.get("on", data.get(True))
    if isinstance(on, (list, str)):
        return "pull_request" in on
    if not isinstance(on, dict) or "pull_request" not in on:
        return False
    trigger = on["pull_request"] or {}
    if "branches-ignore" in trigger:
        return not any(_glob(p, base) for p in trigger["branches-ignore"])
    if "branches" in trigger:
        return _admits(trigger["branches"], base)
    return True


def _stacked_jobs_running(pattern: str) -> list[str]:
    """Distinct workflow:job owners of a command on a PR into a non-default base."""
    regex, owners = re.compile(pattern), set()
    for path in sorted(WORKFLOWS.glob("*.yml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not _admits_base(data, STACKED_EXAMPLE_BASE):
            continue
        for job_id, job in (data.get("jobs") or {}).items():
            condition = str(job.get("if") or "")
            if re.search(r"github\.event_name\s*!=\s*'pull_request'", condition):
                continue
            events = re.findall(r"github\.event_name\s*==\s*'([a-z_]+)'", condition)
            if events and not set(events) & PR_EVENTS:
                continue
            for step in job.get("steps", []):
                if re.search(
                    r"github\.event_name\s*!=\s*'pull_request'", str(step.get("if") or "")
                ):
                    continue
                if regex.search(f"{step.get('run') or ''} {step.get('uses') or ''}"):
                    owners.add(f"{path.name}:{job_id}")
    return sorted(owners)


@pytest.mark.parametrize(
    "command",
    [r"\bmake setup\b", r"\bmake validate\b", r"\bmake check\b", r"\bmake test-fast\b"],
)
def test_a_stacked_pull_request_runs_each_core_step_in_exactly_one_job(command: str) -> None:
    """On a base Core does not run on, one repository job runs each Core step."""
    assert _stacked_jobs_running(command) == ["pr-pipeline.yml:core-parity"]


@pytest.mark.parametrize(
    "command",
    [
        r"\bruff (check|format)\b",
        r"\bmypy\b",
        r"\bmake type-check\b",
        r"python scripts/verify_node_constitution\.py",
        r"l9_contract_control\.py verify-(constitution|attestation)",
    ],
)
def test_a_stacked_pull_request_runs_core_commands_only_through_core_parity(
    command: str,
) -> None:
    """No second job runs a Core command directly; core-parity runs it via `make`."""
    assert _stacked_jobs_running(command) == []


def test_a_stacked_pull_request_runs_semgrep_in_exactly_one_job() -> None:
    assert _stacked_jobs_running(r"--config \.semgrep/") == ["pr-pipeline.yml:semgrep"]


def test_a_stacked_pull_request_runs_gitleaks_in_exactly_one_job() -> None:
    assert _stacked_jobs_running(r"gitleaks/gitleaks-action@") == ["gitleaks.yml:gitleaks"]


# --- Audit of PR #487: a stacked pull request has no Core run -----------------
#
# The org ruleset that runs Core's `Analyze (central Core)` (ruleset 21895545)
# targets `~DEFAULT_BRANCH` only. A pull request into another base (a stacked
# PR, e.g. into `l10/b-extension-capture`; 11 of this repository's last 100
# pull requests) gets no Core run at all. For that head the repository's own
# job is the only run, so it is not a duplicate, and removing it leaves zero
# runs. The spec's rule is "exactly one job", not zero.

STACKED_BASE = "l10/b-extension-capture"


def _runs_on_a_stacked_pull_request(data: dict, job_id: str) -> bool:
    on = data.get("on", data.get(True))
    if not isinstance(on, dict) or "pull_request" not in on:
        return isinstance(on, (list, str)) and "pull_request" in on
    trigger = on["pull_request"] or {}
    branches = trigger.get("branches")
    if branches is not None and not any(
        fnmatch.fnmatch(STACKED_BASE, pattern) for pattern in branches
    ):
        return False
    job = data["jobs"][job_id]
    condition = str(job.get("if", ""))
    if "github.event_name != 'pull_request'" in condition:
        return False
    if re.search(r"github\.event_name == '(?!pull_request)", condition):
        return False
    needs = job.get("needs") or []
    needs = [needs] if isinstance(needs, str) else needs
    if "always()" not in condition:
        return all(_runs_on_a_stacked_pull_request(data, need) for need in needs)
    return True


def _stacked_pr_commands() -> str:
    text = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job_id, job in (data.get("jobs") or {}).items():
            if _runs_on_a_stacked_pull_request(data, job_id):
                for step in job.get("steps", []):
                    text.append(str(step.get("run") or ""))
                    text.append(str(step.get("uses") or ""))
    return "\n".join(text)


@pytest.mark.parametrize(
    ("check", "pattern"),
    [
        ("test-fast", r"make test-fast"),
        ("ruff lint", r"ruff check|make check"),
        ("mypy", r"\bmypy\b|make check|make type-check"),
        ("gitleaks", r"gitleaks"),
        ("semgrep policy", r"--config \.semgrep"),
        ("node constitution", r"verify_node_constitution\.py|make validate"),
    ],
)
def test_a_stacked_pull_request_still_runs_each_check_once(check: str, pattern: str) -> None:
    """Core does not run on a PR into a non-default base; the repository must."""
    assert re.search(pattern, _stacked_pr_commands()), (
        f"{check}: no repository job runs it on a pull request into "
        f"{STACKED_BASE!r}, where Core's org CI does not run"
    )


def test_semgrep_owner_runs_for_pull_requests_to_every_base() -> None:
    """ci.yml's pull_request trigger is main-only; the owner must not be."""
    data = _load("pr-pipeline.yml")
    trigger = data.get("on", data.get(True))["pull_request"] or {}
    assert not {"branches", "branches-ignore", "paths", "paths-ignore"} & set(trigger)
    assert "semgrep" in data["jobs"]


def _pr_fast_selection() -> list[str]:
    """The literal test paths Repo.mk `repo-test-fast` hands pytest."""
    text = (Path(__file__).resolve().parents[2] / "Repo.mk").read_text(encoding="utf-8")
    recipe = re.search(r"^repo-test-fast:.*?(?=^\S)", text, re.MULTILINE | re.DOTALL)
    assert recipe, "Repo.mk has no repo-test-fast recipe"
    paths = re.findall(r"^\s+(tests/[^\s\\]*)\s*\\$", recipe.group(0), re.MULTILINE)
    assert paths, "repo-test-fast names no literal test path"
    return [path.rstrip("/") for path in paths]


def _runs_the_pr_fast_selection(run: str, selection: list[str]) -> bool:
    """A step that runs the PR-fast selection, by make target or by its pytest paths."""
    if re.search(r"\bmake\b[^\n]*?\b(?:repo-)?test-fast\b", run):
        return True
    if re.search(r"\$\(MAKE\)[^\n]*?\b(?:repo-)?test-fast\b", run):
        return True
    if not re.search(r"\bpytest\b", run):
        return False
    return any(
        re.search(rf"(?<![\w./-]){re.escape(path)}(?:/[\w./-]*)?(?![\w.-])", run)
        for path in selection
    )


def test_a_default_base_pull_request_runs_the_pr_fast_selection_once_in_test_suite() -> None:
    """Audit of PR #487, amended to the master's ruling (2026-12-02).

    Ruled contract: on a pull request into the default branch EXACTLY ONE
    repository job runs the PR-fast test selection (Repo.mk repo-test-fast:
    its literal pytest paths, or `make test-fast` / `make repo-test-fast`).
    It is ci.yml `Test Suite`, and it writes coverage.xml and uploads the
    `coverage-pr-fast` artifact the SonarCloud PR quality gate imports. No
    other repository job may run it, whether by the make target or by a
    pytest invocation of the selection's paths.

    Named exception to exactly-once per head: Core's required `Analyze
    (central Core)` runs the same selection, and this repository's Test Suite
    runs it again only because Sonar needs coverage for the head. Removal
    trigger: CORE-COVERAGE-ARTIFACT, when Core's run hands Sonar the PR-fast
    coverage for the same head. Then this test returns to "no repository job
    runs the selection on a default-base pull request".

    This replaces the auditor's 2b18144 version (Core-only), which encoded the
    CTO's earlier ruling that the master overruled.
    """
    selection = _pr_fast_selection()
    running: dict[str, list[dict]] = {}
    for workflow, job_id, step in _pr_steps():
        if _runs_the_pr_fast_selection(str(step.get("run") or ""), selection):
            running.setdefault(f"{workflow}:{job_id}", []).append(step)
    assert sorted(running) == ["ci.yml:test"], sorted(running)
    test_job = _load("ci.yml")["jobs"]["test"]
    assert test_job["name"] == "Test Suite"
    runs = running["ci.yml:test"]
    assert len(runs) == 1, "Test Suite runs the PR-fast selection more than once"
    assert "coverage.xml" in str(runs[0]["run"])
    pr_steps = [s for w, j, s in _pr_steps() if (w, j) == ("ci.yml", "test")]
    assert any(
        str(s.get("uses") or "").startswith("actions/upload-artifact@")
        and (s.get("with") or {}).get("name") == "coverage-pr-fast"
        for s in pr_steps
    ), "Test Suite does not upload coverage-pr-fast on a default-base pull request"


# --- Audit of PR #487: the SonarCloud PR analysis is a gate (master ruling) ---
#
# The master ruled that the SonarCloud pull-request analysis with PR-fast
# coverage is a gate, not a duplicate. On a pull request into main a Sonar scan
# must therefore run, and a job it needs must write and upload the PR-fast
# coverage report that scan imports, on that same event.

_SONAR_TOKEN = re.compile(
    r"\s*(?:(?P<s>'[^']*')|(?P<op>==|!=|&&|\|\||\(|\)|!)|(?P<ctx>[A-Za-z_][\w.\-]*(?:\(\))?))"
)
_MAIN_PR = {
    "github.event_name": "pull_request",
    "github.base_ref": "main",
    "github.event.pull_request.base.ref": "main",
    "github.event.repository.default_branch": "main",
}


def _sonar_evaluate(condition: object, jobs: dict | None = None) -> bool:
    """A narrow GitHub-expression evaluator for a pull request into main.

    ==, !=, &&, ||, !, () over the contexts above; always() and success() are
    true, cancelled() and failure() false; an absent condition runs. With
    *jobs*, `needs.<job>.result` is `success` when that job runs on the pull
    request and `skipped` when it does not. An unknown token raises, so a
    condition this model cannot read fails the test instead of passing it.
    """
    if condition is None:
        return True
    text = str(condition).strip()
    if text.startswith("${{") and text.endswith("}}"):
        text = text[3:-2]
    tokens: list[tuple[str, str]] = []
    position = 0
    while position < len(text.rstrip()):
        match = _SONAR_TOKEN.match(text, position)
        assert match and match.end() > position, f"unreadable condition: {condition!r}"
        kind = match.lastgroup or ""
        tokens.append((kind, match.group(kind)))
        position = match.end()

    def value(index: int) -> tuple[object, int]:
        kind, token = tokens[index]
        if token == "!":
            inner, index = value(index + 1)
            return not inner, index
        if token == "(":
            result, index = disjunction(index + 1)
            assert tokens[index][1] == ")", condition
            return result, index + 1
        if kind == "s":
            return token[1:-1], index + 1
        if token in ("always()", "success()"):
            return True, index + 1
        if token in ("cancelled()", "failure()"):
            return False, index + 1
        result_of = re.fullmatch(r"needs\.([\w-]+)\.result", token)
        if kind == "ctx" and result_of and jobs is not None:
            needed = jobs[result_of[1]]
            return "success" if _sonar_evaluate(needed.get("if"), jobs) else "skipped", index + 1
        if kind == "ctx" and token.startswith("needs."):
            # A job output another job sets: on a pull request into main the
            # deep-plan admission sets none, so it reads as the empty string.
            return "", index + 1
        assert kind == "ctx" and token in _MAIN_PR, f"unknown context {token!r}"
        return _MAIN_PR[token], index + 1

    def comparison(index: int) -> tuple[object, int]:
        left, index = value(index)
        if index < len(tokens) and tokens[index][1] in ("==", "!="):
            operator = tokens[index][1]
            right, index = value(index + 1)
            return (left == right) == (operator == "=="), index
        return left, index

    def conjunction(index: int) -> tuple[object, int]:
        result, index = comparison(index)
        while index < len(tokens) and tokens[index][1] == "&&":
            right, index = comparison(index + 1)
            result = bool(result) and bool(right)
        return result, index

    def disjunction(index: int) -> tuple[object, int]:
        result, index = conjunction(index)
        while index < len(tokens) and tokens[index][1] == "||":
            right, index = conjunction(index + 1)
            result = bool(result) or bool(right)
        return result, index

    result, index = disjunction(0)
    assert index == len(tokens), f"trailing tokens in {condition!r}"
    return bool(result)


def test_a_default_base_pull_request_runs_a_sonar_scan_with_coverage() -> None:
    """Master ruling on #487: the Sonar PR analysis with PR-fast coverage is a gate."""
    jobs = _load("ci.yml")["jobs"]
    sonar = [
        (job_id, job)
        for job_id, job in jobs.items()
        if str(job.get("uses") or "").endswith("/sonarcloud.yml")
        and _sonar_evaluate(job.get("if"), jobs)
    ]
    assert len(sonar) == 1, "no SonarCloud scan runs on a pull request into main"
    job_id, job = sonar[0]
    needs = job.get("needs") or []
    needs = [needs] if isinstance(needs, str) else list(needs)
    producers = []
    for need in needs:
        producer = jobs[need]
        if not _sonar_evaluate(producer.get("if"), jobs):
            continue
        steps = [s for s in producer.get("steps", []) if _sonar_evaluate(s.get("if"))]
        writes = any("coverage.xml" in str(s.get("run") or "") for s in steps)
        uploads = any(
            str(s.get("uses") or "").startswith("actions/upload-artifact@")
            and (s.get("with") or {}).get("name") == "coverage-pr-fast"
            for s in steps
        )
        if writes and uploads:
            producers.append(need)
    assert producers, (
        f"{job_id}: no job it needs writes and uploads the PR-fast coverage.xml "
        "(artifact coverage-pr-fast) on a pull request into main"
    )
    assert "coverage-pr-fast" in (WORKFLOWS / "sonarcloud.yml").read_text(encoding="utf-8")

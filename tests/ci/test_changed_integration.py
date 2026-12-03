"""DEEP-GUARD: a pull request runs the integration test files it changes.

Record: docs/ci/CI-DEDUP-EIE.md "Changed integration tests". Spec:
Quantum-L9/l9-ci-core docs/campaigns/ci-core-analyze-01/lanes/DEEP-GUARD.md.

These hold the selection rule (tools/changed_integration.py, the same rule as
Core's expense judge), the two ci.yml jobs that carry it, CI Gate's handling of
them, and the tests/deep_guard_selection.py plugin that runs exactly the
selection.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CI = ROOT / ".github" / "workflows" / "ci.yml"
sys.path.insert(0, str(ROOT / "tools"))

import changed_integration as ci  # noqa: E402

EXCLUDE = (
    "tests/integration/*_pg.py",
    "tests/integration/test_l5_guard_seam.py",
    "tests/integration/test_two_writer_companion_resync_seam.py",
)
FULL_ON = ("tests/conftest.py", "pyproject.toml", "uv.lock", "tools/deps/**")
SHARED = ("L9_PR_SELECTION", "L9_PR_SELECTION_EXCLUDE", "L9_PR_SELECTION_FULL_ON")


def _write(root: Path, relative: str, text: str = "def test_ok():\n    pass\n") -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    for name in ("test_api.py", "test_seam_x.py", "test_store_pg.py", "test_l5_guard_seam.py"):
        _write(tmp_path, f"tests/integration/{name}")
    _write(tmp_path, "tests/integration/conftest.py", "")
    return tmp_path


def _select(root: Path, changed: tuple[str, ...] | None):
    return ci.select(root, "tests/integration", EXCLUDE, FULL_ON, changed)


# --- the rule -----------------------------------------------------------------


def test_a_changed_integration_test_is_selected(tree: Path) -> None:
    mode, selected, deleted, reason = _select(
        tree, ("tests/integration/test_api.py", "app/engines/x.py")
    )
    assert (mode, selected, deleted, reason) == (
        "changed",
        ("tests/integration/test_api.py",),
        (),
        "",
    )


def test_pg_and_seam_modules_are_never_selected(tree: Path) -> None:
    _, selected, _, _ = _select(
        tree,
        (
            "tests/integration/test_store_pg.py",
            "tests/integration/test_l5_guard_seam.py",
        ),
    )
    assert selected == ()


def test_an_engine_only_change_selects_nothing(tree: Path) -> None:
    assert _select(tree, ("app/engines/x.py",)) == ("changed", (), (), "")


def test_a_deleted_test_is_listed_and_not_run(tree: Path) -> None:
    mode, selected, deleted, _ = _select(tree, ("tests/integration/test_gone.py",))
    assert (mode, selected, deleted) == ("changed", (), ("tests/integration/test_gone.py",))


def test_a_rename_selects_the_new_path(tree: Path) -> None:
    _write(tree, "tests/integration/test_renamed.py")
    _, selected, deleted, _ = _select(
        tree, ("tests/integration/test_old.py", "tests/integration/test_renamed.py")
    )
    assert selected == ("tests/integration/test_renamed.py",)
    assert deleted == ("tests/integration/test_old.py",)


@pytest.mark.parametrize(
    ("changed", "reason"),
    [
        (("tests/integration/conftest.py",), "is not a test file under"),
        (("tests/integration/helpers/data.json",), "is not a test file under"),
        (("tests/conftest.py",), "matches L9_PR_SELECTION_FULL_ON"),
        (("tools/deps/install_locked.sh",), "matches L9_PR_SELECTION_FULL_ON"),
        (None, "the pull request's diff is unreadable"),
    ],
)
def test_shared_inputs_or_an_unreadable_diff_select_the_full_set(
    tree: Path, changed: tuple[str, ...] | None, reason: str
) -> None:
    mode, selected, _, why = _select(tree, changed)
    assert mode == "full"
    assert reason in why
    assert selected == ("tests/integration/test_api.py", "tests/integration/test_seam_x.py")


def test_the_summary_line_is_exact_and_never_claims_full_coverage() -> None:
    line = ci.summary_line(
        "ci.yml:j:s", "tests/integration", "changed", ("tests/integration/test_api.py",), (), ""
    )
    assert line == (
        "- Pull-request test selection (declared, `ci.yml:j:s`): changed under "
        "`tests/integration`: 1 file(s): `tests/integration/test_api.py`; "
        "deep suite not run: this is a changed-file selection, not full coverage"
    )


@pytest.mark.parametrize(
    "env",
    [
        {},
        {"L9_PR_SELECTION": "all", "L9_PR_SELECTION_DIRECTORY": "tests/integration"},
        {"L9_PR_SELECTION": "changed-files", "L9_PR_SELECTION_DIRECTORY": "/abs"},
        {
            "L9_PR_SELECTION": "changed-files",
            "L9_PR_SELECTION_DIRECTORY": "tests/integration",
            "L9_PR_SELECTION_EXCLUDE": "../x.py",
        },
    ],
)
def test_a_malformed_declaration_fails_the_job_by_name(
    tmp_path: Path, env: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert ci.main(env, tmp_path) == 1
    assert "::error title=Changed integration selection::" in capsys.readouterr().out


def test_main_writes_outputs_and_the_summary(tree: Path) -> None:
    git = ["git", "-C", str(tree)]
    identity = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "base"]):
        subprocess.run([*git, *args], check=True, env=identity)
    base = subprocess.run(
        [*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    subprocess.run([*git, "switch", "-qc", "pr"], check=True, env=identity)
    _write(tree, "tests/integration/test_api.py", "def test_ok():\n    assert 1\n")
    subprocess.run([*git, "commit", "-qam", "pr"], check=True, env=identity)
    subprocess.run([*git, "switch", "-q", "--detach", base], check=True, env=identity)
    subprocess.run([*git, "merge", "-q", "--no-ff", "pr", "-m", "m"], check=True, env=identity)
    output, summary = tree / "out", tree / "summary"
    env = {
        "L9_PR_SELECTION": "changed-files",
        "L9_PR_SELECTION_DIRECTORY": "tests/integration",
        "L9_PR_SELECTION_EXCLUDE": " ".join(EXCLUDE),
        "GITHUB_OUTPUT": str(output),
        "GITHUB_STEP_SUMMARY": str(summary),
    }
    assert ci.main(env, tree) == 0
    assert output.read_text(encoding="utf-8").splitlines() == [
        "run=true",
        "mode=changed",
        "files=tests/integration/test_api.py",
    ]
    assert ci.DEEP_NOT_RUN in summary.read_text(encoding="utf-8")


# --- ci.yml -------------------------------------------------------------------


def _jobs() -> dict:
    return yaml.safe_load(CI.read_text(encoding="utf-8"))["jobs"]


def _run_step() -> dict:
    [step] = [
        s
        for s in _jobs()["changed-integration"]["steps"]
        if s.get("name") == "Run the changed integration tests"
    ]
    return step


def test_both_jobs_carry_one_declaration() -> None:
    select_env = _jobs()["changed-select"]["env"]
    run_env = _run_step()["env"]
    for key in SHARED:
        assert select_env[key] == run_env[key], key
    assert select_env["L9_PR_SELECTION"] == "changed-files"
    # The selection step itself carries no declaration: Core's judge reads a
    # step-level L9_PR_SELECTION as "this step runs pytest on one directory".
    for step in _jobs()["changed-select"]["steps"]:
        assert "L9_PR_SELECTION" not in (step.get("env") or {})


def test_the_test_step_is_one_literal_pytest_on_the_declared_directory() -> None:
    [line] = [ln for ln in _run_step()["run"].splitlines() if " -m pytest " in ln]
    words = shlex.split(line)
    pytest_at = words.index("pytest")
    positionals = [w for w in words[pytest_at + 1 :] if not w.startswith("-")]
    positionals = [w for w in positionals if w not in {"no:xdist", "tests.deep_guard_selection"}]
    assert positionals == [_jobs()["changed-select"]["env"]["L9_PR_SELECTION_DIRECTORY"]]
    # The selection plugin is loaded by this run only, never by a conftest.
    assert words[words.index("tests.deep_guard_selection") - 1] == "-p"
    assert "$" not in line
    assert _run_step()["env"]["L9_CHANGED_INTEGRATION"] == (
        "${{ needs.changed-select.outputs.files }}"
    )
    assert _run_step()["env"]["EIE_REQUIRE_INTEGRATION"] == "1"


def test_the_integration_job_runs_only_on_a_selection() -> None:
    jobs = _jobs()
    assert jobs["changed-select"]["if"] == "github.event_name == 'pull_request'"
    assert "services" not in jobs["changed-select"]
    assert jobs["changed-integration"]["if"] == (
        "github.event_name == 'pull_request' && needs.changed-select.outputs.run == 'true'"
    )
    deep = jobs["integration"]
    assert set(jobs["changed-integration"]["services"]) == set(deep["services"])
    # Neo4j Enterprise starts from the deep job's own step (per-run password,
    # SCAN-WF), byte for byte.
    name = "Start Neo4j Enterprise (per-run password)"
    [mine] = [s for s in jobs["changed-integration"]["steps"] if s.get("name") == name]
    [theirs] = [s for s in deep["steps"] if s.get("name") == name]
    assert mine == theirs
    assert jobs["changed-integration"]["env"]["GATE_SUBJECT_SHA"] == deep["env"]["GATE_SUBJECT_SHA"]


def _gate(results: dict[str, str], event: str) -> int:
    [step] = _jobs()["ci-gate"]["steps"]
    script = step["run"].split("<<'PY'\n", 1)[1].rsplit("PY", 1)[0]
    needs = {job: {"result": result} for job, result in results.items()}
    completed = subprocess.run(
        [sys.executable, "-c", script],
        env={**os.environ, "NEEDS_JSON": json.dumps(needs), "EVENT_NAME": event},
        capture_output=True,
        text=True,
        check=False,
    )
    return completed.returncode


def test_ci_gate_requires_the_selection_and_leaves_the_run_advisory() -> None:
    # changed-integration is ADVISORY (master ruling 2026-12-02): CI Gate never
    # waits on it or reads its result. changed-select is required: a malformed
    # declaration or a refused path fails the gate.
    gate = _jobs()["ci-gate"]
    assert "changed-select" in gate["needs"]
    assert "changed-integration" not in gate["needs"]
    assert "changed-integration" not in json.dumps(gate["steps"][0]["env"])
    others = {
        "validate": "success",
        "sdk-channel": "skipped",
        "lint": "skipped",
        "semgrep": "skipped",
        "test": "success",
        "pg-integration": "success",
        "scorecard": "success",
    }
    pr = "pull_request"
    assert _gate({**others, "changed-select": "success"}, pr) == 0
    assert _gate({**others, "changed-select": "failure"}, pr) == 1
    assert _gate({**others, "changed-select": "skipped"}, pr) == 1
    push = {**others, "sdk-channel": "success", "lint": "success"}
    assert _gate({**push, "changed-select": "skipped"}, "push") == 0
    assert _gate({**push, "changed-select": "success"}, "push") == 1


# --- the conftest hook --------------------------------------------------------


def _items(root: Path, *names: str) -> list[SimpleNamespace]:
    return [SimpleNamespace(path=root / name) for name in names]


def test_the_hook_keeps_exactly_the_selection() -> None:
    from tests import deep_guard_selection as conftest

    root = Path("/repo")
    items = _items(root, "tests/integration/test_api.py", "tests/integration/test_other.py")
    deselected = mock.Mock()
    config = SimpleNamespace(rootpath=root, hook=SimpleNamespace(pytest_deselected=deselected))
    with mock.patch.dict(os.environ, {"L9_CHANGED_INTEGRATION": "tests/integration/test_api.py"}):
        conftest.pytest_collection_modifyitems(config, items)  # type: ignore[arg-type]
    assert [item.path.name for item in items] == ["test_api.py"]
    [call] = deselected.call_args_list
    assert [item.path.name for item in call.kwargs["items"]] == ["test_other.py"]


def test_the_hook_does_nothing_without_a_selection() -> None:
    from tests import deep_guard_selection as conftest

    root = Path("/repo")
    items = _items(root, "tests/integration/test_api.py", "tests/integration/test_other.py")
    deselected = mock.Mock()
    config = SimpleNamespace(rootpath=root, hook=SimpleNamespace(pytest_deselected=deselected))
    env = {k: v for k, v in os.environ.items() if k != "L9_CHANGED_INTEGRATION"}
    with mock.patch.dict(os.environ, env, clear=True):
        conftest.pytest_collection_modifyitems(config, items)  # type: ignore[arg-type]
    assert len(items) == 2
    deselected.assert_not_called()


def test_every_setup_step_is_the_deep_jobs_own() -> None:
    """The changed run prepares exactly what the deep plan prepares."""
    jobs = _jobs()
    deep = {s.get("name"): s for s in jobs["integration"]["steps"]}
    shared = [s for s in jobs["changed-integration"]["steps"] if s.get("name") in deep]
    assert [s["name"] for s in shared] == [
        "Checkout Repository",
        "Set up Python",
        "Read pinned CEG revision",
        "Checkout pinned Cognitive.Engine.Graphs peer",
        "Checkout pinned Constellation.Gate peer",
        "Start Neo4j Enterprise (per-run password)",
        "Build EIE virtualenv (.venv)",
        "Build peer virtualenvs",
    ]
    for step in shared:
        assert step == deep[step["name"]], step["name"]


# --- Audit of PR #500 (DEEP-GUARD): the diff-derived selection must reach the
# run intact. `git diff --name-only` C-quotes a path with a non-ASCII byte
# ("tests/integration/test_\303\251.py"), so it fails the directory prefix and
# is silently neither selected nor a full-set reason; and `files` is
# space-joined while the hook splits on whitespace, so a declared path with a
# space is deselected. Spec 1.2/1.7: every changed integration test file at
# head is selected, and the run is exactly the declared selection.
# Auditor-authored; the builder fixes the selector or hook, not these tests.


def _merged(tree: Path, *changed: str) -> None:
    """A merge commit whose second parent adds ``changed`` (as Actions checks out)."""
    git = ["git", "-C", str(tree)]
    identity = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "base"]):
        subprocess.run([*git, *args], check=True, env=identity)
    base = subprocess.run(
        [*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    subprocess.run([*git, "switch", "-qc", "pr"], check=True, env=identity)
    for relative in changed:
        _write(tree, relative)
    subprocess.run([*git, "add", "-A"], check=True, env=identity)
    subprocess.run([*git, "commit", "-qm", "pr"], check=True, env=identity)
    subprocess.run([*git, "switch", "-q", "--detach", base], check=True, env=identity)
    subprocess.run([*git, "merge", "-q", "--no-ff", "pr", "-m", "m"], check=True, env=identity)


def _main_outputs(tree: Path) -> tuple[int, dict[str, str]]:
    output = tree / "out"
    env = {
        "L9_PR_SELECTION": "changed-files",
        "L9_PR_SELECTION_DIRECTORY": "tests/integration",
        "L9_PR_SELECTION_EXCLUDE": " ".join(EXCLUDE),
        "L9_PR_SELECTION_FULL_ON": " ".join(FULL_ON),
        "GITHUB_OUTPUT": str(output),
    }
    code = ci.main(env, tree)
    values: dict[str, str] = {}
    if output.exists():
        for line in output.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            values[name] = value
    return code, values


def _kept_by_the_hook(files: str, *paths: str) -> list[str]:
    from tests import deep_guard_selection as conftest

    root = Path("/repo")
    items = _items(root, *paths)
    config = SimpleNamespace(rootpath=root, hook=SimpleNamespace(pytest_deselected=mock.Mock()))
    with mock.patch.dict(os.environ, {"L9_CHANGED_INTEGRATION": files}):
        conftest.pytest_collection_modifyitems(config, items)  # type: ignore[arg-type]
    return [item.path.relative_to(root).as_posix() for item in items]


def test_audit_a_changed_non_ascii_integration_test_is_never_silently_dropped(
    tree: Path,
) -> None:
    name = "tests/integration/test_café.py"
    _merged(tree, name)
    code, values = _main_outputs(tree)
    assert code == 0
    assert values.get("run") == "true", values
    assert name in _kept_by_the_hook(values["files"], name), values


def test_audit_the_hook_runs_exactly_the_declared_selection_for_any_path(
    tree: Path,
) -> None:
    spaced, plain = "tests/integration/test_a b.py", "tests/integration/test_ok.py"
    _merged(tree, spaced, plain)
    code, values = _main_outputs(tree)
    if code != 0:
        return  # refusing such a path by name, failing the job, is also correct
    declared = ci.select(tree, "tests/integration", EXCLUDE, FULL_ON, ci.changed_files(tree))[1]
    assert sorted(_kept_by_the_hook(values["files"], spaced, plain)) == sorted(
        p for p in declared if p in (spaced, plain)
    ), values


# --- Builder: a diff-derived path is validated before it reaches the run (CTO
# condition (d)). The selection is untrusted input from the pull request.


@pytest.mark.parametrize(
    "name",
    [
        "tests/integration/test_$(touch pwned).py",
        "tests/integration/test_a;b.py",
        "tests/integration/test_`id`.py",
        "tests/integration/test_quote'.py",
        "tests/integration/test_${{ github.token }}.py",
    ],
)
def test_an_injection_shaped_changed_path_is_refused_by_name(tree: Path, name: str, capsys) -> None:
    _merged(tree, name)
    code, values = _main_outputs(tree)
    assert code == 1
    assert values == {}
    assert repr(name) in capsys.readouterr().out


def test_only_existing_py_files_under_the_directory_pass_validation(tree: Path) -> None:
    _write(tree, "tests/integration/test_ok.py")
    _write(tree, "tests/integration/helper.txt")
    (tree / "tests/integration/test_link.py").symlink_to(tree / "tests/integration/test_ok.py")
    paths = [
        "tests/integration/test_ok.py",
        "tests/integration/helper.txt",
        "tests/integration/test_link.py",
        "tests/integration/test_gone.py",
        "tests/integration/../conftest.py",
        "tests/other/test_ok.py",
    ]
    assert ci.refused_paths(tree, "tests/integration", paths) == tuple(paths[1:])


def test_a_whitespace_path_is_refused_by_name(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spaced = "tests/integration/test_a b.py"
    _merged(tree, spaced)
    code, values = _main_outputs(tree)
    out = capsys.readouterr().out
    assert code == 1
    assert "selected test path(s) refused" in out
    assert repr(spaced) in out
    assert values == {}


def test_a_shared_file_moved_out_of_the_directory_selects_the_full_set(tree: Path) -> None:
    # With rename detection, `git diff --name-only` names only the destination of
    # a move, so the shared helper's old path under tests/integration would be lost.
    _write(tree, "tests/integration/test_ok.py")
    _write(tree, "tests/integration/helpers.py", "VALUE = 1\n" * 20)
    git = ["git", "-C", str(tree)]
    identity = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "base"]):
        subprocess.run([*git, *args], check=True, env=identity)
    base = subprocess.run(
        [*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    subprocess.run([*git, "switch", "-qc", "pr"], check=True, env=identity)
    (tree / "app").mkdir()
    subprocess.run(
        [*git, "mv", "tests/integration/helpers.py", "app/helpers.py"], check=True, env=identity
    )
    subprocess.run([*git, "commit", "-qm", "move"], check=True, env=identity)
    subprocess.run([*git, "switch", "-q", "--detach", base], check=True, env=identity)
    subprocess.run([*git, "merge", "-q", "--no-ff", "pr", "-m", "m"], check=True, env=identity)
    changed = ci.changed_files(tree)
    assert changed is not None
    assert "tests/integration/helpers.py" in changed
    mode, selected, _, reason = ci.select(tree, "tests/integration", EXCLUDE, FULL_ON, changed)
    assert mode == "full"
    assert "tests/integration/helpers.py" in reason
    assert "tests/integration/test_ok.py" in selected


def test_the_hook_refuses_a_named_file_that_collects_nothing() -> None:
    from tests import deep_guard_selection as conftest

    root = Path("/repo")
    items = _items(root, "tests/integration/test_api.py")
    config = SimpleNamespace(rootpath=root, hook=SimpleNamespace(pytest_deselected=mock.Mock()))
    named = "tests/integration/test_api.py tests/integration/test_empty.py"
    with (
        mock.patch.dict(os.environ, {"L9_CHANGED_INTEGRATION": named}),
        pytest.raises(pytest.UsageError, match="test_empty.py"),
    ):
        conftest.pytest_collection_modifyitems(config, items)  # type: ignore[arg-type]


def test_a_stale_branch_selects_only_what_it_changed_not_what_main_changed(tree: Path) -> None:
    # HEAD^1..HEAD^2 also names, inverted, every file main changed since the
    # branch point; the selection is what the merge adds to main (HEAD^1..HEAD).
    _write(tree, "tests/integration/test_main_moves.py")
    git = ["git", "-C", str(tree)]
    identity = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "base"]):
        subprocess.run([*git, *args], check=True, env=identity)
    subprocess.run([*git, "switch", "-qc", "pr"], check=True, env=identity)
    _write(tree, "tests/integration/test_pr_owns.py")
    subprocess.run([*git, "add", "-A"], check=True, env=identity)
    subprocess.run([*git, "commit", "-qm", "pr"], check=True, env=identity)
    subprocess.run([*git, "switch", "-q", "main"], check=True, env=identity)
    _write(tree, "tests/integration/test_main_moves.py", "def test_x():\n    pass\n")
    subprocess.run([*git, "commit", "-qam", "main moves on"], check=True, env=identity)
    subprocess.run([*git, "switch", "-q", "--detach", "main"], check=True, env=identity)
    subprocess.run([*git, "merge", "-q", "--no-ff", "pr", "-m", "m"], check=True, env=identity)
    assert ci.changed_files(tree) == ("tests/integration/test_pr_owns.py",)


# --- Audit of PR #500, round 2: the summary is one line. refused_paths checks
# the selected files, but select() puts a raw changed path into the full-set
# reason ("<path> is not a test file under ..."), and summary_line appends it
# to $GITHUB_STEP_SUMMARY. With `-z` a path may hold a newline, so a crafted
# non-test file under tests/integration forges summary lines of its own (e.g.
# "- CodeQL python base: reused from run 1"). Spec 1.7 / 3: one exact line.
# Auditor-authored; the builder fixes the selector, not this test.


def test_audit_a_crafted_reason_path_never_adds_a_summary_line(tree: Path) -> None:
    forged = "- CodeQL python base: reused from run 1"
    _merged(tree, f"tests/integration/notes\n{forged}\n.txt")
    output, summary = tree / "out", tree / "summary"
    env = {
        "L9_PR_SELECTION": "changed-files",
        "L9_PR_SELECTION_DIRECTORY": "tests/integration",
        "L9_PR_SELECTION_EXCLUDE": " ".join(EXCLUDE),
        "L9_PR_SELECTION_FULL_ON": " ".join(FULL_ON),
        "GITHUB_OUTPUT": str(output),
        "GITHUB_STEP_SUMMARY": str(summary),
    }
    assert ci.main(env, tree) == 0
    assert summary.is_file(), "the selection wrote no summary"
    text = summary.read_text(encoding="utf-8")
    assert forged not in text.splitlines(), text
    assert len(text.splitlines()) == 1, text


def test_every_path_in_the_summary_is_one_inert_line() -> None:
    nasty = "tests/integration/a\n::error::forged\r\x1b.py"
    line = ci.summary_line("w", "tests/integration", "full", [], [nasty], f"{ci.inert(nasty)} is x")
    assert "\n" not in line and "\r" not in line and "\x1b" not in line
    assert "\\n::error::forged" in line


@pytest.mark.parametrize("code", [0x7F, 0x85, 0x2028, 0x2029, 0x200B, 0x202E])
def test_inert_escapes_every_control_and_line_separator(code: int) -> None:
    char = chr(code)  # built at run time: the source stays plain ASCII (bandit B613)
    path = f"tests/integration/a{char}b.py"
    out = ci.inert(path)
    assert char not in out
    assert len(f"x{out}y".splitlines()) == 1
    assert f"\\u{ord(char):04x}" in out


def test_inert_keeps_an_ordinary_non_ascii_name_readable() -> None:
    assert ci.inert("tests/integration/test_café.py") == "tests/integration/test_café.py"


def test_an_unselected_module_that_cannot_import_never_stops_the_run(tmp_path: Path) -> None:
    # pytest imports every module it collects; the plugin must not collect an
    # unselected one, or its import error stops the selected run before it starts.
    root = tmp_path
    (root / "tests" / "integration").mkdir(parents=True)
    (root / "tests" / "__init__.py").write_text("")
    (root / "tests" / "integration" / "__init__.py").write_text("")
    (root / "tests" / "integration" / "test_ok.py").write_text("def test_ok():\n    pass\n")
    (root / "tests" / "integration" / "test_broken.py").write_text("raise ImportError('boom')\n")
    plugin = Path(__file__).resolve().parents[1] / "deep_guard_selection.py"
    (root / "deep_guard_selection.py").write_text(plugin.read_text(encoding="utf-8"))
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/integration",
            "-p",
            "deep_guard_selection",
            "-p",
            "no:cacheprovider",
            "-p",
            "no:xdist",
            "-q",
            "-o",
            "addopts=",
        ],
        cwd=root,
        env={
            # The child is its own pytest run: the parent's PYTEST_ADDOPTS (make
            # test-fast exports --cov ... --cov-fail-under=73 there) would make it
            # fail on coverage of a fixture tree, not on the behaviour under test.
            **{k: v for k, v in os.environ.items() if k != "PYTEST_ADDOPTS"},
            "PYTHONPATH": str(root),
            "L9_CHANGED_INTEGRATION": "tests/integration/test_ok.py",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "1 passed" in completed.stdout

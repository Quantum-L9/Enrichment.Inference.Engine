"""EIE declares no Core-owned tool version, so a Core bump needs no edit here.

Quantum-L9/l9-ci-core owns the versions of the shared tools
(.github/actions/install-consumer-ci/toolchain-lock.json); version drift from
Core is prohibited org-wide. EIE therefore names none of them: they are absent
from pyproject.toml, excluded from uv.lock ([tool.uv] exclude-dependencies,
which also stops pytest plugins and pip-audit pulling them in transitively),
run by local system pre-commit hooks, and installed by
tools/deps/install_locked.sh from Core's installer pins, at the commit ci.yml
pins install-consumer-ci to. Moving the workflows' pins is the whole bump.

They also keep the Dependabot rules that stop drift recurring: the file is the
org render, Core-owned tools are ignored, semver-major bumps are never
proposed, minor/patch bumps arrive grouped, and every github/codeql-action
step runs one version.
"""

from __future__ import annotations

import http.server
import io
import os
import re
import subprocess
import sys
import tarfile
import threading
import tomllib
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[2]
INSTALLER = ROOT / "tools" / "deps" / "install_locked.sh"

pytestmark = pytest.mark.unit

# Core-owned tools a Python consumer could take from PyPI (l9-ci-core
# core-owned-tools.json; biome is npm, python is the interpreter).
CORE_TOOLS = ("pip", "pre-commit", "ruff", "mypy", "pytest", "semgrep", "bandit", "pip-audit")

_CORE_PRECOMMIT_REPOS = (
    "https://github.com/astral-sh/ruff-pre-commit",
    "https://github.com/pre-commit/mirrors-mypy",
)

_INSTALLER_PINS = (
    "https://raw.githubusercontent.com/Quantum-L9/l9-ci-core/${CORE_REF}/"
    ".github/actions/install-consumer-ci/requirements-consumer-ci.txt"
)


def _pyproject() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_pyproject_declares_no_core_owned_tool() -> None:
    pyproject = _pyproject()
    sections = {"project.dependencies": pyproject.get("project", {}).get("dependencies", [])}
    sections.update(
        {
            f"dependency-groups.{name}": specs
            for name, specs in pyproject.get("dependency-groups", {}).items()
        }
    )
    declared = sorted(
        f"{section}: {spec}"
        for section, specs in sections.items()
        for spec in specs
        if isinstance(spec, str) and canonicalize_name(Requirement(spec).name) in CORE_TOOLS
    )
    assert not declared, (
        f"Core-owned tools come from Core's installer, not pyproject.toml: {declared}"
    )


def test_uv_lock_excludes_every_core_owned_tool() -> None:
    excluded = {
        canonicalize_name(name)
        for name in _pyproject()["tool"]["uv"].get("exclude-dependencies", [])
    }
    assert set(CORE_TOOLS) <= excluded, (
        f"[tool.uv] exclude-dependencies is missing {set(CORE_TOOLS) - excluded}"
    )
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    locked = sorted(
        f"{package['name']}=={package.get('version')}"
        for package in lock.get("package", [])
        if canonicalize_name(package["name"]) in CORE_TOOLS
    )
    assert not locked, f"uv.lock holds a Core-owned tool; re-run `uv lock`: {locked}"


def test_pre_commit_names_no_core_tool_revision() -> None:
    config = yaml.safe_load((ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8"))
    repos = [repo.get("repo") for repo in config.get("repos", [])]
    pinned = sorted(set(repos) & set(_CORE_PRECOMMIT_REPOS))
    assert not pinned, (
        f"ruff/mypy hooks run the installed Core tools (repo: local, language: system): {pinned}"
    )
    entries = {
        hook["id"]: hook
        for repo in config["repos"]
        if repo["repo"] == "local"
        for hook in repo["hooks"]
    }
    for hook_id in ("ruff", "ruff-format", "mypy"):
        assert entries[hook_id]["language"] == "system", hook_id


def test_install_script_takes_core_tools_from_core() -> None:
    script = INSTALLER.read_text(encoding="utf-8")
    assert _INSTALLER_PINS in script
    assert "--only-binary :all:" in script
    # Without --no-config, `uv pip` applies exclude-dependencies and installs nothing.
    assert "uv pip install --no-config" in script
    # The profile CI, the Makefile and the dev image use to run the tools.
    assert re.search(r"^\s*full\) ;;$", script, re.M), "full must install the Core tools"
    # A commit written here is a second pin that a Core bump leaves behind.
    assert not re.search(r"[0-9a-f]{40}", script)


def _core_ref(tmp_path: Path, workflow: str, **env: str) -> subprocess.CompletedProcess[str]:
    """Run the script's own CORE_REF block against a workflow file."""
    script = INSTALLER.read_text(encoding="utf-8")
    block = script[
        script.index('if [[ -n "${L9_CI_CORE_REF:-}" ]]') : script.index("CORE_PINS_URL=")
    ]
    target = tmp_path / ".github" / "workflows" / "ci.yml"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(workflow, encoding="utf-8")
    return subprocess.run(
        ["bash", "-c", f'set -euo pipefail\n{block}\nprintf "%s" "$CORE_REF"'],
        env={"PATH": os.environ["PATH"], "PYTHON": sys.executable, "ROOT": str(tmp_path), **env},
        capture_output=True,
        text=True,
        check=False,
    )


def _uses(ref: str) -> str:
    return f"      - uses: Quantum-L9/l9-ci-core/.github/actions/install-consumer-ci@{ref}  # v2\n"


def test_install_script_follows_the_workflow_pin(tmp_path: Path) -> None:
    """A bump that moves only the workflows' pins moves the installer with them."""
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    pinned = re.findall(r"install-consumer-ci@([0-9a-f]{40})", ci)
    assert pinned
    assert _core_ref(tmp_path, ci).stdout == pinned[0]
    moved = "b" * 40
    assert _core_ref(tmp_path, ci.replace(pinned[0], moved)).stdout == moved
    assert _core_ref(tmp_path, ci, L9_CI_CORE_REF="c" * 40).stdout == "c" * 40


@pytest.mark.parametrize(
    "workflow",
    ["", _uses("v2"), _uses("a" * 40) + _uses("b" * 40), "# " + _uses("a" * 40)],
    ids=["no_pin", "moving_tag", "two_commits", "commented_out"],
)
def test_install_script_refuses_an_unclear_workflow_pin(tmp_path: Path, workflow: str) -> None:
    done = _core_ref(tmp_path, workflow)
    assert done.returncode != 0
    assert done.stdout == ""
    assert "must pin install-consumer-ci to one commit" in done.stderr


PINS = "ruff==0.16.1\npytest==9.1.1\n"
PINS_PATH = ".github/actions/install-consumer-ci/requirements-consumer-ci.txt"
Answer = int | bytes | None


def _archive(path: str = PINS_PATH, content: str = PINS) -> bytes:
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as archive:
        member = tarfile.TarInfo(f"l9-ci-core-{'a' * 40}/{path}")
        member.size = len(content)
        archive.addfile(member, io.BytesIO(content.encode()))
    return packed.getvalue()


@pytest.fixture
def served() -> Iterator[tuple[str, dict[str, list[Answer]]]]:
    """A local server with one queue of answers per source.

    A status is sent as it is, bytes with a 200, and None drops the connection.
    """
    queues: dict[str, list[Answer]] = {"/file": [], "/archive": []}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            answer = queues[self.path].pop(0)
            if answer is None:
                self.connection.close()
                return
            body = answer if isinstance(answer, bytes) else b""
            self.send_response(200 if isinstance(answer, bytes) else answer)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: object) -> None:
            pass

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{server.server_address[1]}", queues
        server.shutdown()


def _download(tmp_path: Path, server: str) -> tuple[subprocess.CompletedProcess[str], Path]:
    """Run the script's own download step; a wait is reported, not waited."""
    script = INSTALLER.read_text(encoding="utf-8")
    start = script.index('"$PYTHON" - "$CORE_PINS_URL" "$pins"')
    source = script[script.index("\n", start) + 1 : script.index("\nPY\n", start)]
    (tmp_path / "sitecustomize.py").write_text(
        "import sys, time\ntime.sleep = lambda s: print('waited', s, file=sys.stderr)\n",
        encoding="utf-8",
    )
    dest = tmp_path / "pins.txt"
    done = subprocess.run(
        [sys.executable, "-", f"{server}/file", str(dest), f"{server}/archive"],
        input=source,
        env={"PATH": os.environ["PATH"], "PYTHONPATH": str(tmp_path), "no_proxy": "*"},
        capture_output=True,
        text=True,
        check=False,
    )
    return done, dest


@pytest.mark.parametrize(
    ("file", "archive", "waits"),
    [
        ([PINS.encode()], [], 0),
        ([503], [_archive()], 0),
        ([429], [_archive()], 0),
        ([None], [_archive()], 0),
        ([503, PINS.encode()], [502], 1),
        ([503, PINS.encode()], [b"not an archive"], 1),
        ([503] * 4, [503, 503, 503, _archive()], 3),
    ],
    ids=["first", "busy", "rate_limited", "dropped", "both_busy", "broken_archive", "last"],
)
def test_the_pins_come_from_whichever_source_answers(
    tmp_path: Path,
    served: tuple[str, dict[str, list[Answer]]],
    file: list[Answer],
    archive: list[Answer],
    waits: int,
) -> None:
    server, queues = served
    queues["/file"], queues["/archive"] = list(file), list(archive)
    done, dest = _download(tmp_path, server)
    assert done.returncode == 0, done.stderr
    assert dest.read_text(encoding="utf-8") == PINS
    assert queues == {"/file": [], "/archive": []}
    assert done.stderr.count("waited") == waits


@pytest.mark.parametrize(
    ("file", "archive"),
    [
        ([503] * 4, [503] * 4),
        ([404], []),
        ([403], []),
        ([503], [404]),
        ([503], [_archive("elsewhere.txt")]),
    ],
    ids=["both_stay_busy", "missing", "forbidden", "no_archive", "not_in_the_archive"],
)
def test_a_download_that_cannot_succeed_stops_the_install(
    tmp_path: Path,
    served: tuple[str, dict[str, list[Answer]]],
    file: list[Answer],
    archive: list[Answer],
) -> None:
    server, queues = served
    queues["/file"], queues["/archive"] = list(file), list(archive)
    done, dest = _download(tmp_path, server)
    assert done.returncode != 0
    assert queues == {"/file": [], "/archive": []}
    assert "install_locked: " in done.stderr
    assert "Traceback" not in done.stderr
    assert not dest.exists()


def test_the_second_source_is_the_same_commit() -> None:
    script = INSTALLER.read_text(encoding="utf-8")
    archive = "https://codeload.github.com/Quantum-L9/l9-ci-core/tar.gz/${CORE_REF}"
    assert f'CORE_ARCHIVE_URL="{archive}"' in script
    assert f'PINS_PATH = "{PINS_PATH}"' in script


def test_every_workflow_pins_install_consumer_ci_to_the_same_commit() -> None:
    refs = {
        ref
        for workflow in (ROOT / ".github" / "workflows").glob("*.y*ml")
        for ref in re.findall(r"install-consumer-ci@(\S+)", workflow.read_text(encoding="utf-8"))
    }
    assert len(refs) == 1, f"the installer reads ci.yml's pin only: {sorted(refs)}"


def test_no_workflow_chooses_a_core_tool_version() -> None:
    # A workflow that pins, upgrades or installs a Core tool by itself is a copy
    # that a Core bump would have to edit (or, unpinned, one that floats).
    pattern = re.compile(
        r"pip\s+install\b[^\n]*?(?:--upgrade\s+pip\b|\bpip==|\b(?:ruff|mypy|pytest|pre-commit)(?:[=<>~ ]|$))",
        re.M,
    )
    found = sorted(
        f"{workflow.name}: {match.group(0).strip()}"
        for workflow in (ROOT / ".github" / "workflows").glob("*.y*ml")
        for match in pattern.finditer(workflow.read_text(encoding="utf-8"))
    )
    assert not found, f"Core tools come from tools/deps/install_locked.sh: {found}"


def test_semgrep_comes_only_from_cores_installer() -> None:
    # Semgrep's version is Core's (toolchain-lock.json); a workflow that pulls a
    # Semgrep image, action or package by itself floats or copies it.
    text = "\n".join(
        w.read_text(encoding="utf-8")
        for w in sorted((ROOT / ".github" / "workflows").glob("*.y*ml"))
    )
    forbidden = re.findall(
        r"(?:returntocorp|semgrep)/semgrep[\w-]*(?:@|:)\S+|pip\s+install\b[^\n]*\bsemgrep\b", text
    )
    assert not forbidden, f"Semgrep must come from Core's install-consumer-ci: {forbidden}"
    if "semgrep" in text:
        # Pinned to the commit Core's v2 tag named (SCAN-WF, actions/unpinned-tag);
        # Core advances consumer pins (CORE-TAG-PIN).
        refs = re.findall(
            r"Quantum-L9/l9-ci-core/\.github/actions/install-consumer-ci@(\S+)([^\n]*)", text
        )
        assert refs, "Semgrep must come from Core's install-consumer-ci"
        for ref, trailer in refs:
            assert re.fullmatch(r"[0-9a-f]{40}", ref), f"install-consumer-ci@{ref} is not a commit"
            assert trailer.strip() == "# v2", f"install-consumer-ci@{ref} lacks its '# v2' comment"


def test_dependabot_ignores_core_owned_tools() -> None:
    config = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    # uv when uv.lock exists (the org render's rule), which is the case here.
    python = next(u for u in config["updates"] if u["package-ecosystem"] == "uv")
    ignored = {
        entry["dependency-name"].lower()
        for entry in python.get("ignore", [])
        if "versions" not in entry
    }
    # pip joined Core's list after this render was seeded; it is excluded from
    # uv.lock, so Dependabot has no pip to propose in the meantime.
    expected = set(CORE_TOOLS) - {"pip"}
    assert expected <= ignored, (
        f"Dependabot must not propose Core-owned tools: missing {expected - ignored}"
    )


def test_dependabot_is_the_org_render() -> None:
    # Quantum-L9/.github renders and restores this file (ADR-0019); a hand edit
    # here is replaced on the next seed, so a policy change belongs there.
    text = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
    assert text.startswith("# Rendered by Quantum-L9/.github ops/render-dependabot.js"), text[:120]


def test_dependabot_opens_only_safe_prs() -> None:
    config = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    for update in config["updates"]:
        ecosystem = update["package-ecosystem"]
        majors = [
            entry
            for entry in update.get("ignore", [])
            if entry.get("dependency-name") == "*"
            and entry.get("update-types") == ["version-update:semver-major"]
        ]
        assert majors, f"{ecosystem}: semver-major bumps must be ignored (safe-only)"
        groups = update.get("groups", {}).values()
        assert any(
            "*" in g.get("patterns", []) and g.get("update-types") == ["minor", "patch"]
            for g in groups
        ), f"{ecosystem}: minor/patch bumps must land as one grouped PR"


def test_dependabot_bumps_every_codeql_action_step_together() -> None:
    # A split bump fails CodeQL ("Loaded a configuration file for version X, but
    # running version Y"). The github-actions minor/patch group matches "*", so
    # init, analyze and upload-sarif always move in one PR; majors are ignored.
    config = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    actions = next(u for u in config["updates"] if u["package-ecosystem"] == "github-actions")
    patterns = [
        p for group in actions.get("groups", {}).values() for p in group.get("patterns", [])
    ]
    assert "*" in patterns or "github/codeql-action*" in patterns, patterns


def test_every_codeql_action_step_runs_one_version() -> None:
    refs = set()
    for workflow in sorted((ROOT / ".github" / "workflows").glob("*.y*ml")):
        refs.update(
            re.findall(
                r"uses:\s*github/codeql-action/[\w-]+@(\S+)", workflow.read_text(encoding="utf-8")
            )
        )
    assert refs, "no github/codeql-action step found; the scan above is broken"
    assert len(refs) == 1, f"github/codeql-action steps must share one ref, found {sorted(refs)}"

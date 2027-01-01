"""Every tracked test file runs in a pull_request job or is a listed service-bound file.

PR-FAST-COVERAGE (modelled on Cursor-Governance G30,
tests/ops/scripts/test_pr_ci_test_coverage.py). Before this lane, 69 test files
ran only in the nightly and the deep run, so a pull request could break them
unseen.

The covered set is derived, never hand-listed:

* Core's required check "Analyze (central Core)" runs on every pull request the
  make-v2 phases this repository declares in ``.l9/repo-workflow.json``, with
  ``test-fast`` in place of ``test``;
* every job of every workflow in ``.github/workflows`` that triggers on
  ``pull_request`` runs its steps' ``run:`` scripts.

From both, ``pytest`` invocations are read for their path arguments, and a
``make`` call is followed into the Makefile graph (``Makefile`` includes
``Repo.mk``), prerequisites and recipes included, with Make variables
expanded. A job or step ``if:`` is evaluated for a pull_request event: an
event comparison is decided, any other term is unknown, and an expression
whose value stays unknown counts as running.

The universe is every tracked ``tests/**/test_*.py`` (pytest.ini
``python_files``). Files under tests/e2e are in it even though
tests/e2e/conftest.py ignores them without EIE_E2E=1: they still have to run
somewhere.

A file in neither set fails. A service-bound entry fails when its file is gone,
when a pull_request job now runs it, or when its owner step is not in its
owner job. The list only shrinks: no entry beyond the frozen set below.

This module runs no test suite and imports no test module; it reads files.
"""

from __future__ import annotations

import ast
import fnmatch
import functools
import json
import re
import shlex
import subprocess
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SERVICE_BOUND = ROOT / "tests" / "ci" / "pr_service_bound_tests.json"
REPO_WORKFLOW = ROOT / ".l9" / "repo-workflow.json"
CORE_REQUIRED_CHECK = "Analyze (central Core)"
PR_EVENTS = frozenset({"pull_request", "pull_request_target"})

#: The service-bound files. The list must equal this set exactly, so changing
#: it is an edit here a reviewer sees. Taken at main 9ff115e3 (2026-12-02); a
#: file only ever leaves: it moves to RETIRED_SERVICE_BOUND, never back.
#: One addition since: test_observed_association_ingest_rail.py, which #543
#: added on 2026-12-06 after the freeze and which, like its sibling
#: test_observed_relationship_producer.py, needs Gate and CEG checkouts. A
#: changed-integration over-count hid it until the stale-path fix.
#: One more addition: test_l9_ops_live_converge.py (2026-12-31, increment 5),
#: env-gated like test_live_ceg_typed_row_contract.py, was registered here
#: then moved to tests/unit: under tests/integration the changed-integration
#: job runs it under EIE_REQUIRE_INTEGRATION=1, where its operator-supplied
#: skip becomes an error. PR-fast runs the tests/unit copy as a clean skip.
FROZEN_SERVICE_BOUND = frozenset(
    {
        "tests/e2e/test_converge_through_gate.py",
        "tests/integration/test_cross_engine_native_release.py",
        "tests/integration/test_l5_guard_seam.py",
        "tests/integration/test_live_ceg_typed_row_contract.py",
        "tests/integration/test_observed_association_ingest_rail.py",
        "tests/integration/test_observed_relationship_producer.py",
        "tests/integration/test_redis_idempotency_tenant_isolation.py",
        "tests/integration/test_two_writer_companion_resync_seam.py",
    }
)
#: Tombstones: files that left the service-bound list. Each must run in a
#: pull_request job (or no longer exist) and may never be listed again.
RETIRED_SERVICE_BOUND: frozenset[str] = frozenset()
#: The one named exception (GATE-LOOP-OWNER, option 2): a file no CI job collects.
#: The list's `exceptions` must equal exactly this; a second exception fails.
NAMED_EXCEPTIONS = {
    "tests/e2e/gate_loop/test_gate_loop.py": {
        "state": "opt-in, no owner yet",
        "removal_trigger": "Core targeted runner adopted in EIE",
    },
}

# pytest options that consume the next argument (so it is not a path).
_VALUE_OPTIONS = frozenset(
    {"-p", "-k", "-m", "-c", "-o", "-n", "-W", "--timeout", "--tb", "--junitxml", "--cov"}
    | {"--cov-report", "--cov-fail-under", "--ignore", "--deselect", "--dist", "--maxfail"}
)
_MAKE_VAR = re.compile(r"\$\(([A-Za-z_][A-Za-z0-9_]*)\)|\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


# --------------------------------------------------------------------------- universe


def tracked_test_files(root: Path = ROOT) -> set[str]:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "tests"], cwd=root, capture_output=True, check=True
    ).stdout.decode()
    return {
        path
        for path in listed.split("\0")
        if path and fnmatch.fnmatch(PurePosixPath(path).name, "test_*.py")
    }


# --------------------------------------------------------------------------- make


@dataclass
class MakeGraph:
    variables: dict[str, str] = field(default_factory=dict)
    rules: dict[str, tuple[list[str], list[str]]] = field(default_factory=dict)

    def expand(self, text: str, depth: int = 0) -> str:
        if depth > 20:
            return text

        def repl(match: re.Match[str]) -> str:
            name = match.group(1) or match.group(2)
            if name in self.variables:
                return self.expand(self.variables[name], depth + 1)
            return match.group(0)

        return _MAKE_VAR.sub(repl, text).replace("$$", "$")


def _logical_lines(text: str) -> Iterator[str]:
    buffer = ""
    for raw in text.splitlines():
        if raw.endswith("\\"):
            buffer += raw[:-1] + " "
            continue
        yield buffer + raw
        buffer = ""
    if buffer:
        yield buffer


_ASSIGN = re.compile(r"^(?:override\s+|export\s+)?([A-Za-z_][A-Za-z0-9_.]*)\s*(:=|\?=|\+=|=)(.*)$")
_RULE = re.compile(r"^([^\t#=:][^=:]*?)\s*::?(?!=)\s*(.*)$")


def load_make_graph(makefile: Path) -> MakeGraph:
    """Variables and rules of *makefile* and the files it includes."""
    graph = MakeGraph()

    def parse(path: Path) -> None:
        current: list[str] = []
        for line in _logical_lines(path.read_text(encoding="utf-8")):
            if line.startswith("\t"):
                for target in current:
                    graph.rules[target][1].append(line[1:])
                continue
            stripped = line.split("#", 1)[0].strip()
            if not stripped:
                continue
            include = re.match(r"^-?include\s+(.+)$", stripped)
            if include:
                current = []
                for name in include.group(1).split():
                    if (makefile.parent / name).is_file():
                        parse(makefile.parent / name)
                continue
            assign = _ASSIGN.match(stripped)
            if assign:
                name, op, value = assign.group(1), assign.group(2), assign.group(3).strip()
                if op == "?=":
                    graph.variables.setdefault(name, value)
                elif op == "+=":
                    graph.variables[name] = f"{graph.variables.get(name, '')} {value}".strip()
                else:
                    graph.variables[name] = value
                current = []
                continue
            rule = _RULE.match(stripped)
            if not rule or _ASSIGN.match(rule.group(2).strip()):
                current = []
                continue
            prereqs, _, inline = rule.group(2).partition(";")
            current = [t for t in rule.group(1).split() if not t.startswith(".")]
            for target in current:
                entry = graph.rules.setdefault(target, ([], []))
                entry[0].extend(p for p in prereqs.split() if not p.startswith("#"))
                if inline.strip():
                    entry[1].append(inline.strip())

    parse(makefile)
    return graph


# --------------------------------------------------------------------------- scripts


@dataclass(frozen=True)
class Run:
    """One pytest invocation.

    ``paths`` are whole-file or directory selections (or globs); ``nodes`` are the
    files of ``file::test`` selections, which run only part of a file and so never
    count as covering it; ``ignores`` are ``--ignore`` paths; ``env`` is the
    ``NAME=value`` environment the command sets for itself (``VAR=x pytest``) or
    inherits from its step's ``env:``; ``plugins`` are the ``-p`` modules it loads.
    """

    paths: tuple[str, ...]
    origin: str
    nodes: tuple[str, ...] = ()
    ignores: tuple[str, ...] = ()
    env: frozenset[str] = frozenset()
    plugins: tuple[str, ...] = ()


def _norm(path: str) -> str:
    parts = [p for p in PurePosixPath(path.split("::", 1)[0]).parts if p not in ("", ".")]
    return "/".join(parts) or "."


def _pytest_run(tokens: list[str], origin: str) -> Run | None:
    for index, token in enumerate(tokens):
        as_module = token == "pytest" and index > 0 and tokens[index - 1] == "-m"
        as_binary = PurePosixPath(token).name == "pytest" and not as_module
        if not (as_module or as_binary):
            continue
        paths: list[str] = []
        nodes: list[str] = []
        ignores: list[str] = []
        args = tokens[index + 1 :]
        skip: str | None = None
        plugins: list[str] = []
        for arg in args:
            if skip is not None:
                if skip == "--ignore":
                    ignores.append(_norm(arg))
                elif skip == "-p":
                    plugins.append(arg)
                skip = None
            elif arg.startswith("--ignore="):
                ignores.append(_norm(arg.split("=", 1)[1]))
            elif arg in _VALUE_OPTIONS:
                skip = arg
            elif arg.startswith("-") or "$" in arg:
                continue
            elif "::" in arg:
                nodes.append(_norm(arg))
            else:
                paths.append(_norm(arg))
        return Run(
            tuple(paths if paths or nodes else ["."]),
            origin,
            tuple(nodes),
            tuple(ignores),
            plugins=tuple(plugins),
        )
    return None


def _make_targets(tokens: list[str]) -> list[str] | None:
    for index, token in enumerate(tokens):
        if PurePosixPath(token).name != "make" and token not in ("$(MAKE)", "${MAKE}"):
            continue
        targets = []
        args = tokens[index + 1 :]
        skip = False
        for arg in args:
            if skip:
                skip = False
            elif arg in ("-C", "-f", "-j", "--directory", "--file"):
                skip = True
            elif not arg.startswith("-") and "=" not in arg:
                targets.append(arg)
        return targets
    return None


class Deriver:
    def __init__(self, root: Path = ROOT) -> None:
        self.root = root
        self.graph = load_make_graph(root / "Makefile")

    def make_runs(self, targets: Iterable[str], origin: str, seen: set[str]) -> list[Run]:
        runs: list[Run] = []
        for target in targets:
            if target in seen or target not in self.graph.rules:
                continue
            seen.add(target)
            prereqs, recipe = self.graph.rules[target]
            runs += self.make_runs(prereqs, origin, seen)
            script = "\n".join(self.graph.expand(line).lstrip("@-+ ") for line in recipe)
            runs += self.script_runs(script, f"{origin} -> make {target}", seen)
        return runs

    def script_runs(
        self,
        script: str,
        origin: str,
        seen: set[str] | None = None,
        env: frozenset[str] = frozenset(),
    ) -> list[Run]:
        """pytest runs of a shell script: make calls and ``bash <repo script>`` are
        followed, a bash array (``cases=( ... )``) expands at ``"${cases[@]}"``, and
        ``export NAME=value`` / ``NAME=value command`` are carried into ``Run.env``."""
        seen = set() if seen is None else seen
        # Name -> value, so a later export or a command prefix replaces an earlier
        # value exactly as the shell does (EIE_E2E=0 after EIE_E2E=1 is 0).
        exported: dict[str, str] = {}
        for item in env:
            name, value = item.split("=", 1)
            exported[name] = value
        runs: list[Run] = []
        heredoc: str | None = None
        arrays: dict[str, list[str]] = {}
        collecting: tuple[str, list[str]] | None = None
        for line in _logical_lines(script):
            text = line.strip()
            if heredoc is not None:
                if text == heredoc:
                    heredoc = None
                continue
            if collecting is not None:
                body, closed, _rest = text.partition(")")
                collecting[1].extend(shlex.split(body, comments=True))
                if closed:
                    arrays[collecting[0]] = collecting[1]
                    collecting = None
                continue
            array = re.match(r"^(\w+)=\((.*)$", text)
            if array:
                body, closed, _rest = array.group(2).partition(")")
                items = shlex.split(body, comments=True)
                if closed:
                    arrays[array.group(1)] = items
                else:
                    collecting = (array.group(1), items)
                continue
            marker = re.search(r"<<-?\s*['\"]?(\w+)['\"]?", text)
            if marker:
                heredoc = marker.group(1)
            if not text or text.startswith("#"):
                continue
            for segment in re.split(r"\s*(?:&&|\|\||;|\|)\s*", text):
                try:
                    raw = shlex.split(segment, comments=True)
                except ValueError:
                    continue
                tokens: list[str] = []
                for token in raw:
                    expanded = re.fullmatch(r"\$\{(\w+)\[@\]\}", token)
                    tokens += arrays.get(expanded.group(1), []) if expanded else [token]
                if tokens[:1] == ["export"]:
                    for item in tokens[1:]:
                        if re.match(r"^\w+=", item):
                            name, value = item.split("=", 1)
                            exported[name] = value
                    continue
                prefix: dict[str, str] = {}
                while tokens and re.match(r"^\w+=", tokens[0]):
                    name, value = tokens[0].split("=", 1)
                    prefix[name] = value
                    tokens = tokens[1:]
                if not tokens:
                    continue
                scope = frozenset(f"{k}={v}" for k, v in {**exported, **prefix}.items())
                targets = _make_targets(tokens)
                if targets is not None:
                    runs += self.make_runs(targets, origin, seen)
                    continue
                if tokens[0] in ("bash", "sh") and len(tokens) > 1:
                    called = self.root / tokens[1]
                    if tokens[1] not in seen and called.is_file():
                        seen.add(tokens[1])
                        text_of = called.read_text(encoding="utf-8")
                        runs += self.script_runs(text_of, f"{origin} -> {tokens[1]}", seen, scope)
                    continue
                found = _pytest_run(tokens, origin)
                if found:
                    runs.append(replace(found, env=scope))
        return runs


# --------------------------------------------------------------------------- workflows


def triggers_on_pull_request(document: dict[Any, Any]) -> bool:
    on = document.get("on", document.get(True))  # YAML 1.1 reads a bare `on` as True
    if isinstance(on, str):
        return on in PR_EVENTS
    return isinstance(on, (list, dict)) and any(event in PR_EVENTS for event in on)


_EVENT_CMP = re.compile(r"github\.event_name\s*(==|!=)\s*'([^']*)'")
_OPERATORS = re.compile(r"(&&|\|\||!(?!=)|\(|\))")
_CALL = re.compile(r"\b[A-Za-z_]\w*\([^()]*\)")


def _evaluate(tokens: list[str]) -> bool | None:
    """Kleene three-valued evaluation of True/False/None atoms with &&, ||, !, ()."""
    position = 0

    def peek() -> str | None:
        return tokens[position] if position < len(tokens) else None

    def take() -> str | None:
        nonlocal position
        position += 1
        return tokens[position - 1] if position <= len(tokens) else None

    def disjunction() -> bool | None:
        value = conjunction()
        while peek() == "||":
            take()
            right = conjunction()
            value = True if True in (value, right) else (None if None in (value, right) else False)
        return value

    def conjunction() -> bool | None:
        value = negation()
        while peek() == "&&":
            take()
            right = negation()
            value = False if False in (value, right) else (None if None in (value, right) else True)
        return value

    def negation() -> bool | None:
        if peek() == "!":
            take()
            value = negation()
            return None if value is None else not value
        token = take()
        if token == "(":
            value = disjunction()
            take()
            return value
        return {"True": True, "False": False}.get(token or "")

    value = disjunction()
    return value if position == len(tokens) else None  # unparsed rest: unknown


def runs_on_pull_request(condition: Any) -> bool:
    """An ``if:`` for a pull_request event; an undecidable condition counts as running."""
    if condition is None or condition is True:
        return True
    if condition is False:
        return False
    text = re.sub(r"^\$\{\{\s*|\s*\}\}$", "", str(condition).strip())
    text = _EVENT_CMP.sub(lambda m: str((m.group(1) == "==") == (m.group(2) in PR_EVENTS)), text)
    # A function call (always(), contains(a, b), ...) is one unknown term, so its
    # parentheses are never read as grouping and evaluation reaches what follows.
    previous = None
    while previous != text:
        previous, text = text, _CALL.sub(" CALL ", text)
    tokens: list[str] = []
    for part in _OPERATORS.split(text):
        part = part.strip()
        if not part:
            continue
        tokens.append(part if part in ("&&", "||", "!", "(", ")", "True", "False") else "?")
    value = _evaluate(tokens)
    return value is not False


def step_env(document: dict[Any, Any], job: dict[Any, Any], step: dict[Any, Any]) -> frozenset[str]:
    """A step's effective ``env:``: workflow, then job, then step (later wins)."""
    merged = {**(document.get("env") or {}), **(job.get("env") or {}), **(step.get("env") or {})}
    return frozenset(f"{key}={value}" for key, value in merged.items())


def _workflow_runs(path: Path, document: dict[Any, Any], deriver: Deriver) -> list[Run]:
    runs: list[Run] = []
    for job_id, job in (document.get("jobs") or {}).items():
        if not isinstance(job, dict) or not runs_on_pull_request(job.get("if")):
            continue
        uses = job.get("uses")
        if isinstance(uses, str) and uses.startswith("./"):
            called = ROOT / uses
            if called.is_file():
                runs += _workflow_runs(called, yaml.safe_load(called.read_text("utf-8")), deriver)
            continue
        for step in job.get("steps") or []:
            if isinstance(step, dict) and "run" in step and runs_on_pull_request(step.get("if")):
                origin = f"{path.name}:{job_id}:{step.get('name', '')}"
                env = step_env(document, job, step)
                runs += deriver.script_runs(str(step["run"]), origin, env=env)
    return runs


def core_phases(root: Path = ROOT) -> list[str]:
    """The make phases Core's required check runs on a pull request (test-fast for test)."""
    document = json.loads((root / ".l9" / "repo-workflow.json").read_text(encoding="utf-8"))
    phases = [str(phase) for phase in document.get("required_phases", [])]
    assert document.get("facade") == "make-v2" and "test-fast" in phases, (
        ".l9/repo-workflow.json must declare the make-v2 facade with a test-fast phase: "
        "it is how Core's required check runs this repository's tests on pull requests"
    )
    return [phase for phase in phases if phase != "test"]


def pull_request_runs(root: Path = ROOT) -> list[Run]:
    deriver = Deriver(root)
    runs = deriver.make_runs(core_phases(root), CORE_REQUIRED_CHECK, set())
    for path in sorted((root / ".github" / "workflows").glob("*.y*ml")):
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(document, dict) and triggers_on_pull_request(document):
            runs += _workflow_runs(path, document, deriver)
    return runs


def _selects(target: str, path: str) -> bool:
    if any(char in target for char in "*?["):
        return fnmatch.fnmatch(path, target)
    return target == "." or path == target or path.startswith(target.rstrip("/") + "/")


def _ignored(run: Run, path: str) -> bool:
    return any(_selects(ignore, path) for ignore in run.ignores)


#: Plugins that narrow a run to a selection decided at run time (ci.yml
#: `changed-integration` collects only the integration files a pull request
#: changes, PR #500). A run that loads one may collect any file it names, but
#: never runs a file whole on every pull request, so it covers none.
SELECTION_PLUGINS = frozenset({"tests.deep_guard_selection"})


def runs_whole_file(run: Run, path: str) -> bool:
    """True when *run* collects every test in *path* (a node selection does not)."""
    if SELECTION_PLUGINS.intersection(run.plugins):
        return False
    return any(_selects(target, path) for target in run.paths) and not _ignored(run, path)


def _selected_by_plugin(run: Run, path: str) -> bool:
    return bool(SELECTION_PLUGINS.intersection(run.plugins)) and any(
        _selects(target, path) for target in run.paths
    )


def runs_any_of(run: Run, path: str) -> bool:
    """True when *run* collects at least one test in *path*."""
    collected = runs_whole_file(run, path) or path in run.nodes or _selected_by_plugin(run, path)
    return collected and not _ignored(run, path)


def covered_by(runs: Iterable[Run], universe: Iterable[str]) -> dict[str, list[str]]:
    """Files each run collects whole: selected whole-file and past its collection gates."""
    covered: dict[str, list[str]] = {}
    for run in runs:
        for path in universe:
            if runs_whole_file(run, path) and passes_gates(run, path):
                covered.setdefault(path, []).append(run.origin)
    return covered


# --------------------------------------------------------------------------- the list


def service_bound() -> dict[str, dict[str, Any]]:
    document = json.loads(SERVICE_BOUND.read_text(encoding="utf-8"))
    assert document["schema"] == "eie.pr-service-bound-tests/v1"
    entries = {entry["file"]: entry for entry in document["entries"]}
    assert len(entries) == len(document["entries"]), "a file is listed twice"
    return entries


def named_exceptions() -> dict[str, dict[str, Any]]:
    document = json.loads(SERVICE_BOUND.read_text(encoding="utf-8"))
    found = {entry["path"]: entry for entry in document.get("exceptions", [])}
    assert len(found) == len(document.get("exceptions", [])), "an exception is listed twice"
    return found


def exception_problems(found: dict[str, dict[str, Any]]) -> list[str]:
    """Differences between the list's exceptions and the one ruled exception."""
    problems = [
        f"{path}: not a ruled named exception"
        for path in sorted(set(found) - set(NAMED_EXCEPTIONS))
    ]
    for path, ruled in NAMED_EXCEPTIONS.items():
        entry = found.get(path)
        if entry is None:
            problems.append(f"{path}: ruled exception missing from {SERVICE_BOUND.name}")
            continue
        for key, value in ruled.items():
            if entry.get(key) != value:
                problems.append(f"{path}: {key} is {entry.get(key)!r}, ruled {value!r}")
        if not str(entry.get("reason", "")).strip():
            problems.append(f"{path}: no reason")
    return problems


def violations(
    universe: set[str],
    covered: Iterable[str],
    entries: dict[str, dict[str, Any]],
    excepted: Iterable[str] | None = None,
) -> list[str]:
    """Uncovered unlisted files, and list entries or exceptions that are gone or now PR-run."""
    covered = set(covered)
    excepted = set(named_exceptions() if excepted is None else excepted)
    found = [
        f"{path}: runs in no pull_request job and is not in {SERVICE_BOUND.name}"
        for path in sorted(universe - covered - set(entries) - excepted)
    ]
    for path in sorted(entries):
        if path not in universe:
            found.append(f"{path}: listed as service-bound but no longer a tracked test file")
        elif path in covered:
            found.append(f"{path}: listed as service-bound but a pull_request job runs it")
    for path in sorted(excepted):
        if path not in universe:
            found.append(f"{path}: named exception but no longer a tracked test file")
        elif path in covered:
            found.append(f"{path}: named exception but a pull_request job runs it")
    return found


# --------------------------------------------------------------------------- tests


@pytest.fixture(scope="module")
def universe() -> set[str]:
    return tracked_test_files()


@pytest.fixture(scope="module")
def covered(universe: set[str]) -> dict[str, list[str]]:
    return covered_by(pull_request_runs(), universe)


def test_every_test_file_runs_on_pull_requests_or_is_service_bound(
    universe: set[str], covered: dict[str, list[str]]
) -> None:
    assert not violations(universe, covered, service_bound())


def named_paths_missing(runs: Iterable[Run], root: Path = ROOT) -> list[str]:
    """Every literal path a run selects that is not in the tree.

    pytest stops with a usage error (exit 4) and runs nothing at all when one
    path it is given does not exist, so a single stale entry fails the whole
    run, the required check included. Globs and ``--ignore`` paths are exempt:
    a glob that matches nothing and a missing ignore change nothing.
    """
    missing = {
        f"{path} (named by {run.origin})"
        for run in runs
        for path in (*run.paths, *run.nodes)
        if path != "." and not any(char in path for char in "*?[") and not (root / path).exists()
    }
    return sorted(missing)


def test_a_selection_plugin_run_covers_no_whole_file() -> None:
    script = "pytest tests/integration -p tests.deep_guard_selection -p no:xdist --timeout=300"
    [run] = Deriver().script_runs(script, "synthetic")
    assert run.plugins == ("tests.deep_guard_selection", "no:xdist")
    path = "tests/integration/test_converge_api.py"
    assert not runs_whole_file(run, path)
    assert runs_any_of(run, path)  # it may still collect the file, when changed
    [plain] = Deriver().script_runs("pytest tests/integration -p no:xdist", "synthetic")
    assert runs_whole_file(plain, path)


def test_the_changed_integration_job_is_a_selection_run() -> None:
    runs = [run for run in pull_request_runs() if ":changed-integration:" in run.origin]
    assert runs
    assert all(SELECTION_PLUGINS.intersection(run.plugins) for run in runs)


def test_each_selection_plugin_still_narrows_collection() -> None:
    for module in sorted(SELECTION_PLUGINS):
        source = (ROOT / (module.replace(".", "/") + ".py")).read_text(encoding="utf-8")
        assert "def pytest_ignore_collect" in source, module


def test_every_path_a_pull_request_run_names_exists() -> None:
    # PR #502 named tests that #532, #528 (n14), R2-RET and #531's follow-up had
    # already deleted with the code they covered; `make test-fast` then exited 4
    # on every pull request ("file or directory not found").
    assert not named_paths_missing(pull_request_runs())


def test_a_missing_named_path_is_reported(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_here.py").write_text("def test_x():\n    pass\n")
    runs = [
        Run(("tests/test_here.py", "tests/test_gone.py", "tests/test_*.py"), "repo-test-fast"),
        Run((".",), "other", nodes=("tests/test_node_gone.py",), ignores=("tests/absent",)),
    ]
    assert named_paths_missing(runs, tmp_path) == [
        "tests/test_gone.py (named by repo-test-fast)",
        "tests/test_node_gone.py (named by other)",
    ]


def test_service_bound_list_only_shrinks(universe: set[str], covered: dict[str, list[str]]) -> None:
    listed = set(service_bound())
    assert listed == FROZEN_SERVICE_BOUND, "change FROZEN_SERVICE_BOUND with the list"
    assert not FROZEN_SERVICE_BOUND & RETIRED_SERVICE_BOUND, "a retired file is never relisted"
    for path in sorted(RETIRED_SERVICE_BOUND):
        assert path not in universe or path in covered, f"{path}: retired but not PR-run"


def owner_runs(owner: dict[str, Any], deriver: Deriver | None = None) -> list[Run]:
    """The pytest runs of an entry's owner steps, derived from their scripts."""
    deriver = deriver or Deriver()
    document = yaml.safe_load((ROOT / owner["workflow"]).read_text(encoding="utf-8"))
    job = document["jobs"][owner["job"]]
    steps = {step.get("name"): step for step in job.get("steps", [])}
    runs: list[Run] = []
    for name in owner["steps"]:
        assert name in steps, f"{owner['workflow']}:{owner['job']} has no step {name!r}"
        step = steps[name]
        runs += deriver.script_runs(
            str(step.get("run", "")),
            f"{owner['job']}:{name}",
            env=step_env(document, job, step),
        )
    return runs


def _env_names(node: ast.AST) -> set[str]:
    """NAME of every ``os.environ.get("NAME", ...)`` call inside *node*."""
    names: set[str] = set()
    for call in ast.walk(node):
        if (
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Attribute)
            and call.func.attr == "get"
            and ast.unparse(call.func.value) == "os.environ"
            and call.args
            and isinstance(call.args[0], ast.Constant)
            and isinstance(call.args[0].value, str)
        ):
            names.add(call.args[0].value)
    return names


@functools.cache
def collection_gates(path: str, root: Path = ROOT) -> frozenset[str]:
    """Env vars that must equal "1" for pytest to collect *path*.

    A conftest.py on the file's path whose ``collect_ignore``/``collect_ignore_glob``
    is a conditional on ``os.environ.get("NAME")`` (the repository's opt-in form:
    ``[] if os.environ.get("NAME", "").strip() == "1" else [patterns]``) and lists a
    pattern matching the file gates its collection on NAME.
    """
    gates: set[str] = set()
    target = PurePosixPath(path)
    for parent in target.parents:
        conftest = root / parent / "conftest.py"
        if not conftest.is_file():
            continue
        relative = str(target.relative_to(parent))
        module = ast.parse(conftest.read_text(encoding="utf-8"))
        # Module-level names, so a condition like `ENABLED` resolves to the
        # os.environ.get(...) it was assigned from.
        bound = {
            target.id: stmt.value
            for stmt in module.body
            if isinstance(stmt, ast.Assign)
            for target in stmt.targets
            if isinstance(target, ast.Name)
        }
        for node in ast.walk(module):
            if not (isinstance(node, ast.Assign) and isinstance(node.value, ast.IfExp)):
                continue
            targets = {t.id for t in node.targets if isinstance(t, ast.Name)}
            if not targets & {"collect_ignore", "collect_ignore_glob"}:
                continue
            patterns = [
                c.value
                for c in ast.walk(node.value)
                if isinstance(c, ast.Constant) and isinstance(c.value, str) and c.value
            ]
            if any(fnmatch.fnmatch(relative, pattern) for pattern in patterns):
                test = node.value.test
                gates |= _env_names(test)
                for name in ast.walk(test):
                    if isinstance(name, ast.Name) and name.id in bound:
                        gates |= _env_names(bound[name.id])
    return frozenset(gates)


def passes_gates(run: Run, path: str) -> bool:
    """True unless a conftest gate excludes *path* from *run*.

    pytest applies ``collect_ignore``/``collect_ignore_glob`` while collecting a
    directory; a file named on the command line is collected regardless (observed
    in this lane's per-file classification, where gated e2e files ran when named).
    """
    if path in run.paths or path in run.nodes:
        return True
    return all(f"{name}=1" in run.env for name in collection_gates(path))


def collects(run: Run, path: str) -> bool:
    """True when *run* collects at least one test in *path* under its own environment."""
    return runs_any_of(run, path) and passes_gates(run, path)


def test_every_entry_is_run_by_its_owner_steps() -> None:
    deriver = Deriver()
    for path, entry in service_bound().items():
        owner = entry["owner"]
        document = yaml.safe_load((ROOT / owner["workflow"]).read_text(encoding="utf-8"))
        job = document["jobs"][owner["job"]]
        assert not triggers_on_pull_request(document) or not runs_on_pull_request(job.get("if"))
        runs = owner_runs(owner, deriver)
        assert owner["steps"] and any(collects(run, path) for run in runs), (
            f"{path}: no owner step {owner['steps']} collects it "
            f"(gates: {sorted(collection_gates(path)) or 'none'})"
        )
        assert entry["service"].strip() and entry["reason"].strip(), path


def test_the_one_named_exception_is_exactly_the_ruled_one() -> None:
    found = named_exceptions()
    assert exception_problems(found) == []
    for path, entry in found.items():
        assert "EIE_E2E_GATE_LOOP" in entry["reason"], path
        # It is an exception because no owner collects it: its conftest gates it.
        assert collection_gates(path) == {"EIE_E2E_GATE_LOOP"}, path
        assert path not in service_bound(), "an exception is not also service-bound"


def test_a_second_exception_fails() -> None:
    extra = {
        **named_exceptions(),
        "tests/integration/test_l5_guard_seam.py": {
            "path": "tests/integration/test_l5_guard_seam.py",
            "state": "opt-in, no owner yet",
            "reason": "x",
            "removal_trigger": "Core targeted runner adopted in EIE",
        },
    }
    assert exception_problems(extra) == [
        "tests/integration/test_l5_guard_seam.py: not a ruled named exception"
    ]
    changed = {k: {**v, "state": "deferred"} for k, v in named_exceptions().items()}
    assert exception_problems(changed) == [
        "tests/e2e/gate_loop/test_gate_loop.py: state is 'deferred', ruled 'opt-in, no owner yet'"
    ]


def test_an_owner_that_leaves_the_file_uncollected_fails() -> None:
    owner = {
        "workflow": ".github/workflows/ci.yml",
        "job": "integration",
        "steps": ["Run converge e2e"],
    }
    runs = owner_runs(owner)
    # Selected by `pytest tests/e2e`, but its conftest needs EIE_E2E_GATE_LOOP=1.
    assert any(runs_any_of(r, "tests/e2e/gate_loop/test_gate_loop.py") for r in runs)
    assert not any(collects(r, "tests/e2e/gate_loop/test_gate_loop.py") for r in runs)
    assert any(collects(r, "tests/e2e/test_converge_through_gate.py") for r in runs)


def test_a_later_assignment_replaces_an_earlier_one() -> None:
    script = """
    export EIE_E2E=1
    export EIE_E2E=0
    pytest tests/e2e
    EIE_E2E=1 pytest tests/e2e
    """
    first, second = Deriver().script_runs(script, "synthetic", env=frozenset({"EIE_E2E=1"}))
    assert "EIE_E2E=0" in first.env and "EIE_E2E=1" not in first.env
    assert "EIE_E2E=1" in second.env and "EIE_E2E=0" not in second.env
    assert not collects(first, "tests/e2e/test_converge_through_gate.py")
    assert collects(second, "tests/e2e/test_converge_through_gate.py")


def test_workflow_job_and_step_env_reach_the_run(tmp_path: Path) -> None:
    document = {
        "on": ["pull_request"],
        "env": {"EIE_E2E": "0", "EIE_E2E_GATE_LOOP": "1"},
        "jobs": {
            "j": {
                "env": {"EIE_E2E": "1"},
                "steps": [{"name": "s", "env": {"X": "y"}, "run": "pytest tests/e2e"}],
            }
        },
    }
    (run,) = _workflow_runs(tmp_path / "w.yml", document, Deriver())
    assert {"EIE_E2E=1", "EIE_E2E_GATE_LOOP=1", "X=y"} <= run.env
    assert "EIE_E2E=0" not in run.env
    assert "tests/e2e/gate_loop/test_gate_loop.py" in covered_by(
        [run], {"tests/e2e/gate_loop/test_gate_loop.py"}
    )


def test_a_gated_file_is_covered_only_when_its_gate_is_set() -> None:
    gated = "tests/e2e/gate_loop/test_gate_loop.py"
    (bare,) = Deriver().script_runs("pytest tests/e2e", "synthetic")
    (flagged,) = Deriver().script_runs("EIE_E2E=1 EIE_E2E_GATE_LOOP=1 pytest tests/e2e", "s")
    (named,) = Deriver().script_runs(f"pytest {gated}", "synthetic")
    assert covered_by([bare], {gated}) == {}
    assert gated in covered_by([flagged], {gated})
    assert gated in covered_by([named], {gated})  # a named file bypasses collect_ignore


def test_owner_check_follows_ignores_arrays_and_scripts() -> None:
    script = """
    cases=(
      "tests/a/test_x.py::test_one[p]" \\
      "tests/a/test_y.py"
    )
    python -m pytest tests/b --ignore=tests/b/test_skip.py -q
    python -m pytest "${cases[@]}" -q
    """
    runs = Deriver().script_runs(script, "synthetic")
    assert not any(runs_any_of(r, "tests/b/test_skip.py") for r in runs)
    assert any(runs_any_of(r, "tests/b/test_kept.py") for r in runs)
    assert any(runs_any_of(r, "tests/a/test_x.py") for r in runs)
    assert not any(runs_whole_file(r, "tests/a/test_x.py") for r in runs)  # node only
    assert any(runs_whole_file(r, "tests/a/test_y.py") for r in runs)
    e2e = Deriver().script_runs("bash tests/e2e/run_converge_e2e.sh", "synthetic")
    assert any(runs_whole_file(r, "tests/e2e/test_converge_through_gate.py") for r in e2e)


def test_a_node_only_selection_does_not_cover_the_file() -> None:
    (run,) = Deriver().script_runs("pytest tests/x/test_f.py::test_smoke", "synthetic")
    assert covered_by([run], {"tests/x/test_f.py"}) == {}


def test_make_test_fast_is_followed_to_its_literal_paths(covered: dict[str, list[str]]) -> None:
    origins = covered["tests/ci/test_ci_dedup.py"]
    assert any(o.startswith(f"{CORE_REQUIRED_CHECK} -> make repo-test-fast") for o in origins)
    assert "tests/integration/test_converge_api.py" in covered  # a literal PR-fast path
    assert "tests/integration/test_redis_idempotency_tenant_isolation.py" not in covered


def test_postgres_modules_are_covered_by_the_pg_integration_glob(
    covered: dict[str, list[str]], universe: set[str]
) -> None:
    pg = sorted(p for p in universe if fnmatch.fnmatch(p, "tests/integration/*_pg.py"))
    assert pg
    for path in pg:
        assert any(":pg-integration:" in origin for origin in covered[path]), path


def test_a_new_uncovered_file_fails(universe: set[str], covered: dict[str, list[str]]) -> None:
    synthetic = "tests/integration/test_synthetic_uncovered.py"
    found = violations(universe | {synthetic}, covered, service_bound())
    assert found == [f"{synthetic}: runs in no pull_request job and is not in {SERVICE_BOUND.name}"]


def test_a_stale_entry_fails(universe: set[str], covered: dict[str, list[str]]) -> None:
    entries = dict(service_bound())
    entries["tests/integration/test_removed_long_ago.py"] = {}
    entries["tests/unit/test_audit_453_v2_graph_only.py"] = {}
    found = violations(universe, covered, entries)
    gone = "listed as service-bound but no longer a tracked test file"
    run = "listed as service-bound but a pull_request job runs it"
    assert found == [
        f"tests/integration/test_removed_long_ago.py: {gone}",
        f"tests/unit/test_audit_453_v2_graph_only.py: {run}",
    ]


@pytest.mark.parametrize(
    ("condition", "expected"),
    [
        (None, True),
        ("github.event_name != 'pull_request'", False),
        ("${{ github.event_name == 'pull_request' }}", True),
        ("github.event_name != 'pull_request' && always() && needs.a.result == 'success'", False),
        ("github.event_name == 'push' || needs.plan.outputs.run == 'true'", True),
        ("!(github.event_name == 'pull_request')", False),
        ("needs.validate.result == 'success'", True),
        ("always() && github.event_name != 'pull_request'", False),
        ("${{ !cancelled() && github.event_name != 'pull_request' }}", False),
        ("contains(github.ref, 'x') || github.event_name == 'pull_request'", True),
    ],
)
def test_event_conditions(condition: object, expected: bool) -> None:
    assert runs_on_pull_request(condition) is expected


def test_deep_integration_job_does_not_count_as_a_pull_request_run(
    covered: dict[str, list[str]],
) -> None:
    for origins in covered.values():
        assert not any(origin.startswith("ci.yml:integration:") for origin in origins)

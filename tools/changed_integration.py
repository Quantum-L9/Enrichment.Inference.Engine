#!/usr/bin/env python3
"""The integration test files a pull request changes (DEEP-GUARD).

Spec: Quantum-L9/l9-ci-core docs/campaigns/ci-core-analyze-01/lanes/DEEP-GUARD.md;
this repository's record: docs/ci/CI-DEDUP-EIE.md "Changed integration tests".

`ci.yml` job `changed-select` runs this on a pull request. It reads the same
three values the `changed-integration` test step declares to Core's expense
judge, and applies the same rule (Core `tools/pr_expense_guard.py`
`changed_selection`):

* ``L9_PR_SELECTION`` must be ``changed-files``;
* ``L9_PR_SELECTION_DIRECTORY`` names the one directory pytest runs on;
* ``L9_PR_SELECTION_EXCLUDE``: globs never selected;
* ``L9_PR_SELECTION_FULL_ON``: globs whose change selects every test file.

The diff is what the pull request's merge commit adds to its base: first
parent to the merge itself (``HEAD^1``..``HEAD``). A changed non-test file
under the directory, or a ``FULL_ON`` match, selects the full set. Otherwise the
changed ``test_*.py`` files that exist at head, minus ``EXCLUDE``. Anything it
cannot establish (an unreadable diff, a malformed value) selects the full set:
it fails closed to more tests, never to none.

Writes ``run``, ``mode`` and ``files`` to ``$GITHUB_OUTPUT`` and one line, the
judge's line, to ``$GITHUB_STEP_SUMMARY``. Always exits 0 unless the
declaration itself is malformed, or a selected path fails ``refused_paths``
(characters, place, ``.py``, a regular file), which fails the job by name.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import unicodedata
from collections.abc import Mapping, Sequence
from pathlib import Path

SELECTION_VALUE = "changed-files"
DEEP_NOT_RUN = "deep suite not run: this is a changed-file selection, not full coverage"


class DeclarationError(ValueError):
    """The declared selection is malformed."""


def glob_match(path: str, pattern: str) -> bool:
    """``*`` within a segment, ``**`` across segments, ``?`` one character."""
    regex = ""
    index = 0
    while index < len(pattern):
        if pattern.startswith("**/", index):
            regex += "(?:.*/)?"
            index += 3
        elif pattern.startswith("**", index):
            regex += ".*"
            index += 2
        elif pattern[index] == "*":
            regex += "[^/]*"
            index += 1
        elif pattern[index] == "?":
            regex += "[^/]"
            index += 1
        else:
            regex += re.escape(pattern[index])
            index += 1
    return re.fullmatch(regex, path) is not None


def globs(value: str, name: str) -> tuple[str, ...]:
    found = tuple(value.split())
    for glob in found:
        if glob.startswith("/") or ".." in glob.split("/") or "$" in glob:
            raise DeclarationError(f"{name} glob {glob!r} is not a literal relative glob")
    return found


def declaration(env: Mapping[str, str]) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
    if env.get("L9_PR_SELECTION", "").strip() != SELECTION_VALUE:
        raise DeclarationError(f"L9_PR_SELECTION must be {SELECTION_VALUE!r}")
    directory = env.get("L9_PR_SELECTION_DIRECTORY", "").strip().rstrip("/")
    if not directory or directory.startswith(("/", "./")) or ".." in directory.split("/"):
        raise DeclarationError("L9_PR_SELECTION_DIRECTORY is not one relative directory")
    return (
        directory,
        globs(env.get("L9_PR_SELECTION_EXCLUDE", ""), "L9_PR_SELECTION_EXCLUDE"),
        globs(env.get("L9_PR_SELECTION_FULL_ON", ""), "L9_PR_SELECTION_FULL_ON"),
    )


def changed_files(root: Path) -> tuple[str, ...] | None:
    """What the merge commit adds to its base (``HEAD^1``..``HEAD``), or None.

    Not ``HEAD^1``..``HEAD^2``: that also names, inverted, every file the base
    changed since the branch point, so a stale branch would select tests it
    never touched.

    ``-z`` gives each path verbatim, NUL-terminated. Without it git C-quotes a
    path holding a non-ASCII byte (``"tests/integration/test_caf\\303\\251.py"``),
    which then fails the directory prefix and is silently dropped.
    ``--no-renames`` lists a move as its old and its new path, so a shared file
    moved out of the directory still selects the full set.
    """
    completed = subprocess.run(  # noqa: S603 - fixed git argv
        ["git", "-C", str(root), "diff", "--no-renames", "--name-only", "-z", "HEAD^1", "HEAD"],  # noqa: S607
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        return None
    try:
        names = completed.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return tuple(name for name in names.split("\0") if name)


PATH_PUNCTUATION = frozenset("_-./")
_UNSAFE = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})


def refused_paths(root: Path, directory: str, paths: Sequence[str]) -> tuple[str, ...]:
    """Selected paths that may not reach the run, each refused by name.

    A selected path comes from the pull request's diff, so it is untrusted. It
    travels to pytest in one space-separated env value (never interpolated
    into a command), and it must be:

    * made of letters, digits and ``_ - . /`` only: no whitespace, quote,
      ``$``, backtick, ``;`` or other shell or YAML syntax;
    * a ``.py`` file under ``directory``, with no ``..`` segment;
    * a regular file at head, not a symlink.
    """
    prefix = directory + "/"
    refused: list[str] = []
    for path in paths:
        allowed = all(ch.isalnum() or ch in PATH_PUNCTUATION for ch in path)
        placed = path.startswith(prefix) and path.endswith(".py") and ".." not in path.split("/")
        target = root / path
        if not (allowed and placed and target.is_file() and not target.is_symlink()):
            refused.append(path)
    return tuple(refused)


def select(
    root: Path,
    directory: str,
    exclude: Sequence[str],
    full_on: Sequence[str],
    changed: Sequence[str] | None,
) -> tuple[str, tuple[str, ...], tuple[str, ...], str]:
    """(mode, selected, deleted, reason): the rule Core's judge applies."""
    prefix = directory + "/"

    def is_test(path: str) -> bool:
        name = path.rsplit("/", 1)[-1]
        return name.startswith("test_") and name.endswith(".py")

    def excluded(path: str) -> bool:
        return any(glob_match(path, glob) for glob in exclude)

    reason = "" if changed is not None else "the pull request's diff is unreadable"
    for path in changed or ():
        if any(glob_match(path, glob) for glob in full_on):
            reason = f"{inert(path)} matches L9_PR_SELECTION_FULL_ON"
            break
        if path.startswith(prefix) and not is_test(path) and not excluded(path):
            reason = f"{inert(path)} is not a test file under {directory}"
            break
    if reason:
        base = root / directory
        everything = (
            sorted(p.relative_to(root).as_posix() for p in base.rglob("test_*.py") if p.is_file())
            if base.is_dir()
            else []
        )
        return "full", tuple(p for p in everything if not excluded(p)), (), reason
    selected: list[str] = []
    deleted: list[str] = []
    for path in sorted(set(changed or ())):
        if not path.startswith(prefix) or not is_test(path) or excluded(path):
            continue
        (selected if (root / path).is_file() else deleted).append(path)
    return "changed", tuple(selected), tuple(deleted), ""


def inert(path: str) -> str:
    """``path`` as one line of inert text for the log and the job summary.

    A changed path comes from the pull request and, read with ``-z``, may hold
    a newline or another control character. Escaped as in a JSON string, it can
    neither start a line of its own (a forged summary line, or a ``::`` workflow
    command in the log) nor end the one it is in.
    """
    escaped = json.dumps(path, ensure_ascii=False)[1:-1]
    # JSON leaves DEL, C1 controls (U+0085 NEL among them), format characters
    # and the Unicode line/paragraph separators (U+2028, U+2029) as they are;
    # escape those too, so nothing in a path can break or hide a line.
    return "".join(
        f"\\u{ord(ch):04x}" if unicodedata.category(ch) in _UNSAFE else ch for ch in escaped
    )


def summary_line(
    where: str,
    directory: str,
    mode: str,
    selected: Sequence[str],
    deleted: Sequence[str],
    reason: str,
) -> str:
    """The line Core's judge prints for the same declaration."""
    files = ", ".join(f"`{inert(path)}`" for path in selected) or "none"
    line = (
        f"- Pull-request test selection (declared, `{where}`): "
        f"{mode} under `{directory}`: {len(selected)} file(s): {files}"
    )
    if reason:
        line += f"; full set because {reason}"
    if deleted:
        line += "; deleted, not run: " + ", ".join(f"`{inert(path)}`" for path in deleted)
    return line + f"; {DEEP_NOT_RUN}"


def main(env: Mapping[str, str] | None = None, root: Path | None = None) -> int:
    env = os.environ if env is None else env
    root = Path.cwd() if root is None else root
    try:
        directory, exclude, full_on = declaration(env)
    except DeclarationError as error:
        print(f"::error title=Changed integration selection::{error}")
        return 1
    mode, selected, deleted, reason = select(root, directory, exclude, full_on, changed_files(root))
    refused = refused_paths(root, directory, selected)
    if refused:
        names = ", ".join(repr(path) for path in refused)
        print(
            f"::error title=Changed integration selection::selected test path(s) refused: {names}"
        )
        return 1
    line = summary_line(
        env.get("L9_PR_SELECTION_WHERE", "ci.yml:changed-integration"),
        directory,
        mode,
        selected,
        deleted,
        reason,
    )
    print(line)
    output = env.get("GITHUB_OUTPUT", "")
    if output:
        with Path(output).open("a", encoding="utf-8") as stream:
            stream.write(f"run={'true' if selected else 'false'}\n")
            stream.write(f"mode={mode}\n")
            stream.write(f"files={' '.join(selected)}\n")
    summary = env.get("GITHUB_STEP_SUMMARY", "")
    if summary:
        with Path(summary).open("a", encoding="utf-8") as stream:
            stream.write(line + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

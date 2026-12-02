"""DEEP-GUARD: the pytest plugin that runs only the declared selection.

Loaded only by ci.yml `changed-integration` (``-p tests.deep_guard_selection``),
never by a conftest, so no other run collects through it. It lives outside
``tests/integration`` on purpose: a change to it is not a change to the
integration tests' shared fixtures, and ``tests/integration/conftest.py``
belongs to another lane. Record: docs/ci/CI-DEDUP-EIE.md "Changed integration
tests (DEEP-GUARD)".
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest


def pytest_ignore_collect(collection_path: Path, config: pytest.Config) -> bool | None:
    """Never import an unselected test module.

    Deselecting after collection is not enough: pytest imports every module it
    collects, so an unselected module that fails to import would stop the
    selected run before it starts. With L9_CHANGED_INTEGRATION set, a
    ``test_*.py`` file outside the selection is not collected at all.
    Directories, conftest files and helpers are collected as usual.
    """
    raw = os.environ.get("L9_CHANGED_INTEGRATION")
    name = collection_path.name
    if raw is None or not (name.startswith("test_") and name.endswith(".py")):
        return None
    try:
        relative = collection_path.relative_to(config.rootpath).as_posix()
    except ValueError:
        return None
    return True if relative not in set(raw.split()) else None


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """DEEP-GUARD: keep only the integration test files a pull request changes.

    ci.yml `changed-integration` runs `pytest tests/integration -p
    tests.deep_guard_selection` (one literal directory, which Core's expense
    judge reads as bounded) with
    L9_CHANGED_INTEGRATION set to the files `changed-select` chose
    (tools/changed_integration.py). Every other item is deselected, so the run
    is exactly the declared selection. Without the variable this hook does
    nothing: pg-integration and the deep plan collect as before. A set but
    empty selection keeps nothing, and pytest then fails on no tests run. A
    named file that collects no test refuses the run, so no selected file can
    go untested while the others pass.
    """
    raw = os.environ.get("L9_CHANGED_INTEGRATION")
    if raw is None:
        return
    wanted = set(raw.split())
    root = config.rootpath
    keep: list[pytest.Item] = []
    dropped: list[pytest.Item] = []
    for item in items:
        relative = item.path.relative_to(root).as_posix()
        (keep if relative in wanted else dropped).append(item)
    missing = wanted - {item.path.relative_to(root).as_posix() for item in keep}
    if missing:
        msg = f"L9_CHANGED_INTEGRATION names file(s) that collected no test: {sorted(missing)}"
        raise pytest.UsageError(msg)
    if dropped:
        config.hook.pytest_deselected(items=dropped)
        items[:] = keep

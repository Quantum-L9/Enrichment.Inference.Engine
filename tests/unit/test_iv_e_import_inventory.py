"""IV-E import inventory: pin the runtime-reachability facts of three app/ modules.

Companion to docs/evidence/iv-e-import-inventory.md, which is evidence for
operator decision OD-10 and changes nothing. The document is the human-readable
inventory; this test pins the runtime facts it rests on.

Facts pinned at this file's landing (re-derived from main 8f0627e9):

* ``app.engines.graph_sync_client`` -- no static or dynamic importer under
  app/, scripts/ or tools/; declared in ``STAGED_ARTIFACTS`` (EIE-006, C-13
  transport-contract surface); not loaded when ``app.main`` is imported.
* ``app.services.workers.schema_promotion_worker`` -- one direct importer, its
  package initializer (app/services/workers/__init__.py), which
  app/services/__init__.py re-exports; therefore LOADED whenever any
  ``app.services`` module is imported, including by ``app.main``. Nothing
  constructs or starts ``SchemaPromotionWorker`` (G08,
  tests/unit/test_schema_evolution_holds.py).
* ``app.services.contract_enforcement`` -- no static or dynamic importer;
  declared in ``UNREACHABLE_BASELINE``; not loaded when ``app.main`` is
  imported.

An importer is data, not a failure: every importer the scan finds is recorded
as ``path:line`` (in the assertion message and as the junit testsuite property
``iv_e_runtime_importers``). The test fails only when the recorded set differs
from the pinned set, and the message names the importer that appeared or
vanished so the inventory can be updated deliberately.

The planted self-checks run the same scanner over synthetic sources and a
synthetic file tree, so a scanner that silently finds nothing fails here
instead of making the pins pass vacuously.
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_SURFACE = ("app", "scripts", "tools")

GRAPH_SYNC_CLIENT = "app.engines.graph_sync_client"
SCHEMA_PROMOTION_WORKER = "app.services.workers.schema_promotion_worker"
CONTRACT_ENFORCEMENT = "app.services.contract_enforcement"
INVENTORIED_MODULES = (GRAPH_SYNC_CLIENT, SCHEMA_PROMOTION_WORKER, CONTRACT_ENFORCEMENT)

#: Direct static importers (``path:line``) under app/, scripts/ and tools/.
EXPECTED_STATIC_IMPORTERS: dict[str, frozenset[str]] = {
    GRAPH_SYNC_CLIENT: frozenset(),
    SCHEMA_PROMOTION_WORKER: frozenset({"app/services/workers/__init__.py:16"}),
    CONTRACT_ENFORCEMENT: frozenset(),
}

#: The re-export that makes the worker module load with every ``app.services``
#: import: app/services/__init__.py imports the worker package's export.
WORKER_PACKAGE_REEXPORT = "app/services/__init__.py:59"

#: Whether ``import app.main`` loads the module (fresh interpreter).
EXPECTED_LOADED_BY_APP_MAIN: dict[str, bool] = {
    GRAPH_SYNC_CLIENT: False,
    SCHEMA_PROMOTION_WORKER: True,
    CONTRACT_ENFORCEMENT: False,
}


def _module_name(relative: Path) -> str:
    parts = list(relative.with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _resolve_relative(module: str | None, level: int, importer: str, is_package: bool) -> str:
    base = importer.split(".")
    drop = level - 1 if is_package else level
    anchor = base[: len(base) - drop] if drop < len(base) else []
    return ".".join([*anchor, module] if module else anchor)


def _static_imports(
    source: str, importer: str = "synthetic", is_package: bool = False
) -> list[tuple[int, str]]:
    """(line, absolute dotted name) for every import anywhere in *source*."""
    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.extend((node.lineno, alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            target = (
                _resolve_relative(node.module, node.level, importer, is_package)
                if node.level
                else (node.module or "")
            )
            found.append((node.lineno, target))
            found.extend(
                (node.lineno, f"{target}.{alias.name}") for alias in node.names if alias.name != "*"
            )
    return found


def _dynamic_imports(source: str) -> list[tuple[int, str]]:
    """(line, string) for every importlib.import_module / __import__ literal argument."""
    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        func = node.func
        dynamic = (isinstance(func, ast.Attribute) and func.attr == "import_module") or (
            isinstance(func, ast.Name) and func.id in {"__import__", "import_module"}
        )
        first = node.args[0]
        if dynamic and isinstance(first, ast.Constant) and isinstance(first.value, str):
            found.append((node.lineno, first.value))
    return found


def _names(target: str, name: str) -> bool:
    return name == target or name.startswith(f"{target}.")


def _scan(
    root: Path,
    surface: tuple[str, ...],
    finder: Callable[..., list[tuple[int, str]]],
    relative_aware: bool,
) -> dict[str, frozenset[str]]:
    """Per inventoried module, every ``path:line`` under *surface* that imports it."""
    records: dict[str, set[str]] = {module: set() for module in INVENTORIED_MODULES}
    for directory in surface:
        for path in sorted((root / directory).rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            relative = path.relative_to(root)
            source = path.read_text(encoding="utf-8")
            hits = (
                finder(source, _module_name(relative), path.name == "__init__.py")
                if relative_aware
                else finder(source)
            )
            for lineno, name in hits:
                for module in INVENTORIED_MODULES:
                    if _names(module, name):
                        records[module].add(f"{relative.as_posix()}:{lineno}")
    return {module: frozenset(found) for module, found in records.items()}


def _static_importers(root: Path = REPO_ROOT) -> dict[str, frozenset[str]]:
    return _scan(root, RUNTIME_SURFACE, _static_imports, relative_aware=True)


def _dynamic_importers(root: Path = REPO_ROOT) -> dict[str, frozenset[str]]:
    return _scan(root, RUNTIME_SURFACE, _dynamic_imports, relative_aware=False)


def _loaded_by_app_main() -> dict[str, bool]:
    """Import app.main in a fresh interpreter and report which modules it loaded."""
    probe = (
        "import json, sys\n"
        "import app.main  # noqa: F401\n"
        f"print(json.dumps({{m: m in sys.modules for m in {list(INVENTORIED_MODULES)!r}}}))\n"
    )
    env = {**os.environ, "TESTING": "true", "PYTHONPATH": str(REPO_ROOT)}
    result = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert result.returncode == 0, f"import app.main failed:\n{result.stderr[-2000:]}"
    loaded: dict[str, bool] = json.loads(result.stdout.strip().splitlines()[-1])
    return loaded


# -- the pinned facts ---------------------------------------------------------


def test_inventoried_modules_exist() -> None:
    for module in INVENTORIED_MODULES:
        path = REPO_ROOT.joinpath(*module.split(".")).with_suffix(".py")
        assert path.is_file(), f"{module} no longer exists at {path}"


def test_reachability_declarations() -> None:
    from tests.compliance.test_module_reachability import STAGED_ARTIFACTS, UNREACHABLE_BASELINE

    assert GRAPH_SYNC_CLIENT in STAGED_ARTIFACTS
    assert GRAPH_SYNC_CLIENT not in UNREACHABLE_BASELINE
    assert CONTRACT_ENFORCEMENT in UNREACHABLE_BASELINE
    assert CONTRACT_ENFORCEMENT not in STAGED_ARTIFACTS
    # The worker module is imported by its package, so it is reachable: in neither list.
    assert SCHEMA_PROMOTION_WORKER not in STAGED_ARTIFACTS
    assert SCHEMA_PROMOTION_WORKER not in UNREACHABLE_BASELINE


def test_static_importers_are_recorded_and_match_pins(record_testsuite_property) -> None:
    actual = _static_importers()
    record_testsuite_property(
        "iv_e_runtime_importers", json.dumps({m: sorted(v) for m, v in actual.items()})
    )
    for module in INVENTORIED_MODULES:
        expected = EXPECTED_STATIC_IMPORTERS[module]
        assert actual[module] == expected, (
            f"Static importers of {module} under {', '.join(RUNTIME_SURFACE)}/ changed.\n"
            f"  recorded now: {sorted(actual[module])}\n"
            f"  pinned:       {sorted(expected)}\n"
            "Update docs/evidence/iv-e-import-inventory.md and the pin together."
        )


def test_worker_package_reexport_loads_the_worker_module() -> None:
    path, line = WORKER_PACKAGE_REEXPORT.rsplit(":", 1)
    hits = _static_imports(
        (REPO_ROOT / path).read_text(encoding="utf-8"), "app.services", is_package=True
    )
    assert (int(line), "app.services.workers.SchemaPromotionWorker") in hits, (
        f"{WORKER_PACKAGE_REEXPORT} no longer re-exports SchemaPromotionWorker"
    )


def test_no_dynamic_importer_is_recorded(record_testsuite_property) -> None:
    actual = _dynamic_importers()
    record_testsuite_property(
        "iv_e_dynamic_importers", json.dumps({m: sorted(v) for m, v in actual.items()})
    )
    for module in INVENTORIED_MODULES:
        assert actual[module] == frozenset(), (
            f"A dynamic importer of {module} appeared: {sorted(actual[module])}. "
            "Record it in docs/evidence/iv-e-import-inventory.md and pin it here."
        )


def test_which_modules_app_main_loads() -> None:
    assert _loaded_by_app_main() == EXPECTED_LOADED_BY_APP_MAIN


# -- planted self-checks: prove the scanner fires ----------------------------


def test_planted_static_imports_are_found() -> None:
    synthetic = (
        "import app.engines.graph_sync_client\n"
        "from app.services import contract_enforcement\n"
        "def lazy():\n"
        "    from app.services.workers.schema_promotion_worker import SchemaPromotionWorker\n"
    )
    names = {name for _, name in _static_imports(synthetic)}
    for module in INVENTORIED_MODULES:
        assert any(_names(module, name) for name in names), f"scanner missed {module}"


def test_planted_relative_import_resolves() -> None:
    hits = _static_imports(
        "from .schema_promotion_worker import SchemaPromotionWorker\n",
        "app.services.workers",
        is_package=True,
    )
    assert (1, SCHEMA_PROMOTION_WORKER) in hits


def test_planted_dynamic_import_is_found() -> None:
    synthetic = (
        "import importlib\n"
        "importlib.import_module('app.services.contract_enforcement')\n"
        "__import__('app.engines.graph_sync_client')\n"
    )
    assert _dynamic_imports(synthetic) == [
        (2, CONTRACT_ENFORCEMENT),
        (3, GRAPH_SYNC_CLIENT),
    ]


def test_planted_tree_records_path_and_line(tmp_path: Path) -> None:
    (tmp_path / "app" / "planted").mkdir(parents=True)
    (tmp_path / "scripts").mkdir()
    (tmp_path / "tools").mkdir()
    (tmp_path / "app" / "planted" / "user.py").write_text(
        '"""planted"""\nfrom app.engines.graph_sync_client import GraphSyncClient\n',
        encoding="utf-8",
    )
    (tmp_path / "tools" / "loader.py").write_text(
        "import importlib\n\nimportlib.import_module('app.services.contract_enforcement')\n",
        encoding="utf-8",
    )
    assert _static_importers(tmp_path)[GRAPH_SYNC_CLIENT] == {"app/planted/user.py:2"}
    assert _dynamic_importers(tmp_path)[CONTRACT_ENFORCEMENT] == {"tools/loader.py:3"}


# -- audit finding (independent auditor, L9-AUDIT-001) ------------------------
# Lane spec acceptance criterion 10, added by CTO ANSWER [A-1]: "No reference to
# the predecessor's tests/compliance/ test path remains under docs/."

PREDECESSOR_TEST_PATH = "tests/compliance/test_iv_e_import_inventory"


def _tracked_docs() -> list[Path]:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "docs"],
        cwd=REPO_ROOT,
        capture_output=True,
        check=True,
    ).stdout.decode("utf-8")
    return [REPO_ROOT / name for name in listed.split("\0") if name]


def test_audit_docs_listing_is_not_empty() -> None:
    # Guard: an empty listing would make the criterion below pass vacuously.
    assert any(path.name == "iv-e-import-inventory.md" for path in _tracked_docs())


def test_audit_no_docs_reference_to_predecessor_test_path() -> None:
    hits: list[str] = []
    for path in _tracked_docs():
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            if PREDECESSOR_TEST_PATH in line:
                hits.append(f"{path.relative_to(REPO_ROOT).as_posix()}:{lineno}")
    assert hits == [], (
        f"Acceptance criterion 10: docs/ still names {PREDECESSOR_TEST_PATH!r} at {hits}"
    )

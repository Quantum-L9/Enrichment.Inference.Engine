"""IV-E import inventory — pin the runtime-reachability facts of three app/ modules.

Companion to docs/evidence/iv-e-import-inventory.md (evidence for OD-10; changes
nothing). The document is the human-readable inventory; this test pins the runtime
facts so a future change that silently adds or removes an importer fails here with a
record of exactly which file imports what, instead of failing opaquely.

The three inventoried modules and their current facts, as of this file's landing:

  * app.engines.graph_sync_client                STAGED_ARTIFACTS (EIE-006; C-13
                                                 surface; the live egress is
                                                 app/engines/packet_router.py);
                                                 no static or dynamic importer.
  * app.services.workers.schema_promotion_worker reachable via its package export
                                                 (app/services/workers/__init__.py);
                                                 never constructed or started (G08,
                                                 tests/unit/test_schema_evolution_holds.py);
                                                 no dynamic importer.
  * app.services.contract_enforcement            UNREACHABLE_BASELINE; no static or
                                                 dynamic importer.

test_scan_detects_import_and_from_import is a planted self-check on a synthetic
source string: it proves the scanner used above finds an importer when one exists,
rather than vacuously returning an empty set.
"""

from __future__ import annotations

import ast
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent.parent
APP_DIR = REPO_ROOT / "app"
SCRIPTS_DIR = REPO_ROOT / "scripts"
TOOLS_DIR = REPO_ROOT / "tools"

INVENTORIED_MODULES = (
    "app.engines.graph_sync_client",
    "app.services.workers.schema_promotion_worker",
    "app.services.contract_enforcement",
)

# Pinned current static-importer facts. schema_promotion_worker is exported by its
# package initializer, so it has exactly one static importer under app/; nothing
# constructs or starts it (G08). graph_sync_client and contract_enforcement have no
# static importer under app/, scripts/ or tools/.
EXPECTED_STATIC_IMPORTERS: dict[str, frozenset[str]] = {
    "app.engines.graph_sync_client": frozenset(),
    "app.services.workers.schema_promotion_worker": frozenset(
        {"app/services/workers/__init__.py"}
    ),
    "app.services.contract_enforcement": frozenset(),
}


def _module_name(path: Path) -> str:
    """Dotted module name for a file under the repo root."""
    rel = path.relative_to(REPO_ROOT).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _resolve_relative(module: str | None, level: int, importer: str, is_package: bool) -> str:
    """Resolve a relative import to an absolute dotted name."""
    base = importer.split(".")
    drop = level - 1 if is_package else level
    anchor = base[: len(base) - drop] if drop <= len(base) else base[:1]
    return ".".join([*anchor, module] if module else anchor)


def _static_imports(source: str, importer: str = "synthetic", is_package: bool = False) -> set[str]:
    """Absolute dotted names a source string imports, wherever the import appears."""
    try:
        tree = ast.parse(source)
    except SyntaxError:  # pragma: no cover - syntax gate covers this
        return set()

    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            target = (
                _resolve_relative(node.module, node.level, importer, is_package)
                if node.level
                else (node.module or "")
            )
            found.add(target)
            for alias in node.names:
                if alias.name != "*":
                    found.add(f"{target}.{alias.name}" if target else alias.name)
    return found


def _dynamic_import_targets(source: str) -> list[tuple[int, str]]:
    """(line, string) for every importlib.import_module / __import__ string argument."""
    try:
        tree = ast.parse(source)
    except SyntaxError:  # pragma: no cover - syntax gate covers this
        return []

    targets: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        is_dynamic = (isinstance(func, ast.Attribute) and func.attr == "import_module") or (
            isinstance(func, ast.Name) and func.id == "__import__"
        )
        if is_dynamic and node.args:
            first = node.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                targets.append((node.lineno, first.value))
    return targets


def _py_files(*dirs: Path) -> list[Path]:
    files: list[Path] = []
    for directory in dirs:
        if directory.is_dir():
            files.extend(p for p in sorted(directory.rglob("*.py")) if "__pycache__" not in p.parts)
    return files


def _static_importers_by_module() -> dict[str, list[str]]:
    """Record, per inventoried module, every file under app/scripts/tools that imports it."""
    records: dict[str, list[str]] = {module: [] for module in INVENTORIED_MODULES}
    for path in _py_files(APP_DIR, SCRIPTS_DIR, TOOLS_DIR):
        imports = _static_imports(
            path.read_text(encoding="utf-8"),
            importer=_module_name(path),
            is_package=path.name == "__init__.py",
        )
        for target in INVENTORIED_MODULES:
            if target in imports:
                records[target].append(str(path.relative_to(REPO_ROOT)))
    return records


def _dynamic_importers() -> list[str]:
    """Record every file under the runtime/operator surface that dynamically imports a target."""
    records: list[str] = []
    for path in _py_files(APP_DIR, SCRIPTS_DIR, TOOLS_DIR):
        for lineno, value in _dynamic_import_targets(path.read_text(encoding="utf-8")):
            for target in INVENTORIED_MODULES:
                if value == target or value.startswith(f"{target}."):
                    records.append(
                        f"{path.relative_to(REPO_ROOT)}:{lineno} dynamically imports {value!r}"
                    )
    return records


def test_inventoried_modules_exist() -> None:
    for module in INVENTORIED_MODULES:
        path = REPO_ROOT.joinpath(*module.split(".")).with_suffix(".py")
        assert path.is_file(), f"{module} no longer exists at {path}"


def test_inventoried_modules_are_declared() -> None:
    from tests.compliance.test_module_reachability import STAGED_ARTIFACTS, UNREACHABLE_BASELINE

    # graph_sync_client is a C-13 transport-contract surface with no caller.
    assert "app.engines.graph_sync_client" in STAGED_ARTIFACTS
    # contract_enforcement has no importer and is a shrink-only unreachable baseline.
    assert "app.services.contract_enforcement" in UNREACHABLE_BASELINE
    # schema_promotion_worker is reachable (exported), so it must be in neither list.
    assert "app.services.workers.schema_promotion_worker" not in STAGED_ARTIFACTS
    assert "app.services.workers.schema_promotion_worker" not in UNREACHABLE_BASELINE


def test_static_runtime_importers_match_pinned_facts() -> None:
    actual = {
        module: frozenset(found) for module, found in _static_importers_by_module().items()
    }
    for module in INVENTORIED_MODULES:
        expected = EXPECTED_STATIC_IMPORTERS[module]
        assert actual[module] == expected, (
            f"Static importers of {module} changed from {sorted(expected)} to "
            f"{sorted(actual[module])}; record the new importer(s) above, then wire or "
            "retire the module."
        )


def test_no_dynamic_runtime_importer() -> None:
    importers = _dynamic_importers()
    assert importers == [], (
        "A dynamic importer of an inventoried module appeared; record it, then wire or "
        "retire:\n  " + "\n  ".join(importers)
    )


def test_scan_detects_import_and_from_import() -> None:
    """Planted self-check: the scanner must see `import x` and `from x import y`."""
    synthetic = (
        "import app.engines.graph_sync_client\n"
        "from app.services import contract_enforcement\n"
        "from app.services.workers.schema_promotion_worker import SchemaPromotionWorker\n"
    )
    found = _static_imports(synthetic, importer="app.synthetic", is_package=False)
    for module in INVENTORIED_MODULES:
        assert module in found, f"scanner missed {module} in the planted source"

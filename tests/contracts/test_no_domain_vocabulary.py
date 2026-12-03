"""N14: the engine holds no domain vocabulary (operator decision D14).

"EIE should have no domain logic in its codebase — that gets loaded from the
domain spec — the inference engine must be generic." Domain rules, thresholds,
vocabularies and scoring live in the cartridge (``domains/<id>/spec.yaml``) and
reach the engine as data.

Two scans, one vocabulary, one allowlist:

* **Python under ``app/``.** Every string the code can build from constants is
  checked. That covers a literal, a ``+`` concatenation of constants (``"HD" +
  "PE"``), implicit concatenation (``"HD" "PE"``), an f-string's constant parts
  (``f"HD{x}PE"`` is checked as ``"HDPE"``), and ``"".join`` of a constant list
  or tuple. Comments and docstrings are not code and may name a cartridge as an
  example.
* **Data files (``*.yaml``, ``*.yml``, ``*.json``) under ``app/``, ``kb/`` and
  ``config/``.** ``KBResolver`` loads ``kb/`` at startup and the engine reads
  ``config/``, so a rule file there is engine logic. Every parsed key and string
  value is checked; a file that does not parse is checked as raw text (fail
  closed).

A file that must still hold such vocabulary is listed in ``ALLOWLIST`` with its
reason and tracking reference. The list may only shrink: an entry whose file no
longer holds any hit fails, so a cleaned file cannot stay exempt.

Grade letters such as ``"A"`` cannot be told from ordinary short strings by
inspection; ``A+``/``B+`` grade labels are checked exactly, plain letters are
not. Published cartridges (``domains/``), test fixtures and docs are domain data,
not engine code, and are out of scope.
"""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
PYTHON_ROOTS = ("app",)
DATA_ROOTS = ("app", "kb", "config")
DATA_SUFFIXES = frozenset({".yaml", ".yml", ".json"})

# Plastics/polymer vocabulary of the only domain the engine was ever written
# against, plus the derived-field names its retired rules produced.
DOMAIN_VOCABULARY = re.compile(
    r"plastic|polymer|recycl|\bresin|\b(?:hdpe|ldpe|lldpe|pet|pvc|pp|ps)\b"
    r"|melt[_ ]?flow|\bmfi\b|contamination|facility_tier|material_grade"
    r"|regrind|\bbales?\b|pellet|\bflake\b|food[_ ]grade|\bsqf\b|\biscc\b",
    re.IGNORECASE,
)
GRADE_LABELS = frozenset({"A+", "B+"})

# path (relative to the repo root) -> reason and tracking reference.
ALLOWLIST: dict[str, str] = {
    "app/engines/polymer_capability.py": (
        "Temporary until N15. Live: shapes PlasticOS processed_polymers into CEG "
        "PROCESSES lines on the converge graph-sync path (handlers.py). N15 adds a "
        "declarative line-shaping grammar to the domain spec, moves this shaping into the "
        "plasticos cartridge through reviewed native publication, and deletes this module. "
        "CTO ANSWER N14-Q1 (2026-12-03)."
    ),
    "app/services/kb_resolver.py": (
        "Temporary until N15. Live loader whose KB index is polymer-shaped "
        "(material_grades, polymertype, recyclingrules) behind the /api/v1/health "
        "kb_polymers/kb_grades fields; N15 adds generic health fields additively and "
        "deprecates the domain-named ones under a versioned contract note. "
        "CTO ANSWER N14-Q2 (2026-12-03)."
    ),
    "app/services/simulation_bridge.py": (
        "Temporary until the N14-Q3 retirement PR (from main after #531, in N15's slot). "
        "Demo/test fixture, not a runtime action (PREVIEW-01): its hard-coded inference "
        "rules are gone, and its seeded plastics entity data leaves with the module. "
        "CTO ANSWER #531 route (2026-12-03)."
    ),
}


def _is_domain(text: str) -> bool:
    return bool(DOMAIN_VOCABULARY.search(text)) or text in GRADE_LABELS


# ── Python: constant string expressions ──────────────────────────────────────


def _docstring_nodes(tree: ast.AST) -> set[int]:
    owners = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    found: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, owners) or not node.body:
            continue
        first = node.body[0]
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            found.add(id(first.value))
    return found


def _fold(node: ast.AST) -> str | None:
    """The string ``node`` evaluates to when built only from constants, else None."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _fold(node.left), _fold(node.right)
        return None if left is None or right is None else left + right
    if isinstance(node, ast.JoinedStr):
        # Constant parts joined; a formatted part contributes its folded value
        # when it has one and nothing otherwise, so "HD{x}PE" reads as "HDPE".
        pieces: list[str] = []
        for part in node.values:
            inner = part.value if isinstance(part, ast.FormattedValue) else part
            pieces.append(_fold(inner) or "")
        return "".join(pieces)
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "join"
        and len(node.args) == 1
        and not node.keywords
        and isinstance(node.args[0], (ast.List, ast.Tuple))
    ):
        separator = _fold(node.func.value)
        parts = [_fold(element) for element in node.args[0].elts]
        if separator is None or any(part is None for part in parts):
            return None
        return separator.join(part for part in parts if part is not None)
    return None


def _python_hits(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    docstrings = _docstring_nodes(tree)
    hits: set[tuple[int, str]] = set()
    for node in ast.walk(tree):
        if id(node) in docstrings:
            continue
        value = _fold(node)
        if value is not None and _is_domain(value):
            hits.add((getattr(node, "lineno", 0), value))
    return sorted(hits)


# ── Data files: parsed keys and string values ────────────────────────────────


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _strings(key)
            yield from _strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings(item)


def _data_hits(path: Path) -> list[tuple[int, str]]:
    text = path.read_text(encoding="utf-8")
    try:
        if path.suffix == ".json":
            documents: list[Any] = [json.loads(text)]
        else:
            documents = list(yaml.safe_load_all(text))
    except (ValueError, yaml.YAMLError):
        # Unparseable: check every line as text rather than skip the file.
        return [(n, line) for n, line in enumerate(text.splitlines(), 1) if _is_domain(line)]
    return sorted({(0, s) for doc in documents for s in _strings(doc) if _is_domain(s)})


# ── Scan ──────────────────────────────────────────────────────────────────────


def _scan(root: Path = REPO_ROOT) -> dict[str, list[tuple[int, str]]]:
    found: dict[str, list[tuple[int, str]]] = {}
    for top in PYTHON_ROOTS:
        for path in sorted((root / top).rglob("*.py")):
            hits = _python_hits(path)
            if hits:
                found[path.relative_to(root).as_posix()] = hits
    for top in DATA_ROOTS:
        base = root / top
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if path.is_file() and path.suffix in DATA_SUFFIXES:
                hits = _data_hits(path)
                if hits:
                    found[path.relative_to(root).as_posix()] = hits
    return found


def test_no_engine_file_holds_domain_vocabulary() -> None:
    offenders = {f: hits for f, hits in _scan().items() if f not in ALLOWLIST}
    assert not offenders, (
        "domain vocabulary in engine code or engine data; move it into the cartridge "
        "(domains/<id>/spec.yaml) or justify an ALLOWLIST entry: "
        + "; ".join(
            f"{f}:{line} {text[:60]!r}" for f, hits in offenders.items() for line, text in hits
        )
    )


def test_allowlist_has_no_stale_entry() -> None:
    found = _scan()
    stale = sorted(f for f in ALLOWLIST if f not in found)
    assert not stale, f"ALLOWLIST entries with no domain vocabulary left (remove them): {stale}"


def test_every_allowlist_entry_names_its_reason_and_reference() -> None:
    for path, reason in ALLOWLIST.items():
        assert (REPO_ROOT / path).is_file(), path
        assert "N14" in reason and "N15" in reason and len(reason) > 40, path


# ── The scanner itself: bypasses closed, controls clean ──────────────────────


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('X = "HDPE"\n', 1),
        ('GRADES = ["A+", "B"]\n', 1),
        # bypass 1: concatenation of constants
        ('X = "HD" + "PE"\n', 1),
        ('X = "mate" + "rial" + "_grade"\n', 1),
        # bypass 2: implicit concatenation
        ('X = ("HD"\n     "PE")\n', 1),
        # bypass 3: f-string with constant parts
        ('def f(x):\n    return f"HD{x}PE"\n', 1),
        ("X = f\"{'HD' + 'PE'}\"\n", 1),
        # str.join of constants
        ('X = "".join(["HD", "PE"])\n', 1),
        # controls: no domain vocabulary, comments, docstrings, dynamic parts
        ('def f():\n    """Example: plastics."""\n    return "generic"\n', 0),
        ("# processed_polymers in a comment\nY = 1\n", 0),
        ('MSG = "cross-tenant data"\n', 0),
        ('def f(name):\n    return f"{name} record" + "ok"\n', 0),
    ],
)
def test_python_scan_folds_constant_strings(tmp_path: Path, source: str, expected: int) -> None:
    module = tmp_path / "m.py"
    module.write_text(source, encoding="utf-8")
    assert len(_python_hits(module)) == expected


@pytest.mark.parametrize(
    ("name", "body", "domain"),
    [
        # bypass 4: data files the engine loads (kb/ rules, config/ rules)
        ("kb/plastics_recycling.yaml", "inference_rules:\n  - name: grade\n", False),
        ("kb/rules.yaml", "inference_rules:\n  - output: material_grade\n", True),
        ("kb/ref.yaml", "material_grade: {A: 1}\n", True),
        ("config/inference_rules.yaml", "rules:\n  r1:\n    output: facility_tier\n", True),
        ("config/sources.json", '{"providers": [{"name": "HDPE feed"}]}', True),
        ("app/data/x.yml", "values: [LDPE]\n", True),
        ("kb/broken.yaml", "key: [unclosed\nhdpe: x\n", True),
        # controls
        ("config/domains/company.yaml", "fields:\n  - name: company_domain\n", False),
        ("kb/ref.json", '{"metadata": {"kbname": "reference"}}', False),
        ("kb/README.md", "plastics: not a data file\n", False),
    ],
)
def test_data_scan_reads_engine_data_files(
    tmp_path: Path, name: str, body: str, domain: bool
) -> None:
    for top in DATA_ROOTS:
        (tmp_path / top).mkdir()
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    assert (name in _scan(tmp_path)) is domain


def test_restoring_the_retired_rule_files_would_fail(tmp_path: Path) -> None:
    """The two files N14 removed are caught by content, whatever they are named."""
    for top in DATA_ROOTS:
        (tmp_path / top).mkdir()
    retired = {
        "kb/plastics_recycling.yaml": (
            "inference_rules:\n  - name: material_grade_from_contamination\n"
            "    requires: [contamination_tolerance, food_grade_certified]\n"
        ),
        "config/inference_rules.yaml": (
            "rules:\n  derive_grade:\n    output: material_grade\n    logic: grade(polymer)\n"
        ),
    }
    for name, body in retired.items():
        (tmp_path / name).write_text(body, encoding="utf-8")
    assert set(retired) <= set(_scan(tmp_path))

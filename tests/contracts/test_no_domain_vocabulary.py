"""N14: the engine under app/ holds no domain vocabulary (operator decision D14).

"EIE should have no domain logic in its codebase — that gets loaded from the
domain spec — the inference engine must be generic." Domain rules, thresholds,
vocabularies and scoring live in the cartridge (``domains/<id>/spec.yaml``) and
reach the engine as data.

The check reads every string constant in every module under ``app/`` (via the
AST, so comments and docstrings, which may name a cartridge as an example, are
not counted) and refuses one that carries domain vocabulary. A module that must
still hold such literals is listed in ``ALLOWLIST`` with the reason and the
tracking reference. The list may only shrink: an entry whose module no longer
holds any literal fails, so a cleaned module cannot stay exempt.

Grade letters such as ``"A"`` cannot be told apart from ordinary short strings
by inspection; ``A+``/``B+`` grade labels are checked exactly, plain letters are
not. Test fixtures, published cartridges (``domains/``) and docs are out of
scope: they are domain data, not engine code.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
APP = REPO_ROOT / "app"

# Plastics/polymer vocabulary of the only domain the engine was ever written
# against, plus the derived-field names its retired rules produced.
DOMAIN_VOCABULARY = re.compile(
    r"plastic|polymer|recycl|\bresin|\b(?:hdpe|ldpe|lldpe|pet|pvc|pp|ps)\b"
    r"|melt[_ ]?flow|\bmfi\b|contamination|facility_tier|material_grade"
    r"|regrind|\bbales?\b|pellet|\bflake\b|food[_ ]grade|\bsqf\b|\biscc\b",
    re.IGNORECASE,
)
GRADE_LABELS = frozenset({"A+", "B+"})

# module path (relative to the repo root) -> reason and tracking reference.
ALLOWLIST: dict[str, str] = {
    "app/engines/polymer_capability.py": (
        "Live: shapes PlasticOS processed_polymers into CEG PROCESSES lines on the "
        "converge graph-sync path (handlers.py). Moving it into the cartridge needs a "
        "declarative field-shaping capability the domain spec does not have. "
        "N14 CTO-QUESTION N14-Q1."
    ),
    "app/services/kb_resolver.py": (
        "Live loader whose KB index is polymer-shaped (material_grades, polymertype, "
        "recyclingrules); renaming it changes the health contract fields kb_polymers / "
        "kb_grades. N14 CTO-QUESTION N14-Q2."
    ),
    "app/services/simulation_bridge.py": (
        "Demo/test fixture, not a runtime action (PREVIEW-01). Its hard-coded inference "
        "rules were removed (N14); its seeded plastics entity data remains pending "
        "retirement or genericization. N14 CTO-QUESTION N14-Q3."
    ),
}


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


def _domain_literals(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    docstrings = _docstring_nodes(tree)
    hits: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        if id(node) in docstrings:
            continue
        if DOMAIN_VOCABULARY.search(node.value) or node.value in GRADE_LABELS:
            hits.append((node.lineno, node.value))
    return sorted(hits)


def _scan() -> dict[str, list[tuple[int, str]]]:
    found: dict[str, list[tuple[int, str]]] = {}
    for path in sorted(APP.rglob("*.py")):
        hits = _domain_literals(path)
        if hits:
            found[path.relative_to(REPO_ROOT).as_posix()] = hits
    return found


def test_no_engine_module_holds_domain_vocabulary() -> None:
    offenders = {mod: hits for mod, hits in _scan().items() if mod not in ALLOWLIST}
    assert not offenders, (
        "domain vocabulary in engine code; move it into the cartridge "
        "(domains/<id>/spec.yaml) or justify an ALLOWLIST entry: "
        + "; ".join(
            f"{mod}:{line} {text[:60]!r}" for mod, hits in offenders.items() for line, text in hits
        )
    )


def test_allowlist_has_no_stale_entry() -> None:
    found = _scan()
    stale = sorted(mod for mod in ALLOWLIST if mod not in found)
    assert not stale, f"ALLOWLIST entries with no domain literal left (remove them): {stale}"


def test_every_allowlist_entry_names_its_reason_and_reference() -> None:
    for mod, reason in ALLOWLIST.items():
        assert (REPO_ROOT / mod).is_file(), mod
        assert "N14" in reason and len(reason) > 40, mod


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('X = "HDPE"\n', 1),
        ('GRADES = ["A+", "B"]\n', 1),
        ('def f():\n    """Example: plastics."""\n    return "generic"\n', 0),
        ("# processed_polymers in a comment\nY = 1\n", 0),
        ('MSG = "cross-tenant data"\n', 0),
    ],
)
def test_scanner_reads_literals_not_comments_or_docstrings(
    tmp_path: Path, source: str, expected: int
) -> None:
    module = tmp_path / "m.py"
    module.write_text(source, encoding="utf-8")
    assert len(_domain_literals(module)) == expected

"""Audit finding for lane EIE-IV-E-INVENTORY-V2 (EIE #574).

Contributed by the independent auditor as an executable correctness criterion
(L9-AUDIT-001). It encodes the lane spec's acceptance criterion 10, added by
CTO ANSWER [A-1]:

    "No reference to the predecessor's ``tests/compliance/`` test path remains
    under ``docs/``."

The predecessor (#573) placed the pinning test at
``tests/compliance/test_iv_e_import_inventory.py``; this lane moved it to
``tests/unit/``. Every tracked file under ``docs/`` must stop naming the old path.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PREDECESSOR_TEST_PATH = "tests/compliance/test_iv_e_import_inventory"


def _tracked_docs() -> list[Path]:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "docs"],
        cwd=REPO_ROOT,
        capture_output=True,
        check=True,
    ).stdout.decode("utf-8")
    return [REPO_ROOT / name for name in listed.split("\0") if name]


def test_docs_list_is_not_empty() -> None:
    # Guard: an empty listing would make the criterion below pass vacuously.
    assert any(path.name == "iv-e-import-inventory.md" for path in _tracked_docs())


def test_no_docs_reference_to_predecessor_test_path() -> None:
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

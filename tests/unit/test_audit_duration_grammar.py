"""The shared ISO-8601 duration grammar: one verdict table for EIE and CEG.

L9_META:
  tier: 2
  domain: typed-evidence
  authority: operator decision 2026-11-29 (duration grammar: match ISO 8601;
    a fraction only on the smallest component given); app/engines/spec_types.py
    (the shared typed-declaration grammar, #321 "typed spec row contract shared
    with CEG"); CEG engine/sync/row_contract.py `_ISO_DURATION`

Grammar: ``P[nY][nM][nW][nD][T[nH][nM][nS]]``. At least one component; a ``T``
is followed by at least one time component; no sign; uppercase designators;
``.`` as the decimal mark; each unit at most once and in order; and a decimal
fraction only on the last component present (ISO 8601 allows a fraction on the
lowest-order component only).

History: EIE-PR-U04 (#426) removed two forms EIE admitted and CEG refused
(``P3DT``, ``-P1D``). EIE then refused every fraction outside seconds; the
operator chose ISO 8601 instead, so ``P1.5D`` and ``PT1.5H`` are durations
and ``P1.5Y2.5M`` is not. CEG adopted the same grammar in #586 (cf550bb,
``iso8601_duration_strict_enabled``) and pins this table verbatim; the last
test here runs CEG's own check against it.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from app.engines.spec_types import value_defects

pytestmark = pytest.mark.unit

DURATION = {"name": "d", "type": "duration"}

#: value -> ISO-8601 verdict (the shared table; CEG pins the same cases).
VERDICTS: dict[str, bool] = {
    # whole components
    "P3D": True,
    "P1W": True,
    "PT1H30M": True,
    "P1Y2M3DT4H5M6S": True,
    "P0D": True,
    "PT36H": True,
    "P1W2D": True,
    # a fraction on the last component present
    "PT0.5S": True,
    "P1DT1H1M1.5S": True,
    "P1.5D": True,
    "PT1.5H": True,
    "P0.5Y": True,
    "P1Y2.5M": True,
    "P1DT1.5H": True,
    # a fraction on a component that is not the last
    "P1.5Y2.5M": False,
    "P1.5Y2M": False,
    "P1.5DT1H": False,
    "PT1.5H30M": False,
    "PT1.5H0.5M": False,
    # malformed
    "P3DT": False,
    "P1Y2MT": False,
    "-P1D": False,
    "-PT1H": False,
    "P": False,
    "PT": False,
    "1D": False,
    "P1H": False,
    "PT1D": False,
    "p3d": False,
    "P1,5D": False,
    "P.5D": False,
    "P1.D": False,
    "P1D1D": False,
    "P1M1Y": False,
}


def _accepted(value: str) -> bool:
    return not value_defects(value, DURATION, "d")


@pytest.mark.parametrize(("value", "valid"), sorted(VERDICTS.items()))
def test_the_duration_grammar_is_iso_8601(value: str, valid: bool) -> None:
    assert _accepted(value) is valid


def test_a_non_string_is_not_a_duration() -> None:
    assert not _accepted(30)  # type: ignore[arg-type]


def _ceg_root() -> Path | None:
    """The supplied Cognitive.Engine.Graphs checkout (CEG_REPO), as the cross-engine tests take it.

    Never a sibling found on disk: its revision is unknown, so a stale checkout
    would fail this suite for drift that does not exist.
    """
    named = os.environ.get("CEG_REPO")
    # Absolute: the subprocess runs inside the checkout, so a relative interpreter path would not resolve.
    root = Path(named).resolve() if named else None
    return root if root is not None and (root / "engine/sync/row_contract.py").is_file() else None


def _ceg_python(root: Path) -> str | None:
    """CEG's own interpreter (CEG_PYTHON, else its .venv): the check imports CEG's settings."""
    named = os.environ.get("CEG_PYTHON")
    venv = root / ".venv/bin/python"
    return named or (str(venv) if venv.is_file() else None)


_CEG_ROOT = _ceg_root()
_CEG_PYTHON = _ceg_python(_CEG_ROOT) if _CEG_ROOT is not None else None


@pytest.mark.skipif(
    _CEG_ROOT is None or _CEG_PYTHON is None,
    reason="no CEG checkout supplied (CEG_REPO, with CEG_PYTHON or its .venv); VERDICTS "
    "above is the contract, which CEG pins verbatim in tests/unit/test_iso8601_duration_grammar.py",
)
def test_ceg_reaches_the_same_verdict_on_every_case() -> None:
    """CEG's own declared-duration check agrees with every verdict in the shared table.

    Calls CEG's ``engine.sync.row_contract._is_iso_duration`` in CEG's interpreter,
    with its default ``iso8601_duration_strict_enabled`` (CEG #586, cf550bb). No
    grammar is re-implemented here, so a drift on either side fails this test.
    """
    assert _CEG_ROOT is not None and _CEG_PYTHON is not None
    script = (
        "import json, sys\n"
        "from engine.sync.row_contract import _is_iso_duration\n"
        "sys.stdout.write(json.dumps({v: _is_iso_duration(v) for v in json.loads(sys.argv[1])}))\n"
    )
    out = subprocess.run(  # fixed argv, no shell: CEG's own interpreter
        [_CEG_PYTHON, "-c", script, json.dumps(sorted(VERDICTS))],
        cwd=_CEG_ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    ceg = json.loads(out.stdout.strip().splitlines()[-1])
    disagree = {v: (ok, ceg[v]) for v, ok in VERDICTS.items() if ceg[v] is not ok}
    assert not disagree, f"(EIE verdict, CEG verdict) per disagreeing case: {disagree}"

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
and ``P1.5Y2.5M`` is not. CEG at 21dc906 still accepts a fraction on any
component; its matching tightening is requested from the CEG lane, and this
table is the case list both repositories pin.
"""

from __future__ import annotations

import re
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


CEG_ROW_CONTRACT = Path(__file__).resolve().parents[3] / (
    "Cognitive.Engine.Graphs/engine/sync/row_contract.py"
)


@pytest.mark.skipif(
    not CEG_ROW_CONTRACT.is_file(),
    reason="no sibling Cognitive.Engine.Graphs checkout; the table above is the contract",
)
def test_ceg_disagrees_only_where_its_tightening_is_pending() -> None:
    """Names the CEG cases still outstanding, so the gap stays visible until CEG lands.

    Once CEG adopts the shared grammar this set is empty and the assertion is
    changed to require agreement on every case.
    """
    src = CEG_ROW_CONTRACT.read_text(encoding="utf-8")
    match = re.search(r"_ISO_DURATION = re\.compile\((.*?)\n\)", src, re.S)
    assert match, "CEG row contract declares _ISO_DURATION"
    pattern = re.compile("".join(re.findall(r'r"([^"]*)"', match.group(1))))
    disagree = {v for v, ok in VERDICTS.items() if (pattern.fullmatch(v) is not None) is not ok}
    pending = {"P1.5Y2.5M", "P1.5Y2M", "P1.5DT1H", "PT1.5H30M", "PT1.5H0.5M"}
    assert disagree <= pending, f"CEG disagrees beyond the pending tightening: {disagree - pending}"

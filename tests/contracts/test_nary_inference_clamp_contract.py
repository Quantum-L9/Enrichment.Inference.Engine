"""N-ary inference clamp contract.

``app/engines/inference/nary_inference_engine.py`` is contract-bound
(``docs/contracts/enforcement/review-policy.yaml``). This companion pins the
unit-interval clamp that replaced ``numpy.clip``: numpy is not declared in
``uv.lock``, finite values stay in ``[0, 1]``, and NaN passes through so
``safe_float`` still decides the result.

L9_META:
  tier: 2
  domain: n-ary-inference
  authority: PR 598 numpy removal
  pr_class: app_code + contract_test
"""

from __future__ import annotations

import ast
import math
from pathlib import Path

from app.engines.inference.nary_inference_engine import _clamp_unit

_ENGINE = (
    Path(__file__).resolve().parents[2]
    / "app"
    / "engines"
    / "inference"
    / "nary_inference_engine.py"
)


def test_clamp_unit_maps_finite_values_into_the_closed_unit_interval() -> None:
    assert _clamp_unit(-0.25) == 0.0
    assert _clamp_unit(0.0) == 0.0
    assert _clamp_unit(0.4) == 0.4
    assert _clamp_unit(1.0) == 1.0
    assert _clamp_unit(1.75) == 1.0


def test_clamp_unit_passes_nan_through_unchanged() -> None:
    assert math.isnan(_clamp_unit(float("nan")))


def test_nary_engine_source_does_not_import_numpy() -> None:
    tree = ast.parse(_ENGINE.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".", 1)[0])
    assert "numpy" not in imported
    assert "np" not in imported

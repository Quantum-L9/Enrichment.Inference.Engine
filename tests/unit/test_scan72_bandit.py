"""SCAN-72 Bandit B101 (#1729): the converge type check holds under ``python -O``.

docs/campaigns/last-mile-11-30-26/lanes/SCAN-72-app-alerts.md. ``_check_type``
narrowed ``requested`` to a mapping with an ``assert``, which ``-O`` strips.
``validate_declaration`` already refuses a non-mapping first, so no request
reaches it today; the guard is now an explicit refusal, so it still holds if
that ever changes, and a non-mapping is refused as an invalid request rather
than an AssertionError.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from app.engines import converge_request_v2 as v2

pytestmark = pytest.mark.unit


def test_a_non_mapping_type_is_refused_even_without_the_validator() -> None:
    with (
        patch.object(v2, "validate_declaration", lambda *_: None),
        pytest.raises(v2.ConvergeRequestRefusedError) as refused,
    ):
        v2._check_type("field", "string", {"type": "string"})
    assert refused.value.code == "invalid_request"


def test_a_non_mapping_type_is_still_refused_by_the_validator() -> None:
    with pytest.raises(v2.ConvergeRequestRefusedError):
        v2._check_type("field", "string", {"type": "string"})

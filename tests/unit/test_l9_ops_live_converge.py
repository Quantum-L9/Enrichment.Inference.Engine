"""Live `l9-ops` converge acceptance (EIE_LIVE_BASE_URL + L9_OPS_LIVE_EVIDENCE_DIR).

Increment 5. The unit suites prove the converge request/response shapes
offline against the vendored pack. This test runs the deterministic
producer's first request against a live EIE when an operator supplies the
environment: it reads `requests.jsonl` from `L9_OPS_LIVE_EVIDENCE_DIR`
(the `--out` directory of `tools/l9_ops_observation_requests.py`), posts it
to `{EIE_LIVE_BASE_URL}/v1/converge` with `EIE_LIVE_API_KEY`, and asserts
the v2 response shape: `field_evidence` states are in the known vocabulary
and every admitted field carries sources. Unknowns stay unknown — present
with state `unknown`, never invented values.

Skipped — never failed — when the environment is absent, matching
`test_live_ceg_typed_row_contract.py`. It lives under tests/unit, not
tests/integration, on purpose: CI's changed-integration job runs every
changed tests/integration file under EIE_REQUIRE_INTEGRATION=1, which turns
this operator-supplied skip into an error. Under tests/unit the PR-fast
selection runs it as a clean skip and an operator runs it live by supplying
the environment above.

L9_META:
  tier: 2
  domain: l9-ops
  authority: L9-DOMAIN-OPERATIONALIZATION-01 increment 5 (live consumption acceptance)
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
BASE_URL = os.environ.get("EIE_LIVE_BASE_URL")
EVIDENCE_DIR = os.environ.get("L9_OPS_LIVE_EVIDENCE_DIR")
API_KEY = os.environ.get("EIE_LIVE_API_KEY")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not BASE_URL or not EVIDENCE_DIR or not API_KEY,
        reason="live converge not supplied (EIE_LIVE_BASE_URL / EIE_LIVE_API_KEY / L9_OPS_LIVE_EVIDENCE_DIR)",
    ),
]

KNOWN_STATES = {"observed", "inferred", "conflicting", "unknown", "external_claim"}


def _first_request() -> dict[str, Any]:
    path = Path(str(EVIDENCE_DIR)) / "requests.jsonl"
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert lines, f"{path}: no requests"
    request = json.loads(lines[0])
    assert request["contract"] == "eie.converge.request/v2"
    assert request["cartridge"] == {"id": "l9-ops", "version": "0.4.0"}
    return request


def test_live_l9_ops_converge_returns_v2_field_evidence() -> None:
    request = _first_request()
    response = httpx.post(
        f"{str(BASE_URL).rstrip('/')}/v1/converge",
        json=request,
        headers={"X-API-Key": str(API_KEY)},
        timeout=60,
    )
    assert response.status_code == 200, response.text[:500]
    body = response.json()
    assert body["contract"] == "eie.converge.response/v2"
    evidence = body["field_evidence"]
    assert evidence, "no field evidence returned"
    for entry in evidence:
        assert entry["state"] in KNOWN_STATES, entry
        if entry["admitted"]:
            assert entry["sources"], f"admitted field {entry.get('field')!r} cites no source"

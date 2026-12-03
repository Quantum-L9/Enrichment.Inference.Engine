"""Auditor findings for lane L3 (governed schema evolution), PR #507.

G03 requires that a rejected or stale approval make *both* ``materialize`` and
``publish`` refuse, with the pointer unchanged. The lane proves the materialize
side. The operator ``publish`` command, however, records whatever
``--approval-batch`` it is given in the immutable receipt without consulting the
``schema_proposals`` audit ledger, so a revision can become effective while its
receipt cites a batch the ledger rejected, or one it has no record of. That
receipt then asserts an approval that does not exist (preserved contract:
approval binds owner, tenant, domain, node and digest).

Reuses the lane's own fixtures (real converge routers, real ledger, temp root).
Reviewer names and references are test fixtures, not approvals.

L9_META:
  tier: 2
  authority: eie-capability-realization-l3-audit
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.integration import test_schema_evolution_flow_pg as flow
from tests.integration.test_schema_evolution_flow_pg import (
    REVIEWER,
    TENANT,
    _approve,
    _call,
    _cli,
    _digest,
    _held_run,
    _pointer,
    _tree,
)

pytestmark = pytest.mark.integration

# The lane's own fixtures: real PostgreSQL ledger, real converge routers, temp root.
db = flow.db
api = flow.api


def _next_version(base: bytes) -> bytes:
    raw = yaml.safe_load(base)
    raw["version"] = "1.0.1"
    return yaml.safe_dump(raw, sort_keys=False, allow_unicode=True).encode()


async def _publish_citing(api: dict[str, Any], batch: str) -> None:
    root: Path = api["root"]
    review = api["tmp"] / f"review-{batch}"
    review.mkdir()
    candidate = _next_version(api["base"])
    (review / "candidate.yaml").write_bytes(candidate)
    await _cli(
        "publish",
        "--root",
        str(root),
        "--tenant",
        TENANT,
        "--spec",
        str(review / "candidate.yaml"),
        "--reviewed-input-sha256",
        _digest(candidate),
        "--reviewed-by",
        REVIEWER,
        "--approval-ref",
        f"test-fixture-only/{batch}",
        "--approval-batch",
        batch,
        "--expected-previous-sha256",
        _digest(api["base"]),
    )


async def test_publish_citing_a_rejected_batch_refuses(db, api) -> None:
    """G03 (publish side): a batch the ledger rejected cannot back a publication."""
    await api["runs"].save(_held_run("run-rejected", digest=_digest(api["base"])))
    refused = await _call(
        api,
        "POST",
        "/v1/converge/run-rejected/approve",
        _approve({"dock_count": False, "refused_field": False}),
    )
    assert refused.status_code == 200, refused.text
    before, pointer = _tree(api["root"]), _pointer(api["root"])
    with pytest.raises(ValueError):
        await _publish_citing(api, "run-rejected")
    assert _pointer(api["root"]) == pointer
    assert _tree(api["root"]) == before


async def test_publish_citing_an_unrecorded_batch_refuses(db, api) -> None:
    """G03 (publish side): a batch with no ledger record cannot back a publication."""
    before, pointer = _tree(api["root"]), _pointer(api["root"])
    with pytest.raises(ValueError):
        await _publish_citing(api, "run-never-decided")
    assert _pointer(api["root"]) == pointer
    assert _tree(api["root"]) == before

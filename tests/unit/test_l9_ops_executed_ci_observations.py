"""The executed-CI producer qualifies frozen run records, refuses the rest.

Increment 5: `tools/l9_ops_executed_ci_observations.py` validates a frozen
run record the way lane E2's extractor does (digest over the whole record,
workflow repository pinned, conclusion `success`, head SHA pinned) and
emits one `l9.executed.ci` observation. Configuration evidence
(`l9.configured.ci`) is refused whole: it is never execution. The `l9-ops`
cartridge declares no CI field yet, so the tool emits observations only;
field adoption is a reviewer decision.
"""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "l9_ops_executed_ci_observations", REPO / "tools" / "l9_ops_executed_ci_observations.py"
)
assert _spec is not None and _spec.loader is not None
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)

pytestmark = pytest.mark.unit

REPOSITORY = "Quantum-L9/Enrichment.Inference.Engine"
HEAD_SHA = "a" * 40
PINNED = {REPOSITORY: HEAD_SHA}


def _record(**overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "run_id": 12345,
        "repository": REPOSITORY,
        "conclusion": "success",
        "head_sha": HEAD_SHA,
    }
    record.update(overrides)
    record.pop("sha256", None)
    record["sha256"] = hashlib.sha256(tool.canonical(record)).hexdigest()
    return record


def test_a_frozen_successful_record_yields_one_executed_ci_observation() -> None:
    record = _record()
    observations = tool.build_observations([record], PINNED)
    assert len(observations) == 1
    (obs,) = observations
    assert obs["field"] == tool.DEFAULT_FIELD
    assert obs["value"] == HEAD_SHA
    assert obs["source_kind"] == "l9.executed.ci"
    assert obs["confidence"] == 1.0
    assert f"run={record['run_id']}" in obs["source_ref"]
    assert f"record_sha256={record['sha256']}" in obs["source_ref"]


def test_a_non_success_conclusion_is_refused() -> None:
    record = _record(conclusion="failure")
    with pytest.raises(tool.EvidenceError, match="not 'success'"):
        tool.build_observations([record], PINNED)


def test_a_digest_mismatch_is_refused() -> None:
    record = _record()
    record["head_sha"] = "b" * 40  # tampered after signing; digest no longer matches
    with pytest.raises(tool.EvidenceError, match="sha256 does not match"):
        tool.build_observations([record], PINNED)


def test_configured_ci_is_refused_as_never_execution() -> None:
    record = _record(source_kind="l9.configured.ci")
    with pytest.raises(tool.EvidenceError, match="configuration, never execution"):
        tool.build_observations([record], PINNED)


def test_an_unpinned_head_sha_is_refused() -> None:
    record = _record(head_sha="b" * 40)
    with pytest.raises(tool.EvidenceError, match="pinned revision"):
        tool.build_observations([record], PINNED)


def test_an_unpinned_repository_is_refused() -> None:
    record = _record(repository="Quantum-L9/Elsewhere")
    with pytest.raises(tool.EvidenceError, match="not pinned"):
        tool.build_observations([record], PINNED)


def test_the_cartridge_declares_no_ci_field_yet() -> None:
    """Honest scope: adoption is a reviewer decision; the tool invents no field."""
    import yaml

    cartridge = yaml.safe_load((REPO / "tests/fixtures/cartridges/l9-ops/spec.yaml").read_text())
    (node,) = [n for n in cartridge["ontology"]["nodes"] if n["label"] == "Repository"]
    fields = {p["name"] for p in node["properties"]}
    assert tool.DEFAULT_FIELD not in fields
    assert not ({"ci_witness_revision", "ci_run_id", "ci_conclusion"} & fields)

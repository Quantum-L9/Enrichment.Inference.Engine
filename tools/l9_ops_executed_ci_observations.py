"""Executed-CI observations for the `l9-ops` cartridge, from frozen run records.

Mission L9-DOMAIN-OPERATIONALIZATION-01, increment 5. The taxonomy
(`docs/campaigns/eie-domain-neutral-dogfood-12-04-26/EVIDENCE-SOURCES.md`)
names two CI evidence kinds:

* `l9.executed.ci`: a completed, successful check run on the frozen head
  SHA, cited by run id, conclusion and the sha256 of the frozen run record.
* `l9.configured.ci`: CI workflow configuration only — never execution, and
  never a substitute for an executed run (C3).

This producer qualifies the executed half. It reads frozen run-record files
(one JSON object per file), validates each against the same contract lane
E2's extractor enforces (`_run_record_extras`): the sha256 names the whole
record bytes, `repository` is the workflow repository, `conclusion` is
`success`, and `head_sha` is the pinned revision of that repository. Each
valid record becomes one converge observation of kind `l9.executed.ci`
stating the successful run's head SHA, citing the run id and the record
digest.

What this does not do
---------------------
* The `l9-ops` cartridge (0.4.0) declares no CI field. This tool therefore
  emits observations only; adopting a cartridge field (e.g. a
  `ci_witness_revision` term) is a named-reviewer decision, not made here.
  The emitted field name is a parameter defaulting to `ci_witness_revision`
  so a future cartridge revision can adopt the observations unchanged.
* A record whose `source_kind` is `l9.configured.ci` (or any kind other
  than `l9.executed.ci`) is refused whole: configuration is not execution.
* Nothing is fetched. The caller supplies frozen bytes; the same bytes in
  give the same observations out.

Usage::

    python tools/l9_ops_executed_ci_observations.py --records <dir> --pinned <file.json>
    python tools/l9_ops_executed_ci_observations.py --records <dir> --pinned <file.json> --out <dir>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

CARTRIDGE_ID = "l9-ops"
CARTRIDGE_VERSION = "0.4.0"
NODE = "Repository"
SOURCE_KIND = "l9.executed.ci"
CONFIGURED_KIND = "l9.configured.ci"
DEFAULT_FIELD = "ci_witness_revision"
_HEX40 = re.compile(r"\A[0-9a-f]{40}\Z")
_SHA64 = re.compile(r"\A[0-9a-f]{64}\Z")


class EvidenceError(ValueError):
    """A run record disagrees with its digest, its pin, or the taxonomy."""


def canonical(value: Any) -> bytes:
    """Canonical JSON (sorted keys, compact, UTF-8), as the lowering tools use."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def record_digest(record: Mapping[str, Any]) -> str:
    """sha256 of the record without its `sha256` field, over canonical JSON."""
    body = {k: v for k, v in record.items() if k != "sha256"}
    return hashlib.sha256(canonical(body)).hexdigest()


def _pinned_revisions(path: Path) -> dict[str, str]:
    """The pin file: `{repository: head_sha}` for every workflow repository."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        msg = f"pin file {path}: {exc}"
        raise EvidenceError(msg) from exc
    if not isinstance(data, dict) or not data:
        msg = f"pin file {path}: must be a non-empty JSON object of repository to head_sha"
        raise EvidenceError(msg)
    pinned: dict[str, str] = {}
    for repository, head_sha in data.items():
        if not isinstance(head_sha, str) or not _HEX40.match(head_sha):
            msg = f"pin file {path}: {repository!r} pins {head_sha!r}, not a 40-hex revision"
            raise EvidenceError(msg)
        pinned[str(repository)] = head_sha
    return pinned


def validate_record(record: Any, pinned: Mapping[str, str], where: str) -> dict[str, Any]:
    """One frozen run record, validated whole. Any defect refuses the record."""
    if not isinstance(record, dict):
        msg = f"{where}: run record must be a JSON object"
        raise EvidenceError(msg)
    kind = record.get("source_kind", SOURCE_KIND)
    if kind == CONFIGURED_KIND:
        msg = f"{where}: {CONFIGURED_KIND} is configuration, never execution; refused"
        raise EvidenceError(msg)
    if kind != SOURCE_KIND:
        msg = f"{where}: source_kind {kind!r} is not {SOURCE_KIND!r}"
        raise EvidenceError(msg)
    declared = record.get("sha256")
    if not isinstance(declared, str) or not _SHA64.match(declared):
        msg = f"{where}: sha256 is missing or not 64 hex"
        raise EvidenceError(msg)
    if record_digest(record) != declared:
        msg = f"{where}: sha256 does not match the canonical record without sha256"
        raise EvidenceError(msg)
    repository = record.get("repository")
    if not isinstance(repository, str) or repository not in pinned:
        msg = f"{where}: repository {repository!r} is not pinned"
        raise EvidenceError(msg)
    if record.get("conclusion") != "success":
        msg = f"{where}: conclusion {record.get('conclusion')!r} is not 'success'"
        raise EvidenceError(msg)
    head_sha = record.get("head_sha")
    if not isinstance(head_sha, str) or not _HEX40.match(head_sha):
        msg = f"{where}: head_sha {head_sha!r} is not a 40-hex revision"
        raise EvidenceError(msg)
    if head_sha != pinned[repository]:
        msg = f"{where}: head_sha is not {repository}'s pinned revision"
        raise EvidenceError(msg)
    run_id = record.get("run_id")
    if isinstance(run_id, bool) or not isinstance(run_id, (int, str)) or str(run_id) == "":
        msg = f"{where}: run record has no run_id"
        raise EvidenceError(msg)
    if ";" in str(run_id) or "=" in str(run_id):
        msg = f"{where}: run_id is not citable"
        raise EvidenceError(msg)
    return record


def observation(record: Mapping[str, Any], field: str = DEFAULT_FIELD) -> dict[str, Any]:
    """The converge observation one validated record states."""
    return {
        "field": field,
        "value": record["head_sha"],
        "source_kind": SOURCE_KIND,
        "source_ref": (
            f"executed-ci:run={record['run_id']};repository={record['repository']}"
            f";conclusion=success;record_sha256={record['sha256']}"
        ),
        "confidence": 1.0,
    }


def load_records(directory: Path) -> list[dict[str, Any]]:
    """Every `*.json` run record in the directory, in filename order."""
    records: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        try:
            records.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError) as exc:
            msg = f"{path.name}: {exc}"
            raise EvidenceError(msg) from exc
    if not records:
        msg = f"{directory}: no run records (*.json) found"
        raise EvidenceError(msg)
    return records


def build_observations(
    records: Sequence[Any], pinned: Mapping[str, str], field: str = DEFAULT_FIELD
) -> list[dict[str, Any]]:
    """Validate every record, then emit one observation per record, in order."""
    observations = []
    for index, record in enumerate(records):
        validated = validate_record(record, pinned, f"records[{index}]")
        observations.append(observation(validated, field))
    return observations


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument(
        "--records", type=Path, required=True, help="directory of frozen run records"
    )
    parser.add_argument(
        "--pinned", type=Path, required=True, help="JSON file: repository to head_sha"
    )
    parser.add_argument(
        "--field", default=DEFAULT_FIELD, help="cartridge field the observation states"
    )
    parser.add_argument("--out", type=Path, default=None, help="write observations.jsonl here")
    args = parser.parse_args(argv)
    try:
        pinned = _pinned_revisions(args.pinned)
        records = load_records(args.records)
        observations = build_observations(records, pinned, args.field)
    except EvidenceError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    text = "".join(canonical(o).decode() + "\n" for o in observations)
    if args.out is not None:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "observations.jsonl").write_text(text, encoding="utf-8")
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

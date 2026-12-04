"""Deterministic specialist-evidence extractor (campaign eie-dn-dogfood, lane E2).

Reads pinned local git clones and a declarative source manifest and emits request
v2.1 observations (``app/engines/converge_request_v2.py``: ``{field, value,
source_kind, source_ref, unit?, observed_at?, confidence?}``) as canonical,
sorted JSONL plus a ``SHA256SUMS``.

Contract (EVIDENCE-SOURCES.md, ACCEPTANCE.md A2-A5, A11, A12; launch constraints):

* C1  An observation records only what its source states: a field and a value
      taken from the cited bytes. Nothing is classified, aged, reconciled,
      deduplicated across sources, scored or concluded here.
* C3  ``l9.configured.ci`` is configuration. ``l9.executed.ci`` is emitted only
      from a frozen run record whose sha256, ``run_id``, ``conclusion ==
      "success"``, ``repository`` == the manifest's ``workflow_repo`` and
      ``head_sha`` == that repository's frozen revision all check. The workflow
      repository is the consumer whose CI was executed.
* C5  The output is the existing v2.1 observation shape; no new carrier.
* A4  Offline: bytes are read with ``git cat-file`` from local clones, with
      protocols disabled. No socket, HTTP client or provider is imported.

``source_ref`` grammar (frozen by this lane)::

    <repo>@<40-hex revision>:<path>#L<start>-L<end>;sha256=<64-hex>[;<key>=<value>]*

``sha256`` is over the exact bytes of lines start..end inclusive, each line
with its terminating ``\\n`` (the last line of a file without a final newline
has none). Lines are split on ``\\n`` only. Extras, in this fixed order:
``record_id`` (``l9.observed.topology``) and ``run_id``, ``conclusion``,
``head_sha`` (``l9.executed.ci``).

Usage::

    python extract.py extract --manifest M.json --clone NAME=PATH ... --out DIR
    python extract.py verify  --out DIR --clone NAME=PATH ...
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MANIFEST_SCHEMA = "eie.l9-dogfood.source-manifest/v1"

# Field names follow lane E1's l9-org-eie cartridge (EIE PR #551, spec.yaml);
# provisional until it merges. Each field names the authority classes that may
# state it. The extractor refuses any other field or pairing. Inferred fields of
# the cartridge are deliberately absent: the extractor never produces them.
#
# * declared_ref: a contract or registry declaration, or the compiled topology
#   record of one.
# * implemented_ref: what code or configuration pins (E1: "code or configuration
#   pins"), including a CI workflow's peer-checkout pin, or its topology record.
# * ci_witness_revision: only a completed, successful, frozen CI run. CI
#   configuration is never its evidence (C3).
# * runtime_witness: no class. Runtime has no offline witness (A7), so no other
#   class may stand in for one.
FIELD_KINDS: dict[str, tuple[str, ...]] = {
    "declared_ref": ("l9.declared.contract", "l9.observed.topology"),
    "implemented_ref": ("l9.implemented.code", "l9.configured.ci", "l9.observed.topology"),
    "ci_witness_revision": ("l9.executed.ci",),
    "runtime_witness": (),
}
FIELDS: tuple[str, ...] = tuple(FIELD_KINDS)

# Authority classes the extractor can emit offline. l9.demonstrated.runtime has
# no offline witness: it is refused, never emitted (its absence is EIE's to
# report as unknown).
SOURCE_KINDS: tuple[str, ...] = (
    "l9.declared.contract",
    "l9.implemented.code",
    "l9.configured.ci",
    "l9.executed.ci",
    "l9.observed.topology",
)
REFUSED_KINDS: tuple[str, ...] = ("l9.demonstrated.runtime",)

OBSERVATION_KEYS = frozenset({"field", "value", "source_kind", "source_ref"})
SUMS_FILE = "SHA256SUMS"
OUTPUT_SUFFIX = ".observations.jsonl"

_SHA40 = re.compile(r"^[0-9a-f]{40}$")
_TOKEN = re.compile(r"^\S+$")
# Characters that may continue an identifier; a record_id must not abut one.
_ID_CHAR = r"[A-Za-z0-9_.:/-]"
_SHA64 = re.compile(r"^[0-9a-f]{64}$")
_SUBJECT = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_REPO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")
_REF = re.compile(
    r"^(?P<repo>[^@]+)@(?P<rev>[0-9a-f]{40}):(?P<path>[^#;]+)"
    r"#L(?P<start>[0-9]+)-L(?P<end>[0-9]+);sha256=(?P<sha>[0-9a-f]{64})"
    r"(?P<extras>(?:;[a-z_]+=[^;]+)*)$"
)
_EXTRA_ORDER = ("record_id", "run_id", "conclusion", "head_sha")

# Git is run strictly locally: no remote protocol, no prompt, no lazy fetch.
_GIT_ENV = {
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_NO_LAZY_FETCH": "1",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_ALLOW_PROTOCOL": "",
}


class ExtractionError(Exception):
    """The manifest, a clone or a cited source does not support an observation."""


@dataclass(frozen=True)
class SourceRef:
    repo: str
    revision: str
    path: str
    start: int
    end: int
    sha256: str
    extras: tuple[tuple[str, str], ...] = ()

    def render(self) -> str:
        base = (
            f"{self.repo}@{self.revision}:{self.path}"
            f"#L{self.start}-L{self.end};sha256={self.sha256}"
        )
        return base + "".join(f";{key}={value}" for key, value in self.extras)


def parse_source_ref(text: str) -> SourceRef:
    match = _REF.match(text)
    if match is None:
        raise ExtractionError(f"malformed source_ref: {text!r}")
    extras: list[tuple[str, str]] = []
    for part in match["extras"].split(";")[1:]:
        key, _, value = part.partition("=")
        extras.append((key, value))
    keys = [key for key, _ in extras]
    if len(set(keys)) != len(keys) or keys != sorted(keys, key=_EXTRA_ORDER.index):
        raise ExtractionError(f"source_ref extras out of order or repeated: {text!r}")
    return SourceRef(
        repo=match["repo"],
        revision=match["rev"],
        path=match["path"],
        start=int(match["start"]),
        end=int(match["end"]),
        sha256=match["sha"],
        extras=tuple(extras),
    )


# ---------------------------------------------------------------- git (local)


def _git(clone: Path, *args: str) -> bytes:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(_GIT_ENV)
    result = subprocess.run(  # noqa: S603 - fixed argv, local object store only
        ["git", "-c", "protocol.allow=never", "-C", str(clone), *args],
        capture_output=True,
        env=env,
        check=False,
    )
    if result.returncode != 0:
        raise ExtractionError(
            f"git {' '.join(args)} failed in {clone}: "
            f"{result.stderr.decode('utf-8', 'replace').strip()}"
        )
    return result.stdout


def read_blob(clone: Path, revision: str, path: str) -> bytes:
    """Bytes of ``path`` at ``revision``; the working tree is never read."""
    if not _SHA40.match(revision):
        raise ExtractionError(f"revision is not a 40-hex sha: {revision!r}")
    _git(clone, "cat-file", "-e", f"{revision}^{{commit}}")
    return _git(clone, "cat-file", "blob", f"{revision}:{path}")


def split_lines(data: bytes) -> list[bytes]:
    return io.BytesIO(data).readlines()


def cited_bytes(data: bytes, start: int, end: int) -> bytes:
    lines = split_lines(data)
    if not 1 <= start <= end <= len(lines):
        raise ExtractionError(f"lines L{start}-L{end} outside 1..{len(lines)}")
    return b"".join(lines[start - 1 : end])


def resolve(ref: SourceRef, clones: Mapping[str, Path]) -> bytes:
    """Re-read a source_ref at its pinned revision and check its sha256 (A3)."""
    if ref.repo not in clones:
        raise ExtractionError(f"no clone for {ref.repo}")
    cited = cited_bytes(read_blob(clones[ref.repo], ref.revision, ref.path), ref.start, ref.end)
    if hashlib.sha256(cited).hexdigest() != ref.sha256:
        raise ExtractionError(f"sha256 mismatch for {ref.render()}")
    return cited


# ------------------------------------------------------------------ manifest


def _require(entry: Mapping[str, Any], key: str, where: str) -> Any:
    if key not in entry:
        raise ExtractionError(f"{where}: missing {key!r}")
    return entry[key]


def _string(value: object, where: str) -> str:
    if not isinstance(value, str) or not value:
        raise ExtractionError(f"{where}: expected a nonempty string")
    return value


def _repositories(manifest: Mapping[str, Any]) -> dict[str, str]:
    table = _require(manifest, "repositories", "manifest")
    if not isinstance(table, Mapping) or not table:
        raise ExtractionError("manifest.repositories must be a nonempty object")
    pinned: dict[str, str] = {}
    for name, revision in table.items():
        if not isinstance(name, str) or not _REPO.match(name):
            raise ExtractionError(f"repository name not allowed: {name!r}")
        if not isinstance(revision, str) or not _SHA40.match(revision):
            raise ExtractionError(f"{name}: revision must be a 40-hex sha")
        pinned[name] = revision
    return pinned


def _value(spec: object, cited: bytes, where: str) -> str:
    """The ref exactly as the cited bytes state it: one token, never computed (C1)."""
    if not isinstance(spec, Mapping) or set(spec) != {"regex"}:
        raise ExtractionError(f"{where}: value must be {{'regex': ...}}")
    pattern = re.compile(_string(spec["regex"], f"{where}.value.regex"))
    if pattern.groups != 1:
        raise ExtractionError(f"{where}: value regex needs exactly one group")
    found = [m.group(1) for m in pattern.finditer(cited.decode("utf-8"))]
    if len(found) != 1:
        raise ExtractionError(f"{where}: value regex matched {len(found)} times, need 1")
    stated = found[0]
    if not _TOKEN.match(stated):
        # Every field is a ref or revision: a whole line or phrase is not one.
        raise ExtractionError(f"{where}: the stated value is not a single ref token")
    return stated


def _check_record_id(record_id: str, cited: bytes, where: str) -> None:
    """A3: the record_id names a whole record in the cited bytes, never a fragment."""
    if ";" in record_id:
        raise ExtractionError(f"{where}: record_id is not citable")
    text = cited.decode("utf-8")
    records = []
    for line in text.splitlines():
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            records = []
            break
    if records and all(isinstance(r, Mapping) for r in records):
        # A compiled-record extract: one cited record must carry exactly this id.
        named = sum(1 for r in records if r.get("record_id") == record_id)
    else:
        pattern = re.compile(f"(?<!{_ID_CHAR}){re.escape(record_id)}(?!{_ID_CHAR})")
        named = len(pattern.findall(text))
    if named != 1:
        raise ExtractionError(f"{where}: record_id does not name exactly one cited record")


def _run_record_extras(
    entry: Mapping[str, Any], cited: bytes, whole: bytes, pinned: Mapping[str, str], where: str
) -> tuple[tuple[str, str], ...]:
    """C3/A12: an executed-CI observation needs a complete, frozen, successful record."""
    spec = _require(entry, "run_record", where)
    if not isinstance(spec, Mapping):
        raise ExtractionError(f"{where}: run_record must be an object")
    declared_sha = _string(_require(spec, "sha256", f"{where}.run_record"), where)
    # The repository whose workflow ran: the consumer whose CI was executed.
    workflow_repo = _string(_require(spec, "workflow_repo", f"{where}.run_record"), where)
    if workflow_repo not in pinned:
        raise ExtractionError(f"{where}: run_record.workflow_repo {workflow_repo!r} is not pinned")
    if spec.keys() - {"workflow_repo", "sha256"}:
        raise ExtractionError(f"{where}: run_record has unrecognized keys")
    if cited != whole:
        raise ExtractionError(f"{where}: a run record is cited whole")
    if not _SHA64.match(declared_sha) or hashlib.sha256(whole).hexdigest() != declared_sha:
        raise ExtractionError(f"{where}: run record sha256 does not match the frozen record")
    try:
        record = json.loads(whole)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ExtractionError(f"{where}: run record is not JSON") from exc
    if not isinstance(record, Mapping):
        raise ExtractionError(f"{where}: run record must be an object")
    run_id = record.get("run_id")
    if isinstance(run_id, bool) or not isinstance(run_id, (int, str)) or str(run_id) == "":
        raise ExtractionError(f"{where}: run record has no run_id")
    if record.get("repository") != workflow_repo:
        raise ExtractionError(f"{where}: run record repository is not {workflow_repo}")
    if record.get("conclusion") != "success":
        raise ExtractionError(f"{where}: run record conclusion is not 'success'")
    if record.get("head_sha") != pinned[workflow_repo]:
        raise ExtractionError(
            f"{where}: run record head_sha is not {workflow_repo}'s frozen revision"
        )
    run_text = str(run_id)
    if ";" in run_text or "=" in run_text:
        raise ExtractionError(f"{where}: run_id is not citable")
    return (("run_id", run_text), ("conclusion", "success"), ("head_sha", pinned[workflow_repo]))


def _observation(
    entry: object, index: int, pinned: Mapping[str, str], clones: Mapping[str, Path]
) -> tuple[str, dict[str, str]]:
    where = f"sources[{index}]"
    if not isinstance(entry, Mapping):
        raise ExtractionError(f"{where}: must be an object")
    allowed = {"subject", "field", "source_kind", "repo", "path", "lines", "value"}
    allowed |= {"record_id", "run_record"}
    if entry.keys() - allowed:
        raise ExtractionError(f"{where}: unrecognized keys {sorted(entry.keys() - allowed)}")
    subject = _string(_require(entry, "subject", where), f"{where}.subject")
    if not _SUBJECT.match(subject):
        raise ExtractionError(f"{where}: subject id not allowed: {subject!r}")
    field = _string(_require(entry, "field", where), f"{where}.field")
    if field not in FIELDS:
        raise ExtractionError(f"{where}: field {field!r} is not in the field table")
    kind = _string(_require(entry, "source_kind", where), f"{where}.source_kind")
    if kind in REFUSED_KINDS:
        raise ExtractionError(f"{where}: {kind} has no offline witness and is never emitted")
    if kind not in SOURCE_KINDS:
        raise ExtractionError(f"{where}: unrecognized source_kind {kind!r}")
    if kind not in FIELD_KINDS[field]:
        allowed_kinds = ", ".join(FIELD_KINDS[field]) or "no class offline"
        raise ExtractionError(f"{where}: {kind} may not state {field} (allowed: {allowed_kinds})")
    if ("run_record" in entry) != (kind == "l9.executed.ci"):
        raise ExtractionError(f"{where}: run_record is required for, and only for, l9.executed.ci")
    if ("record_id" in entry) != (kind == "l9.observed.topology"):
        raise ExtractionError(
            f"{where}: record_id is required for, and only for, l9.observed.topology"
        )
    repo = _string(_require(entry, "repo", where), f"{where}.repo")
    if repo not in pinned:
        raise ExtractionError(f"{where}: repo {repo!r} is not pinned in the manifest")
    if repo not in clones:
        raise ExtractionError(f"{where}: no clone given for {repo!r}")
    path = _string(_require(entry, "path", where), f"{where}.path")
    if any(ch in path for ch in "#;\n") or path.startswith("/") or ".." in path.split("/"):
        raise ExtractionError(f"{where}: path not citable: {path!r}")
    lines = _require(entry, "lines", where)
    if (
        not isinstance(lines, list)
        or len(lines) != 2
        or not all(isinstance(n, int) and not isinstance(n, bool) for n in lines)
    ):
        raise ExtractionError(f"{where}: lines must be [start, end]")
    start, end = lines
    whole = read_blob(clones[repo], pinned[repo], path)
    cited = cited_bytes(whole, start, end)

    extras: tuple[tuple[str, str], ...] = ()
    if kind == "l9.observed.topology":
        record_id = _string(entry["record_id"], f"{where}.record_id")
        _check_record_id(record_id, cited, where)
        extras = (("record_id", record_id),)
    elif kind == "l9.executed.ci":
        extras = _run_record_extras(entry, cited, whole, pinned, where)

    ref = SourceRef(
        repo=repo,
        revision=pinned[repo],
        path=path,
        start=start,
        end=end,
        sha256=hashlib.sha256(cited).hexdigest(),
        extras=extras,
    )
    observation = {
        "field": field,
        "value": _value(_require(entry, "value", where), cited, where),
        "source_kind": kind,
        "source_ref": ref.render(),
    }
    return subject, observation


def canonical_line(observation: Mapping[str, Any]) -> str:
    return json.dumps(observation, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"


def extract(manifest: Mapping[str, Any], clones: Mapping[str, Path]) -> dict[str, str]:
    """Return ``{filename: content}``. Pure function of manifest bytes and pinned blobs."""
    if manifest.get("schema") != MANIFEST_SCHEMA:
        raise ExtractionError(f"manifest.schema must be {MANIFEST_SCHEMA!r}")
    if manifest.keys() - {"schema", "repositories", "sources"}:
        raise ExtractionError("manifest has unrecognized top-level keys")
    pinned = _repositories(manifest)
    sources = _require(manifest, "sources", "manifest")
    if not isinstance(sources, list) or not sources:
        raise ExtractionError("manifest.sources must be a nonempty list")

    by_subject: dict[str, list[dict[str, str]]] = {}
    spans: dict[tuple[str, str, str, str, str], list[tuple[int, int]]] = {}
    for index, entry in enumerate(sources):
        subject, observation = _observation(entry, index, pinned, clones)
        ref = parse_source_ref(observation["source_ref"])
        # One source cited twice, even through overlapping line spans of the same
        # blob, would count as two sources (A5): refuse.
        blob = (subject, observation["field"], ref.repo, ref.revision, ref.path)
        for start, end in spans.get(blob, []):
            if ref.start <= end and start <= ref.end:
                raise ExtractionError(
                    f"sources[{index}]: duplicate citation of {ref.repo}:{ref.path} "
                    f"L{ref.start}-L{ref.end} overlaps L{start}-L{end}"
                )
        spans.setdefault(blob, []).append((ref.start, ref.end))
        by_subject.setdefault(subject, []).append(observation)

    files: dict[str, str] = {}
    for subject, observations in by_subject.items():
        lines = sorted(canonical_line(o) for o in observations)
        files[subject + OUTPUT_SUFFIX] = "".join(lines)
    files[SUMS_FILE] = "".join(
        f"{hashlib.sha256(files[name].encode('utf-8')).hexdigest()}  {name}\n"
        for name in sorted(files)
    )
    return files


def write_output(files: Mapping[str, str], out: Path) -> None:
    """Write into a new or empty directory only, so no earlier file outlives its run."""
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ExtractionError(f"output directory must be new or empty: {out}")
    out.mkdir(parents=True, exist_ok=True)
    for name in sorted(files):
        (out / name).write_bytes(files[name].encode("utf-8"))


def verify_output(out: Path, clones: Mapping[str, Path]) -> int:
    """Check SHA256SUMS and re-resolve every source_ref (A2, A3). Returns the count."""
    sums = (out / SUMS_FILE).read_text("utf-8").splitlines()
    listed = {}
    for row in sums:
        digest, _, name = row.partition("  ")
        listed[name] = digest
    present = {p.name for p in out.iterdir() if p.name.endswith(OUTPUT_SUFFIX)}
    if set(listed) != present:
        raise ExtractionError("SHA256SUMS does not list exactly the output files")
    count = 0
    for name, digest in sorted(listed.items()):
        data = (out / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ExtractionError(f"SHA256SUMS mismatch for {name}")
        for line in data.decode("utf-8").splitlines(keepends=True):
            observation = json.loads(line)
            if set(observation) != OBSERVATION_KEYS or canonical_line(observation) != line:
                raise ExtractionError(f"{name}: non-canonical observation line")
            resolve(parse_source_ref(observation["source_ref"]), clones)
            count += 1
    return count


# ----------------------------------------------------------------------- CLI


def _clones(pairs: Sequence[str]) -> dict[str, Path]:
    clones: dict[str, Path] = {}
    for pair in pairs:
        name, sep, path = pair.partition("=")
        if not sep or not name or not path:
            raise ExtractionError(f"--clone expects NAME=PATH, got {pair!r}")
        clones[name] = Path(path)
    return clones


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("extract")
    run.add_argument("--manifest", required=True, type=Path)
    run.add_argument("--clone", action="append", default=[])
    run.add_argument("--out", required=True, type=Path)
    check = sub.add_parser("verify")
    check.add_argument("--out", required=True, type=Path)
    check.add_argument("--clone", action="append", default=[])
    args = parser.parse_args(argv)
    try:
        clones = _clones(args.clone)
        if args.command == "extract":
            manifest = json.loads(args.manifest.read_bytes())
            write_output(extract(manifest, clones), args.out)
        else:
            print(f"verified {verify_output(args.out, clones)} observations")
    except ExtractionError as exc:
        print(f"extract: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

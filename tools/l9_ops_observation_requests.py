"""Converge requests v2.1 for the `l9-ops` cartridge, from lowered Topology Packet evidence.

Mission L9-DOMAIN-OPERATIONALIZATION-01, EIE slice 2. Reads the three evidence
files CEG slice 1 recorded with `tools/lower_topology_packets.py` (schema
`l9-ops.topology-lower/v1`):

* `publication-index.jsonl`: which run published each bundle, and when;
* `manifest.jsonl`: the packets read, and a digest of every lowered batch;
* `batches.jsonl`: the lowered `repositories`, `capabilities`, `provides` and
  `depends-on` rows.

It writes one `eie.converge.request/v2` body per repository, each carrying
`observations` (request v2.1). Nothing is fetched, asked of a provider or
guessed. The output is a pure function of the three files: the same bytes in
give the same bytes out.

What an observation states
--------------------------
* `source_kind` is always `l9.observed.topology` (the kind lane E2 of the
  domain-neutral dogfood already named for Topology evidence).
* `source_ref` names the packet and the bundle manifest digest it came in. A
  row fact (`revision`, `packet_id`) cites the row's own `record_ref`. An
  aggregate cites the digest of the lowered batch it was counted over and every
  packet that contributed an edge.
* `observed_at` is the publishing run's `published_at`. The packet's own
  `created_at` is never read (the lowered evidence does not carry it), and a
  time before 2000 is refused.
* `confidence` is always stated, on this basis:
    - `revision`, `packet_id`: 1.0. The packet states its own source revision
      and identity; the value is copied verbatim from a row whose bundle digest
      the lowering verified. It is fidelity to the packet, not a claim that the
      packet is right about the world.
    - counts and kinds: for each distinct counterpart (capability or
      repository) the best confidence among its edges, then the weakest of
      those. Every number is one the packet's own edge records carry.

Unknown stays unknown
---------------------
A repository with no lowered edge of a kind gets no observation for that
aggregate. A packet that carries no edge does not say there is none, so the
field is left unstated rather than observed as zero.

Usage::

    python tools/l9_ops_observation_requests.py --evidence <dir> --out <dir>
    python tools/l9_ops_observation_requests.py --evidence <dir> --out <dir> --check
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

LOWER_SCHEMA = "l9-ops.topology-lower/v1"
CARTRIDGE_ID = "l9-ops"
CARTRIDGE_VERSION = "0.4.0"
NODE = "Repository"
CONTRACT = "eie.converge.request/v2"
SOURCE_KIND = "l9.observed.topology"
OBJECTIVE = "Establish the observed topology facts of one repository"
INPUT_FILES = ("batches.jsonl", "manifest.jsonl", "publication-index.jsonl")
REQUESTS_FILE = "requests.jsonl"
RECEIPT_FILE = "RECEIPT.md"
#: Every non-key field of the cartridge's Repository node, in declaration order.
TARGETS = (
    "revision",
    "packet_id",
    "provided_capability_count",
    "provided_capability_kinds",
    "repository_dependency_count",
    "repository_dependent_count",
    "provides_capabilities",
    "has_observed_dependents",
    "has_observed_dependencies",
    "provides_command_capability",
    "provides_http_route_capability",
    "provides_library_export_capability",
    "has_multi_kind_capability_surface",
    "is_dependency_integration_point",
)
ROW_CONFIDENCE = 1.0
_EARLIEST_YEAR = 2000
_EDGE_BATCHES = ("provides", "depends-on")

#: Fields a rule derives; never observed. Mirrors the cartridge's
#: `managed_by: computed` properties (tests pin the two sets equal).
COMPUTED_FIELDS = (
    "provides_capabilities",
    "has_observed_dependents",
    "has_observed_dependencies",
    "provides_command_capability",
    "provides_http_route_capability",
    "provides_library_export_capability",
    "has_multi_kind_capability_surface",
    "is_dependency_integration_point",
)

#: Observable premise fields, in declaration order.
OBSERVABLE_FIELDS = (
    "revision",
    "packet_id",
    "provided_capability_count",
    "provided_capability_kinds",
    "repository_dependency_count",
    "repository_dependent_count",
)

#: Which observable premises each computed field's rules read (the unlock
#: map for evidence targeting). Computed-to-computed chaining is resolved
#: transitively by `_premise_unlocks`, so a missing count is credited with
#: every derivation it would unlock, including chained ones. Kept beside
#: the cartridge spec; the cartridge contract test pins it against the
#: spec's rules so the two cannot drift apart silently.
RULE_PREMISES: dict[str, tuple[str, ...]] = {
    "repository-provides-capabilities": ("provided_capability_count",),
    "repository-has-observed-dependents": ("repository_dependent_count",),
    "repository-has-observed-dependencies": ("repository_dependency_count",),
    "repository-provides-command-capability": ("provided_capability_kinds",),
    "repository-provides-http-route-capability": ("provided_capability_kinds",),
    "repository-provides-library-export-capability": ("provided_capability_kinds",),
    "repository-multi-kind-command-http-route": ("provided_capability_kinds",),
    "repository-multi-kind-command-library-export": ("provided_capability_kinds",),
    "repository-multi-kind-http-route-library-export": ("provided_capability_kinds",),
    "repository-is-dependency-integration-point": (
        "has_observed_dependents",
        "has_observed_dependencies",
    ),
}

#: Computed field each rule outputs (one output per rule in this cartridge).
RULE_OUTPUTS: dict[str, str] = {
    "repository-provides-capabilities": "provides_capabilities",
    "repository-has-observed-dependents": "has_observed_dependents",
    "repository-has-observed-dependencies": "has_observed_dependencies",
    "repository-provides-command-capability": "provides_command_capability",
    "repository-provides-http-route-capability": "provides_http_route_capability",
    "repository-provides-library-export-capability": "provides_library_export_capability",
    "repository-multi-kind-command-http-route": "has_multi_kind_capability_surface",
    "repository-multi-kind-command-library-export": "has_multi_kind_capability_surface",
    "repository-multi-kind-http-route-library-export": "has_multi_kind_capability_surface",
    "repository-is-dependency-integration-point": "is_dependency_integration_point",
}


class EvidenceError(ValueError):
    """The evidence files disagree with each other or with their own digests."""


def canonical(value: Any) -> bytes:
    """The lowering tool's canonical JSON (sorted keys, compact, UTF-8)."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sha256(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Packet:
    """One accepted Topology Packet as the manifest and the index record it."""

    packet_id: str
    manifest_digest: str
    published_at: str
    run_id: str


@dataclass(frozen=True)
class Evidence:
    """The three evidence files, cross-checked."""

    batches: dict[str, list[dict[str, Any]]]
    batch_digests: dict[str, str]
    packets: dict[str, Packet]
    content_sha256: str
    input_sha256: dict[str, str]


def _records(path: Path) -> list[dict[str, Any]]:
    """Every JSON object of a JSON Lines file except its `_l9_meta` header line."""
    records: list[dict[str, Any]] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        record = json.loads(line)
        if not isinstance(record, dict):
            msg = f"{path.name}:{number}: not a JSON object"
            raise EvidenceError(msg)
        if set(record) != {"_l9_meta"}:
            records.append(record)
    return records


def _published_at(value: object, where: str) -> str:
    """A timezone-aware publication time that is not an epoch placeholder."""
    if not isinstance(value, str):
        msg = f"{where}: published_at is not a string"
        raise EvidenceError(msg)
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        msg = f"{where}: published_at {value!r} is not ISO 8601"
        raise EvidenceError(msg) from exc
    if parsed.tzinfo is None or parsed.year < _EARLIEST_YEAR:
        msg = f"{where}: published_at {value!r} is not a real, timezone-aware publication time"
        raise EvidenceError(msg)
    return value


def _packets(manifest: Mapping[str, Any], index: Sequence[Mapping[str, Any]]) -> dict[str, Packet]:
    """Packets by id; each input must agree with its publication-index entry."""
    indexed: dict[str, Mapping[str, Any]] = {}
    for entry in index:
        digest = str(entry.get("manifest_digest"))
        if digest in indexed:
            msg = f"publication index lists {digest} twice"
            raise EvidenceError(msg)
        indexed[digest] = entry
    packets: dict[str, Packet] = {}
    for item in manifest["inputs"]:
        packet_id, digest = str(item["packet_id"]), str(item["manifest_digest"])
        listed = indexed.get(digest)
        if listed is None:
            msg = f"{packet_id}: bundle {digest} is not in the publication index"
            raise EvidenceError(msg)
        published = _published_at(listed["publication"]["published_at"], packet_id)
        stated = item["publication"]
        if stated["published_at"] != published or str(stated["run_id"]) != str(
            listed["publication"]["run_id"]
        ):
            msg = f"{packet_id}: the manifest and the publication index disagree on its publication"
            raise EvidenceError(msg)
        if packet_id in packets:
            msg = f"the manifest lists {packet_id} twice"
            raise EvidenceError(msg)
        packets[packet_id] = Packet(packet_id, digest, published, str(stated["run_id"]))
    if len(packets) != len(indexed):
        msg = "the publication index names a bundle the manifest did not read"
        raise EvidenceError(msg)
    return packets


def load_evidence(directory: Path) -> Evidence:
    """Read and cross-check the three files. Any disagreement is refused whole."""
    input_sha256 = {name: sha256((directory / name).read_bytes()) for name in INPUT_FILES}
    lowered = _records(directory / "batches.jsonl")
    manifest_records = _records(directory / "manifest.jsonl")
    index = _records(directory / "publication-index.jsonl")
    head = next((r for r in manifest_records if "schema" in r), None)
    if head is None or head.get("schema") != LOWER_SCHEMA or head.get("tenant") != CARTRIDGE_ID:
        msg = f"manifest.jsonl is not a {LOWER_SCHEMA} manifest of tenant {CARTRIDGE_ID}"
        raise EvidenceError(msg)
    if head.get("withdrawals_emitted") != 0:
        msg = "the manifest emits withdrawals; this producer reads none and refuses the run"
        raise EvidenceError(msg)
    tail = next((r for r in manifest_records if "content_sha256" in r), None)
    if tail is None or sha256(canonical(tail["content"])) != tail["content_sha256"]:
        msg = "manifest.jsonl: the stored content digest does not match its content"
        raise EvidenceError(msg)
    stated = {str(r["entity_type"]): r for r in manifest_records if "rows" in r}
    batches: dict[str, list[dict[str, Any]]] = {}
    digests: dict[str, str] = {}
    for payload in lowered:
        entity_type = str(payload.get("entity_type"))
        expected = stated.get(entity_type)
        digest = sha256(canonical(payload))
        if expected is None or expected["sha256"] != digest or entity_type in batches:
            msg = f"batches.jsonl: batch {entity_type!r} does not match the manifest digest"
            raise EvidenceError(msg)
        batches[entity_type], digests[entity_type] = list(payload["batch"]), digest
    if set(batches) != set(stated):
        msg = f"batches.jsonl carries {sorted(batches)}, the manifest lists {sorted(stated)}"
        raise EvidenceError(msg)
    return Evidence(
        batches=batches,
        batch_digests=digests,
        packets=_packets(head, index),
        content_sha256=str(tail["content_sha256"]),
        input_sha256=input_sha256,
    )


def _confidence(value: object, where: str) -> float:
    """A stated confidence as a float; evidence that states none usable is refused."""
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        msg = f"{where}: confidence {value!r} is not a number"
        raise EvidenceError(msg) from exc


def _edge_packet(edge: Mapping[str, Any], packets: Mapping[str, Packet]) -> Packet:
    """The packet an edge row was lowered from (`topology:<packet id>/<edge id>`)."""
    reference = str(edge["evidence_ref"])
    packet_id = reference.removeprefix("topology:").split("/", 1)[0]
    packet = packets.get(packet_id)
    if not reference.startswith("topology:") or packet is None:
        msg = f"edge {reference!r} names no packet of the manifest"
        raise EvidenceError(msg)
    if edge.get("assertion_status") != "observed" or edge.get("polarity") != "positive":
        msg = f"edge {reference!r} is not a positive observed assertion; not expressible here"
        raise EvidenceError(msg)
    confidence = edge.get("confidence")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        msg = f"edge {reference!r} states no confidence"
        raise EvidenceError(msg)
    if not 0.0 <= confidence <= 1.0:
        msg = f"edge {reference!r}: confidence {confidence!r} is outside [0, 1]"
        raise EvidenceError(msg)
    return packet


def _aggregate(
    field: str,
    value: Any,
    entity_type: str,
    edges: Sequence[Mapping[str, Any]],
    counterpart: str,
    evidence: Evidence,
) -> dict[str, Any]:
    """One observation counted over `edges`, citing the batch and every packet."""
    contributing = sorted(
        {_edge_packet(edge, evidence.packets) for edge in edges}, key=lambda p: p.packet_id
    )
    best: dict[str, float] = {}
    for edge in edges:
        key = str(edge[counterpart])
        best[key] = max(best.get(key, 0.0), _confidence(edge["confidence"], f"edge to {key}"))
    cited = ",".join(f"{p.packet_id}@{p.manifest_digest}" for p in contributing)
    return {
        "field": field,
        "value": value,
        "source_kind": SOURCE_KIND,
        "source_ref": (
            f"topology-lower:{entity_type}#{evidence.batch_digests[entity_type]}"
            f";packets={cited};edges={len(edges)}"
        ),
        "observed_at": max(p.published_at for p in contributing),
        "confidence": min(best.values()),
    }


def _row_observation(field: str, row: Mapping[str, Any], packet: Packet) -> dict[str, Any]:
    return {
        "field": field,
        "value": row[field],
        "source_kind": SOURCE_KIND,
        "source_ref": f"{row['record_ref']};bundle={packet.manifest_digest}",
        "observed_at": packet.published_at,
        "confidence": ROW_CONFIDENCE,
    }


def _observations(row: Mapping[str, Any], evidence: Evidence) -> list[dict[str, Any]]:
    repository_id = str(row["repository_id"])
    packet = evidence.packets.get(str(row["packet_id"]))
    if packet is None:
        msg = f"{repository_id}: packet {row['packet_id']!r} is not in the manifest"
        raise EvidenceError(msg)
    if row.get("observed_at") != packet.published_at:
        msg = f"{repository_id}: the row's observed_at is not its packet's publication time"
        raise EvidenceError(msg)
    if f"topology:{packet.packet_id}:" not in str(row.get("record_ref")):
        msg = f"{repository_id}: record_ref does not name its packet"
        raise EvidenceError(msg)
    observations = [_row_observation(name, row, packet) for name in ("revision", "packet_id")]
    kinds = {
        str(c["capability_id"]): str(c["capability_kind"]) for c in evidence.batches["capabilities"]
    }
    provides = [e for e in evidence.batches["provides"] if e["from_id"] == repository_id]
    depends = [e for e in evidence.batches["depends-on"] if e["from_id"] == repository_id]
    dependents = [e for e in evidence.batches["depends-on"] if e["to_id"] == repository_id]
    if provides:
        provided = {str(e["to_id"]) for e in provides}
        unknown = sorted(provided - kinds.keys())
        if unknown:
            msg = f"{repository_id}: PROVIDES names capabilities with no row: {unknown}"
            raise EvidenceError(msg)
        observations.append(
            _aggregate(
                "provided_capability_count", len(provided), "provides", provides, "to_id", evidence
            )
        )
        observations.append(
            _aggregate(
                "provided_capability_kinds",
                sorted({kinds[c] for c in provided}),
                "provides",
                provides,
                "to_id",
                evidence,
            )
        )
    if depends:
        observations.append(
            _aggregate(
                "repository_dependency_count",
                len({str(e["to_id"]) for e in depends}),
                "depends-on",
                depends,
                "to_id",
                evidence,
            )
        )
    if dependents:
        observations.append(
            _aggregate(
                "repository_dependent_count",
                len({str(e["from_id"]) for e in dependents}),
                "depends-on",
                dependents,
                "from_id",
                evidence,
            )
        )
    return observations


def build_requests(evidence: Evidence) -> list[dict[str, Any]]:
    """One request per repository row, ordered by repository id."""
    rows = sorted(evidence.batches["repositories"], key=lambda r: str(r["repository_id"]))
    identifiers = [str(r["repository_id"]) for r in rows]
    if len(set(identifiers)) != len(identifiers):
        msg = "the repositories batch names a repository twice"
        raise EvidenceError(msg)
    known = set(identifiers)
    for entity_type in _EDGE_BATCHES:
        for edge in evidence.batches[entity_type]:
            ends = {str(edge["from_id"])}
            if entity_type == "depends-on":
                ends.add(str(edge["to_id"]))
            if not ends <= known:
                msg = f"{entity_type} edge {edge['evidence_ref']!r} names a repository with no row"
                raise EvidenceError(msg)
    return [
        {
            "contract": CONTRACT,
            "cartridge": {"id": CARTRIDGE_ID, "version": CARTRIDGE_VERSION},
            "node": NODE,
            "targets": [{"field": name} for name in TARGETS],
            "observations": _observations(row, evidence),
            "entity": {"id": row["repository_id"], "repository_id": row["repository_id"]},
            "object_type": "repository",
            "objective": OBJECTIVE,
            "max_passes": 1,
        }
        for row in rows
    ]


def render_requests(requests: Sequence[Mapping[str, Any]]) -> str:
    """JSON Lines, one canonical request per line."""
    return "".join(canonical(request).decode() + "\n" for request in requests)


def _stated(request: Mapping[str, Any]) -> set[str]:
    return {str(o["field"]) for o in request["observations"]}


def _reachable(stated: set[str], extra: str | None = None) -> set[str]:
    """Computed fields derivable from `stated` (plus one assumed premise).

    Presence-only fixpoint over the cartridge's rules: a rule fires when every
    premise it reads is stated, assumed, or itself reachable. Whether a
    present premise's *value* satisfies its condition is the engine's call at
    converge time, not this receipt's.
    """
    available = set(stated) | ({extra} if extra else set())
    reached: set[str] = set()
    changed = True
    while changed:
        changed = False
        for rule_id, premises in RULE_PREMISES.items():
            output = RULE_OUTPUTS[rule_id]
            if output in reached:
                continue
            if all(p in available or p in reached for p in premises):
                reached.add(output)
                changed = True
    return reached


def _premise_unlocks(stated: set[str]) -> dict[str, list[str]]:
    """Missing observable premise → (canonical credit, sorted fields unlocked).

    The credit is EIE's canonical inference-unlock semantics
    (`inference_bridge_adapter._condition_unlock_values`, the same
    sole-blocker credit `inference_bridge_v2` gives a derivation edge): a
    missing field earns 1.0 for each rule it solely blocks — the rule's
    output is still unknown, exactly one distinct condition field is absent,
    and every present condition field is assumed to hold. Computed fields
    already derivable from the stated premises count as known, as they do in
    the adapter. The field list names the distinct computed fields that
    supplying the premise could unlock, cascade included; it is detail for
    the credit, never the rank. Pure function of the stated set.
    """
    known = set(stated) | _reachable(stated)
    unlocks: dict[str, tuple[float, list[str]]] = {}
    for missing in OBSERVABLE_FIELDS:
        if missing in known:
            continue
        credit = 0.0
        for rule_id, premises in RULE_PREMISES.items():
            if RULE_OUTPUTS[rule_id] in known:
                continue
            absent = {p for p in premises if p not in known}
            if absent == {missing}:
                credit += 1.0
        if credit:
            credited = sorted(_reachable(stated, missing) - _reachable(stated))
            unlocks[missing] = (credit, credited)
    return unlocks


def render_receipt(evidence: Evidence, requests: Sequence[Mapping[str, Any]]) -> str:
    """The run's counts and digests, and what the cartridge cannot express."""
    body = render_requests(requests)
    observations = [o for r in requests for o in r["observations"]]
    per_field = {name: sum(name in _stated(r) for r in requests) for name in TARGETS}
    batches = evidence.batches
    lines = [
        "# Slice 2 receipt: `l9-ops` converge requests from lowered Topology evidence",
        "",
        "Generated by `tools/l9_ops_observation_requests.py`. Do not edit by hand.",
        "",
        "## Inputs",
        "",
        "| File | sha256 |",
        "|---|---|",
        *(f"| `{name}` | `{evidence.input_sha256[name]}` |" for name in INPUT_FILES),
        "",
        f"- Lowering schema: `{LOWER_SCHEMA}`; stored content digest `{evidence.content_sha256}`.",
        f"- Packets: {len(evidence.packets)}. Each lowered batch was re-hashed and equals the "
        "digest the manifest records.",
        "- Rows read: "
        + ", ".join(f"{len(batches[name])} {name}" for name in sorted(batches))
        + ".",
        "",
        "## Output",
        "",
        f"- `{REQUESTS_FILE}`: {len(requests)} requests (`{CONTRACT}`, cartridge "
        f"`{CARTRIDGE_ID}` {CARTRIDGE_VERSION}, node `{NODE}`), `{sha256(body.encode())}`.",
        f"- Observations: {len(observations)}, every one `{SOURCE_KIND}` with a stated "
        "`observed_at` and `confidence`.",
        "- Observation times: "
        + ", ".join(f"`{t}`" for t in sorted({str(o["observed_at"]) for o in observations}))
        + " (the publishing run; never a packet `created_at`).",
        "- Confidences stated: "
        + ", ".join(
            str(c)
            for c in sorted({_confidence(o["confidence"], "observation") for o in observations})
        )
        + ".",
        "",
        "| Field | Repositories with an observation | Left unstated (unknown) |",
        "|---|---|---|",
        *(
            (
                f"| `{name}` | {count} | {len(requests) - count} |"
                for name, count in per_field.items()
                if name not in COMPUTED_FIELDS
            )
        ),
        "",
        (
            "The computed fields are never observed: only a rule of the cartridge derives them. "
            "They are: " + ", ".join(f"`{name}`" for name in COMPUTED_FIELDS) + "."
        ),
        "",
        "## Missing evidence, ranked by inference unlock",
        "",
        (
            "Per repository, the observable premises no source stated, ranked by EIE's "
            "canonical inference-unlock credit: 1.0 for each cartridge rule the premise "
            "solely blocks (its output still unknown, every other condition field present; "
            "the same credit `inference_bridge_adapter` computes at converge time). The "
            "fields named after each premise are the distinct computed fields supplying "
            "it could unlock, cascade included. This is acquisition guidance for the next "
            "packet, not a value: an unstated premise stays unknown in the answer and is "
            "never counted as zero."
        ),
        "",
    ]
    for request in requests:
        repository_id = str(request["entity"]["id"])
        unlocks = _premise_unlocks(_stated(request))
        if not unlocks:
            lines.append(f"- `{repository_id}`: no missing premise unlocks a derivation.")
            continue
        ranked = sorted(unlocks.items(), key=lambda item: (-item[1][0], item[0]))
        for field, (credit, outputs) in ranked:
            lines.append(
                f"- `{repository_id}`: `{field}` would unlock "
                + ", ".join(f"`{name}`" for name in outputs)
                + f" (unlock credit {credit:g})."
            )
    lines += [
        "",
        "## Not expressible, and why",
        "",
        (
            f"- **{len(batches['capabilities'])} Capability rows and the individual "
            f"{len(batches['provides'])} PROVIDES and {len(batches['depends-on'])} DEPENDS_ON edges.** "
            "The cartridge declares one node and EIE evaluates scalar fields of one entity. Relations "
            "and traversal are CEG's. Only per-repository counts and kinds are carried."
        ),
        (
            "- **A zero.** A repository with no lowered edge of a kind gets no observation for that "
            "field, so it stays unknown. A packet that carries no edge does not say there is none."
        ),
        (
            "- **`publication_run_id`, `observed_at`, `source_class`, `record_ref` as fields.** They "
            "are provenance of a value, carried in `source_ref` and `observed_at`, not values of the "
            "repository."
        ),
        (
            "- **Withdrawal.** The lowering emitted none, and this producer refuses a manifest that "
            "does."
        ),
        (
            "- **A graph write, by this run.** The producer writes requests and sends nothing. The "
            "cartridge declares `revision_provenance` and `packet_id_provenance`, as CEG's pack does, "
            "so a converge on these requests may sync those two values labelled `observed`. No such "
            "sync to CEG has been run. The counts, the kinds and the computed fields are not CEG "
            "properties and are never sent."
        ),
        "",
    ]
    return "\n".join(lines)


def generated(evidence_dir: Path) -> dict[str, str]:
    evidence = load_evidence(evidence_dir)
    requests = build_requests(evidence)
    return {
        REQUESTS_FILE: render_requests(requests),
        RECEIPT_FILE: render_receipt(evidence, requests),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--evidence", type=Path, required=True, help="directory of the three files")
    parser.add_argument("--out", type=Path, required=True, help="directory to write or check")
    parser.add_argument(
        "--check", action="store_true", help="fail when --out differs; write nothing"
    )
    args = parser.parse_args(argv)
    try:
        files = generated(args.evidence)
    except (EvidenceError, OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    if args.check:
        stale = [
            name
            for name, text in files.items()
            if not (args.out / name).is_file()
            or (args.out / name).read_text(encoding="utf-8") != text
        ]
        for name in stale:
            print(f"stale: {args.out / name}", file=sys.stderr)
        return 1 if stale else 0
    args.out.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (args.out / name).write_text(text, encoding="utf-8")
    print(json.dumps({name: sha256(text.encode()) for name, text in files.items()}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

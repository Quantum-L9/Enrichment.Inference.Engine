#!/usr/bin/env python3
"""gate_loop real-process rail orchestrator (TEST_ONLY), lane PROOF.

The orchestrator runs on the host. Every packet goes through Gate, sent either
by the driver container (``scripts/drive.sh``) or by a node's own egress. The
host reads state back from the stores the nodes own: Neo4j through
``cypher-shell`` in the neo4j container, and EIE Postgres through ``psql`` in
the eie-postgres container. An ack is never trusted until it has been read
back. Between steps the host restarts and stops processes to drive the fault
rail.

    python3 rail.py run [--profile ed25519|hmac] [--cases isolation,policy,...] [--no-boot]

Every case writes one evidence record, with a verdict of PASS, FAIL, NOT_RUN,
NOT_APPLICABLE or BLOCKED and a stated reason.

A case records PASS only when all of these hold:

* the assertion was observed in this run;
* every probe it depends on actually completed: a probe or query error is
  NOT_RUN, never an empty result;
* the *running* stack signs with ed25519, checked from the containers'
  environment rather than from the ``--profile`` label.

Under the diagnostic HMAC profile, a case that would pass records
DIAGNOSTIC_OK. That is never PASS (verdict protocol, class D).

Evidence is redacted before it is written. A raw subprocess exception is
never recorded, because one can carry command arguments.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
EIE_ROOT = HERE.parents[2]
STATE = Path(os.environ.get("GL_STATE_DIR", "/root/l9e2e/gate_loop"))
ENV_FILE = Path(os.environ.get("GL_ENV_FILE", STATE / "run.env"))
OBSERVED_PROFILE: dict[str, str] = {}
# Set by main() from the running containers; probes that start a container use these image ids.
RELEASE_SET: dict = {}


# ───────────────────────────── plumbing ─────────────────────────────


class ProbeError(RuntimeError):
    """A probe did not complete. The case must record NOT_RUN, never a result."""


class ProbeTimeoutError(ProbeError):
    """A probe ran out of its time budget (sh's own timeout), as opposed to failing."""


class StackUnusableError(ProbeError):
    """A case could not put the stack back (a container or registration it changed is not restored).

    Every later case would run against a modified stack, so the run stops: this case and every
    remaining one are NOT_RUN and the process exits non-zero.
    """


def env() -> dict[str, str]:
    out = {}
    for line in ENV_FILE.read_text().splitlines():
        k, _, v = line.partition("=")
        out[k] = v.strip("'")
    return out


def secrets_() -> list[str]:
    try:
        e = env()
    except OSError:
        return []
    keys = [k for k in e if k.startswith(("GL_PRIV_", "GL_HMAC_")) and not k.endswith("_JSON")]
    keys += ["GL_ADMIN_TOKEN", "GL_NEO4J_SECRET", "GL_PG_SECRET"]
    return [e[k] for k in keys if k in e and len(e[k]) > 8]


def redact(text: str) -> str:
    for s in secrets_():
        text = text.replace(s, "[REDACTED]")
    return text


SH_TIMEOUT_RC = 124
SH_TIMEOUT_MARK = "timed out after"


def sh(
    cmd: list[str], *, timeout: float = 600, extra_env: dict | None = None
) -> subprocess.CompletedProcess:
    """Run a command. A timeout returns rc 124 and a message that names no argument."""
    e = {**os.environ, **(extra_env or {})}
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=e)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(
            cmd[:1], SH_TIMEOUT_RC, "", f"{cmd[0]}: {SH_TIMEOUT_MARK} {timeout:g}s"
        )


def rail(*args: str, extra_env: dict | None = None) -> subprocess.CompletedProcess:
    return sh(["bash", str(HERE / "scripts/rail.sh"), *args], extra_env=extra_env, timeout=1200)


def drive(scenario: str, args: dict | None = None) -> dict:
    r = sh(["bash", str(HERE / "scripts/drive.sh"), scenario, json.dumps(args or {})], timeout=600)
    if r.returncode != 0:
        return {
            "driver_error": f"launcher rc {r.returncode}: {redact(r.stderr or r.stdout)[-600:]}"
        }
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        return {"driver_error": redact(r.stderr or r.stdout)[-600:]}


def cypher(db: str, query: str, timeout: float = 120) -> list[list[str]]:
    """Rows of a Cypher query (header dropped). Raises ProbeError when the query does not complete."""
    pw = env()["GL_NEO4J_SECRET"]
    r = sh(
        [
            "docker",
            "exec",
            "l9e2e-neo4j",
            "cypher-shell",
            "-u",
            "neo4j",
            "-p",
            pw,
            "-d",
            db,
            "--format",
            "plain",
            query,
        ],
        timeout=timeout,
    )
    if r.returncode != 0:
        msg = f"cypher on {db} failed (rc {r.returncode}): {redact(r.stderr.strip())[-300:]}"
        if r.returncode == SH_TIMEOUT_RC and SH_TIMEOUT_MARK in r.stderr:
            raise ProbeTimeoutError(msg)
        raise ProbeError(msg)
    lines = [ln for ln in r.stdout.strip().splitlines() if ln.strip()]
    return [ln.split(", ") for ln in lines[1:]]


def psql(query: str) -> list[str]:
    r = sh(
        ["docker", "exec", "l9e2e-eie-pg", "psql", "-U", "enrich", "-d", "enrich", "-Atc", query],
        timeout=120,
    )
    if r.returncode != 0:
        raise ProbeError(f"psql failed (rc {r.returncode}): {redact(r.stderr.strip())[-300:]}")
    return r.stdout.strip().splitlines()


def logs(
    container: str, since: str = "2m", grep: tuple[str, ...] = (), limit: int | None = 40
) -> list[str]:
    """Container log lines since ``since``, optionally filtered; the last ``limit`` (None: all)."""
    r = sh(["docker", "logs", container, "--since", since], timeout=60)
    if r.returncode != 0:
        raise ProbeError(
            f"docker logs {container} failed (rc {r.returncode}): {redact(r.stderr.strip())[-300:]}"
        )
    lines = (r.stdout + r.stderr).splitlines()
    lines = [ln for ln in lines if "otel" not in ln and "opentelemetry" not in ln]
    if grep:
        lines = [ln for ln in lines if any(g in ln for g in grep)]
    if limit is not None:
        lines = lines[-limit:]
    return [redact(ln) for ln in lines]


def gate_events(since: str, action: str) -> list[dict]:
    """Gate's structured ingress/completion events for one action since a docker-logs timestamp."""
    out = []
    for ln in logs("l9e2e-gate", since, (f'"action": "{action}"',), limit=None):
        try:
            ev = json.loads(ln)
        except ValueError:
            continue
        if ev.get("event") in ("gate.ingress", "gate.completed", "gate.failure"):
            out.append(
                {
                    k: ev.get(k)
                    for k in (
                        "event",
                        "action",
                        "source_node",
                        "origin_kind",
                        "generation",
                        "hop_count",
                        "request_id",
                        "root_id",
                        "packet_id",
                        "error_type",
                        "error_message",
                    )
                }
            )
    return out


def gate_events_for(since: str, packet_id: str) -> list[dict]:
    """Gate's structured events for one request (exact correlation, not a time window).

    Ingress and failure events carry the request's packet_id. completed and cached events carry the
    response's packet_id and the request's root_id, so a request is matched on either field.
    """
    keys = ("event", "action", "request_id", "packet_id", "root_id", "error_type", "error_message")
    out = []
    for ln in logs("l9e2e-gate", since, (packet_id,)):
        try:
            ev = json.loads(ln)
        except ValueError:
            continue
        if ev.get("event") and packet_id in (ev.get("packet_id"), ev.get("root_id")):
            out.append({k: ev.get(k) for k in keys})
    return out


def ready_once(max_s: float) -> dict:
    r = sh(
        [
            "curl",
            "-sS",
            "--noproxy",
            "*",
            "--max-time",
            str(max(1, int(max_s))),
            "http://127.0.0.1:19000/v1/ready",
        ],
        timeout=int(max_s) + 5,
    )
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {"raw": r.stdout[:200], "rc": r.returncode}


def wait_ready(timeout: int = 420) -> dict:
    """Poll readiness against a monotonic deadline; no single probe outlives the budget."""
    t0 = time.monotonic()
    deadline = t0 + timeout
    last: dict = {}
    while (left := deadline - time.monotonic()) > 0:
        last = ready_once(min(10.0, left))
        if last.get("ready") is True:
            return {"ready": True, "waited_s": round(time.monotonic() - t0, 1)}
        time.sleep(min(5.0, max(0.0, deadline - time.monotonic())))
    return {
        "ready": False,
        "waited_s": round(time.monotonic() - t0, 1),
        "last": last.get("problems", last),
    }


def registry_raw() -> dict | None:
    """Gate's registry as returned (node name -> registration), or None when it cannot be read."""
    tok = env()["GL_ADMIN_TOKEN"]
    r = sh(
        [
            "curl",
            "-sS",
            "--noproxy",
            "*",
            "--max-time",
            "10",
            "-H",
            f"X-Admin-Token: {tok}",
            "http://127.0.0.1:19000/v1/registry",
        ],
        timeout=20,
    )
    try:
        d = json.loads(r.stdout)
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def registry() -> dict:
    d = registry_raw()
    if d is None:
        return {"unavailable": True}
    return {k: sorted(v.get("supported_actions", [])) for k, v in d.items()}


def registry_url(node: str) -> str | None:
    d = registry_raw() or {}
    return (d.get(node) or {}).get("internal_url")


def stamp() -> str:
    """A docker-logs --since value meaning 'from now on'."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def running_signing() -> dict:
    """The signing algorithm each container was started with, or NOT_RUNNING / UNAVAILABLE."""
    out = {}
    for c in ("l9e2e-gate", "l9e2e-eie", "l9e2e-ceg"):
        r = sh(
            [
                "docker",
                "inspect",
                c,
                "--format",
                "running={{.State.Running}}\n{{range .Config.Env}}{{println .}}{{end}}",
            ],
            timeout=30,
        )
        lines = r.stdout.splitlines()
        alg = next(
            (ln.split("=", 1)[1] for ln in lines if ln.startswith("L9_SIGNING_ALGORITHM=")),
            None,
        )
        if r.returncode != 0 or not alg:
            out[c] = "UNAVAILABLE"
        elif "running=true" not in lines:
            out[c] = "NOT_RUNNING"
        else:
            out[c] = alg
    return out


# ───────────────────────────── evidence ─────────────────────────────


@dataclass
class Result:
    id: str
    slice: str
    profile: str
    assertion: str
    verdict: str
    reason: str = ""
    observed: dict = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


def verdict(ok: bool, profile: str, *, signed_claim: bool) -> str:
    """PASS only on the target profile as observed in the running containers at verdict time.

    OBSERVED_PROFILE is the startup record; every PASS re-reads the containers after the case's
    last lifecycle action, so a container that was recreated or stopped cannot inherit it.
    """
    del signed_claim  # every claim needs the observed target profile for PASS
    if not ok:
        return "FAIL"
    if profile != "ed25519" or set(OBSERVED_PROFILE.values()) != {"ed25519"}:
        return "DIAGNOSTIC_OK"
    now = running_signing()
    if set(now.values()) != {"ed25519"}:
        raise ProbeError(f"signing profile at verdict time is not ed25519 x3: {now}")
    return "PASS"


def not_run(rid: str, slc: str, p: str, assertion: str, why: str, **obs: object) -> Result:
    return Result(rid, slc, p, assertion, "NOT_RUN", reason=why, observed=dict(obs))


# The child list of each tenant's candidate node, and the edge properties that carry its identity.
CHILD_FIELD = {"plasticos": "processed_polymers", "synthneutral": "handled_kinds"}
CHILD_KEYS = {
    "plasticos": ("code", "line_id", "direction", "form"),
    "synthneutral": ("code", "slot_id", "direction"),
}
# The specs EIE loads in the rail (scripts/rail.sh copies exactly these into its domains dir).
EIE_SPECS = {
    "plasticos": EIE_ROOT / "domains" / "plasticos" / "spec.yaml",
    "synthneutral": HERE / "cartridges" / "synthneutral" / "spec.yaml",
}
CANDIDATE_NODE = {"plasticos": "Facility", "synthneutral": "Station"}
# N12: a candidate node's required non-identity properties, which every converge schema names so
# the provider echoes them from the request entity and EIE's sync row carries them. CEG's boot
# init_schema (CEG #603, D8) makes each spec-`required` property a Neo4j existence constraint;
# a Station EIE creates without `title` fails CEG's write (ConstraintValidationFailed, answered as
# ExecutionError). PlasticOS names `name` (Facility's) in its default schema the same way.
REQUIRED_SCHEMA = {"plasticos": {"name": "string"}, "synthneutral": {"title": "string"}}

_REVISION_SHA = re.compile(r"[0-9a-f]{64}")


def served_spec(tenant: str) -> dict:
    """The cartridge EIE serves for one tenant in the rail, parsed.

    scripts/rail.sh copies the directory of EIE_SPECS[tenant] into EIE's domains dir. EIE serves
    the published revision when that directory holds current.json, and spec.yaml otherwise
    (app/engines/domain_yaml_reader.py DomainYamlReader.load), so that same file is read here.
    """
    try:
        import yaml  # the repo's own dependency; the rail's host interpreter may lack it
    except ImportError as exc:
        raise ProbeError("reading the cartridge EIE serves needs PyYAML on the rail host") from exc
    path = EIE_SPECS[tenant]
    pointer = path.parent / "current.json"
    try:
        if pointer.exists():
            sha = json.loads(pointer.read_text(encoding="utf-8"))["sha256"]
            if not isinstance(sha, str) or not _REVISION_SHA.fullmatch(sha):
                raise ValueError("current.json names no sha256 revision")
            path = path.parent / "revisions" / sha / "spec.yaml"
        spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
        msg = f"cannot read the cartridge EIE serves for {tenant!r} ({path}): {type(exc).__name__}"
        raise ProbeError(msg) from exc
    if not isinstance(spec, dict):
        raise ProbeError(f"the cartridge EIE serves for {tenant!r} ({path}) is not a mapping")
    return spec


def cartridge_version(tenant: str) -> str:
    """The version of the cartridge EIE serves for one tenant.

    A converge v2 request pins it, and EIE refuses any pin but the version it loaded
    (`cartridge_pin_mismatch`, app/engines/converge_request_v2.py `_check_pin`). Read from the
    cartridge, as EIE reads it (a string, or an unquoted YAML number), so no literal can go stale.
    """
    version = served_spec(tenant).get("version")
    if isinstance(version, bool) or not isinstance(version, str | int | float) or version == "":
        raise ProbeError(f"the cartridge EIE serves for {tenant!r} declares no version")
    return str(version)


def ref_namespace(tenant: str) -> str | None:
    """The `refnamespace` the tenant's candidate-node sync endpoint declares; None when none.

    A node id on an endpoint that declares one must be the graph ref `<refnamespace>:<id>`: CEG
    refuses any other id there (engine/sync/generator.py `_ref_defect`), and EIE refuses to send
    one (app/engines/packet_router.py, outcome `id_outside_ref_namespace`). An endpoint that
    declares none takes any id. Read from the cartridge EIE serves, never restated here.
    """
    sync = served_spec(tenant).get("sync")
    endpoints = sync.get("endpoints") if isinstance(sync, dict) else None
    for endpoint in endpoints if isinstance(endpoints, list) else []:
        if isinstance(endpoint, dict) and endpoint.get("targetnode") == CANDIDATE_NODE[tenant]:
            namespace = endpoint.get("refnamespace")
            return namespace if isinstance(namespace, str) and namespace else None
    node = CANDIDATE_NODE[tenant]
    raise ProbeError(f"the cartridge EIE serves for {tenant!r} has no sync endpoint for {node}")


# PlasticOS Facility ids. The Facility endpoint declares a ref namespace (ref_namespace), so every
# Facility id the rail sends is the graph ref `<refnamespace>:<record id>` with a positive integer
# record id, as the producer (Odoo) sends it. A record id is stated in exactly one place:
#
# * the vectors (vectors/*.json, plain JSON) hold the fixed records 9001-9003, 9010 and
#   9101-9105 as whole refs; the rail reads them from there (c_match, vector_facility_id) and
#   never restates one;
# * every other record is named below and built by facility_ref / fresh_facility_ref.
#
# test_rail_graph_refs.py holds all of them to the namespace the cartridge declares.
POLICY_PROBE_RECORD = 9020  # the policy matrix's sync row (driver s_policy_matrix)
# Fresh records: a case that asserts on a row it creates takes a new record id on every run, so a
# rerun on a live stack (--no-boot) never reads an earlier run's row. Each use has its own block:
# the record id is `block * RECORD_RUN_SPAN + n`, n drawn per run. Blocks start above every fixed
# record, so no two uses share an id.
RECORD_RUN_SPAN = 10_000_000
FRESH_RECORD_BLOCK = {
    "converge": 11,  # P07 / P18
    "ceg_down": 12,  # P14
    "p17_ok_row": 13,
    "p17_wrong_type_row": 14,
    "p17_undeclared_endpoint_row": 15,
    "p19": 16,
    "feedback_noop": 17,  # P30's plasticos half
    "enrich": 18,  # IV-R1-E1
    "enrich_refused": 19,  # IV-R1-E2
    "enrich_and_sync": 20,  # IV-R1-E3
}


def facility_ref(record_id: int) -> str:
    """One PlasticOS Facility id for a record: `<refnamespace>:<record id>`.

    The namespace is the one the served cartridge declares. Were it to declare none, the id is
    unconstrained and the bare record id is used.
    """
    if isinstance(record_id, bool) or not isinstance(record_id, int) or record_id < 1:
        msg = f"a Facility record id is a positive integer, not {record_id!r}"
        raise ValueError(msg)
    namespace = ref_namespace("plasticos")
    return f"{namespace}:{record_id}" if namespace else str(record_id)


def fresh_facility_ref(use: str) -> str:
    """A Facility id no earlier run used, in the block of one use (FRESH_RECORD_BLOCK)."""
    block = FRESH_RECORD_BLOCK[use]
    return facility_ref(block * RECORD_RUN_SPAN + uuid.uuid4().int % RECORD_RUN_SPAN)


def vector_facility_id(vector_id: str) -> str:
    """The Facility id of one sync-row vector (vectors/sync_rows.json), read from the vectors."""
    vectors = json.loads((HERE / "vectors/sync_rows.json").read_text(encoding="utf-8"))["vectors"]
    for vector in vectors:
        if vector["id"] == vector_id:
            return str(vector["row"]["facility_id"])
    raise ProbeError(f"vectors/sync_rows.json holds no vector {vector_id!r}")


def child_declaration(tenant: str) -> dict:
    """The child list's own declaration from the spec EIE loads: {"type": "list", "items": {...}}.

    The enriched request names the field with this declaration (the shape #418's deterministic
    provider synthesizes by), read from the spec rather than restated, so the two cannot drift.
    """
    import yaml  # the repo's own dependency; only the enriched request needs it

    spec = yaml.safe_load(EIE_SPECS[tenant].read_text())
    for node in spec["ontology"]["nodes"]:
        if node.get("label") != CANDIDATE_NODE[tenant]:
            continue
        for prop in node.get("properties", []):
            if prop.get("name") == CHILD_FIELD[tenant]:
                return {k: prop[k] for k in ("type", "items") if k in prop}
    msg = (
        f"{CHILD_FIELD[tenant]} is not declared on {CANDIDATE_NODE[tenant]} in {EIE_SPECS[tenant]}"
    )
    raise ProbeError(msg)


def child_edges(tenant: str, entity_id: str) -> list[dict]:
    """The typed child edges CEG stored for one candidate node, with the node's tenant."""
    if tenant == "plasticos":
        q = (
            f"MATCH (n:Facility {{facility_id:'{entity_id}'}})-[r:PROCESSES]->(c:PolymerFamily) "
            "RETURN n._tenant, c.code, r.line_id, r.direction, r.form"
        )
    else:
        q = (
            f"MATCH (n:Station {{station_id:'{entity_id}'}})-[r:HANDLES]->(c:Kind) "
            "RETURN n._tenant, c.code, r.slot_id, r.direction"
        )
    keys = ("tenant", *CHILD_KEYS[tenant])
    return [
        {k: (None if v == "NULL" else v.strip('"')) for k, v in zip(keys, row, strict=False)}
        for row in cypher(tenant, q)
    ]


def enriched_children_on_graph(
    tenant: str, enriched: object, edges: list[dict]
) -> tuple[bool, list[str]]:
    """Every child the provider supplied is a typed edge with its identity, under the same tenant.

    Returns the verdict and the defects found, so a FAIL names what was missing.
    """
    keys = CHILD_KEYS[tenant]
    defects: list[str] = []
    if not isinstance(enriched, list) or not enriched:
        return False, [f"converge answer has no enriched {CHILD_FIELD[tenant]} list"]
    for item in enriched:
        if not isinstance(item, dict):
            defects.append(f"enriched {CHILD_FIELD[tenant]} entry is not a map: {item!r:.80}")
            continue
        want = {k: (None if item.get(k) is None else str(item.get(k))) for k in keys}
        if not any(all(e.get(k) == want[k] for k in keys) for e in edges):
            defects.append(f"no typed edge for {want}")
    wrong_tenant = sorted({str(e.get("tenant")) for e in edges if e.get("tenant") != tenant})
    if wrong_tenant:
        defects.append(f"edges under another tenant: {wrong_tenant}")
    return not defects, defects


def converge_payload(
    entity_id: str,
    tenant: str = "plasticos",
    idem: str | None = None,
    extra: dict | None = None,
    schema: dict | None = None,
    enrich_children: bool = False,
) -> dict:
    ent: dict = {
        "id": entity_id,
        "facility_id": entity_id,
        "name": f"TEST_ONLY {entity_id}",
        "contamination_tolerance": 5.0,
        "processed_polymers": [
            {"code": "HDPE", "line_id": f"{entity_id}-l1", "direction": "in", "form": "Regrind"}
        ],
    }
    if tenant == "synthneutral":
        ent = {
            "id": entity_id,
            "station_id": entity_id,
            "title": f"TEST_ONLY {entity_id}",
            "max_load": 40.0,
            "handled_kinds": [{"code": "K1", "slot_id": f"{entity_id}-s1", "direction": "in"}],
        }
    ent.update(extra or {})
    child = CHILD_FIELD[tenant]
    if enrich_children:
        # The enriched path (operator ruling 2026-11-24): the request omits the child list and the
        # schema names it, so the provider supplies it and EIE's sync row carries it.
        ent.pop(child, None)
    key = idem or f"gl:converge:{tenant}:{entity_id}:{uuid.uuid4().hex[:8]}"
    default_schema = (
        {**REQUIRED_SCHEMA["plasticos"], "capacity_tons_month": "float", "tier": "string"}
        if tenant == "plasticos"
        else {**REQUIRED_SCHEMA["synthneutral"], "band": "string"}
    )
    req_schema = dict(schema or default_schema)
    if enrich_children:
        req_schema[child] = child_declaration(tenant)
    return {
        "action": "converge",
        "tenant": tenant,
        "key_id": "odoo-gl",
        "idempotency_key": key,
        "payload": {
            "entity": ent,
            "entity_id": entity_id,
            "object_type": tenant,
            "domain": tenant,
            "node_label": "Facility" if tenant == "plasticos" else "Station",
            "objective": "TEST_ONLY gate_loop",
            "kb_context": tenant,
            "schema": req_schema,
            "max_variations": 2,
            "consensus_threshold": 0.8,
            "idempotency_key": key,
        },
    }


def node_acked(r: dict, tenant: str, entity_type: str, n: int) -> bool:
    """GRAPH_ACKNOWLEDGED for a node endpoint (CTO disposition of F-A1-01).

    The response came from the graph worker for the right tenant, carries
    status success, echoes the entity_type, reports synced_count == len(batch)
    and carries no rejected_count other than 0. created + replayed == requested
    applies to relationship endpoints only.
    """
    resp, pl = r.get("response") or {}, r.get("payload") or {}
    return (
        resp.get("source_node") == "graph"
        and resp.get("tenant") == tenant
        and pl.get("status") == "success"
        and pl.get("entity_type") == entity_type
        and pl.get("synced_count") == n
        and pl.get("rejected_count") in (None, 0)
    )


def ceg_refused(r: dict, error: str) -> bool:
    """CEG received the packet and answered a typed refusal (a Gate-signed `failure` from graph)."""
    resp, pl = r.get("response") or {}, r.get("payload") or {}
    return (
        r.get("ok") is True
        and r.get("gate_signature_valid") is True
        and resp.get("source_node") == "graph"
        and resp.get("packet_type") == "failure"
        and pl.get("error") == error
    )


def facility(db: str, fid: str, timeout: float = 120) -> dict:
    """Facility read-back. valueType() is a Neo4j 5 built-in (no APOC). Raises ProbeError on query failure."""
    rows = cypher(
        db,
        f"MATCH (f:Facility {{facility_id:'{fid}'}}) "
        "OPTIONAL MATCH (f)-[r:PROCESSES]->(p:PolymerFamily) "
        "RETURN f.facility_id, f.name, f.contamination_tolerance, p.code, r.line_id, r.direction, "
        "r.form, valueType(f.processed_polymers)",
        timeout=timeout,
    )
    return {"rows": rows, "facility_count": len({r[0] for r in rows if r and r[0] != "NULL"})}


# ───────────────────────────── cases ─────────────────────────────


def c_isolation(p: str) -> list[Result]:
    a = "no direct peer path: workers cannot resolve each other; the driver reaches Gate and only Gate"
    iso = drive("isolation")
    gate_ok = str(iso.get("gate", "")).count(".") == 3
    peers = {
        h: str(iso.get(h, "")) for h in ("enrichment-engine", "graph", "neo4j", "eie-postgres")
    }
    probes = {
        "eie->graph": sh(
            ["docker", "exec", "l9e2e-eie", "getent", "hosts", "graph"], timeout=30
        ).returncode,
        "ceg->eie": sh(
            ["docker", "exec", "l9e2e-ceg", "getent", "hosts", "enrichment-engine"], timeout=30
        ).returncode,
    }
    obs = {"driver": iso, "getent_rc": probes}
    # getent: rc 2 = key not found (a completed negative lookup); anything else is a probe error.
    if not gate_ok or any(rc not in (0, 2) for rc in probes.values()) or "driver_error" in iso:
        return [
            not_run(
                "P03",
                "A8",
                p,
                a,
                "a probe did not complete (Gate unresolved, or getent rc not in {0,2})",
                **obs,
            )
        ]
    ok = all(v.startswith("unresolvable") for v in peers.values()) and all(
        rc == 2 for rc in probes.values()
    )
    return [
        Result(
            "P03",
            "A8",
            p,
            a,
            verdict(ok, p, signed_claim=False),
            observed=obs,
            reason="topology witness only; source-level absence of raw peer HTTP is EIE-W/CEG-W's P03 share",
        )
    ]


def c_policy(p: str) -> list[Result]:
    a = (
        "worker score refused by the kind rule; worker health-assess only from enrichment-engine (operator "
        "consumer allowed by its policy); graph-inference-result only from graph; refusals before execution"
    )
    # The driver holds no Facility id of its own: its score candidate is the first match fixture
    # (read from the vectors) and its sync row is the policy-probe record.
    m = drive(
        "policy_matrix",
        {
            "score_candidate_id": vector_facility_id("PX-POS-01"),
            "sync_probe_facility_id": facility_ref(POLICY_PROBE_RECORD),
        },
    )
    cells = {(c["key_id"], c["action"]): c for c in m.get("cells", [])}
    if len(cells) != 20:
        return [not_run("P10", "A7", p, a, "policy matrix incomplete", matrix=m)]

    def msg(k: str, act: str) -> str:
        return str(((cells[(k, act)].get("body") or {}).get("detail") or {}).get("message", ""))

    def kind_refused(k: str, act: str) -> bool:
        return cells[(k, act)]["http_status"] == 403 and "operator-only" in msg(k, act)

    def policy_refused(k: str, act: str) -> bool:
        return cells[(k, act)]["http_status"] == 403 and "not permitted to invoke" in msg(k, act)

    def reached(k: str, act: str, worker: str) -> bool:
        """A response packet came back and its source is the expected worker (a typed failure counts)."""
        c = cells[(k, act)]
        return c.get("reached_worker") is True and c.get("response_source") == worker

    checks = {
        "eie worker score: kind rule": kind_refused("eie-gl", "score"),
        "ceg worker score: kind rule": kind_refused("ceg-gl", "score"),
        "ceg worker health-assess: kind rule": kind_refused("ceg-gl", "health-assess"),
        "eie worker health-assess: reaches graph": reached("eie-gl", "health-assess", "graph"),
        "operator consumer health-assess: reaches graph (WORKER_ORIGINATED applies to workers only)": reached(
            "op-gl", "health-assess", "graph"
        ),
        "odoo consumer health-assess: refused by its policy": policy_refused(
            "odoo-gl", "health-assess"
        ),
        "ceg worker graph-inference-result: reaches enrichment-engine": reached(
            "ceg-gl", "graph-inference-result", "enrichment-engine"
        ),
        "eie worker graph-inference-result: refused": policy_refused(
            "eie-gl", "graph-inference-result"
        ),
    }
    failed = [k for k, v in checks.items() if not v]
    return [
        Result(
            "P10",
            "A7",
            p,
            a,
            verdict(not failed, p, signed_claim=True),
            observed={"checks": checks, "cells": m["cells"]},
            reason="failed: " + "; ".join(failed) if failed else "",
        )
    ]


def c_negatives(p: str) -> list[Result]:
    since = stamp()
    n = drive("negatives")
    if "driver_error" in n:
        return [
            not_run("P11", "A7", p, "negatives", "driver did not complete", driver=n),
            not_run("P13", "A7", p, "replay/deadline", "driver did not complete", driver=n),
        ]
    st = {k: v.get("http_status") for k, v in n.items() if isinstance(v, dict)}
    expect11 = {
        "unknown_action": (403, 404),
        "wrong_tenant": (403,),
        "unsigned": (400,),
        "unknown_key_rogue": (400,),
        "corrupted_signature": (400,),
        "key_claims_other_node": (403,),
        "consumer_claims_registered_node_name": (403,),
        "hmac_downgrade_with_random_secret": (400,),
        "hmac_downgrade_with_public_key": (400, 403),
    }
    failed11 = [
        f"{k}={st.get(k)} (expected {v})" for k, v in expect11.items() if st.get(k) not in v
    ]
    base = n.get("baseline_valid") or {}
    control_ok = (
        base.get("http_status") == 200
        and base.get("gate_signature_valid") is True
        and (base.get("payload") or {}).get("status") == "success"
    )
    first, second = n.get("replay_first") or {}, n.get("replay_second_same_packet_id") or {}
    qid1 = (first.get("payload") or {}).get("query_id")
    rpid = str(n.get("replay_packet_id") or "")
    replay_events = gate_events_for(since, rpid) if rpid else []
    dispatched = [e for e in replay_events if e["event"] == "gate.completed"]
    cached = [e for e in replay_events if e["event"] == "gate.cached"]
    resp1 = (first.get("response") or {}).get("packet_id")
    resp2 = (second.get("response") or {}).get("packet_id")
    s2 = st.get("replay_second_same_packet_id")
    if s2 == 400:
        replay_outcome = "refused"
    elif (
        s2 == 200
        and second.get("payload") == first.get("payload")
        and resp1 is not None
        and resp1 == resp2
        and len(dispatched) == 1
        and len(cached) == 1
        and cached[0]["packet_id"] == resp1
    ):
        # Gate executed the packet id once (one gate.completed) and answered the replay from its
        # cache (gate.cached) with the same response packet: no second execution.
        replay_outcome = "cache_hit"
    else:
        replay_outcome = "unproven"
    checks13 = {
        "first execution succeeded with a query_id": st.get("replay_first") == 200 and bool(qid1),
        "same packet id: replay refused, or an identical answer with a single Gate dispatch": (
            replay_outcome in ("refused", "cache_hit")
        ),
        "expired deadline refused": st.get("expired_deadline") == 400,
    }
    failed13 = [k for k, v in checks13.items() if not v]
    r11 = Result(
        "P11",
        "A7",
        p,
        "unknown action, wrong tenant, forgery, unsigned and HMAC downgrade all fail closed",
        verdict(not failed11, p, signed_claim=True),
        observed={
            "http_status": st,
            "detail": {k: v.get("body") for k, v in n.items() if isinstance(v, dict)},
        },
        reason="failed: " + "; ".join(failed11) if failed11 else "",
    )
    if st.get("hmac_downgrade_with_public_key") == 200:
        others = [f for f in failed11 if not f.startswith("hmac_downgrade_with_public_key")]
        r11.verdict = "BLOCKED"
        r11.reason = (
            "hmac_downgrade_with_public_key accepted (F-A7-03, owner Gate_SDK: the verifier honours the "
            "packet-declared algorithm)" + ("; also failed: " + "; ".join(others) if others else "")
        )
    r13 = Result(
        "P13",
        "A7",
        p,
        "a replayed packet id adds no effect; an expired deadline is refused",
        verdict(not failed13, p, signed_claim=True),
        observed={
            "http_status": st,
            "checks": checks13,
            "replay_outcome": replay_outcome,
            "replay_packet_id": rpid,
            "replay_gate_events": replay_events,
        },
        reason=("failed: " + "; ".join(failed13))
        if failed13
        else {
            "refused": "Gate refused the replayed packet id (HTTP 400): no second execution",
            "cache_hit": "Gate answered the replayed packet id from its cache (gate.cached, the same "
            "response packet and payload) after a single gate.completed: no second execution",
        }[replay_outcome],
    )
    if not control_ok:
        r11 = not_run(
            "P11",
            "A7",
            p,
            r11.assertion,
            "positive control failed: the valid signed match did not return a Gate-verified success, "
            "so the denials are not evidence",
            baseline_valid=base,
            http_status=st,
        )
    return [r11, r13]


# Gate's packet log context (observability/logging.py:37-47) carries no entity field, so the rail
# cannot bind a Gate sync event to one entity. It binds each case by EIE's own graph-leg record
# for the run's unique entity id plus the CEG row, and by request_id between Gate's ingress and
# completion; Gate's events prove that a sync from EIE completed in the window, not which entity.
GATE_BINDING_LIMIT = (
    "Gate's sync events carry no entity field (observability/logging.py:37-47); per-entity binding "
    "is EIE's graph-leg record plus the CEG row, not Gate's events"
)


# EIE's signing-error line has no entity id, so it may belong to another converge in the window.
EGRESS_SIGNING_UNCORRELATED = (
    "EIE logged 'signature required but not present' for a graph sync in this window while this "
    "entity's graph leg resolved unsynced; the line carries no entity id, so it is not attributed "
    "to this entity (F-A1-04 not asserted)"
)


def typed_child_reason(
    ok: bool, stored: bool, sync_via_gate: bool, not_stringified: bool, edge_defects: list[str]
) -> str:
    """The P18/P05 reason: what failed, always followed by the Gate entity-binding limit."""
    if ok:
        return GATE_BINDING_LIMIT
    parts = []
    if not stored:
        parts.append("no row reached CEG")
    if not sync_via_gate:
        parts.append("sync not observed through Gate")
    if not not_stringified:
        parts.append("the child list is stored as a node property (stringified map)")
    parts.extend(edge_defects)
    return "; ".join([*parts, GATE_BINDING_LIMIT])


def graph_return_targets(entity_id: str) -> list[dict]:
    """EIE's durable graph-return targets for one synthneutral entity (retained -> consuming -> consumed)."""
    rows = psql(
        "select state, coalesce(consumed_by, ''), coalesce(outcome, ''), created_at "
        "from graph_return_targets "
        f"where tenant_id='synthneutral' and entity_id='{entity_id}' order by created_at"
    )
    out = []
    for row in rows:
        state, consumed_by, outcome, created_at = (row.split("|") + ["", "", "", ""])[:4]
        out.append(
            {
                "state": state,
                "consumed_by": consumed_by,
                "outcome": outcome,
                "created_at": created_at,
            }
        )
    return out


def graph_leg_outcomes(eie_log: list[str], entity_id: str) -> list[bool]:
    """The synced flag of every side_effects_graph_leg_resolved record EIE logged for this entity."""
    out = []
    for line in eie_log:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if (
            isinstance(rec, dict)
            and rec.get("event") == "side_effects_graph_leg_resolved"
            and rec.get("entity_id") == entity_id
        ):
            out.append(rec.get("synced") is True)
    return out


def graph_leg_synced(eie_log: list[str], entity_id: str) -> bool:
    """EIE recorded its graph leg for this entity as synced (side_effects_graph_leg_resolved)."""
    return True in graph_leg_outcomes(eie_log, entity_id)


def c_converge_sync(p: str, tenant: str = "plasticos") -> list[Result]:
    """P07 / P18 / P05: consumer converge -> EIE durable -> EIE's own egress sync via Gate -> CEG -> Neo4j."""
    # A Facility id is a graph ref in the namespace its endpoint declares; the synthneutral
    # Station endpoint declares none, so its id is unconstrained.
    eid = (
        fresh_facility_ref("converge")
        if tenant == "plasticos"
        else f"gl-{tenant[:4]}-{uuid.uuid4().hex[:6]}"
    )
    since = stamp()
    r = drive("execute", converge_payload(eid, tenant, enrich_children=True))
    time.sleep(8)
    ids = ("P07", "P18") if tenant == "plasticos" else ("P05",)
    try:
        persisted = psql(f"select count(*) from enrichment_results where entity_id='{eid}'")
        if tenant == "plasticos":
            g = facility(tenant, eid)
            stored = g["facility_count"] == 1
            not_stringified = bool(g["rows"]) and all(
                row[7] in ("NULL", '"NULL"') for row in g["rows"]
            )
        else:
            rows = cypher(
                tenant,
                f"MATCH (s:Station {{station_id:'{eid}'}}) "
                "RETURN s.station_id, valueType(s.handled_kinds)",
            )
            g = {"rows": rows}
            stored = any(row and row[0] == f'"{eid}"' for row in rows)
            not_stringified = bool(rows) and all(
                row[1] in ("NULL", '"NULL"') for row in rows if len(row) > 1
            )
        edges = child_edges(tenant, eid)
    except ProbeError as exc:
        return [
            not_run(i, "A8", p, "converge -> sync read-back", str(exc), entity_id=eid) for i in ids
        ]
    sync_events = gate_events(since, "sync")
    # Verdict evidence from the case start, untruncated: a probe delay or later traffic must not
    # push this entity's graph-leg record out of the window. Only the recorded excerpt is capped.
    eie_all = logs(
        "l9e2e-eie",
        since,
        ("graph_sync", "packet_route_error", "graph_leg", "side_effects"),
        limit=None,
    )
    eie_log = eie_all[-40:]
    # Bound to this converge by its entity, not by lineage: EIE starts every Gate egress as a new
    # root packet (app/engines/packet_router.py route(): "The SDK builds the root packet"), so the
    # sync never shares the converge's root_id. The binding is EIE's own graph-leg record for this
    # run's unique entity id, plus Gate's sync from EIE completed by the graph worker in this window.
    leg_synced = graph_leg_synced(eie_all, eid)
    ingress = [
        e
        for e in sync_events
        if e["event"] == "gate.ingress" and e["source_node"] == "enrichment-engine"
    ]
    completed = [
        e
        for e in sync_events
        if e["event"] == "gate.completed"
        and e["source_node"] == "graph"
        and any(e["request_id"] == i["request_id"] for i in ingress)
    ]
    resp = r.get("response") or {}
    converge_lineage = (
        resp.get("signing_key_id") == "gate-gl"
        and r.get("gate_signature_valid") is True
        and resp.get("generation", 0) >= 2
        and resp.get("causation_id") is not None
    )
    sync_via_gate = (
        leg_synced
        and bool(ingress)
        and bool(completed)
        and all((c.get("generation") or 0) >= 2 for c in completed)
    )
    # EIE's signing-error line (packet_route_error) carries no entity, request or packet id, and an
    # unsynced graph leg has other causes (a CEG refusal, for one), so the error cannot be tied to
    # this entity. It is recorded as an uncorrelated observation; it never changes the verdict.
    egress_signing_error_seen = False in graph_leg_outcomes(eie_all, eid) and any(
        "signature required but not present" in ln for ln in eie_all
    )
    state = (r.get("payload") or {}).get("state")
    enriched = ((r.get("payload") or {}).get("fields") or {}).get(CHILD_FIELD[tenant])
    typed_edges, edge_defects = enriched_children_on_graph(tenant, enriched, edges)
    obs = {
        "entity_id": eid,
        "converge": {k: r.get(k) for k in ("ok", "elapsed_s", "error", "gate_signature_valid")},
        "response": resp,
        "state": state,
        "eie_persisted_rows": persisted,
        "graph": g,
        "enriched_children": enriched,
        "child_edges": edges,
        "gate_sync_events": sync_events,
        "eie_graph_leg_synced": leg_synced,
        "eie_log": eie_log,
    }
    out: list[Result] = []
    if tenant == "plasticos":
        ok07 = stored and converge_lineage and sync_via_gate
        out.append(
            Result(
                "P07",
                "A8",
                p,
                "signed EIE->Gate->CEG sync observed at Gate (ingress from "
                "enrichment-engine, completed, child generation >= 2) and its row read back from Neo4j",
                verdict(ok07, p, signed_claim=True),
                observed=obs,
                reason=(
                    GATE_BINDING_LIMIT
                    if ok07
                    else f"sync not observed through Gate, or row not read back; {GATE_BINDING_LIMIT}"
                ),
            )
        )
        ok18 = stored and sync_via_gate and typed_edges and not_stringified
        out.append(
            Result(
                "P18",
                "A8",
                p,
                "enriched processed_polymers (requested by schema, supplied by the provider) reach "
                "CEG through Gate as typed PROCESSES edges with line identity, direction and form, "
                "under the same tenant; Facility carries no processed_polymers property",
                verdict(ok18, p, signed_claim=False),
                observed=obs,
                reason=typed_child_reason(
                    ok18, stored, sync_via_gate, not_stringified, edge_defects
                ),
            )
        )
    else:
        ok05 = state == "completed" and stored and sync_via_gate and typed_edges and not_stringified
        out.append(
            Result(
                "P05",
                "A8",
                p,
                "synthetic neutral tenant converges and syncs enriched handled_kinds via Gate as "
                "typed HANDLES edges with slot identity and direction, with no PlasticOS literal",
                verdict(ok05, p, signed_claim=False),
                observed=obs,
                reason=(f"converge state {state!r}; " if state != "completed" else "")
                + typed_child_reason(ok05, stored, sync_via_gate, not_stringified, edge_defects),
            )
        )
    if not stored and egress_signing_error_seen:
        for res in out:
            res.reason = f"{res.reason}; {EGRESS_SIGNING_UNCORRELATED}"
    return out


def _started_at(container: str) -> str:
    """The container's State.StartedAt; empty when it cannot be inspected."""
    r = sh(["docker", "inspect", container, "--format", "{{.State.StartedAt}}"], timeout=30)
    return r.stdout.strip() if r.returncode == 0 else ""


def c_ceg_down(p: str) -> list[Result]:
    """P14: EIE completes while CEG is down; durable result; the pending graph intent survives an EIE restart."""
    a = "EIE completes while CEG is down; durable result; pending graph intent recovered after EIE restart"
    eid = fresh_facility_ref("ceg_down")
    case_since = stamp()
    stop = sh(["docker", "stop", "l9e2e-ceg"], timeout=120)
    running = sh(
        ["docker", "inspect", "l9e2e-ceg", "--format", "{{.State.Running}}"], timeout=30
    ).stdout.strip()
    r: dict = {}
    try:
        if stop.returncode != 0 or running != "false":
            return [
                not_run(
                    "P14",
                    "A8",
                    p,
                    a,
                    "the CEG outage could not be established",
                    stop_rc=stop.returncode,
                    running=running,
                )
            ]
        r = drive("execute", converge_payload(eid))
        persisted = psql(f"select count(*) from enrichment_results where entity_id='{eid}'")
        absent_before = facility("plasticos", eid)["facility_count"] == 0
        eie_log = logs(
            "l9e2e-eie", "1m", ("graph_sync", "packet_route_error", "graph_leg", "side_effects")
        )
        intent_down = graph_sync_intents(eid)
        started_before = _started_at("l9e2e-eie")
        restart = sh(["docker", "restart", "l9e2e-eie"], timeout=180)
        started_after = _started_at("l9e2e-eie")
        if (
            restart.returncode != 0
            or not started_before
            or not started_after
            or started_after == started_before
        ):
            raise ProbeError(
                f"EIE restart not proven (rc {restart.returncode}, "
                f"StartedAt {started_before} -> {started_after})"
            )
    except ProbeError as exc:
        return [not_run("P14", "A8", p, a, str(exc), entity_id=eid)]
    finally:
        start = sh(["docker", "start", "l9e2e-ceg"], timeout=120)
        ready = wait_ready()
        if start.returncode != 0 or not ready.get("ready"):
            raise StackUnusableError(
                f"CEG did not come back after the outage case (start rc {start.returncode}, {ready})"
            )
    # EIE's recovery pass runs 30 s after startup and then every 30 s, and an in-flight intent is
    # held by its 60 s lease, so recovery is polled for up to 120 s rather than read once.
    try:
        g = poll_recovered_facility(eid, budget_s=120)
        intent_after = graph_sync_intents(eid)
    except ProbeError as exc:
        return [not_run("P14", "A8", p, a, str(exc), entity_id=eid)]
    # The recovery record carries only an attempted count (side_effect_coordinator.py), not the entity:
    # it is evidence that a recovery pass ran in this case's window; the graph row binds the entity.
    recovered_log = logs("l9e2e-eie", case_since, ("side_effects_graph_recovered",), limit=None)
    st = (r.get("payload") or {}).get("state")
    ok = (
        st == "completed"
        and persisted == ["1"]
        and absent_before
        and bool(intent_down)
        and g["facility_count"] == 1
    )
    return [
        Result(
            "P14",
            "A8",
            p,
            a,
            verdict(ok, p, signed_claim=False),
            observed={
                "entity_id": eid,
                "state": st,
                "elapsed_s": r.get("elapsed_s"),
                "persisted": persisted,
                "absent_while_down": absent_before,
                "eie_log_down": eie_log,
                "ready_after": ready,
                "eie_restart": {"started_before": started_before, "started_after": started_after},
                "graph_after_recovery": g,
                "graph_sync_intents_while_down": intent_down,
                "graph_sync_intents_after_recovery": intent_after,
                "eie_side_effects_graph_recovered": recovered_log,
            },
            reason="" if ok else _p14_reason(st, persisted, absent_before, g, intent_down),
        )
    ]


def poll_recovered_facility(entity_id: str, budget_s: float) -> dict:
    """Poll the graph for the entity until it appears or the budget ends.

    Every probe gets at most the remaining budget, the wait between probes never outlasts it, and a
    row read after the deadline does not count, so the reported window is the observed one. A
    probe that times out at the deadline ends the poll; any other failure, or an early timeout, raises.
    """
    deadline = time.monotonic() + budget_s
    g: dict = {"facility_count": None, "within_s": budget_s}
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            # The exact remaining budget, fractional: truncating it would time the probe out
            # before the deadline, and a floor would let it run past one.
            got = facility("plasticos", entity_id, timeout=remaining)
        except ProbeTimeoutError:
            # Only running out of the budget ends the poll; any other probe failure, at the
            # deadline or not, raises so the case records NOT_RUN rather than a verdict.
            if time.monotonic() >= deadline:
                break
            raise
        if time.monotonic() > deadline:
            break
        g = {**got, "within_s": budget_s}
        if g["facility_count"] == 1:
            break
        time.sleep(min(10.0, max(0.0, deadline - time.monotonic())))
    return g


def graph_sync_intents(entity_id: str) -> list[str]:
    """EIE's durable graph-sync intents for one entity, as 'state|attempts|lease_expires_at' rows."""
    return psql(
        "select state, attempts, lease_expires_at from graph_sync_intents "
        f"where entity_id='{entity_id}'"
    )


def _p14_reason(
    state: str | None, persisted: list[str], absent: bool, graph: dict, intents: list[str]
) -> str:
    """The P14 failure reason, from what was observed rather than a fixed string."""
    parts = []
    if state != "completed":
        parts.append(f"converge state {state!r}, not completed, while CEG was down")
    if persisted != ["1"]:
        parts.append(f"EIE durable result rows {persisted}, not exactly one")
    if not absent:
        parts.append("the row was already in the graph while CEG was down (outage not effective)")
    if not intents:
        parts.append("no graph_sync_intents row for the entity while CEG was down")
    if graph.get("facility_count") != 1:
        parts.append(
            f"graph rows within 120 s of CEG recovery and an EIE restart: "
            f"{graph.get('facility_count')}, not 1"
        )
    return "; ".join(parts)


# CEG's two-writer admission (CEG flags in compose.gate_loop.yml, since #509) refuses a
# Facility row whose target declares `line_provenance` unless the row carries the writer
# marker and every keyed line item carries the same `provenance` (CEG engine/sync/
# row_contract.py `_row_refusal`; TEST_ONLY plasticos Facility declares it). EIE stamps
# both as `enriched` on every row it sends (app/engines/sync_field_set.py `label`). A
# hand-built probe row sent with the eie-gl key must carry them too, or CEG refuses it
# `line_provenance_absent` before the behaviour the case measures is reached.
# With provenance precedence on, the Facility's declared int `sync_version` is the
# stale-write guard and is required on every row (CEG row_contract.py `version_defects`,
# `_walk_row`): a row without it is rejected whole (`SyncRowRejectedError`). A row whose
# version equals the stored one is not stale (generator.py: `row.node.sync_version <
# n.sync_version`), so a redelivery of the same version is written again idempotently.
EIE_WRITER_PROVENANCE = "enriched"
FACILITY_LINE_FIELD = "processed_polymers"
PROBE_SYNC_VERSION = 1


def eie_writer_row(row: dict) -> dict:
    """A hand-built plasticos Facility sync row stamped as EIE's writer stamps it.

    The writer marker on the row and on every line item, and an int `sync_version`
    (`PROBE_SYNC_VERSION` unless the row names its own).
    """
    out = {
        "sync_version": PROBE_SYNC_VERSION,
        **row,
        "line_provenance": EIE_WRITER_PROVENANCE,
    }
    lines = row.get(FACILITY_LINE_FIELD)
    if isinstance(lines, list):
        out[FACILITY_LINE_FIELD] = [
            {**item, "provenance": EIE_WRITER_PROVENANCE} if isinstance(item, dict) else item
            for item in lines
        ]
    return out


def c_sync_rejects(p: str) -> list[Result]:
    """P17 / P19 through Gate with the misassigned EIE key (rig): CEG ingress and write behaviour."""
    # Every row carries a valid graph ref, the undeclared-endpoint row included, so each refusal
    # below is for the reason its check names and never for an id outside the ref namespace
    # (CEG checks the namespace before the row types: engine/handlers.py `_admit_sync_batch`).
    bad_ids = [
        fresh_facility_ref("p17_ok_row"),
        fresh_facility_ref("p17_wrong_type_row"),
        fresh_facility_ref("p17_undeclared_endpoint_row"),
    ]
    bad = drive(
        "execute",
        {
            "action": "sync",
            "tenant": "plasticos",
            "key_id": "eie-gl",
            "payload": {
                "entity_type": "facilities",
                "batch": [
                    eie_writer_row({"facility_id": bad_ids[0], "name": "ok row"}),
                    eie_writer_row(
                        {"facility_id": bad_ids[1], "name": "bad row", "min_density": "0.9"}
                    ),
                ],
            },
        },
    )
    undeclared = drive(
        "execute",
        {
            "action": "sync",
            "tenant": "plasticos",
            "key_id": "eie-gl",
            "payload": {"entity_type": "no-such-endpoint", "batch": [{"facility_id": bad_ids[2]}]},
        },
    )
    fid = fresh_facility_ref("p19")
    row = eie_writer_row(
        {
            "facility_id": fid,
            "name": "dup",
            "processed_polymers": [
                {"code": "PP", "line_id": f"{fid}-l1", "direction": "in", "form": "Pellet"}
            ],
        }
    )
    acks = [
        drive(
            "execute",
            {
                "action": "sync",
                "tenant": "plasticos",
                "key_id": "eie-gl",
                "idempotency_key": f"{fid}-{i}",
                "payload": {"entity_type": "facilities", "batch": [row]},
            },
        )
        for i in (1, 2)
    ]
    try:
        id_list = ",".join(f"'{i}'" for i in bad_ids)
        partial = cypher(
            "plasticos",
            f"MATCH (f:Facility) WHERE f.facility_id IN [{id_list}] RETURN f.facility_id",
        )
        edges = cypher(
            "plasticos",
            f"MATCH (:Facility {{facility_id:'{fid}'}})-[r:PROCESSES]->"
            "(:PolymerFamily {code:'PP'}) RETURN count(r)",
        )
    except ProbeError as exc:
        return [not_run(i, "A8", p, "sync read-back", str(exc)) for i in ("P17", "P19")]
    checks17 = {
        "wrong type: CEG answered SyncRowRejectedError": ceg_refused(bad, "SyncRowRejectedError"),
        "undeclared endpoint: CEG answered ValidationError": ceg_refused(
            undeclared, "ValidationError"
        ),
        "nothing written (Neo4j read-back empty)": partial == [],
    }
    checks19 = {
        "both deliveries GRAPH_ACKNOWLEDGED": all(
            node_acked(x, "plasticos", "facilities", 1) for x in acks
        ),
        "exactly one PROCESSES edge": edges == [["1"]],
    }
    f17 = [k for k, v in checks17.items() if not v]
    f19 = [k for k, v in checks19.items() if not v]
    rig = "sent with the eie-gl key held by the driver (worker-key misassignment rig); EIE never builds such a row"
    return [
        Result(
            "P17",
            "A8",
            p,
            "CEG refuses wrong type / undeclared endpoint: whole batch, nothing written",
            verdict(not f17, p, signed_claim=False),
            observed={
                "checks": checks17,
                "wrong_type": bad,
                "undeclared": undeclared,
                "graph": partial,
            },
            reason=("failed: " + "; ".join(f17)) if f17 else rig,
        ),
        Result(
            "P19",
            "A8",
            p,
            "same relationship evidence twice: both acknowledged, no duplicate edge",
            verdict(not f19, p, signed_claim=False),
            observed={
                "checks": checks19,
                "ack1": acks[0].get("payload"),
                "ack2": acks[1].get("payload"),
                "edge_count": edges,
                "facility_id": fid,
            },
            reason=("failed: " + "; ".join(f19))
            if f19
            else "node GRAPH_ACKNOWLEDGED (F-A1-01 disposition) plus a Neo4j edge count; fresh ids per run",
        ),
    ]


def c_match(p: str) -> list[Result]:
    """P33/P34: seed the A1 fixture facilities through Gate (rig), then consumer match through Gate.

    Assertions are scoped to the facility ids this case seeds. Rows other cases wrote into the same tenant database can
    also match; they are recorded under off_fixture_candidates and never asserted on.
    """
    vec = json.loads((HERE / "vectors/sync_rows.json").read_text())
    rows = [eie_writer_row(v["row"]) for v in vec["vectors"] if v["id"].startswith("PX-POS")]
    # The fixture set is exactly what this case seeds; any other returned id (rows written by
    # other cases, e.g. converge_plasticos's Facility) is recorded, never asserted on.
    seeded = {r["facility_id"] for r in rows}
    seed = drive(
        "execute",
        {
            "action": "sync",
            "tenant": "plasticos",
            "key_id": "eie-gl",
            "idempotency_key": f"gl-match-seed-{uuid.uuid4().hex[:6]}",
            "payload": {"entity_type": "facilities", "batch": rows},
        },
    )
    res: dict = {}
    errors = []
    for mv in vec["match_vectors"]:
        if mv["tenant"] != "plasticos":
            continue
        q = {"query": mv["query"], "match_direction": mv["match_direction"], "top_n": 10}
        m = drive("execute", {"action": "match", "tenant": "plasticos", "payload": q})
        pl = m.get("payload") or {}
        if m.get("ok") is not True or pl.get("status") != "success":
            errors.append(mv["id"])
        ids = [(c.get("candidate") or {}).get("facility_id") for c in (pl.get("candidates") or [])]
        res[mv["id"]] = {
            "fixture_ids": sorted(i for i in ids if i in seeded),
            "off_fixture_candidates": sorted(str(i) for i in ids if i not in seeded),
            "expect_fixture_ids": sorted(mv["expect_ids"]),
            "status": pl.get("status"),
            "error": m.get("error"),
            "first": (pl.get("candidates") or [])[:1],
        }
    if errors or not node_acked(seed, "plasticos", "facilities", len(rows)):
        why = f"seed not acknowledged, or match did not succeed for {errors}"
        return [
            not_run(i, "A8", p, "match", why, seed=seed.get("payload"), match=res)
            for i in ("P33", "P34")
        ]
    per = {k: v["fixture_ids"] == v["expect_fixture_ids"] for k, v in res.items()}
    ok33 = per.get("PM-POS-01", False)
    ok34 = all(
        per.get(k, False)
        for k in (
            "PM-NEG-01-WRONG-POLYMER",
            "PM-NEG-02-WRONG-DIRECTION",
            "PM-NEG-03-NO-ACTIVE-SUPPLY",
            "PM-POS-01",
        )
    )
    return [
        Result(
            "P33",
            "A8",
            p,
            "valid polymer capability in the declared direction matches; hard gates before rank",
            verdict(ok33, p, signed_claim=False),
            observed={"seed_ack": seed.get("payload"), "per_vector_match": per, "match": res},
        ),
        Result(
            "P34",
            "A8",
            p,
            "wrong polymer / wrong direction / no active supply excluded; unknown tolerance "
            "eligible; known unacceptable tolerance excluded",
            verdict(ok34, p, signed_claim=False),
            observed={"per_vector_match": per, "match": res},
        ),
    ]


P23_NO_NEW_WORK = ("'unchanged'", "'same_findings'")


def p23_no_new_work(ceg_log: list[str]) -> bool:
    """CEG's evaluation of the replay decided no new work: unchanged or same_findings, never emit.

    CEG logs each evaluation's decision counts ("graph inference after sync tenant=...: {...}");
    a replay that is new work would count 'emit'.
    """
    evaluated = [ln for ln in ceg_log if "graph inference after sync" in ln]
    return (
        bool(evaluated)
        and any(any(d in ln for d in P23_NO_NEW_WORK) for ln in evaluated)
        and not any("'emit'" in ln for ln in evaluated)
    )


def p23_requirements(
    *,
    changed_converge_completed: bool,
    origin_results: int,
    origin_completed: int,
    obligation_accepted: bool,
    targets_after_intake: int,
    ceg_restarted: bool,
    replay_evaluated: bool,
    no_new_work: bool,
    replay_results: int,
    targets_after_replay: int,
    obligation_unchanged: bool,
) -> dict[str, bool]:
    """Every P23 requirement by name; P23 passes only when all hold."""
    return {
        "changed-fact converge completed": changed_converge_completed,
        "exactly one graph-inference-result from graph through Gate": origin_results == 1,
        "that result completed at Gate": origin_completed == 1,
        "CEG obligation accepted (EIE intake ack)": obligation_accepted,
        "EIE intake queued exactly one target": targets_after_intake == 1,
        "CEG restarted (StartedAt moved) and Gate ready": ceg_restarted,
        "identical replay reached CEG through Gate and was evaluated": replay_evaluated,
        "CEG decided no new work (unchanged or same_findings)": no_new_work,
        "the replay sent no graph-inference-result": replay_results == 0,
        "EIE intake gained no target": targets_after_replay == targets_after_intake,
        "obligation revisions, key and status unchanged": obligation_unchanged,
    }


GRAPH_ROUTE_PROBE = {
    "action": "health-assess",
    "tenant": "synthneutral",
    "key_id": "op-gl",
    "payload": {"subaction": "health_report"},
}
GRAPH_ROUTABLE_S = 180.0


def graph_routed(r: dict) -> bool:
    """A routed call came back from graph: Gate sent it to a node it holds healthy."""
    return r.get("ok") is True and (r.get("response") or {}).get("source_node") == "graph"


def _wait_graph_routable(budget_s: float) -> tuple[bool, list[dict]]:
    """Poll an operator health-assess through Gate until it is answered by graph again.

    Gate's /v1/ready reports the seam routable from registrations, not node health: right after a
    CEG restart it can answer ready while Gate still holds graph unhealthy and refuses every sync to
    it (NoHealthyNodeError). Only a call Gate actually routed to graph proves the route is back.
    """
    deadline = time.monotonic() + budget_s
    tries: list[dict] = []
    while True:
        r = drive("execute", GRAPH_ROUTE_PROBE)
        tries.append({k: r.get(k) for k in ("ok", "elapsed_s", "error")})
        if graph_routed(r):
            return True, tries[-5:]
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False, tries[-5:]
        time.sleep(min(5.0, remaining))


def _restart_ceg() -> dict:
    """Restart the CEG container and prove it: StartedAt moved and Gate routes to graph again.

    The route probe must reach graph before the restart, so its success afterwards means the route
    came back (ProbeError otherwise: the case is NOT_RUN, nothing is restarted). A CEG that does
    not come back leaves the stack unusable for every later case.
    """
    baseline = drive("execute", GRAPH_ROUTE_PROBE)
    if not graph_routed(baseline):
        raise ProbeError(f"graph route probe did not reach graph before the restart: {baseline}")
    before = _started_at("l9e2e-ceg")
    restart = sh(["docker", "restart", "l9e2e-ceg"], timeout=180)
    after = _started_at("l9e2e-ceg")
    ready = wait_ready()
    routable, tries = _wait_graph_routable(GRAPH_ROUTABLE_S) if ready.get("ready") else (False, [])
    if restart.returncode != 0 or not ready.get("ready") or not routable:
        raise StackUnusableError(
            f"CEG did not come back after the P23 restart (rc {restart.returncode}, {ready}, "
            f"graph routable {routable}: {tries})"
        )
    return {
        "started_before": before,
        "started_after": after,
        "restarted": bool(before) and bool(after) and before != after,
        "ready": ready,
        "graph_routable": routable,
        "route_probes": tries,
    }


def c_inference_dup(p: str) -> list[Result]:
    """P23: an unchanged replay produces nothing new, and the dedup survives a CEG restart.

    No driver-signed inference: EIE's own sync through Gate carries a Station's postal_code, CEG's
    graph-read trigger (A3) sends one graph-inference-result and EIE's intake ack makes CEG's
    obligation accepted. CEG is restarted, then an identical converge resyncs the same facts. CEG's
    durable obligation (Neo4j) must decide no new work, send nothing, and EIE must hold the same one
    target. EIE's own intake dedup of a replayed delivery is not witnessed here: CEG never resends
    an accepted finding set (unchanged / same_findings / already_in_graph), and its admin retry
    resends only pending, blocked or unconfirmed obligations, so only a driver holding CEG's key could
    deliver a replay; EIE's unit tests own that half.
    """
    a = (
        "an unchanged replay after a CEG restart produces nothing new: no graph-inference-result, "
        "no EIE target, CEG's obligation unchanged"
    )
    eid = f"sn-dup-{uuid.uuid4().hex[:6]}"
    sch = {**REQUIRED_SCHEMA["synthneutral"], "band": "string", "postal_code": "string"}
    extra = {"postal_code": P22_POSTAL_CODE}
    try:
        operator_step = ceg_init_schema("synthneutral")
        since1 = stamp()
        c1 = drive("execute", converge_payload(eid, "synthneutral", extra=extra, schema=sch))
        ob1 = _wait_obligation_settled(eid, P22_SETTLE_S)
        leg1 = wait_leg_resolved(since1, eid, P22_WITNESS_S)
        results1 = gate_events(since1, "graph-inference-result")
        n1 = graph_return_target_count("synthneutral", eid)
        c1_ids = frozenset(
            e["request_id"] for e in gate_events(since1, "sync") if e.get("request_id")
        )
    except StackUnusableError:
        raise
    except ProbeError as exc:
        return [not_run("P23", "A8", p, a, str(exc), entity_id=eid)]
    try:
        restart = _restart_ceg()
    except StackUnusableError:
        raise
    except ProbeError as exc:
        return [not_run("P23", "A8", p, a, str(exc), entity_id=eid)]
    try:
        time.sleep(1.1)
        since2 = stamp()
        c2 = drive("execute", converge_payload(eid, "synthneutral", extra=extra, schema=sch))
        syncs2, ceg_log2 = _wait_resync_evaluated(since2, P22_WITNESS_S, c1_ids, eid)
        replay_done = sync_completions(syncs2, c1_ids)
        replay_leg = graph_leg_outcomes(
            logs("l9e2e-eie", since2, ("side_effects_graph_leg_resolved",), limit=None), eid
        )
        if replay_done:
            time.sleep(P22_DELIVERY_GRACE_S)
        results2 = gate_events(since2, "graph-inference-result")
        ob2 = obligation(eid)
        n2 = graph_return_target_count("synthneutral", eid)
    except StackUnusableError:
        raise
    except ProbeError as exc:
        return [not_run("P23", "A8", p, a, str(exc), entity_id=eid)]

    def _completed(r: dict) -> bool:
        return r.get("ok") is True and (r.get("payload") or {}).get("state") == "completed"

    ingress1 = graph_ingress(results1)
    kept = ("evidence_revision", "rule_revision", "accepted_key", "status")
    req = p23_requirements(
        changed_converge_completed=_completed(c1),
        origin_results=len(ingress1),
        origin_completed=len(graph_result_completions(results1, ingress1)),
        obligation_accepted=ob1.get("status") == "accepted",
        targets_after_intake=n1,
        ceg_restarted=bool(restart["restarted"]),
        replay_evaluated=_completed(c2)
        and bool(replay_done)
        and bool(ceg_log2)
        and True in replay_leg,
        no_new_work=p23_no_new_work(ceg_log2),
        replay_results=len(graph_ingress(results2)),
        targets_after_replay=n2,
        obligation_unchanged=bool(ob2)
        and all(ob1.get(k) for k in kept[:3])
        and all(ob2.get(k) == ob1.get(k) for k in kept),
    )
    ok = all(req.values())
    obs = {
        "entity_id": eid,
        "operator_step": {"ceg_admin_init_schema": operator_step},
        "changed_fact": {
            "converge": {k: c1.get(k) for k in ("ok", "elapsed_s", "error")},
            "state": (c1.get("payload") or {}).get("state"),
            "graph_leg_synced": leg1,
            "gate_graph_inference_results": results1,
            "obligation": ob1,
            "eie_targets": n1,
        },
        "ceg_restart": restart,
        "replay": {
            "converge": {k: c2.get(k) for k in ("ok", "elapsed_s", "error")},
            "state": (c2.get("payload") or {}).get("state"),
            "gate_sync_events": syncs2,
            "graph_leg_synced": replay_leg,
            "gate_graph_inference_results": results2,
            "obligation": ob2,
            "eie_targets": n2,
            "ceg_log": ceg_log2[-20:],
        },
        "unwitnessed": (
            "EIE intake dedup of a replayed delivery: CEG never resends an accepted finding set and "
            "its admin retry covers only pending/blocked/unconfirmed obligations, so a replayed "
            "delivery needs a driver holding CEG's key; EIE's unit tests own that half"
        ),
        "requirements": req,
    }
    return [
        Result(
            "P23",
            "A8",
            p,
            a,
            verdict(ok, p, signed_claim=True),
            observed=obs,
            reason=(
                "CEG's trigger sent one finding through Gate and EIE accepted it; after a CEG restart an "
                "identical replay through Gate was evaluated as no new work, sent nothing, added no EIE "
                "target and left the obligation unchanged. EIE's intake dedup of a replayed delivery is "
                "not witnessed (no node sync can produce one)"
            )
            if ok
            else "not observed: " + "; ".join(k for k, v in req.items() if not v),
        )
    ]


MATCH_PROBE = {
    "action": "match",
    "tenant": "plasticos",
    "payload": {
        "query": {"polymer_type": "PET", "contamination_pct": 1.0},
        "match_direction": "supply_opportunity_to_buyer_facility",
        "top_n": 1,
    },
}


def c_gate_restart(p: str) -> list[Result]:
    """P09: Gate restart. Readiness must degrade; a call during the outage fails closed; recovery by re-registration."""
    a = "Gate restart: readiness degrades truthfully, no peer fallback, recovery by live re-registration"
    started_before = _started_at("l9e2e-gate")
    restart = sh(["docker", "restart", "l9e2e-gate"], timeout=120)
    started_after = _started_at("l9e2e-gate")
    if (
        restart.returncode != 0
        or not started_before
        or not started_after
        or started_after == started_before
    ):
        return [
            not_run(
                "P09",
                "A7",
                p,
                a,
                "Gate restart not proven",
                restart_rc=restart.returncode,
                started_before=started_before,
                started_after=started_after,
            )
        ]
    time.sleep(6)
    reg0, r0 = registry(), ready_once(10)
    m = drive("execute", MATCH_PROBE)
    reg_after_call = registry()
    rec = wait_ready(timeout=420)
    obs = {
        "registry_after_restart": reg0,
        "ready_after_restart": r0,
        "call_during_outage": m,
        "registry_after_call": reg_after_call,
        "recovery": rec,
        "registry_after_recovery": registry(),
    }
    if reg0.get("unavailable") or "ready" not in r0:
        return [not_run("P09", "A7", p, a, "Gate did not answer after the restart", **obs)]
    if "driver_error" in m:
        return [not_run("P09", "A7", p, a, "the outage call returned no driver result", **obs)]
    if m.get("ok") is True and reg_after_call and not reg_after_call.get("unavailable"):
        return [
            not_run(
                "P09",
                "A7",
                p,
                a,
                "a re-registration landed before the outage call (race): inconclusive",
                **obs,
            )
        ]
    ok = r0.get("ready") is False and m.get("ok") is False and rec.get("ready") is True
    return [Result("P09", "A7", p, a, verdict(ok, p, signed_claim=False), observed=obs)]


def _verify_restored_graph() -> dict:
    """Stop the run unless l9e2e-ceg runs the startup-verified image and the pinned SDK; return digests."""
    digests = sdk_digests()
    pinned = (RELEASE_SET.get("sdk_pin") or {}).get("expected")
    graph_image = sh(["docker", "inspect", "l9e2e-ceg", "--format", "{{.Image}}"], timeout=30)
    verified_image = ((RELEASE_SET.get("images") or {}).get("l9e2e-ceg") or {}).get("image_id")
    if (
        not pinned
        or not verified_image
        or graph_image.returncode != 0
        or graph_image.stdout.strip() != verified_image
        or digests.get("l9e2e-ceg") != pinned
    ):
        raise StackUnusableError(
            "restored graph worker is not the verified image/SDK "
            f"(image {graph_image.stdout.strip()[:19]} vs {str(verified_image)[:19]}, "
            f"sdk {digests.get('l9e2e-ceg')})"
        )
    return digests


def _restore_trusted_graph() -> tuple[dict, dict]:
    """Recreate the trusted graph worker and verify it; any failure here stops the run.

    Runs on every exit of c_rogue_signer, including a setup or probe error: later cases may run only
    on the image (and so the SDK) verified at startup, and the recreation resolves the service from its
    tag. An exception while restoring or verifying (docker unavailable, timeout) means provenance
    cannot be established, so it becomes StackUnusableError too.
    """
    try:
        back = rail("compose", "up", "-d", "--no-deps", "--force-recreate", "graph")
        rec = wait_ready()
        if back.returncode != 0 or not rec.get("ready"):
            raise StackUnusableError(
                f"trusted graph worker not restored after the rogue-signer case (rc {back.returncode}, {rec})"
            )
        return rec, _verify_restored_graph()
    except StackUnusableError:
        raise
    except Exception as exc:
        msg = f"graph worker restoration could not be verified ({type(exc).__name__})"
        raise StackUnusableError(msg) from exc


def c_rogue_signer(p: str) -> list[Result]:
    """P12: a worker response signed by a key Gate does not trust is refused; SDK code digest identical."""
    a = "SDK lock mismatch blocked AND untrusted response signer refused"
    m: dict = {}
    events: list[dict] = []
    try:
        setup = rail(
            "compose",
            "up",
            "-d",
            "--no-deps",
            "--force-recreate",
            "graph",
            extra_env={"GL_ROGUE_CEG": "1"},
        )
        if setup.returncode != 0:
            raise ProbeError(f"rogue graph worker could not be created (rc {setup.returncode})")
        time.sleep(25)
        since = stamp()
        m = drive("post_signed", MATCH_PROBE)
        rpid = str(m.get("request_packet_id") or "")
        events = gate_events_for(since, rpid) if rpid else []
    finally:
        rec, digests = _restore_trusted_graph()
    pinned = (RELEASE_SET.get("sdk_pin") or {}).get("expected")
    valid = [v for v in digests.values() if not v.startswith("UNAVAILABLE")]
    # Identical across processes AND equal to the release the run is judged at.
    same = len(valid) == 3 and set(valid) == {pinned}
    # Refusal tied to this request: Gate's own gate.failure for its packet id, naming the response check.
    untrusted = m.get("http_status") == 502 and any(
        e["event"] == "gate.failure"
        and e["error_type"] == "GateDispatchSecurityError"
        and "worker response failed transport validation" in str(e["error_message"])
        for e in events
    )
    if len(valid) != 3:
        sub = "NOT_RUN (SDK code digest unavailable)"
    else:
        sub = verdict(untrusted and same, p, signed_claim=True)
    # Two required assertions; one is exercised, so the case as a whole is NOT_RUN.
    return [
        not_run(
            "P12",
            "A7",
            p,
            a,
            f"signer sub-assertion {sub}; lock-mismatch sub-assertion not exercisable: every image installs "
            "the same SDK code, and building a mismatched image would mean altering an owner's lock "
            "(outside this lane)",
            unauthorized_signer_subcase=sub,
            call=m,
            gate_events_for_request=events,
            recovery=rec,
            sdk_code_digest=digests,
        )
    ]


# The 502 a MIX-ALG-01 PASS records is expected, and its cause is what the case proves.
MIX_ALG_ACCEPTED_REASON = (
    "the hmac-sha256 worker verified Gate's ed25519 dispatch and answered: Gate's failure is its own "
    "response check (GateDispatchSecurityError, worker response failed transport validation), which "
    "is reachable only after the worker accepted the dispatch. The 502 is expected: Gate binds every "
    "verifying key to one algorithm, so an hmac worker answer is outside Gate's contract. A worker "
    "refusal would be HTTP 401/403 (FAIL)"
)


def mixed_alg_outcome(http_status: object, events: list[dict]) -> str:
    """Classify one Gate->worker call made while the worker signs hmac-sha256 and Gate ed25519.

    accepted: the worker verified Gate's ed25519 dispatch and answered; Gate then refused the answer at
    its own response check (Gate binds every verifying key to one algorithm, so an hmac worker answer
    is outside its contract). refused: the worker rejected Gate's dispatch (HTTP 401/403), which is
    the Gate_SDK D-1 regression seen in 1.3.3 (every verifying key bound to the node's own algorithm;
    repaired in 1.3.4, 8e8bf37).
    """
    if http_status != 502:
        return "unproven"
    for e in events:
        if e.get("event") != "gate.failure":
            continue
        msg = str(e.get("error_message"))
        if e.get("error_type") == "WorkerHTTPError" and re.search(r"returned HTTP 40[13]", msg):
            return "refused"
        if (
            e.get("error_type") == "GateDispatchSecurityError"
            and "worker response failed transport validation" in msg
        ):
            return "accepted"
    return "unproven"


def c_mixed_alg(p: str) -> list[Result]:
    """MIX-ALG-01: a worker signing hmac-sha256 still verifies Gate's ed25519 dispatch."""
    a = "an hmac-sha256 worker verifies Gate's ed25519 dispatch (per-key algorithm, not the node's)"
    m: dict = {}
    events: list[dict] = []
    window: dict = {}
    try:
        setup = rail(
            "compose",
            "up",
            "-d",
            "--no-deps",
            "--force-recreate",
            "graph",
            extra_env={"GL_MIXED_CEG": "1"},
        )
        if setup.returncode != 0:
            raise ProbeError(f"hmac graph worker could not be created (rc {setup.returncode})")
        time.sleep(25)
        window = running_signing()
        if window.get("l9e2e-ceg") != "hmac-sha256" or window.get("l9e2e-gate") != "ed25519":
            raise ProbeError(f"mixed-algorithm window not established: {window}")
        since = stamp()
        m = drive("post_signed", MATCH_PROBE)
        rpid = str(m.get("request_packet_id") or "")
        events = gate_events_for(since, rpid) if rpid else []
    finally:
        rec, digests = _restore_trusted_graph()
    outcome = mixed_alg_outcome(m.get("http_status"), events)
    obs = {
        "signing_in_window": window,
        "call": m,
        "gate_events_for_request": events,
        "outcome": outcome,
        "recovery": rec,
        "sdk_code_digest": digests,
    }
    if outcome == "unproven":
        return [not_run("MIX-ALG-01", "A7", p, a, "outcome not tied to this request", **obs)]
    return [
        Result(
            "MIX-ALG-01",
            "A7",
            p,
            a,
            verdict(outcome == "accepted", p, signed_claim=True),
            observed=obs,
            reason=(
                MIX_ALG_ACCEPTED_REASON
                if outcome == "accepted"
                else "the hmac worker refused Gate's ed25519 dispatch (owner Gate_SDK: a peer key bound to "
                "the node's own algorithm, the D-1 regression seen in 1.3.3)"
            ),
        )
    ]


def admin_register(body: dict, overwrite: bool = True) -> dict:
    tok = env()["GL_ADMIN_TOKEN"]
    r = sh(
        [
            "curl",
            "-sS",
            "--noproxy",
            "*",
            "--max-time",
            "20",
            "-o",
            "/dev/stdout",
            "-w",
            "\n%{http_code}",
            "-X",
            "POST",
            "-H",
            f"X-Admin-Token: {tok}",
            "-H",
            "Content-Type: application/json",
            f"http://127.0.0.1:19000/v1/admin/register?overwrite={'true' if overwrite else 'false'}",
            "--data-binary",
            json.dumps(body),
        ],
        timeout=30,
    )
    body_txt, _, code = r.stdout.rpartition("\n")
    return {"http_status": int(code) if code.isdigit() else None, "body": redact(body_txt[:400])}


GRAPH_REG = {
    "internal_url": "http://graph:8000",
    "supported_actions": ["match", "sync", "outcomes", "resolve", "health-assess", "score"],
    "priority_class": "P1",
    "max_concurrent": 100,
    "health_endpoint": "/v1/health",
    "timeout_ms": 30000,
    "metadata": {"owner": "ceg", "type": "engine"},
}


# Gate refuses POST /v1/admin/register outright in an environment whose registry is static
# (staging and above): 403 with detail.code `registration_static`, before the token, body or
# registry is read (Constellation.Gate 9e4d943 constellation-gate/src/constellation_gate/api/
# main.py:211-230, config/settings.py:607-616). The rail's Gate runs staging
# (compose.gate_loop.yml), so there a registration attempt changes nothing.
REGISTRATION_STATIC = "registration_static"


def registration_refused_as_static(resp: dict) -> bool:
    """True when Gate answered an admin registration with 403 `registration_static`."""
    return resp.get("http_status") == 403 and REGISTRATION_STATIC in str(resp.get("body", ""))


def graph_registration_intact(actions: object, url: object) -> bool:
    """True when Gate's `graph` registration equals GRAPH_REG (actions and internal_url)."""
    return actions == sorted(GRAPH_REG["supported_actions"]) and url == GRAPH_REG["internal_url"]


def restore_failure(restore: dict, actions: object, read_url: Callable[[], object]) -> str | None:
    """Why the graph registration is not back to GRAPH_REG after the case, or None when it is.

    A restore answered with anything but 200/201 is accepted only when the registry still
    equals GRAPH_REG (the registration was never changed, e.g. registration is static).
    The URL is read only after the action set matched, so a wrong action set stops the run
    without depending on a second registry read, and a URL read that fails stops it too.
    """
    status = restore.get("http_status")
    if actions != sorted(GRAPH_REG["supported_actions"]):
        return f"graph registration not restored (HTTP {status}); stop using this stack"
    try:
        url = read_url()
    except Exception as exc:  # noqa: BLE001 - an unverifiable restore must stop the run
        return (
            f"graph registration could not be verified after restore (HTTP {status}, "
            f"{type(exc).__name__}); stop using this stack"
        )
    if url != GRAPH_REG["internal_url"]:
        return "graph registration restored with the wrong internal_url; stop using this stack"
    return None


def registration_verdicts(
    *,
    collision: dict,
    hijack: dict,
    hijack_left_registry_intact: bool,
    during: dict,
    events: list[dict],
    after: dict,
) -> dict[str, tuple[str, str]]:
    """The (verdict, reason) of F-A1-05 and P11-owner-collision from the case's observations.

    PASS/FAIL for P11 still goes through verdict() (profile check); this returns "COLLIDED" or
    "NOT_COLLIDED" for it unless the collision register was refused as static (NOT_RUN).
    """
    # Witness: Gate dispatched this very request to the replacement, and the worker there refused it.
    dispatched_to_replacement = during.get("http_status") == 502 and any(
        e["event"] == "gate.failure"
        and e["error_type"] == "WorkerHTTPError"
        and "worker 'graph' execute returned HTTP 403" in str(e["error_message"])
        for e in events
    )
    witnessed = (
        hijack.get("http_status") in (200, 201)
        and dispatched_to_replacement
        and after.get("ok") is True
    )
    if witnessed:
        f05 = ("WITNESSED", F_A1_05_OWNER)
    elif registration_refused_as_static(hijack) and hijack_left_registry_intact:
        f05 = (
            "MITIGATED",
            "the hijack register was refused with 403 registration_static and the graph "
            "registration is unchanged: Gate's interim fix (static registration outside "
            "local/dev/test, Constellation.Gate 9e4d943 api/main.py:211-230, "
            "config/settings.py:607-616) refuses the repoint here. Registration is still not "
            "bound to the node key; " + F_A1_05_OWNER,
        )
    else:
        f05 = ("NOT_WITNESSED", F_A1_05_OWNER)
    if registration_refused_as_static(collision):
        p11 = ("NOT_RUN", "not exercisable: registration is static in this environment")
    else:
        collided = collision.get("http_status") == 400 and "is owned by" in str(
            collision.get("body", "")
        )
        p11 = ("COLLIDED" if collided else "NOT_COLLIDED", "")
    return {"F-A1-05": f05, "P11-owner-collision": p11}


F_A1_05_OWNER = (
    "BLOCKED_WITH_EXACT_OWNER: Constellation.Gate (registration not bound to the node key; "
    "admin token compared with != in services/admin_registration_service.py:64-68, source-level)"
)


def c_registration(p: str) -> list[Result]:
    """A7 witness for F-A1-05 (registration not bound to the node key) + P11 owner collision."""
    collision = admin_register(
        {
            "gl-rogue-node": {
                **GRAPH_REG,
                "internal_url": "http://enrichment-engine:8000",
                "supported_actions": ["match"],
                "metadata": {"owner": "eie", "type": "engine"},
            }
        }
    )
    hijack: dict = {}
    during: dict = {}
    reg_hijacked: dict = {}
    url_hijacked: str | None = None
    events: list[dict] = []
    try:
        hijack = admin_register(
            {"graph": {**GRAPH_REG, "internal_url": "http://enrichment-engine:8000"}}
        )
        reg_hijacked = registry()
        url_hijacked = registry_url("graph")
        since = stamp()
        during = drive("post_signed", MATCH_PROBE)
        dpid = str(during.get("request_packet_id") or "")
        events = gate_events_for(since, dpid) if dpid else []
    finally:
        restore = admin_register({"graph": GRAPH_REG})
        restored = registry()
        failure = restore_failure(restore, restored.get("graph"), lambda: registry_url("graph"))
        if failure:
            raise StackUnusableError(failure)
    after = drive("execute", MATCH_PROBE)
    obs = {
        "owner_collision_register": collision,
        "hijack_register": hijack,
        "registry_after_hijack": reg_hijacked,
        "graph_url_after_hijack": url_hijacked,
        "call_while_hijacked": during,
        "gate_events_for_request": events,
        "restore_register": restore,
        "call_after_restore": {k: after.get(k) for k in ("ok", "error", "gate_signature_valid")},
    }
    got = registration_verdicts(
        collision=collision,
        hijack=hijack,
        hijack_left_registry_intact=graph_registration_intact(
            reg_hijacked.get("graph"), url_hijacked
        ),
        during=during,
        events=events,
        after=after,
    )
    f05_verdict, f05_reason = got["F-A1-05"]
    p11_state, p11_reason = got["P11-owner-collision"]
    p11_verdict = (
        p11_state
        if p11_state == "NOT_RUN"
        else verdict(p11_state == "COLLIDED", p, signed_claim=False)
    )
    return [
        Result(
            "F-A1-05",
            "A7",
            p,
            "witness: an admin-token holder can repoint a canonical owner's registration; the "
            "replacement is accepted, then the worker rejects the mis-routed packet (403, Gate 502)",
            f05_verdict,
            observed=obs,
            reason=f05_reason,
        ),
        Result(
            "P11-owner-collision",
            "A7",
            p,
            "a registration claiming a canonical action under the wrong owner is refused",
            p11_verdict,
            reason=p11_reason,
            observed={"owner_collision_register": collision},
        ),
    ]


def c_gate_rail_policy(p: str) -> list[Result]:
    """A7 witness for F-A1-11: Gate's own Docker rail config (staging, no caller policy) is refused by Gate settings."""
    e = env()
    # The probe runs the exact Gate image recorded in the release set, never a mutable local tag.
    gate_image = ((RELEASE_SET.get("images") or {}).get("l9e2e-gate") or {}).get("image_id")
    if not gate_image:
        raise ProbeError("no Gate image id in the release set; the settings probe cannot run")
    probe = "\n".join(
        [
            "import sys",
            "from constellation_gate.config.settings import get_settings",
            "try:",
            "    get_settings()",
            "    sys.stdout.write('SETTINGS_OK\\n')",
            "except Exception as exc:",
            "    sys.stdout.write(' '.join(['SETTINGS_REFUSED', type(exc).__name__, str(exc)[:400]]) + '\\n')",
        ]
    )
    keys = json.dumps(
        {"gate-e2e": e["GL_HMAC_GATE"], "eie-e2e": e["GL_HMAC_EIE"], "ceg-e2e": e["GL_HMAC_CEG"]}
    )
    r = sh(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "-e",
            "GATE_LOCAL_NODE=gate",
            "-e",
            "L9_ENVIRONMENT=staging",
            "-e",
            "L9_DEV_MODE=false",
            "-e",
            "L9_REQUIRE_SIGNATURE=true",
            "-e",
            "L9_SIGNING_ALGORITHM=hmac-sha256",
            "-e",
            f"L9_SIGNING_KEY={e['GL_HMAC_GATE']}",
            "-e",
            "L9_SIGNING_KEY_ID=gate-e2e",
            "-e",
            f"L9_VERIFYING_KEYS_JSON={keys}",
            "-e",
            f"GATE_ADMIN_TOKEN={e['GL_ADMIN_TOKEN']}",
            "-e",
            "L9_REPLAY_ENABLED=true",
            "-e",
            "L9_TRUSTED_INGRESS_BOUNDARY=signature",
            "--entrypoint",
            "python",
            gate_image,
            "-c",
            probe,
        ],
        timeout=120,
    )
    out = [redact(ln) for ln in (r.stdout + r.stderr).strip().splitlines()[-3:]]
    joined = " ".join(out)
    if r.returncode != 0 or not ("SETTINGS_REFUSED" in joined or "SETTINGS_OK" in joined):
        return [
            not_run(
                "F-A1-11",
                "A7",
                p,
                "settings probe",
                f"the settings probe did not run to a verdict (rc {r.returncode})",
                settings_probe=out,
                gate_image_id=gate_image,
            )
        ]
    refused = "SETTINGS_REFUSED" in joined and "caller policy" in joined
    return [
        Result(
            "F-A1-11",
            "A7",
            p,
            "witness: the Gate rail's staging env (no L9_KEY_ALLOWED_ACTIONS_JSON) is "
            "refused by Gate settings; its driver signs as gate-e2e (run_e2e.sh drive(), source)",
            "WITNESSED" if refused else "NOT_WITNESSED",
            observed={"settings_probe": out, "gate_image_id": gate_image},
            reason="BLOCKED_WITH_EXACT_OWNER: Constellation.Gate tests/e2e/docker (rail). This rail builds its "
            "own caller policy and separate consumer keys, so P02/P10/P11 do not depend on it.",
        )
    ]


def c1_consumed_rows(targets_after_c1: list[dict]) -> list[dict]:
    """Targets the first converge consumed (consumed_by converge:<op>, outcome seeded).

    Only the state read right after c1 counts: a target the second converge consumed is not
    evidence that c1, whose answer P27 judges, consumed it.
    """
    return [
        t
        for t in targets_after_c1
        if t["state"] == "consumed"
        and t["consumed_by"].startswith("converge:")
        and t["outcome"] == "seeded"
    ]


def p27_requirements(
    *, accepted: bool, converge1_completed: bool, consumed: bool, retained: bool, consumed_row: bool
) -> dict[str, bool]:
    """Every P27 requirement by name; P27 passes only when all hold.

    The consume must come from a converge that completed: a region read from a failed or
    partial converge answer is not a consume.
    """
    return {
        "accepted (targets_queued 1)": accepted,
        "converge completed": converge1_completed,
        "consumed (converge region=West)": consumed,
        "retained row after intake": retained,
        "consumed row (consumed_by converge:<op>, outcome seeded)": consumed_row,
    }


def graph_ingress(events: list[dict]) -> list[dict]:
    """Gate's ingress records of a graph-inference-result that CEG (source_node graph) originated."""
    return [e for e in events if e["event"] == "gate.ingress" and e["source_node"] == "graph"]


def _wait_obligation_moved(entity_id: str, base_revision: str | None, budget_s: float) -> dict:
    """Poll until CEG decided on a new evidence revision for this Station (not the baseline's, not pending)."""
    deadline = time.monotonic() + budget_s
    ob: dict = {}
    while time.monotonic() < deadline:
        ob = obligation(entity_id)
        if ob.get("evidence_revision") not in (None, base_revision) and ob.get("status") not in (
            None,
            "pending",
        ):
            return ob
        time.sleep(min(3.0, max(0.0, deadline - time.monotonic())))
    return ob


def graph_return_target_count(tenant: str, entity_id: str) -> int:
    """How many graph-return targets EIE holds for one entity, in any state."""
    rows = psql(
        "select count(*) from graph_return_targets "
        f"where tenant_id='{tenant}' and entity_id='{entity_id}'"
    )
    return int(rows[0]) if rows and rows[0].strip().isdigit() else -1


def p30_requirements(
    *,
    origin_results: int,
    origin_completed: int,
    obligation_accepted: bool,
    revisions_cited: bool,
    consuming_converge_completed: bool,
    changed_fact: bool,
    resynced: bool,
    resync_evaluated: bool,
    resync_results: int,
    noop_converge_completed: bool,
    noop_synced: bool,
    noop_results: int,
    noop_targets: int,
    noop_field_absent: bool,
) -> dict[str, bool]:
    """Every P30 requirement by name; P30 passes only when all hold.

    The origin is CEG's own graph-read trigger: exactly one graph-inference-result that graph sent
    through Gate, accepted by EIE (CEG's obligation `accepted` is EIE's complete intake ack) and
    citing both revisions. The plasticos half is a justified no-op: plasticos authorizes no
    inference rule, so its Facility sync through Gate sends nothing and EIE holds no target.
    """
    return {
        "exactly one graph-inference-result from graph through Gate": origin_results == 1,
        "that result completed at Gate": origin_completed == 1,
        "CEG obligation accepted (EIE intake ack)": obligation_accepted,
        "evidence_revision and rule_revision cited": revisions_cited,
        "consuming converge completed": consuming_converge_completed,
        "changed fact in the converge answer (region=West)": changed_fact,
        "resync to CEG (Station.region = West)": resynced,
        "CEG evaluated the resync through Gate": resync_evaluated,
        "the resync sent no further graph-inference-result": resync_results == 0,
        "plasticos converge completed": noop_converge_completed,
        "plasticos sync reached CEG through Gate": noop_synced,
        "plasticos sync sent no graph-inference-result": noop_results == 0,
        "plasticos holds no graph-return target": noop_targets == 0,
        "plasticos answer carries no region": noop_field_absent,
    }


def c_feedback(p: str) -> list[Result]:
    """P27 and P30 on CEG's own graph-read trigger (A3, CEG #540), with no driver-signed inference.

    EIE's converges are the only writers, and every sync goes through Gate. A baseline converge
    syncs the Station without postal_code (the authorized rule finds nothing). A second converge
    adds postal_code 94105: EIE's sync carries the changed fact under a raised sync_version and
    line_provenance, and CEG's trigger reads the stored Station and sends one graph-inference-result
    (region West) through Gate, which EIE retains. A third converge whose schema names region
    consumes it, and its sync writes Station.region back; CEG evaluates that resync and proposes
    nothing (the graph already holds the value). The plasticos half is a justified no-op: plasticos
    authorizes no inference rule, so a Facility converge's sync through Gate sends nothing.
    """
    eid = f"sn-fb-{uuid.uuid4().hex[:6]}"
    pid = fresh_facility_ref("feedback_noop")
    sch_base = {**REQUIRED_SCHEMA["synthneutral"], "band": "string"}
    sch_change = {**sch_base, "postal_code": "string"}
    sch_consume = {**sch_change, "region": "string"}
    extra = {"postal_code": P22_POSTAL_CODE}
    try:
        operator_step = ceg_init_schema("synthneutral")
        since0 = stamp()
        c0 = drive("execute", converge_payload(eid, "synthneutral", schema=sch_base))
        base_leg = wait_leg_resolved(since0, eid, P22_WITNESS_S)
        ob0 = _wait_obligation_settled(eid, P22_SETTLE_S)
        base_ids = frozenset(
            e["request_id"] for e in gate_events(since0, "sync") if e.get("request_id")
        )
        time.sleep(1.1)

        # The changed fact: postal_code arrives on the existing Station through EIE's sync.
        since1 = stamp()
        c1 = drive("execute", converge_payload(eid, "synthneutral", extra=extra, schema=sch_change))
        ob1 = _wait_obligation_moved(eid, ob0.get("evidence_revision"), P22_SETTLE_S)
        change_leg = wait_leg_resolved(since1, eid, P22_WITNESS_S)
        results1 = gate_events(since1, "graph-inference-result")
        targets_intake = return_target_citations(eid)
        intake_rows = graph_return_targets(eid)
        ceg_log1 = logs("l9e2e-ceg", since1, ("graph inference",), limit=None)
        change_ids = frozenset(
            e["request_id"] for e in gate_events(since1, "sync") if e.get("request_id")
        )
        time.sleep(1.1)

        # The consuming pass: region is in the schema, so EIE seeds it from the retained target.
        since2 = stamp()
        c2 = drive(
            "execute", converge_payload(eid, "synthneutral", extra=extra, schema=sch_consume)
        )
        targets_after_c2 = graph_return_targets(eid)
        syncs2, ceg_log2 = _wait_resync_evaluated(since2, P22_WITNESS_S, base_ids | change_ids, eid)
        resync_done = sync_completions(syncs2, base_ids | change_ids)
        # The wait returns what it last saw when its budget runs out; bind the evaluation to this
        # Station's own resync, as c_graph_trigger does.
        resync_leg = graph_leg_outcomes(
            logs("l9e2e-eie", since2, ("side_effects_graph_leg_resolved",), limit=None), eid
        )
        if resync_done:
            time.sleep(P22_DELIVERY_GRACE_S)
        station = cypher(
            "synthneutral",
            f"MATCH (s:Station {{station_id:'{eid}'}}) RETURN s.postal_code, s.region",
        )
        ob2 = obligation(eid)
        results2 = gate_events(since2, "graph-inference-result")
        all_sn_ids = (
            base_ids
            | change_ids
            | frozenset(e["request_id"] for e in syncs2 if e.get("request_id"))
        )
        time.sleep(1.1)

        # The plasticos justified no-op: no authorized rule, so nothing is proposed.
        since3 = stamp()
        pc = drive("execute", converge_payload(pid, "plasticos"))
        noop_leg = wait_leg_resolved(since3, pid, P22_WITNESS_S)
        noop_syncs = sync_completions(gate_events(since3, "sync"), all_sn_ids)
        if noop_syncs:
            time.sleep(P22_DELIVERY_GRACE_S)
        results3 = gate_events(since3, "graph-inference-result")
        noop_targets = graph_return_target_count("plasticos", pid)
    except ProbeError as exc:
        return [
            not_run(rid, "A8", p, "graph-read inference feedback", str(exc), entity_id=eid)
            for rid in ("P27", "P30")
        ]

    def _converged(r: dict) -> bool:
        return r.get("ok") is True and (r.get("payload") or {}).get("state") == "completed"

    f2 = (c2.get("payload") or {}).get("fields") or {}
    pfields = (pc.get("payload") or {}).get("fields") or {}
    ingress1 = graph_ingress(results1)
    completed1 = graph_result_completions(results1, ingress1)
    accepted_key = ob1.get("accepted_key") or ""
    ev_rev, rule_rev = ob1.get("evidence_revision") or "", ob1.get("rule_revision") or ""
    ob_accepted = ob1.get("status") == "accepted"
    cited = bool(ev_rev and rule_rev and accepted_key)
    consumed = f2.get("region") == P22_EXPECTED_REGION
    resynced = bool(station) and station[0][1] == f'"{P22_EXPECTED_REGION}"'
    c2_ok, pc_ok = _converged(c2), _converged(pc)
    retained = eie_target_cites(targets_intake, accepted_key, ob1.get("wire_key"))
    consumed_rows = c1_consumed_rows(targets_after_c2)
    req27 = p27_requirements(
        accepted=ob_accepted and len(ingress1) == 1 and len(completed1) == 1,
        converge1_completed=c2_ok,
        consumed=consumed,
        retained=retained,
        consumed_row=bool(consumed_rows),
    )
    req30 = p30_requirements(
        origin_results=len(ingress1),
        origin_completed=len(completed1),
        obligation_accepted=ob_accepted,
        revisions_cited=cited,
        consuming_converge_completed=c2_ok,
        changed_fact=c2_ok and consumed,
        resynced=resynced,
        resync_evaluated=bool(resync_done) and bool(ceg_log2) and True in resync_leg,
        resync_results=len(graph_ingress(results2)),
        noop_converge_completed=pc_ok,
        noop_synced=noop_leg and bool(noop_syncs),
        noop_results=len(graph_ingress(results3)),
        noop_targets=noop_targets,
        noop_field_absent=bool(pfields) and "region" not in pfields,
    )
    obs = {
        "entity_id": eid,
        "operator_step": {"ceg_admin_init_schema": operator_step},
        "baseline": {
            "converge": {k: c0.get(k) for k in ("ok", "elapsed_s", "error")},
            "state": (c0.get("payload") or {}).get("state"),
            "graph_leg_synced": base_leg,
            "obligation": ob0,
        },
        "changed_fact": {
            "converge": {k: c1.get(k) for k in ("ok", "elapsed_s", "error")},
            "state": (c1.get("payload") or {}).get("state"),
            "graph_leg_synced": change_leg,
            "gate_graph_inference_results": results1,
            "obligation": ob1,
            "eie_return_targets": targets_intake,
            "graph_return_targets": intake_rows,
            "ceg_log": ceg_log1[-20:],
        },
        "consume": {
            "converge": {k: c2.get(k) for k in ("ok", "elapsed_s", "error")},
            "state": (c2.get("payload") or {}).get("state"),
            "fields": f2,
            "graph_return_targets": targets_after_c2,
            "station": station,
            "gate_sync_events": syncs2,
            "graph_leg_synced": resync_leg,
            "gate_graph_inference_results": results2,
            "obligation": ob2,
            "ceg_log": ceg_log2[-20:],
        },
        "plasticos_noop": {
            "entity_id": pid,
            "converge": {k: pc.get(k) for k in ("ok", "elapsed_s", "error")},
            "state": (pc.get("payload") or {}).get("state"),
            "fields": pfields,
            "graph_leg_synced": noop_leg,
            "gate_sync_completions": noop_syncs,
            "gate_graph_inference_results": results3,
            "graph_return_targets": noop_targets,
        },
        "requirements": {"P27": req27, "P30": req30},
    }
    ok27, ok30 = all(req27.values()), all(req30.values())
    p27 = Result(
        "P27",
        "A8",
        p,
        "accepted then consumed on a later pass, with distinct accepted/retained/consumed evidence",
        verdict(ok27, p, signed_claim=True),
        observed=obs,
        reason=(
            "CEG's graph-read trigger sent the finding through Gate after EIE's own sync changed "
            "postal_code; EIE's intake ack accepted it (CEG obligation accepted), EIE retained it in "
            "graph_return_targets under CEG's key, and the next converge consumed it "
            "(consumed_by converge:<op>, outcome seeded)"
        )
        if ok27
        else "not observed: " + "; ".join(k for k, v in req27.items() if not v),
    )
    p30 = Result(
        "P30",
        "A8",
        p,
        "graph inference reaches a later authorized EIE decision: changed fact + resync, or "
        "a justified no-op",
        verdict(ok30, p, signed_claim=True),
        observed=obs,
        reason=(
            "integrated CEG origin: one graph-inference-result from CEG's graph-read trigger through "
            "Gate, citing evidence_revision and rule_revision, accepted by EIE; the next converge "
            "answered region=West and resynced Station.region = West, and CEG's evaluation of that "
            "resync sent nothing further; plasticos justified no-op: plasticos authorizes no "
            "inference rule, so its Facility sync through Gate sent no result and EIE holds no target"
        )
        if ok30
        else "not observed: " + "; ".join(k for k, v in req30.items() if not v),
    )
    return [p27, p30]


P22_POSTAL_CODE = "94105"
P22_EXPECTED_REGION = "West"  # infer_geography_from_postal_code for US zip 94105
P22_SETTLE_S = 60.0
P22_WITNESS_S = 90.0  # budget for the resync to complete at Gate and CEG to evaluate it
# After the resync completed, how long a delivery CEG scheduled from it has to reach Gate.
P22_DELIVERY_GRACE_S = 15.0


def obligation(entity_id: str) -> dict:
    """CEG's durable inference obligation for one synthneutral Station (empty when none exists)."""
    rows = cypher(
        "synthneutral",
        "MATCH (o:CegInferenceObligation {tenant:'synthneutral', entity_type:'Station', "
        f"entity_id:'{entity_id}'}}) RETURN o.status, o.decision, o.evidence_revision, "
        "o.rule_revision, o.attempts, o.accepted_key, o.wire_key, o.accepted_findings_digest",
    )
    if not rows:
        return {}
    keys = (
        "status",
        "decision",
        "evidence_revision",
        "rule_revision",
        "attempts",
        "accepted_key",
        "wire_key",
        "accepted_findings_digest",
    )
    return {k: (v.strip('"') if v != "NULL" else None) for k, v in zip(keys, rows[0], strict=False)}


def return_target_citations(entity_id: str) -> list[dict]:
    """EIE's received graph-return targets for one synthneutral entity, with what they cite."""
    rows = psql(
        "select field_name, rule, value::text, producer_key, origin_packet_id, state "
        "from graph_return_targets "
        f"where tenant_id='synthneutral' and entity_id='{entity_id}' order by created_at"
    )
    keys = ("field", "rule", "value", "producer_key", "origin_packet_id", "state")
    return [dict(zip(keys, (r.split("|") + [""] * 6)[:6], strict=False)) for r in rows]


def ceg_init_schema(tenant: str) -> dict:
    """Declared operator step: CEG's own admin init_schema, run inside the CEG container.

    admin is operator-only and not advertised to Gate, so this is a deployment step, not a Gate call.
    scripts/ceg_init_schema.py calls engine.handlers.handle_admin; no constraint is restated here.
    Returns CEG's answer, the constraints present afterwards, and CEG's warnings.
    """
    script = (HERE / "scripts" / "ceg_init_schema.py").read_text()
    try:
        r = subprocess.run(
            ["docker", "exec", "-i", "l9e2e-ceg", "python", "-", tenant],
            input=script,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ProbeTimeoutError(f"CEG admin init_schema for {tenant} timed out after 120s") from exc
    lines = [ln for ln in r.stdout.strip().splitlines() if ln.strip()]
    try:
        answer = json.loads(lines[-1]) if lines else {}
    except ValueError:
        answer = {}
    if r.returncode != 0 or answer.get("status") != "schema_initialized":
        raise ProbeError(f"CEG admin init_schema for {tenant} did not complete (rc {r.returncode})")
    present = [
        row[0].strip('"') for row in cypher(tenant, "SHOW CONSTRAINTS YIELD name RETURN name")
    ]
    warnings = [redact(ln)[-300:] for ln in r.stderr.splitlines() if "failed" in ln.lower()]
    return {"answer": answer, "constraints_present": present, "ceg_warnings": warnings}


def p22_requirements(
    *,
    changed_converge_completed: bool,
    input_synced: bool,
    first_leg_resolved: bool,
    graph_results: int,
    graph_results_completed: int,
    obligation_accepted: bool,
    revisions_cited: bool,
    eie_target_cites_ceg: bool,
    resync_through_gate: bool,
    resync_results: int,
    revisions_unchanged: bool,
) -> dict[str, bool]:
    """Every P22 requirement by name; P22 passes only when all hold."""
    return {
        "changed-fact converge completed": changed_converge_completed,
        "rule input (postal_code) synced to the Station": input_synced,
        "first converge's graph leg resolved before the resync window": first_leg_resolved,
        "exactly one graph-inference-result from graph through Gate": graph_results == 1,
        "that result completed at Gate": graph_results_completed == 1,
        "CEG obligation accepted (EIE intake ack)": obligation_accepted,
        "evidence_revision and rule_revision cited": revisions_cited,
        "EIE target cites CEG's rule and graph provenance": eie_target_cites_ceg,
        "identical resync reached CEG through Gate": resync_through_gate,
        "identical resync sent no graph-inference-result": resync_results == 0,
        "obligation revisions unchanged by the identical resync": revisions_unchanged,
    }


def graph_result_completions(events: list[dict], ingress: list[dict]) -> list[dict]:
    """Gate's completions of CEG's graph-inference-result: the answering worker is EIE.

    Gate stamps a completion with the node that answered, not the one that sent, so a result CEG sent
    completes as source_node enrichment-engine under the same request_id.
    """
    ids = {i["request_id"] for i in ingress}
    return [
        e
        for e in events
        if e["event"] == "gate.completed"
        and e["source_node"] == "enrichment-engine"
        and e["request_id"] in ids
    ]


def sync_completions(events: list[dict], exclude: frozenset[str] = frozenset()) -> list[dict]:
    """Gate's completions of EIE's syncs: answered by graph under the ingress request_id.

    ``exclude`` drops request ids already seen before this window, so an earlier sync whose events
    share the window's first second never counts as this one.
    """
    ids = {
        e["request_id"]
        for e in events
        if e["event"] == "gate.ingress"
        and e["source_node"] == "enrichment-engine"
        and e["request_id"] not in exclude
    }
    return [
        e
        for e in events
        if e["event"] == "gate.completed" and e["source_node"] == "graph" and e["request_id"] in ids
    ]


def eie_target_cites(targets: list[dict], accepted_key: str, wire_key: str | None) -> bool:
    """EIE retained exactly CEG's finding (region = West by the authorized rule) under CEG's key."""
    if not accepted_key:
        return False
    keys = {accepted_key, wire_key or accepted_key}
    for t in targets:
        try:
            value = json.loads(t["value"])
        except ValueError:
            continue
        if isinstance(value, dict):
            value = value.get("value")
        if (
            t["state"] == "retained"
            and t["rule"] == "infer_geography_from_postal_code"
            and t["field"] == "region"
            and value == P22_EXPECTED_REGION
            and t["producer_key"] in keys
        ):
            return True
    return False


def wait_leg_resolved(since: str, entity_id: str, budget_s: float) -> bool:
    """Poll until EIE logged this entity's graph leg as resolved and synced, within the budget."""
    deadline = time.monotonic() + budget_s
    while True:
        lines = logs("l9e2e-eie", since, ("side_effects_graph_leg_resolved",), limit=None)
        if True in graph_leg_outcomes(lines, entity_id):
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(3.0, remaining))


def _wait_resync_evaluated(
    since: str, budget_s: float, exclude: frozenset[str] = frozenset(), entity_id: str = ""
) -> tuple[list[dict], list[str]]:
    """Poll until the resync's own sync completed at Gate, and CEG logged its evaluation.

    The binding is the completion: Gate's completion of a sync whose request_id the earlier pass did
    not use (``exclude``). CEG's sync handler awaits the trigger evaluation and logs it before it
    answers (engine/handlers.py:1625 _schedule_graph_inference), so that completion proves CEG
    evaluated this sync; the evaluation log line is recorded alongside. The caller isolates the window
    (``since`` stamped a full second after the earlier pass settled).

    With ``entity_id`` the wait also needs EIE's own graph-leg record for that entity, synced, in the
    window: EIE resolves the leg only after the sync's answer came back, so the record binds the
    completion to this entity's resync rather than to other traffic (a recovery sync, for one).
    """
    deadline = time.monotonic() + budget_s
    syncs: list[dict] = []
    evaluated: list[str] = []
    while time.monotonic() < deadline:
        syncs = gate_events(since, "sync")
        evaluated = logs("l9e2e-ceg", since, ("graph inference after sync",), limit=None)
        leg_done = not entity_id or True in graph_leg_outcomes(
            logs("l9e2e-eie", since, ("side_effects_graph_leg_resolved",), limit=None), entity_id
        )
        if sync_completions(syncs, exclude) and evaluated and leg_done:
            return syncs, evaluated
        time.sleep(min(3.0, max(0.0, deadline - time.monotonic())))
    return syncs, evaluated


def _wait_obligation_settled(entity_id: str, budget_s: float) -> dict:
    deadline = time.monotonic() + budget_s
    ob: dict = {}
    while time.monotonic() < deadline:
        ob = obligation(entity_id)
        if ob.get("status") not in (None, "pending"):
            return ob
        time.sleep(min(3.0, max(0.0, deadline - time.monotonic())))
    return ob


def c_graph_trigger(p: str) -> list[Result]:
    """P22: a material graph change through EIE's own sync makes CEG send one cited finding.

    CEG's graph-read trigger (A3, CEG #540, GRAPH_INFERENCE_TRIGGER_ENABLED) evaluates the synced
    Station as stored, runs the rule the synthneutral pack authorizes
    (plugins.inference_rules: infer_geography_from_postal_code) and sends one graph-inference-result
    through Gate. The converge schema names postal_code, which the deterministic provider echoes from
    the entity, so postal_code is an admitted field of EIE's sync row. An identical resync is the
    no-change witness: the revisions are unchanged and nothing is sent.
    """
    eid = f"sn-tr-{uuid.uuid4().hex[:6]}"
    sch = {**REQUIRED_SCHEMA["synthneutral"], "postal_code": "string", "band": "string"}
    extra = {"postal_code": P22_POSTAL_CODE}
    try:
        operator_step = ceg_init_schema("synthneutral")
        since = stamp()
        c1 = drive("execute", converge_payload(eid, "synthneutral", extra=extra, schema=sch))
        ob1 = _wait_obligation_settled(eid, P22_SETTLE_S)
        node = cypher(
            "synthneutral",
            f"MATCH (s:Station {{station_id:'{eid}'}}) RETURN s.postal_code, s.region",
        )
        results1 = gate_events(since, "graph-inference-result")
        targets = return_target_citations(eid)
        ceg_log1 = logs("l9e2e-ceg", since, ("graph inference",), limit=None)

        # Isolate the resync's window: c1 has settled (its obligation decided), its sync request ids are
        # excluded, and a full second passes so second-precision `since2` starts after c1's events.
        # c1's own graph leg must have resolved before c2's window opens: EIE runs the leg detached,
        # and a late c1 record inside c2's window would satisfy c2's entity-bound wait.
        c1_leg_done = wait_leg_resolved(since, eid, P22_WITNESS_S)
        c1_sync_ids = frozenset(
            e["request_id"] for e in gate_events(since, "sync") if e.get("request_id")
        )
        time.sleep(1.1)
        since2 = stamp()
        c2 = drive("execute", converge_payload(eid, "synthneutral", extra=extra, schema=sch))
        # EIE's graph leg runs detached, so the converge can answer before its sync reaches CEG.
        # The no-result witness is read only after the resync completed at Gate and CEG logged its
        # evaluation; a budget that runs out leaves the witness unproven, never vacuously true.
        syncs2, ceg_log2 = _wait_resync_evaluated(since2, P22_WITNESS_S, c1_sync_ids, eid)
        resync_leg = graph_leg_outcomes(
            logs("l9e2e-eie", since2, ("side_effects_graph_leg_resolved",), limit=None), eid
        )
        # A delivery is scheduled only after CEG answered the sync; give it a bounded window to show.
        if sync_completions(syncs2, c1_sync_ids):
            time.sleep(P22_DELIVERY_GRACE_S)
        ob2 = obligation(eid)
        results2 = gate_events(since2, "graph-inference-result")
    except ProbeError as exc:
        return [not_run("P22", "A8", p, "graph-read inference trigger", str(exc), entity_id=eid)]

    def _completed(r: dict) -> bool:
        return r.get("ok") is True and (r.get("payload") or {}).get("state") == "completed"

    ingress = [e for e in results1 if e["event"] == "gate.ingress" and e["source_node"] == "graph"]
    completed = graph_result_completions(results1, ingress)
    resync_done = sync_completions(syncs2, c1_sync_ids)
    ev_rev, rule_rev = ob1.get("evidence_revision") or "", ob1.get("rule_revision") or ""
    # CEG's accepted key (obligation_key) binds tenant, entity, both revisions and the finding set;
    # EIE records the packet's idempotency key as producer_key, so equal keys join the two records.
    accepted_key = ob1.get("accepted_key") or ""
    cited = bool(ev_rev and rule_rev and accepted_key)
    eie_cites = eie_target_cites(targets, accepted_key, ob1.get("wire_key"))
    req = p22_requirements(
        changed_converge_completed=_completed(c1),
        input_synced=bool(node) and node[0][0] == f'"{P22_POSTAL_CODE}"',
        first_leg_resolved=c1_leg_done,
        graph_results=len(ingress),
        graph_results_completed=len(completed),
        obligation_accepted=ob1.get("status") == "accepted",
        revisions_cited=cited,
        eie_target_cites_ceg=eie_cites,
        resync_through_gate=_completed(c2)
        and bool(resync_done)
        and bool(ceg_log2)
        and True in resync_leg,
        resync_results=len(
            [e for e in results2 if e["source_node"] == "graph" and e["event"] == "gate.ingress"]
        ),
        revisions_unchanged=bool(ob2)
        and (ob2.get("evidence_revision"), ob2.get("rule_revision")) == (ev_rev, rule_rev),
    )
    ok = all(req.values())
    obs = {
        "entity_id": eid,
        "operator_step": {"ceg_admin_init_schema": operator_step},
        "changed_fact": {
            "converge": {k: c1.get(k) for k in ("ok", "elapsed_s", "error")},
            "state": (c1.get("payload") or {}).get("state"),
            "station": node,
            "gate_graph_inference_results": results1,
            "obligation": ob1,
            "eie_return_targets": targets,
            "ceg_log": ceg_log1[-20:],
        },
        "no_change_witness": {
            "converge": {k: c2.get(k) for k in ("ok", "elapsed_s", "error")},
            "state": (c2.get("payload") or {}).get("state"),
            "gate_sync_events": syncs2,
            "gate_graph_inference_results": results2,
            "obligation": ob2,
            "ceg_log": ceg_log2[-20:],
        },
        "requirements": req,
    }
    return [
        Result(
            "P22",
            "A8",
            p,
            "material graph change with an authorized rule: CEG uses graph-read evidence and sends "
            "one cited finding; an identical resync sends nothing",
            verdict(ok, p, signed_claim=True),
            observed=obs,
            reason=(
                "CEG's graph-read trigger sent exactly one graph-inference-result through Gate, citing "
                "evidence_revision and rule_revision, accepted by EIE; the identical resync sent none. "
                "Rig: the obligation constraint is installed from CEG's own statement because "
                "init_schema is reachable only through CEG admin, which CEG does not advertise to Gate"
            )
            if ok
            else "not observed: " + "; ".join(k for k, v in req.items() if not v),
        )
    ]


# ── N16: the M2 first proof through Gate (CEG CEG-M2-ADAPTIVE-GRAPH-INTELLIGENCE, M2-L1) ──
# CEG's hand-off: docs/campaigns/ceg-m2-adaptive-graph-intelligence-12-03-26/lanes/M2-L1/EVIDENCE.md
# at CEG 1ebf9467, pack synthneutral r9. CEG's own proof is
# tests/integration/m2_first_proof/test_first_proof_real_graph.py.
M2_OBSERVED_KEY = "obsw-gl"  # the rail observed-writer fixture (stand-in for Odoo)
M2_LOADS = {"heavy": 900.0, "light": 300.0}
M2_WEIGHTS = {"w_load": 0.5, "w_region": 0.5}
M2_REGION = "West"
M2_US_ZIP = "94105"  # USPS zone West
M2_NON_US = "SW1A 1AA"  # the rule refuses it (inference_geo_usps_zones_enabled)
M2_CONTRADICTION = "East"
M2_SCORE_TOL = 1e-3
M2_SETTLE_S = 60.0
M2_GRACE_S = 15.0
M2_TOP_N = 500
# Expected per step (EVIDENCE.md "Rail hand-off package"): the light station's region seen by
# ranking, and the order the two stations must rank in.
M2_EXPECTED_ORDER = {
    "M2-FP-1": ("heavy", "light"),
    "M2-FP-2": ("heavy", "light"),
    "M2-FP-3": ("light", "heavy"),
    "M2-FP-4": ("light", "heavy"),
    "M2-FP-5a": ("heavy", "light"),
}
M2_LIGHT_REGION = {
    "M2-FP-1": None,
    "M2-FP-2": None,
    "M2-FP-3": M2_REGION,
    "M2-FP-4": M2_REGION,
    "M2-FP-5a": M2_CONTRADICTION,
}
M2_NOT_OBSERVABLE = {
    "M2-FP-5b": {
        "status": "UNKNOWN",
        "verdict": "NOT OBSERVABLE ON RAIL",
        "expected": "enriched region East v3, then an enriched v2 replay refused stale_sync_version",
        "reason": (
            "EIE never sends a lower sync_version than one it already sent, so a v2 replay after v3 "
            "can only be a packet signed with EIE's key by a stand-in, which would prove nothing about "
            "the real writer. Its proof belongs to the IB-Odoo_19 owner seam; CEG's own "
            "test_p02_higher_version_enriched_contradiction_and_lower_version_is_refused covers it"
        ),
    },
    "gate keyed dedup": {
        "status": "UNKNOWN",
        "verdict": "NOT OBSERVABLE ON RAIL",
        "expected": "Gate refuses a duplicate graph-inference-result by its idempotency key",
        "reason": (
            "CEG never resends an accepted finding set, so no duplicate reaches Gate on this rail; "
            "the rail can count sends but cannot provoke Gate's dedup"
        ),
    },
}


def m2_region_term(candidate: str | None, requested: str | None) -> float:
    """region_fit (communitymatch): 1.0 same region, 0.2 different, 0.5 either unknown."""
    if candidate is None or requested is None:
        return 0.5
    return 1.0 if candidate == requested else 0.2


def m2_oracle(load: float, region: str | None, requested: str | None = M2_REGION) -> float:
    """CEG's independent oracle (EVIDENCE.md): clamp01(0.5 log(1+load)/log(1001) + 0.5 R)."""
    raw = M2_WEIGHTS["w_load"] * math.log(1 + load) / math.log(1001) + M2_WEIGHTS[
        "w_region"
    ] * m2_region_term(region, requested)
    return min(1.0, max(0.0, raw))


def m2_observed_row(station: str, version: int, **values: object) -> dict:
    """A system-of-record row: every value with its observed companion, and the observed line."""
    row: dict = {"station_id": station, "sync_version": version, "line_provenance": "observed"}
    for name, value in values.items():
        row[name] = value
        row[f"{name}_provenance"] = "observed"
    row["handled_kinds"] = [
        {"code": "K1", "slot_id": f"{station}-s1", "direction": "in", "provenance": "observed"}
    ]
    return row


def m2_observed_sync(*rows: dict) -> dict:
    """The observed writer's sync through Gate, signed by the rail observed-writer fixture."""
    return drive(
        "execute",
        {
            "action": "sync",
            "tenant": "synthneutral",
            "key_id": M2_OBSERVED_KEY,
            "idempotency_key": f"gl-m2-obs-{uuid.uuid4().hex[:8]}",
            "payload": {"entity_type": "stations", "batch": list(rows)},
        },
    )


def m2_rank(ids: dict[str, str]) -> dict:
    """Consumer match through Gate; the two stations' order and scores (other stations ignored)."""
    r = drive(
        "execute",
        {
            "action": "match",
            "tenant": "synthneutral",
            "payload": {
                "query": {"kind_code": "K1", "region": M2_REGION},
                "match_direction": "request_to_station",
                "top_n": M2_TOP_N,
                "weights": dict(M2_WEIGHTS),
            },
        },
    )
    pl = r.get("payload") or {}
    role_of = {v: k for k, v in ids.items()}
    order, scores = [], {}
    for c in pl.get("candidates") or []:
        sid = (c.get("candidate") or {}).get("station_id")
        if sid in role_of:
            order.append(role_of[sid])
            scores[role_of[sid]] = c.get("score")
    return {
        "ok": r.get("ok") is True and pl.get("status") == "success",
        "order": tuple(order),
        "scores": scores,
        "total_candidates": pl.get("total_candidates"),
        "error": r.get("error"),
    }


def m2_ranking_holds(rank: dict, step: str) -> bool:
    """The step's expected order, and each score equal to the oracle within tolerance."""
    if not rank.get("ok") or rank.get("order") != M2_EXPECTED_ORDER[step]:
        return False
    regions = {"heavy": None, "light": M2_LIGHT_REGION[step]}
    for role, load in M2_LOADS.items():
        got = rank["scores"].get(role)
        if not isinstance(got, int | float):
            return False
        if abs(float(got) - m2_oracle(load, regions[role])) > M2_SCORE_TOL:
            return False
    return True


def m2_station(station: str) -> dict:
    keys = (
        "max_load",
        "title",
        "postal_code",
        "region",
        "region_provenance",
        "max_load_provenance",
    )
    rows = cypher(
        "synthneutral",
        f"MATCH (s:Station {{station_id:'{station}'}}) RETURN " + ", ".join(f"s.{k}" for k in keys),
    )
    if not rows:
        return {}
    return {k: (v.strip('"') if v != "NULL" else None) for k, v in zip(keys, rows[0], strict=False)}


def m2_obligation(station: str) -> dict:
    """CEG's obligation for one Station: status, decision, pending_key and every accepted_* value.

    cypher() splits plain output on ", ", so the accepted_* values are read one row per key.
    """
    match = (
        "MATCH (o:CegInferenceObligation {tenant:'synthneutral', entity_type:'Station', "
        f"entity_id:'{station}'}}) "
    )
    rows = cypher(
        "synthneutral",
        match + "RETURN o.status, o.decision, o.pending_key, o.evidence_revision",
    )
    if not rows:
        return {}

    def _v(cell: str) -> str | None:
        return cell.strip('"') if cell != "NULL" else None

    status, decision, pending, evidence = (rows[0] + ["NULL"] * 4)[:4]
    accepted = cypher(
        "synthneutral",
        match + "UNWIND [k IN keys(o) WHERE k STARTS WITH 'accepted_'] AS k "
        "RETURN k, toString(o[k]) ORDER BY k",
    )
    return {
        "status": _v(status),
        "decision": _v(decision),
        "pending_key": _v(pending),
        "evidence_revision": _v(evidence),
        "accepted": {_v(r[0]): _v(", ".join(r[1:])) for r in accepted if r},
    }


def _m2_wait_obligation(station: str, base_evidence: str | None, budget_s: float) -> dict:
    """Until CEG recorded a decision on a new evidence revision (not pending), within the budget."""
    deadline = time.monotonic() + budget_s
    ob: dict = {}
    while time.monotonic() < deadline:
        ob = m2_obligation(station)
        if ob.get("evidence_revision") not in (None, base_evidence) and ob.get("status") not in (
            None,
            "pending",
        ):
            return ob
        time.sleep(min(3.0, max(0.0, deadline - time.monotonic())))
    return ob


def m2_sends(since: str) -> int:
    """graph-inference-results CEG originated through Gate since a window opened."""
    return len(graph_ingress(gate_events(since, "graph-inference-result")))


def m2_requirements(step: str, **parts: bool) -> dict[str, bool]:
    """Every requirement of one step by name; a step passes only when all hold."""
    return {f"{step}: {k.replace('_', ' ')}": bool(v) for k, v in parts.items()}


def c_m2_first_proof(p: str) -> list[Result]:
    """The M2 first proof on the rail: changed and contradicted evidence through Gate.

    Two fresh Stations (heavy max_load 900, light 300). Observed rows come from the rail
    observed-writer fixture (stand-in for Odoo, node odoo-plasticos-sync); the enriched write-back
    is EIE's own converge consuming CEG's finding. Ranking is a consumer match through Gate with
    kind_code K1, region West, w_load 0.5, w_region 0.5, judged on the two stations only.
    Step 5b and Gate's keyed dedup are not observable on the rail (M2_NOT_OBSERVABLE).
    """
    run = uuid.uuid4().hex[:6]
    ids = {"heavy": f"st-heavy-{run}", "light": f"st-light-{run}"}
    light = ids["light"]
    title = {r: f"Station {sid}" for r, sid in ids.items()}
    a = "M2 first proof through Gate: inference outcome, obligation state and ranking per step"
    steps: dict[str, dict] = {}
    req: dict[str, dict[str, bool]] = {}
    try:
        operator_step = ceg_init_schema("synthneutral")

        # Step 1: base observed rows, v1.
        s1 = stamp()
        ack1 = m2_observed_sync(
            *(
                m2_observed_row(ids[r], 1, title=title[r], max_load=M2_LOADS[r])
                for r in ("heavy", "light")
            )
        )
        ob1 = _m2_wait_obligation(light, None, M2_SETTLE_S)
        time.sleep(M2_GRACE_S)
        st1, rank1, sends1 = m2_station(light), m2_rank(ids), m2_sends(s1)
        steps["M2-FP-1"] = {
            "ack": ack1.get("payload"),
            "obligation": ob1,
            "station": st1,
            "rank": rank1,
            "sends": sends1,
        }
        req["M2-FP-1"] = m2_requirements(
            "M2-FP-1",
            observed_sync_acknowledged=node_acked(ack1, "synthneutral", "stations", 2),
            obligation_no_findings=ob1.get("status") == "no_findings",
            nothing_sent=sends1 == 0,
            ranking_heavy_light_at_the_oracle=m2_ranking_holds(rank1, "M2-FP-1"),
        )

        # Step 2: observed postal_code 94105, v2: one finding, accepted.
        time.sleep(1.1)
        s2 = stamp()
        ack2 = m2_observed_sync(
            m2_observed_row(
                light, 2, title=title["light"], max_load=M2_LOADS["light"], postal_code=M2_US_ZIP
            )
        )
        ob2 = _m2_wait_obligation(light, ob1.get("evidence_revision"), M2_SETTLE_S)
        time.sleep(M2_GRACE_S)
        st2, rank2 = m2_station(light), m2_rank(ids)
        results2 = gate_events(s2, "graph-inference-result")
        ingress2 = graph_ingress(results2)
        targets2 = return_target_citations(light)
        steps["M2-FP-2"] = {
            "ack": ack2.get("payload"),
            "obligation": ob2,
            "station": st2,
            "rank": rank2,
            "gate_graph_inference_results": results2,
            "eie_return_targets": targets2,
        }
        req["M2-FP-2"] = m2_requirements(
            "M2-FP-2",
            observed_sync_acknowledged=node_acked(ack2, "synthneutral", "stations", 1),
            postal_code_stored=st2.get("postal_code") == M2_US_ZIP,
            exactly_one_send_through_gate=len(ingress2) == 1,
            send_completed_at_eie=len(graph_result_completions(results2, ingress2)) == 1,
            obligation_emit_accepted=(ob2.get("status"), ob2.get("decision"))
            == ("accepted", "emit"),
            accepted_recorded=bool(ob2.get("accepted")),
            eie_retained_region_west=any(
                t["field"] == "region" and t["state"] == "retained" and M2_REGION in t["value"]
                for t in targets2
            ),
            ranking_heavy_light_at_the_oracle=m2_ranking_holds(rank2, "M2-FP-2"),
        )

        # Step 3: EIE's write-back (enriched region West) by its own converge through Gate.
        time.sleep(1.1)
        s3 = stamp()
        c3 = drive(
            "execute",
            converge_payload(
                light,
                "synthneutral",
                schema={**REQUIRED_SCHEMA["synthneutral"], "region": "string"},
            ),
        )
        leg3 = wait_leg_resolved(s3, light, P22_WITNESS_S)
        ob3 = _m2_wait_obligation(light, ob2.get("evidence_revision"), M2_SETTLE_S)
        time.sleep(M2_GRACE_S)
        st3, rank3, sends3 = m2_station(light), m2_rank(ids), m2_sends(s3)
        f3 = (c3.get("payload") or {}).get("fields") or {}
        steps["M2-FP-3"] = {
            "converge": {k: c3.get(k) for k in ("ok", "elapsed_s", "error")},
            "fields": f3,
            "graph_leg_synced": leg3,
            "obligation": ob3,
            "station": st3,
            "rank": rank3,
            "sends": sends3,
        }
        req["M2-FP-3"] = m2_requirements(
            "M2-FP-3",
            converge_consumed_region_west=c3.get("ok") is True and f3.get("region") == M2_REGION,
            write_back_synced_through_gate=leg3,
            region_west_enriched_stored=(st3.get("region"), st3.get("region_provenance"))
            == (M2_REGION, "enriched"),
            no_new_send=sends3 == 0,
            accepted_kept=ob3.get("accepted") == ob2.get("accepted"),
            ranking_light_heavy_at_the_oracle=m2_ranking_holds(rank3, "M2-FP-3"),
        )

        # Step 4: observed postal_code SW1A 1AA, v3: the premise is superseded; no retraction (F8/F9).
        time.sleep(1.1)
        s4 = stamp()
        ack4 = m2_observed_sync(
            m2_observed_row(
                light, 3, title=title["light"], max_load=M2_LOADS["light"], postal_code=M2_NON_US
            )
        )
        ob4 = _m2_wait_obligation(light, ob3.get("evidence_revision"), M2_SETTLE_S)
        time.sleep(M2_GRACE_S)
        st4, rank4, sends4 = m2_station(light), m2_rank(ids), m2_sends(s4)
        steps["M2-FP-4"] = {
            "ack": ack4.get("payload"),
            "obligation": ob4,
            "station": st4,
            "rank": rank4,
            "sends": sends4,
        }
        req["M2-FP-4"] = m2_requirements(
            "M2-FP-4",
            observed_sync_acknowledged=node_acked(ack4, "synthneutral", "stations", 1),
            postal_code_superseded=st4.get("postal_code") == M2_NON_US,
            obligation_no_findings=(ob4.get("status"), ob4.get("decision"))
            == ("no_findings", "no_findings"),
            accepted_kept=ob4.get("accepted") == ob2.get("accepted"),
            pending_key_null=ob4.get("pending_key") is None,
            no_send_no_retraction=sends4 == 0,
            enriched_region_west_still_stored=(st4.get("region"), st4.get("region_provenance"))
            == (M2_REGION, "enriched"),
            ranking_light_heavy_at_the_oracle=m2_ranking_holds(rank4, "M2-FP-4"),
        )

        # Step 5a: observed region East, v4: observed beats enriched and ranking follows.
        time.sleep(1.1)
        ack5 = m2_observed_sync(
            m2_observed_row(
                light,
                4,
                title=title["light"],
                max_load=M2_LOADS["light"],
                postal_code=M2_NON_US,
                region=M2_CONTRADICTION,
            )
        )
        time.sleep(M2_GRACE_S)
        st5, rank5 = m2_station(light), m2_rank(ids)
        steps["M2-FP-5a"] = {"ack": ack5.get("payload"), "station": st5, "rank": rank5}
        req["M2-FP-5a"] = m2_requirements(
            "M2-FP-5a",
            observed_sync_acknowledged=node_acked(ack5, "synthneutral", "stations", 1),
            region_east_observed_stored=(st5.get("region"), st5.get("region_provenance"))
            == (M2_CONTRADICTION, "observed"),
            ranking_heavy_light_at_the_oracle=m2_ranking_holds(rank5, "M2-FP-5a"),
        )
        # Observed truth: the light station's observed max_load and title never moved.
        truth = [m2_station(light)]
        observed_truth = all(
            s.get("max_load") in ("300.0", "300") and s.get("title") == title["light"]
            for s in (st1, st2, st3, st4, st5, *truth)
        )
    except StackUnusableError:
        raise
    except ProbeError as exc:
        return [
            not_run(rid, "M2", p, a, str(exc), stations=ids, steps=steps)
            for rid in M2_EXPECTED_ORDER
        ]
    obs = {
        "stations": ids,
        "observed_writer": f"{M2_OBSERVED_KEY}: rail observed-writer fixture (stand-in for Odoo), "
        "node odoo-plasticos-sync",
        "operator_step": {"ceg_admin_init_schema": operator_step},
        "steps": steps,
        "observed_truth_unchanged": observed_truth,
        "not_observable_on_rail": M2_NOT_OBSERVABLE,
        "requirements": req,
    }
    out = []
    for step in M2_EXPECTED_ORDER:
        parts = dict(req[step])
        parts[f"{step}: observed max_load and title unchanged"] = observed_truth
        ok = all(parts.values())
        out.append(
            Result(
                step,
                "M2",
                p,
                a,
                verdict(ok, p, signed_claim=True),
                observed=obs,
                reason="every expectation of this step held"
                if ok
                else "not observed: " + "; ".join(k for k, v in parts.items() if not v),
            )
        )
    return out


def sweep_probe_document(stdout: str, stderr: str) -> dict | None:
    """The probe's JSON evidence document from the launcher's output, or None.

    `driver/sweep_probe.sh` tees the probe's one-line JSON document to stderr and exits
    non-zero unless its verdict is PASS, so the document is read from the last JSON line
    of either stream rather than from the exit status.
    """
    for line in reversed((stdout + "\n" + stderr).splitlines()):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            try:
                doc = json.loads(line)
            except ValueError:
                continue
            if isinstance(doc, dict) and "verdict" in doc:
                return doc
    return None


def c_sweep_consumer(p: str) -> list[Result]:
    """S03 (lane L1): the odoo-gl consumer runs the enrichment sweep through real Gate.

    The probe (probes/sweep_consumer_probe.py) submits `enrichment-sweep` for synthneutral,
    waits for EIE's run (CEG `health-assess` through Gate, canonical converge with the pinned
    cartridge on the deterministic provider), pages `enrichment-sweep-results`, replays the key
    and reads cross-tenant. Its verdict maps one to one: PASS -> PASS (on the target profile),
    FAIL -> FAIL, BLOCKED -> BLOCKED; no document -> NOT_RUN.
    """
    a = (
        "S03: the odoo-gl consumer submits enrichment-sweep, EIE assesses through CEG health-assess "
        "and converges with the pinned cartridge, and the consumer pages the stored results"
    )
    r = sh(["bash", str(HERE / "driver" / "sweep_probe.sh"), json.dumps({})], timeout=600)
    doc = sweep_probe_document(r.stdout, r.stderr)
    if doc is None:
        why = f"launcher rc {r.returncode}: {redact(r.stderr or r.stdout)[-400:]}"
        return [not_run("S03", "L1", p, a, why)]
    reasons = [str(x) for x in doc.get("reasons") or []]
    obs = {
        key: doc.get(key)
        for key in ("verdict", "reasons", "sweep_id", "results", "pages", "stats", "key")
    }
    obs["launcher_rc"] = r.returncode
    probe_verdict = doc.get("verdict")
    if probe_verdict == "BLOCKED":
        return [Result("S03", "L1", p, a, "BLOCKED", reason="; ".join(reasons), observed=obs)]
    return [
        Result(
            "S03",
            "L1",
            p,
            a,
            verdict(probe_verdict == "PASS", p, signed_claim=True),
            reason="; ".join(reasons) or "probe verdict PASS",
            observed=obs,
        )
    ]


# ── N19: joint retraction v1 through Gate (EIE N17/N17b, CEG #660 M2-L3) ─────────────────────
# CEG's hand-off: docs/campaigns/ceg-m2-adaptive-graph-intelligence-12-03-26/lanes/M2-L3/EVIDENCE.md.
# Lane SPEC: docs/campaigns/eie-capability-realization-ii-12-03-26/lanes/N19_RETRACTION_RAIL.md.

#: The rule CEG's synthneutral pack authorizes; its finding is the one retracted.
N19_RULE = "infer_geography_from_postal_code"
#: The governed value EIE's rule derives from the seeded region (SPEC B2). Inside the case's window
#: only, the cartridge EIE loads is the overlay below: band graph-only, plus the rule.
N19_DERIVED_FIELD = "band"
# The stored stale-write guard on CEG's synthneutral Station; every enriched row advances it.
N19_VERSION_PROPERTY = "sync_version"
#: EIE's own rule over the region CEG seeds; applied only in the window (n19_overlay).
N19_EIE_RULE = {
    "rule_id": "n19-band-from-region-west",
    "conditions": [{"field": "region", "operator": "EQUALS", "value": "West"}],
    "outputs": [
        {"field": N19_DERIVED_FIELD, "value_expr": "west", "derivation_type": "classification"}
    ],
    "confidence": 0.9,
    "priority": 10,
    "rule_or_model_version": "synthneutral-rail-n19",
}
#: The cartridge EIE serves the rail (scripts/rail.sh assemble_domains copies it here at `up`).
N19_EIE_CARTRIDGE = STATE / "eie_domains" / "synthneutral" / "spec.yaml"
#: A postal code the rule maps to no region: the premise of the accepted finding is superseded.
N19_NON_US_POSTAL_CODE = "SW1A 1AA"
N19_SETTLE_S = 90.0
N19_WITHDRAWAL_S = 120.0


def n19_finding_identity(wire_key: str, entity_id: str, field_name: str, rule: str) -> str:
    """EIE's internal key of one CEG finding (app/services/graph_return_channel.finding_identity)."""
    material = "|".join((wire_key, entity_id, field_name, rule))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def n19_target_rows(entity_id: str) -> list[dict]:
    """EIE's graph-return targets for one synthneutral entity, with their finding keys."""
    rows = psql(
        "select field_name, rule, producer_key, coalesce(finding_key, ''), state, coalesce(reason, '') "
        "from graph_return_targets "
        f"where tenant_id='synthneutral' and entity_id='{entity_id}' order by created_at"
    )
    keys = ("field", "rule", "producer_key", "finding_key", "state", "reason")
    return [dict(zip(keys, (r.split("|") + [""] * 6)[:6], strict=False)) for r in rows]


def n19_intents(entity_id: str) -> list[dict]:
    """EIE's graph-sync intents for one synthneutral entity, oldest first, lineage included."""
    rows = psql(
        "select json_build_object('seq', seq, 'origin', origin, 'state', state, "
        "'fields', fields, 'field_lineage', field_lineage, 'last_ack', last_ack, "
        "'last_error', last_error) from graph_sync_intents "
        f"where tenant_id='synthneutral' and entity_id='{entity_id}' order by seq"
    )
    out = []
    for r in rows:
        try:
            out.append(json.loads(r))
        except ValueError:
            continue
    return out


def n19_retractions(entity_id: str) -> list[dict]:
    rows = psql(
        "select retracts_key, field_name, rule, state, withdrawals from graph_retractions "
        f"where tenant_id='synthneutral' and entity_id='{entity_id}' order by created_at"
    )
    keys = ("retracts_key", "field", "rule", "state", "withdrawals")
    return [dict(zip(keys, (r.split("|") + [""] * 5)[:5], strict=False)) for r in rows]


def rv1_finding_retained(targets: list[dict], wire_key: str, entity_id: str) -> bool:
    """RV-1: EIE retained CEG's region finding keyed by CEG's wire key (N17b)."""
    if not wire_key:
        return False
    want = n19_finding_identity(wire_key, entity_id, "region", N19_RULE)
    return any(
        t["field"] == "region"
        and t["rule"] == N19_RULE
        and t["producer_key"] == wire_key
        and t["finding_key"] == want
        for t in targets
    )


def rv2_lineage_recorded(intent: dict | None, field_name: str, identity: str) -> bool:
    """RV-2: the converge sent the derived value, enriched, and recorded it needs the finding."""
    if not intent or intent.get("origin") != "converge":
        return False
    fields = intent.get("fields") or {}
    entry = (intent.get("field_lineage") or {}).get(field_name) or {}
    return (
        fields.get(field_name) is not None
        and fields.get(f"{field_name}_provenance") == "enriched"
        and fields.get("line_provenance") == "enriched"
        and entry.get("findings") == [identity]
        and entry.get("provider_evidence") is False
    )


def rv3_retraction_recorded(retractions: list[dict], identity: str) -> bool:
    """RV-3: exactly one retraction of the finding, recorded with a withdrawal queued."""
    mine = [r for r in retractions if r["retracts_key"] == identity]
    return len(mine) == 1 and mine[0]["state"] == "withdrawal_queued"


def rv4_withdrawal_row(withdrawal: dict | None, source_seq: int, field_name: str) -> bool:
    """RV-4: one withdrawal intent naming only the field, no value, at a strictly higher version."""
    if not withdrawal or withdrawal.get("origin") != "retraction":
        return False
    fields = withdrawal.get("fields") or {}
    return (
        fields == {"withdrawn_fields": [field_name], "line_provenance": "enriched"}
        and int(withdrawal.get("seq") or 0) > source_seq
        and all(v is not None for v in fields.values())
    )


def rv5_withdrawn(
    ack: dict | None,
    entity_id: str,
    field_name: str,
    node: dict,
    before: dict | None = None,
) -> bool:
    """RV-5: CEG's ack reports the field withdrawn, and the graph no longer holds its value.

    With ``before`` (the station as it stood before the withdrawal), R6 holds to CEG's owner
    contract (M2-L3 SPEC.md:22; engine/sync/generator.py ``_withdrawal_clauses`` at d5493ec9):
    the value is gone; ``<F>_confidence`` is gone or, when capture is off, untouched;
    ``<F>_provenance`` is retained and still ``enriched``; every ``sync_version*`` property
    strictly increases; and every other property is unchanged.
    """
    block = (ack or {}).get("withdrawals") or {}
    reported = {"id": entity_id, "field": field_name} in (block.get("withdrawn") or [])
    gone = node.get(field_name) is None
    if before is None:
        return reported and gone
    provenance = f"{field_name}_provenance"
    confidence = f"{field_name}_confidence"
    retained = node.get(provenance) == "enriched" and before.get(provenance) == "enriched"
    confidence_ok = node.get(confidence) is None or node.get(confidence) == before.get(confidence)
    versions = {k for k in {*node, *before} if k.startswith(N19_VERSION_PROPERTY)}
    advanced = all(_n19_version_advanced(before.get(k), node.get(k)) for k in versions)
    owned = {field_name, provenance, confidence, *versions}
    rest_after = {k: v for k, v in node.items() if k not in owned}
    rest_before = {k: v for k, v in before.items() if k not in owned}
    return (
        reported and gone and retained and confidence_ok and advanced and rest_after == rest_before
    )


def _n19_version_advanced(before: object, after: object) -> bool:
    """The withdrawal row is an enriched row at a strictly higher sync_version (RV-4).

    CEG's synthneutral Station stores ``sync_version`` (its stale-write guard), so R4 and the
    withdrawal move it between R3's read and the read after: it may only go up. Absent on both
    sides, there is nothing to compare.
    """
    if before is None and after is None:
        return True
    try:
        return int(str(after)) > int(str(before))
    except (TypeError, ValueError):
        return False


def rv6_kept(withdrawals_for_entity: int, before: object, after: object) -> bool:
    """RV-6: a value with provider evidence is never withdrawn, and the graph still holds it."""
    return withdrawals_for_entity == 0 and before is not None and before == after


def rv7_not_newer(answer: dict, entity_id: str, before: dict, after: dict) -> bool:
    """RV-7: an equal-version replay is a no-op CEG reports as withdrawal_not_newer."""
    payload = answer.get("payload") if isinstance(answer.get("payload"), dict) else answer
    rows = (payload or {}).get("rows") or []
    noop = any(
        isinstance(r, dict)
        and r.get("id") == entity_id
        and r.get("reason") == "withdrawal_not_newer"
        for r in rows
    )
    return noop and before == after


def n19_station(station: str) -> dict:
    """One Station's stored scalar properties (synthneutral) as plain strings; {} when absent.

    cypher-shell's plain format prints a string value inside double quotes, so ``toString``
    reads back ``"enriched"`` and ``"19"``. RV-5 compares these values with unquoted literals
    (``enriched``, the R4 postal code) and parses the version as an integer, so the quotes are
    removed here, once, for every key and value.
    """
    rows = cypher(
        "synthneutral",
        f"MATCH (s:Station {{station_id:'{station}'}}) UNWIND keys(s) AS k "
        "RETURN k, toString(s[k]) ORDER BY k",
    )
    return {r[0].strip('"'): _unquote(", ".join(r[1:])) for r in rows if len(r) >= 2}


def _unquote(value: str) -> str:
    """One cypher-shell plain string value without its surrounding double quotes."""
    if len(value) >= 2 and value.startswith('"') and value.endswith('"'):
        return value[1:-1]
    return value


def n19_overlay(spec_text: str) -> str:
    """The rail cartridge as EIE serves it inside the case's window (declared Rig).

    The derived field becomes graph-only, so the provider is planned for it only when a run turns
    the toggle on, and EIE gains one rule deriving it from the region CEG seeds. Everything else
    is the committed cartridge, which stays byte-identical outside the window (and is what CEG's
    TEST_ONLY.json mirrors).
    """
    try:
        import yaml  # only this case edits YAML; the rail's host interpreter may lack it
    except ImportError as exc:
        raise ProbeError("the retraction window needs PyYAML on the rail host") from exc
    spec = yaml.safe_load(spec_text)
    (station,) = [n for n in spec["ontology"]["nodes"] if n["label"] == "Station"]
    for prop in station["properties"]:
        if prop["name"] == N19_DERIVED_FIELD:
            prop["graphonly"] = True
    spec["inference_rules"] = [*(spec.get("inference_rules") or []), dict(N19_EIE_RULE)]
    return yaml.safe_dump(spec, sort_keys=False)


def _n19_window(enabled: bool, committed: bytes | None = None) -> dict:
    """Recreate EIE and the graph worker with joint retraction v1 on (or back off) and wait ready.

    On: EIE's cartridge is the overlay. Off: the committed bytes are restored first.
    """
    if enabled:
        N19_EIE_CARTRIDGE.write_text(n19_overlay(N19_EIE_CARTRIDGE.read_text(encoding="utf-8")))
    elif committed is not None:
        N19_EIE_CARTRIDGE.write_bytes(committed)
    env = {"GL_RETRACTION": "true" if enabled else "false"}
    up = rail(
        "compose",
        "up",
        "-d",
        "--no-deps",
        "--force-recreate",
        "graph",
        "enrichment-engine",
        extra_env=env,
    )
    rec = wait_ready()
    if up.returncode != 0 or not rec.get("ready"):
        msg = f"retraction window {'on' if enabled else 'off'}: rc {up.returncode}, {rec}"
        if enabled:
            raise ProbeError(msg)
        raise StackUnusableError(msg)
    return rec


def _n19_wait(
    read: Callable[[], object], done: Callable[[object], bool], budget_s: float
) -> object:
    deadline = time.monotonic() + budget_s
    value = read()
    while not done(value) and time.monotonic() < deadline:
        time.sleep(3.0)
        value = read()
    return value


def _n19_latest(intents: list[dict], origin: str) -> dict | None:
    mine = [i for i in intents if i.get("origin") == origin]
    return mine[-1] if mine else None


def _n19_station_flow(eid: str, *, provider_answers_field: bool) -> dict:
    """R1-R4 for one Station. ``provider_answers_field`` puts the derived field in the schema (K)."""
    base = {**REQUIRED_SCHEMA["synthneutral"]}
    with_code = {**base, "postal_code": "string"}
    # The consuming converge does not name region: the deterministic provider echoes every
    # value the entity carries, so naming it would list the seeded region as provider
    # evidence and nothing would be derived purely from CEG's finding. The graph-only
    # derived field is named only for T, so only T's value has provider evidence.
    consume = dict(with_code)
    if provider_answers_field:
        consume[N19_DERIVED_FIELD] = "string"
    flow: dict = {}
    since = stamp()
    flow["r1"] = drive("execute", converge_payload(eid, "synthneutral", schema=base))
    flow["r1_leg"] = wait_leg_resolved(since, eid, N19_SETTLE_S)
    since = stamp()
    extra = {"postal_code": P22_POSTAL_CODE}
    flow["r2"] = drive(
        "execute", converge_payload(eid, "synthneutral", extra=extra, schema=with_code)
    )
    flow["obligation"] = _wait_obligation_settled(eid, N19_SETTLE_S)
    flow["r2_leg"] = wait_leg_resolved(since, eid, N19_SETTLE_S)
    flow["targets_r2"] = n19_target_rows(eid)
    since = stamp()
    payload = converge_payload(eid, "synthneutral", extra=extra, schema=consume)
    payload["payload"]["graph_only_targets"] = True
    flow["r3"] = drive("execute", payload)
    flow["r3_leg"] = wait_leg_resolved(since, eid, N19_SETTLE_S)
    flow["intents_r3"] = n19_intents(eid)
    flow["node_r3"] = n19_station(eid)
    since = stamp()
    moved = {"postal_code": N19_NON_US_POSTAL_CODE}
    flow["r4"] = drive(
        "execute", converge_payload(eid, "synthneutral", extra=moved, schema=with_code)
    )
    flow["r4_leg"] = wait_leg_resolved(since, eid, N19_SETTLE_S)
    flow["retractions"] = _n19_wait(lambda: n19_retractions(eid), bool, N19_SETTLE_S)
    flow["graph_results_r4"] = gate_events(since, "graph-inference-result")
    return flow


def c_retraction_v1(p: str) -> list[Result]:
    """RV-1..RV-7: CEG retracts a finding, EIE withdraws only what was derived purely from it.

    Station S: CEG asserts region West from postal code 94105 (RV-1); a consuming converge seeds
    it and EIE's rail rule derives the governed graph-only field from it, sent enriched with its
    lineage (RV-2); the postal code moves off the US, CEG sends op: retract for the finding and EIE
    records it (RV-3); EIE's recovery sends one withdrawal row at a higher version (RV-4); CEG's
    ack reports the field withdrawn and the graph no longer holds it (RV-5). Station T asks the
    provider for the field, so its value has provider evidence and is kept (RV-6). Rig: the driver
    replays S's withdrawal row at the same version, signed as EIE (as P17/P19), and CEG reports a
    withdrawal_not_newer no-op (RV-7). Joint retraction v1 is on only inside this case's window.
    """
    ids = ("RV-1", "RV-2", "RV-3", "RV-4", "RV-5", "RV-6", "RV-7")
    a = "joint retraction v1: retract, withdraw, keep, and an equal-version no-op through Gate"
    s_id = f"sn-rt-{uuid.uuid4().hex[:6]}"
    t_id = f"sn-rk-{uuid.uuid4().hex[:6]}"
    obs: dict = {"station_withdrawn": s_id, "station_kept": t_id}
    try:
        obs["operator_step"] = {"ceg_admin_init_schema": ceg_init_schema("synthneutral")}
        committed = N19_EIE_CARTRIDGE.read_bytes()
        obs["window_on"] = _n19_window(True)
        try:
            s = _n19_station_flow(s_id, provider_answers_field=False)
            t = _n19_station_flow(t_id, provider_answers_field=True)
            withdrawal = _n19_wait(
                lambda: _n19_latest(n19_intents(s_id), "retraction"),
                lambda w: bool(w) and w.get("state") in ("acknowledged", "failed_terminal"),
                N19_WITHDRAWAL_S,
            )
            node_after = n19_station(s_id)
            t_node_after = n19_station(t_id)
            replay_before = n19_station(s_id)
            replay = {}
            if isinstance(withdrawal, dict) and withdrawal.get("state") == "acknowledged":
                row = {
                    "station_id": s_id,
                    "line_provenance": "enriched",
                    "sync_version": int(withdrawal["seq"]),
                    "withdrawn_fields": [N19_DERIVED_FIELD],
                }
                replay = drive(
                    "execute",
                    {
                        "action": "sync",
                        "tenant": "synthneutral",
                        "key_id": "eie-gl",
                        "idempotency_key": f"gl-rt-replay-{uuid.uuid4().hex[:8]}",
                        "payload": {"entity_type": "stations", "batch": [row]},
                    },
                )
            replay_after = n19_station(s_id)
        finally:
            obs["window_off"] = _n19_window(False, committed)
    except ProbeError as exc:
        return [not_run(rid, "N19", p, a, str(exc), **obs) for rid in ids]

    wire_key = s["obligation"].get("wire_key") or s["obligation"].get("accepted_key") or ""
    identity = n19_finding_identity(wire_key, s_id, "region", N19_RULE)
    source = _n19_latest(s["intents_r3"], "converge")
    source_seq = int((source or {}).get("seq") or 0)
    w = withdrawal if isinstance(withdrawal, dict) else None
    t_wire_key = t["obligation"].get("wire_key") or t["obligation"].get("accepted_key") or ""
    t_identity = n19_finding_identity(t_wire_key, t_id, "region", N19_RULE)
    t_retractions = n19_retractions(t_id)
    # K: T's finding must itself be retracted, or "kept" proves nothing.
    t_retracted = any(r.get("retracts_key") == t_identity for r in t_retractions)
    t_withdrawals = [r for r in t_retractions if r.get("withdrawals") not in ("", "0")]
    # R6: S before the withdrawal is S after R3 with R4's postal-code move applied.
    s_before = dict(s["node_r3"])
    if "postal_code" in s_before:
        s_before["postal_code"] = N19_NON_US_POSTAL_CODE
    checks = {
        "RV-1": rv1_finding_retained(s["targets_r2"], wire_key, s_id),
        "RV-2": rv2_lineage_recorded(source, N19_DERIVED_FIELD, identity),
        "RV-3": rv3_retraction_recorded(s["retractions"], identity),
        "RV-4": rv4_withdrawal_row(w, source_seq, N19_DERIVED_FIELD),
        "RV-5": rv5_withdrawn(
            (w or {}).get("last_ack"), s_id, N19_DERIVED_FIELD, node_after, before=s_before
        ),
        "RV-6": t_retracted
        and rv6_kept(
            len(t_withdrawals),
            t["node_r3"].get(N19_DERIVED_FIELD),
            t_node_after.get(N19_DERIVED_FIELD),
        ),
        "RV-7": bool(replay) and rv7_not_newer(replay, s_id, replay_before, replay_after),
    }
    obs.update(
        {
            "S": s,
            "T": t,
            "withdrawal_intent": w,
            "station_after": node_after,
            "kept_station_after": t_node_after,
            "replay": replay,
            "checks": checks,
        }
    )
    return [
        Result(
            rid,
            "N19",
            p,
            a,
            verdict(ok, p, signed_claim=True),
            observed=obs,
            reason="observed" if ok else f"not observed: {rid}",
        )
        for rid, ok in checks.items()
    ]


# ── IV-R1E: single enrichment (`enrich`, `enrich-and-sync`) through Gate ──────────────────────
#
# Campaign IV row 1 proof gap (lanes/IV_R1E_ENRICH_RAIL.md). The consumer odoo-gl calls `enrich`
# on plasticos; EIE answers on the deterministic provider (L9_ENVIRONMENT=test, D-1): no relay,
# no key, no paid call.

ENRICH_SCHEMA = {"name": "string", "capacity_tons_month": "float", "tier": "string"}
# Unauthorized callers: a known consumer whose policy omits `enrich`, and a key Gate does not hold.
ENRICH_REFUSALS = {
    "op-gl": (403, "action_not_permitted"),
    "rogue-gl": (400, "invalid_transport_packet"),
}
ENRICH_AND_SYNC_POLICY_GAP = (
    "Gate refuses enrich-and-sync from odoo-gl: the rail's caller policy "
    "(compose.gate_loop.yml L9_KEY_ALLOWED_ACTIONS_JSON) grants it to no consumer; "
    "CTO-QUESTION IV-R1E"
)


def enrich_payload(entity_id: str, action: str = "enrich") -> dict:
    """One plasticos `enrich` request body (EnrichRequest) for a fresh TEST_ONLY Facility."""
    return {
        "entity": {"id": entity_id, "facility_id": entity_id, "name": f"TEST_ONLY {entity_id}"},
        "entity_id": entity_id,
        "object_type": "plasticos",
        "domain": "plasticos",
        "node_label": "Facility",
        "objective": f"TEST_ONLY gate_loop {action}",
        "schema": dict(ENRICH_SCHEMA),
        "max_variations": 2,
        "consensus_threshold": 0.8,
    }


def judge_enrich(r: dict, request: dict) -> dict[str, bool]:
    """IV-R1-E1 checks over one driver `execute` result (pure; no rail).

    Routed and signed: Gate dispatched the consumer's call to enrichment-engine and answered with
    a response it signed (`gate-gl`, verified by the driver against Gate's key). Enriched: every
    requested field came back. Provenance: Gate's packet provenance names the consumer origin;
    `feature_vector` lists each enriched field with a confidence; `enrichment_payload.raw` names
    the provider and the fields it produced, and each such value is the one returned. A requested
    field the provider did not produce is the request's own value, echoed unchanged.
    """
    resp, pl = r.get("response") or {}, r.get("payload") or {}
    requested = set(request["schema"])
    fields = pl.get("fields") or {}
    fv = pl.get("feature_vector") or {}
    raw = (pl.get("enrichment_payload") or {}).get("raw") or []
    conf = fv.get("per_field_confidence") or {}
    produced: dict[str, object] = {}
    for item in raw:
        if isinstance(item, dict):
            for name in item.get("synthetic_fields") or []:
                produced[name] = (item.get("fields") or {}).get(name)
    prov = resp.get("provenance") or {}
    echoed = requested - set(produced)
    return {
        "routed by Gate to enrichment-engine": (
            r.get("ok") is True
            and resp.get("source_node") == "enrichment-engine"
            and resp.get("action") == "enrich"
            and resp.get("tenant") == "plasticos"
            and (resp.get("generation") or 0) >= 2
        ),
        "response signed by Gate (gate-gl) and verified": (
            resp.get("signing_key_id") == "gate-gl" and r.get("gate_signature_valid") is True
        ),
        "packet provenance names the consumer origin": (
            prov.get("resolved_by_gate") is True
            and prov.get("requested_action") == "enrich"
            and prov.get("original_source_node") == "odoo"
        ),
        "state completed": pl.get("state") == "completed",
        "every requested field returned": all(
            fields.get(f) not in (None, "", [], {}) for f in requested
        ),
        "feature_vector lists each requested field as enriched, with a confidence": (
            requested <= set(fv.get("fields_enriched") or [])
            and all(isinstance(conf.get(f), int | float) and 0 <= conf[f] <= 1 for f in requested)
        ),
        "enrichment_payload names the deterministic provider": bool(raw)
        and all(isinstance(i, dict) and i.get("provider") == "deterministic" for i in raw),
        "each provider-produced field is the value returned": bool(produced)
        and set(produced) <= requested
        and all(fields.get(f) == v for f, v in produced.items()),
        "each field not produced is the request's own value": all(
            fields.get(f) == request["entity"].get(f) for f in echoed
        ),
    }


def judge_refusal(cell: dict, expected: tuple[int, str], gate_events: list[dict]) -> bool:
    """IV-R1-E2: Gate refused the caller with the expected status and code, and dispatched nothing
    for that request (no gate.completed correlated to its packet id). Pure; no rail."""
    status, code = expected
    detail = ((cell.get("body") or {}).get("detail") or {}) if isinstance(cell, dict) else {}
    return (
        cell.get("http_status") == status
        and detail.get("code") == code
        and "payload" not in cell
        and not any(e.get("event") == "gate.completed" for e in gate_events)
    )


def c_enrich_single(p: str) -> list[Result]:
    """IV-R1-E1/E2/E3: single enrichment through real Gate on plasticos (deterministic provider)."""
    a1 = (
        "consumer odoo-gl calls enrich on plasticos through Gate: Gate routes it to "
        "enrichment-engine and returns a response it signed; the response carries every requested "
        "field and its provenance (Gate origin, per-field enrichment and confidence, provider and "
        "the fields it produced); EIE persisted the result; plain enrich made no graph write "
        "(no Facility in Neo4j for the entity)"
    )
    a2 = (
        "unauthorized callers are refused by Gate before dispatch: op-gl (a consumer whose policy "
        "omits enrich, 403 action_not_permitted) and rogue-gl (a key Gate does not hold, 400); "
        "neither request reaches EIE"
    )
    a3 = (
        "consumer odoo-gl calls enrich-and-sync through Gate and receives a signed completed "
        "response; the Facility row takes the documented path: EIE records "
        "graph_write_requires_converge for the entity (two-writer row: only converge writes it) "
        "and Neo4j holds no Facility for it"
    )
    since = stamp()
    eid = fresh_facility_ref("enrich")
    request = enrich_payload(eid)
    r = drive("execute", {"action": "enrich", "tenant": "plasticos", "payload": request})
    checks1 = judge_enrich(r, request)
    try:
        persisted = psql(f"select count(*) from enrichment_results where entity_id='{eid}'")
        # Plain `enrich` must not write the graph (two-writer Facility row: only converge
        # writes it). The graph leg runs detached after the answer, so read Neo4j after the
        # same window E3 allows it.
        time.sleep(8)
        graph1 = facility("plasticos", eid)
    except ProbeError as exc:
        return [
            not_run("IV-R1-E1", "IV-R1", p, a1, str(exc), entity_id=eid),
            not_run("IV-R1-E2", "IV-R1", p, a2, "positive control not read back", entity_id=eid),
            not_run("IV-R1-E3", "IV-R1", p, a3, "positive control not read back", entity_id=eid),
        ]
    checks1["EIE persisted the result (enrichment_results)"] = persisted == ["1"]
    checks1["plain enrich made no graph write (no Facility in Neo4j)"] = (
        graph1["facility_count"] == 0
    )
    root = (r.get("response") or {}).get("root_id")
    e1_events = gate_events_for(since, str(root)) if root else []
    checks1["Gate recorded the dispatch as completed"] = any(
        ev.get("event") == "gate.completed" for ev in e1_events
    )
    failed1 = [k for k, v in checks1.items() if not v]
    res1 = Result(
        "IV-R1-E1",
        "IV-R1",
        p,
        a1,
        verdict(not failed1, p, signed_claim=True),
        reason="failed: " + "; ".join(failed1) if failed1 else "",
        observed={
            "entity_id": eid,
            "checks": checks1,
            "execute": {k: r.get(k) for k in ("ok", "elapsed_s", "error", "gate_signature_valid")},
            "response": r.get("response"),
            "payload": r.get("payload"),
            "eie_persisted_rows": persisted,
            "graph": graph1,
            "gate_events": e1_events,
        },
    )

    cells: dict[str, dict] = {}
    checks2: dict[str, bool] = {}
    for key_id, expected in ENRICH_REFUSALS.items():
        neg = fresh_facility_ref("enrich_refused")
        cell = drive(
            "post_signed",
            {
                "action": "enrich",
                "tenant": "plasticos",
                "key_id": key_id,
                "payload": enrich_payload(neg),
            },
        )
        pid = str(cell.get("request_packet_id") or "")
        events = gate_events_for(since, pid) if pid else []
        try:
            reached = psql(f"select count(*) from enrichment_results where entity_id='{neg}'")
        except ProbeError as exc:
            return [
                res1,
                not_run("IV-R1-E2", "IV-R1", p, a2, str(exc), cells=cells),
                not_run("IV-R1-E3", "IV-R1", p, a3, "E2 probe failed"),
            ]
        cells[key_id] = {**cell, "entity_id": neg, "gate_events": events, "eie_rows": reached}
        checks2[f"{key_id} refused {expected[0]} {expected[1]}, not dispatched"] = judge_refusal(
            cell, expected, events
        )
        checks2[f"{key_id} request never reached EIE"] = reached == ["0"]
    failed2 = [k for k, v in checks2.items() if not v]
    # The refusals are evidence only if the authorized caller's own call got through: Gate
    # routed odoo-gl's enrich to EIE and returned a response it signed. E1's other checks
    # (fields, provenance, the graph) do not bear on whether Gate refuses an unauthorized one.
    control_ok = (
        checks1["routed by Gate to enrichment-engine"]
        and checks1["response signed by Gate (gate-gl) and verified"]
    )
    if not control_ok:
        res2 = not_run(
            "IV-R1-E2",
            "IV-R1",
            p,
            a2,
            "positive control failed: enrich from odoo-gl was not routed and signed by Gate, so "
            "the refusals are not evidence",
            checks=checks2,
            cells=cells,
        )
    else:
        res2 = Result(
            "IV-R1-E2",
            "IV-R1",
            p,
            a2,
            verdict(not failed2, p, signed_claim=True),
            reason="failed: " + "; ".join(failed2) if failed2 else "",
            observed={"checks": checks2, "cells": cells},
        )

    sid = fresh_facility_ref("enrich_and_sync")
    since3 = stamp()
    s = drive(
        "post_signed",
        {
            "action": "enrich-and-sync",
            "tenant": "plasticos",
            "key_id": "odoo-gl",
            "payload": enrich_payload(sid, "enrich-and-sync"),
        },
    )
    body = (s.get("body") or {}) if isinstance(s.get("body"), dict) else {}
    obs3: dict = {"entity_id": sid, "post": s}
    if s.get("http_status") == 403 and (body.get("detail") or {}).get("code") == (
        "action_not_permitted"
    ):
        res3 = Result(
            "IV-R1-E3", "IV-R1", p, a3, "BLOCKED", reason=ENRICH_AND_SYNC_POLICY_GAP, observed=obs3
        )
        return [res1, res2, res3]
    time.sleep(8)
    try:
        g = facility("plasticos", sid)
        eie3 = logs("l9e2e-eie", since3, (sid,), limit=None)
    except ProbeError as exc:
        return [res1, res2, not_run("IV-R1-E3", "IV-R1", p, a3, str(exc), **obs3)]
    resp3, pl3 = s.get("response") or {}, s.get("payload") or {}
    checks3 = {
        "signed completed response from enrichment-engine": (
            s.get("http_status") == 200
            and s.get("gate_signature_valid") is True
            and resp3.get("signing_key_id") == "gate-gl"
            and resp3.get("source_node") == "enrichment-engine"
            and pl3.get("state") == "completed"
        ),
        "EIE recorded graph_write_requires_converge for the entity": any(
            "graph_write_requires_converge" in ln for ln in eie3
        ),
        "Neo4j holds no Facility for the entity": g["facility_count"] == 0,
    }
    failed3 = [k for k, v in checks3.items() if not v]
    obs3.update(checks=checks3, graph=g, eie_log=eie3[-20:])
    res3 = Result(
        "IV-R1-E3",
        "IV-R1",
        p,
        a3,
        verdict(not failed3, p, signed_claim=True),
        reason="failed: " + "; ".join(failed3) if failed3 else "",
        observed=obs3,
    )
    return [res1, res2, res3]


# ── N22: conflict carrier v1 through Gate (D16; CEG M2-L5B #664, EIE N20 #544) ──
# CEG's hand-off: docs/campaigns/ceg-m2-adaptive-graph-intelligence-12-03-26/lanes/M2-L5B/EVIDENCE.md
# "Rail hand-off". The global pin (tests/contracts/ceg_revision.py) stays where it is; this case
# alone needs CEG M2-L5B, so it runs only on a rail whose graph image is this revision (CTO ANSWER).
CONFLICT_MARKER_CEG_REVISION = "576b2df6922c8de96a3c843b6349dbbf7e81d998"
CM_FIELD = "band"
CM_OBSERVED = "B-obs"
CM_OBSERVATIONS = (("B-x", 0.6), ("B-y", 0.4))
CM_CARRIER_SOURCES = frozenset({"observation", "claim", "inference"})
CM_SETTLE_S = 15.0
CM_EIE_ENV = "GL_EIE_CONFLICT_MARKER"
CM_NOT_OBSERVABLE = {
    "CM-4": {
        "status": "UNKNOWN",
        "verdict": "NOT OBSERVABLE ON RAIL",
        "expected": "F_state: unknown is stored as an annotation and never clears an observed value",
        "reason": (
            "EIE sends F_state: unknown only for a requested field no reply answered; the rail's "
            "deterministic provider answers every target, and the only run that leaves fields unknown "
            "(budget exhausted) is degraded and never synced. A stand-in writer signing as EIE would "
            "prove nothing about EIE. CEG's M2-L5B L5B-4 integration test covers the storage"
        ),
    },
}


def running_ceg_revision() -> str:
    """The revision label of the graph container's image ('' when it cannot be read)."""
    r = sh(
        [
            "docker",
            "inspect",
            "l9e2e-ceg",
            "--format",
            '{{index .Config.Labels "org.opencontainers.image.revision"}}',
        ],
        timeout=30,
    )
    return r.stdout.strip() if r.returncode == 0 else ""


def cm_converge_payload(station: str, observations: tuple[tuple[str, float], ...] = ()) -> dict:
    """A v2 converge of the Station's governed ``band``, with the consumer's observations."""
    key = f"gl:cm:{station}:{uuid.uuid4().hex[:8]}"
    payload: dict = {
        "contract": "eie.converge.request/v2",
        # The pin is the version the rail's EIE serves, read from its cartridge.
        "cartridge": {"id": "synthneutral", "version": cartridge_version("synthneutral")},
        "node": "Station",
        "subject": {"type": "station"},
        "targets": [{"field": CM_FIELD}],
        "entity": {"id": station, "station_id": station, "title": f"Station {station}"},
        "entity_id": station,
        "object_type": "synthneutral",
        "objective": "TEST_ONLY gate_loop conflict carrier",
        "max_variations": 2,
        "consensus_threshold": 0.8,
        "idempotency_key": key,
    }
    if observations:
        payload["observations"] = [
            {
                "field": CM_FIELD,
                "value": value,
                "source_kind": "crm_record",
                "source_ref": f"rail:cm:{station}:{i}",
                "confidence": confidence,
            }
            for i, (value, confidence) in enumerate(observations)
        ]
    return {
        "action": "converge",
        "tenant": "synthneutral",
        "key_id": "odoo-gl",
        "idempotency_key": key,
        "payload": payload,
    }


def cm_cell(cell: str) -> Any:
    """One cypher-shell plain cell as a Python value (a quoted string is unescaped)."""
    if cell == "NULL":
        return None
    try:
        return json.loads(cell)
    except ValueError:
        return cell


def cm_station(station: str) -> dict:
    """The Station's governed field, its provenance and its conflict-carrier annotation."""
    match = f"MATCH (s:Station {{station_id:'{station}'}}) "
    rows = cypher(
        "synthneutral",
        match + f"RETURN s.{CM_FIELD}, s.{CM_FIELD}_provenance, s.{CM_FIELD}_state",
    )
    if not rows:
        return {}
    value, provenance, state = (rows[0] + ["NULL"] * 3)[:3]
    # F_conflict is canonical JSON with ", " inside; cypher() splits on ", ", so it is read
    # alone and its cells joined back.
    stored = cypher("synthneutral", match + f"RETURN s.{CM_FIELD}_conflict")
    raw = cm_cell(", ".join(stored[0])) if stored else None
    try:
        conflict = json.loads(raw) if isinstance(raw, str) else None
    except ValueError:
        conflict = {"unparsed": raw}
    return {
        "value": cm_cell(value),
        "provenance": cm_cell(provenance),
        "state": cm_cell(state),
        "conflict": conflict,
    }


def cm_conflict_carries(conflict: Any) -> bool:
    """The stored candidates are the carrier's, as sent.

    2-8 well-formed candidates (a scalar value, a mapped source, a confidence in [0, 1]); the
    observation candidates are exactly the consumer's (value, confidence) pairs, so a dropped or
    altered confidence fails.
    """
    candidates = conflict.get("candidates") if isinstance(conflict, dict) else None
    if not isinstance(candidates, list) or not 2 <= len(candidates) <= 8:
        return False
    if not all(_cm_candidate_well_formed(c) for c in candidates):
        return False
    observed = sorted(
        (c["value"], round(float(c["confidence"]), 6))
        for c in candidates
        if c["source"] == "observation"
    )
    return observed == sorted((value, round(conf, 6)) for value, conf in CM_OBSERVATIONS)


def _cm_candidate_well_formed(c: Any) -> bool:
    if not isinstance(c, dict) or c.get("source") not in CM_CARRIER_SOURCES:
        return False
    value, conf = c.get("value"), c.get("confidence")
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return False
    return isinstance(conf, (int, float)) and not isinstance(conf, bool) and 0.0 <= conf <= 1.0


def cm_untouched(station: dict) -> bool:
    """The observed value is the fixture's and no annotation is stored."""
    return (
        station.get("value") == CM_OBSERVED
        and station.get("provenance") == "observed"
        and station.get("state") is None
        and station.get("conflict") is None
    )


def cm_match(ids: dict[str, str]) -> dict:
    """Consumer match through Gate: the run's stations' order, scores and conflicting_evidence."""
    r = drive(
        "execute",
        {
            "action": "match",
            "tenant": "synthneutral",
            "payload": {
                "query": {"kind_code": "K1"},
                "match_direction": "request_to_station",
                "top_n": M2_TOP_N,
            },
        },
    )
    pl = r.get("payload") or {}
    role_of = {v: k for k, v in ids.items()}
    order, scores, evidence = [], {}, {}
    for c in pl.get("candidates") or []:
        sid = (c.get("candidate") or {}).get("station_id")
        if sid in role_of:
            order.append(role_of[sid])
            scores[role_of[sid]] = c.get("score")
            evidence[role_of[sid]] = c.get("conflicting_evidence")
    return {
        "ok": r.get("ok") is True and pl.get("status") == "success",
        "order": tuple(order),
        "scores": scores,
        "conflicting_evidence": evidence,
        "error": r.get("error"),
    }


def cm_ranking_unchanged(before: dict, after: dict) -> bool:
    return (
        before.get("ok") is True
        and after.get("ok") is True
        and len(before.get("order") or ()) == 2
        and before["order"] == after["order"]
        and before["scores"] == after["scores"]
    )


def cm_lists_conflict(match: dict, role: str) -> bool:
    entries = (match.get("conflicting_evidence") or {}).get(role) or []
    return any(isinstance(e, dict) and e.get("field") == CM_FIELD for e in entries)


def _eie_carrier_env() -> str:
    r = sh(
        ["docker", "exec", "l9e2e-eie", "printenv", "L9_GRAPH_CONFLICT_MARKER_ENABLED"], timeout=30
    )
    return r.stdout.strip() if r.returncode == 0 else ""


def _eie_routable(budget_s: float = 180.0) -> bool:
    """EIE's container is healthy and Gate holds it healthy (registry), within the budget."""
    deadline = time.monotonic() + budget_s
    while time.monotonic() < deadline:
        health = sh(
            ["docker", "inspect", "l9e2e-eie", "--format", "{{.State.Health.Status}}"], timeout=30
        ).stdout.strip()
        entry = (registry_raw() or {}).get("enrichment-engine") or {}
        if health == "healthy" and entry.get("healthy") is True:
            return True
        time.sleep(5.0)
    return False


def set_eie_conflict_marker(on: bool) -> dict:
    """Recreate EIE with L9_GRAPH_CONFLICT_MARKER_ENABLED on or off, and prove it took.

    Rail fixture only (compose: ``${GL_EIE_CONFLICT_MARKER:-false}``). ProbeError when the
    recreate did not take; the caller turns a failed restore into StackUnusableError.
    """
    want = "true" if on else "false"
    if _eie_carrier_env() == want:
        return {"carrier": want, "recreated": False}
    r = rail(
        "compose",
        "up",
        "-d",
        "--no-deps",
        "--force-recreate",
        "enrichment-engine",
        extra_env={CM_EIE_ENV: want},
    )
    got = _eie_carrier_env()
    routable = _eie_routable()
    ready = wait_ready()
    if r.returncode != 0 or got != want or not routable or not ready.get("ready"):
        raise ProbeError(
            f"EIE carrier flag not set to {want} (rc {r.returncode}, env {got!r}, "
            f"routable {routable}, ready {ready})"
        )
    return {"carrier": want, "recreated": True, "ready": ready}


def cm_requirements(step: str, **parts: bool) -> dict[str, bool]:
    return {f"{step}: {k.replace('_', ' ')}": bool(v) for k, v in parts.items()}


def _cm_converge(station: str, observations: tuple[tuple[str, float], ...]) -> tuple[dict, bool]:
    """One v2 converge; whether EIE's graph leg for the Station synced (CEG's ack settled it)."""
    since = stamp()
    r = drive("execute", cm_converge_payload(station, observations))
    return r, wait_leg_resolved(since, station, P22_WITNESS_S)


def c_conflict_marker_v1(p: str) -> list[Result]:
    """Conflict carrier v1 on the rail: EIE marks a contested governed field, CEG stores it.

    Fixture: two fresh Stations with observed facts from the rail observed-writer fixture (stand-in
    for Odoo). CM-NEG with EIE's carrier off, CM-1..3 with it on; EIE's flag is restored to off
    at the end, and a failed restore stops the run. Runs only at CEG M2-L5B
    (CONFLICT_MARKER_CEG_REVISION). CM-4 (unknown) is recorded as not observable.
    """
    ids_all = tuple(CASE_IDS["conflict_marker_v1"])
    a = "conflict carrier v1 through Gate: marked, stored beside F, projected, cleared"
    running = running_ceg_revision()
    if running != CONFLICT_MARKER_CEG_REVISION:
        why = (
            f"the rail's graph image is {running[:12] or 'unreadable'}; this case runs only at CEG "
            f"{CONFLICT_MARKER_CEG_REVISION[:12]} (M2-L5B, the conflict carrier's CEG side)"
        )
        return [not_run(rid, "N22", p, a, why) for rid in ids_all]
    run = uuid.uuid4().hex[:6]
    ids = {"contested": f"st-cm-{run}", "plain": f"st-cmp-{run}"}
    sid = ids["contested"]
    steps: dict[str, dict] = {}
    req: dict[str, dict[str, bool]] = {}
    toggles: list[dict] = []
    try:
        ack = m2_observed_sync(
            m2_observed_row(sid, 1, title=f"Station {sid}", max_load=500.0, band=CM_OBSERVED),
            m2_observed_row(ids["plain"], 1, title=f"Station {ids['plain']}", max_load=300.0),
        )
        before = cm_match(ids)
        setup_ok = node_acked(ack, "synthneutral", "stations", 2)
        toggles.append(set_eie_conflict_marker(False))

        neg, _ = _cm_converge(sid, CM_OBSERVATIONS)
        time.sleep(CM_SETTLE_S)
        st_neg = cm_station(sid)
        steps["CM-NEG"] = {"converge": {k: neg.get(k) for k in ("ok", "error")}, "station": st_neg}
        req["CM-NEG"] = cm_requirements(
            "CM-NEG",
            fixture_acknowledged=setup_ok,
            converge_completed=_converge_completed(neg),
            graph_unchanged_no_marker=cm_untouched(st_neg),
        )

        toggles.append(set_eie_conflict_marker(True))
        c1, leg1 = _cm_converge(sid, CM_OBSERVATIONS)
        st1 = cm_station(sid)
        steps["CM-1"] = {
            "converge": {k: c1.get(k) for k in ("ok", "error")},
            "graph_leg_synced": leg1,
            "station": st1,
        }
        req["CM-1"] = cm_requirements(
            "CM-1",
            converge_completed=_converge_completed(c1),
            row_acknowledged=leg1,
            state_conflicting=st1.get("state") == "conflicting",
            candidates_stored_as_sent=cm_conflict_carries(st1.get("conflict")),
            observed_value_unchanged=(st1.get("value"), st1.get("provenance"))
            == (CM_OBSERVED, "observed"),
        )

        after = cm_match(ids)
        steps["CM-2"] = {"before": before, "after": after}
        req["CM-2"] = cm_requirements(
            "CM-2",
            conflicting_evidence_lists_the_field=cm_lists_conflict(after, "contested"),
            plain_station_lists_none=not cm_lists_conflict(after, "plain"),
            ranking_unchanged=cm_ranking_unchanged(before, after),
        )

        c3, leg3 = _cm_converge(sid, ())
        st3 = cm_station(sid)
        steps["CM-3"] = {
            "converge": {k: c3.get(k) for k in ("ok", "error")},
            "graph_leg_synced": leg3,
            "station": st3,
        }
        req["CM-3"] = cm_requirements(
            "CM-3",
            # Auditor #549: a clearing is only of a marker CM-1 read back as stored.
            marker_stored_before=st1.get("state") == "conflicting"
            and cm_conflict_carries(st1.get("conflict")),
            converge_completed=_converge_completed(c3),
            newer_enriched_row_acknowledged=leg3,
            marker_cleared_and_observed_value_kept=cm_untouched(st3),
        )
    except StackUnusableError:
        raise
    except ProbeError as exc:
        return [not_run(rid, "N22", p, a, str(exc), stations=ids, steps=steps) for rid in ids_all]
    finally:
        try:
            set_eie_conflict_marker(False)
        except ProbeError as exc:
            raise StackUnusableError(f"EIE carrier flag not restored to off: {exc}") from exc
    obs = {
        "stations": ids,
        "ceg_revision": running,
        "observed_writer": f"{M2_OBSERVED_KEY}: rail observed-writer fixture (stand-in for Odoo)",
        "eie_carrier_toggles": toggles,
        "steps": steps,
        "not_observable_on_rail": CM_NOT_OBSERVABLE,
        "requirements": req,
    }
    out = []
    for rid in ids_all:
        parts = req[rid]
        ok = all(parts.values())
        out.append(
            Result(
                rid,
                "N22",
                p,
                a,
                verdict(ok, p, signed_claim=True),
                observed=obs,
                reason="every expectation of this step held"
                if ok
                else "not observed: " + "; ".join(k for k, v in parts.items() if not v),
            )
        )
    return out


def _converge_completed(r: dict) -> bool:
    return r.get("ok") is True and (r.get("payload") or {}).get("state") == "completed"


CASES: dict[str, Callable[[str], list[Result]]] = {
    "isolation": c_isolation,
    "policy": c_policy,
    "negatives": c_negatives,
    "converge_plasticos": lambda p: c_converge_sync(p, "plasticos"),
    "converge_synthneutral": lambda p: c_converge_sync(p, "synthneutral"),
    "sync_rejects": c_sync_rejects,
    "match": c_match,
    "inference_dup": c_inference_dup,
    "ceg_down": c_ceg_down,
    "gate_restart": c_gate_restart,
    "rogue_signer": c_rogue_signer,
    "mixed_alg": c_mixed_alg,
    "registration": c_registration,
    "gate_rail_policy": c_gate_rail_policy,
    "feedback": c_feedback,
    "graph_trigger": c_graph_trigger,
    "sweep_consumer": c_sweep_consumer,
    "m2_first_proof": c_m2_first_proof,
    "retraction_v1": c_retraction_v1,
    "enrich_single": c_enrich_single,
    "conflict_marker_v1": c_conflict_marker_v1,
}

# Ledger case ids each scenario produces; test_gate_loop.py derives its expectations from this map.
CASE_IDS: dict[str, tuple[str, ...]] = {
    "isolation": ("P03",),
    "policy": ("P10",),
    "negatives": ("P11", "P13"),
    "converge_plasticos": ("P07", "P18"),
    "converge_synthneutral": ("P05",),
    "sync_rejects": ("P17", "P19"),
    "match": ("P33", "P34"),
    "inference_dup": ("P23",),
    "ceg_down": ("P14",),
    "gate_restart": ("P09",),
    "rogue_signer": ("P12",),
    "mixed_alg": ("MIX-ALG-01",),
    "registration": ("F-A1-05", "P11-owner-collision"),
    "gate_rail_policy": ("F-A1-11",),
    "feedback": ("P27", "P30"),
    "graph_trigger": ("P22",),
    "sweep_consumer": ("S03",),
    "m2_first_proof": ("M2-FP-1", "M2-FP-2", "M2-FP-3", "M2-FP-4", "M2-FP-5a"),
    "retraction_v1": ("RV-1", "RV-2", "RV-3", "RV-4", "RV-5", "RV-6", "RV-7"),
    "enrich_single": ("IV-R1-E1", "IV-R1-E2", "IV-R1-E3"),
    "conflict_marker_v1": ("CM-NEG", "CM-1", "CM-2", "CM-3"),
}


SDK_DIGEST_LINE = re.compile(r"\S+ \d+ [0-9a-f]{64}")
# The release the integrated rerun is judged at: Gate_SDK v1.3.4 (tag v1.3.4 = v1 = 5c1cfc20), as
# "<version> <file count> <code digest>" computed by sdk_digests() over src/constellation_node_sdk at
# that tag. GL_EXPECT_SDK names another release explicitly; it cannot be empty.
EXPECTED_SDK = "1.3.4 51 08b787178555e68532ea3f71500eb1e56c2ff03672febd2230a9e4f4add6f95e"


def sdk_pin(digests: dict, expected: str) -> dict:
    """Whether every process runs exactly the expected SDK code. Unavailable or different is a mismatch."""
    if not SDK_DIGEST_LINE.fullmatch(expected):
        msg = f"expected SDK line is not '<version> <files> <sha256>': {expected!r}"
        raise ValueError(msg)
    mismatched = {c: v for c, v in digests.items() if v != expected}
    return {
        "expected": expected,
        "match": bool(digests) and not mismatched,
        "mismatched": mismatched,
    }


def sdk_digests() -> dict:
    """Code digest per process: sha256 over (relative path, file sha256) of every installed SDK .py file, sorted.

    Install metadata (RECORD, direct_url) is excluded, so identical code gives the same digest.
    """
    probe = "\n".join(
        [
            "import hashlib, importlib.metadata as m, pathlib, sys, constellation_node_sdk as s",
            "root = pathlib.Path(s.__file__).parent",
            "fs = sorted(root.rglob('*.py'))",
            "h = hashlib.sha256()",
            "for f in fs:",
            "    h.update((str(f.relative_to(root)) + ':' + hashlib.sha256(f.read_bytes()).hexdigest() + '\\n').encode())",
            "sys.stdout.write(f\"{m.version('constellation-node-sdk')} {len(fs)} {h.hexdigest()}\\n\")",
        ]
    )
    out = {}
    for c in ("l9e2e-gate", "l9e2e-eie", "l9e2e-ceg"):
        r = sh(["docker", "exec", c, "python", "-c", probe], timeout=60)
        line = r.stdout.strip()
        # Only a successful probe printing "<version> <file count> <sha256>" is a digest.
        if r.returncode == 0 and SDK_DIGEST_LINE.fullmatch(line):
            out[c] = line
        else:
            out[c] = f"UNAVAILABLE rc={r.returncode}"
    return out


def release_set(profile: str) -> dict:
    """Provenance read from the RUNNING containers (their immutable image ids), not from mutable local tags."""
    imgs = {}
    for c in ("l9e2e-gate", "l9e2e-eie", "l9e2e-ceg"):
        r = sh(["docker", "inspect", c, "--format", "{{.Image}}"], timeout=30)
        image_id = r.stdout.strip()
        if r.returncode != 0 or not image_id:
            raise ProbeError(f"cannot inspect running container {c}")
        lab = sh(
            [
                "docker",
                "image",
                "inspect",
                image_id,
                "--format",
                '{{index .Config.Labels "org.opencontainers.image.revision"}}',
            ],
            timeout=30,
        )
        if lab.returncode != 0:
            raise ProbeError(f"cannot inspect the image of {c}")
        imgs[c] = {"image_id": image_id, "revision": lab.stdout.strip()}
    # Pack digests as the running processes see them: hashed inside each container at its mount.
    packs = {}
    for c, mount, prefix in (
        ("l9e2e-ceg", "/gl/ceg_packs", ""),
        ("l9e2e-eie", "/gl/eie_domains", "eie:"),
    ):
        hr = sh(["docker", "exec", c, "sh", "-c", f"sha256sum {mount}/*/spec.yaml"], timeout=30)
        if hr.returncode != 0 or not hr.stdout.strip():
            raise ProbeError(f"cannot hash the packs mounted in {c} at {mount}")
        for ln in hr.stdout.strip().splitlines():
            digest, path = ln.split(maxsplit=1)
            packs[prefix + Path(path).parent.name] = digest
    return {
        "requested_profile": profile,
        "observed_signing_algorithm": dict(OBSERVED_PROFILE),
        "images": imgs,
        "sdk_code_digest": sdk_digests(),
        "packs": packs,
        "provider_class": "deterministic (app/services/deterministic_provider.py, L9_ENVIRONMENT=test)",
        "registry": registry(),
    }


def write_json(path: Path, obj: object) -> None:
    path.write_text(redact(json.dumps(obj, indent=1, default=str)) + "\n")


def run_cases(names: list[str], profile: str, ev: Path) -> tuple[list[Result], str | None]:
    """Run the named cases in order. A harness failure is NOT_RUN, never PASS.

    StackUnusableError stops the run: that case and every case after it are recorded NOT_RUN, and the
    reason is returned so main() exits non-zero. Raw exception text is never recorded.
    """
    results: list[Result] = []
    aborted: str | None = None
    for name in names:
        if aborted is not None:
            res = [
                not_run(cid, "A8", profile, "harness", f"not run: {aborted}")
                for cid in CASE_IDS.get(name, (name,))
            ]
        else:
            try:
                res = CASES[name](profile)
            except Exception as exc:
                why = (
                    f"ProbeError: {redact(str(exc))[:200]}"
                    if isinstance(exc, ProbeError)
                    else type(exc).__name__
                )
                if isinstance(exc, StackUnusableError):
                    aborted = f"stack unusable after case {name!r}: {redact(str(exc))[:200]}"
                res = [
                    not_run(cid, "A8", profile, "harness", why)
                    for cid in CASE_IDS.get(name, (name,))
                ]
        for r in res:
            results.append(r)
            sys.stdout.write(f"{r.id:5} {r.verdict:14} {r.reason[:100]}\n")
            sys.stdout.flush()
            write_json(ev / f"{r.id}.json", asdict(r))
    return results, aborted


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run"])
    ap.add_argument(
        "--profile", default=os.environ.get("GL_SIGNING", "ed25519"), choices=["ed25519", "hmac"]
    )
    ap.add_argument("--cases", default=",".join(CASES))
    ap.add_argument("--no-boot", action="store_true")
    a = ap.parse_args()
    os.environ["GL_SIGNING"] = a.profile
    run_stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    ev = STATE / "evidence" / f"{run_stamp}-{a.profile}"
    ev.mkdir(parents=True, exist_ok=True)
    if not a.no_boot:
        up = rail("up")
        if up.returncode != 0:
            write_json(ev / "boot.json", {"rc": up.returncode, "tail": up.stdout[-800:]})
            sys.stdout.write(json.dumps({"evidence": str(ev), "boot": "FAILED"}) + "\n")
            return 4
    OBSERVED_PROFILE.update(running_signing())
    write_json(ev / "ready.json", wait_ready())
    rs = release_set(a.profile)
    rs["sdk_pin"] = sdk_pin(rs["sdk_code_digest"], os.environ.get("GL_EXPECT_SDK", EXPECTED_SDK))
    RELEASE_SET.update(rs)
    write_json(ev / "release_set.json", rs)
    aborted: str | None
    if not rs["sdk_pin"]["match"]:
        # Verdicts at another SDK are not evidence for this rerun: no case runs.
        aborted = f"SDK pin mismatch: {rs['sdk_pin']['mismatched']}"
        results = [
            not_run(cid, "A8", a.profile, "harness", aborted)
            for n in a.cases.split(",")
            for cid in CASE_IDS.get(n, (n,))
        ]
        for r in results:
            write_json(ev / f"{r.id}.json", asdict(r))
    else:
        results, aborted = run_cases(a.cases.split(","), a.profile, ev)
    leaks = [f.name for f in ev.glob("*.json") for s in secrets_() if s in f.read_text()]
    summary = {
        "stamp": run_stamp,
        "profile": a.profile,
        "observed_signing_algorithm": dict(OBSERVED_PROFILE),
        "release_set": rs,
        "leak_check": leaks or "clean",
        "aborted": aborted,
        "results": [{"id": r.id, "verdict": r.verdict, "reason": r.reason} for r in results],
    }
    write_json(ev / "summary.json", summary)
    sys.stdout.write(
        json.dumps({"evidence": str(ev), "leak_check": summary["leak_check"], "aborted": aborted})
        + "\n"
    )
    if leaks:
        return 3
    return 5 if aborted else 0


if __name__ == "__main__":
    sys.exit(main())

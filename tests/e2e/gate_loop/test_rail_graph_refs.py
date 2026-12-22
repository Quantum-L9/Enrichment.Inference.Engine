"""Every PlasticOS Facility id the gate_loop rail holds or sends is a graph ref (always collected).

CEG's PlasticOS pack and EIE's cartridge declare ``refnamespace`` on the Facility sync endpoint.
CEG refuses any other id there (Cognitive.Engine.Graphs ``engine/sync/generator.py``
``_ref_defect``), and EIE refuses to send one (``app/engines/packet_router.py``, outcome
``id_outside_ref_namespace``). A fixture id outside the namespace therefore makes the rail unable
to pass, and no CI job runs the rail, so nothing else would notice. This module needs no rail.

Nothing here restates the namespace or the rule:

* the namespace is read from the cartridge each fixture uses, loaded by EIE's own reader the way
  the rail's EIE loads it, and resolved by EIE's own sync-contract resolver;
* the predicate is EIE's own ``graph_ref_defect``, the check that refuses the row before sending.

An endpoint that declares no namespace is unconstrained: its ids are not judged.
"""

from __future__ import annotations

import ast
import functools
import inspect
import itertools
import json
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app.engines.domain_yaml_reader import DomainEnrichmentConfig, DomainYamlReader
from app.engines.packet_router import (
    GraphSyncContract,
    graph_ref_defect,
    resolve_graph_sync_contract,
)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rail  # noqa: E402

pytestmark = pytest.mark.unit

DRIVER = HERE / "driver" / "gate_loop_driver.py"
SWEEP_PROBE = HERE / "probes" / "sweep_consumer_probe.py"
# Dict keys under which a fixture names a candidate node.
ID_KEYS = frozenset({"id", "entity_id", "facility_id", "station_id", "candidate_ids"})
# An id is judged at the place it was found, so a failure names the fixture to repair.
Found = tuple[str, object]


# ───────────────────────── the cartridge each fixture uses ─────────────────────────


@functools.cache
def served(tenant: str) -> DomainEnrichmentConfig:
    """The cartridge the rail's EIE serves for a tenant, loaded by EIE's own reader.

    ``scripts/rail.sh`` copies the directory of ``rail.EIE_SPECS[tenant]`` into EIE's domains dir,
    and the rail's EIE runs ``L9_ENVIRONMENT=test``, where the reader does not require a
    published revision (``app/main.py``).
    """
    root = rail.EIE_SPECS[tenant].parent.parent
    return DomainYamlReader(str(root), require_published=False).load(tenant)


@functools.cache
def contract(tenant: str) -> GraphSyncContract:
    """The candidate node's sync contract, as EIE resolves it before sending a row."""
    resolved = resolve_graph_sync_contract(
        served(tenant).raw_spec, node_label=rail.CANDIDATE_NODE[tenant]
    )
    assert resolved is not None, f"{tenant}: the cartridge declares no candidate sync endpoint"
    return resolved


def defects(tenant: str, found: list[Found]) -> list[str]:
    """Every id of ``found`` that the tenant's declared namespace refuses, with its place."""
    namespace = contract(tenant).ref_namespace
    if namespace is None:
        return []
    return [
        f"{where}: {value!r} is {graph_ref_defect(value, namespace)}"
        for where, value in found
        if graph_ref_defect(value, namespace) is not None
    ]


def entity_ids(payload: dict[str, Any], id_property: str, where: str) -> list[Found]:
    """The candidate node ids of one converge or enrich request body."""
    entity = payload.get("entity") or {}
    found: list[Found] = [(f"{where} entity_id", payload.get("entity_id"))]
    found += [(f"{where} entity.{k}", entity[k]) for k in ("id", id_property) if k in entity]
    return found


def test_the_plasticos_cartridge_declares_a_namespace_and_synthneutral_declares_none() -> None:
    """The premise of this module, and the reason a synthneutral id is left alone."""
    plasticos, synthneutral = contract("plasticos"), contract("synthneutral")
    assert plasticos.ref_namespace, (
        "the PlasticOS cartridge declares no refnamespace on its Facility endpoint: this guard "
        "would judge nothing"
    )
    assert (plasticos.entity_type, plasticos.id_property) == ("facilities", "facility_id")
    assert synthneutral.ref_namespace is None
    assert (synthneutral.entity_type, synthneutral.id_property) == ("stations", "station_id")


@pytest.mark.parametrize("tenant", sorted(rail.EIE_SPECS))
def test_the_rail_reads_the_cartridge_as_eie_serves_it(tenant: str) -> None:
    """rail.served_spec mirrors EIE's reader, so the rail's namespace and pin are EIE's own."""
    config = served(tenant)
    assert rail.served_spec(tenant) == config.raw_spec
    assert rail.cartridge_version(tenant) == config.version
    assert rail.ref_namespace(tenant) == contract(tenant).ref_namespace


# ───────────────────────────────── the vectors ─────────────────────────────────


def vector_ids() -> dict[str, list[Found]]:
    """Every candidate node id the vectors hold, by tenant."""
    found: dict[str, list[Found]] = {tenant: [] for tenant in rail.EIE_SPECS}
    rows = json.loads((HERE / "vectors" / "sync_rows.json").read_text(encoding="utf-8"))
    for vector in rows["vectors"]:
        tenant = vector["tenant"]
        endpoint = contract(tenant)
        # Every row vector targets the candidate node's endpoint: the namespace judged below
        # is the one its row would meet.
        assert vector["entity_type"] == endpoint.entity_type, vector["id"]
        where = f"sync_rows.json {vector['id']} {endpoint.id_property}"
        found[tenant].append((where, vector["row"][endpoint.id_property]))
    for vector in rows["match_vectors"]:
        named = [*vector["expect_ids"], *vector.get("expect_excluded", {})]
        found[vector["tenant"]] += [(f"sync_rows.json {vector['id']}", value) for value in named]
    converge = json.loads(
        (HERE / "vectors" / "converge_plasticos.json").read_text(encoding="utf-8")
    )
    tenant = converge["tenant"]
    found[tenant] += entity_ids(
        converge["payload"], contract(tenant).id_property, "converge_plasticos.json"
    )
    return found


def test_every_facility_id_in_the_vectors_is_a_graph_ref_in_the_declared_namespace() -> None:
    found = vector_ids()
    # 8 Facility rows, 3 match expectations, the converge vector's three spellings of one id.
    assert len(found["plasticos"]) == 14, found["plasticos"]
    stale = [d for tenant, ids in found.items() for d in defects(tenant, ids)]
    assert not stale, "\n".join(stale)


def test_no_vector_file_is_left_unread_by_this_guard() -> None:
    assert sorted(p.name for p in (HERE / "vectors").iterdir()) == [
        "converge_plasticos.json",
        "sync_rows.json",
    ]


# ─────────────────────────── what the rail's cases send ───────────────────────────


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict | None]]:
    """Every rail probe faked permissively; returns the recorded ``drive()`` calls.

    No case verdict is judged here, only what each case hands the driver. Every faked read
    completes, so a case runs to its end and sends everything it would send.
    """
    calls: list[tuple[str, dict | None]] = []
    started = itertools.count()

    def drive(scenario: str, args: dict | None = None) -> dict:
        calls.append((scenario, args))
        return {
            "ok": True,
            "http_status": 200,
            "gate_signature_valid": True,
            "response": {},
            "payload": {"state": "completed", "status": "success", "fields": {}},
        }

    def sh(cmd: list[str], **_: object) -> subprocess.CompletedProcess:
        return subprocess.CompletedProcess(cmd, 0, "false\n", "")

    fakes: dict[str, object] = {
        "drive": drive,
        "sh": sh,
        "psql": lambda query: ["1"],
        "cypher": lambda *a, **k: [],
        "logs": lambda *a, **k: [],
        "gate_events": lambda *a, **k: [],
        "gate_events_for": lambda *a, **k: [],
        "wait_ready": lambda *a, **k: {"ready": True},
        "ceg_init_schema": lambda tenant: {},
        "stamp": lambda: "2026-12-22T00:00:00Z",
        "verdict": lambda ok, p, signed_claim: "PASS" if ok else "FAIL",
        "_started_at": lambda container: f"start-{next(started)}",
        # Waits that poll a deadline: each answers at once.
        "wait_leg_resolved": lambda *a, **k: True,
        "_wait_obligation_settled": lambda *a, **k: {},
        "_wait_obligation_moved": lambda *a, **k: {},
        "_wait_resync_evaluated": lambda *a, **k: ([], []),
        "poll_recovered_facility": lambda entity_id, budget_s: {"rows": [], "facility_count": 1},
        "return_target_citations": lambda entity_id: [],
        "graph_return_targets": lambda entity_id: [],
    }
    for name, fake in fakes.items():
        monkeypatch.setattr(rail, name, fake)
    monkeypatch.setattr(rail.time, "sleep", lambda seconds: None)
    return calls


def sent_ids(calls: list[tuple[str, dict | None]]) -> dict[str, list[Found]]:
    """Every candidate node id in the recorded driver calls, by tenant."""
    found: dict[str, list[Found]] = {tenant: [] for tenant in rail.EIE_SPECS}
    for index, (scenario, args) in enumerate(calls):
        body = args or {}
        where = f"drive[{index}] {scenario}"
        if scenario == "policy_matrix":
            # The driver's matrix runs on PlasticOS unless told otherwise (s_policy_matrix).
            tenant = body.get("tenant", "plasticos")
            for key in ("score_candidate_id", "sync_probe_facility_id"):
                if key in body:
                    found[tenant].append((f"{where} {key}", body[key]))
            continue
        tenant, action, payload = body["tenant"], body["action"], body["payload"]
        id_property = contract(tenant).id_property
        where = f"{where} {action}"
        if action == "sync":
            # Every row keyed by the candidate's id property, whatever endpoint it names.
            found[tenant] += [
                (f"{where} {payload['entity_type']} row {n} {id_property}", row[id_property])
                for n, row in enumerate(payload["batch"])
                if id_property in row
            ]
        elif "entity_id" in payload or "entity" in payload:
            found[tenant] += entity_ids(payload, id_property, where)
    return found


# case -> how many Facility ids it hands the driver. A count of 0 would be a case that names the
# PlasticOS tenant and sends no id; none does today.
FACILITY_IDS_SENT = {
    "policy": 2,  # the score candidate and the sync row of the policy matrix
    "converge_plasticos": 3,  # one Facility: entity_id, entity.id, entity.facility_id
    "sync_rejects": 5,  # P17 two rows and the undeclared-endpoint row, P19 one row twice
    "match": 3,  # the PX-POS seed rows
    "ceg_down": 3,  # one Facility, three spellings
    "feedback": 3,  # the PlasticOS no-op Facility, three spellings
    "enrich_single": 12,  # enrich, two refused callers, enrich-and-sync: three spellings each
}


@pytest.mark.parametrize("case", sorted(FACILITY_IDS_SENT))
def test_every_facility_id_a_case_sends_is_a_graph_ref_in_the_declared_namespace(
    case: str, sent: list[tuple[str, dict | None]]
) -> None:
    rail.CASES[case]("ed25519")
    found = sent_ids(sent)
    stale = [d for tenant, ids in found.items() for d in defects(tenant, ids)]
    assert not stale, "\n".join(stale)
    assert len(found["plasticos"]) == FACILITY_IDS_SENT[case], found["plasticos"]


def case_source(name: str) -> str:
    """The source of one case: its function, or the registry line of a lambda."""
    return inspect.getsource(rail.CASES[name])


def test_every_case_that_names_the_plasticos_tenant_is_judged_above() -> None:
    """A new case that sends a Facility id cannot stay outside this guard unnoticed."""
    names_it = re.compile(r"""["']plasticos["']|facility_ref|vector_facility_id""")
    naming = {name for name in rail.CASES if names_it.search(case_source(name))}
    assert naming == set(FACILITY_IDS_SENT)


# ───────────────────────── the driver and the probe in the image ─────────────────────────


def literal_ids(path: Path) -> Iterator[Found]:
    """String literals a script holds under a key that names a candidate node."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values, strict=True):
            if not isinstance(key, ast.Constant) or key.value not in ID_KEYS:
                continue
            for item in ast.walk(value):
                if isinstance(item, ast.Constant) and isinstance(item.value, str):
                    yield f"{path.name}:{item.lineno} {key.value}", item.value


def test_the_driver_holds_no_candidate_id_of_its_own() -> None:
    """The driver runs in the Gate image and cannot read the cartridge: the rail passes its ids."""
    assert list(literal_ids(DRIVER)) == []


def test_the_policy_matrix_ids_reach_the_driver_packets() -> None:
    """The two ids the rail passes are the ones the driver's probe packets carry."""
    source = DRIVER.read_text(encoding="utf-8")
    assert '"candidate_ids": [score_candidate_id]' in source
    assert '"facility_id": sync_probe_facility_id' in source
    assert 'score_candidate_id = args["score_candidate_id"]' in source
    assert 'sync_probe_facility_id = args["sync_probe_facility_id"]' in source


def test_the_sweep_probe_names_candidates_of_a_tenant_without_a_namespace() -> None:
    """Its Station ids are unconstrained: the tenant it sweeps declares no refnamespace."""
    tree = ast.parse(SWEEP_PROBE.read_text(encoding="utf-8"))
    tenants = [
        node.value.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "TENANT" for t in node.targets)
        and isinstance(node.value, ast.Constant)
    ]
    assert tenants == ["synthneutral"]
    assert contract(tenants[0]).ref_namespace is None
    assert defects(tenants[0], list(literal_ids(SWEEP_PROBE))) == []


# ─────────────────────────────── the rail's record ids ───────────────────────────────


def record_of(ref: str) -> int:
    namespace = contract("plasticos").ref_namespace
    assert ref.startswith(f"{namespace}:"), ref
    record = ref[len(f"{namespace}:") :]
    assert re.fullmatch(r"[1-9][0-9]*", record), f"{ref}: the record id is not a positive integer"
    return int(record)


def test_a_facility_ref_is_the_declared_namespace_and_a_positive_integer_record() -> None:
    namespace = contract("plasticos").ref_namespace
    assert rail.facility_ref(7) == f"{namespace}:7"
    assert graph_ref_defect(rail.facility_ref(7), namespace) is None
    for bad in (0, -1, True, "7", 7.0, None):
        with pytest.raises(ValueError, match="positive integer"):
            rail.facility_ref(bad)  # type: ignore[arg-type]


def test_every_use_draws_fresh_records_from_its_own_block() -> None:
    blocks = rail.FRESH_RECORD_BLOCK
    assert len(set(blocks.values())) == len(blocks), "two uses share a record block"
    fixed = {record_of(str(v)) for _, v in vector_ids()["plasticos"]} | {rail.POLICY_PROBE_RECORD}
    for use, block in blocks.items():
        first = block * rail.RECORD_RUN_SPAN
        assert first > max(fixed), f"{use}: its block overlaps the fixed records"
        drawn = {record_of(rail.fresh_facility_ref(use)) for _ in range(3)}
        assert all(first <= record < first + rail.RECORD_RUN_SPAN for record in drawn), use
        assert len(drawn) > 1, f"{use}: the record is not drawn per run"


def test_the_fixed_records_are_distinct() -> None:
    rows = json.loads((HERE / "vectors" / "sync_rows.json").read_text(encoding="utf-8"))
    converge = json.loads(
        (HERE / "vectors" / "converge_plasticos.json").read_text(encoding="utf-8")
    )
    records = [
        record_of(v["row"]["facility_id"]) for v in rows["vectors"] if v["tenant"] == "plasticos"
    ]
    records += [record_of(converge["payload"]["entity_id"]), rail.POLICY_PROBE_RECORD]
    assert len(set(records)) == len(records) == 10, records
    assert rail.vector_facility_id("PX-POS-01") == rows["vectors"][0]["row"]["facility_id"]
    with pytest.raises(rail.ProbeError, match="no vector"):
        rail.vector_facility_id("PX-ABSENT")


# ─────────────────────────────── the cartridge version pin ───────────────────────────────


def test_the_v2_converge_pins_the_version_the_served_cartridge_declares(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """EIE refuses any pin but the version it loaded, so the pin is read, never a literal."""
    pin = rail.cm_converge_payload("st-1")["payload"]["cartridge"]
    assert pin == {"id": "synthneutral", "version": served("synthneutral").version}
    # A cartridge that declares another version is pinned at that version.
    pack = tmp_path / "synthneutral"
    pack.mkdir()
    text = rail.EIE_SPECS["synthneutral"].read_text(encoding="utf-8")
    assert f'version: "{pin["version"]}"' in text
    (pack / "spec.yaml").write_text(
        text.replace(f'version: "{pin["version"]}"', 'version: "7.6.5"', 1), encoding="utf-8"
    )
    monkeypatch.setitem(rail.EIE_SPECS, "synthneutral", pack / "spec.yaml")
    assert rail.cm_converge_payload("st-1")["payload"]["cartridge"]["version"] == "7.6.5"


def test_the_rail_holds_no_cartridge_version_literal() -> None:
    """rail.py runs on the host beside the cartridge and reads it (rail.cartridge_version).

    The sweep probe runs in the Gate image without the cartridge and keeps its literal, which
    tests/unit/test_sweep_consumer_probe.py holds to the cartridge's declared version.
    """
    source = (HERE / "rail.py").read_text(encoding="utf-8")
    literals = re.findall(r"""["']version["']\s*:\s*["'][0-9][^"']*["']""", source)
    assert literals == []

"""Harness behaviour of rail.py that needs no Docker rail (always collected).

A case that cannot restore the stack raises StackUnusableError. The run must stop there: no later
case may run against the modified stack, the stopping case and every later case are NOT_RUN,
and main() reports the abort (non-zero exit).
"""

from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rail  # noqa: E402

pytestmark = pytest.mark.unit

# Ids as the rail builds them. A PlasticOS Facility id is a graph ref in the namespace the
# cartridge declares (rail.facility_ref); a synthneutral Station id is unconstrained.
FACILITY = rail.facility_ref(1)
ENTITY = {"plasticos": FACILITY, "synthneutral": "st-1"}


@pytest.fixture
def mp(monkeypatch):  # type: ignore[no-untyped-def]
    """pytest's monkeypatch under a short name."""
    return monkeypatch


def test_graph_result_completion_is_stamped_with_the_answering_worker() -> None:
    ingress = [{"event": "gate.ingress", "source_node": "graph", "request_id": "r1"}]
    events = [
        *ingress,
        {"event": "gate.completed", "source_node": "enrichment-engine", "request_id": "r1"},
        {"event": "gate.completed", "source_node": "enrichment-engine", "request_id": "other"},
        {"event": "gate.completed", "source_node": "graph", "request_id": "r1"},
    ]
    got = rail.graph_result_completions(events, ingress)
    assert got == [events[1]]


def test_p22_requires_every_part_of_the_cited_finding_and_the_no_change_witness() -> None:
    ok = {
        "changed_converge_completed": True,
        "input_synced": True,
        "first_leg_resolved": True,
        "graph_results": 1,
        "graph_results_completed": 1,
        "obligation_accepted": True,
        "revisions_cited": True,
        "eie_target_cites_ceg": True,
        "resync_through_gate": True,
        "resync_results": 0,
        "revisions_unchanged": True,
    }
    assert all(rail.p22_requirements(**ok).values())
    for key, bad in (
        ("graph_results", 2),
        ("graph_results", 0),
        ("resync_results", 1),
        ("resync_through_gate", False),
        ("eie_target_cites_ceg", False),
        ("revisions_unchanged", False),
        ("first_leg_resolved", False),
    ):
        assert not all(rail.p22_requirements(**{**ok, key: bad}).values()), key


def test_eie_target_citation_needs_a_retained_exact_finding_under_cegs_key() -> None:
    good = {
        "state": "retained",
        "rule": "infer_geography_from_postal_code",
        "field": "region",
        "value": '{"value": "West"}',
        "producer_key": "k1",
    }
    assert rail.eie_target_cites([good], "k1", "k1")
    assert not rail.eie_target_cites([{**good, "state": "consumed"}], "k1", "k1")
    assert not rail.eie_target_cites([{**good, "value": '{"value": "NorthWest"}'}], "k1", "k1")
    assert not rail.eie_target_cites([{**good, "producer_key": "other"}], "k1", "k1")
    assert not rail.eie_target_cites([good], "", None)


def test_resync_witness_waits_for_completion_and_never_reads_absence_early(
    mp: pytest.MonkeyPatch,
) -> None:
    clock = iter([0.0, 0.0, 10.0, 95.0])
    mp.setattr(rail.time, "monotonic", lambda: next(clock))
    mp.setattr(rail.time, "sleep", lambda s: None)
    mp.setattr(
        rail,
        "gate_events",
        lambda since, action: [
            {"event": "gate.ingress", "source_node": "enrichment-engine", "request_id": "r1"}
        ],
    )
    mp.setattr(rail, "logs", lambda *a, **k: [])
    syncs, evaluated = rail._wait_resync_evaluated("t0", 90.0)
    assert rail.sync_completions(syncs) == []
    assert evaluated == []


def test_mixed_alg_pass_explains_its_expected_502() -> None:
    events = [
        {
            "event": "gate.failure",
            "error_type": "GateDispatchSecurityError",
            "error_message": "worker response failed transport validation: x",
        }
    ]
    assert rail.mixed_alg_outcome(502, events) == "accepted"
    assert "502 is expected" in rail.MIX_ALG_ACCEPTED_REASON
    assert "401/403" in rail.MIX_ALG_ACCEPTED_REASON


def test_resync_witness_ignores_an_earlier_sync_completing_in_its_window(
    mp: pytest.MonkeyPatch,
) -> None:
    """c1's sync and evaluation sharing c2's first second must not end the wait."""
    clock = iter([0.0, 0.0, 10.0, 95.0])
    mp.setattr(rail.time, "monotonic", lambda: next(clock))
    mp.setattr(rail.time, "sleep", lambda s: None)
    mp.setattr(
        rail,
        "gate_events",
        lambda since, action: [
            {"event": "gate.ingress", "source_node": "enrichment-engine", "request_id": "c1"},
            {"event": "gate.completed", "source_node": "graph", "request_id": "c1"},
        ],
    )
    mp.setattr(rail, "logs", lambda *a, **k: ["graph inference after sync tenant=synthneutral"])
    syncs, _ = rail._wait_resync_evaluated("t0", 90.0, frozenset({"c1"}))
    assert rail.sync_completions(syncs, frozenset({"c1"})) == []
    assert rail.sync_completions(syncs) != []


def test_init_schema_timeout_is_a_probe_timeout(mp: pytest.MonkeyPatch) -> None:
    def slow(*a: object, **k: object) -> object:
        raise rail.subprocess.TimeoutExpired(cmd="docker", timeout=120)

    mp.setattr(rail.subprocess, "run", slow)
    with pytest.raises(rail.ProbeTimeoutError):
        rail.ceg_init_schema("synthneutral")


def test_resync_witness_needs_this_entitys_graph_leg_not_other_traffic(
    mp: pytest.MonkeyPatch,
) -> None:
    """An unrelated sync completing and being evaluated in the window does not end the wait."""
    clock = itertools.count(0.0, 10.0)
    mp.setattr(rail.time, "monotonic", lambda: next(clock))
    mp.setattr(rail.time, "sleep", lambda s: None)
    mp.setattr(
        rail,
        "gate_events",
        lambda since, action: [
            {"event": "gate.ingress", "source_node": "enrichment-engine", "request_id": "other"},
            {"event": "gate.completed", "source_node": "graph", "request_id": "other"},
        ],
    )
    other_leg = json.dumps(
        {"event": "side_effects_graph_leg_resolved", "entity_id": "sn-other", "synced": True}
    )

    def fake_logs(container: str, *a: object, **k: object) -> list[str]:
        return [other_leg] if container == "l9e2e-eie" else ["graph inference after sync"]

    mp.setattr(rail, "logs", fake_logs)
    calls: list[int] = []
    real = rail.graph_leg_outcomes

    def counted(log: list[str], eid: str) -> list[bool]:
        calls.append(1)
        return real(log, eid)

    mp.setattr(rail, "graph_leg_outcomes", counted)
    rail._wait_resync_evaluated("t0", 90.0, frozenset(), "sn-tr-1")
    # Polled until the budget ran out: the other entity's leg never satisfied the wait.
    assert len(calls) > 1


def test_first_leg_wait_sees_only_this_entitys_synced_record(mp: pytest.MonkeyPatch) -> None:
    """c2's window opens only after c1's own leg record; another entity's or a late one does not count."""
    clock = itertools.count(0.0, 10.0)
    mp.setattr(rail.time, "monotonic", lambda: next(clock))
    mp.setattr(rail.time, "sleep", lambda s: None)

    def leg(eid: str, synced: bool) -> str:
        return json.dumps(
            {"event": "side_effects_graph_leg_resolved", "entity_id": eid, "synced": synced}
        )

    mp.setattr(rail, "logs", lambda *a, **k: [leg("sn-other", True), leg("sn-tr-1", False)])
    assert rail.wait_leg_resolved("t0", "sn-tr-1", 60.0) is False
    mp.setattr(rail, "logs", lambda *a, **k: [leg("sn-tr-1", True)])
    assert rail.wait_leg_resolved("t0", "sn-tr-1", 60.0) is True


def test_feedback_no_longer_claims_p22_and_graph_trigger_owns_it() -> None:
    assert "P22" not in rail.CASE_IDS["feedback"]
    assert rail.CASE_IDS["graph_trigger"] == ("P22",)


def test_stack_unusable_stops_later_cases(tmp_path: Path, mp: pytest.MonkeyPatch) -> None:
    ran: list[str] = []

    def ok(p: str) -> list[rail.Result]:
        ran.append("first")
        return [rail.Result("T1", "A8", p, "first", "PASS")]

    def breaks_stack(p: str) -> list[rail.Result]:
        ran.append("restore_fails")
        raise rail.StackUnusableError("graph registration not restored; stop using this stack")

    def must_not_run(p: str) -> list[rail.Result]:
        ran.append("later")
        return [rail.Result("T3", "A8", p, "later", "PASS")]

    mp.setattr(rail, "CASES", {"first": ok, "restore_fails": breaks_stack, "later": must_not_run})
    mp.setattr(
        rail,
        "CASE_IDS",
        {"first": ("T1",), "restore_fails": ("T2a", "T2b"), "later": ("T3",)},
    )
    mp.setattr(rail, "ENV_FILE", tmp_path / "absent.env")

    results, aborted = rail.run_cases(["first", "restore_fails", "later"], "ed25519", tmp_path)

    assert ran == ["first", "restore_fails"]
    assert aborted is not None and "restore_fails" in aborted
    assert [(r.id, r.verdict) for r in results] == [
        ("T1", "PASS"),
        ("T2a", "NOT_RUN"),
        ("T2b", "NOT_RUN"),
        ("T3", "NOT_RUN"),
    ]
    assert "not run: stack unusable after case 'restore_fails'" in results[-1].reason


def test_other_probe_errors_do_not_stop_the_run(tmp_path: Path, mp: pytest.MonkeyPatch) -> None:
    ran: list[str] = []

    def probe_fails(p: str) -> list[rail.Result]:
        ran.append("probe_fails")
        raise rail.ProbeError("cypher on plasticos failed (rc 1)")

    def later(p: str) -> list[rail.Result]:
        ran.append("later")
        return [rail.Result("T2", "A8", p, "later", "PASS")]

    mp.setattr(rail, "CASES", {"probe_fails": probe_fails, "later": later})
    mp.setattr(rail, "CASE_IDS", {"probe_fails": ("T1",), "later": ("T2",)})
    mp.setattr(rail, "ENV_FILE", tmp_path / "absent.env")

    results, aborted = rail.run_cases(["probe_fails", "later"], "ed25519", tmp_path)

    assert ran == ["probe_fails", "later"]
    assert aborted is None
    assert [(r.id, r.verdict) for r in results] == [("T1", "NOT_RUN"), ("T2", "PASS")]


def test_sdk_digest_requires_exit_zero_and_a_sha256(mp: pytest.MonkeyPatch) -> None:
    import subprocess

    good = "1.3.2 41 " + "ab" * 32
    replies = {
        "l9e2e-gate": (0, good),
        "l9e2e-eie": (1, good),  # right output, failed exit: not a digest
        "l9e2e-ceg": (0, "Traceback (most recent call last)"),  # exit 0, not a digest line
    }

    def fake_sh(cmd: list[str], **_: object) -> subprocess.CompletedProcess:
        rc, out = replies[cmd[2]]
        return subprocess.CompletedProcess(cmd, rc, stdout=out, stderr="")

    mp.setattr(rail, "sh", fake_sh)
    got = rail.sdk_digests()
    assert got["l9e2e-gate"] == good
    assert got["l9e2e-eie"] == "UNAVAILABLE rc=1"
    assert got["l9e2e-ceg"] == "UNAVAILABLE rc=0"


def test_sdk_pin_requires_every_process_at_the_expected_release() -> None:
    exp = rail.EXPECTED_SDK
    other = "1.3.2 50 ecd911d5ab28d6d7b246e6b93ab48a2ad0fb2293f1f53c26a900bb42a995f929"
    same = dict.fromkeys(("l9e2e-gate", "l9e2e-eie", "l9e2e-ceg"), exp)
    assert rail.sdk_pin(same, exp)["match"] is True
    one_old = {**same, "l9e2e-ceg": other}
    pin = rail.sdk_pin(one_old, exp)
    assert pin["match"] is False
    assert pin["mismatched"] == {"l9e2e-ceg": other}
    unavailable = {**same, "l9e2e-eie": "UNAVAILABLE rc=1"}
    assert rail.sdk_pin(unavailable, exp)["match"] is False
    assert rail.sdk_pin({}, exp)["match"] is False
    with pytest.raises(ValueError, match="expected SDK line"):
        rail.sdk_pin(same, "")


def test_sdk_pin_mismatch_runs_no_case_and_writes_each_result(
    tmp_path: Path, mp: pytest.MonkeyPatch
) -> None:
    import json

    other = "1.3.2 50 ecd911d5ab28d6d7b246e6b93ab48a2ad0fb2293f1f53c26a900bb42a995f929"
    ran: list[str] = []

    def must_not_run(p: str) -> list[rail.Result]:
        ran.append("case")
        return [rail.Result("T1", "A8", p, "case", "PASS")]

    mp.setattr(rail, "CASES", {"one": must_not_run, "two": must_not_run})
    mp.setattr(rail, "CASE_IDS", {"one": ("T1",), "two": ("T2", "T3")})
    mp.setattr(rail, "STATE", tmp_path)
    mp.setattr(rail, "running_signing", lambda: {})
    mp.setattr(rail, "wait_ready", lambda: {"ready": True})
    mp.setattr(rail, "secrets_", lambda: [])
    mp.setattr(
        rail,
        "release_set",
        lambda p: {
            "sdk_code_digest": dict.fromkeys(("l9e2e-gate", "l9e2e-eie", "l9e2e-ceg"), other)
        },
    )
    mp.delenv("GL_EXPECT_SDK", raising=False)
    mp.setattr(sys, "argv", ["rail.py", "run", "--no-boot", "--cases", "one,two"])

    assert rail.main() == 5
    assert ran == []
    (ev,) = (tmp_path / "evidence").iterdir()
    for cid in ("T1", "T2", "T3"):
        res = json.loads((ev / f"{cid}.json").read_text())
        assert res["verdict"] == "NOT_RUN"
        assert res["reason"].startswith("SDK pin mismatch")
    summary = json.loads((ev / "summary.json").read_text())
    assert summary["aborted"].startswith("SDK pin mismatch")


@pytest.mark.parametrize("probe_fails", [False, True])
@pytest.mark.parametrize("restored", ["sha256:verified", "sha256:rebuilt"])
def test_rogue_signer_continues_only_on_the_verified_graph_image(
    mp: pytest.MonkeyPatch, restored: str, probe_fails: bool
) -> None:
    import subprocess

    image = restored + "\n"

    exp = rail.EXPECTED_SDK
    mp.setattr(
        rail,
        "RELEASE_SET",
        {"sdk_pin": {"expected": exp}, "images": {"l9e2e-ceg": {"image_id": "sha256:verified"}}},
    )
    mp.setattr(
        rail, "rail", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="", stderr="")
    )
    mp.setattr(rail.time, "sleep", lambda s: None)
    mp.setattr(rail, "stamp", lambda: "t0")

    def drive(*a: object, **k: object) -> dict:
        if probe_fails:
            raise rail.ProbeError("driver exited 1")
        return {"http_status": 502, "request_packet_id": "pk"}

    mp.setattr(rail, "drive", drive)
    mp.setattr(rail, "gate_events_for", lambda since, pid: [])
    mp.setattr(rail, "wait_ready", lambda: {"ready": True})
    mp.setattr(
        rail, "sdk_digests", lambda: dict.fromkeys(("l9e2e-gate", "l9e2e-eie", "l9e2e-ceg"), exp)
    )
    mp.setattr(
        rail,
        "sh",
        lambda cmd, **k: subprocess.CompletedProcess(cmd, 0, stdout=image, stderr=""),
    )
    if restored == "sha256:verified" and probe_fails:
        # Verified restore: the probe's own error propagates (NOT_RUN), later cases may continue.
        with pytest.raises(rail.ProbeError) as err:
            rail.c_rogue_signer("ed25519")
        assert not isinstance(err.value, rail.StackUnusableError)
    elif restored == "sha256:verified":
        (res,) = rail.c_rogue_signer("ed25519")
        assert res.id == "P12"
    else:
        # A rebuilt restore stops the run whether or not the probe failed.
        with pytest.raises(rail.StackUnusableError, match="not the verified image"):
            rail.c_rogue_signer("ed25519")


@pytest.mark.parametrize("probe_fails", [False, True])
def test_unverifiable_graph_restore_stops_later_cases(
    tmp_path: Path, mp: pytest.MonkeyPatch, probe_fails: bool
) -> None:
    import subprocess

    mp.setattr(
        rail,
        "RELEASE_SET",
        {
            "sdk_pin": {"expected": rail.EXPECTED_SDK},
            "images": {"l9e2e-ceg": {"image_id": "sha256:verified"}},
        },
    )
    mp.setattr(
        rail, "rail", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="", stderr="")
    )
    mp.setattr(rail.time, "sleep", lambda s: None)
    mp.setattr(rail, "stamp", lambda: "t0")
    mp.setattr(rail, "gate_events_for", lambda since, pid: [])
    mp.setattr(rail, "wait_ready", lambda: {"ready": True})

    def drive(*a: object, **k: object) -> dict:
        if probe_fails:
            raise rail.ProbeError("driver exited 1")
        return {"http_status": 502, "request_packet_id": "pk"}

    def docker_unavailable() -> dict:
        raise OSError("docker: not found")

    mp.setattr(rail, "drive", drive)
    mp.setattr(rail, "sdk_digests", docker_unavailable)
    ran: list[str] = []

    def later(p: str) -> list[rail.Result]:
        ran.append("later")
        return [rail.Result("T2", "A8", p, "later", "PASS")]

    mp.setattr(rail, "CASES", {"rogue": rail.c_rogue_signer, "later": later})
    mp.setattr(rail, "CASE_IDS", {"rogue": ("P12",), "later": ("T2",)})
    mp.setattr(rail, "ENV_FILE", tmp_path / "absent.env")

    results, aborted = rail.run_cases(["rogue", "later"], "ed25519", tmp_path)

    assert ran == []
    assert aborted is not None and "could not be verified" in aborted
    assert [(r.id, r.verdict) for r in results] == [("P12", "NOT_RUN"), ("T2", "NOT_RUN")]


def test_mixed_alg_outcome_classifies_the_worker_side() -> None:
    accepted = [
        {
            "event": "gate.failure",
            "error_type": "GateDispatchSecurityError",
            "error_message": "worker response failed transport validation: unknown key",
        }
    ]
    refused = [
        {
            "event": "gate.failure",
            "error_type": "WorkerHTTPError",
            "error_message": "worker 'graph' execute returned HTTP 401",
        }
    ]
    assert rail.mixed_alg_outcome(502, accepted) == "accepted"
    assert rail.mixed_alg_outcome(502, refused) == "refused"
    assert rail.mixed_alg_outcome(502, []) == "unproven"
    assert rail.mixed_alg_outcome(200, accepted) == "unproven"


@pytest.mark.parametrize(
    ("error_type", "message", "expected"),
    [
        ("GateDispatchSecurityError", "worker response failed transport validation", "PASS"),
        ("WorkerHTTPError", "worker 'graph' execute returned HTTP 403", "FAIL"),
    ],
)
def test_mixed_alg_case_needs_the_window_and_restores_the_worker(
    mp: pytest.MonkeyPatch, error_type: str, message: str, expected: str
) -> None:
    import subprocess

    calls: list[dict] = []
    mp.setattr(
        rail,
        "rail",
        lambda *a, **k: calls.append(k) or subprocess.CompletedProcess(a, 0, stdout="", stderr=""),
    )
    mp.setattr(rail.time, "sleep", lambda s: None)
    mp.setattr(rail, "stamp", lambda: "t0")
    mp.setattr(rail, "drive", lambda *a, **k: {"http_status": 502, "request_packet_id": "pk"})
    mp.setattr(
        rail,
        "gate_events_for",
        lambda since, pid: [
            {"event": "gate.failure", "error_type": error_type, "error_message": message}
        ],
    )
    signing = iter(
        [
            {"l9e2e-gate": "ed25519", "l9e2e-eie": "ed25519", "l9e2e-ceg": "hmac-sha256"},
            dict.fromkeys(("l9e2e-gate", "l9e2e-eie", "l9e2e-ceg"), "ed25519"),
        ]
    )
    mp.setattr(rail, "running_signing", lambda: next(signing))
    mp.setattr(
        rail, "OBSERVED_PROFILE", dict.fromkeys(("l9e2e-gate", "l9e2e-eie", "l9e2e-ceg"), "ed25519")
    )
    mp.setattr(rail, "_restore_trusted_graph", lambda: ({"ready": True}, {}))

    (res,) = rail.c_mixed_alg("ed25519")

    assert calls[0]["extra_env"] == {"GL_MIXED_CEG": "1"}
    assert res.id == "MIX-ALG-01"
    assert res.verdict == expected


def test_graph_leg_synced_binds_the_sync_to_this_entity() -> None:
    import json

    def rec(**kw: object) -> str:
        return json.dumps({"event": "side_effects_graph_leg_resolved", **kw})

    log = ["not json", rec(entity_id="other", synced=True), rec(entity_id="gl-1", synced=False)]
    assert rail.graph_leg_synced(log, "gl-1") is False
    assert rail.graph_leg_synced([*log, rec(entity_id="gl-1", synced=True)], "gl-1") is True
    assert rail.graph_leg_synced([json.dumps(["list"])], "gl-1") is False


def test_logs_keeps_every_matching_line_when_unlimited(mp: pytest.MonkeyPatch) -> None:
    import subprocess

    lines = "\n".join(f"line {i} side_effects" for i in range(60))
    mp.setattr(
        rail,
        "sh",
        lambda cmd, **k: subprocess.CompletedProcess(cmd, 0, stdout=lines, stderr=""),
    )
    assert len(rail.logs("l9e2e-eie", "t0", ("side_effects",))) == 40
    full = rail.logs("l9e2e-eie", "t0", ("side_effects",), limit=None)
    assert len(full) == 60 and full[0] == "line 0 side_effects"


def test_graph_return_targets_parses_psql_rows(mp: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    def fake_psql(query: str) -> list[str]:
        seen.append(query)
        return ["retained|||2026-11-24 15:00:00+00", "consumed|converge:op-1|seeded|2026-11-24"]

    mp.setattr(rail, "psql", fake_psql)
    rows = rail.graph_return_targets("sn-fb-1")
    assert "entity_id='sn-fb-1'" in seen[0] and "tenant_id='synthneutral'" in seen[0]
    assert rows[0]["state"] == "retained" and rows[0]["consumed_by"] == ""
    assert rows[1] == {
        "state": "consumed",
        "consumed_by": "converge:op-1",
        "outcome": "seeded",
        "created_at": "2026-11-24",
    }


def test_graph_leg_outcomes_are_per_entity() -> None:
    import json

    def rec(**kw: object) -> str:
        return json.dumps({"event": "side_effects_graph_leg_resolved", **kw})

    log = [rec(entity_id="other", synced=False), rec(entity_id="gl-1", synced=True)]
    assert rail.graph_leg_outcomes(log, "gl-1") == [True]
    assert rail.graph_leg_outcomes(log, "other") == [False]
    assert rail.graph_leg_outcomes(log, "absent") == []


def test_recovery_poll_ignores_a_row_read_after_the_deadline(mp: pytest.MonkeyPatch) -> None:
    clock = iter([0.0, 0.0, 130.0, 130.0])
    mp.setattr(rail.time, "monotonic", lambda: next(clock))
    mp.setattr(rail.time, "sleep", lambda s: None)
    calls: list[int] = []

    def late_row(db: str, fid: str, timeout: float = 120) -> dict:
        calls.append(timeout)
        return {"rows": [[f'"{fid}"']], "facility_count": 1}

    mp.setattr(rail, "facility", late_row)
    g = rail.poll_recovered_facility(FACILITY, budget_s=120)
    assert calls == [120]
    assert g["facility_count"] is None


def test_recovery_poll_accepts_a_row_within_the_deadline(mp: pytest.MonkeyPatch) -> None:
    clock = iter([0.0, 5.0, 20.0])
    mp.setattr(rail.time, "monotonic", lambda: next(clock))
    mp.setattr(rail, "facility", lambda db, fid, timeout=120: {"rows": [], "facility_count": 1})
    assert rail.poll_recovered_facility(FACILITY, budget_s=120)["facility_count"] == 1


PLASTICOS_CHILD = {"code": "HDPE", "line_id": "l1", "direction": "in", "form": "Regrind"}
SYNTH_CHILD = {"code": "K1", "slot_id": "s1", "direction": "in"}


def _rig_converge_sync(
    mp: pytest.MonkeyPatch,
    *,
    polymers_prop: str = "NULL",
    state: str = "completed",
    enriched: object = None,
    edges: list[dict] | None = None,
) -> None:
    """Drive c_converge_sync with no Docker: a row reached CEG through Gate.

    ``enriched`` is the child list in the converge answer; ``edges`` what child_edges reads back.
    """
    mp.setattr(rail.time, "sleep", lambda s: None)
    mp.setattr(rail, "stamp", lambda: "2026-11-24T00:00:00Z")
    mp.setattr(
        rail,
        "drive",
        lambda scenario, args=None: {
            "ok": True,
            "gate_signature_valid": True,
            "response": {"signing_key_id": "gate-gl", "generation": 2, "causation_id": "c-1"},
            "payload": {
                "state": state,
                "fields": {"processed_polymers": enriched, "handled_kinds": enriched},
            },
        },
    )
    mp.setattr(rail, "psql", lambda q: ["1"])
    mp.setattr(rail, "child_edges", lambda tenant, eid: list(edges or []))
    # One Facility row, no PROCESSES edge; column 7 is the Facility's processed_polymers property.
    row = ['"fid"', "x", "x", "NULL", "NULL", "NULL", "NULL", polymers_prop]
    mp.setattr(rail, "facility", lambda db, fid, timeout=120: {"rows": [row], "facility_count": 1})

    def station(db: str, q: str, timeout: int = 120) -> list[list[str]]:
        sid = q.split("station_id:'")[1].split("'")[0]
        return [[f'"{sid}"', "NULL"]]

    mp.setattr(rail, "cypher", station)
    mp.setattr(
        rail,
        "gate_events",
        lambda since, action: [
            {"event": "gate.ingress", "source_node": "enrichment-engine", "request_id": "r1"},
            {
                "event": "gate.completed",
                "source_node": "graph",
                "request_id": "r1",
                "generation": 2,
            },
        ],
    )
    mp.setattr(rail, "logs", lambda *a, **k: [])
    mp.setattr(rail, "graph_leg_synced", lambda log, eid: True)
    mp.setattr(rail, "graph_leg_outcomes", lambda log, eid: [True])
    mp.setattr(rail, "verdict", lambda ok, p, signed_claim: "PASS" if ok else "FAIL")


def _by_id(results: list[rail.Result]) -> dict[str, rail.Result]:
    return {r.id: r for r in results}


def test_p18_passes_when_every_enriched_child_is_a_typed_edge(mp: pytest.MonkeyPatch) -> None:
    edge = {"tenant": "plasticos", **PLASTICOS_CHILD}
    _rig_converge_sync(mp, enriched=[PLASTICOS_CHILD], edges=[edge])
    p18 = _by_id(rail.c_converge_sync("ed25519"))["P18"]
    assert p18.verdict == "PASS"
    assert p18.reason == rail.GATE_BINDING_LIMIT


def test_p18_fails_when_an_enriched_child_has_no_typed_edge(mp: pytest.MonkeyPatch) -> None:
    _rig_converge_sync(mp, enriched=[PLASTICOS_CHILD], edges=[])
    p18 = _by_id(rail.c_converge_sync("ed25519"))["P18"]
    assert p18.verdict == "FAIL"
    assert "no typed edge" in p18.reason


def test_p18_fails_when_the_edge_loses_line_identity_or_form(mp: pytest.MonkeyPatch) -> None:
    edge = {"tenant": "plasticos", **PLASTICOS_CHILD, "form": None}
    _rig_converge_sync(mp, enriched=[PLASTICOS_CHILD], edges=[edge])
    assert _by_id(rail.c_converge_sync("ed25519"))["P18"].verdict == "FAIL"


def test_p18_fails_on_a_stringified_child_list(mp: pytest.MonkeyPatch) -> None:
    edge = {"tenant": "plasticos", **PLASTICOS_CHILD}
    _rig_converge_sync(mp, polymers_prop='"STRING"', enriched=[PLASTICOS_CHILD], edges=[edge])
    p18 = _by_id(rail.c_converge_sync("ed25519"))["P18"]
    assert p18.verdict == "FAIL"
    assert "stringified" in p18.reason


def test_p18_fails_when_the_provider_supplied_no_child_list(mp: pytest.MonkeyPatch) -> None:
    _rig_converge_sync(mp, enriched=None, edges=[])
    p18 = _by_id(rail.c_converge_sync("ed25519"))["P18"]
    assert p18.verdict == "FAIL"
    assert "no enriched processed_polymers list" in p18.reason


def test_p05_passes_with_typed_handles_edges_and_fails_under_another_tenant(
    mp: pytest.MonkeyPatch,
) -> None:
    _rig_converge_sync(
        mp, enriched=[SYNTH_CHILD], edges=[{"tenant": "synthneutral", **SYNTH_CHILD}]
    )
    assert _by_id(rail.c_converge_sync("ed25519", tenant="synthneutral"))["P05"].verdict == "PASS"
    _rig_converge_sync(mp, enriched=[SYNTH_CHILD], edges=[{"tenant": "plasticos", **SYNTH_CHILD}])
    p05 = _by_id(rail.c_converge_sync("ed25519", tenant="synthneutral"))["P05"]
    assert p05.verdict == "FAIL"
    assert "another tenant" in p05.reason


def test_p05_incomplete_converge_fails(mp: pytest.MonkeyPatch) -> None:
    edge = {"tenant": "synthneutral", **SYNTH_CHILD}
    _rig_converge_sync(mp, state="failed", enriched=[SYNTH_CHILD], edges=[edge])
    p05 = _by_id(rail.c_converge_sync("ed25519", tenant="synthneutral"))["P05"]
    assert p05.verdict == "FAIL"
    assert "converge state 'failed'" in p05.reason


def test_p07_reason_records_the_gate_entity_binding_limit(mp: pytest.MonkeyPatch) -> None:
    _rig_converge_sync(mp)
    p07 = _by_id(rail.c_converge_sync("ed25519"))["P07"]
    assert p07.verdict == "PASS"
    assert rail.GATE_BINDING_LIMIT in p07.reason


def test_enriched_request_omits_the_child_list_and_names_it_in_the_schema() -> None:
    for tenant in ("plasticos", "synthneutral"):
        body = rail.converge_payload(ENTITY[tenant], tenant, enrich_children=True)["payload"]
        child = rail.CHILD_FIELD[tenant]
        assert child not in body["entity"]
        decl = body["schema"][child]
        assert decl["type"] == "list" and decl["items"]["type"] == "map"
        names = {p["name"] for p in decl["items"]["properties"]}
        assert set(rail.CHILD_KEYS[tenant]) <= names
        plain = rail.converge_payload(ENTITY[tenant], tenant)["payload"]
        assert child in plain["entity"] and child not in plain["schema"]


def test_recovery_poll_gives_the_probe_the_fractional_remaining_budget(
    mp: pytest.MonkeyPatch,
) -> None:
    clock = iter([0.0, 118.1, 119.0])
    mp.setattr(rail.time, "monotonic", lambda: next(clock))
    calls: list[float] = []

    def row(db: str, fid: str, timeout: float = 120) -> dict:
        calls.append(timeout)
        return {"rows": [], "facility_count": 1}

    mp.setattr(rail, "facility", row)
    assert rail.poll_recovered_facility(FACILITY, budget_s=120)["facility_count"] == 1
    assert calls == [pytest.approx(1.9)]


def test_recovery_poll_never_gives_a_probe_more_than_a_sub_second_budget(
    mp: pytest.MonkeyPatch,
) -> None:
    clock = iter([0.0, 119.6, 120.0])
    mp.setattr(rail.time, "monotonic", lambda: next(clock))
    calls: list[float] = []

    def timed_out(db: str, fid: str, timeout: float = 120) -> dict:
        calls.append(timeout)
        raise rail.ProbeTimeoutError("cypher on plasticos failed (rc 124)")

    mp.setattr(rail, "facility", timed_out)
    g = rail.poll_recovered_facility(FACILITY, budget_s=120)
    assert calls == [pytest.approx(0.4)]
    assert g["facility_count"] is None


def test_recovery_poll_raises_a_non_timeout_error_at_the_deadline(mp: pytest.MonkeyPatch) -> None:
    clock = iter([0.0, 119.6, 120.0])
    mp.setattr(rail.time, "monotonic", lambda: next(clock))

    def broken(db: str, fid: str, timeout: float = 120) -> dict:
        raise rail.ProbeError("cypher on plasticos failed (rc 1): auth failure")

    mp.setattr(rail, "facility", broken)
    with pytest.raises(rail.ProbeError, match="auth failure"):
        rail.poll_recovered_facility(FACILITY, budget_s=120)


def test_cypher_classifies_only_the_sh_timeout_as_a_probe_timeout(mp: pytest.MonkeyPatch) -> None:
    mp.setattr(rail, "env", lambda: {"GL_NEO4J_SECRET": "x"})
    mp.setattr(
        rail,
        "sh",
        lambda cmd, timeout=600, extra_env=None: rail.subprocess.CompletedProcess(
            cmd[:1], 124, "", "docker: timed out after 0.4s"
        ),
    )
    with pytest.raises(rail.ProbeTimeoutError):
        rail.cypher("plasticos", "RETURN 1", timeout=0.4)
    mp.setattr(
        rail,
        "sh",
        lambda cmd, timeout=600, extra_env=None: rail.subprocess.CompletedProcess(
            cmd[:1], 1, "", "auth failure"
        ),
    )
    with pytest.raises(rail.ProbeError) as err:
        rail.cypher("plasticos", "RETURN 1")
    assert not isinstance(err.value, rail.ProbeTimeoutError)


def test_uncorrelated_egress_signing_error_never_turns_a_failure_into_blocked(
    mp: pytest.MonkeyPatch,
) -> None:
    """Another entity's signing error in the window must not relabel this entity's FAIL."""
    _rig_converge_sync(mp)
    mp.setattr(rail, "facility", lambda db, fid, timeout=120: {"rows": [], "facility_count": 0})
    mp.setattr(rail, "graph_leg_outcomes", lambda log, eid: [False])
    mp.setattr(
        rail,
        "logs",
        lambda *a, **k: [
            '{"event": "packet_route_error", "detail": "TransportAuthenticationError: '
            'signature required but not present"}'
        ],
    )
    results = _by_id(rail.c_converge_sync("ed25519"))
    for case in ("P07", "P18"):
        assert results[case].verdict == "FAIL"
        assert rail.EGRESS_SIGNING_UNCORRELATED in results[case].reason


def test_p27_requires_the_consuming_converge_to_have_completed() -> None:
    ok = {
        "accepted": True,
        "converge1_completed": True,
        "consumed": True,
        "retained": True,
        "consumed_row": True,
    }
    assert all(rail.p27_requirements(**ok).values())
    failed = rail.p27_requirements(**{**ok, "converge1_completed": False})
    assert not all(failed.values())
    assert [k for k, v in failed.items() if not v] == ["converge completed"]


def test_p27_counts_only_a_target_the_first_converge_consumed() -> None:
    consumed = {"state": "consumed", "consumed_by": "converge:op-1", "outcome": "seeded"}
    retained = {"state": "retained", "consumed_by": "", "outcome": ""}
    assert rail.c1_consumed_rows([consumed]) == [consumed]
    # c1 left it retained; whatever the second converge did is not c1's evidence.
    assert rail.c1_consumed_rows([retained]) == []
    assert rail.c1_consumed_rows([{**consumed, "outcome": "superseded"}]) == []
    assert rail.c1_consumed_rows([{**consumed, "consumed_by": "sweep:1"}]) == []


# ── N10: c_registration under static registration (Gate staging, registration_static) ──

_STATIC = {
    "http_status": 403,
    "body": '{"detail":{"code":"registration_static","message":"registration is static"}}',
}
_GRAPH_ACTIONS = sorted(rail.GRAPH_REG["supported_actions"])
_GRAPH_URL = rail.GRAPH_REG["internal_url"]


def _registration_stack(mp, *, register, actions=_GRAPH_ACTIONS, url=_GRAPH_URL):  # type: ignore[no-untyped-def]
    """Stub every probe c_registration calls; `register` answers each admin_register body."""
    calls: list[dict] = []

    def fake_register(body: dict, overwrite: bool = True) -> dict:
        calls.append(body)
        return register(body)

    mp.setattr(rail, "admin_register", fake_register)
    mp.setattr(rail, "registry", lambda: {"graph": actions})
    mp.setattr(rail, "registry_url", lambda node: url)
    mp.setattr(rail, "stamp", lambda: "t0")
    mp.setattr(rail, "drive", lambda *a, **k: {"ok": True, "http_status": 200})
    mp.setattr(rail, "gate_events_for", lambda *a, **k: [])
    mp.setattr(rail, "running_signing", lambda: dict.fromkeys(("g", "e", "c"), "ed25519"))
    mp.setattr(
        rail, "OBSERVED_PROFILE", dict.fromkeys(("l9e2e-gate", "l9e2e-eie", "l9e2e-ceg"), "ed25519")
    )
    return calls


def test_static_registration_is_mitigated_not_run_and_keeps_the_stack(mp) -> None:  # type: ignore[no-untyped-def]
    calls = _registration_stack(mp, register=lambda body: dict(_STATIC))
    results = _by_id(rail.c_registration("ed25519"))
    assert len(calls) == 3  # collision, hijack, restore: all refused as static
    assert results["F-A1-05"].verdict == "MITIGATED"
    assert "registration_static" in results["F-A1-05"].reason
    assert "9e4d943" in results["F-A1-05"].reason
    assert results["P11-owner-collision"].verdict == "NOT_RUN"
    assert results["P11-owner-collision"].reason == (
        "not exercisable: registration is static in this environment"
    )


def test_a_refused_restore_with_a_changed_registry_still_stops_the_run(mp) -> None:  # type: ignore[no-untyped-def]
    _registration_stack(mp, register=lambda body: dict(_STATIC), url=_GRAPH_URL + "-repointed")
    with pytest.raises(rail.StackUnusableError, match="wrong internal_url"):
        rail.c_registration("ed25519")
    _registration_stack(mp, register=lambda body: dict(_STATIC), actions=["match"])
    with pytest.raises(rail.StackUnusableError, match=r"not restored \(HTTP 403\)"):
        rail.c_registration("ed25519")


def test_restore_failure_accepts_a_non_2xx_restore_only_on_an_intact_registry() -> None:
    def url(value: object):  # type: ignore[no-untyped-def]
        return lambda: value

    assert rail.restore_failure(dict(_STATIC), _GRAPH_ACTIONS, url(_GRAPH_URL)) is None
    assert rail.restore_failure({"http_status": 200}, _GRAPH_ACTIONS, url(_GRAPH_URL)) is None
    assert rail.restore_failure(dict(_STATIC), ["match"], url(_GRAPH_URL))
    assert rail.restore_failure(
        {"http_status": 200}, _GRAPH_ACTIONS, url(_GRAPH_URL + "-repointed")
    )
    assert rail.restore_failure({"http_status": 500}, None, url(None))


def test_a_wrong_action_set_stops_the_run_without_reading_the_url() -> None:
    def unreadable() -> object:
        raise AttributeError("graph entry is not an object")

    failure = rail.restore_failure(dict(_STATIC), ["match"], unreadable)
    assert failure is not None and "not restored (HTTP 403)" in failure
    # Actions matched but the URL cannot be read: unverified, so the run still stops.
    failure = rail.restore_failure(dict(_STATIC), _GRAPH_ACTIONS, unreadable)
    assert failure is not None and "could not be verified" in failure


def test_registration_verdicts_keep_the_witness_for_a_gate_that_accepts_registration() -> None:
    hijacked_events = [
        {
            "event": "gate.failure",
            "error_type": "WorkerHTTPError",
            "error_message": "worker 'graph' execute returned HTTP 403",
        }
    ]
    base = {
        "collision": {"http_status": 400, "body": "action 'match' is owned by graph"},
        "hijack": {"http_status": 200, "body": "{}"},
        "hijack_left_registry_intact": False,
        "during": {"http_status": 502},
        "events": hijacked_events,
        "after": {"ok": True},
    }
    got = rail.registration_verdicts(**base)
    assert got["F-A1-05"] == ("WITNESSED", rail.F_A1_05_OWNER)
    assert got["P11-owner-collision"] == ("COLLIDED", "")
    # Accepted but not dispatched to the replacement: not witnessed, and never MITIGATED.
    got = rail.registration_verdicts(**{**base, "events": []})
    assert got["F-A1-05"][0] == "NOT_WITNESSED"
    # The collision register accepted: P11 is a real FAIL candidate, never NOT_RUN.
    got = rail.registration_verdicts(**{**base, "collision": {"http_status": 200, "body": "{}"}})
    assert got["P11-owner-collision"] == ("NOT_COLLIDED", "")


def test_registration_static_counts_only_with_an_unchanged_registry() -> None:
    base = {
        "collision": dict(_STATIC),
        "hijack": dict(_STATIC),
        "hijack_left_registry_intact": True,
        "during": {"http_status": 200},
        "events": [],
        "after": {"ok": True},
    }
    assert rail.registration_verdicts(**base)["F-A1-05"][0] == "MITIGATED"
    changed = rail.registration_verdicts(**{**base, "hijack_left_registry_intact": False})
    assert changed["F-A1-05"][0] == "NOT_WITNESSED"
    other_403 = rail.registration_verdicts(
        **{**base, "hijack": {"http_status": 403, "body": "invalid admin token"}}
    )
    assert other_403["F-A1-05"][0] == "NOT_WITNESSED"
    assert not rail.registration_refused_as_static(
        {"http_status": 401, "body": "registration_static"}
    )


# ── N10: hand-built plasticos Facility sync rows carry the EIE writer marker ──


class _StopAfterSyncError(Exception):
    """Raised by the stubbed drive once the case has sent what this test inspects."""


def _facility_sync_rows(sent: list[dict]) -> list[dict]:
    return [
        row
        for body in sent
        if body.get("action") == "sync"
        and body.get("tenant") == "plasticos"
        and (body.get("payload") or {}).get("entity_type") == "facilities"
        for row in body["payload"]["batch"]
    ]


def _fresh_record_use(facility_id: str) -> str:
    """The use (rail.FRESH_RECORD_BLOCK) whose record block a fresh Facility id falls in."""
    record = int(facility_id.rsplit(":", 1)[-1])
    by_block = {block: use for use, block in rail.FRESH_RECORD_BLOCK.items()}
    return by_block[record // rail.RECORD_RUN_SPAN]


def _assert_eie_writer_rows(rows: list[dict]) -> None:
    assert rows
    for row in rows:
        assert row["line_provenance"] == "enriched", row
        version = row["sync_version"]
        assert isinstance(version, int) and not isinstance(version, bool), row
        for item in row.get("processed_polymers") or []:
            assert item["provenance"] == "enriched", row


def test_eie_writer_row_stamps_the_row_and_every_line_item() -> None:
    row = {
        "facility_id": "f1",
        "processed_polymers": [
            {"code": "PP", "line_id": "f1-l1"},
            {"code": "PE", "line_id": "f1-l2"},
        ],
    }
    stamped = rail.eie_writer_row(row)
    _assert_eie_writer_rows([stamped])
    assert "line_provenance" not in row  # the source row is not mutated
    assert "provenance" not in row["processed_polymers"][0]
    assert rail.eie_writer_row({"facility_id": "f2"}) == {
        "facility_id": "f2",
        "sync_version": rail.PROBE_SYNC_VERSION,
        "line_provenance": "enriched",
    }
    # A row that names its own version keeps it.
    assert rail.eie_writer_row({"facility_id": "f3", "sync_version": 7})["sync_version"] == 7


def test_p17_and_p19_probe_rows_carry_the_eie_writer_marker(mp) -> None:  # type: ignore[no-untyped-def]
    sent: list[dict] = []

    def fake_drive(kind: str, body: dict) -> dict:
        sent.append(body)
        return {}

    def no_graph(*a, **k):  # type: ignore[no-untyped-def]
        raise rail.ProbeError("graph not read in this test")

    mp.setattr(rail, "drive", fake_drive)
    mp.setattr(rail, "cypher", no_graph)
    rail.c_sync_rejects("ed25519")
    rows = _facility_sync_rows(sent)
    # Two P17 rows, then the P19 row once per delivery.
    assert [_fresh_record_use(r["facility_id"]) for r in rows] == [
        "p17_ok_row",
        "p17_wrong_type_row",
        "p19",
        "p19",
    ], rows
    _assert_eie_writer_rows(rows)
    # P17 still measures the type refusal: the bad row keeps its wrong-typed value.
    assert any(r.get("min_density") == "0.9" for r in rows)
    # P19 delivers the same row, same version, twice: equal versions are not stale.
    p19 = [r for r in rows if _fresh_record_use(r["facility_id"]) == "p19"]
    assert p19[0] == p19[1]


def test_match_seed_rows_carry_the_eie_writer_marker(mp) -> None:  # type: ignore[no-untyped-def]
    sent: list[dict] = []

    def fake_drive(kind: str, body: dict) -> dict:
        sent.append(body)
        raise _StopAfterSyncError

    mp.setattr(rail, "drive", fake_drive)
    with pytest.raises(_StopAfterSyncError):
        rail.c_match("ed25519")
    rows = _facility_sync_rows(sent)
    assert len(rows) >= 3
    _assert_eie_writer_rows(rows)


def test_the_driver_policy_probe_facility_row_carries_the_eie_writer_marker() -> None:
    # The driver reads its keys from the environment at import, so its probe row is
    # read from source: the dict holding the key facility_id. The id itself is not a
    # literal (the rail passes it, c_policy), so every other member is evaluated.
    import ast

    tree = ast.parse((Path(__file__).resolve().parent / "driver/gate_loop_driver.py").read_text())
    probes = [
        {
            k.value: ast.literal_eval(v)
            for k, v in zip(node.keys, node.values, strict=True)
            if isinstance(k, ast.Constant) and k.value != "facility_id"
        }
        for node in ast.walk(tree)
        if isinstance(node, ast.Dict)
        and any(isinstance(k, ast.Constant) and k.value == "facility_id" for k in node.keys)
    ]
    assert probes and all(
        p.get("line_provenance") == "enriched" and type(p.get("sync_version")) is int
        for p in probes
    ), probes


@pytest.mark.parametrize("tenant", sorted(rail.EIE_SPECS))
def test_every_converge_schema_names_the_candidates_required_properties(tenant: str) -> None:
    """N12: CEG's boot init_schema (CEG #603, D8) makes each spec-`required` property a Neo4j
    existence constraint, so a candidate node EIE creates must carry them all. The converge schema
    names each required non-identity property, which the deterministic provider echoes from the
    request entity, so EIE's sync row carries it (P05, P22, P30 failed without `title`)."""
    import yaml

    from app.engines.domain_spec_schema import is_relationship_endpoint

    spec = yaml.safe_load(rail.EIE_SPECS[tenant].read_text(encoding="utf-8"))
    label = rail.CANDIDATE_NODE[tenant]
    node = next(n for n in spec["ontology"]["nodes"] if n["label"] == label)
    nodes = [e for e in spec["sync"]["endpoints"] if not is_relationship_endpoint(e)]
    (endpoint,) = [e for e in nodes if e["targetnode"] == label]
    required = {p["name"] for p in node["properties"] if p.get("required")} - {
        endpoint["idproperty"]
    }
    assert set(rail.REQUIRED_SCHEMA[tenant]) == required
    payload = rail.converge_payload(ENTITY[tenant], tenant)["payload"]
    assert required <= set(payload["schema"])
    assert all(payload["entity"].get(name) for name in required)


# ── N13: P27 / P30 on CEG's graph-read trigger (F-A1-02 stand-in retired) ──


def _sync_events(rid: str) -> list[dict]:
    return [
        {"event": "gate.ingress", "source_node": "enrichment-engine", "request_id": rid},
        {"event": "gate.completed", "source_node": "graph", "request_id": rid},
    ]


def _feedback_rail(mp: pytest.MonkeyPatch, **over: object) -> list[dict]:
    """Fake every rail probe c_feedback uses; return the recorded drive() payloads."""
    sent: list[dict] = []
    ob1 = {
        "status": "accepted",
        "evidence_revision": "e1",
        "rule_revision": "r1",
        "accepted_key": "k1",
        "wire_key": None,
    }
    origin = [
        {"event": "gate.ingress", "source_node": "graph", "request_id": "g1"},
        {"event": "gate.completed", "source_node": "enrichment-engine", "request_id": "g1"},
    ]
    results = over.get("results", {"t1": origin, "t2": [], "t3": []})
    windows = iter(("t0", "t1", "t2", "t3"))

    def drive(scenario: str, args: dict | None = None) -> dict:
        assert args is not None
        sent.append(args)
        schema = args["payload"]["schema"]
        fields = dict.fromkeys(schema, "x")
        if "region" in schema:
            fields["region"] = over.get("region", "West")
        return {"ok": True, "payload": {"state": "completed", "fields": fields}}

    def gate_events(since: str, action: str) -> list[dict]:
        if action == "sync":
            return _sync_events(f"s-{since}")
        return list(results.get(since, []))  # type: ignore[union-attr]

    retained = {
        "field": "region",
        "rule": "infer_geography_from_postal_code",
        "value": '"West"',
        "producer_key": "k1",
        "origin_packet_id": "g1",
        "state": "retained",
    }
    consumed = {"state": "consumed", "consumed_by": "converge:op-1", "outcome": "seeded"}
    mp.setattr(rail, "ceg_init_schema", lambda tenant: {"answer": {}})
    mp.setattr(rail, "stamp", lambda: next(windows))
    mp.setattr(rail, "drive", drive)
    mp.setattr(rail, "wait_leg_resolved", lambda *a, **k: True)
    mp.setattr(
        rail,
        "_wait_obligation_settled",
        lambda *a, **k: {"status": "no_findings", "evidence_revision": "e0"},
    )
    mp.setattr(rail, "_wait_obligation_moved", lambda *a, **k: dict(ob1))
    mp.setattr(rail, "obligation", lambda eid: dict(ob1))
    mp.setattr(rail, "gate_events", gate_events)
    mp.setattr(rail, "return_target_citations", lambda eid: [retained])
    mp.setattr(rail, "graph_return_targets", lambda eid: [consumed])

    def logs(*a: object, **k: object) -> list[str]:
        legs = [
            json.dumps(
                {
                    "event": "side_effects_graph_leg_resolved",
                    "entity_id": s["payload"]["entity_id"],
                    "synced": over.get("leg_synced", True),
                }
            )
            for s in sent
        ]
        return ["graph inference after sync", *legs]

    mp.setattr(rail, "logs", logs)
    mp.setattr(
        rail,
        "_wait_resync_evaluated",
        lambda since, *a, **k: (_sync_events(f"s-{since}"), ["graph inference after sync"]),
    )
    mp.setattr(
        rail, "cypher", lambda *a, **k: [['"94105"', f'"{over.get("station_region", "West")}"']]
    )
    mp.setattr(rail, "graph_return_target_count", lambda *a: over.get("noop_targets", 0))
    mp.setattr(rail.time, "sleep", lambda s: None)
    mp.setattr(rail, "verdict", lambda ok, p, signed_claim: "PASS" if ok else "FAIL")
    return sent


def test_feedback_drives_only_converges_and_sends_no_inference(mp: pytest.MonkeyPatch) -> None:
    sent = _feedback_rail(mp)
    results = _by_id(rail.c_feedback("ed25519"))
    assert results["P27"].verdict == "PASS", results["P27"].reason
    assert results["P30"].verdict == "PASS", results["P30"].reason
    # The driver never sends a graph-inference-result and never signs with CEG's key.
    assert [a["action"] for a in sent] == ["converge"] * 4
    assert all(a["key_id"] == "odoo-gl" for a in sent)
    base, change, consume, noop = (a["payload"] for a in sent)
    assert base["entity_id"] == change["entity_id"] == consume["entity_id"]
    assert "postal_code" not in base["entity"] and "postal_code" not in base["schema"]
    assert change["entity"]["postal_code"] == consume["entity"]["postal_code"] == "94105"
    assert "region" not in change["schema"] and "region" in consume["schema"]
    assert noop["domain"] == "plasticos" and noop["entity_id"] != base["entity_id"]
    assert all("ceg-gl" not in results[c].reason for c in ("P27", "P30"))


@pytest.mark.parametrize(
    ("over", "failed"),
    [
        ({"results": {"t1": [], "t2": [], "t3": []}}, "exactly one graph-inference-result"),
        (
            {
                "results": {
                    "t1": [{"event": "gate.ingress", "source_node": "graph", "request_id": "g1"}]
                }
            },
            "that result completed at Gate",
        ),
        ({"region": "det:region"}, "changed fact in the converge answer"),
        ({"station_region": "det:region"}, "resync to CEG"),
        (
            {
                "results": {
                    "t1": [
                        {"event": "gate.ingress", "source_node": "graph", "request_id": "g1"},
                        {
                            "event": "gate.completed",
                            "source_node": "enrichment-engine",
                            "request_id": "g1",
                        },
                    ],
                    "t3": [{"event": "gate.ingress", "source_node": "graph", "request_id": "g3"}],
                }
            },
            "plasticos sync sent no graph-inference-result",
        ),
        ({"noop_targets": 1}, "plasticos holds no graph-return target"),
        ({"leg_synced": False}, "CEG evaluated the resync through Gate"),
    ],
)
def test_feedback_p30_fails_on_each_missing_part(
    mp: pytest.MonkeyPatch, over: dict, failed: str
) -> None:
    _feedback_rail(mp, **over)
    p30 = _by_id(rail.c_feedback("ed25519"))["P30"]
    assert p30.verdict == "FAIL"
    assert failed in p30.reason


def test_p30_requires_every_part() -> None:
    ok = {
        "origin_results": 1,
        "origin_completed": 1,
        "obligation_accepted": True,
        "revisions_cited": True,
        "consuming_converge_completed": True,
        "changed_fact": True,
        "resynced": True,
        "resync_evaluated": True,
        "resync_results": 0,
        "noop_converge_completed": True,
        "noop_synced": True,
        "noop_results": 0,
        "noop_targets": 0,
        "noop_field_absent": True,
    }
    assert all(rail.p30_requirements(**ok).values())
    for key, bad in (
        ("origin_results", 2),
        ("origin_results", 0),
        ("resync_results", 1),
        ("noop_results", 1),
        ("noop_targets", -1),
        ("resync_evaluated", False),
        ("noop_synced", False),
    ):
        assert not all(rail.p30_requirements(**{**ok, key: bad}).values()), key


def test_graph_ingress_counts_only_results_graph_sent() -> None:
    events = [
        {"event": "gate.ingress", "source_node": "graph", "request_id": "a"},
        {"event": "gate.ingress", "source_node": "enrichment-engine", "request_id": "b"},
        {"event": "gate.completed", "source_node": "graph", "request_id": "a"},
    ]
    assert rail.graph_ingress(events) == [events[0]]


# ── N13 REMEDIATE: P23 as an end-to-end replay witness after a CEG restart ──


def _dup_rail(mp: pytest.MonkeyPatch, **over: object) -> list[dict]:
    """Fake every rail probe c_inference_dup uses; return the recorded drive() payloads."""
    sent: list[dict] = []
    ob = {
        "status": "accepted",
        "evidence_revision": "e1",
        "rule_revision": "r1",
        "accepted_key": "k1",
        "wire_key": "k1",
    }
    origin = [
        {"event": "gate.ingress", "source_node": "graph", "request_id": "g1"},
        {"event": "gate.completed", "source_node": "enrichment-engine", "request_id": "g1"},
    ]
    results = over.get("results", {"t1": origin, "t2": []})
    windows = iter(("t1", "t2"))
    started = iter(over.get("started", ("2026-12-03T20:00:00Z", "2026-12-03T20:05:00Z")))  # type: ignore[arg-type]
    counts = iter(over.get("counts", (1, 1)))  # type: ignore[arg-type]
    decision = over.get("decision", "{'unchanged': 1}")

    routes = iter(over.get("routes", (True, True)))  # type: ignore[arg-type]
    probes: list[bool] = []

    def drive(scenario: str, args: dict | None = None) -> dict:
        assert args is not None
        if args["action"] == "health-assess":
            routed = next(routes, routes_last)
            probes.append(routed)
            if routed:
                return {"ok": True, "response": {"source_node": "graph"}}
            return {"ok": False, "error": "NoHealthyNodeError: graph unhealthy"}
        sent.append(args)
        return {"ok": True, "payload": {"state": "completed", "fields": {}}}

    routes_last = over.get("routes_last", True)

    def gate_events(since: str, action: str) -> list[dict]:
        if action == "sync":
            return _sync_events(f"s-{since}")
        return list(results.get(since, []))  # type: ignore[union-attr]

    def logs(*a: object, **k: object) -> list[str]:
        return [
            json.dumps(
                {
                    "event": "side_effects_graph_leg_resolved",
                    "entity_id": s["payload"]["entity_id"],
                    "synced": True,
                }
            )
            for s in sent
        ]

    restarts: list[list[str]] = []

    def sh(cmd: list[str], timeout: int = 0) -> object:
        restarts.append(cmd)
        return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    mp.setattr(rail, "ceg_init_schema", lambda tenant: {"answer": {}})
    mp.setattr(rail, "stamp", lambda: next(windows))
    mp.setattr(rail, "drive", drive)
    mp.setattr(rail, "wait_leg_resolved", lambda *a, **k: True)
    mp.setattr(rail, "_wait_obligation_settled", lambda *a, **k: dict(ob))
    mp.setattr(rail, "obligation", lambda eid: {**ob, **over.get("ob2", {})})  # type: ignore[dict-item]
    mp.setattr(rail, "gate_events", gate_events)
    mp.setattr(rail, "graph_return_target_count", lambda *a: next(counts))
    mp.setattr(rail, "logs", logs)
    mp.setattr(
        rail,
        "_wait_resync_evaluated",
        lambda since, *a, **k: (
            _sync_events(f"s-{since}"),
            [f"graph inference after sync tenant=synthneutral: {decision}"],
        ),
    )
    mp.setattr(rail, "_started_at", lambda c: next(started))
    mp.setattr(rail, "sh", sh)
    mp.setattr(rail, "wait_ready", lambda *a, **k: over.get("ready", {"ready": True}))
    mp.setattr(rail.time, "sleep", lambda s: None)
    mp.setattr(rail, "verdict", lambda ok, p, signed_claim: "PASS" if ok else "FAIL")
    mp.setattr(rail, "_dup_restarts", restarts, raising=False)
    mp.setattr(rail, "_dup_probes", probes, raising=False)
    mp.setattr(rail.time, "monotonic", iter(range(0, 10**6, 10)).__next__)
    return sent


def test_p23_replays_through_converges_after_a_ceg_restart(mp: pytest.MonkeyPatch) -> None:
    sent = _dup_rail(mp)
    [p23] = rail.c_inference_dup("ed25519")
    assert p23.verdict == "PASS", p23.reason
    # Only EIE converges through Gate; no driver-signed graph-inference-result.
    assert [a["action"] for a in sent] == ["converge", "converge"]
    assert all(a["key_id"] == "odoo-gl" for a in sent)
    first, replay = (a["payload"] for a in sent)
    assert first["entity"] == replay["entity"] and first["schema"] == replay["schema"]
    assert first["entity"]["postal_code"] == "94105"
    assert ["docker", "restart", "l9e2e-ceg"] in rail._dup_restarts  # type: ignore[attr-defined]
    assert "ceg-gl" not in p23.reason
    assert "not witnessed" in p23.reason


@pytest.mark.parametrize(
    ("over", "failed"),
    [
        ({"results": {"t1": [], "t2": []}}, "exactly one graph-inference-result"),
        ({"counts": (0, 0)}, "EIE intake queued exactly one target"),
        ({"started": ("t", "t")}, "CEG restarted"),
        ({"decision": "{'emit': 1}"}, "CEG decided no new work"),
        (
            {
                "results": {
                    "t1": [
                        {"event": "gate.ingress", "source_node": "graph", "request_id": "g1"},
                        {
                            "event": "gate.completed",
                            "source_node": "enrichment-engine",
                            "request_id": "g1",
                        },
                    ],
                    "t2": [{"event": "gate.ingress", "source_node": "graph", "request_id": "g2"}],
                }
            },
            "the replay sent no graph-inference-result",
        ),
        ({"counts": (1, 2)}, "EIE intake gained no target"),
        ({"ob2": {"evidence_revision": "e2"}}, "obligation revisions, key and status unchanged"),
        ({"ob2": {"status": "pending"}}, "obligation revisions, key and status unchanged"),
    ],
)
def test_p23_fails_on_each_missing_part(mp: pytest.MonkeyPatch, over: dict, failed: str) -> None:
    _dup_rail(mp, **over)
    [p23] = rail.c_inference_dup("ed25519")
    assert p23.verdict == "FAIL"
    assert failed in p23.reason


def test_p23_ceg_that_does_not_come_back_stops_the_run(mp: pytest.MonkeyPatch) -> None:
    _dup_rail(mp, ready={"ready": False})
    with pytest.raises(rail.StackUnusableError, match="P23 restart"):
        rail.c_inference_dup("ed25519")


def test_p23_no_new_work_reads_ceg_decisions() -> None:
    line = "graph inference after sync tenant=synthneutral: {}"
    assert rail.p23_no_new_work([line.replace("{}", "{'unchanged': 1}")])
    assert rail.p23_no_new_work([line.replace("{}", "{'same_findings': 1}")])
    assert not rail.p23_no_new_work([line.replace("{}", "{'emit': 1}")])
    assert not rail.p23_no_new_work(
        [line.replace("{}", "{'unchanged': 1}"), line.replace("{}", "{'emit': 1}")]
    )
    assert not rail.p23_no_new_work([])


def test_p23_replays_only_after_gate_routes_to_graph_again(mp: pytest.MonkeyPatch) -> None:
    # Baseline routed; right after the restart Gate still holds graph unhealthy twice.
    _dup_rail(mp, routes=(True, False, False, True))
    [p23] = rail.c_inference_dup("ed25519")
    assert p23.verdict == "PASS", p23.reason
    assert rail._dup_probes == [True, False, False, True]  # type: ignore[attr-defined]
    assert p23.observed["ceg_restart"]["graph_routable"] is True


def test_p23_is_not_run_when_the_route_probe_never_reached_graph(mp: pytest.MonkeyPatch) -> None:
    _dup_rail(mp, routes=(False,))
    [p23] = rail.c_inference_dup("ed25519")
    assert p23.verdict == "NOT_RUN"
    assert ["docker", "restart", "l9e2e-ceg"] not in rail._dup_restarts  # type: ignore[attr-defined]


def test_p23_graph_never_routable_after_restart_stops_the_run(mp: pytest.MonkeyPatch) -> None:
    _dup_rail(mp, routes=(True,), routes_last=False)
    with pytest.raises(rail.StackUnusableError, match="graph routable False"):
        rail.c_inference_dup("ed25519")


# ── N16: M2 first proof (CEG M2-L1 hand-off, pack synthneutral r9) ──


@pytest.mark.parametrize(
    ("role", "region", "expected"),
    [
        ("heavy", None, 0.7424),
        ("light", None, 0.6630),
        ("heavy", "West", 0.9924),
        ("light", "West", 0.9130),
        ("heavy", "East", 0.5924),
        ("light", "East", 0.5130),
    ],
)
def test_m2_oracle_matches_cegs_table(role: str, region: str | None, expected: float) -> None:
    assert rail.m2_oracle(rail.M2_LOADS[role], region) == pytest.approx(expected, abs=5e-5)


def _rank(order: tuple[str, ...], light_region: str | None) -> dict:
    regions = {"heavy": None, "light": light_region}
    return {
        "ok": True,
        "order": order,
        "scores": {r: rail.m2_oracle(rail.M2_LOADS[r], regions[r]) for r in order},
    }


def test_m2_ranking_requires_the_order_and_the_oracle_scores() -> None:
    assert rail.m2_ranking_holds(_rank(("heavy", "light"), None), "M2-FP-1")
    assert rail.m2_ranking_holds(_rank(("light", "heavy"), "West"), "M2-FP-3")
    assert rail.m2_ranking_holds(_rank(("heavy", "light"), "East"), "M2-FP-5a")
    # Wrong order, a missing station, a score off the oracle, a failed match: never holds.
    assert not rail.m2_ranking_holds(_rank(("light", "heavy"), "West"), "M2-FP-1")
    assert not rail.m2_ranking_holds(_rank(("heavy",), None), "M2-FP-1")
    off = _rank(("light", "heavy"), "West")
    off["scores"]["light"] += 0.01
    assert not rail.m2_ranking_holds(off, "M2-FP-3")
    assert not rail.m2_ranking_holds({**_rank(("heavy", "light"), None), "ok": False}, "M2-FP-1")


def test_m2_observed_row_carries_observed_companions_and_the_observed_line() -> None:
    row = rail.m2_observed_row("st-x", 2, title="T", max_load=300.0, postal_code="94105")
    assert row["line_provenance"] == "observed"
    assert row["sync_version"] == 2
    for name in ("title", "max_load", "postal_code"):
        assert row[f"{name}_provenance"] == "observed"
    assert row["handled_kinds"] == [
        {"code": "K1", "slot_id": "st-x-s1", "direction": "in", "provenance": "observed"}
    ]


def test_m2_step_5b_and_gate_dedup_are_recorded_as_not_observable() -> None:
    assert "M2-FP-5b" not in rail.CASE_IDS["m2_first_proof"]
    for item in rail.M2_NOT_OBSERVABLE.values():
        assert (item["status"], item["verdict"]) == ("UNKNOWN", "NOT OBSERVABLE ON RAIL")
        assert item["reason"]
    assert "IB-Odoo_19" in rail.M2_NOT_OBSERVABLE["M2-FP-5b"]["reason"]


def test_observed_writer_fixture_is_rail_key_material_with_sync_only() -> None:
    gen = (rail.HERE / "scripts" / "gen_keys.py").read_text()
    assert '"obsw-gl"' in gen
    assert 'KEYSET = "4"' in gen
    assert "^GL_KEYSET='4'$" in (rail.HERE / "scripts" / "rail.sh").read_text()
    for compose in ("compose.gate_loop.yml", "compose.gate_loop.hmac.yml"):
        text = (rail.HERE / compose).read_text()
        start = text.index("L9_KEY_ALLOWED_ACTIONS_JSON: >-")
        lines = text[start:].splitlines()[1:]
        block = []
        for ln in lines:
            if not ln.startswith("        "):
                break
            block.append(ln.strip())
        policy = json.loads(" ".join(block))
        assert policy["obsw-gl"] == {
            "node": "odoo-plasticos-sync",
            "kind": "consumer",
            "tenants": ["synthneutral"],
            "actions": ["sync"],
        }


def test_m2_obligation_reads_accepted_values_one_row_per_key(mp: pytest.MonkeyPatch) -> None:
    # cypher() splits plain output on ", ": a list column would break the row (rail 20261203T233118Z).
    answers = iter(
        (
            [['"accepted"', '"emit"', "NULL", '"e2"']],
            [['"accepted_findings_digest"', '"d1"'], ['"accepted_key"', '"k1"']],
        )
    )
    mp.setattr(rail, "cypher", lambda *a, **k: next(answers))
    assert rail.m2_obligation("st-light-x") == {
        "status": "accepted",
        "decision": "emit",
        "pending_key": None,
        "evidence_revision": "e2",
        "accepted": {"accepted_findings_digest": "d1", "accepted_key": "k1"},
    }


# ── IV-R1E enrich_single: the pure judges ─────────────────────────────────────────────────────


def _enrich_result(eid: str = FACILITY) -> tuple[dict, dict]:
    """A driver `execute` result in the shape recorded on the rail (deterministic provider)."""
    request = rail.enrich_payload(eid)
    fields = {"name": f"TEST_ONLY {eid}", "capacity_tons_month": 24.9, "tier": "det:tier:23ebcc4b"}
    result = {
        "ok": True,
        "gate_signature_valid": True,
        "response": {
            "packet_type": "response",
            "action": "enrich",
            "source_node": "enrichment-engine",
            "tenant": "plasticos",
            "generation": 2,
            "root_id": "r-1",
            "signing_key_id": "gate-gl",
            "provenance": {
                "origin_kind": "gate",
                "requested_action": "enrich",
                "resolved_by_gate": True,
                "route_kind": "external_ingress",
                "original_source_node": "odoo",
            },
        },
        "payload": {
            "state": "completed",
            "fields": dict(fields),
            "feature_vector": {
                "fields_enriched": ["capacity_tons_month", "tier", "name"],
                "per_field_confidence": {"capacity_tons_month": 0.95, "tier": 0.95, "name": 0.95},
                "requested_fields": ["capacity_tons_month", "name", "tier"],
            },
            "enrichment_payload": {
                "raw": [
                    {
                        "confidence": 0.95,
                        "fields": dict(fields),
                        "provider": "deterministic",
                        "synthetic_fields": ["capacity_tons_month", "tier"],
                    }
                ]
            },
        },
    }
    return result, request


def test_enrich_judge_passes_the_recorded_shape() -> None:
    result, request = _enrich_result()
    checks = rail.judge_enrich(result, request)
    assert all(checks.values()), checks


@pytest.mark.parametrize(
    ("mutate", "failed"),
    [
        (
            lambda r: r.update(gate_signature_valid=False),
            "response signed by Gate (gate-gl) and verified",
        ),
        (
            lambda r: r["response"].update(signing_key_id="eie-gl"),
            "response signed by Gate (gate-gl) and verified",
        ),
        (
            lambda r: r["response"].update(source_node="graph"),
            "routed by Gate to enrichment-engine",
        ),
        (
            lambda r: r["response"]["provenance"].update(original_source_node="operator"),
            "packet provenance names the consumer origin",
        ),
        (lambda r: r["payload"].update(state="failed"), "state completed"),
        (
            lambda r: r["payload"]["fields"].pop("tier"),
            (
                "every requested field returned",
                "each provider-produced field is the value returned",
            ),
        ),
        (
            lambda r: r["payload"]["feature_vector"]["per_field_confidence"].pop("tier"),
            "feature_vector lists each requested field as enriched, with a confidence",
        ),
        (
            lambda r: r["payload"]["enrichment_payload"]["raw"][0].update(provider="perplexity"),
            "enrichment_payload names the deterministic provider",
        ),
        (
            lambda r: r["payload"]["fields"].update(capacity_tons_month=1.0),
            "each provider-produced field is the value returned",
        ),
        (
            lambda r: r["payload"]["fields"].update(name="renamed"),
            "each field not produced is the request's own value",
        ),
    ],
)
def test_enrich_judge_fails_exactly_the_broken_checks(mutate, failed) -> None:  # type: ignore[no-untyped-def]
    result, request = _enrich_result()
    mutate(result)
    checks = rail.judge_enrich(result, request)
    expected = [failed] if isinstance(failed, str) else list(failed)
    assert [k for k, v in checks.items() if not v] == expected


def test_refusal_judge_needs_status_code_and_no_dispatch() -> None:
    refused = {
        "http_status": 403,
        "body": {"detail": {"code": "action_not_permitted", "message": "not permitted"}},
    }
    expected = rail.ENRICH_REFUSALS["op-gl"]
    assert rail.judge_refusal(refused, expected, [{"event": "gate.failure"}]) is True
    # Dispatched anyway: Gate recorded a completion for this request.
    assert rail.judge_refusal(refused, expected, [{"event": "gate.completed"}]) is False
    # Wrong code, wrong status, or an answered request: not a refusal.
    wrong_code = {**refused, "body": {"detail": {"code": "invalid_transport_packet"}}}
    assert rail.judge_refusal(wrong_code, expected, []) is False
    assert rail.judge_refusal({**refused, "http_status": 400}, expected, []) is False
    assert (
        rail.judge_refusal({"http_status": 200, "payload": {"state": "completed"}}, expected, [])
        is False
    )
    rogue = {"http_status": 400, "body": {"detail": {"code": "invalid_transport_packet"}}}
    assert rail.judge_refusal(rogue, rail.ENRICH_REFUSALS["rogue-gl"], []) is True


def test_enrich_single_is_registered_with_its_ids() -> None:
    assert rail.CASES["enrich_single"] is rail.c_enrich_single
    assert rail.CASE_IDS["enrich_single"] == ("IV-R1-E1", "IV-R1-E2", "IV-R1-E3")


# ── Auditor finding for #546 (IV-R1E): plain `enrich` must make no graph write ──
#
# IV-R1-E1 never reads Neo4j for its own entity; only E3 reads Neo4j, for the
# enrich-and-sync entity. So a plain `enrich` that wrote a Facility would still
# PASS E1. The case below drives c_enrich_single with every rail probe faked:
# everything passes except that Neo4j holds a Facility for the `enrich` entity.
# E1 must then not PASS.


def _enrich_single_rail(mp: pytest.MonkeyPatch) -> dict[str, str]:
    enrich_ids: list[str] = []

    def drive(scenario: str, args: dict | None = None) -> dict:
        assert args is not None
        payload = args["payload"]
        eid = payload["entity_id"]
        if scenario == "execute":
            enrich_ids.append(eid)
            result, _ = _enrich_result(eid)
            return result
        if args["key_id"] in rail.ENRICH_REFUSALS:
            status, code = rail.ENRICH_REFUSALS[args["key_id"]]
            return {
                "http_status": status,
                "body": {"detail": {"code": code}},
                "request_packet_id": f"p-{eid}",
            }
        return {
            "http_status": 200,
            "gate_signature_valid": True,
            "response": {"signing_key_id": "gate-gl", "source_node": "enrichment-engine"},
            "payload": {"state": "completed"},
        }

    def psql(sql: str) -> list[str]:
        return ["1"] if any(f"'{e}'" in sql for e in enrich_ids) else ["0"]

    def facility(db: str, fid: str, timeout: float = 120) -> dict:
        # The plain `enrich` entity got a Facility (a graph write); enrich-and-sync did not.
        return {"facility_count": 1 if fid in enrich_ids else 0}

    def gate_events_for(since: str, packet_id: str) -> list[dict]:
        return [{"event": "gate.completed"}] if packet_id == "r-1" else []

    def logs(container: str, since: str, needles: tuple, limit: object = None) -> list[str]:
        return [f"{needles[0]} side_effects graph_write_requires_converge"]

    mp.setattr(rail, "drive", drive)
    mp.setattr(rail, "psql", psql)
    mp.setattr(rail, "facility", facility)
    mp.setattr(rail, "gate_events_for", gate_events_for)
    mp.setattr(rail, "logs", logs)
    mp.setattr(rail, "stamp", lambda: "2026-12-04T00:00:00Z")
    mp.setattr(rail.time, "sleep", lambda _s: None)
    mp.setattr(rail, "verdict", lambda ok, p, signed_claim: "PASS" if ok else "FAIL")
    return {r.id: r.verdict for r in rail.c_enrich_single("ed25519")}


def test_audit_plain_enrich_that_writes_the_graph_does_not_pass(mp: pytest.MonkeyPatch) -> None:
    verdicts = _enrich_single_rail(mp)
    assert verdicts["IV-R1-E2"] == "PASS" and verdicts["IV-R1-E3"] == "PASS", verdicts
    assert verdicts["IV-R1-E1"] != "PASS", (
        "IV-R1-E1 passed although Neo4j holds a Facility for the plain `enrich` entity: "
        "E1 must assert that `enrich` makes no graph write"
    )


# ── N22: conflict carrier v1 rail case (D16) ──


def test_cm_converge_payload_is_a_v2_request_with_the_consumers_observations() -> None:
    sent = rail.cm_converge_payload("st-1", rail.CM_OBSERVATIONS)
    body = sent["payload"]
    assert (sent["action"], sent["key_id"], body["contract"]) == (
        "converge",
        "odoo-gl",
        "eie.converge.request/v2",
    )
    assert body["targets"] == [{"field": "band"}]
    assert body["object_type"] == "synthneutral"  # a v1 member v2 still carries (EnrichRequest)
    assert [(o["value"], o["confidence"]) for o in body["observations"]] == list(
        rail.CM_OBSERVATIONS
    )
    assert "observations" not in rail.cm_converge_payload("st-1")["payload"]


def test_cm_is_not_run_on_any_other_ceg_revision(mp: pytest.MonkeyPatch) -> None:
    mp.setattr(rail, "running_ceg_revision", lambda: "84bd422d45d01b86fc92034ccacf92307a766346")
    results = rail.c_conflict_marker_v1("ed25519")
    assert [r.id for r in results] == ["CM-NEG", "CM-1", "CM-2", "CM-3"]
    assert {r.verdict for r in results} == {"NOT_RUN"}
    assert "576b2df6922c" in results[0].reason


def test_cm_station_reads_the_stored_conflict_json_split_by_cypher(
    mp: pytest.MonkeyPatch,
) -> None:
    stored = {"candidates": [{"confidence": 0.6, "source": "observation", "value": "B-x"}]}
    literal = json.dumps(json.dumps(stored, sort_keys=True))  # cypher-shell's quoted string
    answers = iter(([['"B-obs"', '"observed"', '"conflicting"']], [literal.split(", ")]))
    mp.setattr(rail, "cypher", lambda *a, **k: next(answers))
    assert rail.cm_station("st-1") == {
        "value": "B-obs",
        "provenance": "observed",
        "state": "conflicting",
        "conflict": stored,
    }


_SENT = dict(rail.CM_OBSERVATIONS)  # value -> the consumer's confidence


def _candidates(*values: tuple[str, str]) -> dict:
    """Candidates as the carrier stores them; an observation keeps the confidence it was sent."""
    return {
        "candidates": [
            {
                "value": v,
                "source": s,
                "confidence": _SENT.get(v, 0.5) if s == "observation" else 0.5,
            }
            for v, s in values
        ]
    }


def _with(conflict: dict, i: int, **change: object) -> dict:
    """``conflict`` with candidate ``i`` changed; a None value drops the key."""
    out = json.loads(json.dumps(conflict))
    for k, v in change.items():
        if v is None:
            out["candidates"][i].pop(k, None)
        else:
            out["candidates"][i][k] = v
    return out


_SENT_PAIR = _candidates(("B-x", "observation"), ("B-y", "observation"), ("det", "claim"))


@pytest.mark.parametrize(
    ("conflict", "carries"),
    [
        (_candidates(("B-x", "observation"), ("B-y", "observation")), True),
        # Codex #549: confidences must be the ones sent, and every candidate well formed.
        (_with(_SENT_PAIR, 0, confidence=None), False),  # dropped
        (_with(_with(_SENT_PAIR, 0, confidence=0.4), 1, confidence=0.6), False),  # swapped
        (_with(_SENT_PAIR, 2, confidence=1.5), False),  # out of range
        (_with(_SENT_PAIR, 2, confidence=True), False),  # not a number
        (_with(_SENT_PAIR, 2, value=None), False),  # no value
        (_with(_SENT_PAIR, 2, value=["a"]), False),  # not a scalar
        (_candidates(("B-x", "observation"), ("B-y", "observation"), ("det", "claim")), True),
        (_candidates(("B-x", "observation")), False),
        (_candidates(("B-x", "observation"), ("B-z", "observation")), False),
        (_candidates(("B-x", "observation"), ("B-y", "vendor")), False),
        (_candidates(*[(f"v{i}", "claim") for i in range(9)]), False),
        (None, False),
    ],
)
def test_cm_conflict_carries_the_carriers_candidates(conflict: object, carries: bool) -> None:
    assert rail.cm_conflict_carries(conflict) is carries


def test_cm_untouched_means_the_fixture_value_and_no_annotation() -> None:
    clean = {"value": "B-obs", "provenance": "observed", "state": None, "conflict": None}
    assert rail.cm_untouched(clean)
    assert not rail.cm_untouched({**clean, "state": "conflicting"})
    assert not rail.cm_untouched({**clean, "conflict": {"candidates": []}})
    assert not rail.cm_untouched({**clean, "provenance": "enriched"})


def _cm_rail(mp: pytest.MonkeyPatch, **over: object) -> list[tuple[str, object]]:
    """Fake every probe the conflict-marker case uses; return the recorded calls."""
    calls: list[tuple[str, object]] = []
    flag = {"on": False}
    stations = iter(
        over.get(
            "stations",
            (
                {"value": "B-obs", "provenance": "observed", "state": None, "conflict": None},
                {
                    "value": "B-obs",
                    "provenance": "observed",
                    "state": "conflicting",
                    "conflict": _candidates(("B-x", "observation"), ("B-y", "observation")),
                },
                {"value": "B-obs", "provenance": "observed", "state": None, "conflict": None},
            ),
        )
    )
    matches = iter(
        over.get(
            "matches",
            (
                {
                    "ok": True,
                    "order": ("contested", "plain"),
                    "scores": {"contested": 0.8, "plain": 0.6},
                    "conflicting_evidence": {"contested": [], "plain": []},
                },
                {
                    "ok": True,
                    "order": ("contested", "plain"),
                    "scores": {"contested": 0.8, "plain": 0.6},
                    "conflicting_evidence": {"contested": [{"field": "band"}], "plain": []},
                },
            ),
        )
    )

    def set_flag(on: bool) -> dict:
        calls.append(("flag", on))
        if over.get("restore_fails") and not on and flag["on"]:
            raise rail.ProbeError("recreate failed")
        flag["on"] = on
        return {"carrier": on}

    def drive(scenario: str, args: dict | None = None) -> dict:
        assert args is not None
        calls.append(("drive", (args["action"], args.get("key_id"), flag["on"])))
        return {"ok": True, "payload": {"state": "completed"}}

    mp.setattr(rail, "running_ceg_revision", lambda: rail.CONFLICT_MARKER_CEG_REVISION)
    mp.setattr(rail, "set_eie_conflict_marker", set_flag)
    mp.setattr(rail, "drive", drive)
    mp.setattr(rail, "m2_observed_sync", lambda *rows: calls.append(("fixture", len(rows))) or {})
    mp.setattr(rail, "node_acked", lambda *a: True)
    mp.setattr(rail, "cm_match", lambda ids: next(matches))
    mp.setattr(rail, "cm_station", lambda sid: next(stations))
    mp.setattr(rail, "stamp", lambda: "t")
    mp.setattr(rail, "wait_leg_resolved", lambda *a, **k: True)
    mp.setattr(rail.time, "sleep", lambda s: None)
    mp.setattr(rail, "verdict", lambda ok, p, signed_claim: "PASS" if ok else "FAIL")
    return calls


def test_cm_passes_and_restores_eies_carrier_flag(mp: pytest.MonkeyPatch) -> None:
    calls = _cm_rail(mp)
    results = {r.id: r for r in rail.c_conflict_marker_v1("ed25519")}
    assert {k: v.verdict for k, v in results.items()} == dict.fromkeys(
        ("CM-NEG", "CM-1", "CM-2", "CM-3"), "PASS"
    )
    flags = [c[1] for c in calls if c[0] == "flag"]
    assert flags == [False, True, False]  # off for CM-NEG, on for CM-1..3, restored off
    converges = [c[1] for c in calls if c[0] == "drive"]
    assert converges[0] == ("converge", "odoo-gl", False)
    assert all(c == ("converge", "odoo-gl", True) for c in converges[1:])
    assert "CM-4" in results["CM-1"].observed["not_observable_on_rail"]


@pytest.mark.parametrize(
    ("over", "case", "failed"),
    [
        (
            {
                "stations": (
                    {
                        "value": "B-obs",
                        "provenance": "observed",
                        "state": "conflicting",
                        "conflict": None,
                    },
                    {
                        "value": "B-obs",
                        "provenance": "observed",
                        "state": "conflicting",
                        "conflict": _candidates(("B-x", "observation"), ("B-y", "observation")),
                    },
                    {"value": "B-obs", "provenance": "observed", "state": None, "conflict": None},
                )
            },
            "CM-NEG",
            "graph unchanged no marker",
        ),
        (
            {
                "stations": (
                    {"value": "B-obs", "provenance": "observed", "state": None, "conflict": None},
                )
                * 3
            },
            "CM-1",
            "state conflicting",
        ),
        (
            {
                "stations": (
                    {"value": "B-obs", "provenance": "observed", "state": None, "conflict": None},
                    {
                        "value": "det",
                        "provenance": "enriched",
                        "state": "conflicting",
                        "conflict": _candidates(("B-x", "observation"), ("B-y", "observation")),
                    },
                    {"value": "B-obs", "provenance": "observed", "state": None, "conflict": None},
                )
            },
            "CM-1",
            "observed value unchanged",
        ),
        (
            {
                "stations": (
                    {"value": "B-obs", "provenance": "observed", "state": None, "conflict": None},
                    {
                        "value": "B-obs",
                        "provenance": "observed",
                        "state": "conflicting",
                        "conflict": _candidates(("B-x", "observation"), ("B-y", "observation")),
                    },
                    {
                        "value": "B-obs",
                        "provenance": "observed",
                        "state": "conflicting",
                        "conflict": None,
                    },
                )
            },
            "CM-3",
            "marker cleared and observed value kept",
        ),
        (
            {
                "matches": (
                    {
                        "ok": True,
                        "order": ("contested", "plain"),
                        "scores": {"contested": 0.8, "plain": 0.6},
                        "conflicting_evidence": {},
                    },
                    {
                        "ok": True,
                        "order": ("plain", "contested"),
                        "scores": {"contested": 0.5, "plain": 0.6},
                        "conflicting_evidence": {"contested": [{"field": "band"}]},
                    },
                )
            },
            "CM-2",
            "ranking unchanged",
        ),
    ],
)
def test_cm_fails_each_step_on_its_own_evidence(
    mp: pytest.MonkeyPatch, over: dict, case: str, failed: str
) -> None:
    _cm_rail(mp, **over)
    result = {r.id: r for r in rail.c_conflict_marker_v1("ed25519")}[case]
    assert result.verdict == "FAIL"
    assert failed in result.reason


def test_cm_a_failed_restore_of_eies_flag_stops_the_run(mp: pytest.MonkeyPatch) -> None:
    _cm_rail(mp, restore_fails=True)
    with pytest.raises(rail.StackUnusableError, match="not restored to off"):
        rail.c_conflict_marker_v1("ed25519")


def test_cm_unknown_is_recorded_as_not_observable() -> None:
    assert "CM-4" not in rail.CASE_IDS["conflict_marker_v1"]
    item = rail.CM_NOT_OBSERVABLE["CM-4"]
    assert (item["status"], item["verdict"]) == ("UNKNOWN", "NOT OBSERVABLE ON RAIL")


def test_cm_rail_fixtures_flags_and_pii_declaration() -> None:
    compose = (rail.HERE / "compose.gate_loop.yml").read_text()
    for line in (
        'SYNC_CONFLICT_MARKER_ENABLED: "true"',
        'MATCH_CONSUMER_CONTRACT_ENABLED: "true"',
        'MATCH_CONSUMER_CONFLICTING_EVIDENCE_ENABLED: "true"',
        "L9_GRAPH_CONFLICT_MARKER_ENABLED: ${GL_EIE_CONFLICT_MARKER:-false}",
    ):
        assert line in compose
    spec = yaml.safe_load((rail.HERE / "cartridges/synthneutral/spec.yaml").read_text())
    assert spec["compliance"] == {"pii": {"fields": []}}


# ── auditor (#549): CM-3 proves a clearing only of a marker CM-1 stored ──
#
# CM-3 asserts "the marker cleared by a higher version". Its requirement is cm_untouched(st3):
# no state and no conflict after the later converge. A Station that never held a marker meets
# that too, so when CM-1 stored nothing (CEG ignored the carrier, EIE sent no marker) CM-3 still
# PASSes and the ledger claims a clearing that never happened. CM-3 must require that the
# marker was stored before it was cleared (CM-1's readback: state conflicting, candidates as sent).


def test_audit_cm3_does_not_pass_when_no_marker_was_ever_stored(mp: pytest.MonkeyPatch) -> None:
    clean = {"value": "B-obs", "provenance": "observed", "state": None, "conflict": None}
    _cm_rail(mp, stations=(clean, clean, clean))
    results = {r.id: r for r in rail.c_conflict_marker_v1("ed25519")}
    assert results["CM-1"].verdict == "FAIL"
    assert results["CM-3"].verdict != "PASS", (
        "CM-3 passed although no marker was ever stored: a clearing must be of a marker "
        "CM-1 read back"
    )

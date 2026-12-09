"""Lane N19: the retraction_v1 rail case's verdict functions and its rail-only switches.

The case itself runs on the gate_loop rail (EIE + Gate + CEG + Neo4j), which the CTO runs at the
integrated heads. These tests pin, without the rail, what each verdict function accepts and
refuses, that EIE's internal finding identity is the rail's, and that joint retraction v1 is on
only inside the case's window: every compose default stays off, and so do the code defaults.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from app.core.config import Settings
from app.services.graph_return_channel import finding_identity
from tests.e2e.gate_loop import rail

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "tests" / "e2e" / "gate_loop" / "compose.gate_loop.yml"
S = "sn-rt-0001"
WIRE = "ceg-wire-key"
FIELD = rail.N19_DERIVED_FIELD
IDENTITY = finding_identity(WIRE, S, "region", rail.N19_RULE)


def test_the_rail_keys_findings_as_eie_does() -> None:
    assert rail.n19_finding_identity(WIRE, S, "region", rail.N19_RULE) == IDENTITY


def _target(**over: str) -> dict:
    row = {
        "field": "region",
        "rule": rail.N19_RULE,
        "producer_key": WIRE,
        "finding_key": IDENTITY,
        "state": "retained",
        "reason": "",
    }
    row.update(over)
    return row


def test_rv1_needs_the_finding_under_cegs_wire_key() -> None:
    assert rail.rv1_finding_retained([_target()], WIRE, S)
    assert not rail.rv1_finding_retained([_target()], "", S)
    assert not rail.rv1_finding_retained([_target(producer_key="other")], WIRE, S)
    assert not rail.rv1_finding_retained([_target(finding_key=WIRE)], WIRE, S)
    assert not rail.rv1_finding_retained([_target(field="band")], WIRE, S)


def _source(**over: object) -> dict:
    intent = {
        "seq": 7,
        "origin": "converge",
        "fields": {
            FIELD: "west",
            f"{FIELD}_provenance": "enriched",
            "line_provenance": "enriched",
        },
        "field_lineage": {FIELD: {"findings": [IDENTITY], "provider_evidence": False}},
    }
    intent.update(over)
    return intent


def test_rv2_needs_the_enriched_value_and_its_lineage() -> None:
    assert rail.rv2_lineage_recorded(_source(), FIELD, IDENTITY)
    assert not rail.rv2_lineage_recorded(None, FIELD, IDENTITY)
    assert not rail.rv2_lineage_recorded(_source(origin="enrich"), FIELD, IDENTITY)
    assert not rail.rv2_lineage_recorded(_source(field_lineage=None), FIELD, IDENTITY)
    observed = _source(fields={FIELD: "x", f"{FIELD}_provenance": "observed"})
    assert not rail.rv2_lineage_recorded(observed, FIELD, IDENTITY)


def test_rv3_needs_exactly_one_retraction_with_a_withdrawal_queued() -> None:
    one = {"retracts_key": IDENTITY, "state": "withdrawal_queued"}
    assert rail.rv3_retraction_recorded([one], IDENTITY)
    assert not rail.rv3_retraction_recorded([], IDENTITY)
    assert not rail.rv3_retraction_recorded([one, one], IDENTITY)
    assert not rail.rv3_retraction_recorded([{**one, "state": "no_match"}], IDENTITY)


def _withdrawal(**over: object) -> dict:
    intent = {
        "seq": 9,
        "origin": "retraction",
        "fields": {"withdrawn_fields": [FIELD], "line_provenance": "enriched"},
    }
    intent.update(over)
    return intent


def test_rv4_needs_one_named_field_no_value_and_a_higher_version() -> None:
    assert rail.rv4_withdrawal_row(_withdrawal(), 7, FIELD)
    assert not rail.rv4_withdrawal_row(_withdrawal(seq=7), 7, FIELD)
    assert not rail.rv4_withdrawal_row(None, 7, FIELD)
    with_value = {"withdrawn_fields": [FIELD], "line_provenance": "enriched", FIELD: None}
    assert not rail.rv4_withdrawal_row(_withdrawal(fields=with_value), 7, FIELD)


def test_rv5_needs_the_ack_and_the_graph_readback() -> None:
    ack = {"withdrawals": {"withdrawn": [{"id": S, "field": FIELD}], "not_applicable_observed": []}}
    assert rail.rv5_withdrawn(ack, S, FIELD, {"title": '"t"'})
    assert not rail.rv5_withdrawn(ack, S, FIELD, {FIELD: '"west"'})
    assert not rail.rv5_withdrawn({"withdrawals": {"withdrawn": []}}, S, FIELD, {})
    assert not rail.rv5_withdrawn(None, S, FIELD, {})


def test_rv5_holds_cegs_owner_contract_against_the_station_before() -> None:
    """CEG ruling (#566, CEG d5493ec9): value gone, provenance retained, version up, rest same."""
    ack = {"withdrawals": {"withdrawn": [{"id": S, "field": FIELD}], "not_applicable_observed": []}}
    prov = f"{FIELD}_provenance"
    before = {"title": "t", FIELD: "west", prov: "enriched", "sync_version": "3"}
    after = {"title": "t", prov: "enriched", "sync_version": "5"}
    assert rail.rv5_withdrawn(ack, S, FIELD, after, before=before)
    # The value survives.
    assert not rail.rv5_withdrawn(ack, S, FIELD, {**after, FIELD: "west"}, before=before)
    # The provenance record disappears or changes.
    no_prov = {k: v for k, v in after.items() if k != prov}
    assert not rail.rv5_withdrawn(ack, S, FIELD, no_prov, before=before)
    assert not rail.rv5_withdrawn(ack, S, FIELD, {**after, prov: "observed"}, before=before)
    # Another property changes or is lost.
    assert not rail.rv5_withdrawn(ack, S, FIELD, {**after, "title": "u"}, before=before)
    assert not rail.rv5_withdrawn(
        ack, S, FIELD, {prov: "enriched", "sync_version": "5"}, before=before
    )
    # The version does not strictly increase.
    assert not rail.rv5_withdrawn(ack, S, FIELD, {**after, "sync_version": "3"}, before=before)
    # Confidence: cleared when capture is on, untouched when off; never changed.
    conf = f"{FIELD}_confidence"
    with_conf = {**before, conf: "0.9"}
    assert rail.rv5_withdrawn(ack, S, FIELD, after, before=with_conf)
    assert rail.rv5_withdrawn(ack, S, FIELD, {**after, conf: "0.9"}, before=with_conf)
    assert not rail.rv5_withdrawn(ack, S, FIELD, {**after, conf: "0.1"}, before=with_conf)


def test_rv5_fails_when_the_withdrawal_version_does_not_strictly_advance() -> None:
    """An equal or lower sync_version than the asserted version fails RV-5."""
    ack = {"withdrawals": {"withdrawn": [{"id": S, "field": FIELD}], "not_applicable_observed": []}}
    prov = f"{FIELD}_provenance"
    before = {"title": "t", FIELD: "west", prov: "enriched", "sync_version": "3"}
    after = {"title": "t", prov: "enriched", "sync_version": "5"}
    assert rail.rv5_withdrawn(ack, S, FIELD, after, before=before)
    assert not rail.rv5_withdrawn(ack, S, FIELD, {**after, "sync_version": "3"}, before=before)
    assert not rail.rv5_withdrawn(ack, S, FIELD, {**after, "sync_version": "2"}, before=before)


def test_rv6_needs_no_withdrawal_and_the_value_unchanged() -> None:
    assert rail.rv6_kept(0, '"det:band"', '"det:band"')
    assert not rail.rv6_kept(1, '"det:band"', '"det:band"')
    assert not rail.rv6_kept(0, None, None)
    assert not rail.rv6_kept(0, '"det:band"', None)


def test_rv7_needs_the_not_newer_no_op_and_an_unchanged_graph() -> None:
    row = {"id": S, "outcome": "no_op", "reason": "withdrawal_not_newer"}
    answer = {"ok": True, "payload": {"rows": [row]}}
    assert rail.rv7_not_newer(answer, S, {"a": "1"}, {"a": "1"})
    assert not rail.rv7_not_newer(answer, S, {"a": "1"}, {})
    assert not rail.rv7_not_newer({"payload": {"rows": []}}, S, {}, {})


def test_the_case_and_its_ids_are_registered() -> None:
    assert rail.CASES["retraction_v1"] is rail.c_retraction_v1
    assert rail.CASE_IDS["retraction_v1"] == tuple(f"RV-{n}" for n in range(1, 8))


def _env(service: str) -> dict:
    return yaml.safe_load(COMPOSE.read_text())["services"][service]["environment"]


def test_retraction_is_on_only_inside_the_cases_window() -> None:
    off = "${GL_RETRACTION:-false}"
    assert _env("enrichment-engine")["L9_GRAPH_RETRACTION_ENABLED"] == off
    graph = _env("graph")
    assert graph["GRAPH_INFERENCE_RETRACTION_ENABLED"] == off
    assert graph["SYNC_ENRICHED_WITHDRAWAL_ENABLED"] == off
    # CEG refuses the withdrawal flag at start-up without these two (CEG #660).
    assert graph["SYNC_PROVENANCE_PRECEDENCE_ENABLED"] == "true"
    assert graph["SYNC_WRITER_SCOPED_LINE_DELETE_ENABLED"] == "true"


def test_the_code_default_stays_off() -> None:
    assert Settings.model_fields["l9_graph_retraction_enabled"].default is False


# ── SPEC B2: the rail cartridge's derived field has no provider evidence ─────

CARTRIDGE = ROOT / "tests" / "e2e" / "gate_loop" / "cartridges" / "synthneutral" / "spec.yaml"


def _cartridge() -> dict:
    return yaml.safe_load(CARTRIDGE.read_text(encoding="utf-8"))


def test_the_committed_cartridge_is_unchanged() -> None:
    """Outside the window EIE serves the committed cartridge, which CEG's TEST_ONLY.json mirrors."""
    (station,) = [n for n in _cartridge()["ontology"]["nodes"] if n["label"] == "Station"]
    props = {p["name"]: p for p in station["properties"]}
    assert "graphonly" not in props[FIELD]
    assert _cartridge()["inference_rules"] == []


def _overlay() -> dict:
    return yaml.safe_load(rail.n19_overlay(CARTRIDGE.read_text(encoding="utf-8")))


def test_the_window_overlay_makes_the_field_graph_only_and_adds_the_rule() -> None:
    spec = _overlay()
    (station,) = [n for n in spec["ontology"]["nodes"] if n["label"] == "Station"]
    props = {p["name"]: p for p in station["properties"]}
    assert props[FIELD].get("graphonly") is True
    assert f"{FIELD}_provenance" in props
    (rule,) = spec["inference_rules"]
    assert [o["field"] for o in rule["outputs"]] == [FIELD]
    assert [c["field"] for c in rule["conditions"]] == ["region"]
    # Nothing else moves: the overlay is the committed cartridge plus these two changes.
    committed = _cartridge()
    for name in ("ontology", "inference_rules"):
        spec.pop(name)
        committed.pop(name)
    assert spec == committed


async def _converge(monkeypatch: pytest.MonkeyPatch, schema: dict[str, str]) -> dict:
    from constellation_node_sdk.transport import create_transport_packet

    from app.core.config import get_settings
    from app.engines.convergence_controller import run_convergence_loop
    from app.models.schemas import EnrichRequest
    from app.services import graph_return_channel as grc
    from app.services.kb_resolver import KBResolver

    monkeypatch.setattr(get_settings(), "l9_enrichment_provider", "deterministic")
    monkeypatch.setattr(get_settings(), "l9_environment", "test")
    monkeypatch.setattr(grc, "_durable_store", lambda: None)
    grc.GraphReturnChannel.reset_instance()
    finding = {
        "entity_id": S,
        "field": "region",
        "value": "West",
        "confidence": 0.9,
        "rule": rail.N19_RULE,
    }
    await grc.GraphReturnChannel.get_instance().submit(
        create_transport_packet(
            action="graph-inference-result",
            payload={"inference_outputs": [finding]},
            tenant="synthneutral",
            source_node="gate",
            destination_node="enrichment-engine",
            reply_to="gate",
            idempotency_key=WIRE,
        )
    )
    spec = _overlay()
    request = EnrichRequest(
        entity={"id": S, "station_id": S, "title": "TEST_ONLY", "postal_code": "94105"},
        object_type="synthneutral",
        objective="N19 B2",
        schema=schema,
        kb_context="synthneutral",
        max_variations=2,
        consensus_threshold=0.8,
        graph_only_targets=True,
    )
    try:
        response = await run_convergence_loop(
            request=request,
            settings=get_settings(),
            kb_resolver=KBResolver(get_settings().kb_dir),
            idem_store=None,
            inference_rules=spec["inference_rules"],
            domain_hints=None,
            domain_spec=spec,
            tenant_id="synthneutral",
            entity_id=S,
            node_label="Station",
        )
    finally:
        grc.GraphReturnChannel.reset_instance()
    return response.model_dump()


@pytest.mark.asyncio
async def test_b2_the_consuming_converge_derives_the_field_only_from_the_seed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """S (R3): no provider evidence for the field or for the seeded region it is derived from."""
    result = await _converge(monkeypatch, {"title": "string", "postal_code": "string"})
    enriched = {n for e in result["inferences"] for n in e["enriched"]}
    inferred = {n for e in result["inferences"] for n in e["inferred"]}
    seeded = {n for e in result["inferences"] for n in e["graph_seeded"]}
    assert FIELD in inferred and "region" in seeded
    assert FIELD not in enriched and "region" not in enriched


@pytest.mark.asyncio
async def test_b2_naming_the_field_gives_it_provider_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T (RV-6): the provider answers the field, so its value is never derived purely."""
    result = await _converge(
        monkeypatch, {"title": "string", "postal_code": "string", FIELD: "string"}
    )
    enriched = {n for e in result["inferences"] for n in e["enriched"]}
    assert FIELD in enriched


# ── auditor (#566): the case's verdicts, driven end to end through fakes ──
#
# Two verdicts can PASS on evidence that does not show what the SPEC says they prove:
# * RV-5 (R6) must show that the withdrawal removed only the field: "every other property is
#   unchanged". The case passes only the station read after the withdrawal to rv5_withdrawn,
#   which checks the field and its companion are absent and nothing else, so a withdrawal that
#   also dropped an unrelated property still PASSes.
# * RV-6 (K) proves a value with provider evidence is kept *when its finding is retracted*. It
#   counts T's retractions that withdrew something, so when CEG never retracted T's finding at
#   all (no graph_retractions row) it counts 0 and PASSes on a retraction that never happened.


def _audit_rail(
    mp: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    s_after: dict | None = None,
    t_retracted: bool = True,
) -> dict[str, str]:
    """Fake every probe c_retraction_v1 uses; return {verdict id: verdict}."""
    cartridge = tmp_path / "spec.yaml"
    cartridge.write_bytes(b"committed")
    s_node = {
        "station_id": "S",
        "title": "TEST_ONLY",
        "postal_code": "SW1A 1AA",
        "max_load": "500.0",
        FIELD: "west",
        f"{FIELD}_provenance": "enriched",
    }
    kept = {k: v for k, v in s_node.items() if k != FIELD}
    t_node = {**s_node, FIELD: "det:band:t", f"{FIELD}_provenance": "enriched"}

    def ident(eid: str) -> str:
        return rail.n19_finding_identity(WIRE, eid, "region", rail.N19_RULE)

    seq = {"source": 3, "withdrawal": 4}

    def flow(eid: str, *, provider_answers_field: bool) -> dict:
        source = {
            "seq": seq["source"],
            "origin": "converge",
            "state": "acknowledged",
            "fields": {
                FIELD: "west",
                f"{FIELD}_provenance": "enriched",
                "line_provenance": "enriched",
            },
            "field_lineage": {FIELD: {"findings": [ident(eid)], "provider_evidence": False}},
        }
        return {
            "obligation": {"wire_key": WIRE},
            "targets_r2": [{**_target(), "finding_key": ident(eid)}],
            "intents_r3": [source],
            "node_r3": t_node if provider_answers_field else s_node,
            "retractions": [
                {
                    "retracts_key": ident(eid),
                    "field": "region",
                    "rule": rail.N19_RULE,
                    "state": "withdrawal_queued",
                    "withdrawals": "1",
                }
            ],
        }

    def intents(eid: str) -> list[dict]:
        withdrawal = {
            "seq": seq["withdrawal"],
            "origin": "retraction",
            "state": "acknowledged",
            "fields": {"withdrawn_fields": [FIELD], "line_provenance": "enriched"},
            "last_ack": {"withdrawals": {"withdrawn": [{"id": eid, "field": FIELD}]}},
        }
        return [flow(eid, provider_answers_field=False)["intents_r3"][0], withdrawal]

    def station(eid: str) -> dict:
        if eid.startswith("sn-rk-"):
            return dict(t_node)
        return dict(kept if s_after is None else s_after)

    def retractions(eid: str) -> list[dict]:
        if eid.startswith("sn-rk-") and not t_retracted:
            return []
        return [
            {
                "retracts_key": ident(eid),
                "field": "region",
                "rule": rail.N19_RULE,
                "state": "kept",
                "withdrawals": "0",
            }
        ]

    def drive(scenario: str, args: dict | None = None) -> dict:
        row = (args or {}).get("payload", {}).get("batch", [{}])[0]
        return {
            "ok": True,
            "payload": {
                "rows": [
                    {
                        "id": row.get("station_id"),
                        "outcome": "no_op",
                        "reason": "withdrawal_not_newer",
                    }
                ]
            },
        }

    mp.setattr(rail, "N19_EIE_CARTRIDGE", cartridge)
    mp.setattr(rail, "ceg_init_schema", lambda tenant: {"ok": True})
    mp.setattr(rail, "_n19_window", lambda enabled, committed=None: {"ready": True})
    mp.setattr(rail, "_n19_station_flow", flow)
    mp.setattr(rail, "_n19_wait", lambda read, done, budget: read())
    mp.setattr(rail, "n19_intents", intents)
    mp.setattr(rail, "n19_station", station)
    mp.setattr(rail, "n19_retractions", retractions)
    mp.setattr(rail, "drive", drive)
    mp.setattr(rail, "verdict", lambda ok, p, signed_claim: "PASS" if ok else "FAIL")
    return {r.id: r.verdict for r in rail.c_retraction_v1("ed25519")}


def test_audit_the_fake_rail_passes_every_verdict_on_consistent_evidence(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Control: the fakes are a faithful run, so every verdict holds."""
    assert set(_audit_rail(monkeypatch, tmp_path).values()) == {"PASS"}


def test_audit_rv5_fails_when_the_withdrawal_also_removed_another_property(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    lost = {"station_id": "S", "title": "TEST_ONLY", "postal_code": "SW1A 1AA"}  # max_load gone
    verdicts = _audit_rail(monkeypatch, tmp_path, s_after=lost)
    assert verdicts["RV-5"] != "PASS", (
        "RV-5 passed although the station lost max_load: R6 requires every other property unchanged"
    )


def test_audit_rv6_fails_when_the_kept_stations_finding_was_never_retracted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    verdicts = _audit_rail(monkeypatch, tmp_path, t_retracted=False)
    assert verdicts["RV-6"] != "PASS", (
        "RV-6 passed with no retraction of T's finding: K proves a value is kept when its "
        "finding is retracted, so the retraction must be observed"
    )


# ── auditor (#566 re-audit at 8d4ce825): RV-5's snapshot must allow the version to advance ──
#
# RV-5 now compares the post-withdrawal read with R3's readback (postal_code moved by R4).
# CEG's synthneutral Station declares `sync_version` (tests/fixtures/test_only_packs/synthneutral/
# spec.yaml at d5493ec9: the stale-write guard), and both R4's converge row and the withdrawal row
# are enriched rows at a strictly higher sync_version (RV-4 requires it), so on a faithful run the
# stored version moves between R3 and the read after. Exact equality then fails RV-5 on every
# real run. The comparison must exclude what the withdrawal row is required to change.


class _VersionedStation:
    """A monkeypatch whose station fakes carry the node's sync_version, as CEG stores it."""

    def __init__(self, mp: pytest.MonkeyPatch) -> None:
        self._mp = mp

    def setattr(self, target: object, name: str, value: object) -> None:
        if name == "_n19_station_flow":
            inner = value

            def flow(eid: str, *, provider_answers_field: bool) -> dict:
                out = inner(eid, provider_answers_field=provider_answers_field)
                out["node_r3"] = {**out["node_r3"], "sync_version": "3"}
                return out

            value = flow
        elif name == "n19_station":
            inner_station = value

            def station(eid: str) -> dict:
                return {**inner_station(eid), "sync_version": "5"}  # R4 at 4, withdrawal at 5

            value = station
        self._mp.setattr(target, name, value)


def test_audit_rv5_passes_when_only_the_version_advanced(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    verdicts = _audit_rail(_VersionedStation(monkeypatch), tmp_path)  # type: ignore[arg-type]
    assert verdicts["RV-5"] == "PASS", (
        "RV-5 failed a faithful withdrawal: the withdrawal row is required to carry a higher "
        "sync_version, so the stored version cannot equal R3's"
    )


# ── 2026-12-09 release rail run (EIE 8b992d1a, CEG d76456ab, Gate 1b599afb) ──
#
# The real station reader returned cypher-shell plain values with their double quotes
# ("enriched", "19"), while every fake above returns unquoted values. RV-5 compared those
# quoted values with unquoted literals and parsed the quoted version as an integer, so it failed
# a faithful withdrawal. The reader is pinned to the format cypher-shell actually prints.


def test_n19_station_reads_cypher_shell_plain_values_without_quotes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    printed = [
        ['"band_provenance"', '"enriched"'],
        ['"postal_code"', '"SW1A 1AA"'],
        ['"sync_version_enriched"', '"19"'],
        ['"note"', '"a', 'b"'],  # cypher() splits on ", " inside the value too
    ]
    monkeypatch.setattr(rail, "cypher", lambda db, query, timeout=120: printed)
    assert rail.n19_station(S) == {
        "band_provenance": "enriched",
        "postal_code": "SW1A 1AA",
        "sync_version_enriched": "19",
        "note": "a, b",
    }


def test_rv5_passes_the_recorded_release_run_withdrawal() -> None:
    """The 2026-12-09 evidence, read through the fixed reader: CEG withdrew band, kept the rest."""
    ack = {"withdrawals": {"withdrawn": [{"id": S, "field": FIELD}]}}
    before = {
        "_tenant": "synthneutral",
        FIELD: "west",
        f"{FIELD}_provenance": "enriched",
        "postal_code": rail.N19_NON_US_POSTAL_CODE,
        "postal_code_provenance": "enriched",
        "station_id": S,
        "sync_version_enriched": "17",
        "title": "TEST_ONLY",
        "title_provenance": "enriched",
    }
    after = {k: v for k, v in before.items() if k != FIELD} | {"sync_version_enriched": "19"}
    assert rail.rv5_withdrawn(ack, S, FIELD, after, before=before)

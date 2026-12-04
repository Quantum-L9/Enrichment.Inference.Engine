# Lane N19 — rail proof of joint retraction v1 (EIE + Gate + CEG), TEST_ONLY

CTO assignment after #541 (N17, merge `fbe46a6`). Branch `agent/eie/n19-retraction-rail` from
`origin/main` `fbe46a6`. Status: **SPEC for CTO approval; no code yet.**

Labels: **O** observed (EIE `fbe46a6`, CEG `baf8c42`), **I** inferred, **U** unknown.

## 1. Case `retraction_v1` (gate_loop, synthneutral, through Gate only)

CEG's hand-off (`lanes/M2-L3/EVIDENCE.md` at `baf8c42`): EIE accepts `op: retract`, EIE sends an
enriched row with a higher `sync_version` and `withdrawn_fields`, and CEG's ack reports each field.

| Step | Drive | Expectation (verdict id) |
|---|---|---|
| R1 | EIE converge of Station `S` without `postal_code` | The graph leg is acknowledged. |
| R2 | Converge adds `postal_code` 94105 | CEG's trigger sends one `graph-inference-result` with `region` West under wire key `Kw`. EIE retains it with `producer_key` = `Kw` and `finding_key` = `Kw`. **RV-1** |
| R3 | Consuming converge | It seeds `region`, and EIE's rail rule derives governed `band` from it. The sync carries `band` with `band_provenance: enriched` at version `v3`, and the intent's `field_lineage` is `{band: {findings: [Kw], provider_evidence: false}}`. **RV-2** |
| R4 | Converge changes `postal_code` to a non-US value (the premise is superseded) | CEG sends exactly one `op: retract` with `retracts_key` = `Kw` and `reason: premise_superseded`. EIE records a `graph_retractions` row `withdrawal_queued`. **RV-3** |
| R5 | Recovery dispatch | One row goes through Gate: `{station_id: S, line_provenance: enriched, sync_version: v4 > v3, withdrawn_fields: ["band"]}`, with no value and no null. **RV-4** |
| R6 | — | The ack lists `withdrawals.withdrawn` = `[{id: S, field: band}]`, and the intent is `acknowledged`. Neo4j readback: `S.band` and `S.band_provenance` are gone, and every other property is unchanged. **RV-5** |
| K | Second Station `T`, where the provider also returns `band` (provider evidence) | The same R2-R4 send no withdrawal. `T.band` is unchanged on readback. **RV-6** |
| N1 | Rig: the driver replays R5's row at the same `sync_version` (declared Rig, as P10/P17) | The ack reports `no_op` / `withdrawal_not_newer`, and the graph is byte-identical. **RV-7** |

## 2. Configuration (rail only, no production config)

- `compose.gate_loop.yml`, CEG:
  - `GRAPH_INFERENCE_RETRACTION_ENABLED` and `SYNC_ENRICHED_WITHDRAWAL_ENABLED`.
  - `SYNC_PROVENANCE_PRECEDENCE_ENABLED` and `SYNC_WRITER_SCOPED_LINE_DELETE_ENABLED` are already on.
- `compose.gate_loop.yml`, EIE: `L9_GRAPH_RETRACTION_ENABLED=true`.
- `tests/contracts/ceg_revision.py`: re-pin to `baf8c42693ecc224e5bf081b30d6e75270dfc627` and refresh
  the specimen bytes (L5-C/N8 procedure).

## 3. Blockers found while specifying (O)

- **B1. N17's finding key (blocking; EIE app code).**
  - CEG's `retracts_key` is the accepted emission's **wire key**, which is the
    `graph-inference-result` packet's header `idempotency_key`
    (`engine/feedback/graph_inference_trigger.py:885`, `:1124` at `baf8c42`).
  - EIE already stores that key as the target's `producer_key`; the rail's `eie_target_cites` matches
    on it.
  - N17 reads the finding key from an output member (`retraction_wire.FINDING_KEY_PATH`,
    `("finding_key",)`) that CEG never sends, so in production no retraction would match.
  - The fix records `finding_key` = the packet's producer key at intake and retires `FINDING_KEY_PATH`.
    It touches `app/services/graph_return_channel.py`, `app/engines/retraction_wire.py`, the N17 tests
    and the contract doc.
- **B2. Which value is withdrawable (design).**
  - G4: EIE never sends a CEG-seeded value as `enriched` on a governed field
    (`sync_field_set._choose`). The rail's `region` write-back (P30) works only because EIE's rail
    cartridge leaves `region` ungoverned, and W2 refuses a withdrawal of an ungoverned field.
  - So the proof needs an EIE rule in the rail cartridge (`inference_rules`, today `[]`). It would
    derive a governed field (`band`, governed in both the EIE cartridge and the CEG pack) from `region`.
  - Two consequences:
    - Changing the rail cartridge changes the digest CEG records in `TEST_ONLY.json` (r10, the CTO's
      digest).
    - The deterministic provider invents a value for every field it is asked for (U: whether pass
      planning asks it for `band` before the rule fires). If it does, `band` has provider evidence,
      R3 cannot hold, and only K is demonstrable.
  - I will settle that U with an in-process EIE converge (no Gate or CEG) before building the case.
- **B3. Who runs the rail.** The rail needs Gate and CEG images built from clean checkouts
  (README). I build the case and its pure verdict functions, with unit tests; per the README the
  CTO runs the rail at the integrated heads.

## 4. Write set

- `tests/e2e/gate_loop/rail.py`: `c_retraction_v1`, its requirement functions, and the `CASES` and
  verdict-id entries.
- `tests/e2e/gate_loop/driver/gate_loop_driver.py`: the N1 replay scenario (Rig).
- `tests/e2e/gate_loop/compose.gate_loop.yml`: the flags above.
- `tests/e2e/gate_loop/cartridges/synthneutral/spec.yaml`: the B2 rule (if approved).
- `tests/contracts/ceg_revision.py` and its specimen bytes.
- Unit tests for the requirement functions (`tests/unit/test_retraction_rail_requirements.py`).
- This doc.
- B1's fix, if the CTO puts it in this lane.

## 5. Questions

- **Q1 (B1):** fix the finding key in N19, or in a separate N17 follow-up lane?
- **Q2 (B2):** may the rail cartridge gain one EIE rule (`region` → `band`), with the CTO refreshing
  CEG's `TEST_ONLY.json` digest? Or is the proof scoped differently?
- **Q3 (B3):** confirm that I build the case and its unit tests, and the CTO runs the rail.

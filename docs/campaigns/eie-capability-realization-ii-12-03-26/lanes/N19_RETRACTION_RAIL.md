# Lane N19 — rail proof of joint retraction v1 (EIE + Gate + CEG), TEST_ONLY

CTO assignment after #541 (N17, merge `fbe46a6`). Branch `agent/eie/n19-retraction-rail` from
`origin/main` `fbe46a6`. Status: **SPEC approved (CTO ANSWER); built as in §6.**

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
- `tests/contracts/ceg_revision.py`: re-pin to `baf8c42` and refresh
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

## 6. As built

- **B1:** fixed in N17b (#545); the rail matches on `finding_key` = SHA-256 of CEG's wire key,
  entity, field and rule (`n19_finding_identity`, the same as `graph_return_channel.finding_identity`).
- **B2, option (a), applied as a window overlay** (within the CTO's Q2 grant: "pick a derived
  field the deterministic provider is never asked for, and say which"): `band`.
  - **The committed rail cartridge is unchanged.** Its sha256 stays `784c509bc07a` (CEG r10's recorded digest), so the mirror
    holds. Changing it broke the M-F11 witnesses in
    `tests/contracts/test_converge_sync_provenance_contract.py`, which build their domain from it and
    converge with schema `{band}`; graph-only would leave nothing to plan.
  - **Inside the case's window only** (declared Rig), `n19_overlay` rewrites the copy EIE loads
    (`$GL_STATE_DIR/eie_domains/synthneutral/spec.yaml`): `band` becomes `graphonly: true` (it
    already declares `band_provenance`, as the CEG pack does), and one rule is added,
    `n19-band-from-region-west` (`region` EQUALS West → `band` = `west`). The committed bytes are
    restored when the window closes.
  - **S.** The consuming converge runs with the toggle on and does not name `region`: the
    deterministic provider echoes every value the entity carries, so naming `region` would make the
    seeded value provider evidence. The rule derives `band` from the seed alone, and the graph-only
    capture sends it labelled `enriched`.
  - **T** names `band`, so the provider answers it and its value has provider evidence (RV-6).
  - **Proof.** Shown in-process, against the overlay, by
    `tests/unit/test_retraction_rail_requirements.py::test_b2_*`.
- **Window.** Joint retraction v1 is on only inside the case (`GL_RETRACTION=true` recreates
  `graph` and `enrichment-engine`, then restores them); the compose defaults are `false`.
- **CEG pin `d5493ec9`**, the same bytes as open PR #565 (W5-PIN2), not `baf8c42`:
  - Main had moved the pin to `f356d57` (#547, #662's frozen head, for the W5-S rail), which does
    not contain #660.
  - `d5493ec9` is CEG main after #662's squash-merge (`ac139b7`) and contains #660 (`baf8c42`).
  - This branch carries #565's pin files byte for byte, so the two merge cleanly in either order.
- **Audit (#566).** RV-5 compares S after the withdrawal with S after R3 (with R4's postal-code
  move applied), less the field and its companion, so any other lost property fails it (R6).
  RV-6 needs a recorded retraction of T's own finding before "kept" counts (K).
- **R6 / RV-5 amended to CEG's owner contract (CTO ruling on #566, CEG main `d5493ec9`).** The
  CTO rail run (20261207T004539Z-ed25519) found `band_provenance: "enriched"` kept after CEG acked
  `band` withdrawn. CEG ruled that this is the contract, not a defect:
  - M2-L3 `SPEC.md:22`: "The withdrawal advances the field's provenance/version record; nothing
    observed is cleared."
  - `engine/sync/generator.py:322-363` (`_withdrawal_clauses`) nulls only `n.<F>`, plus
    `<F>_confidence` when capture is on.
  - `<F>_provenance` is the ownership record precedence and the withdrawal classifier read; no
    CEG reader treats it as evidence of a value (`graph_inference_trigger.py:891`).
  So after a `withdrawals.withdrawn` ack RV-5 requires: `band` absent; `band_confidence` absent
  or untouched; `band_provenance` retained and still `enriched`; every `sync_version*` strictly
  higher; every other property unchanged.
- **Not run here.** The rail itself, which the CTO runs at the integrated heads.

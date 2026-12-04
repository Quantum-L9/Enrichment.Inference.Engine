# N20: D16 conflict-carrier emitter (joint conflict carrier v1, EIE half)

Lane N20, campaign `eie-capability-realization-ii`. Builder branch `agent/eie/n20-conflict-marker`, from `origin/main` `fbe46a6f` (includes N15a #538 and N17 #541). Source map: the N18 census.

## Contract (operator ruling D16 A, 2026-12-04; CEG agrees)

The node sync row changes for provenance-governed fields only. Those are the fields where `sync_field_set.full_mode` is true: the cartridge declares `F_provenance`, or an item `provenance` for a list field. For each such field F, EIE emits:

- **`F_state`** is `known`, `conflicting` or `unknown`. An absent key keeps today's meaning, `known`.
- **`F_conflict`** is `{"candidates": [{"value": <scalar>, "source": "observation" | "claim" | "inference", "confidence": <0..1>}, ...], "evidence_ref": "<optional>"}`.
  - It carries 2 to 8 candidates.
  - Each value is a scalar of at most 256 characters.
  - It is never emitted for a field CEG declares PII-class. When EIE cannot tell, the conflict block is omitted and only the state is sent.
- **Both** travel under the row's `line_provenance: enriched` and its `sync_version`, like the value.
- **F itself** carries EIE's best current value, or is omitted. G5 holds: F is never sent as null.
- **Flag** `L9_GRAPH_CONFLICT_MARKER_ENABLED`, default off. With it off, the output is byte-identical to today: no `_state` or `_conflict` key, anywhere.

## Where the state comes from (no new inference)

The response v2 `field_evidence` already states each field's state:
- `build_field_evidence` produces `unknown` with an `unknown_reason`.
- `_withheld` produces `conflicting` with `conflict.candidates`.
- `merge_observation_evidence` and `_conflicting` produce `conflicting` when the run and the consumer's observation disagree.

`check_response_v2` guarantees that a `conflicting` or `unknown` entry is never admitted. So F is never in `fields` for such a field, and `sync_field_set._choose` already returns no value for it. "F omitted" is therefore today's behaviour, and the change only adds the markers.

`handlers.observed_values` currently flattens the evidence into a bare `conflicting` name set and drops `unknown` entirely. It stays unchanged. A new reader, `handlers.field_states(result)`, reads the same `field_evidence` only when the flag is on.

## Design

1. **Settings.** `l9_graph_conflict_marker_enabled: bool = False`, env `L9_GRAPH_CONFLICT_MARKER_ENABLED`. Also entries in `app/core/config.py` and `docs/contracts/config/env-contract.yaml`. Every new path checks it, so with the flag off no new function is reached.
2. **`sync_field_set.select(..., states=None)`.** `Selection` gains `states: dict[str, FieldState]`, where `FieldState` is `(state, conflict | None)`.
   - A state is recorded only for a full-mode field (not the id, `sync_version` or `line_provenance`) whose selection chose no value and whose evidence is `conflicting` or `unknown`.
   - A field whose value was chosen is `known` and gets no marker.
   - A legacy field never gets a marker.
3. **`sync_field_set.label(..., states=None)`.** It attaches `F_state` and, when allowed, `F_conflict` beside `F_provenance` and `F_confidence`. A row carrying a marker carries `line_provenance: enriched`, as a row with a value does. `sync_version` is attached by the projection as today.
4. **Conflict block (`sync_field_set.conflict_block`).** The block is built from `field_evidence.conflict.candidates`.
   - Source mapping, from each candidate's `sources[].source_type`:
     - `request_entity` and `request_observation` map to `observation`;
     - `provider` maps to `claim`;
     - `graph`, or a candidate whose evidence has a `derivation`, maps to `inference`.
   - Confidence is `normalize_confidence`, in 0..1.
   - It fails closed to state only (no `F_conflict`), with one log line naming the reason, when:
     - there are fewer than 2 or more than 8 candidates;
     - a value is not a scalar (str, int, float or bool);
     - a string value is longer than 256 characters;
     - a candidate has no mappable source or no valid confidence (see Q1);
     - the field is PII-class or its class is unknown (see Q2).
   - `evidence_ref` is omitted; EIE has no stable public evidence reference to give.
5. **Echo guard.** `apply_echo_guard` and `record_companion_state` (`COMPANION_STATE`) treat `F_state` and `F_conflict` as companions. Settled and unchanged markers are suppressed. A changed marker, or a marker that appears or disappears, is sent. With the flag off the recorded state is unchanged.
6. **`packet_router.project_graph_sync_row`.** This is a companion branch like `_keep_confidence_companions`.
   - `F_state` and `F_conflict` are kept only when F is a full-mode field of the row schema and the row is enriched. They are re-validated: a bad state is dropped, and a bad block falls back to state only.
   - Otherwise they are dropped and listed in `dropped`.
   - They never reach the wire as undeclared keys.
7. **`_EXTENSION_RESERVED_SUFFIXES`** gains `_state` and `_conflict`, so `extension_key_defect` refuses an extension key that would spoof a marker (for example `region_state`).
8. **L5-GUARD.** `_withhold_shared` withholds `F_state` and `F_conflict` with each shared field F.
9. **`carries_row_values` and `enriched_row`.** A marker is not a value, but a marker-only row is still row content (Q3).
   - `carries_row_values` counts a governed field's `F_state`, so a row carrying only a conflict marker is sent rather than skipped as identity-only.
   - `enriched_row` treats a row with a marker as enriched.
10. **Declared-name collision.** Where the row schema itself declares a property named `F_state` or `F_conflict` for a full-mode F, EIE emits no marker for F and logs it. A declared value is never overwritten.

## Frozen tests (N20)

Unit tests live in `tests/unit/test_n20_conflict_marker.py`; contract tests in `tests/contracts/tier2/test_n20_conflict_marker_contract.py`.

| Id | Case | Expected |
|---|---|---|
| T1 | flag off, conflicting and unknown evidence on full-mode fields | the row is byte-identical to the flag-off baseline; no key ends in `_state` or `_conflict` |
| T2 | flag on, conflicting full-mode scalar with 2 valid candidates | F omitted; `F_state: conflicting`; `F_conflict.candidates` with mapped sources and confidences; `line_provenance: enriched` |
| T3 | flag on, unknown full-mode field | `F_state: unknown`; no `F_conflict`; F omitted |
| T4 | flag on, known full-mode field with a value | value sent as today; no marker |
| T5 | **non-governed** (legacy) field conflicting or unknown | no marker |
| T6 | **more than 8** candidates (and fewer than 2) | `F_state: conflicting`, no `F_conflict` |
| T7 | **oversized** value (more than 256 characters) or a non-scalar value | state only |
| T8 | PII-class, or the class is unknown (Q2) | state only |
| T9 | **echo guard**: unchanged settled markers suppressed; a changed marker sent; a marker cleared when the field becomes known | as stated |
| T10 | **extension key spoofing `_state`** (`region_state` marked enriched) | refused by `extension_key_defect`; never on the wire |
| T11 | **shared field withheld** (L5-GUARD, contract unproven) | F and its `F_state` and `F_conflict` withheld |
| T12 | projection: markers for an undeclared or legacy F, or a malformed marker | dropped or state only; never sent raw |
| T13 | marker-only row | `carries_row_values` true; `enriched_row` true |
| T14 | the row schema declares `F_state` itself | no marker for F |

The 15 existing tests the N18 census named are extended only; none is weakened.

## CTO-QUESTION (open decisions)

- **Q1: candidate confidence.** An `observation` candidate has `confidence: null` in field_evidence, because the consumer's observation carries no score. The contract lists `confidence` 0..1 per candidate. Which do you want?
  - (a) Omit `confidence` on that candidate. This is EIE's proposal: honest, and it does not invent a score.
  - (b) Drop the whole conflict block to state only, so every candidate carries one.
- **Q2: PII-class.** EIE's cartridges carry no PII classification. `domain_spec_schema._reject_ceg` does not reject `compliance`, but EIE never reads it. Under the contract's own rule ("cannot tell → state only"), the conflict block is then never emitted until EIE can tell. Which do you want?
  - (a) Ship state only for now: T8 covers it, and conflict blocks stay off in practice.
  - (b) Let the EIE cartridge declare `compliance.pii.fields`, mirroring CEG's `ComplianceSpec.pii.fields`. When the cartridge declares it, unlisted fields are non-PII. This is a cartridge-contract addition. EIE's proposal is (b), at the same time as CEG's packs.
- **Q3: marker-only rows.** Should a row whose only change is a marker (F omitted, `F_state: conflicting`) be sent? EIE proposes yes, as design 9 above; otherwise a conflict that arises without any value change never reaches CEG.
- **Q4: `known`.** EIE proposes never to send `F_state: known` explicitly; an absent key means known. A field that goes from conflicting back to a value sends the value, and the echo guard sees the marker disappear. Please confirm CEG treats an absent `F_state` on a row that carries F as clearing a stored conflict.

## As built (pending the CTO answers)

- **Endpoints.** Markers are emitted only on an endpoint whose row schema declares `line_provenance`, because the contract puts them under `line_provenance: enriched`. On any other endpoint no marker is built.
- **Q1.** A candidate without a valid confidence (an observation's) currently makes the block fall back to state only (`candidate_confidence`). Option (a) changes one branch in `sync_field_set.conflict_block`.
- **Q2.** `handlers._pii_fields` reads the cartridge's own `compliance.pii.fields` when present. A field not listed there may carry candidates; without the declaration EIE cannot tell, so the row carries state only. No cartridge declares it today, so in practice the rail and production send state only until Q2 (b) lands in the cartridges.
- **Flag-off byte identity** holds at every new point, each gated on `L9_GRAPH_CONFLICT_MARKER_ENABLED`:
  - `handlers.field_states` returns nothing;
  - the projection's marker branch (`_marker_base`);
  - the L5-GUARD withhold of marker names;
  - the `_state` / `_conflict` extension-suffix refusal (`_EXTENSION_MARKER_SUFFIXES`).

  With the flag off, an undeclared key ending in `_state` is dropped as before, and an extension key so named is judged as before.
- **Echo guard.** `MARKER_STATE` (`eie:marker_state`) records the markers sent for each marker field. `pg_store.settled_graph_fields` settles it as that field's entry. A later intent carrying the field's value replaces it.
- **Tests.**
  - `tests/unit/test_n20_conflict_marker.py`: 30 tests covering T1-T14, plus the wiring through `handlers.converge_graph_fields` on the TEST_ONLY synthneutral cartridge.
  - `tests/contracts/tier2/test_n20_conflict_marker_contract.py`: 11 tests covering the flag declaration, the wire names and bounds, and the wire validator.
  - The existing tests that cover these modules (644 in the run) pass unedited.

## CTO ANSWER (2026-12-04) and residuals

The CTO ratified the conservative side of the build:
- **Q1.** A candidate without a confidence means state only, with no `F_conflict`. A confidence is never invented.
- **Q2.** Fail closed: candidates ship only for a field the cartridge declares non-PII. Unknown PII status means state only.
- **Endpoints.** Markers only on endpoints that declare `line_provenance`; accepted.
- **CEG readiness.** No CEG engine accepts `F_state` or `F_conflict` until CEG M2-L5B merges, so the flag stays off on every rail that reaches CEG.

**Residuals (Q3 and Q4, the builder's choice under the CTO's rule).** The rule is to keep flag-off byte identity and never send a value or candidate without established evidence.
- **Q3: a marker-only row is sent.** The row carries no value and no candidate beyond what the evidence states, so nothing unestablished is sent. Suppressing it would hide a conflict that arises without a value change. With the flag off no marker exists, so byte identity holds. Unchanged markers are not resent (echo guard).
- **Q4: `F_state: known` is never sent.** An absent key means known, and that is the contract's own default. A field that becomes known sends its value instead, and the echo guard sees the marker disappear. Sending `known` would add a key with no evidence behind it beyond the value itself. Confirming that an absent `F_state` beside F clears a stored conflict is CEG's side (M2-L5B).

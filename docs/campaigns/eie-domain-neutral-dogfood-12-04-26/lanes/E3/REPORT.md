# E3 report: observation-to-inference capability of the existing converge path

Lane E3, campaign `eie-domain-neutral-dogfood`. This lane only measures. OD-4 is
deferred, so **no engine repair is built here and no `app/` file changes**. Every
repair named below is **PROPOSED, NOT BUILT (pending OD-4)**.

- **Measured at:** EIE `main` @ `3c58141e47238b73ea7389bfbdde0d45d0d31c39`. File and line
  references are to that revision.
- **Evidence:** [`tests/unit/test_l9_dogfood_e3_measure.py`](../../../../../tests/unit/test_l9_dogfood_e3_measure.py),
  11 tests.
  - Each test asserts current behaviour. A test that documents a gap passes
    *because* the gap exists. Nothing is skipped or xfailed, and A8 is not faked.
  - The tests run the real `handle_converge` → `run_convergence_loop` →
    `_as_response_v2` path in-process. Only the provider seam
    (`enrichment_orchestrator.enrich_entity`), persistence, Gate and the event
    sinks are stubbed.
  - No network is used and nothing is spent.
- **Cartridges:** `freight-carriers` (fixture) and `l9-org-eie`.
  - E1 (#551) is not merged yet, so the test materializes a verbatim copy of
    #551's `spec.yaml` (head `7f3d5f3`, sha256 `9eae6d9f…b024`) in `tmp_path`.
  - Once the fixture lands, a guard test requires the two to be byte-identical.
  - `plasticos` is exercised by the existing suites only; E3 adds nothing to it.
- **C2:** every `source_ref`, repository name and revision is synthetic. No
  conclusion about a real repository appears.
- **C4:** observation processing (Q1, Q4, Q5) and inference (Q2, Q3) are
  answered separately.

## Verdicts

| # | Question | Verdict | Acceptance |
|---|---|---|---|
| Q1 | Do observations become typed evidence with the exact `source_ref`? | **YES** | A3/A5 carrier side met |
| Q2 | Can a cartridge rule read an observation-backed field as a premise and fire? | **NO** | blocks A8 |
| Q3 | Does a derived value record rule id, version **and** premise `source_ref`s? | **PARTIAL**: rule id and version yes, premise `source_ref`s no | **A8 NOT MET** |
| Q4 | Are a stale declaration and a simultaneous contradiction kept distinct? | **NO** for stale; simultaneous is correct | **A6 NOT MET**, A6b MET |
| Q5 | Does abstention produce `unknown`, never `absent`? | **YES** for requested targets | A7 MET (boundary noted) |

Also measured, outside the five questions: an observation-only request still
plans a provider pass (see the A4 finding).

---

### Q1: observation processing (YES)

`observation_evidence` (`app/engines/convergence/observation_evidence.py:72-101`)
turns each observed field into one evidence entry:

- state `observed`, `admitted: false`, `derivation: null`;
- confidence is the consumer's own statement, or `null`;
- one source per observation, with `source_type: request_observation`, the
  `source_ref` unchanged, `method` set to the `source_kind` (the authority class
  survives) and `independent: null`;
- `observed_at` is copied through (`:50-51`).

Disagreeing values become `conflicting`, with every candidate and its sources and
`resolution: null` (`:91-98`). The handler merges this evidence after the loop
(`app/engines/convergence_controller.py:1517-1523`). It never admits an
observation into `fields`.

Tests: `test_q1_observations_become_typed_evidence_with_exact_source_ref`,
`test_q1_disagreeing_observations_stay_conflicting_unresolved`.

### Q2: inference over observations (NO)

**Missing capability.** Observations never reach the facts inference reads.

- `resolve_converge_request_v2` keeps them beside the body, by design
  (`app/engines/converge_request_v2.py:23-25`, `:148-156`).
- The loop seeds `known_fields` from the body entity only
  (`app/engines/convergence_controller.py:370`).
- Inference is fed from `known_fields` (`convergence_controller.py:651`).
- A rule condition reads `entity.get(cond.field)` (`app/engines/inference/rule_engine.py:176`).
- Observations are folded in only after the loop, when the response evidence is
  built (`convergence_controller.py:1517-1523`).

In the test, `power_units = 820` arrives as an observation with
`fleet-class-enterprise` (`power_units >= 500`) loaded, and the rule does not
fire: `fleet_class` comes back `unknown` and no provenance is recorded. The
control test puts the same value in the body, and the rule fires.

Beyond that, even if the value reached `known_fields`, a rule condition still
could not require its premise to be a *qualified* observation. A condition names
a field and a literal only (`app/engines/inference/rule_loader.py:86-91`), never
a `source_kind`. E1 recorded this in `tests/fixtures/cartridges/l9-org-eie/MAPPING.md`
under "Open for E3", gaps 1-3, on #551.

**Smallest generic repair (PROPOSED, NOT BUILT, pending OD-4).**

- Behind a default-off flag, let a cartridge rule declare an optional premise
  qualifier, for example `conditions[].source_kind: [<authority classes>]`.
- Before inference, seed a *separate* premise view built from observations whose
  `source_kind` is in that list. `known_fields` and admission stay untouched.
- With the flag off, behaviour is identical to today.
- The change is generic. It names no cartridge, field or authority class.

Tests: `test_q2_an_observation_is_not_a_rule_premise`,
`test_q2_control_the_same_value_in_the_body_does_fire`.

### Q3: lineage of a derived value (PARTIAL; A8 NOT MET)

**What exists.** A fired rule records `rule_id`, `rule_version`, the input values
and input confidences, and a confidence bounded by its weakest input and by the
rule (`app/engines/inference_bridge_adapter.py:506-522`). A5 holds on this path,
and the test asserts it.

In response v2 the derived entry is `state: inferred` with
`derivation = {method: <rule_id>, rule_or_model_version, inputs, kb_fragment_ids}`
(`app/engines/convergence/field_evidence.py:111-122`).

**Missing capability.**

- `derivation.inputs` holds premise **field names only**
  (`sorted(provenance["inputs"])`, `field_evidence.py:119`), and the derived
  entry has `sources: []` (`:115`).
- The provenance record holds input values, not where each came from
  (`inference_bridge_adapter.py:512-513`).

In the test, the premise `power_units` is both a body value and an observation
cited as `REF_A`. `REF_A` is kept on the premise's own evidence entry but
appears nowhere in the derived entry. A consumer can therefore not trace the
derived `fleet_class` back to `REF_A` except by guessing through the field name.

**Smallest generic repair (PROPOSED, NOT BUILT, pending OD-4).**

- When the provenance record is built, carry each premise's `source_ref`s from
  the premise evidence, keyed by input field. This is additive, for example
  `derivation.input_sources: {field: [source_ref, …]}` in response v2.
- `inputs` stays as it is for compatibility. This depends on the Q2 repair for
  observation premises, because a body premise has only `entity.<field>`.

Test: `test_q3_derivation_names_rule_and_version_but_no_premise_source_ref`.

### Q4: stale vs simultaneous contradiction (A6 NOT MET; A6b MET)

**What exists.** A simultaneous contradiction (two sources, same time, different
values) becomes `conflicting`, with both candidates and `resolution: null`, and is
never reported as staleness. A6b is met.

**Missing capability.**

- Observations are grouped by value and unit only
  (`observation_evidence._value_key`, `observation_evidence.py:34-39`, used at `:84`).
- `observed_at` is copied onto each source (`:50-51`) but never qualifies anything.

So an older declaration superseded by a later one, which is temporally stale, gets
exactly the same `conflicting` entry as a simultaneous contradiction. The test
shows the two entries are equal once `observed_at` is removed, and nothing anywhere
names the stale case `stale`. The request also has no notion of the *effective
revision* a value describes, which is what distinguishes stale from contradiction
under C3. Wall-clock `observed_at` alone is not enough.

**Smallest generic repair (PROPOSED, NOT BUILT, pending OD-4).**

- Add an optional observation member naming the revision or time a value is
  effective for.
- Default-off, add a qualification step in `observation_evidence`. When
  disagreeing candidates carry *different* effective coordinates, it marks the
  earlier candidate `superseded`/`stale`, keeps all candidates and sets
  `resolution: null`.
- When the coordinates are *equal or missing*, it keeps today's `conflicting`.
- This is a request v2.x contract change, so it also needs the contract owner's
  admission.

Test: `test_q4_stale_and_simultaneous_are_not_kept_distinct`.

### Q5: abstention (YES for requested targets; A7 MET)

A requested target with no evidence gets `state: unknown`, `admitted: false`,
no value, and a stated `unknown_reason` (`field_evidence.py:197-201`, state set at `:198`; reasons from
`convergence_controller.py:1392-1400`). It never enters `fields`. The test sends
`l9-org-eie` with `runtime_witness` (no runtime source offline) and
`dependency_status` (E1 declares no status rule): both come back `unknown`, and
the word `absent` appears nowhere in the evidence.

**Boundary.** A field that is neither targeted nor observed gets no evidence
entry at all. That is the contract (`observation_evidence.py:78-79`: "absence here
says nothing"), not an `absent` verdict, so A7 holds for what a request asks
about. A harness that needs a verdict for every class must therefore target every
class.

Note: this `unknown` is the evidence *state*. The `l9-org-eie` enum value
`dependency_status: unknown` is never assigned, because no rule derives it (E1).

Tests: `test_q5_an_unevidenced_target_is_unknown_never_absent`,
`test_q5_a_field_neither_requested_nor_observed_has_no_entry`.

---

## Additional finding for A4: an observation-only request still plans a provider pass

The request has no member that says "observations only, no provider". With
`max_passes: 1`, the loop reaches the provider seam once
(`test_q1_…` asserts `seam.calls == 1`). In this run the planner logged a
`sonar-pro` pass estimated at about $0.083.

E3 stays at $0 only because the seam is stubbed. `L9_ENRICHMENT_PROVIDER=deterministic`
is not a substitute, because it invents values (`app/core/config.py:31-35`).
E4/E5 must keep the stub, or a measured run is not $0. A generic "no provider
pass" request member is a possible repair, PROPOSED, NOT BUILT, and outside OD-4's
current wording, so the CTO decides whether to route it.

## Summary for the OD-4 answer

| Gap | Blocks | Smallest generic repair (PROPOSED, NOT BUILT) | Touches |
|---|---|---|---|
| Observations are not rule premises; conditions cannot require a `source_kind` | Q2, A8 | default-off premise view built from qualified observations, and an optional `source_kind` qualifier on a condition | `convergence_controller.py` (seeding before `:651`), `rule_loader.py:86-91`, `rule_engine.py:173-185` |
| Derived values do not carry premise `source_ref`s | Q3, A8 | additive `derivation.input_sources` from the premise evidence | `inference_bridge_adapter.py:506-522`, `field_evidence.py:111-122` |
| Stale and simultaneous contradiction collapse to one `conflicting` | Q4, A6 | optional effective-revision member, and a default-off qualifier that marks the superseded candidate | `converge_request_v2.py:290-334`, `observation_evidence.py:34-39,84` |

Each repair is generic (no cartridge, field or repository named), default-off,
and needs OD-4 before anything is built. Q1 and Q5 need no repair.

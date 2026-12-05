# E5-REPAIR report: observation premises behind `L9_OBSERVATION_PREMISES_ENABLED`

Lane E5-REPAIR, campaign `eie-domain-neutral-dogfood`, under OD-4 (approved). The
five smallest generic repairs named in [E3/REPORT.md](../E3/REPORT.md) and the E4
report (#557) are built here behind one settings flag, **off by default**. Every
change is in the engine layer: no route, no auth, no Gate dispatch, no graph
write. The #548 relationship-withdrawal files and the #549 conflict-carrier files
are not touched.

- **Flag:** `Settings.l9_observation_premises_enabled`, env
  `L9_OBSERVATION_PREMISES_ENABLED`
  ([`app/core/config.py`](../../../../../app/core/config.py),
  [`docs/contracts/config/env-contract.yaml`](../../../../contracts/config/env-contract.yaml)).
- **Flag off:** behaviour is byte-identical. The affected and neighbouring suites
  pass unchanged: `tests/unit`, `tests/contracts`, `tests/compliance`,
  `tests/test_convergence_controller.py` and `tests/test_field_evidence_response_v2.py`
  gave **5157 passed, 3 skipped**. The skips were there before this change.
  The flag-off E3 baseline (`tests/unit/test_l9_dogfood_e3_measure.py`) is kept and
  still passes. The full suite is CI's to run.
- **Flag on, request without observations:** identical to flag off. This is
  asserted on the answer's state, fields, evidence and proposals, and on the
  provider call count.
- **Cost:** $0, no network. Only the provider seam, persistence, Gate and event
  sinks are stubbed in the tests.
- **C2:** no Q-E1 or Q-E2 answer is stated or test-encoded. The code names no
  cartridge, field, source kind, repository or domain (C2, C6).

## Repairs

| # | Repair | Where | Flag-on behaviour |
|---|---|---|---|
| 1 | Observations reach inference | [`observation_premises.py`](../../../../../app/engines/convergence/observation_premises.py) (`qualify`); `convergence_controller._inference_pass` | Qualified observations become **premises** before inference runs. They are read only where no fact (body, provider, graph return) names the field, they never enter state, and they are never admitted. |
| 2 | A8 lineage | `convergence_controller._record_input_sources`; `field_evidence._produced` | Every derivation records `input_sources`: each input mapped to its origin. A premise maps to its observations' `source_ref`s; other inputs map to `entity.<field>`, `pass:<n>/<source>` or `rule:<id>`. Response v2 shows it as `derivation.input_sources`, beside the rule id (`method`) and version. |
| 3 | A6 stale vs A6b contradiction | `observation_premises._current_group`; `observation_evidence.qualified_observation_evidence` | When every observation of one value is strictly later (`observed_at`) than every observation of every other value, the later value is current. The others are listed under `superseded` (`basis: observed_at`), and the field stays `observed`. Equal times, a missing time or interleaved times stay `conflicting`, with `resolution: null` and no premise. |
| 4 | `source_kind` → field admissibility | `domain_spec_schema._properties` (`evidence_classes`); `observation_premises.evidence_classes` | A property may declare `evidence_classes: [..]`. An observation of another class is never a premise and never that field's evidence. It is stated under `inadmissible_sources`, and a field left with nothing becomes `unknown` (`no_admissible_evidence`). A property without the list admits every class, so existing cartridges are unchanged. |
| 5 | No provider pass for observation-bearing requests | `convergence_controller.run_convergence_loop` | A request carrying observations runs **one inference pass** over its facts, its graph returns and its premises, and calls no provider (`convergence_reason: observation_premises_only`). This removes the ~$0.083 pass E3 measured. |

Existing semantics kept: source authority (observed values are never admitted;
body, provider and graph facts outrank premises), passive graph return (targets
are claimed before the premise pass, as before planning), and the A5 bound. A
premise with no stated confidence is `null`, never 1.0, in the lineage and in the
arithmetic (CTO ruling on A5). A derivation resting on one, directly or through a
cascade, reports `confidence: null` with `confidence_basis: unstated_premise`, and
counts as 0.0 inside the loop. When every premise states a confidence, the
derivation keeps min(rule, inputs) with `confidence_basis: stated_premises`. A
derived confidence never exceeds the rule's own or any stated premise's.

### Decisions recorded for review

- **Repair 5 scope.** "Observation-only" is implemented as *any* v2 request that
  carries observations while the flag is on. Such a request asks no provider,
  even for a target nobody observed. The flag is the opt-in. A narrower rule
  (skip providers only when every target is observed or derivable) is possible,
  but it would let one unobserved target spend again.
- **Supersession basis.** Supersession is decided by `observed_at` alone: the
  only temporal member request v2.1 already carries (C5: no new member). Revision
  evidence inside `source_ref` is not parsed. Its format is a lane convention, not
  an engine contract.
- **Units (from review).** A qualified value is a premise only when its
  stated `unit` equals the unit the property declares; no unit on both sides
  counts as equal. Nothing is converted. A value on another scale, or one that
  states no unit for a property that declares one, stays evidence only, so a
  rule never compares it on the wrong scale.
- **Deadline path.** `deadline_response_v2` (a run stopped by the outer deadline)
  still states observations unqualified. It produces no derivation, so it has no
  lineage to carry.
- **Response v2 contract.** Amended as `docs/contracts/converge/response.v2.md`
  section 11 (Revision 2, additive and flag-gated), per CTO answer E5. It covers
  `derivation.input_sources`, `superseded`, `inadmissible_sources` and
  `convergence_reason: observation_premises_only`. `evidence_classes` and the unit
  gate are documented in `docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md`.

## E3 measurements, flag on

Tests: [`tests/unit/test_l9_dogfood_e5_flag_on.py`](../../../../../tests/unit/test_l9_dogfood_e5_flag_on.py)
and [`tests/unit/test_observation_premises.py`](../../../../../tests/unit/test_observation_premises.py)
(33 tests).

| # | Flag off (E3) | Flag on (E5) |
|---|---|---|
| Q1 | YES | YES, unchanged (identical evidence on the frozen run) |
| Q2 observation as premise | NO | **YES**: `power_units = 820` as an observation fires `fleet-class-enterprise`. The premise stays `observed` and unadmitted. |
| Q3 lineage (A8) | PARTIAL, A8 NOT MET | **MET**: `derivation = {method: fleet-class-enterprise, rule_or_model_version: freight-carriers-inference-0.1.0, inputs: [power_units], input_sources: {power_units: [REF_A, REF_B]}}`. A body input is told apart as `entity.<field>`. |
| Q4 stale vs contradiction | A6 NOT MET, A6b MET | **A6 MET, A6b MET**: the later value is `observed` with the earlier under `superseded`, and is a premise. A simultaneous contradiction stays `conflicting` with no premise. |
| Q5 abstention (A7) | MET | MET, unchanged |
| A4 provider pass | 1 per observation-bearing request (~$0.083 planned) | **0** |
| Admissibility | none | an inadmissible class is stated, never a premise; an admissible class is a premise |

## E4 frozen run, flag on: incremental-intelligence ledger (C1, C4)

The input is the six E2 frozen observations (#556 head `08780cf`), as
sha256-pinned verbatim copies with a guard that requires byte identity once the
files are on the branch. The cartridge is `l9-org-eie` from `main`, unchanged
(`inference_rules: []`, no `evidence_classes`). An empty cell means EIE added
nothing there.

| Subject · field | Acquisition (E2 supplied) | Qualification (EIE typed or qualified) | Inference (EIE derived beyond its inputs) |
|---|---|---|---|
| `eie→gate` · `declared_ref` | 2 observations, one value, `l9.declared.contract` | one `observed` entry with both refs; unadmitted; confidence null; a premise | |
| `eie→gate` · `implemented_ref` | 2 observations, one value, `l9.configured.ci` | one `observed` entry with both refs; unadmitted; confidence null; a premise | |
| `eie→gate` · `ci_witness_revision` | none | `unknown` | |
| `eie→gate` · `runtime_witness` | none | `unknown` | |
| `eie→gate` · `dependency_status` | none | `unknown` | |
| `gate→eie` · `declared_ref` | 1 observation, `l9.declared.contract` | one `observed` entry, 1 ref; a premise | |
| `gate→eie` · `implemented_ref` | 1 observation, `l9.configured.ci` | one `observed` entry, 1 ref; a premise | |
| `gate→eie` · `ci_witness_revision` | none | `unknown` | |
| `gate→eie` · `runtime_witness` | none | `unknown` | |
| `gate→eie` · `dependency_status` | none | `unknown` | |

What changed with the flag on: the four observed fields are now **premises**
available to inference, and no provider pass runs (0 calls, against 1 per subject
with the flag off). The response evidence is byte-identical to flag off on this
data, which the test asserts. No value disagrees within a field, so
supersession is not exercised. No `evidence_classes` are declared, so no
observation is refused.

**Inference column: still empty.** The `l9-org-eie` cartridge declares no rule,
by E1 design, so there is nothing to fire. The premises are now reachable, but
the rule that would derive `dependency_status` from them is still not
expressible. That is the one gap this repair set does not close:

- **Field-to-field comparison (E3 gap 2, still open).** A rule condition compares
  one field with a literal (`app/engines/inference/rule_loader.py:86-91`), so no
  rule can say "`declared_ref` agrees with `provider_revision`" without a literal
  revision (C2). The smallest generic repair is **PROPOSED, NOT BUILT**: an
  optional `value_from: <field>` on a condition, compared under the same operator
  semantics. It was not in the five repairs named for this lane, and building it
  would widen scope, so it goes to the CTO.
- **A cartridge rule set.** Even with that repair, `l9-org-eie` would need
  status rules and per-field `evidence_classes` declared through the E1 lane and
  the C6 mapping. That is not done here: no cartridge is tuned to make a rule fire.

## Files

- `app/core/config.py`, `docs/contracts/config/env-contract.yaml`: the flag.
- `app/engines/convergence/observation_premises.py` (new): qualification.
- `app/engines/convergence_controller.py`: premise setup, the extracted
  `_inference_pass` (the flag-off body is the former inline block), lineage, the
  premise-only pass, and qualified evidence assembly.
- `app/engines/convergence/observation_evidence.py`:
  `qualified_observation_evidence` and `inadmissible_sources`, both new. The
  existing function is unchanged.
- `app/engines/convergence/field_evidence.py`: `derivation.input_sources` when
  recorded, and `superseded` kept through an agreeing merge.
- `app/engines/domain_spec_schema.py`: `evidence_classes` validation.
- `tests/unit/test_observation_premises.py`, `tests/unit/test_l9_dogfood_e5_flag_on.py`.

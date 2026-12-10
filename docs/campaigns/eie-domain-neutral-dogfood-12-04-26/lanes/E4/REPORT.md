# E4 report: the frozen E2 observations through the existing converge path

Lane E4, campaign `eie-domain-neutral-dogfood`. This lane only measures: no `app/`
change, no repair, and the cartridge is not tuned. Every answer below is what the
existing path did, asserted by
[`tests/unit/test_l9_dogfood_e4_frozen.py`](../../../../../tests/unit/test_l9_dogfood_e4_frozen.py)
(13 tests). A test that documents a gap passes because the gap exists.

- **Input.** The E2 frozen run (#556 head `08780cf708e481fb761c545bc434971f35bc26ab`),
  read from [`../E2/run/observations/`](../E2/run/observations/) on this stacked
  branch.
  - Each file is pinned by sha256: `cc36f0a4…4f57` and `0290a52f…61c5`, with
    `SHA256SUMS` at `02a0bbcd…c4`.
  - A guard test fails if any of these bytes change.
  - The six observations are sent **unchanged** as request v2.1 `observations`.
- **Cartridge.** `l9-org-eie` (E1, #551). It isn't on this stack, so the test
  materializes a verbatim, sha256-pinned copy (`9eae6d9f…b024`) in `tmp_path`.
  - A guard test requires the copy to equal the fixture once the fixture lands.
  - `inference_rules: []` is unchanged.
- **Path.** The real `handle_converge` → `run_convergence_loop` → `_as_response_v2`
  → `observation_evidence`, run in-process.
  - Only the provider seam, persistence, Gate and the event sinks are stubbed.
  - No network, $0.
- **Subject key.** Each subject's key is built from `run_record.json`: the
  8-character revision prefixes in the subject id resolve to the pinned
  repository and full revision.
- **Not answered.** Q-E1 and Q-E2 are not answered here. No value is compared with
  another, and no dependency conclusion is stated. `lanes/VERIFY/` was not read.

## Results

| Question | Result |
|---|---|
| Q1 on real data: does every observation become typed evidence with its exact `source_ref`? | **Yes, 6 of 6.** Each observation is `observed`, unadmitted, `independent: null`, with `method` set to its `source_kind` and its `source_ref` unchanged. The refs EIE reports for a subject are exactly the refs E2 supplied for it. |
| Does EIE produce any `dependency_status`? | **No.** It is `unknown` for every subject. No rule fired, no field is `inferred`, and no `derivation` exists. E3's prediction is **confirmed on real data**: observations never reach the facts inference reads (E3 Q2). E1 also declares no status rule. |
| C3: is configured CI ever reported as executed? | **No.** No evidence carries `l9.executed.ci`. `ci_witness_revision` is `unknown` with no sources. `l9.configured.ci` stays on the field E2 put it on (`implemented_ref`). |
| A7: are missing subjects and fields `unknown`, never `absent`? | **Yes.** `ci_witness_revision`, `runtime_witness` and `dependency_status` are `unknown` (`unknown_reason: no_evidence`) on both subjects. The three pinned inputs E2 produced no subject for give `unknown` on all five fields (probes below). `absent` appears nowhere. |
| Auditor's case: one value from two sources | **One `observed` entry carrying both `source_ref`s**, with `confidence: null` and `conflict: null`. Agreement manufactures no confidence (A5). This holds both for a synthetic pair and for the two real fields E2 stated twice. |
| A4 | The loop still plans one provider pass per subject (`seam.calls == 1`). That is the E3 A4 finding again, and only the stub keeps the run at $0. |

## Per subject: EIE output for each requested field

The value is E2's, carried through. The state and confidence are EIE's. `refs` counts
the `source_ref`s on the entry.

### `eie.856901f8.gate.1b599afb`

Consumer `Quantum-L9/Enrichment.Inference.Engine` @ `856901f8…`, provider
`Quantum-L9/Constellation.Gate` @ `1b599afb…`.

| Field | Value | State | Confidence | Refs (`source_kind`) |
|---|---|---|---|---|
| `declared_ref` | `"#117"` | observed | null | 2 (`l9.declared.contract`) |
| `implemented_ref` | `"1b599afb19e82d973463f85f999cd690e258bc79"` | observed | null | 2 (`l9.configured.ci`) |
| `ci_witness_revision` | — | unknown (`no_evidence`) | null | 0 |
| `runtime_witness` | — | unknown (`no_evidence`) | null | 0 |
| `dependency_status` | — | unknown (`no_evidence`) | null | 0 |

### `gate.1b599afb.eie.856901f8`

Consumer `Quantum-L9/Constellation.Gate` @ `1b599afb…`, provider
`Quantum-L9/Enrichment.Inference.Engine` @ `856901f8…`.

| Field | Value | State | Confidence | Refs (`source_kind`) |
|---|---|---|---|---|
| `declared_ref` | `"69cebd3"` | observed | null | 1 (`l9.declared.contract`) |
| `implemented_ref` | `"main"` | observed | null | 1 (`l9.configured.ci`) |
| `ci_witness_revision` | — | unknown (`no_evidence`) | null | 0 |
| `runtime_witness` | — | unknown (`no_evidence`) | null | 0 |
| `dependency_status` | — | unknown (`no_evidence`) | null | 0 |

### Abstention probes (A7)

There is one probe for each pinned input E2 cited nothing for, as provider of the
run's consumer (EIE @ `856901f8`): `Quantum-L9/Cognitive.Engine.Graphs` @ `81d4138b`,
`Quantum-L9/l9-constellation-topology` @ `1adca2d4`, and
`Quantum-L9/l9-meta-injector` @ `540e13f7`. A probe sends no observation and
**asserts no dependency**. It only asks what EIE reports when it has no evidence.
All five fields come back `unknown` (`no_evidence`) with no sources, for all three
probes.

## Incremental-intelligence ledger (C1, C4)

The three columns are kept separate. An empty cell means EIE added nothing there,
and nothing is filled in.

| Subject · field | Acquisition (E2 supplied) | Qualification (EIE typed or qualified) | Inference (EIE derived beyond its inputs) |
|---|---|---|---|
| `eie→gate` · `declared_ref` | 2 observations, value `#117`, `l9.declared.contract` | grouped into one `observed` entry with 2 refs; unadmitted; confidence null; `independent: null` | |
| `eie→gate` · `implemented_ref` | 2 observations, value `1b599afb…`, `l9.configured.ci` | grouped into one `observed` entry with 2 refs; unadmitted; confidence null | |
| `eie→gate` · `ci_witness_revision` | none | `unknown` (`no_evidence`) | |
| `eie→gate` · `runtime_witness` | none | `unknown` (`no_evidence`) | |
| `eie→gate` · `dependency_status` | none (C1: E2 supplies no status) | `unknown` (`no_evidence`) | |
| `gate→eie` · `declared_ref` | 1 observation, value `69cebd3`, `l9.declared.contract` | one `observed` entry with 1 ref; unadmitted; confidence null | |
| `gate→eie` · `implemented_ref` | 1 observation, value `main`, `l9.configured.ci` | one `observed` entry with 1 ref; unadmitted; confidence null | |
| `gate→eie` · `ci_witness_revision` | none | `unknown` (`no_evidence`) | |
| `gate→eie` · `runtime_witness` | none | `unknown` (`no_evidence`) | |
| `gate→eie` · `dependency_status` | none | `unknown` (`no_evidence`) | |
| 3 probes · all 5 fields | none | `unknown` (`no_evidence`) | |

**Totals:** acquisition gave 6 observations on 2 subjects. Qualification produced
4 `observed` entries (two of them merging an agreeing pair), 6 `unknown` on the
real subjects and 15 on the probes, and no `conflicting`. **Inference: nothing.**

EIE's contribution on this run is typing, grouping and stating what is unknown.
It compares no field with another, qualifies no value against the cartridge's
revision keys, and derives no status. That is the expected result while OD-4 is
deferred (E3 gaps 1–3), so it is not a defect of this run.

## Qualification gaps measured on real data

These are generic engine facts. They state no dependency conclusion.

1. **No `source_kind` ↔ field authority check.** EIE accepts any `source_kind` on
   any declared field and carries it as `method`
   (`app/engines/convergence/observation_evidence.py:42-52`).
   - The E1 spec documents `implemented_ref` as evidenced by `l9.implemented.code`.
   - E2 supplied `l9.configured.ci` on `implemented_ref` for both subjects, and
     EIE typed it `observed` without remark.
   - C3 still holds, because nothing becomes `l9.executed.ci` and
     `ci_witness_revision` stays `unknown`. But no stage qualifies whether a class
     is admissible for a field.
   - Smallest generic repair, **PROPOSED, NOT BUILT (pending OD-4)**: an optional,
     default-off `evidence_classes` list on a property declaration. A
     non-admissible observation would be kept with its class but not counted as
     that field's evidence.
   - The vocabulary question, whether configured CI belongs on `implemented_ref`,
     is cross-lane (E1/E2). It is raised to the CTO, not decided here.
2. **Value form is not qualified.** E1 declares these fields `string`. EIE keeps
   whatever text a source stated and does not test it against the revision key
   (E3 gap 2: no field-to-field comparison). The per-subject tables above show the
   values exactly as stated, without interpretation.
3. **Everything from E3 still applies:** observations are not rule premises (Q2),
   derivations carry no premise `source_ref` (Q3, A8 NOT MET), and stale is not
   distinguished from a simultaneous contradiction (Q4, A6 NOT MET). On this run,
   no field received disagreeing values, so Q4 is not exercised by real data.

## E2 acquisition gaps carried forward

`run/README.md` records four gaps:

1. no `l9.executed.ci` record;
2. S2c topology records cannot be cited in the brief's form;
3. statements that name no ref;
4. commit metadata.

They explain why `ci_witness_revision` and every Topology and Meta probe are
`unknown`. EIE reports them as `unknown`. It does not guess and does not report
them `absent`.

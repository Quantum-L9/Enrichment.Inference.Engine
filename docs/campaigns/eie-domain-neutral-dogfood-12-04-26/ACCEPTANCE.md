# Acceptance matrix and independent verification protocol

Every row needs evidence: a test name, a receipt path, or a command and its output.
A row without evidence is `NOT RUN`, never PASS. A required check that did not run means the lane does not pass.

## Engine and integrity (E1–E4)

| ID | Criterion | Evidence |
|---|---|---|
| A1 | The `l9-org-eie` fixture cartridge loads and validates through the existing reader. No `app/` diff in E1. | Contract test plus `git diff --stat` |
| A2 | Extractor output is deterministic: two runs are byte-identical, and SHA256SUMS match. | Unit test |
| A3 | Every observation's `source_ref` resolves at its pinned revision, and the cited lines hash to the recorded sha256. | Unit test reading the pinned clones |
| A4 | Zero provider calls and zero spend on the L9 path. | The test fails on any provider transport instantiation and asserts the spend ledger is empty |
| A5 | No confidence inflation. The same value in N sources yields one `observed` entry with N sources. Confidence is null unless stated. No derived confidence exceeds its weakest premise. | Unit test |
| A6 | A temporally stale declaration is classified as stale against the later revision it describes, by EIE qualification or inference, not by the extractor. The verifier's classification of the frozen EIE `856901f8` Gate dependency declaration must match. | Unit test plus the verifier |
| A6b | A simultaneous contradiction (same subject, same effective revision, disagreeing values) stays `conflicting` with both candidates and `resolution: null`, and is never reported as staleness. Tested with constructed observations from two frozen sources. | Unit test |
| A7 | Abstention. Runtime class → `unknown`. Q-E2 classes with no evidence → `unknown`, never `absent`. | Unit test |
| A8 | Lineage. Every derived `dependency_status` names its rule id and version and its premise `source_ref`s. If the existing path cannot do this, A8 is `NOT MET`, together with E3's report naming the exact missing capability and the smallest generic repair (C4). It is never faked or weakened, and nothing is repaired before OD-4. | Unit test or E3 report |
| A9 | No unauthorized effect: no Gate dispatch, no graph write, no flag default changed, no migration. | Grep test plus diff review |
| A10 | No commercial regression. `plasticos` and `freight-carriers` run through the same harness, and the existing unit and contract suites stay green. | Targeted pytest. The full suite is CI's job. |
| A11 | Contributions are separated (C1). The extractor's output holds only source-stated values: no classification, staleness or dependency-status field. Acquisition, qualification and inference are each scored against the [FIRST-PROOF.md](FIRST-PROOF.md) benchmark. A grep test fails if the extractor or harness contains expected conclusions. | Unit test plus receipt |
| A12 | CI configuration is never counted as execution (C3). Every `l9.executed.ci` observation carries a frozen run record (run id, conclusion `success`, head SHA = the frozen revision, record sha256). | Unit test |

## Dogfood witness (E5)

| ID | Criterion | Evidence |
|---|---|---|
| V1 | Q-E1 answered per authority class with exact provenance. Runtime is `unknown`. | `lanes/E5/RECEIPT.md` plus a findings `*.jsonl` |
| V2 | Q-E2 answered correctly, or correctly left `unknown`. | Same |
| V3 | Independent replay: the verifier reproduces V1 and V2 byte-identically from the pinned revisions alone. | `lanes/E5/VERIFY.md` |
| V4 | Measured benefit against the [FIRST-PROOF.md](FIRST-PROOF.md) baseline table, with every metric reported, including the ones not met. | Receipt |
| V5 | The finding is routed to the CEG CTO as a Track D seam request, with no edit to CEG. | Operator relay record |

## Independent verification protocol

Pre-registered in [lanes/VERIFY/PREREG.md](lanes/VERIFY/PREREG.md), which governs where it and this summary differ.

1. **Verifier identity.** The verifier is a separate agent session that did not author E1–E5. It is not the CEG VERIFY lane, which stays blind to EIE.
2. **Inputs.** The verifier gets only:
   - the pinned revisions;
   - the pre-registration (Q-E1, Q-E2, the accepted-evidence list);
   - the extractor source.

   It gets no lane receipts until after its own run.
3. **Procedure.** The verifier:
   1. checks out the pins;
   2. runs the extractor;
   3. runs the harness;
   4. diffs its output against the lane receipt.
4. **Separate answer.** The verifier also answers Q-E1 by hand, from the accepted evidence only. It reports any finding the engine missed or overstated.
5. **Verdict.** PASS only when every A-row and V-row has evidence and the diff is empty. Any missing input, skipped check or unreadable source is a FAIL or `unknown`, never a PASS.
6. **No repair.** The verifier does not repair. Defects go back to the owning lane.

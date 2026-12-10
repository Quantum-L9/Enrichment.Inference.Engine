# VERIFY pre-registration: independent verifier and benchmark protocol

Frozen at admission of #550. This file changes only by a superseding commit that names the reason; it never changes after E2 output exists.

## Verifier

- **Who.** A dedicated agent session, lane `EIE-VERIFY`, in the CTO's pool. It authors nothing in E1–E5 and never reviews an E-lane PR. It is not CEG's VERIFY lane, and it does not read the CEG VERIFY key.
- **What it may read before reveal:**
  - the frozen revisions in the table below;
  - this pack's question text ([FIRST-PROOF.md](../../FIRST-PROOF.md) Q-E1/Q-E2 and accepted evidence);
  - the S2c committed extract. It is the compiled record **of** subject CEG `0c0a3d92`, published as an artifact at CEG `81d4138b80d6cc0c95814ac1d14be668c8191599` (#669), path `docs/campaigns/ceg-domain-neutral-dogfood-12-04-26/lanes/S2/`. It is cited by `record_id` and `record_sha256`, and no later CEG revision is read. (Clarified 2026-12-04 by operator approval: the extract is not in the tree at `0c0a3d92`. The verifier superseded its first commitment before any E2 output existed.)
- **What it may not read before its own answer is committed:**
  - E1–E5 branches, lane PRs, extractor output, CTO briefs to execution lanes;
  - Memory records about this campaign.

| Repository | Frozen revision |
|---|---|
| EIE | `856901f889ea3e006e34aaee8539e0cf7445976d` |
| Gate | `1b599afb19e82d973463f85f999cd690e258bc79` |
| CEG | `0c0a3d927df4ab923aa66e8f5cc8d70324838778` |
| Topology | `1adca2d47572b4876c02a0d1c4efe5c7fce7848c` |
| Meta | `540e13f7d80969551b76a0e9120658d9cd09864e` |

## Phase V1: held-out answer, before any E2 output

1. Answer Q-E2 by hand from accepted evidence only, per direction and per authority class. Each class gets exact `source_ref` coordinates, or `unknown`.
2. Answer Q-E1 the same way, and classify the Gate dependency declaration at EIE `856901f8` as stale or contradictory (C3).
3. Write both answers to a local file that is never committed.
4. Commit **only** a commitment to `lanes/VERIFY/COMMITMENT.md` on its own lane PR:
   - `sha256(salt ‖ canonical JSON answer)`;
   - the canonicalization rule;
   - the time.

   The salt (≥ 32 random bytes) stays with the verifier.
5. Never write the answer or the salt to Memory, a PR, a comment or another session until reveal.

## Phase V2: replay, after E5 publishes its receipt

1. Check out the frozen revisions and the merged E2 extractor. Run it, run the E3/E4 harness, and diff the results against the E5 receipt. **PASS requires an empty diff.**
2. Reveal the answer and salt in `lanes/VERIFY/REVEAL.md`. Anyone can recompute the commitment.
3. Score E5 against the held-out answer:
   - per class and direction: agree, disagree, or EIE `unknown` against verifier evidence (and the reverse);
   - every overstatement (EIE asserts what the evidence does not support) and every miss.
4. Score the benchmark in [FIRST-PROOF.md](../../FIRST-PROOF.md) separately for acquisition, qualification and inference.
5. Give the verdict:
   - **PASS** only when every ACCEPTANCE A- and V-row has evidence, the replay diff is empty, and there are zero overstatements.
   - Any missing input, skipped check or unreadable source makes the verdict FAIL or `unknown`.
   - The verifier never repairs.

## Benchmark protocol

| Arm | Definition |
|---|---|
| Baseline | Phase 0 direct investigation, as recorded in [FIRST-PROOF.md](../../FIRST-PROOF.md). It cannot be re-run blind, so it is a disclosed reference, not a competitor. |
| Acquisition only | E2 extractor output, scored on coverage and provenance exactness. It makes no claim. |
| Acquisition + qualification | Existing `converge` evidence entries with no rule firing |
| Full EIE | The above plus cartridge rules (E3/E4) |
| Reference | Verifier V1 answer |

Incremental intelligence is the agreement and coverage gained by each arm over the arm above it, with zero overstatements. Gains of zero are reported as zero.

# Lane L10-c4 — echo guard and companion resync (M-XCONF-2)

- Implements: M-XCONF, M-XCONF-2, M-A2 ([`../DECISIONS.md`](../DECISIONS.md));
  CEG addendum A2 (b)
- Status: spec ordered by the master 2026-12-01 ~19:37Z ("spec the EIE lane now
  (docs only), build after #466 and before #455's final proof"). Draft by the EIE
  CTO; the ack question below is open until the CEG CTO answers it
- C-13: touches no C-13 file (`app/engines/sync_field_set.py` and
  `app/services/pg_store.py` are not in the C-13 bundle)
- Merge method: squash, off `main`, not stacked; after #466 (L10-c3)

## Facts

- CEG (M-XCONF-2, witnessed by CEG #629 at `77e6cf61`, 12/12 on real Neo4j):
  CEG removes a stored `X_confidence` when an enriched write changes or
  re-writes X without its companion. No engine change.
- EIE's echo guard (`app/engines/sync_field_set.py` `apply_echo_guard`, L10-c)
  drops a full-mode field whose value and `X_provenance` equal the settled
  history (`pg_store.graph_sync_settled_fields`: fields whose every sent
  intent ended acknowledged). A field that carries `X_confidence` is suppressed
  only when the settled history holds the same confidence. A field that carries
  no `X_confidence` is compared on value and provenance alone.

## Sequences

**(a) Unscored repeat after a scored write.** Run 1 sends `X = v`,
`X_confidence = 0.8`; CEG acknowledges; the graph holds both. Run 2 admits
`X = v` with no consensus score (M-XCONF: no companion). The guard compares
value and provenance only, finds them settled and drops X. CEG never receives
the re-write, so its M-XCONF-2 cleanup never runs, and the graph keeps
`X_confidence = 0.8` for a run that stated none. **In scope**: this is exactly
the state M-XCONF-2 exists to remove, and the guard is the only reason it
survives.

**(b) Restored score after a cleanup.** Run 1 sends `X = v`, `0.8`
(acknowledged). Run 2 sends `X = w` with no companion; CEG stores w and clears
the companion. Run 3 sends `X = w`, `0.8`. If EIE's settled history still holds
`X_confidence = 0.8` from run 1, the guard finds value, provenance and
confidence all settled and drops X, and the graph never regains the companion.
Whether the settled history keeps the run 1 confidence after run 2 is the first
thing the builder establishes, with a failing test.

## Open question for the master (contract)

What the sync ack tells EIE about a cleared companion was put to the CEG CTO
(2026-12-01 ~19:38Z); no ack field is assumed. Options:

- **(A)** CEG adds an ack signal for a cleared companion under A2. That is a
  contract amendment.
- **(B)** EIE never suppresses a write whose current or settled state includes
  a companion on score equality alone.
- **(C) Recommended.** EIE derives the graph's companion state from its own
  acknowledged writes, because the M-XCONF-2 rule is deterministic. An
  acknowledged write of X without a companion sets the settled confidence to
  "none". The guard treats "settled confidence present, current absent" as a
  difference, so the field is sent and CEG's cleanup runs. No wire or contract
  change. If CEG ever refuses or does not apply a write, the existing rule
  (an ack that did not store the row is not a settle) still holds.

## Scope (under C; changes with the master's answer)

1. Settled history: an acknowledged intent for X that carried no
   `X_confidence` records the settled confidence as absent, superseding an
   earlier settled value.
2. Echo guard: suppress X only when value, provenance and confidence state
   (present with an equal value, or absent on both sides) all match the
   settled history. "Settled present, current absent" and "settled absent,
   current present" both resend.
3. Nothing else about the guard changes: legacy fields are never suppressed,
   and `line_provenance` stays row metadata.

## Exclusive write paths

- `app/engines/sync_field_set.py` (`apply_echo_guard`)
- `app/services/pg_store.py` (`settled_graph_fields` /
  `graph_sync_settled_fields`, the settled confidence state only)
- `tests/unit/test_echo_guard_companion_resync.py`
- `tests/integration/test_two_writer_companion_resync_seam.py` (seam test, below)
- `docs/contracts/data/graph_sync_intents.md`, the *Confidence companions*
  subsection: one paragraph on the guard
- `tests/contracts/tier2/test_confidence_companion_contract.py`, adding the
  guard cases
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- Failing tests first, one per sequence, as unit tests on `apply_echo_guard`
  plus the settled history: (a) on `main` X is dropped in run 2, on the branch
  it is sent without a companion; (b) on `main` X is dropped in run 3 if the
  settled confidence survived run 2, on the branch it is sent with `0.8`.
- A seam-level test for each sequence, using Constellation.Gate's seam harness
  (`constellation-gate/tests/e2e/seam/harness.py`, imported read-only from the
  sibling checkout, as `tests/integration/test_observed_relationship_producer.py`
  does) in its two-writer configuration, against real Gate, CEG and Neo4j. It
  asserts the graph's stored `X_confidence` after each run. If the harness has
  no two-writer configuration, that is a CTO-QUESTION (Gate's repository is
  read-only for this lane). The seam test is skipped without the environment,
  and fails under `EIE_REQUIRE_INTEGRATION=1`, like the existing seam test. It
  stays NOT_RUN until an environment with Neo4j runs it.
- A repeat of a scored value with an equal score is still suppressed (no
  regression in L10-c's guard).
- `make check` green; CI green; independent audit PASS at the exact head.

## Dependencies

#466 (L10-c3) merged. The master's answer to the open question above.

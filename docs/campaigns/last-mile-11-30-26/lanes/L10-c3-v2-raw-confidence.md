# Lane L10-c3 — v2 `X_confidence` from the consensus field score (M-XCONF)

- Implements: M-L10-GO D10-2, M-A2, M-L10C3, M-XCONF ([`../DECISIONS.md`](../DECISIONS.md));
  CEG addendum A2 (b)
- Status: approved (M-L10C3); re-specified 2026-12-01 ~17:10Z to the M-XCONF
  source by the EIE CTO (the earlier "provider's raw stated per-field
  confidence" does not exist: no provider reply states one); held until L10-c2
  (#459) merges, because both change where the graph leg reads confidences
- C-13: touches `app/engines/handlers.py`; the PR names every other C-13 file
  and states it needs no change
- Merge method: squash, off `main`, not stacked

## Defect (as first written; its "provider's stated" reading is superseded by M-XCONF and the Finding below)

L10-c (#447, `main` `f661590`) labels v2 companions from the admitted
`field_evidence` entries. Those confidences are already normalised before
L10-c's labeller sees them:

- `app/engines/convergence_controller.py` (~588, `main` `0ea87aa`) stores
  `normalize_confidence(per_field_conf.get(name, pass_response.confidence))`.
  A field the provider gave no confidence of its own gets the pass's overall
  confidence.
- `app/engines/convergence/field_evidence.py` `_produced` (~110) normalises
  again.
- `normalize_confidence` (`app/utils/safe_convert.py`) clamps finite values to
  [0, 1] and turns absent, boolean, non-numeric and non-finite values into 0.0.

So on `main` a v2 run can send:

- `X_confidence: 1.0` for a provider's 1.3 (clamped);
- `X_confidence: 0.0` for a provider's `"high"` (fabricated);
- the pass's overall confidence for a field that had none of its own.

L10-c's own rules say "valid finite value in [0.0, 1.0], invalid omitted and
logged, never clamped", and the overall confidence is never used per field.
The auditor found the same defect on v1 in #459 (audit PR #462, red tests
`tests/unit/test_audit_459_v1_confidence_source.py`).

## Finding (EIE CTO, 2026-12-01 ~17:10Z, master request under M-XCONF)

On `main` the merged v2 companions (L10-c, #447) and the v1 companions of
L10-c2 (#459, M-XCONF) use different sources:

- v2: `field_evidence[X].confidence` (`app/engines/handlers.py`
  `converge_graph_fields`), which is the confidence tracker's value
  (`convergence_controller._as_response_v2`, `tracked.confidence`): normalised,
  the pass's overall confidence when the pass held no per-field score, and
  present for admitted inferred values too.
- v1 (M-XCONF): EIE's consensus field score, `feature_vector.per_field_confidence`
  of the pass that produced the admitted value, unnormalised by EIE, no
  fallback; inferred and graph-seeded values send no companion.

This lane makes v2 match v1.

## Scope

1. On a completed v2 run, the graph leg's `confidences` input for each admitted
   field is the M-XCONF source: the consensus field score that the pass which
   produced the admitted value holds for that field
   (`feature_vector.per_field_confidence`), read from the same capture L10-c2
   uses for v1. No fallback to the pass's overall confidence: no score, no
   companion.
2. Inferred and graph-seeded values send no companion on v2 either (M-XCONF).
3. Labelling stays in L10-c's labeller (`sync_field_set.label`) with L10-c's
   rules. An invalid value is omitted and logged there, never clamped or zeroed
   upstream.
4. The v2 response is unchanged. `field_evidence` keeps its normalised
   `confidence`, which is the response.v2 contract's effective confidence. Only
   the graph leg stops reading it.
5. A failed or degraded v2 run admits nothing, so nothing is passed.

## Exclusive write paths

- `app/engines/handlers.py` (`converge_graph_fields`, the v2 source of its
  `confidences` input)
- `app/engines/convergence_controller.py`, only to expose the v2 run's
  consensus field scores to its caller (reusing L10-c2's capture), without
  changing the response
- `tests/unit/test_v2_consensus_confidence_companion.py`
- `docs/contracts/data/graph_sync_intents.md`, the *Confidence companions*
  bullet: one source (M-XCONF) on v1 and v2
- `tests/contracts/tier2/test_confidence_companion_contract.py`, limited to
  adding the v2 cases
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- Failing test first, through the real `run_convergence_loop` with a v2
  request: on `main`, a field whose pass held no per-field score sends the
  pass's overall confidence, and an admitted inferred value sends a companion.
  On the branch neither sends one.
- An admitted provider value with consensus score 0.8 sends 0.8 on v1 and v2
  alike (one test asserting both legs agree).
- The v2 response (`fields`, `field_evidence`, overall `confidence`) is
  byte-identical with and without the change.
- L10-c's and L10-c2's tests pass, or a test that encodes the old v2 source is
  named in the PR and raised as a CTO-QUESTION before any change to it.
- `make check` green; scoped pytest green; CI green; independent audit PASS at
  the exact head.

## Dependencies

L10-c2 (#459) merged, with its M-XCONF wording.

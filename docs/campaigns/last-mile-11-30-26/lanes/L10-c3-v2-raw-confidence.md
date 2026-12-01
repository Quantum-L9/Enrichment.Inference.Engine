# Lane L10-c3 — v2 `X_confidence` from the stated per-field confidence

- Implements: M-L10-GO D10-2, M-A2, M-L10C3 ([`../DECISIONS.md`](../DECISIONS.md));
  CEG addendum A2 (b)
- Status: approved (M-L10C3); held until L10-c2 (#459) merges, because both
  change where the graph leg reads confidences
- C-13: touches `app/engines/handlers.py`; the PR names every other C-13 file
  and states it needs no change
- Merge method: squash, off `main`, not stacked

## Defect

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

## Scope

1. On a completed v2 run, the graph leg's `confidences` input for each admitted
   enriched field is the confidence the provider stated for that field, raw,
   from the same capture L10-c2 uses for v1 once #459's fix lands. If the
   provider stated none for that field, no companion is sent.
2. Labelling stays in L10-c's labeller (`sync_field_set.label`) with L10-c's
   rules. An invalid stated value is omitted and logged there, never clamped
   or zeroed upstream.
3. The v2 response is unchanged. `field_evidence` keeps its normalised
   `confidence`, because that is the response.v2 contract's effective
   confidence. Only the graph leg stops reading it.
4. Inferred values: a companion only when the rule states a confidence, under
   the same raw rule. Nothing is defaulted.
5. A failed or degraded v2 run admits nothing, so nothing is passed.

## Exclusive write paths

- `app/engines/handlers.py` (`converge_graph_fields`, the v2 source of its
  `confidences` input)
- `app/engines/convergence_controller.py`, only to expose the raw stated
  per-field confidences of a v2 run to its caller (reusing L10-c2's capture),
  without changing the response
- `tests/unit/test_v2_raw_confidence_companion.py`
- `docs/contracts/data/graph_sync_intents.md`, the *Confidence companions*
  bullet: stated per-field confidence only, on v1 and v2
- `tests/contracts/tier2/test_confidence_companion_contract.py`, limited to
  adding the v2 raw-value cases
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- Failing test first, through the real `run_convergence_loop` with a v2
  request: on `main`, a stated 1.3 sends `X_confidence: 1.0`, a stated `"high"`
  sends `0.0`, and a field with no stated confidence sends the overall one. On
  the branch: none of the three sends a companion, and the first two are
  logged.
- A stated valid 0.8 still sends 0.8, as on `main`.
- The v2 response (`fields`, `field_evidence`, overall `confidence`) is
  byte-identical with and without the change.
- L10-c's and L10-c2's tests pass unchanged.
- `make check` green; scoped pytest green; CI green.

## Dependencies

L10-c2 (#459) merged, with its audit fix.

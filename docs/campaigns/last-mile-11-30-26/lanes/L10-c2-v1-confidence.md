# Lane L10-c2 — per-field `X_confidence` on converge v1

- Implements: M-L10-GO D10-2, M-A2, M-L10-A2C2
  ([`../DECISIONS.md`](../DECISIONS.md)); CEG addendum A2 (b)
- Status: approved (M-L10-A2C2); held until L10-a2 merges, because both change
  how `_run_canonical_converge` hands loop output to the graph leg
- C-13: touches `app/engines/handlers.py`; the PR names every other C-13 file
  and states it needs no change
- Merge method: squash, off `main`, not stacked

## Defect

L10-c (#447, `main` `f661590`) sends `X_confidence` only from the admitted
`field_evidence` entries of a converge v2 response. A converge v1 response has
no `field_evidence`, only the overall `confidence`, so a v1 run sends no
companion at all. v1 is the path Odoo and Salesforce use, so most enriched
values reach CEG without their confidence.

## Scope

Source, as ruled by the master (M-XCONF, 2026-12-01 ~17:03Z): `X_confidence`
on v1 is EIE's consensus field score (`feature_vector.per_field_confidence` of
the pass that produced the admitted value), bounded 0–1 and **uncalibrated**,
passed without EIE re-normalising it. It is not a provider-stated confidence:
no provider reply states one. Inferred and graph-seeded values send no
companion. The tracker's normalised value is not read (audit finding #462).


1. On a completed v1 run, the per-field confidence the convergence loop already
   holds for each admitted field reaches
   `converge_graph_fields` as the `confidences` input, the same input L10-c
   reads from v2 `field_evidence`. Nothing else about labelling changes: the
   labeller stays the only source of `X_confidence`, with L10-c's rules
   (enriched scalar values only, valid finite value in [0.0, 1.0], invalid
   omitted and logged, never clamped).
2. A confidence is passed only when the tracked value is the admitted value
   being sent. Where they differ, or the tracker holds no entry, no companion
   is sent. The overall response `confidence` is never used per field: that
   would be fabrication.
3. The v1 answer is unchanged: no new member in the response, the same
   `fields` and the same overall `confidence`. The per-field confidences are
   used only by the graph leg.
4. A failed or degraded v1 run admits nothing, so nothing is passed.
5. v2 is unchanged: it keeps reading `field_evidence`.

## Exclusive write paths

- `app/engines/convergence_controller.py` (exposing the admitted per-field
  confidences of a v1 run to its caller, without changing the response)
- `app/engines/handlers.py` (`_run_canonical_converge` and the
  `confidences` input of `converge_graph_fields`)
- `tests/unit/test_v1_confidence_companion.py`
- `docs/contracts/data/graph_sync_intents.md`: the *Confidence companions*
  bullet "Converge v2 only" is replaced by the v1 rule above
- `tests/contracts/tier2/test_confidence_companion_contract.py`, limited to
  adding the v1 case
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- Failing test first: on `main`, a completed v1 run with an admitted enriched
  value whose tracked confidence is 0.8 sends no `X_confidence`. On the branch
  it sends `X_confidence: 0.8`.
- A tracked value that differs from the admitted value sends no companion.
- An observed value never carries one. An invalid tracked confidence is omitted
  and logged.
- The v1 response is byte-identical with and without the change.
- The v2 tests of L10-c pass unchanged.
- `make check` green; scoped pytest green apart from the known N-1 set; CI
  green.

## Dependencies

L10-c (#447) merged; L10-a2 merged.

# Lane L10-a2 — send admitted graph-only fields to CEG on converge v2

- Implements: M-L10-GO D10-1 (declared part), D10-3, M-L10A-SCOPE
  ([`../DECISIONS.md`](../DECISIONS.md))
- Status: held until L10-a (#448) merges; both change how
  `converge_graph_fields` receives its admitted input
- C-13: touches `app/engines/handlers.py`; the PR names every other C-13 file
  and states it needs no change
- Merge method: squash, off `main`, not stacked

## Defect

L10-a captures admitted graph-only values in `_run_canonical_converge`
(`app/engines/handlers.py`) from the loop's result, before the v1 cut in
`converge_contract.restrict_fields_to_schema`. On converge v2 that capture sees
nothing: `run_convergence_loop` returns the v2 response, and
`_as_response_v2` (`app/engines/convergence_controller.py:1338`, on `main`
`613104a`) has already cut `fields` to the request schema before building the
evidence. So with the toggle ON, a v2 run sends a graph-only field to CEG only
when that field is itself a target. Converge v2 accepts `graph_only_targets`
(M-L10-ANS), so the toggle is accepted but has no effect on non-target
graph-only fields.

## Scope

1. On a v2 run with the effective toggle ON, the admitted, non-null values of
   fields the domain row schema marks `graphonly: true` and the request schema
   does not name are captured before `_as_response_v2` cuts them. They reach
   `converge_graph_fields` as additional admitted input, the same way L10-a
   passes them on v1.
2. The v2 response is unchanged: `fields` stays a subset of the request schema,
   and the field evidence (`build_field_evidence`) is built exactly as today.
   A graph-only value sent to CEG never appears in the v2 answer.
3. The same exclusions as L10-a: never an observed value, never a value CEG
   seeded (graph origin), never an abstention or unadmitted evidence; toggle
   OFF sends no graph-only value. The effective toggle is read through
   `EnrichRequest.graph_only_targets_enabled()`, never defaulted here.
4. A failed v2 response admits nothing (response.v2 section 6), so nothing is
   captured from it.

The capture mechanism is the lane's choice. It may either return the
pre-cut admitted values alongside the v2 response, or compute them from the
loop state before the cut. Whichever it chooses, it must not change the v2
response object, its evidence, or the v1 path.

## Exclusive write paths

- `app/engines/convergence_controller.py` (`_as_response_v2` and its caller
  only)
- `app/engines/handlers.py` (`_run_canonical_converge`, where L10-a captures)
- `tests/unit/test_converge_v2_graph_only_field_set.py`
- `docs/contracts/data/graph_sync_intents.md`: one sentence in L10-a's
  *Field set and provenance* paragraph stating that v2 behaves the same
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- Failing test first: on `main` with L10-a merged, a v2 run with the toggle ON
  and an admitted non-target graph-only value sends nothing for it. On the
  branch, the value reaches the graph field set labelled `enriched`.
- The v2 response `fields` and field evidence are byte-identical with and
  without the change, for toggle ON and OFF.
- Toggle OFF: no graph-only value is sent on v2.
- Observed, graph-origin, null and unadmitted values are never sent.
- The v1 tests of L10-a pass unchanged.
- `make check` green; scoped pytest green apart from the known N-1 set; CI
  green.

## Dependencies

L10-a (#448) merged.

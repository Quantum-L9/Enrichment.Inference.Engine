# Lane L10-g-readiness — graph-leg readiness and the default-on audit (H8)

- Implements: HELD-ITEMS (H8) ([`../DECISIONS.md`](../DECISIONS.md));
  design [`../designs/l10-interop-defaults-and-toggle.md`](../designs/l10-interop-defaults-and-toggle.md)
- Status: specced; before the release, after order 1-3 (GAP-RANK)
- Merge method: squash, off `main`, not stacked

## Objective

1. Readiness reports not-ready when the graph leg is on but `GATE_URL` is
   unset, instead of starting healthy with a graph leg that cannot send.
2. Audit every EIE↔CEG interop setting that defaults on, against the design
   above, and record each default with its owner.

## Scope

- The readiness signal for the graph-leg / `GATE_URL` combination, with a
  test that sets the leg on and `GATE_URL` unset.
- The default-on audit, written into the design doc's table.

## Exclusive paths

- the readiness module and its tests, named in the PR
- `docs/campaigns/last-mile-11-30-26/designs/l10-interop-defaults-and-toggle.md`

## Dependencies

- After order 1-3 (GAP-RANK); before RELEASE-3-0-0.

## Acceptance

- The new readiness test fails on `main` and passes on the lane head.
- Every default-on setting listed with its value and owner.
- CI green; independent audit PASS at the final head.

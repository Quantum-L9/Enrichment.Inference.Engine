# F11 reversal for PlasticOS (decision M-F11, 2026-11-30)

The 2026-11-24 ruling (F11) lets a full-mode field fall back to the consumer's
observed value, labelled `observed`. Under D1 and the campaign's locked
principle — Odoo is the only writer of the facts it holds; EIE writes to CEG
only fields EIE itself produced — the master decided (operator confirmed) that
EIE never sends `observed` for PlasticOS, at facility level as well as lines.

## Mechanism

- Generic: the declaration key `syncobserved: false` (lane L5-A) disables the
  observed fallback per field; any value other than literal `true` disables it
  (fail closed); publication refuses a non-boolean (lane L5-A3).
- PlasticOS: lane L5-C sets `syncobserved: false` on every governed Facility
  property in revision 0.6.3. A row declaring `line_provenance` never carries
  an observed item (lane L5-A2).
- CEG enforcement (addendum A1.1): an `enriched` row carrying any
  `X_provenance: "observed"` is refused whole (`line_provenance_mismatch`).

## Scope

PlasticOS only. The generic engine keeps F11 for cartridges that do not opt
out (synthneutral tests must still show it). PlasticOS-bound F11 pinning tests
are updated, never deleted, and the PR body states the reversal.

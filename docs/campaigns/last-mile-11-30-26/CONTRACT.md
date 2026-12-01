# Campaign contract — EIE side

Source: CTO ASSIGN `eie-l5-01` from the master CTO, 2026-11-30, and the
decisions in [`DECISIONS.md`](DECISIONS.md).

## Objective

Deliver the EIE half of plan slice L5, "two writers, one line set" (operator
decision D1: both Odoo and EIE write buyer lines to CEG).

Required end state:

1. Every buyer line EIE sends is stamped `enriched`. EIE never emits `observed`
   for a value it did not observe, and never re-emits an Odoo-observed value as
   its own. For PlasticOS this extends to every facility-level property
   (decision M-F11).
2. Full mode is correct against current CEG `main`: the EIE spec declares what
   CEG declares for the fields EIE sends, the CEG snapshot is refreshed, and the
   pair check passes with a new pair record.
3. Tests prove: an EIE sync cannot overwrite a stored observed value's
   provenance claim on EIE's side of the wire; a non-PlasticOS tenant is
   untouched; legacy behaviour is unchanged where the flag or mode is off.
4. Line identity: EIE's lines are the same lines as Odoo's (`line_id` = Odoo
   material profile id, decision Q1).

## Non-goals

- No Perplexity refresh (operator deferred it).
- No removal of EIE's PlasticOS code (plan slice L9). The shaper's line key is
  the one sanctioned change (decision Q1).
- No CEG or Odoo change from this repository.
- No deployment, no secrets, no production access.
- No new PlasticOS business logic in EIE core (plan P1). CEG never depends on
  EIE (plan P2).
- RevOps orchestration (next campaign).

## Constraints

- AGENTS.md C-13 (transport lockstep) and C-21 (SDK ingress ownership) hold.
  A lane that touches a C-13 file names every other C-13 file and states it
  needs no change.
- `make check` and `make test` green in CI; coverage floor 71%.
- A failing test is evidence: repair the cause, never skip or weaken it.
  Unknown is never PASS.
- TransportPacket is untouched; everything in L5 is sync-action payload
  content (FROZEN two-writer contract v1, decision M-FROZEN-V1).
- No stacked PRs in this repository (merge commits are forbidden, so a stack
  parent cannot be squash-merged). Decision M-NOSTACK.
- Merges are performed by the master on a `ready-to-merge` line naming PR, full
  head, proof and lane spec path.

## Done-criteria

- The design is approved, every L5 lane is merged green, and the pair check
  passes against current CEG `main` with the EIE–CEG agreement tests run, not
  skipped (finding N-1 resolved by lane L5-C).
- `CTO-STATUS: ready-to-merge` reported for each lane with its full head and
  this pack's spec path.

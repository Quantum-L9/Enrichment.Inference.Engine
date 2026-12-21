# ADR-014: enrichment sweep candidates may carry `focus_fields`

**Status:** Accepted
**Date:** 2026-12-20
**Decision owner:** operator (closed-loop enrichment campaign, work package WP2.4)
**Contract:** `docs/contracts/enrichment-sweep.md` section 8 (revision 1)

## Context

The enrichment sweep enriches every field CEG's readiness names for a candidate
and the tenant's cartridge declares (contract section 3.4). The consumer cannot
say which of those fields matter to it now.

The campaign makes enrichment decision-driven: CEG's match response names the
fields whose absence affected an active match, and the consumer carries those
names to the sweep so that research is spent on them. The sweep request is
strict and unversioned: an unknown candidate member rejects the candidate
(`invalid_candidate`).

## Decision

1. An `enrichment-sweep` candidate may carry the optional member `focus_fields`:
   a nonempty list of unique, nonblank field-name strings.
2. It is a **filter**. The candidate's targets are the targets CEG's readiness
   named and the cartridge declares that `focus_fields` also lists. It never
   adds a target and never stands in for readiness (contract section 5).
3. A candidate whose targets share no name with its `focus_fields` is skipped
   with the new reason `no_focus_targets`. The targets the filter drops are
   counted in the new counter `stats.targets_dropped_unfocused`.
4. The server accepts the member only while
   `L9_ENRICHMENT_SWEEP_FOCUS_FIELDS_ENABLED` is true. The default is false:
   the member is then unknown and its candidate is rejected
   `invalid_candidate`, as before this decision.
5. The focus is stored with the accepted candidate. A replay of the same
   `idempotency_key` returns the original answer and cannot change it.

## Consequences

- A request that sends no `focus_fields` behaves exactly as before: the same
  targets, results, skips, counters and stored candidates.
- `no_focus_targets` and `targets_dropped_unfocused` appear only for a sweep in
  which a candidate sent `focus_fields`. A consumer that validates reason and
  counter names exactly must know both before it sends the member.
- Readiness, ranking, the budget ledger, retries and the converge request shape
  are unchanged. No scheduler, queue, planner or budget store is added.
- A consumer must not send `focus_fields` to a deployment whose setting is off:
  each candidate that carries it is rejected.

## Alternatives rejected

- **`focus_fields` as the target list.** It would enrich fields CEG's readiness
  did not name, against "nothing is enriched without CEG's readiness".
- **A request-level member.** Focus differs per record; one list for every
  candidate would widen research on most of them.
- **Accepting the member without a setting.** A consumer could not tell a
  server that ignores the member from one that applies it.

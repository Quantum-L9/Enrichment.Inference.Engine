# Lane L5-GUARD — no shared field to a CEG whose two-writer contract is not live

- Implements: M16 and M-L5GUARD ([`../DECISIONS.md`](../DECISIONS.md)); contract
  A1.1 (two writers: Odoo `observed`, EIE `enriched`)
- Status: approved by the operator 2026-12-01 ("yes BOTH, with CEG's new flag
  on by default"; master ~21:19Z). Red tests first, written by the auditor
  (`audit/l5-guard-red`). Build after #466 (merged `5f0ab29`), before L10-c4
  and before #455
- C-13: touches `app/engines/packet_router.py` and `app/engines/handlers.py`
  (C-13 bundle): the PR states the lockstep (contract doc, contract test and
  CHANGELOG in the same PR)
- Flag: none, and no kill switch (master condition 4). A kill switch needs a
  CTO-QUESTION with the reason
- Merge method: squash, off `main`, not stacked

## Defect it closes (future risk, not live)

On a CEG whose two-writer flags are off (`sync_provenance_precedence_enabled`,
`sync_writer_scoped_line_delete_enabled`,
`sync_enriched_extension_capture_enabled` default False), the last write wins
and a present `processed_polymers` list deletes every PROCESSES line not in it
(CEG `engine/sync/generator.py:546-562`). An EIE row carrying shared fields
would then overwrite or delete Odoo's `observed` data. The operator states
Odoo-to-graph sync has never been on in production, so there is no live defect
(master ~21:19Z); this lane makes the ordering mistake impossible.

## Design

1. **Live state per tenant.** A tenant is *live* once a sync answer carries
   `ack_schema "l9.ceg.sync-ack/v1"` (or v1.1) and refuses no row
   `writer_node_unmapped`. Every answer re-checks it: an answer without
   `ack_schema`, a malformed v1 ack, or a `writer_node_unmapped` refusal makes
   the tenant *unproven* at once. A process restart starts every tenant
   unproven. Unknown is never live (L9-UNKNOWN-001).
   **Ordering (send-time check).** Each tenant carries a demotion epoch that
   every demotion increments. A request records the tenant's epoch when it is
   sent. A demoting answer always applies. A promoting answer applies only if
   its request's recorded epoch equals the tenant's current epoch, so an answer
   to a request sent before a refusal or an unproven state can never restore
   live. Two rows of one tenant can have answers in flight at once (the
   per-subject lock in `graph_sync_intents.md` serialises one row only).
2. **Shared fields held while unproven.** The wire row for an unproven tenant
   carries identity plus non-shared declared fields only. Shared fields are the
   two-writer line field (`processed_polymers` on PlasticOS) and the governed
   Facility scalars. The set is derived at run time from the domain spec the
   app loads (the fields `domains/plasticos/spec.yaml` declares provenance-
   governed), never a literal list. The cut happens in
   `packet_router.project_graph_sync_row`, the single wire-row choke point
   (M-WIRE-CHOKE). Omitting a list deletes nothing on CEG; omitting a scalar
   leaves it as stored.
3. **Deferred intents (master condition 2).** The full field set stays in the
   durable graph-sync intent in PostgreSQL (`pg_store`, `graph_sync_intents`),
   marked deferred with reason `contract_unproven`; a restart loses nothing.
   Bounded by count and age per tenant; at the bound the oldest is dropped
   with a logged reason and a counter, never silently. One metric per tenant
   with the reason. Once live, every deferred intent is replayed in original
   order per entity, never an older one after a newer one; no collapse (an
   older intent may carry fields a newer one lacks).
   **Re-probe trigger.** A tenant can become live only through an answer, so an
   unproven tenant with deferred intents is re-probed without waiting for new
   traffic: once at process start, then on the existing graph-intent dispatch
   cycle with the same backoff as a retry (`graph_intent_backoff`, 2 s doubling
   to a 300 s cap), reset to 2 s by any demotion. Probing stops when the tenant
   has no deferred intents. A probe answer that makes the tenant live starts the
   replay above.
4. **Probe (master condition 1, M-L5GUARD-PROBE).** One batch `[{}]`: one row,
   no `facility_id`, no field. It writes nothing in either configuration (CEG
   CTO at CEG `8e90ef0d`):
   - flags off: `SyncRowRejectedError` "row 0 facility_id: expected string
     (required id), got missing" before any Cypher (`row_contract.py:1542-1545`,
     `handlers.py:1687-1691`) → unproven;
   - writer-scoped on: an ack with `ack_schema "l9.ceg.sync-ack/v1"`, the row
     refused (`line_provenance_absent` or `writer_node_unmapped`) → live unless
     refused `writer_node_unmapped`.
   The identity-only row `{facility_id}` is forbidden: on a flags-off CEG it
   creates a stub `:Facility {facility_id, _tenant}` (`generator.py:421-426`).
   Accepted residuals in both configurations: the packet-audit pair (no-op
   unless the packet store is enabled) and logs. CEG witnesses: CEG PR #637
   (lane `l-flagsoff-witness`, p1/p2), test ids recorded here when it merges;
   the seam tests rely on them only after that.
5. **CEG's refusal (M-GUARD-FAILPKT).** With precedence off, CEG's guard
   (default ON, CEG lane `l-unlive-contract-refusal`) refuses an enriched batch
   whole with a failure packet whose payload `error` is exactly
   `TwoWriterContractNotLiveError` (Gate SDK `create_error_transport_packet`,
   constellation_node_sdk 1.3.4 `runtime/execution.py:278-308`; frozen name,
   no `problem` attribute). EIE maps that exact `error` value, compared by
   equality and never as a substring of the detail or `message`, to the
   tenant's unproven state: no retry, intents deferred. This is the only place
   entity sync reads a worker class name (a narrow exception to GAR A5,
   precedent `packet_router.py:1173`). Every other failure packet keeps
   today's bounded retry (8 attempts, 2 s doubling to 300 s; `pg_store.py:837`,
   `side_effect_coordinator.py:201-202`). EIE's carve-out lands with or before
   CEG's guard.

## PR body, first lines (master condition 3)

"With this guard, an EIE deployed against a CEG whose two-writer flags are off
writes NO shared field (no `processed_polymers`, no governed Facility scalars)
for that tenant until CEG's flags and writer map are set. If production relies
on EIE's enrichment reaching the graph today, it stops until then. That is the
intended fail-closed behaviour. Deferred intents are bounded; at the bound the
oldest is dropped with a log line and a counter."

## Exclusive write paths

- `app/engines/packet_router.py` (live state, projection cut, failure-packet
  carve-out, probe)
- `app/engines/handlers.py` (only where the graph leg calls the router)
- `app/services/pg_store.py` (deferred state and bounds of graph-sync intents)
- `app/services/side_effect_coordinator.py` (replay on live)
- `app/core/config.py` (the bound values only; no on/off flag)
- an accessor for the shared-field set where the domain spec is loaded, if
  none exists
- `docs/contracts/data/graph_sync_intents.md` (one subsection) and the tier-2
  contract test
- the auditor's red tests from `audit/l5-guard-red` (merged into the lane
  branch; the builder never edits them)
- one `CHANGELOG.md` entry

## Acceptance

- The auditor's red tests (`audit/l5-guard-red`) pass on the lane branch;
  none edited by the builder.
- A failure packet with `error == "TwoWriterContractNotLiveError"` is not
  retried; a lookalike in `message` does not match; every other failure packet
  is still retryable; a refusal cannot become a retry storm (test).
- Seam tests, one per state (flags off, unmapped, live), in Gate's two-writer
  and default configurations; they assert the CEG node count is unchanged
  after a probe. NOT_RUN in this container (no Neo4j); named in the PR for the
  Gate CTO's run.
- `make check` green; CI green; independent audit PASS at the exact head.

## Dependencies and order

#466 merged. Then L5-GUARD, then L10-c4, then #455 ("requires L5-GUARD and CEG
flags"). Deploy order (CEG #632 checklist): CEG two-writer flags and writer
map first, then EIE with #455, then Odoo-to-graph sync.

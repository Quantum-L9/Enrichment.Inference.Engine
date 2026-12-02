# Lane ENRICHBATCH-GRAPH-LEG — state whether enrichbatch has a graph leg

- Requested by: EIE CTO (CTO ASSIGN B3, 2026-12-02)
- Status: decided by design (master ruling EB-DESIGN, 2026-12-02 14:06Z); built on branch `enrich/enrichbatch-graph-leg`, PR open, awaiting audit
- Status (wording): the sentence that landed in `docs/contracts/data/graph_sync_intents.md` *Not covered* supersedes the *Proposed sentence* below. A caller that needs graph writes sends `converge` per entity, not `enrich`: under a two-writer contract (the resolved row declares `line_provenance`) `enrich` skips its graph leg (ENRICH-GRAPH-SKIP), and only `converge` writes the graph
- Merge method: squash, off `main`, not stacked

## Finding

`enrichbatch` (`app/engines/handlers.py:812-825`, `handle_enrichbatch`)
validates a `BatchEnrichRequest`, runs `enrich_batch` and returns the
per-entity results with counts. Unlike `enrich` (`:777-809`), it never calls
`_persist_and_sync`: it records no result row, no graph-sync intent and no
event, so a batch-enriched value never reaches the graph. It does write the
replay cache: when an `IdempotencyStore` is configured, a completed entity
whose request carries an `idempotency_key` under an authenticated scope is
stored in it (`app/engines/enrichment_orchestrator.py:420-426`); with no
store, or for an unkeyed or unscoped entity, nothing is stored
(`_replay_binding`, `:72-88`).
`docs/contracts/data/graph_sync_intents.md` does not say so; its `origin`
column names only `enrich` and `converge` (`:40`).

## Decision to make

Whether this is by design:

- **By design:** `enrichbatch` is a read-side preview and the graph is written
  only by `enrich`, `enrich-and-sync` and `converge`. The lane adds one bullet
  to *Not covered* in `docs/contracts/data/graph_sync_intents.md`.
- **Not by design:** the lane becomes a code lane that gives `enrichbatch` a
  per-entity graph leg through `_persist_and_sync`; that needs its own spec
  revision and the ENRICH-GRAPH-SKIP rule applies to it.

## Proposed sentence (by-design case)

Under *Not covered* in `docs/contracts/data/graph_sync_intents.md`:

> - `enrichbatch` (`handlers.handle_enrichbatch`) has no graph leg: it
>   records no result row and no graph-sync intent, so its results never
>   reach the graph. A caller that needs graph writes sends `enrich` or `converge` per
>   entity.

## Exclusive paths

- `docs/contracts/data/graph_sync_intents.md` (*Not covered* only), by-design
  case
- this spec (status lines)

## Acceptance

- The decision is recorded in DECISIONS.md with its owner.
- By design: the sentence lands, citing `handle_enrichbatch`; docs only.
- Not by design: a new code-lane spec replaces this one before any build.

# Rollout prerequisites recorded for the master (2026-11-30 / 2026-12-01)

The master tracks the actual rollout (M-CLEANUP); EIE records what its lanes
assume.

1. Legacy PROCESSES lines keyed by `capability_id` are removed by Odoo's first
   `observed` sync per facility under FROZEN v1 list semantics (legacy
   unlabelled lines count as `observed`; an `enriched` sync never removes
   them). CEG acks them as `lines.removed_stale`.
2. Cutover order (also in `docs/contracts/data/graph_sync_intents.md`, lane
   L5-A2):
   - the CEG pack declaring `line_provenance` is live before any EIE spec
     revision that declares it is published;
   - CEG `sync_writer_scoped_line_delete_enabled` is switched on only after
     both writers send `line_provenance`;
   - EIE rows without the declaration are unchanged.
3. CEG deployment sets the writer map with `enrichment-engine` → `enriched`
   (A1.1: the engine default is `{}`; an unmapped writer has every row
   refused, `writer_node_unmapped`).

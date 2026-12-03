# N7 Two-writer seam: `name_confidence` is not stored

Campaign `eie-capability-realization` · lane N7 · docs only.

## Classification: (b), CEG at the pin

**CEG at the pinned revision `296082d` cannot store an
`X_confidence` companion.** Its declared projection keeps only the properties the pack
declares, and its plasticos design pack does not declare `name_confidence`, so CEG drops
the companion before the write. EIE sends it. The seam's spec and flags match what the
test assumes (not (c)), and EIE builds and sends the companion (not (a)).

Evidence run: deep rerun `47082781692` on EIE `main` `42683fa`, seam pass `two-writer`:
`tests/integration/test_two_writer_companion_resync_seam.py` lines 328, 341 and 349
fail with `{'name': V, 'confidence': None} != {'name': V, 'confidence': 0.8}` right after
a scored send. CEG stores `name`, not `name_confidence`.

## Evidence

### (a) ruled out: EIE puts `name_confidence` on the wire

Run locally at `42683fa`, through the test's own chain (`sync_field_set.label` ->
`apply_echo_guard` -> `record_companion_state` -> `project_graph_sync_row`) on EIE's
`domains/plasticos/spec.yaml`, the Facility endpoint (`facilities`, `facility_id`),
`name = "L10-c4 Austin"`, score 0.8, empty history:

| Stage | Fields |
|---|---|
| `label` | `name`, `name_provenance: enriched`, `line_provenance: enriched`, `name_confidence: 0.8` |
| `apply_echo_guard` | unchanged |
| `record_companion_state` | the same plus `eie:companion_state: {name: 0.8}` |
| projected row (extensions supported or not) | `{facility_id, name, name_provenance: enriched, line_provenance: enriched, name_confidence: 0.8}`, nothing dropped |

- `app/engines/sync_field_set.py` `label` (lines 312-368) adds the companion beside an
  enriched scalar value, declared or not (A2 (b)).
- `app/engines/packet_router.py` `_keep_confidence_companions` (lines 1562-1592) keeps it
  because `name_provenance` is `enriched` (declared in EIE's row schema).
- `PacketRouter.notify_graph_sync` sends that row unchanged as `batch = [row]` (line ~2673).
- The only path that removes it, `_withhold_shared` (line 1010), removes `name` with it.
  CEG stores `name`, so that path did not run.

### (b) confirmed: CEG `296082d` drops the companion

- `engine/handlers.py:1883-1893`: with `sync_declared_projection_enabled` (default on,
  `engine/config/settings.py:456`), the write batch is `generator.project_batch(...)`,
  and undeclared keys are dropped and logged ("dropped undeclared properties").
- `engine/sync/row_contract.py:1254-1286` `SyncRowContract.project`: `node` keeps only
  `key in stored`, the declared storable properties.
- `tests/fixtures/design_packs/plasticos/spec.yaml` declares `name` (line 49) and
  `name_provenance` (line 52), not `name_confidence`.
- `engine/sync/` at `296082d` holds no `X_confidence` companion handling at all, and
  `engine/config/settings.py` has no `sync_enriched_extension_capture_enabled`. The
  harness sets that flag (`SYNC_ENRICHED_EXTENSION_CAPTURE_ENABLED`) but this CEG has no
  such setting, so it does nothing.

The companion work landed on CEG `main` after the pin (`git rev-list` from `296082d`;
none of these is an ancestor of the pin):

| CEG commit | What |
|---|---|
| `9552b2bf486c33df9f048bc4e3b8295fb70ffd1f` | L10 enriched extension capture and promotion, engine (stack 1/4) |
| `33a6d27`, `df722b0` | #616 review fixes: companions, null clears, fromrow-filled confidences |
| `f785547` | L10 extension capture integration witnesses (#614) |
| `8e90ef0d09e3094ef27fbf61d2c59abac0cc40dd` | M-XCONF-2 witness: confidence moves with its value on Neo4j (#629) |

On CEG `main` (`1e2df8830a0d557f3dcf914e1103acbfefdf1a52`), `engine/sync/generator.py`
`_confidence_entries` (line 203) writes each governed value's companion under the
declared key `_key(name, part="confidence")`, which is `name_confidence`, the property
the seam test reads. It clears it when an enriched value is resent without one
(M-XCONF-2, sequence (a)) and keeps it when the value is kept by precedence.

### (c) ruled out: the seam's spec and flags are the intended ones

- Gate `9e4d943` `constellation-gate/tests/e2e/seam/harness.py`: `TENANT_PACK = "plasticos"`
  (line 51). `TWO_WRITER_CEG_FLAGS` (lines 230-235) turns on precedence, writer-scoped
  delete, the writer map and extension capture: the configuration the companion
  feature requires.
- `ceg_domains_root` (lines 589-608) serves an unedited copy of CEG's own plasticos
  design pack. `ceg_pack_receipt` proves the copy is byte-identical.
- EIE runs on its own `domains/plasticos/spec.yaml` (`eie_env`, `DOMAINS_DIR`, line 559),
  which declares `name_provenance` and `line_provenance`.

Nothing in the seam's spec or flags needs to change. The CEG it starts predates the
feature the test witnesses.

## The cross-repo change (not made here)

Move EIE's CEG pin past the companion work:

- `tests/contracts/ceg_revision.py`: `CEG_REVISION` from
  `296082d` to at least
  `8e90ef0d09e3094ef27fbf61d2c59abac0cc40dd` (19 commits later, the M-XCONF-2 witness),
  or to the current CEG `main` `1e2df8830a0d557f3dcf914e1103acbfefdf1a52`.
- The specimen body below the header of `tests/fixtures/ceg/plasticos.spec.yaml` needs no
  change: CEG's `tests/fixtures/design_packs/plasticos/spec.yaml` is identical at
  `296082d`, `8e90ef0` and `1e2df88` (`git diff --stat` is empty). The specimen still
  changes, because its header names the source commit
  (`test_snapshot_is_pinned_to_its_source_commit_and_digest` requires it). Update three
  places together: the header's `commit:` line, then `source_commit` and the recomputed
  `snapshot_sha256` in `plasticos.spec.provenance.json`, then `ceg_source_revision` in
  `plasticos.pair.json`. `source_sha256` stays the same.
- Every workflow reads the pin from that one constant (`ci.yml` lines 236, 505;
  `pr-pipeline.yml` line 144; `l9-contract-control.yml` line 168). No workflow edit.
- After the bump, rerun the deep tier: all three seam passes. The default and
  integration passes ran green at `296082d` and must stay green at the new revision.

The three assertions stay as written: no skip, no xfail, no weakening. They are correct
for a CEG that has the feature, and they fail at the pin because that CEG lacks it.

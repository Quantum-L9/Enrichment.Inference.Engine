# N12: P05, the remaining cause (synthneutral sync ExecutionError)

Lane N12, campaign `eie-capability-realization`. Builder branch: `agent/eie/n12-synthneutral-sync-execution-error`, from `origin/main` `1a639d1` (includes #524). Read-only pins: CEG `84bd422d45d0`, Gate `9e4d943`. Per M-CEG-SHA, this doc cites CEG commits at 12 characters or fewer.

## Spec (from the CTO brief)

Find the true cause of the `ExecutionError` that CEG answers to EIE's Gate-routed synthneutral `stations` sync, and fix it where it belongs:
- an EIE fix (cartridge, rail harness, or sync row shape) is made in this lane;
- a CEG fix becomes a CTO-QUESTION;
- no check is weakened.

## Evidence the CTO observed (rail run 18:08Z: EIE `e8c87fc`, CEG `84bd422d45d0`, Gate `9e4d943`)

- P05 fails. EIE's `sync` of `stations` (entity `gl-synt-259c11`, fields `band` and `handled_kinds`, `enriched`) gets `graph_sync_failed error="Gate-routed 'sync' for graph answered a failure packet: ExecutionError"`. EIE then logs `graph_sync_contract_unproven cause=route:NodeOperationFailedError`.
- CEG logs no error. Its only sync-related lines are `sync stations: dropped undeclared properties (not written) band_confidence=1` and the audit `Sync stations batch_size=1 outcome success`.
- P22 fails and P30 is blocked. Both are synthneutral.

## Root cause: Station.title is required, and no synthneutral converge schema asked for it

1. **CEG enforces required properties in Neo4j.** Since CEG #603 (`ae58526`, already in both earlier pins), CEG runs `init_schema` at boot. `init_schema_at_boot_enabled` defaults to on (`engine/config/settings.py:421-428`). On Neo4j Enterprise, which the rail runs (`neo4j:5-enterprise`), it creates `CREATE CONSTRAINT IF NOT EXISTS FOR (n:{label}) REQUIRE n.{name} IS NOT NULL` for every spec-`required` property (`engine/handlers.py:3500-3530`). The synthneutral pack requires `Station.station_id` and `Station.title`.
2. **EIE's Station row had no `title`.** The rail's synthneutral converge schemas were `{band}` (P05), `{postal_code, band}` (P22) and `{region, band}` (P30). The request entity carries `title`. But `title` is a legacy field in EIE's cartridge, which syncs admitted values only, and no schema asked the provider for it. So the row carried `station_id`, `band`, `band_provenance`, `line_provenance` and `handled_kinds`, but no `title`.
3. **CEG's write fails on the constraint, and the failure surfaces as `ExecutionError`.** For a new entity, `MERGE (n:Station {station_id: ...})` creates a node without `title`, and Neo4j refuses the transaction. CEG catches that at `engine/handlers.py:1980-1987` and raises `ExecutionError("Sync query execution failed", detail=<neo4j message>)`, which reaches Gate as the failure packet EIE logs.
4. **Why CEG's log looks like success.** The audit line is written by the compliance check (`check_sync_request`) before any graph access. The "dropped undeclared" warning comes from the projection, also before the write. Neither shows the write succeeded, and CEG logs nothing when the write raises.
5. **Why plasticos passes.** Its default converge schema names `name`, which is Facility's required non-identity property. The deterministic provider echoes the entity's value (`app/services/deterministic_provider.py:73-76`, `:150-159`), so the row carries it.

This is not the two-writer contract or the writer map. The row is admitted, as the CTO's CEG log shows: `band_confidence` is dropped only after admission. EIE's `graph_sync_contract_unproven` hint about flags and the writer map follows from the failure packet; it does not identify the cause.

## Offline reproduction (CEG `84bd422d45d0` code, Neo4j `5.26.34` Enterprise)

I ran CEG's own `SyncGenerator` on the TEST_ONLY synthneutral pack, with the rail's two-writer flags and writer `enrichment-engine`, against the row EIE sends.
- **Admission:** the row is admitted with no refusal, and the projection drops exactly `band_confidence=1`, matching the CTO's CEG log.
- **The generated write:**
  - On a database with no constraint, it succeeds.
  - With the boot constraints (`Station.station_id`, `Station.title` `NODE_PROPERTY_EXISTENCE`), it fails: `Neo.ClientError.Schema.ConstraintValidationFailed: Node(0) with label Station must have the property title`.
  - With `title` in the row, under the same constraints, it succeeds. It stores the Station with `title`, a typed `HANDLES` edge carrying `slot_id`, `direction` and `provenance: enriched`, and the `Kind` node.

## Change (EIE rail harness)

- `tests/e2e/gate_loop/rail.py`: a new `REQUIRED_SCHEMA` names each candidate node's required non-identity properties: `plasticos: {name}`, `synthneutral: {title}`. Every converge schema includes it: P05 (the synthneutral default schema), P22 (`c_graph_trigger`) and P30 (`c_feedback`). The plasticos default schema uses the same constant, with an unchanged value.
- `tests/e2e/gate_loop/test_rail_harness.py`: a new test, for each tenant, derives the required non-identity properties from the spec EIE loads on the rail. It requires that `REQUIRED_SCHEMA` equals that set, that the default converge schema names each property, and that the request entity carries a value for each.

- `tests/e2e/gate_loop/scripts/rail.sh`: exports `L9E2E_CEG_PACK_ROOT`, set to the same directory as `GL_CEG_PACKS`. Gate `9e4d943`'s base compose mounts `${L9E2E_CEG_PACK_ROOT:?}` into the graph service and will not interpolate without it. Gate's `run_e2e.sh:56` sets that same directory, but `rail.sh` never did, so `rail.py run` failed at boot unless the variable was exported by hand.

No assertion of any case changes. No EIE product code, cartridge, CEG or Gate file changes.

## Observations for routing (not changed here)

- **CEG diagnosability.** A Neo4j constraint violation on `sync` is answered as a generic `ExecutionError` with no CEG error log. The cause is only in the packet's `detail`. A CEG change could log it, or map `ConstraintValidationFailed` to a typed refusal naming the missing required property. This is for the CEG campaign; it is not needed for P05.
- **EIE's hint.** EIE's `graph_sync_contract_unproven ... fix="... CEG's two-writer flags and writer map ..."` is printed for any `route:` failure, including a write that failed on a constraint, and it pointed this investigation at the wrong cause. Changing that message is EIE product code, so it is not changed here.

## Rail evidence at the fix (this container)

The images were built with Gate's `build_images.sh` from clean checkouts. `release_set.json` records their revisions:

| Image | Revision |
|---|---|
| Gate | `9e4d943` |
| CEG | `84bd422d45d0` |
| EIE | `f9463f73` (the schema fix) |

- The harness was at `d63df14c`. The later commits change only the harness, which is not part of any image.
- The SDK pin matches (1.3.4).
- The packs are synthneutral CEG `d351203ff120` (r7) and EIE `d5cadf038a7e`.
- All three nodes sign with ed25519.

Run `20261203T184314Z-ed25519`, cases `converge_synthneutral,graph_trigger,feedback`, key leak check clean:

| Case | Verdict | Reason (excerpt) |
|---|---|---|
| P05 | PASS | The converge completed, the Station was read back from Neo4j, the sync was observed through Gate, and `handled_kinds` arrived as typed `HANDLES` edges with slot identity and direction, not stringified. |
| P22 | PASS | CEG's graph-read trigger sent exactly one `graph-inference-result` through Gate. |
| P27 | PASS | Accepted through Gate, retained, then consumed by the next converge. |
| P30 | BLOCKED | All functional parts were observed: the changed fact in the converge answer, the resync to CEG (`Station.region = West`) and the plasticos justified no-op. The verdict is fixed at BLOCKED (`rail.py` `c_feedback`) because the inference comes from the driver's `ceg-gl` rig: CEG has no Gate-routable inference trigger (F-A1-02, CEG-W). That limit is outside this lane. |

A first run, without the `rail.sh` export, failed at boot (`required variable L9E2E_CEG_PACK_ROOT is missing a value`).


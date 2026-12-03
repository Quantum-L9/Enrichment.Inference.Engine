# N2 Rail graph-sync held as contract_unproven

Lane N2, campaign `eie-capability-realization`. Builder:
`agent/eie/n2-rail-sync-contract` from `origin/main` `7c689a4`. Read-only pins:
Constellation.Gate `9e4d943`, Cognitive.Engine.Graphs `296082d`
(`tests/contracts/ceg_revision.py`).

## Spec (from the CTO brief)

- The root cause, with file:line in both repositories.
- Either the compose env change that makes the contract probe's answer prove the contract (`live: true`), or the exact cross-repository change required.
- No product-code change in EIE without a CTO-QUESTION.

## Evidence the CTO observed

At main `7c689a4`, on the real `gate_loop` rail, converge succeeds but no graph row reaches CEG:
- P05, P07 and P18 FAIL with "no row reached CEG; sync not observed through Gate".
- P14 FAILs with 0 rows after recovery.

EIE's own log shows the sequence:
1. `graph_sync_contract_probe {tenant_id: synthneutral, entity_type: stations, live: false, answer: "route:NodeOperationFailedError"}`
2. `graph_sync_shared_fields_withheld {reason: contract_unproven, ...}`
3. `side_effect_graph_sync_held` and `side_effects_graph_leg_unacknowledged`

The same happens for plasticos.

## Root cause

### EIE: what the probe sends and what proves the contract

- **The probe** (`app/engines/packet_router.py:2059-2111`, `probe_graph_sync_contract`) sends Gate action `sync` to the graph node with payload `{"entity_type": <endpoint>, "batch": [{}]}`. That is one row with no id and no field.
  - A routing failure, including a CEG failure packet, is logged as `answer="route:<Exception>"`, which means `live: false` (`:2091-2099`).
- **The answer that proves the contract** (`probe_answer_proves_contract`, `:872-912`) is an `l9.ceg.sync-ack/v1` mapping whose `rows` entries are all `refused`/`stale`, with no entry refused `writer_node_unmapped`.
  - Anything else leaves the tenant unproven (`_note_contract_answer`, `:2015-2057`).
- **While unproven**, every row carrying a shared field is deferred (L5-GUARD-2, `:2585-2611`). That is the `graph_sync_shared_fields_withheld`, then held, then unacknowledged sequence the rail logs.

### CEG at `296082d`: why the probe answers a failure

- **Flags off (the rail's state).** The rail starts CEG with every sync flag unset: neither `compose.gate_loop.yml` nor the Gate rail's base `constellation-gate/tests/e2e/docker/compose.yml` sets a `SYNC_*` variable.
  - With `sync_writer_scoped_line_delete_enabled` off (`engine/config/settings.py:486`, default `False`), `writer_admission` passes the batch through (`engine/sync/row_contract.py:1316-1317`).
  - `_check_sync_rows` then refuses the id-less row (`engine/handlers.py:1836`, `:1662`) and CEG answers with a failure packet.
  - EIE sees `NodeOperationFailedError`, which means not live.
- **Flags on, target declares the marker.** Writer admission applies only when the flag is on **and** the endpoint's target node declares `line_provenance: enum[observed|enriched]` (`row_contract.py:1085-1096` `writer_scoped`; `:1305-1324` `writer_admission`).
  - Then the id-less row is refused alone. With every row refused, CEG returns the v1 ack before any type check (`handlers.py:1803-1807`), and EIE reads that answer as live.
  - The writer is the verified `provenance.original_source_node` (`engine/sync/writer_context.py`). If that node is unmapped in `sync_writer_node_provenance` (`settings.py:493`, env `SYNC_WRITER_NODE_PROVENANCE`, JSON), every row is refused `writer_node_unmapped`, which is not live (`row_contract.py:1157-1164`).
  - EIE's node identity is `enrichment-engine` (`app/main.py:215`).
- **Startup prerequisites.** The flag requires `sync_provenance_precedence_enabled` (`settings.py:475`), plus `sync_declared_projection_enabled` and `buyer_line_identity_enabled`, both defaulting to `True` (`:456`, `:465`). CEG refuses to start otherwise (`engine/sync/generator.py:446-451`).

### Reference: the CI seam's two-writer configuration

`L9_SEAM_CONFIGURATION=two-writer` (EIE `.github/workflows/ci.yml`, the "Seam pass: two-writer" step) starts CEG with `TWO_WRITER_CEG_FLAGS` (Gate `9e4d943`, `constellation-gate/tests/e2e/seam/harness.py:230-235`):
- `SYNC_PROVENANCE_PRECEDENCE_ENABLED=true`
- `SYNC_WRITER_SCOPED_LINE_DELETE_ENABLED=true`
- `SYNC_WRITER_NODE_PROVENANCE={"odoo-plasticos-sync": "observed", "enrichment-engine": "enriched"}`
- `SYNC_ENRICHED_EXTENSION_CAPTURE_ENABLED=true`

The fourth flag is not a field of CEG's `Settings` at `296082d`, so it is omitted here. It would be inert at the pin.

## Change (rail configuration, EIE-owned)

The graph service env in `tests/e2e/gate_loop/compose.gate_loop.yml` gets the three flags that exist at the pin, with the seam's writer map. These are targeted env lines with no other compose change. The `hmac` profile is an overlay applied after this file (`scripts/rail.sh:58-59`), so it inherits them.

### Effect per tenant

| Tenant | CEG target | Declares `line_provenance` (CEG pack @`296082d`) | EIE stamps the marker | Contract after this change | Rail cases |
|---|---|---|---|---|---|
| plasticos | `/v1/sync/facilities` → `Facility` | yes (`tests/fixtures/test_only_packs/plasticos/spec.yaml:62`) | yes: `domains/plasticos/spec.yaml:41` declares it, and `app/engines/sync_field_set.py:362` sets `enriched` | **provable** (`live: true`) | P07, P18, P14 |
| synthneutral | `/v1/sync/stations` → `Station` | **no** (`test_only_packs/synthneutral/spec.yaml:29-50`) | no: `tests/e2e/gate_loop/cartridges/synthneutral/spec.yaml:12-16` does not declare it | still unproven | P05 |

## CTO-QUESTION: synthneutral (P05) needs a cross-repository change

Rail configuration alone cannot make synthneutral live. CEG applies writer admission only for a target that declares the marker. Without it, the id-less probe still fails at `_check_sync_rows`. CEG main (`1e2df88`) does not declare it either. The minimal change has two parts:

1. **Cognitive.Engine.Graphs** (read-only for this lane, so it needs a CEG owner and then a pin bump): in `tests/fixtures/test_only_packs/synthneutral/spec.yaml`, add under `Station` properties `- {name: line_provenance, type: enum, values: [observed, enriched]}`, as plasticos `Facility` does at `:62`.
2. **EIE** (outside this lane's write paths): in `tests/e2e/gate_loop/cartridges/synthneutral/spec.yaml`, add the same declaration under `Station`, so EIE stamps `line_provenance: enriched` on its rows (`sync_field_set.py:362`). Without it, CEG would refuse each live row `line_provenance_absent`.

No EIE product code is involved.

## Risk the rail re-run must check

Turning on `SYNC_PROVENANCE_PRECEDENCE_ENABLED` affects every tenant whose pack declares per-field `*_provenance`. Both TEST_ONLY packs do. CEG then keeps an observed stored value against an enriched incoming one (`settings.py:470-475`). The rail's cases are EIE-originated (enriched), so the change is expected to be neutral. A case that writes observed values and then expects an enriched overwrite would change. **NOT RUN here**: this container has no Gate/CEG rail images, so the CTO re-runs the rail on this head.

## Validation done here

- The compose file parses, and the graph service env carries the three flags. The writer map is valid JSON naming `enrichment-engine` → `enriched`.
- No other compose key changed (`git diff`).

## Rail evidence at this head (CTO run, `6c66ae1`)

Fresh stack; cases `converge_plasticos`, `converge_synthneutral`, `ceg_down`.

| Case | Tenant | Result |
|---|---|---|
| P07 | plasticos | **PASS**: sync reached CEG through Gate, with typed edges |
| P18 | plasticos | **PASS** |
| P14 | plasticos | **PASS**: durable recovery after CEG down |
| P05 | synthneutral | **FAIL**: `graph_sync_contract_probe {tenant_id: synthneutral, entity_type: stations, live: false, answer: "route:NodeOperationFailedError"}` on every reprobe; the intent stays deferred `contract_unproven` |

## P05 finding: classification (b), the CEG TEST_ONLY pack lacks the row writer marker

**What CEG does with the probe for Station** (`296082d`). The probe is Gate
`sync`, `{"entity_type": "stations", "batch": [{}]}`. CEG runs `writer_admission`
first (`engine/handlers.py:1803`). For `/v1/sync/stations` → `Station`
(`tests/fixtures/test_only_packs/synthneutral/spec.yaml:128-129`), the target
declares no `line_provenance`. Its properties at `:29-50` carry only per-field
`F_provenance` companions. So `SyncRowContract.writer_scoped` is false
(`engine/sync/row_contract.py:1085-1096`) and admission passes the batch
through, `applies=False` (`:1321-1322`), even with
`SYNC_WRITER_SCOPED_LINE_DELETE_ENABLED=true`. The id-less row then reaches
`_check_sync_rows` (`handlers.py:1836`). There `SyncRowContract` records
`station_id: string (required id)` missing (`row_contract.py:1191`), and CEG
refuses the batch with a failure packet. EIE receives that as
`NodeOperationFailedError`, which `probe_graph_sync_contract` logs as
`answer="route:NodeOperationFailedError"`, `live: false`
(`app/engines/packet_router.py:2091-2099`).

**What EIE does, and why it is correct.** EIE's two-writer guard is documented
in `docs/contracts/data/graph_sync_intents.md:614-690`, lane L5-GUARD. It sends a
tenant no shared field until a CEG sync answer proves the two-writer contract
with an `l9.ceg.sync-ack/v1` block (`:623-631`). A flags-off CEG returns a
failure packet, and EIE must treat that as unproven. The EIE cartridge's
Station endpoint is in full mode, so its `F_provenance` fields are shared and
the intent is deferred (L5-GUARD-2, `packet_router.py:2585-2611`;
`graph_sync_intents.md:668-690`). EIE cannot tell a flags-off CEG, where an
enriched write overwrites observed data, from a flags-on CEG whose target is not
writer-scoped: both answer the id-less probe with the same failure packet.
Failing closed is the contract (L9-UNKNOWN-001). So (a) is not recommended:
relaxing the guard for targets without `line_provenance` would send enriched
values to a CEG that may be flags-off. No product question arises.

**Why the pack is at fault.** The synthneutral pack is the P05
domain-neutrality witness. It is meant to "exercise the same spec constructs"
as the PlasticOS packs (`test_only_packs/synthneutral/spec.yaml:10-20`). Its
per-field provenance arrived with the #351 revision (EIE #419, 2026-11-24). The
two-writer contract v1 row marker that PlasticOS `Facility` carries,
`line_provenance: enum[observed, enriched]` (`test_only_packs/plasticos/spec.yaml:62`,
"row writer marker (two-writer contract v1, D9/D14)"), was never added to
synthneutral's `Station`. The marker is still absent on CEG main `1e2df88`.
Not a rail-side issue: (c) is ruled out, because no env or compose value can
make CEG writer-scope a target its spec does not mark.

**Minimal change, owned outside this lane** (the CTO-QUESTION above, unchanged):
1. CEG: `tests/fixtures/test_only_packs/synthneutral/spec.yaml`, under `Station` properties (`:29-50`), add `- {name: line_provenance, type: enum, values: [observed, enriched]}`. Then bump the EIE CEG pin (`tests/contracts/ceg_revision.py`) and refresh the `TEST_ONLY.json` sha256.
2. EIE: `tests/e2e/gate_loop/cartridges/synthneutral/spec.yaml`, under `Station` (`:12-16`), add the same declaration. EIE then stamps `line_provenance: enriched` on its rows (`app/engines/sync_field_set.py:362`). Without it, a writer-scoped Station would refuse each EIE row `line_provenance_absent`.

With both changes in place and this lane's env, the synthneutral probe gets the v1
refusal, and P05 should pass the same way P07, P18 and P14 did.

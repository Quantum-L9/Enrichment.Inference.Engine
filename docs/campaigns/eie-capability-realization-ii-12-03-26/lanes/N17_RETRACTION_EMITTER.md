# Lane N17 — EIE retraction emitter (joint retraction v1, Half B)

Operator decision D15 v1 (2026-12-03 18:51 EST). CTO ASSIGN N17. Branch
`agent/eie/n17-retraction-emitter` from `origin/main` `db2cf4bb`. Status:
**SPEC approved by the CTO (Q1-Q3 answered, §7). W1-W4 answered by CEG M2-L3 (§2.1).
Built as in §8.**

Labels: **O** (observed in EIE at `db2cf4bb`), **I** (inferred), **U** (unknown, with what settles it).

## 1. Contract (as assigned)

- **Half A** (CEG emits, EIE receives): a `graph-inference-result` output can
  retract a finding. It carries `retracts_key`, with `entity_id`, `field` and
  `rule` beside it.
- **Half B** (EIE emits, CEG applies behind `sync_enriched_withdrawal_enabled`):
  on the node sync row, EIE sends `withdrawn_fields`. These are the fields
  whose value EIE derived **purely** from the retracted finding. A field for
  which EIE holds independent provider evidence is kept.
- Everything sits behind `L9_GRAPH_RETRACTION_ENABLED`, default `false`. With
  the flag off, behaviour is byte-identical to today.
- G5 holds: EIE never sends a null. Withdrawal is an explicit list, not a null value.
- The stale guard (`sync_version`) and `line_provenance: enriched` apply
  unchanged.

## 2. Open wire questions (blocking the build; from CEG M2-L3)

| # | Question | Why EIE needs it |
|---|---|---|
| W1 | The exact member names of a Half A retraction output: `retracts_key`, `entity_id`, `field`, `rule`. Are `value`, `confidence`, `provenance` or `rationale` present or absent? | The intake must tell a retraction from an ordinary output without breaking flag-off byte identity (§4.1). |
| W2 | What `retracts_key` identifies, and where the **same** key appears on the ordinary output that first asserted the finding (a member name such as `finding_key`, or a path inside `provenance`)? | EIE can only map a retraction to what it consumed if each retained target records that key at intake (§4.2). If CEG's ordinary output carries no such key, EIE cannot honour Half A, and this is a CEG-side change. |
| W3 | The exact sync-row member for Half B (`withdrawn_fields`): its JSON type (list of field names?), whether it rides the same row as values, and whether CEG requires `sync_version` to advance on a withdrawal-only row. | Builder and stale-guard semantics (§4.4). |
| W4 | Whether a row may carry **only** `withdrawn_fields` (no values), and how CEG acknowledges it (`sync_ack_v1` row outcome for a withdrawal). | `carries_row_values` today refuses an empty row (Lane EMPTY-CONVERGE, O `packet_router.py:1136`), and the ack parser must accept the answer. |

The build will not invent any of these names. Until W1-W4 are answered they
stay U.

### 2.1 Answers (CEG M2-L3, Cognitive.Engine.Graphs PR #660 at `146a9b59`, relayed by the CTO)

Every name below is in `app/engines/retraction_wire.py` and nowhere else in
`app/` (tier-2 pin `tests/contracts/tier2/test_n17_retraction_contract.py`).

- **W1, Half A.**
  - A retraction is an `inference_outputs` element
    `{entity_id, field, rule, op: "retract", value: null, retracts_key, reason, confidence: 1.0, provenance: "inference"}`.
  - `reason` is `premise_superseded` or `rule_revision_changed`.
  - No `op` means assert, as before.
  - EIE refuses a defective retraction defensively: a missing or empty field,
    rule or key, or an unknown reason, is `malformed`. An unknown key is
    recorded `no_match`.
- **W2, Half B.**
  - The row carries a row-level `withdrawn_fields`, a JSON list of bare field
    names.
  - Every name declares `<field>_provenance`.
  - Only the enriched writer's row (`line_provenance: enriched`) on a
    two-writer endpoint carries it.
  - CEG removes only an enriched value and its `_confidence`, never an
    observed value.
- **W3, refusals and ack.**
  - Whole-row refusals: `withdrawal_field_not_governed`,
    `withdrawal_requires_enriched_row` and `stale_sync_version`.
  - The ack carries `withdrawals: {withdrawn: [{id, field}], not_applicable_observed: [{id, field}]}`.
  - An untouched observed field gets a `rows` entry with outcome
    `not_applicable`, reason `withdrawal_not_applicable_observed`.
- **W4, version (as corrected).**
  - A withdrawal applies only when its `sync_version` is strictly greater
    than CEG's stored one.
  - An equal version is a no-op that CEG reports per field in the ack rows as
    `withdrawal_not_newer` (confirmed; CEG #660 merged at `baf8c42`). EIE
    recognises a per-field no-op by its reason.
  - A stored NULL version counts as older.
  - A lower version is `stale_sync_version`.
  - EIE always sends a strictly greater version.

**Settled in N17b.** The key a later `retracts_key` names is the asserting
packet's header `idempotency_key`, CEG's wire key (CEG
`engine/feedback/graph_inference_trigger.py:885`, `:1124` at `baf8c42`). EIE
already records it as the target's `producer_key`. N17 read it from an output
member (`FINDING_KEY_PATH`) that CEG never sends, a production defect found while
specifying N19. N17b records the packet key and retires `FINDING_KEY_PATH`.

## 3. What EIE has today (O)

- **Ingress:** `GraphReturnChannel.submit` → `classify_packet` / `_classify_output`
  (`graph_return_channel.py:163-229`). An output with no numeric
  `confidence` is classified with confidence 0.0 and recorded as
  `rejected(below_threshold)`. A Half A output that carries no confidence
  therefore lands as a `below_threshold` row today.
- **Lineage material at converge time:**
  - each pass records `graph_seeded` (fields), `enriched` (provider fields) and
    `inference_provenance` (derived field → `rule_id` and `inputs`)
    (`convergence_controller.py:1233-1245`, `inference_bridge_adapter.py:505-523`);
  - `GraphConsumption` records the seeded `intake_id` per field
    (`convergence_controller.py:895-922`).
- **Nothing persists that lineage after the converge.** `graph_sync_intents.fields`
  holds the typed values with their `X_provenance` label, not their premises
  (`docs/contracts/data/graph_sync_intents.md`).
- **G4:** a value CEG seeded is never echoed back (`handlers.graph_origin_fields`).
  Only values **derived** from a seed reach CEG, so they are what Half B can withdraw.
- **Sync egress:** `PacketRouter.notify_graph_sync` builds the node row,
  including `sync_version` and `line_provenance`, from a durable
  `graph_sync_intents` row (`packet_router.py`, `side_effect_coordinator.py`).

## 4. Design

### 4.1 Ingress: the Half A handler

- **Where:** `app/services/graph_return_channel.py`. `_classify_output` gains a
  branch taken **only when the flag is on** and the output carries
  `retracts_key` (W1). It yields a `GraphReturnRetraction(tenant_id,
  entity_id, field_name, rule, retracts_key, origin_packet_id)` instead of a
  target.
- **Flag off:** the branch is skipped, and the output is classified exactly as
  today (byte identity, test N17-T1).
- **Tenant:** taken only from the packet; a retraction naming another tenant
  is `cross_tenant`, as today (rule 1).
- **Dispatch:** `GraphReturnChannel.submit` passes the packet's retractions to a
  new `pg_store.record_graph_retractions(...)`, in the same per-packet
  transaction and under the same per-tenant advisory lock as
  `retain_graph_return_targets`.
  - Retained or consuming targets whose `finding_key` equals `retracts_key`
    for that (tenant, entity, field, rule) become `rejected` with the new
    reason `retracted`. They are never seeded again.
  - Consumed targets with that key: each EIE value derived from them is
    queued for withdrawal (§4.3).
  - An unknown `retracts_key` (no row holds it) is recorded and acknowledged,
    and it changes nothing (N17-T5).
- **Durable state:** a new table `graph_retractions` (migration `0NN`):
  - columns `tenant_id`, `retracts_key`, `entity_id`, `field_name`, `rule`,
    `origin_packet_id`, `producer_key` and `state`
    (`recorded` → `withdrawal_queued` / `no_match`);
  - UNIQUE (`tenant_id`, `producer_key`, `retracts_key`), so a retransmit
    records once.
- **In-process fallback** (no store): retractions apply to queued targets
  only. No withdrawal is possible without durable lineage, and this is logged.

### 4.2 Recording the finding key at intake

- **New column:** `graph_return_targets.finding_key` (VARCHAR(256) NULL,
  migration `0NN`). It is filled from the ordinary output's finding key (W2),
  and NULL when absent.
- **Flag off:** the column is still written, which is additive and does not
  change any answer. If byte identity must also cover the stored row, the
  write is gated by the flag instead (CTO decision Q1).

### 4.3 Provenance check: "purely derived"

The check is computed **at commit**, from the converge result, and persisted
with the sync intent:

- **New column:** `graph_sync_intents.field_lineage` (JSONB NULL, migration `0NN`).
  - It maps each field the row sends to `{"findings": [finding_key, ...],
    "provider_evidence": bool}`.
  - It is written in the same transaction as `fields`
    (`pg_store.save_enrichment_result` inside `graph_intent_scope`).
  - It is written only when the flag is on; otherwise it is NULL and the row
    is byte-identical.
- **Builder:** `handlers.field_lineage(result, consumption)`, a pure function.
  - `findings(F)`: the transitive closure over `inference_provenance[*].inputs`
    from F down to seeded fields, mapped through `GraphConsumption.seeded_by`
    (field → `intake_id` → `finding_key`).
  - `provider_evidence(F)`: true when any pass lists F in `enriched` (a
    provider observation), or the v2.1 request carried an observation of F,
    and that evidence does not cite a retracted finding.
- **Decision:** on a retraction of key K for entity E, F is withdrawn iff all
  of these hold:
  - K is in `findings(F)`;
  - `provider_evidence(F)` is false;
  - every premise path of F passes through K. In other words, F is not also
    derivable from inputs that do not depend on K. A field with a second,
    independent graph premise is kept.

### 4.4 Builder: the node sync row

- **Where:** `app/engines/packet_router.py`, the node row built by
  `notify_graph_sync`.
- **The withdrawal row:**
  - On a withdrawal, a new `graph_sync_intents` row (origin
    `retraction`) carries `withdrawn_fields: [F, ...]` (W3) for entity E.
  - Values are never nulled (G5): a withdrawn field is absent from the values
    and named only in the list.
  - `line_provenance: enriched` is set as today.
  - `sync_version` advances by the same rule as a value row (stale guard
    unchanged; N17-T4).
- **Empty-row rule:** `carries_row_values` is extended to count a non-empty
  `withdrawn_fields` as content (W4). A row with neither values nor
  withdrawals is still refused.
- **Ack parsing:** `parse_sync_ack_v1` accepts the withdrawal outcome CEG
  returns (W4). An unknown outcome remains a refusal.
- **Flag off:** `withdrawn_fields` is never built.

### 4.5 Flag wiring

- **Setting:** `app/core/config.py` `Settings.l9_graph_retraction_enabled: bool = False`,
  read from env `L9_GRAPH_RETRACTION_ENABLED`.
- **Contract entry:** in `docs/contracts/config/env-contract.yaml`.
- **Read points:** read once per call, in three places:
  - `_classify_output` (§4.1);
  - the lineage write (§4.3);
  - the builder (§4.4).

## 5. Write set (exact)

| File | Symbols |
|---|---|
| `app/core/config.py` | `Settings.l9_graph_retraction_enabled` |
| `app/services/graph_return_channel.py` | `GraphReturnRetraction`, `_classify_output`, `classify_packet`, `GraphReturnChannel.submit` / `_retain`, `REJECT_RETRACTED` |
| `app/services/pg_store.py` | `GraphReturnTarget.finding_key`, `GraphRetraction` model, `record_graph_retractions`, `GraphSyncIntent.field_lineage` |
| `migrations/versions/0NN_graph_retraction.py` | the new table and two columns (additive, nullable) |
| `app/engines/handlers.py` (T4/C-13) | `field_lineage`, the converge commit that passes it to the intent |
| `app/engines/packet_router.py` (T4/C-13) | the node row builder (`withdrawn_fields`), `carries_row_values`, `parse_sync_ack_v1` withdrawal outcome |
| `app/services/side_effect_coordinator.py` | dispatch of `retraction` intents |
| `docs/contracts/data/graph_return_intake.md`, `graph_sync_intents.md`, `docs/contracts/config/env-contract.yaml` | rule, state and column additions |
| `tools/l9_enrichment_manifest.yaml` | C-13 stamps for `handlers.py` and `packet_router.py` |
| tests | §6 |

## 6. Tests (frozen before code)

| ID | Witness | Oracle |
|---|---|---|
| N17-T1 | **Flag off.** A packet with a Half A retraction output, plus the full A01-A05 graph-return suite and the sync contract suite. | Every intake answer, row, sync packet and ack is byte-identical to `db2cf4bb`. The retraction output is classified as today. No `withdrawn_fields` is ever built, and `field_lineage` is NULL. |
| N17-T2 | **Purely derived.** CEG seeds `a` (finding K), and a rule derives `b` from `a`. The converge syncs `b`. CEG then retracts K. | Exactly one `retraction` intent carries `withdrawn_fields: ["b"]`, with no value for `b`, `line_provenance: enriched`, and an advanced `sync_version`. The seeded target for K is `rejected(retracted)`. |
| N17-T3 | **Independent evidence (negative).** As T2, but the provider also returned `b` in a pass. Variant: `b` is also derivable from a second, unretracted finding K2. | No withdrawal of `b`; the value stays. |
| N17-T4 | **Stale version (negative).** The withdrawal row carries a `sync_version` older than CEG's stored one. | CEG answers `stale_sync_version`, the intent settles as today's stale path, and no value is re-sent. |
| N17-T5 | **Unknown `retracts_key` (negative).** | Recorded `no_match`, acknowledged; no row changes and no intent is created. |
| N17-T6 | **Replay.** The same retraction packet is delivered 3 times. | One `graph_retractions` row and one withdrawal intent. |
| N17-T7 | **G5.** For every withdrawal row in T2-T6. | No member's value is `null`. |
| N17-T8 | **Tenant.** A retraction naming another tenant. | `cross_tenant`; no row of either tenant changes. |
| N17-T9 | **Pending retained target.** A retraction arrives before any converge. | The target becomes `rejected(retracted)`, is never seeded, and no withdrawal follows (nothing was sent). |

Durable cases (T2-T6, T9) run on disposable PostgreSQL, like
`tests/integration/test_graph_return_store_pg.py`. Pure lineage cases run as
unit tests. A rail case (T2 through real Gate and CEG) is added only once CEG
M2-L3 is pinned.

## 7. Questions for the CTO

- **Q1:** Byte identity with the flag off: does it cover stored rows
  (`finding_key` and `field_lineage` columns written or not), or only the wire?
- **Q2:** The schema change is a migration plus two T4/C-13 files. Is that within
  N17's admission, or does it need a separate D-number?
- **Q3:** W1-W4 from CEG M2-L3 (§2).

## 8. As built (deltas from §4, all within the approved design)

- **Discriminator (W1).** A retraction is `op: retract`, not the presence of
  `retracts_key`, and `rule` and `reason` are required (§2.1).
- **Seed lineage without touching the controller.**
  - `graph_return_channel.SeedLineage` and `seed_lineage_scope` form a
    task-scoped capture.
  - A durable claim records each target's field and `finding_key`, and the
    settle records which targets were `seeded`.
  - `handlers` opens the scope around `run_convergence_loop` only when the
    flag is on. `convergence_controller.py` is unchanged.
- **`findings(F)`, stored as the keys every derivation needed.**
  - A rule needs all of its inputs, so one derivation needs the union of its
    inputs' findings.
  - A field derived more than once, or seeded as well as derived, needs only
    the intersection.
  - Provider evidence, an observation, or an input of unknown origin needs
    none.
  - Only withdrawable fields are stored, so the §4.3 decision is exactly
    `K in findings and not provider_evidence`.
- **Consumed targets.** A retracted consumed target also becomes
  `rejected(retracted)`, keeping its `outcome`, as the T2 oracle requires. A
  later assert of the same fact is then new again.
- **Q1 (flag off).**
  - `finding_key` and `field_lineage` are ORM-deferred and left out of every
    record and claim, so no flag-off statement names them.
  - `retraction` intents are held by recovery while the flag is off.
- **Never emitted (W2, W4).** A withdrawal naming an ungoverned field, on a
  non-enriched or single-writer row, without a durable `sync_version`, or
  with a malformed list is refused locally. Its version is the intent `seq`,
  which is above the source intent's.
- **Ack (W3).**
  - `withdrawals` and `not_applicable` entries are parsed only while the flag
    is on, and a malformed block never confirms.
  - A row with no field withdrawn settles as `not_applicable:<reasons>`,
    recorded and not a success.
- **Write set.** As §5, plus the new `app/engines/retraction_wire.py`,
  `migrations/versions/007_graph_retraction.py` and `CHANGELOG.md`.
- **Tests:**
  - `tests/unit/test_n17_retraction_emitter.py` (T1, T3, T7, T8, the W-negatives
    and the ack);
  - `tests/integration/test_n17_retraction_pg.py` (T2-T6, T8, T9, the Q1
    NULL-column proof, and the Q2 migration up, down and up);
  - `tests/contracts/tier2/test_n17_retraction_contract.py`.
- **Review on #541 (Codex), fixed:**
  - **In-flight converge.** A retraction recorded before a converge settles or
    commits is reconciled when that converge's intent is recorded, in the same
    transaction, against every recorded retraction of the findings its lineage
    names (`_reconcile_recorded_retractions`).
  - **Per-field resolution.** Each field is decided by its own latest write or
    withdrawal, not by the endpoint's newest intent (`_withdraw_findings`).
  - **Echo guard.** Settled history drops a withdrawn field, so a value derived
    again later is sent, not suppressed (`settled_graph_fields`, flag on only).
- **Residual risk.** The in-process fallback withdraws nothing.

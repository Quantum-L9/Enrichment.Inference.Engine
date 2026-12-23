# Data Contract: `graph_sync_intents`

> The durable graph obligation of a committed enrichment result
> (campaign EIE-CEG-GATE-COLLAB, slice A2).

| | |
|---|---|
| Table | `graph_sync_intents` |
| Model | `GraphSyncIntent` — `app/services/pg_store.py` |
| Migration | `migrations/versions/005_graph_sync_intents.py` (revision `005`, after `004`) |
| Writer | `pg_store.save_enrichment_result` inside `pg_store.graph_intent_scope(spec)`, called by `SideEffectCoordinator.commit_after_enrich` |
| Dispatcher | `SideEffectCoordinator._graph_leg` / `recover_graph_intents` → `PacketRouter.notify_graph_sync` → Gate `sync` → CEG |
| Visibility | Internal. No TransportPacket field, payload key, Gate action or domain-spec key carries any column. |
| Contract test | `tests/contracts/tier2/test_graph_sync_intent_contract.py` |

## Why it exists

A result EIE answers `completed` has a graph leg that is deferred past the
caller's deadline (`converge`) or may fail (CEG or Gate unavailable, ack lost).
Before this table the obligation lived only in a process-local dict, so a
restart lost it while the producer had already been told `completed`. The row
is written **in the result's own transaction**, so a committed result with its
graph leg requested always has its obligation, and a result that did not commit
leaves none.

## Columns

| Column | Type | Meaning |
|---|---|---|
| `id` | UUID PK | Row identity. |
| `seq` | BIGINT identity, unique | Insertion order; orders versions of one subject. |
| `tenant_id` | VARCHAR(128) | Tenant whose result this follows; must equal the result's tenant. |
| `effect_key` | VARCHAR(512) | Semantic operation key (`semantic_side_effect_key`): the caller's idempotency key, else the transport packet id, else the result digest. |
| `entity_id` | VARCHAR(256) | Entity the pinned fields were persisted for. |
| `node_label` | VARCHAR(128) NULL | Ontology node the endpoint is selected by. |
| `domain` | VARCHAR(128) NULL | Effective cartridge id at commit. |
| `endpoint` | VARCHAR(128) NULL | CEG sync endpoint (`entity_type`) resolved at commit, when one resolved. |
| `contract_digest` | VARCHAR(64) NULL | SHA-256 of the endpoint contract (entity type, id property, target node, typed row schema) the fields were admitted against. NULL when no contract resolved at commit; such a row is refused at dispatch (`refused:unpinned`), never sent. |
| `cartridge_revision` | VARCHAR(128) NULL | Reserved for the effective spec revision; not populated by A2. |
| `origin` | VARCHAR(32) | Workflow the obligation belongs to: `enrich`, `converge`, or (lane N17) `retraction`, a withdrawal. Recovery holds `converge` and `retraction` rows while `CONVERGE_GRAPH_SYNC_ENABLED` is off, and `retraction` rows while `L9_GRAPH_RETRACTION_ENABLED` is off. |
| `fields` | JSONB | Exactly the typed fields the leg sends (see *Field set and provenance*): in full mode each with its provenance property, in legacy mode the admitted values unlabelled; a `list<map>` stays a list of maps. |
| `enrichment_result_id` | UUID NULL | The `enrichment_results` row this obligation follows. |
| `state` | VARCHAR(32) | See *States*. |
| `attempts` / `max_attempts` | INTEGER | Claims so far; the ceiling (default 8). |
| `next_attempt_at` | TIMESTAMPTZ | Earliest next claim (backoff). |
| `lease_owner` / `lease_expires_at` | VARCHAR(128) / TIMESTAMPTZ NULL | Fencing token of the current claim (`<owner>#<token>`, new on every claim) and its lease. |
| `last_error` / `last_ack` | TEXT / JSONB NULL | Last failure reason; CEG's acknowledgment when acknowledged. An acknowledged or refused row whose transport retried inside its claim carries `retried_in_claim` here (rule 5). |
| `created_at`, `updated_at`, `resolved_at` | TIMESTAMPTZ | Lifecycle timestamps; `resolved_at` set on a terminal state. |
| `field_lineage` | JSONB NULL | Lane N17 (migration 007): per sent value, the CEG findings it needed. Written only while `L9_GRAPH_RETRACTION_ENABLED` is on; see *Withdrawal*. |
| `correlation_id` | TEXT NULL | Migration 010: `header.correlation_id` of the request the result answers, sent as the correlation id of every attempt and bound to its logs. NULL on a row written before the migration and on a request that carried none; Gate then sees a new id. |

**Migration 010 runs before the code that reads `correlation_id`.** That code
names the column on every intent read, claim and insert, so it fails on a
database without it. The earlier code never names it and runs unchanged against
the migrated table. Roll back in the opposite order: code first, then the
migration. `.l9/deployment.yaml` already migrates before the new container
starts (`migrations.mode: pre_start`).

Constraints: `uq_graph_sync_intents_tenant_key` UNIQUE (`tenant_id`, `effect_key`).
Indexes: `ix_graph_sync_intents_due` (`state`, `next_attempt_at`),
`ix_graph_sync_intents_subject` (`tenant_id`, `entity_id`, `endpoint`, `seq`).

## States

```text
pending ──claim──▶ dispatching ──ack──────────────▶ acknowledged
   ▲                   │ ├──refused───────────────▶ failed_terminal
   └──retry (backoff)──┘ └──retry, attempts spent─▶ failed_terminal (retry_exhausted)
pending ──newer version of the subject sent──────▶ superseded
dispatching, lease expired, attempts spent ──────▶ failed_terminal (retry_exhausted:lease_expired)
```

| State | Terminal | Meaning |
|---|---|---|
| `pending` | no | Due at `next_attempt_at`. |
| `dispatching` | no | Leased to `lease_owner` until `lease_expires_at`; an expired lease is claimable again. |
| `acknowledged` | yes | CEG confirmed the row (GRAPH_ACKNOWLEDGED, below). |
| `failed_terminal` | yes | Refused, or retries spent. Never reported as synced. |
| `superseded` | yes | A newer version of the same subject was already sent or acknowledged. |

## Rules

1. **Atomic with the result.** The intent is inserted before the result row in
   the same transaction. A second commit of the same operation — another
   worker, or this process after a restart — waits on the intent key, inserts
   nothing, raises `GraphIntentDuplicateError`, and rolls back whole: one
   result, one completion event, one obligation.
2. **Pinned input.** Every attempt and every replay sends the row's `fields`
   for its `tenant_id` / `entity_id` / `node_label`. The Gate idempotency key
   binds the row **and** the operation (`effect_key`): retries of one version
   reuse it; two versions producing the same row never share it, so Gate's
   cache cannot acknowledge a later version with an earlier one's answer. Past
   Gate's cache TTL a replay lands as CEG's `MERGE` on the same id.
3. **Pinned contract.** The digest covers the endpoint's entity type, id
   property, target node and typed row schema. When it differs from the
   tenant's current contract nothing is sent (`refused:contract_changed`); a
   row with no digest is never sent (`refused:unpinned`). The endpoint's
   `refnamespace` is not in the digest: the id is checked at every send
   against the namespace the tenant's spec declares then (*Ref namespace*),
   so an existing pin stays valid.
4. **Leases and fencing.** A claim is `FOR UPDATE SKIP LOCKED` and stamps a new
   fencing token; only that claim settles the row. A claim whose lease expired
   and was re-claimed -- by another worker or the same process -- settles
   nothing. Recovery claims one row at a time, immediately before sending it.
   Each claim is its own transaction holding a per-subject advisory lock
   (`pg_advisory_xact_lock`) until it commits, so two claims of one subject
   are serialised and the later one sees the earlier one's lease.
5. **Version order and the max-apply window.** A subject is the graph row
   written: tenant, entity and resolved endpoint. **At most one version of a
   subject is in flight.** A row is not claimed while an older row of its
   subject is `pending` or `dispatching`, nor once a newer row was **sent**
   (claimed at least once, in any state since); such an older `pending` row is
   `superseded`. A row is also not claimed while an older row of its subject is
   **uncertain** and was resolved less than the **max-apply window**
   (`GRAPH_MAX_APPLY_SECONDS`, 300 s) ago. Uncertain means sent and not settled
   by a single request that was acknowledged or definitively refused: a row
   claimed more than once (`attempts > 1`), one whose transport retried inside
   its claim (`last_error` carries `retried_in_claim`; `PacketRouter.route`
   makes up to two requests per claim), one that ended `retry_exhausted:*`, or
   one `superseded` after being sent. Its outcome is unknown, or one of its
   earlier requests may still be applied: a Gate timeout or 5xx means the graph
   "may or may not hold the row" (*Outcome classification*). The window bounds
   how long after its last attempt CEG may still apply such a request -- the
   Gate dispatch plus the worker's handling of one request -- and must be at
   least that bound. A newer version is sent only after it, so a late write of
   the uncertain version lands **before** the newer version, and the newer
   version is the last write. A single-request acknowledgment or definitive
   refusal (Gate 4xx, CEG `all_rejected` / `rows_rejected`) holds nothing: no
   request of it can land later. The newer version carries every field its
   converge selected, unsuppressed for any field an uncertain version carried
   (G4), so the correction is the field's full current value, not a delta.
   Version order and the window govern which row EIE sends and when; they rely
   on the declared window bounding CEG's application of a request, which EIE
   cannot verify. Rule 5 is therefore a latency optimisation where rule 6
   applies, and the sole ordering mechanism for an endpoint that does not
   declare `sync_version`. It holds for every subject, whether or not any field
   declares provenance.
6. **Monotonic version.** An endpoint that declares the row property
   `sync_version` (`integer`) receives on every row the intent's `seq`: a
   per-subject strictly increasing integer, since a subject's versions are
   ordered by `seq` (rule 5). Every request of one version -- a transport retry,
   a re-claim, a replay -- carries the same number, and it is part of the row
   the idempotency key binds (rule 2). EIE never sends a lower `sync_version`
   for a subject after a higher one was sent: an older row is never claimed once
   a newer one was sent (rule 5). CEG applies a row only when its `sync_version`
   is greater than or equal to the one it stores for the subject: equal is an
   idempotent replay and changes no value; lower is stale -- refused, logged,
   and acknowledged as stale, which is neither an error nor retryable. Under a
   versioned result (`ack_schema: l9.ceg.sync-ack/v1`, below) a row CEG lists
   `stale` is settled `failed_terminal` with `stale:stale_sync_version`: not
   retried, and never a confirmation, so the echo guard (G4) never counts it as
   stored. Without `ack_schema` the answer is classified as before. **Rule 6
   alone guarantees that the last applied write of a subject is its newest
   version, whatever the timing**; rule 5 only keeps a newer version from
   being overwritten and then corrected later. `sync_version` is transport
   metadata: never a value field, never selected, shaped, echo-guarded or
   pinned in `fields`, and a value a converge produced under that name is
   replaced. A process with no durable store (rule 8) has no `seq` and sends no
   `sync_version`. An endpoint that does not declare it keeps today's behaviour:
   rule 5 only (legacy).
7. **Bounded retries.** Retryable outcomes back off 2 s doubling to 300 s; at
   `max_attempts` the row is `failed_terminal` with `retry_exhausted:*`.
8. **Ownership before sending.** A store that cannot confirm a claim sends
   nothing for the key; recovery sends it. Only a process with no durable store
   configured sends unclaimed. A CEG answer the row did not record (lease lost,
   store error) leaves the key pending. A configured store with **no intent
   row** for the key sends nothing and ends the leg terminal
   (`graph_sync:no_durable_intent`): the row is written in the result's own
   transaction, so its absence means the result never committed (an optional
   persist failed) or the obligation was removed, and recovery, which claims
   only existing rows, can never resolve it.
9. **Verified replay.** An idempotent replay attaches its intent to the stored
   result only when it carries the same entity and committed fields and every
   graph field it pins equals the stored result's value for that field (a
   shaped or absent graph field cannot be verified). A replay of an operation
   whose intent already exists is its duplicate, checked first. A replay
   carrying anything else raises `GraphIntentReplayMismatchError`: it is a
   failed persistence for that call (refused when durability is required),
   never a duplicate and never `completed`.
10. **Recovery.** `SideEffectCoordinator.recover_graph_intents` claims due rows
   and replays them; startup registration runs it every 30 s in-process, so a
   restarted idle node recovers without traffic.

## Field set and provenance

Operator ruling 2026-11-24 (revision of the #351 rule "observed / request values
never reach the graph"): **a converge graph sync carries both admitted
(enriched) values and consumer-observed values** for every field the effective
spec declares on the resolved sync endpoint's row contract, childsync
`list<map>` fields included. Before this ruling `fields` held admitted values
only. Response admission is unchanged: an observed value is still never
admitted into a response's `fields` (`docs/contracts/converge/response.v2.md`
§3). This section governs only what the graph leg sends.

Each declared row field `F` syncs in one of two modes, decided by whether the
endpoint declares `F`'s provenance property (`F_provenance`, or the item
`provenance` of a childsync `list<map>`). CEG packs are published by
operators independently of EIE releases, so an endpoint that has not declared
provenance keeps today's behaviour exactly:

| Mode | When | What syncs for `F` |
|---|---|---|
| **Legacy** | `F`'s provenance property is not declared | Only the admitted (enriched) value, exactly as before this ruling (`handlers.admitted_fields`), with no provenance property. Unlabelled means enriched by contract. G2–G4 do not apply; G5 holds as before. |
| **Full** | `F`'s provenance property is declared | The observed or the enriched value, each with its provenance property, under G1–G6 below. |

An observed value **never** syncs to a field whose provenance property is not
declared. The guardrails of full mode are applied per declared row field `F`,
in this order:

| Guardrail | Rule |
|---|---|
| **G1 Provenance** | Every field sent in full mode carries its provenance, `observed` or `enriched`, as a **declared spec property**, by the convention of `docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md` *Sync provenance*: a row field `F` is accompanied by its companion property `F_provenance`; every item of a childsync `list<map>` carries the item property `provenance`. An observed value is never labelled `enriched`, and never sent unlabelled. |
| **G2 Precedence within one converge** | Candidates first exclude any value that originated from a CEG `graph-inference-result` (evidence source type `graph`; see G4). Of the rest, an admitted value (`inferred` or `external_claim`, `admitted: true`) is sent as `enriched` and wins over an observed value of the same field. Otherwise the consumer's observed value for `F` (the request entity, or a v2 observation) is sent as `observed` -- including when the only admitted value was graph-origin and so excluded. A conflicting set of observations sends nothing for `F`. |
| **G3 Precedence over time** | Enforced by CEG, not EIE: in the graph a later `observed` value replaces an `enriched` one, and an `enriched` value never overwrites an `observed` one. An enriched value CEG displaces is not lost: it remains EIE evidence (`enrichment_results`, `field_evidence`). |
| **G4 Echo guard** | `F` is not sent only when both hold: (1) the subject's (tenant, entity, endpoint) most recent intent carrying `F` is `acknowledged` with the same value and provenance, and (2) every intent of the subject carrying `F` that was ever sent (claimed at least once) ended `acknowledged`. An acknowledgment is not proof of the graph state while any sent intent's outcome is unknown: an intent that was sent and ended `failed_terminal` or `superseded` may still be applied by CEG later (Gate: after a transport failure the graph "may or may not hold the row"), even after a newer acknowledgment, so `F` is then always resent to reconcile, and rule 5 sends that resend only after the uncertain intent's max-apply window, so it is the last write. `F` is always sent while an intent carrying `F` is `pending` or `dispatching`. A value that originated from a CEG `graph-inference-result` (evidence source type `graph`) is never sent (excluded before G2). A field set left empty sends no row and records no intent. |
| **G5 No clears** | A `null` or missing observed value is never sent, so it never deletes a graph property; the same holds for admitted values. |
| **G6 Domain-agnostic** | The field set is keyed only on the endpoint's declared row properties and its `childsync` entries. No field name, node label or cartridge is known to the code that builds it. |

**Opt-out of the observed fallback: `syncobserved: false`.** Operator decision
D1 (campaign LAST-MILE-MATCHING-2026-11-30): some fields have two writers,
because both the consumer and EIE write them to CEG (PlasticOS buyer lines, for
example). For such a field, EIE sending the consumer's observed value back would
only echo the consumer's own write. A full-mode field whose property declaration
carries `syncobserved: false` therefore has no observed fallback in G2. If an
admitted value exists and is not graph-origin, it is sent as `enriched`.
Otherwise nothing is sent for `F`: no value and no provenance. G1, G4, G5 and
the graph-origin and conflict exclusions are unchanged. The default is `true`
when the key is absent. The check fails closed: only an absent key or a literal
boolean `true` keeps the observed fallback, and any other value, including a
malformed `"false"` or `0`, opts the field out. The key
affects only full-mode fields. A legacy field is byte-identical either way,
since it never carries an observed value. With no row schema at all, the
selection is still exactly the admitted fields. The key is read from the
declaration only (G6). It is EIE-only: it is not part of the typed shape that
the compatibility contract compares with CEG (`spec_types.shape`).

**Row line provenance: `line_provenance`.** CEG's FROZEN two-writer contract v1
(operator decision D1, campaign LAST-MILE-MATCHING-2026-11-30: the consumer and
EIE both write buyer lines to CEG). An endpoint may declare the row property
`line_provenance` (`enum` `[observed, enriched]`): the provenance of the row's
line items as a whole. It is row metadata, never a value field, like
`sync_version`: a value of that name is never selected, admitted or observed, as
data. When it is declared:

- every row EIE sends that carries a declared value carries
  `line_provenance: enriched`, whichever fields it holds, with or without a
  childsync field. Keys the endpoint does not declare never reach the wire, so
  EIE drops them before the echo guard; they do not count. CEG attests EIE's node as
  `enriched` and refuses the whole row when it is absent
  (`line_provenance_absent`). A field set with no value field is still empty and
  sends no row: the property alone is not a row.
- every item-provenance full-mode field (a `map` or `list<map>` declaring item
  `provenance`) has no observed fallback in G2, exactly as under
  `syncobserved: false`: only an admitted, non-graph-origin value is sent, as
  `enriched`. Every item's `provenance` therefore equals the row's
  `line_provenance`. CEG refuses the whole row when they differ
  (`line_provenance_mismatch`). A line of such a field with a childsync
  `edgeidentity` that equals, identity and value, a line the request entity
  itself carried is the consumer's `observed` echo and is not sent; when every
  line is an echo the field is omitted, never sent as `[]`; an admitted `[]`
  removes no echo and is still sent as `[]` (lane L5-C-F1,
  `handlers._without_echoed_lines`).
- G4 never suppresses `line_provenance` while the row still carries a value,
  and never treats it as a field's companion: a declared scalar whose companion
  would be `line_provenance` syncs in legacy mode, and an item-provenance field
  named `line` has no row companion. A row whose every value field is
  suppressed sends nothing.

**Cutover order.** `line_provenance` changes what both sides accept, so it is
rolled out in this order (the campaign master tracks the actual rollout):

1. The CEG pack declaring `line_provenance` is live before any EIE spec revision
   that declares it is published. Otherwise CEG's declared projection drops or
   refuses the property.
   Before that EIE revision publishes, drain the affected endpoints'
   outstanding intents (`pending` or `dispatching`). The revision changes the
   typed row schema, so an intent still pinned to the old contract settles as
   `failed_terminal` (`refused:contract_changed`, rule 3) and is not resent
   until a later converge of that subject records a new one.
2. CEG's `sync_writer_scoped_line_delete_enabled` is switched on only after both
   writers send `line_provenance`.
3. EIE rows whose endpoint does not declare `line_provenance` are unchanged
   throughout.

Scalar `F_provenance` companions are unchanged: a scalar may still sync
`observed`. `sync_version` (rule 6) is unchanged. Undeclared, the field set is
byte-identical to before. The key is read from the declaration only (G6).

**Graph-only fields: `graphonly: true` and `graph_only_targets`.** Lane L10-a
(campaign LAST-MILE-11-30-26). A property whose declaration carries
`graphonly: true` is never CRM-mapped, so a v1 request's `schema` does not name
it and the response cut (`restrict_fields_to_schema`) drops it from the answer.
When the run's toggle is ON (`EnrichRequest.graph_only_targets_enabled()`), the
admitted, non-null value the loop produced for such a field is captured before
that cut and added to the admitted input of the field set, so it is sent
labelled `enriched` (unlabelled in legacy mode, which means enriched). Only a
name the resolved endpoint's own `targetnode` declares `graphonly: true` is
captured: another node's marker never admits a value into this row, and
nothing is captured unless the label the intent's contract is pinned with
(`node_label`, else `object_type`) resolves that same endpoint node. The
answer is unchanged. When the toggle is OFF, or absent, every graph-only name is
removed from the admitted input and nothing is sent for it. In both modes a
graph-only name is removed from the observed input: an observed value is never
sent for a graph-only field, whatever `syncobserved` says. A value that
originated from a CEG `graph-inference-result` is never captured (G4: no echo).
Null, unadmitted and abstained values never pass (G5). Converge v2 behaves the
same: the loop hands back the admitted values its own cut to the targets
removes (only for a completed answer, judged on the final state as the field
evidence is, so a value a later pass admitted counts even if an earlier pass
withheld it; never an observed name), and
they are captured exactly as on v1, while the v2 answer and its field evidence
are unchanged. Rule 9 applies
unchanged: a pinned graph-only value is absent from the stored result's
committed `fields`, so its replay is a `GraphIntentReplayMismatchError` (fails
closed). Fields without the marker, and domains without any, are byte-identical
to before.

Rule 9 (*Verified replay*) is unchanged: a replay is verified against the
stored result's committed `fields`. The stored result holds admitted values
only, so a pinned observed field or provenance property is absent from it and
cannot be verified: such a replay is a `GraphIntentReplayMismatchError` and
attaches no intent (fails closed).

### Confidence companions (`X_confidence`, CEG addendum A2 (b))

Lane L10-c. CEG addendum A2 (b) defines an optional companion `X_confidence`
for any enriched value X, declared or not: a finite number with
`0.0 <= v <= 1.0`. CEG refuses the whole row with `confidence_invalid` when one
is not.

- **Who sets it.** Only the labeller (`sync_field_set.label`, called by
  `handlers.converge_graph_fields`). Each scalar full-mode field labelled
  `enriched` for which the run captured a consensus field score (*Converge v1
  and v2* below) gets `X_confidence` set to that score as a float. An
  `X_confidence` already present beside X in the field set never passes
  through: the labeller's value replaces it, or it is dropped when there is no
  score.
- **Never.** On an `observed` value, on a legacy (unlabelled) value, on a
  childsync container (`map` / `list<map>`), or without a captured consensus
  field score. A confidence is never fabricated and never clamped.
- **Converge v1 and v2.** One source on both contracts (ruling M-XCONF; v1
  lane L10-c2, v2 lane L10-c3): on a completed run the loop hands the graph
  leg, for each admitted field whose tracked value is the admitted value being
  sent and came from a provider (consensus) pass, EIE's consensus field score
  for that field: the pass's `feature_vector.per_field_confidence`
  (`consensus_engine._field_score`), bounded 0.0–1.0 and **uncalibrated**, as
  the pass carried it. It is not a confidence a provider stated per field:
  provider replies state only an overall `confidence`. A2 (b) requires only a
  finite float in [0.0, 1.0] for an enriched value; an invalid one is still
  omitted and logged like any other. On v2 the graph leg does not read the
  `field_evidence` confidence, which stays the answer's normalised effective
  confidence, and drops a score for a field whose evidence is present and not
  admitted. An admitted graph-only value that the v2 cut to the request schema
  removes (lane L10-a2) gets its score as on v1, which reads the uncut answer.
  An inferred value, a graph-seeded value, a field the pass carried no score
  for, or a tracked value that differs gets no companion. The overall response
  `confidence` is never used per field, a failed or degraded run passes none,
  and the v1 and v2 answers themselves are unchanged. Known limit, until CEG
  lane `l-a2-conf-stale` merges (ruling M-XCONF-2): when a later enriched write
  changes or re-writes X without a companion, CEG's partial merge keeps the
  earlier stored `X_confidence`. That lane makes CEG remove it; EIE and the wire
  do not change, and EIE sends no clear marker.
- **Invalid evidence.** A confidence that is out of range, not finite or not a
  number is omitted and logged (`sync_confidence_companion_omitted`), and the
  row is still sent with its value.
- **Projection.** `project_graph_sync_row` keeps `X_confidence`, whether or not
  the domain spec declares it, only when X is a scalar in the same row labelled
  `enriched` (`X_provenance`) and the value is valid. Any other
  `*_confidence` of a declared X is dropped.
- **Echo guard (G4).** An enriched field X is suppressed only when its value,
  `X_provenance` and companion state all match the settled history; a
  suppressed field's companion is dropped with it. The companion state is
  `X_confidence` present with an equal value, or absent on both sides
  ("settled present, current absent" and the reverse both resend). Lane L10-c4
  (M-L10C4-C, M-XCONF-2): CEG clears a stored `X_confidence` when an enriched
  write re-sends X without one, so EIE derives the graph's companion state from
  its own acknowledged writes. `handlers.converge_graph_fields` records on the
  guarded field set, right after the guard (`sync_field_set.record_companion_state`),
  under `eie:companion_state`, the companion of every enriched scalar value
  field it carries (the value, or null for "sent without one");
  `project_graph_sync_row` skips that record like the extension attestation, so
  it never reaches the wire and is never reported as an undeclared field dropped. An acknowledged intent settles that
  state for its fields; an intent without the record (written before L10-c4)
  leaves it unknown, and an unknown state, an unreadable history or an
  unacknowledged write always resends.

### Extension keys (undeclared enriched values, CEG addendum A2 (a))

Lane L10-b. CEG addendum A2 (a) captures an undeclared key that travels flat
on an *enriched* row as `xenr_<name>`, drops one on an observed row, and never
captures a key that matches a declared property. It refuses the whole row with
`extension_property_rejected` when the row's undeclared keys break the bounds:
more than 32 keys, a value over 4 KiB, a bad name, or a non-scalar value.

- **When.** Only when the run's effective graph-only toggle is ON
  (`EnrichRequest.graph_only_targets_enabled`). With it OFF the field set
  carries no extension key, so the row carries none, and CEG's captured values
  are left untouched (A2 *Omission*).
- **What.** An admitted, non-null scalar value of a name the endpoint does not
  declare (nor its `X_provenance` or `X_confidence`). Never an observation,
  never a value CEG seeded (G4), never a declared name.
- **Who labels it.** `handlers.converge_graph_fields` passes each one to the
  labeller (`sync_field_set.label`), which marks it `X_provenance: enriched`
  in the durable field set and is its only `X_confidence` source, under the
  same rule as *Confidence companions*. The mark is EIE's own: it is never sent.
  The labeller is the only source of every EIE companion (`X_provenance`,
  `X_confidence`, `line_provenance`) on every path into a sync payload. An
  input value of such a name (a provider may fill it, a request schema may
  name it, a consumer may send it) is dropped when its base X is present or
  declared (`handlers._without_companion_values`): on converge v1 and v2 from
  the admitted values and the consumer-observed values before selection; on
  the `enrich` action, which syncs the provider's raw `fields` and has no
  labeller, from those fields (`handlers._unlabelled_graph_fields`), so an
  `enrich` row carries no provenance or confidence. None can then mark X as an
  extension key with the toggle OFF, with an unreadable history, or after CEG
  refused X.
- **Attestation.** The labeller also records the extension names it marked in
  the durable field set under `eie:extension_keys`
  (`packet_router.EXTENSION_ATTESTATION`), a name no A2 key or declared value
  can have; every input value of that name is dropped as above, and it is
  never sent. Wherever a wire row is built from a field set, live or replayed
  by the durable recovery loop, and wherever the extension history is read
  (`pg_store.pending_extension_values`), a mark counts only for an attested
  name (`packet_router.extension_keys`). A stored intent no labeller wrote (an
  `enrich` intent, or any intent stored before this lane) therefore yields no
  extension key and no pending value.
- **Bounds before sending.** A value or name outside A2's bounds
  (`packet_router.extension_key_defect`: `non_scalar`, `value_too_large`,
  `bad_name`) is logged (`graph_sync_extension_key_rejected`) and never sent,
  so it cannot refuse the row. EIE sends only lower snake case names of at most
  64 characters, never `xenr_*`, `*_provenance`, `*_confidence`,
  `sync_version` or `line_provenance`. At most 32 undeclared keys go on one
  row, counting the L10-c companions of declared values and each key's own
  `X_confidence`; keys are taken in name order and the rest are logged
  (`graph_sync_extension_keys_over_bound`) and not sent.
- **CEG support.** `project_graph_sync_row` sends extension keys only once EIE
  has seen a well-formed `ack_extensions: "l9.ceg.sync-ack/v1.1"` block from
  CEG for the tenant (in an answer this process received, or in a recorded
  `last_ack`), and only on a row that carries `line_provenance: enriched` or a
  declared value labelled `enriched`. The newest well-formed versioned answer
  decides: one without `ack_extensions` (a CEG rolled back to v1) turns
  extension egress off again, and the keys stay pending. An answer whose
  extension block is malformed or of an unknown version changes nothing. Once
  a live answer has decided support in a process, the durable record (which
  holds acknowledged answers only) is not consulted again by it.
- **Echo guard (G4).** When the guard suppressed every declared enriched value
  of a field set that carries extension keys, the unguarded field set is sent
  instead, so the row stays enriched and the keys can be captured.
- **Refused rows.** A row CEG refused with `extension_property_rejected` does
  not say which key broke its bounds, so none of the extension keys that row
  carried is sent again (logged as `graph_sync_extension_key_rejected`, reason
  `refused_by_ceg`) until CEG reports it captured. The refusal is read from the
  intent's `last_error` (`refused:extension_property_rejected`), and the keys
  it carried by projecting the refused field set again: a key held back over
  the 32-key bound was not sent and stays pending.
- **Retention, no loss.** Until then the keys stay in the intent's pinned
  `fields`; the run logs `graph_sync_extension_unsupported`. An extension key
  is pending until an answer that settles the entity's row lists it (as `X` or
  `xenr_X`) in `extensions.captured` (`pg_store.pending_extension_values`).
  The next sync of the same subject with the toggle ON carries every pending
  key; the current run's value wins and its confidence moves with it. A value
  CEG last captured unchanged (same value, same confidence) is not sent again
  (A2 *Omission*), so it never takes a pending key's place under the bound.
  When a configured store cannot be read, which keys CEG refused is unknown,
  so the run sends no extension key (its declared values still go) and logs
  `handlers.graph_extension_history_unavailable`. Lane L10-b2: the run's
  extension values (the candidates of an empty history, within A2's bounds)
  are held in the same field set the durable intent pins, under
  `eie:extension_held` (`packet_router.EXTENSION_HELD`, `{X: {X: value,
  X_confidence: c}}`), logged as `graph_sync_extension_values_held`. That is the
  intent's own write: if it fails, the intent fails as a whole under the
  graph-sync failure rules, so no state records the intent without its held
  values. The record is never sent; `pg_store.extension_history` reads each
  held value as pending, so the next sync of the subject that can read the
  history sends it under the normal rules.

**EIE sender-side rules, stricter than A2 (not changes to it).** A2 publishes
no name pattern and does not say whether `X_confidence` companions count toward
its 32-key bound. EIE sends only names in lower snake case of at most 64
characters, and counts every `X_confidence` companion (of a declared value or
of an extension key) toward the 32-key bound. Both rules can only withhold a
key; neither lets EIE send a row CEG would refuse whole.

**Line items (lane L10-b2).** A2 also captures undeclared keys flat on a keyed
line item (a childsync with `edgeidentity`) of an enriched row. With the
toggle ON, `handlers.converge_graph_fields` attests, per declared line field,
the undeclared keys its items labelled `enriched` carry
(`eie:line_extension_keys`, `packet_router.LINE_EXTENSION_ATTESTATION`; never
an observed item, a declared item property, a companion name, a null, a key or
value outside A2's bounds (`extension_key_defect`, as for rows), or a key last
sent on a row CEG refused). `project_graph_sync_row` puts an attested key
on its item only once CEG support is seen and the row carries
`line_provenance: enriched`; A2's bounds apply per item (at most 32 undeclared
keys including companions, scalar, at most 4 KiB, EIE's name rule) and an
offending key is dropped and logged, never the item, so a line item never makes
CEG refuse its row. An item without its edge identity is dropped whole, so none
of its keys is sent or reported. A line-item key carries no `X_confidence`:
the labeller labels none, and a provider's nested `<key>_confidence` is never
trusted. Keys are reported as `<field>[].<key>` (as CEG's ack names them):
sent, pending, over the bound or rejected, in the same logs as row keys, and a
refused row quarantines the item keys it carried exactly like row keys.
Retention is per item, identified by its field and edge identity value
(`pg_store.extension_history`: `item_pending`, `item_captured`): a key is
captured once an answer that settles the row reports `<field>[].<key>` for an
intent that sent it on that very item (the projection records each item's sent
key as `<field>[<identity>].<key>`, so a sibling item's capture never settles a
key the 32-key bound withheld); until then its latest value is pending. As
for rows, a key CEG captured with the value the item still carries is not sent
again: `handlers.converge_graph_fields` names it in `eie:line_extension_settled`
(`packet_router.LINE_EXTENSION_SETTLED`, `<field>[<identity>].<key>`; never on
the wire), the projection leaves it off the item, and it spends none of the
32-key budget, so a key the bound withheld is sent once its siblings are
captured. CEG merges line-edge properties (`SET rel +=`), so the captured value
stays; a changed value is not settled and is sent. Aggregate names are matched
from the attested `(field, key)` pairs, never by substring, so an edge identity
may contain `[].`. A line list CEG applied (an answer that settles the row)
removes the edges it no longer names, so EIE forgets the captures of items it
omits and a recreated edge is sent its values again; a list the intent did not
carry removes nothing. A pending value
rejoins the item with the same edge identity in the next run's list when that
item does not carry the key itself; an item absent from the next list keeps it
pending (a line list is never extended, since a writer-scoped list removes the
writer's other lines). While an item carries a key CEG has not captured, or has
a pending value for a key it no longer carries, a line field the echo guard
suppressed is restored from the unguarded field set. With
an unreadable history the item keys are held, not attested
(`eie:line_extension_held`), and read back as pending; a line field the echo
guard suppressed whose items carry a held key is kept in that intent, so the
held value is not lost. As for rows, only keys
within A2's bounds are attested or held, and a pending item value whose key the
item now declares, or that is outside A2's bounds, is dropped: it never
rejoins an item and never restores a guarded line.

**Values the request schema cut (lane L10-b2).** With the toggle ON, every
admitted, non-null value outside the request schema is captured before the cut
in `_run_canonical_converge` (v1 from the uncut result; v2 from what the loop's
own cut removed, `convergence_controller._capture_cut`, which never includes an
observed name), and the undeclared scalars among them (not declared by the
endpoint, not seeded by CEG) join the extension candidates only, never the
selection. The v1 and v2 answers are cut exactly as before: a cut value never
appears in them, and an undeclared field the request schema names stays in the
answer as before.

## Outcome classification (`PacketRouter.notify_graph_sync(on_outcome=…)`)

| Outcome | Settles as | Cause |
|---|---|---|
| ACKNOWLEDGED | `acknowledged` | GRAPH_ACKNOWLEDGED: `status == "success"`, `entity_type` is the endpoint, `synced_count == len(batch)`, `rejected_count` absent or 0 (A1 F-A1-01). A node ack carries no created/replayed counts. |
| REFUSED | `failed_terminal` | `no_contract`, `contract_changed`, `unpinned`, `row_type` (value off its declared type; nothing sent), `id_outside_ref_namespace` (the id is not a graph ref in the endpoint's declared `refnamespace`; the row is never sent, *Ref namespace*), `all_rejected` naming this endpoint with `synced_count == 0`, `rows_rejected` (a success answer for this endpoint with `rejected_count` > 0, F-A1-01), or a Gate 4xx other than 401, 403, 404, 408 and 429 (*Gate refusals*). |
| RETRYABLE | `pending` (backoff) | Gate unreachable, timeout, 5xx, 408 or 429; a worker `failure` packet; an answer that does not confirm this row. |
| DEFERRED | `deferred` | Gate 401, 403 or 404 (*Gate refusals*); the tenant's two-writer contract is not live (*Two-writer guard*). |

### Gate refusals (`gate_refused:<status>[:<code>]`)

Gate refuses a packet before CEG sees it. What becomes of the row is read from
the SDK's typed error only (`GateHTTPError.retryable`, `.status_code`, `.code`):

| Gate answer | Outcome | Why |
|---|---|---|
| 408, 429 | RETRYABLE | The SDK marks it retryable: Gate or CEG was busy. The durable backoff retries it; the transport never does inside a claim (`_retry_allowed`). |
| 401, 403, 404 | DEFERRED | EIE's authority or the route is missing, not the row wrong: an operator restores it. No attempt is spent. |
| any other 4xx | REFUSED | The same pinned packet is refused the same way. |

The outcome reason, and so `last_error`, names Gate's status and, when Gate
gave one, its code (control characters escaped).

**Release.** A held row follows every rule of the state `deferred` below: it
holds newer versions of its subject, is bounded per tenant, survives a restart,
and its tenant is re-probed on the same backoff. Its release condition is its
own. It returns to `pending` once Gate lets the tenant's re-probe through to CEG
(`PacketRouter.gate_admits`: any answer CEG gave, a `failure` packet included; a
timeout proves nothing), or when the tenant is live. While the tenant is not
live only the rows held on a Gate refusal are released
(`release_deferred_graph_intents(gate_refused_only=True)`); a
`contract_unproven` row still waits for the two-writer contract. A released row
passes the two-writer guard again before it is sent.

### Ref namespace (`id_outside_ref_namespace`)

A node sync endpoint may declare `refnamespace` (`sync.endpoints[].refnamespace`;
PlasticOS: `res.partner` on `/v1/sync/facilities`). Its rows' ids are then graph
refs `<namespace>:<id>`. CEG refuses any other id on that endpoint every time
(pack 1.7.0; `engine/sync/generator.py` `_ref_defect`), and answers a generic
`ValidationError` failure packet. EIE reads no worker class name for it (GAR
A5), so before this check the intent was retried to its attempt bound.

`notify_graph_sync` applies CEG's rule (`packet_router.graph_ref_defect`) to
the id of the row it is about to send. It is the one send of an entity row, so
no path reaches Gate with such an id. A graph ref is:

- a string,
- of at most 256 characters (`GRAPH_REF_MAX_LENGTH`),
- that starts with `<namespace>:`,
- with a non-empty remainder,
- and no whitespace character anywhere.

An id that is not one refuses the row: it is never sent, and the outcome is
REFUSED, reason `id_outside_ref_namespace`, logged as
`graph_sync_refused_id_namespace` with the namespace and the rule (the defect
never repeats the id). The intent settles `failed_terminal` and is not retried.
The row was not sent, so the tenant's two-writer liveness is not re-decided.

**Order.** The refusals that precede the send keep their place and their
reasons: `row_type` (an id that is not a string is refused there when the id
is declared `string`), `identity_only_row`, and the two-writer guard. For an
unproven tenant the probe is still sent, and an intent that would lose a
shared field is still deferred (`contract_unproven`), whatever its id; its
replay, once the tenant is live, is refused here before the row is sent.

An endpoint that declares no `refnamespace` is unconstrained, as in CEG. Only
a non-empty string is a declaration; publication refuses any other value
(`domain_spec_schema._sync_mapping`). The id is passed through unchanged: EIE
never adds or rewrites a namespace, so the caller sends the graph ref as the
entity id (`docs/contracts/converge/v1.md`: `entity.id` is `res.partner:<n>`).
The endpoint's `refnamespace` is not in the pinned contract digest (rule 3).

### Versioned sync result (`l9.ceg.sync-ack/v1`, CEG two-writer contract v1, FROZEN)

When CEG's answer carries `ack_schema`, `notify_graph_sync` classifies the sent
row from it (`packet_router.sync_ack_row_outcome`). `status`, `entity_type`,
`synced_count`, `stale_count` and `rejected_count` keep their meaning; the block
adds `rows` (one entry per row that is not a plain success, at most 100:
`id` = the row's `idproperty` value, `outcome` `refused` | `stale`, `reason`,
`stored_version`, `incoming_version`), `rows_truncated` (bool) and `lines`
(`upserted`, `removed_stale`, `retained_foreign`, `retained_legacy`,
`unkeyed_skipped`: informational, logged, never interpreted).

| Answer for the sent row | Outcome | Reason | Settles as |
|---|---|---|---|
| block not well formed (another schema, a top-level member A3 does not permit (below), bad `rows`/`rows_truncated`/`lines`, unknown outcome, a `refused` reason that is not a non-empty string, a `stale` reason other than `stale_sync_version`, non-int version, duplicate id, > 100 rows) | RETRYABLE | `ack_malformed` | `pending` -- never a confirmation |
| `entity_type` is not the endpoint | RETRYABLE | `unacknowledged` | `pending` |
| any row refused `writer_node_unmapped` | REFUSED | `refused:writer_node_unmapped` | `failed_terminal`; every row of that sync; logged as error `graph_sync_writer_node_unmapped` naming the CEG deployment-config fix |
| listed `refused` with any non-empty string reason: the v1 reasons (`line_provenance_absent`, `line_provenance_invalid`, `line_provenance_mismatch`, `item_provenance_absent`, `line_id_absent`, `node_provenance_not_observed`, `line_provenance_not_permitted_for_node`), the A2 reasons (`extension_property_rejected`, `confidence_invalid`), or a reason EIE does not know (A2: an unknown reason is a refusal; logged verbatim as `ceg_reason` with `reason_known: false`) | REFUSED | `refused:<reason>` | `failed_terminal`: the row must be fixed and resent, never retried as-is (`graph_sync_row_refused`) |
| listed `stale` (`stale_sync_version`) | REFUSED | `stale:stale_sync_version` | `failed_terminal`: a newer own write is stored; dropped, not retried, not confirmed (`graph_sync_row_stale`) |
| not listed, `rows_truncated: true` | RETRYABLE | `ack_rows_truncated` | `pending`: its outcome is unknown, never assumed confirmed |
| not listed, list complete, GRAPH_ACKNOWLEDGED with `synced_count` = rows sent - rows listed | ACKNOWLEDGED | `acknowledged` | `acknowledged` |
| not listed, list complete, counts do not confirm it | RETRYABLE | `unacknowledged` | `pending` |

**Extensions (`l9.ceg.sync-ack/v1.1`, CEG addendum A2).** `ack_schema` stays
`l9.ceg.sync-ack/v1`; A2 adds `ack_extensions: "l9.ceg.sync-ack/v1.1"` and
`extensions: {captured: {<key>: <count>}, rejected_rows: <int>}`
(`packet_router.parse_sync_ack_v1`, `SyncAckExtensions`). A well-formed block
is logged (`graph_sync_ack_extensions`) and its captured key names are exposed
to the caller as `GraphSyncOutcome.captured_keys` (sorted;
`sync_ack_captured_keys`): evidence that CEG supports extension capture for
the domain, not acted on here. A malformed block (another `ack_extensions`
value, `extensions` or `captured` not a mapping, an empty key, a count or
`rejected_rows` that is not a non-negative int) is logged
(`graph_sync_ack_extensions_malformed`), exposes no keys and never changes the
row classification above. Without `ack_extensions` the result is the v1 one.

**Top-level members (CEG addendum A3).** A versioned answer may carry only
`ack_schema`, `rows`, `rows_truncated` and `lines` (`SYNC_ACK_CORE_MEMBERS`);
the legacy summary members `status`, `entity_type`, `synced_count`,
`stale_count`, `undeclared_properties`, `unmatched_count` and `rejected_count`
(`SYNC_ACK_LEGACY_SUMMARY_MEMBERS`); and the A2 member names `ack_extensions`
and `extensions` (`SYNC_ACK_EXTENSION_MEMBERS`), whatever their values (their
values keep the handling above: an unknown version or a malformed block is
logged and ignored). Any other top-level member makes the block malformed: it
never confirms a row, and the row stays RETRYABLE `ack_malformed`. This
decides only which members are permitted; row classification is unchanged
(the table above still reads `entity_type` and, for a row the ack does not
list, the success summary `status`, `synced_count` and `rejected_count`).
`packet_id` is not a CEG member: `PacketRouter.route` annotates every routed
answer with the transport header's `packet_id`, so it is exempt. A result
without `ack_schema` is not a two-writer ack and is classified by `status`,
including the refused batch `{status: "all_rejected", entity_type,
synced_count: 0, rejected_count}` (`all_rejected`).

An answer without `ack_schema` is classified exactly as in the table above it
(CEG flag `sync_writer_scoped_line_delete_enabled` defaults off).

**Echo guard input.** `pg_store.graph_sync_settled_fields` reads an
`acknowledged` intent whose recorded versioned answer does not settle the
entity's row -- it lists the row refused or stale, refuses the sync for
`writer_node_unmapped`, is truncated or malformed -- as `failed_terminal`
(`pg_store.settled_intent_state`), so G4 never suppresses a resend of a value
CEG did not store. Pre-v1 answers read as before.

**Line items without edge identity.** CEG refuses a whole row whose declared
lines (childsync) field carries an item without its edge identity
(`line_id_absent`). When the endpoint's childsync entry declares `edgeidentity`
(the item key that carries it), the projection drops every item whose identity
is absent, null or blank, logs `graph_sync_unkeyed_line_items_dropped` with the
count, and omits the field when none remain: `[]` is never sent for that reason,
because `[]` means "this writer has no lines". A field that was `[]` before the
drop is sent as `[]`. A declared `edgeidentity` enters the pinned contract
digest; a contract without one keeps its digest. No shipped spec declares
`edgeidentity` yet, so this is inert until it does.

### Two-writer guard (lane L5-GUARD, M16, addendum A1.1)

Odoo writes `observed`, EIE writes `enriched`. Until a CEG proves for a tenant
that its two-writer contract is live, EIE sends that tenant **no shared field**.
With CEG's two-writer flags off, the last write wins and a present
`processed_polymers` list deletes every `PROCESSES` line not in it, so an EIE
row carrying a shared field would overwrite or delete Odoo's observed data.
There is no flag and no kill switch.

**Live, per tenant** (`PacketRouter.contract_live`, process memory only). A
tenant is live once a sync answer is a well-formed `l9.ceg.sync-ack/v1` block
(v1.1 extensions included) that refuses no row `writer_node_unmapped`
(`packet_router.sync_answer_proves_contract`). Every answer re-decides: an
answer without `ack_schema` (a legacy ack), a malformed v1 block, a
`writer_node_unmapped` refusal, a failure packet or a transport failure makes
the tenant unproven at once. A restart starts every tenant unproven; unknown is
never live (L9-UNKNOWN-001). Transitions are logged as
`graph_sync_contract_live` and `graph_sync_contract_unproven`.

**Ordering (pack #472, design 1).** Each tenant carries a demotion epoch
(`PacketRouter.contract_epoch`) that every demoting answer increments. A
request (probe or row) records the epoch when it is sent. A demoting answer
always applies; a promoting answer applies only when its request's recorded
epoch is still current, else it is logged as
`graph_sync_contract_promotion_stale` and ignored. So an answer to a request
sent before a refusal or an unproven state never restores live, even with
several rows of one tenant in flight.

**Probe.** Before a row that would be sent goes to an unproven tenant,
`probe_graph_sync_contract` sends one batch `[{}]` (no id, no field, no
idempotency key) to the tenant's endpoint. A flags-off CEG refuses it as
`SyncRowRejectedError` ("row 0 facility_id: expected string (required id), got
missing") before any Cypher: unproven. A writer-scoped CEG refuses it at
admission with a v1 ack: live, unless the refusal is `writer_node_unmapped`
(`probe_answer_proves_contract`; the probe's refusal entry has an empty `id`
and no versions). CEG writes nothing either way. The identity-only row
`{<id property>}` is never a probe: on a flags-off CEG it creates a stub node.
Accepted residuals: the packet-audit pair and its logs. A row refused locally
(type defects, no declared row) sends nothing and probes nothing.

**Shared fields** (`packet_router.shared_fields(domain_spec, node_label=…)`),
read from the domain spec the app loads, never a literal list: on an endpoint
that declares provenance (`X_provenance`, an item `provenance`, or
`line_provenance`), the provenance-declared value fields; on a legacy endpoint,
which declares none, every declared value field, because CEG cannot tell the
writers apart (PlasticOS 0.6.2: `processed_polymers` and the Facility scalars).
Never the id property, a provenance or confidence companion, `line_provenance`
or `sync_version`.

**Unproven row.** `project_graph_sync_row(withhold_shared=True)`, the single
wire-row choke point, cuts every shared field `X` with `X_provenance`,
`X_confidence` and `line_provenance` before projecting. A cut field is absent,
never `null` or `[]`. Logged as `graph_sync_shared_fields_withheld`.

**Whole-intent deferral (lane L5-GUARD-2, X-CEG-ROWREFUSE option 1).** When the
cut withholds any shared field (the endpoint's spec-derived shared set, the
accessor above), the cut row is never sent: nothing but the probe reaches Gate,
and the whole intent is deferred (`contract_unproven`, cause
`shared_fields_withheld`), keeping its full pinned field set. No identity-only
row is ever built for the wire. Reason: CEG makes every spec-required property
an existence constraint on Neo4j Enterprise (`init_schema`), so a cut row for a
subject CEG has not seen (PlasticOS: `Facility.name` is required and shared)
fails CEG's write, and the bounded retry would end the whole intent
`failed_terminal`. Once the tenant is live the intent replays whole, in its
original order per subject, under the deferred hold (decision L5-GUARD-C) and
the bounds below; `graph_intent_deferred_count`, the bounds and the deferral
log lines report it unchanged. A row that loses no shared field (it carries
none) is still sent while unproven. **Operational consequence:** between EIE's
deploy and CEG's two-writer flags and writer map being set, no new EIE value
reaches the graph for a guarded tenant from any intent that carries a shared
field: such an intent sends nothing, its non-shared values included. On
PlasticOS every Facility value field is shared, so no new EIE Facility value
reaches the graph in that window. The owner controls it (order-A runbook).

**Outcomes added or changed.**

| Answer | Outcome | Reason | Settles as |
|---|---|---|---|
| (not sent) a row whose unproven cut withholds a shared field (L5-GUARD-2) | DEFERRED | `contract_unproven` | `deferred` |
| any row refused `writer_node_unmapped` (well formed or not); supersedes the REFUSED row of the table above | DEFERRED | `contract_unproven` | `deferred` |
| a failure packet whose payload `error` is exactly `"TwoWriterContractNotLiveError"` | DEFERRED | `contract_unproven` | `deferred` |
| any other failure packet | RETRYABLE (unchanged) | `route:NodeOperationFailedError` | `pending` (backoff 2 s doubling to 300 s, 8 attempts) |

The `TwoWriterContractNotLiveError` match is by equality on `error` only, never
a substring of `message` or the detail. It is the one worker class name entity
sync reads, a narrow exception to GAR A5 documented in
`graph_sync_failure_kind`, after the precedent of
`CEG_OBSERVED_ASSOCIATION_REJECTED` on the relationship path. No failure packet
is retried within the route.

**State `deferred`** (not terminal). `settle_graph_intent(outcome="deferred",
error="contract_unproven")` parks the row with its full pinned field set and
refunds the claim's attempt (a deferral is not a failed attempt and does not
make the version "sent" for ordering). If an earlier request of the version
was sent and may still land (a timeout or a retry left `attempts > 0` after the
refund, or the transport retried inside this very claim: `last_error` carries
`retried_in_claim`), the deferral sets `resolved_at` to the settle time, so
rule 5's max-apply window still holds a newer version of the subject; the
marker alone makes the version uncertain even at `attempts = 0`, so the refund
never costs the hold and the hold never costs the retry budget. A deferral of
a version with no request that may still land opens no window. A deferred
version itself holds every newer version of its subject (decision
L5-GUARD-C): on every claim path, general and targeted alike, no newer version
is claimed or sent while an older one is `deferred` -- not even with its shared
fields withheld -- until the deferred one is released, or dropped at the bound
(which ends the hold, so a subject never deadlocks). A held version stays
`pending` and is counted (`held_behind_deferred`, below). It is never claimed, survives a
restart, and shows in `graph_intent_status_counts` with its reason in
`last_error`. Each deferral is logged (`graph_sync_deferred`, with the cause:
`shared_fields_withheld`, `writer_node_unmapped`, `ceg_contract_not_live`,
`gate_refused`) and
counted (`eie_graph_sync_deferred_total`, per `tenant_id`, `reason`, `cause`).

**Bound** (`bound_deferred_graph_intents`; `Settings.l9_graph_sync_deferred_max_count`,
default 10 000, and `l9_graph_sync_deferred_max_age_days`, default 30, per
tenant). A deferred intent older than the age bound is dropped, then the oldest
by `seq` until the count bound holds. A dropped intent is `failed_terminal`
with `deferral_bound:age` or `deferral_bound:count` (followed by
`;retried_in_claim` when the row carried that marker, and still uncertain when
an earlier request spent an attempt, so a drop never ends a max-apply window
early), logged as
`graph_intent_deferred_dropped` (warning) and counted
(`eie_graph_sync_deferred_dropped_total`), never silently.

**Re-probe and replay (pack #472, design 3).** An unproven tenant holding
deferred intents is probed without waiting for new traffic
(`SideEffectCoordinator.reprobe_deferred_tenants`): once at process start,
before the first recovery interval, then on every recovery pass (the
graph-intent dispatch cycle) once its backoff has elapsed:
`graph_intent_backoff` after each not-live probe, 2 s doubling to a 300 s cap.
A demotion (live to unproven, `PacketRouter.contract_demotions`) restarts the
schedule: probed at once, then after 2 s. A tenant with nothing deferred is not
probed. Each recovery pass first bounds the deferred intents, then re-probes.
When the tenant is live (from a probe answer or any other answer; for a row
held on a Gate refusal see *Gate refusals*), every
deferred intent is released to `pending` (`release_deferred_graph_intents`)
and the due intents are dispatched at once, one claim at a time. They replay
in their original order: claimed in `seq` order, a version never claimed
while an older one of its subject is outstanding, none collapsed. Because a
deferred version holds the newer versions of its subject, no newer version is
sent ahead of it: every deferred version replays before the versions that
follow it, so none is `superseded`, and a field an older version carries that a
newer one lacks still reaches the graph (lane design 3).

**Observability (for an outside rail).** EIE exposes no metrics endpoint; its
metrics leave by OTLP (`app/bootstrap/telemetry.py`). Read from outside:

- `graph_intent_deferred_count` (info log), one per tenant per recovery pass
  while anything is deferred: `tenant_id`, `deferred` (the count after the
  bound), `held_behind_deferred` (the tenant's `pending` versions held behind
  an older deferred version of their subject; never claimed, never silent),
  `dropped`, `oldest_seq`, `oldest_age_seconds`, `max_count`,
  `max_age_seconds`, `reason` (`contract_unproven`, whatever each row's own
  reason; rows held on a Gate refusal are counted here too);
- `graph_intent_deferred_dropped` (warning log), one per drop: `tenant_id`,
  `effect_key`, `entity_id`, `seq`, `reason` (`deferral_bound:count|age`); and
  the OTLP counter `eie_graph_sync_deferred_dropped_total` {`tenant_id`, `reason`};
- `graph_sync_deferred` (warning log) per deferral and the OTLP counter
  `eie_graph_sync_deferred_total` {`tenant_id`, `reason`, `cause`};
- `graph_intent_deferred_replayed` (info log), one per replayed intent:
  `tenant_id`, `entity_id`, `seq`, `sync_version` (the intent's `seq`, also
  where the endpoint declares no `sync_version`), `effect_key`. Replay order
  per entity is the order of these lines.

**Seam proof.** The seam tests that pin the CEG node count after a probe (flags
off, writer unmapped, live; Gate two-writer and default configurations) need a
Neo4j and the pinned peers and run only in the deep plan.

### Enrich graph leg on a two-writer endpoint (ENRICH-GRAPH-SKIP, #455)

Only `converge` labels a row (`converge_graph_fields`). The `enrich` action, and
`enrich-and-sync` which calls it, sync the unlabelled field set
(`handlers._unlabelled_graph_fields`), which carries no `line_provenance` and
no companion by design (L10-b, M-L10C-SCOPE). A CEG two-writer endpoint refuses
such a row whole (`line_provenance_absent`) and the intent settles terminal.

**Rule.** When the tenant's resolved graph-sync contract for the delivery label
declares `line_provenance`, `handlers._persist_and_sync` does not ask for the
unlabelled graph leg: **no intent row is recorded and nothing is sent**. The
enrich result is persisted, evented and score-invalidated exactly as before,
and the stored `EnrichResponse` is byte-identical. The decision is made only
on the unlabelled path (`graph_fields` not supplied); `converge` (labelled,
`graph_origin: "converge"`) never consults it.

**Visibility.** The `enrich` and `enrich-and-sync` answers are unchanged and
the stored `EnrichResponse` is byte-identical: the skip is visible in logs and metrics only; the enrich response does not carry it (still so at application version 3.1.0, API contract 2.5.0).
The Gate SDK takes a handler's return as the packet payload only
(`constellation_node_sdk.runtime.execution._extract_payload`), so there is no
envelope field to carry it either.

**Unresolved contract.** When the router raises or resolves no contract, the
endpoint is Unknown, not two-writer: the leg runs as before (logged
`graph_write_skip_check_unresolved` when the router raises). Under a two-writer
CEG that row is refused terminal and logged, never silently lost.

**Signals.** `graph_write_requires_converge` (info log: `tenant`, `entity_id`,
`node_label`, `entity_type`) and the OTLP counter
`eie_graph_write_skipped_total` {`tenant`, `reason`}.

**No migration.** Intents are not rewritten: a test store may hold
`failed_terminal` intents from this path; production holds none, because
production never ran two-writer.

### Empty field set (EMPTY-CONVERGE)

A converge whose final field set carries no value still built an intent, and
the router sent it as the identity alone, `{<id property>}`. The echo guard
suppressing every value is the common case. On an unproven tenant the probe
was sent first, and L5-GUARD-2 did not hold the row, because it withheld no
shared field. CEG MERGEs such a row. On Neo4j Enterprise it fails the
required-property constraints for a subject CEG has not seen and retries to
`failed_terminal`. On a flags-off (Community) CEG it creates a stub node.

**Value.** `packet_router.carries_row_values(fields, contract)` is the one
definition, for a field set and for a projected row. The following are not
values: the id property, `line_provenance`, `sync_version`, a declared
`X_provenance`, the `X_confidence` companion of a value named in the schema or
in the field set, and EIE's own marks (`eie:*`). Everything else is a value: a
declared field (a `None` clear included), a line list (an empty one included,
since it is a write), and an A2 extension key. No legitimate identity-only
entity row exists. The probe is a different packet (`[{}]`, *Two-writer
guard*), and a line-only or delete-only row carries its line field.

**Rule (both parts).**

1. `handlers._run_canonical_converge` records **no intent** for a field set
   without a value. The result is persisted and answered exactly as before,
   and nothing is sent. Signals: the info log `converge_graph_write_skipped`
   (`tenant`, `entity_id`, `node_label`, `reason`), with reason
   `no_fields_to_write`, and the counter `eie_graph_write_skipped_total`
   {`tenant`, `reason`}, the same counter as ENRICH-GRAPH-SKIP.
   Exception: a field set that holds extension values (`eie:extension_held`,
   `eie:line_extension_held`, L10-b2) records its intent. Those values live
   only in the intent, and `pg_store.extension_history` reads them back as
   pending for the next sync, whatever the intent's outcome. That intent's row
   is the identity alone, so part 2 refuses it at the send.
2. The router never sends a row that carries nothing but the identity.
   `project_graph_sync_row` still returns such a row, so L5-GUARD's projection
   contract is unchanged, and marks it `identity_only`.
   `PacketRouter.notify_graph_sync`, the one send of an entity row, refuses it
   before the probe and before Gate. It checks the first projection and the
   row it would send. The outcome is **refused**, reason `identity_only_row`,
   logged as `graph_sync_refused_identity_only_row`. This holds for every
   caller, whether or not part 1 ran.

**Single choke point.** Only three functions put a graph `sync` packet on the
wire:

- `probe_graph_sync_contract` sends the probe, `[{}]`.
- `notify_graph_sync` sends every entity row, and is guarded.
- `_send_relationship` sends one relationship row.

The tier-2 test enumerates every `route(…, "sync", …)` call in `app/` and
fails on any other.

**C-13 lockstep.** `handlers.py` and `packet_router.py` are in the transport
bundle. This subsection, the tier-2 test
`tests/contracts/tier2/test_empty_converge_contract.py` and the CHANGELOG
entry change together with them.

### Withdrawal (lane N17, joint retraction v1, D15)

Only while `L9_GRAPH_RETRACTION_ENABLED` is on (default off). Wire names:
`app/engines/retraction_wire.py`. With the flag off:

- no row carries `withdrawn_fields`;
- `field_lineage` is never written or read (the column is deferred, and left
  out of every record and claim);
- `retraction` intents are held by recovery, neither claimed nor resolved.

- **`field_lineage`** (JSONB, migration 007, nullable).
  - It is written in the result's transaction by a converge intent:
    `{field: {"findings": [key, ...], "provider_evidence": false}}`.
  - It lists only the sent values a retraction could withdraw. Each is
    labelled `X_provenance: enriched` on an enriched writer's row, derived by a
    rule, with no provider evidence and no observation.
  - `findings` holds the CEG findings every derivation of the value needed
    (`handlers.field_lineage`). An input of unknown origin needs none, so it is
    never withdrawn.
- **Withdrawal intent** (`origin: retraction`), recorded by the retraction in
  its own transaction:
  - It copies the source converge intent's endpoint, label, domain and pinned
    contract.
  - Its field set is `{withdrawn_fields: [names], line_provenance: enriched}`.
    No value is carried, and never a null (G5).
  - Its `seq` (sent as `sync_version`) is above the source's, so the version
    is strictly greater (W4). It is claimed only after the source, like any
    newer version.
- **Which fields go.**
  - Each field is decided by its own latest write or withdrawal that reached
    the graph, or is about to; one in `failed_terminal` or `superseded` decides
    nothing.
  - The field is withdrawn only when that deciding write's lineage needed the
    retracted finding.
  - A converge intent recorded after the retraction (it was in flight)
    reconciles in its own transaction, against every recorded retraction of
    the findings it names.
  - The echo guard's settled history drops a withdrawn field, so a later write
    of it is sent.
- **Never emitted** (refused locally, settled terminal, nothing sent):
  - a name the row does not declare `<name>_provenance` for
    (`withdrawal_field_not_governed`);
  - a row that is not the enriched writer's on a two-writer endpoint
    (`withdrawal_requires_enriched_row`);
  - a row without a durable `sync_version` (`withdrawal_requires_sync_version`);
  - a malformed list (`withdrawal_malformed`).
- **Ack (W3).** With the flag on, the v1 ack may carry `withdrawals`
  (`withdrawn` and `not_applicable_observed`, each a list of `{id, field}`).
  - A malformed `withdrawals` block never confirms.
  - `not_applicable` rows entries (`withdrawal_not_applicable_observed`, or
    `withdrawal_not_newer` for an equal version) are parsed. A row with no
    field withdrawn settles as `not_applicable:<reasons>`, recorded and never
    taken for a success.
  - `stale_sync_version` stays the stale path, and a whole-row refusal stays a
    refusal.
  - An acknowledged withdrawal keeps the ack, `withdrawals` included, in
    `last_ack`.
- **C-13 lockstep.** `handlers.py` (1.1.0) and `packet_router.py` (1.1.0) change
  with this section. They are pinned by `tests/unit/test_n17_retraction_emitter.py`,
  `tests/integration/test_n17_retraction_pg.py` and
  `tests/contracts/tier2/test_n17_retraction_contract.py`.

## Operator view

`pg_store.graph_intent_status_counts(tenant_id=None)` returns the count per
state. Structured logs: `graph_intent_recorded`, `graph_intents_claimed`,
`graph_intent_settled`, `side_effects_graph_retry_exhausted`.

## Not covered

- The completion event is not a durable obligation: a process that stops
  after the result commits and before the event is emitted does not re-emit it
  (the next commit of the operation is a duplicate).

- Relationship evidence sync (`notify_relationship_sync`) is not backed by this
  table.
- `enrichbatch` (`handlers.handle_enrichbatch`) has no graph leg, by design
  (master ruling EB-DESIGN): it records no result row and no graph-sync
  intent, so its results never reach the graph. Since #23 (`09d12d0`,
  GAP-5/GAP-6, `app/engines/handlers.py:15-16`) persistence and graph sync run
  after `enrich` and `converge` only. A caller that needs graph writes sends
  `converge` per entity; under a two-writer contract only `converge` writes
  the graph, because `enrich` skips its leg there (*Enrich graph leg on a
  two-writer endpoint*, ENRICH-GRAPH-SKIP). Known inconsistency:
  `docs/contracts/node.constitution.yaml:38-69` declares `enrichbatch` like
  `enrich` (`mutation_class: enrich_only`, a PostgreSQL dependency with
  degraded mode `persistence`) although it neither persists nor syncs; it is
  corrected in RELEASE-3-0-0. Pinned by
  `tests/unit/test_enrichbatch_no_graph_leg.py`.
- The response packet's tenant is not checked by the Gate SDK client; an ack
  carries no tenant of its own.

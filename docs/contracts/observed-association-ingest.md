# Observed-association ingest

L9_META:
  tier: 2
  domain: graph-evidence
  authority: CTO campaign eie-capability-realization-iii-iv-12-03-26, unit W3 (G0-1 approved, G2-EIE)

## 1. Scope

One SDK action, carried as a TransportPacket payload and routed by Gate:

| Action | Handler | Purpose |
| --- | --- | --- |
| `observed-association-ingest` | `app/engines/observed_association_ingest.py` `handle_observed_association_ingest` | Accept one observed association a CRM pushes, and propose it to CEG as relationship evidence. |

The action exists for **Odoo push ingress**. The HubSpot and Salesforce pull
paths are unchanged: the HubSpot producer
(`app/services/crm/observed_relationship_producer.py`) is still operator-invoked
and still resolves the mapping before it reads HubSpot. Both now delegate the
provider-neutral part to `app/services/crm/observed_association_core.py`, and
HubSpot's `evidence_ref` is byte-identical to before.

Code layout:

| Module | Role |
| --- | --- |
| `app/services/crm/odoo_ingress.py` | Structural translation of the request (§2) into an `ObservedAssociationFact` and `source_ref`. No model list, no business vocabulary, no direction logic; it never imports `odoo_client.py`. |
| `app/services/crm/observed_association_core.py` | Key and tenant checks, tenant mapping resolution (`observedfrom` / `refnamespace`), `evidence_ref`, the `RelationshipAssertion` build and the outcome mapping. Names no provider. |
| `app/engines/observed_association_ingest.py` | Flag gate, provider binding, adapter, core, and the result contract (§3). |

Egress is the existing `PacketRouter.notify_relationship_sync` (Gate `sync` ->
CEG). There is no new client and no new relationship type.

Registration: the handler is registered with the SDK runtime unconditionally
and listed in `app.main.RUNTIME_ALLOWED_ACTIONS`. It is in
`app.main.ADVERTISED_ACTIONS` but advertised to Gate only while
`L9_OBSERVED_ASSOCIATION_INGEST_ENABLED` is true, exactly as the sweep is gated
by its own flag. Gate refuses a whole registration that names an action it does
not own (GATE-OWN-01), so turn the flag on only where the deployed Gate owns the
action: owner `eie`, class `CONSUMER_ACTIONS`, in `WORKER_OWNED_RETRY_ACTIONS`
(Constellation.Gate PR #117, merged; this repository's Gate peer pin is `2a6b9e5d`,
`.github/workflows/ci.yml` `GATE_SUBJECT_SHA`; the route contract is
`docs/contracts/observed-association-ingest-route.md` in Constellation.Gate).

## 2. Request `l9.observed_association_ingest/v1`

One association per packet: CEG acknowledges exactly one row, and Gate makes one
attempt. Golden example:
`tests/fixtures/observed_association_ingest/observed-association-ingest.v1.request.example.json`.

| Field | Type and rule |
| --- | --- |
| `contract` | Exactly `"l9.observed_association_ingest/v1"`. |
| `provider` | Provider token (association-key grammar). Must be bound to the attested caller (§4). |
| `association.source_model` | Model name, `^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*$`, at most 63 characters. It becomes the category. |
| `association.source_record_id` | int >= 1, not bool. Used for `source_ref` and the caller's idempotency header; not part of `evidence_ref`. |
| `association.from` / `association.to` | Objects with exactly `model` (same grammar), `record_id` (int >= 1, not bool) and `field` (`^[a-z][a-z0-9_]{0,63}$`). `from` and `to` are not the same record. |

Refused as `INVALID_INPUT`, with nothing sent:

- any unknown key, at any level;
- any `tenant`, `tenant_id`, `org_id` or tenant-shaped key (the tenant is the packet's);
- `source_revision`, `observed_at` or any other time key (v1 carries no time field);
- a list where an object is required;
- a body larger than Gate's 262 144-byte packet limit (Gate rejects it first).

Translation, the whole of the adapter's logic:

| Fact field | Value |
| --- | --- |
| `provider` | `payload.provider` |
| `from_object_type` / `to_object_type` | `model.replace(".", "_")`, checked against the association-key grammar |
| `from_record_id` / `to_record_id` | `str(record_id)` |
| `category` | `source_model.replace(".", "_").upper()`, checked against the association-key grammar |
| `type_id` | `1` |
| `source_ref` | `odoo:{source_model}/{source_record_id}#{from.field}->{to.field}` |

An output that does not fit the grammar is refused, never truncated or
rewritten. The dot-to-underscore rule applies to the association-key object
types only; the graph ref namespace keeps its dots (§4).

## 3. Result `l9.observed_association_ingest.result/v1`

Every answer, refusals included, is this object (refusals are answers, not
failure packets). Golden example:
`tests/fixtures/observed_association_ingest/observed-association-ingest.v1.result.example.json`.

Keys: `contract`, `outcome`, `status`, `evidence_ref`, `source_ref`, `mapping_verification`, `created`, `replayed`, `detail`.

`evidence_ref`,
`source_ref` and `mapping_verification` are `null` until known;
`mapping_verification` is `MAPPING_VERIFIED_BY_CEG` or
`MAPPING_UNVERIFIED_MIRROR` once a mapping was resolved.

| `outcome` | `status` | Caller action |
| --- | --- | --- |
| `synced` | `SYNCED`, and `mapping_verification == "MAPPING_VERIFIED_BY_CEG"`, and exactly one of `created` / `replayed` is true | Mark sent. Store `evidence_ref`. |
| `refused` | `DISABLED` | Permanent. No automatic retry. |
| `refused` | `PROVIDER_NOT_BOUND` | Permanent. No automatic retry. |
| `refused` | `INVALID_INPUT` | Permanent. No automatic retry. |
| `refused` | `CONTRACT_NOT_DECLARED` | Permanent. No automatic retry. |
| `refused` | `MAPPING_REJECTED_BY_CEG` | Permanent. No automatic retry. |
| `retryable` | `TRANSPORT_UNAVAILABLE` | Retry with backoff, under a new idempotency header (*Retry and the idempotency header*). |
| `retryable` | `NOT_ACKNOWLEDGED` | Retry with backoff, under a new idempotency header (*Retry and the idempotency header*). |
| `synced` | `WITHDRAWN` | Withdrawal only (§7). Mark withdrawn. The only withdrawal success. |
| `refused` | `WITHDRAWAL_NOT_NEWER` | Withdrawal only. Permanent: the version is not above the recorded one. |
| `refused` | `STALE_EVIDENCE_VERSION` | Withdrawal only. Permanent. |
| `refused` | `WITHDRAWAL_EVIDENCE_NOT_FOUND` | Withdrawal only. Permanent: EIE (or CEG) holds no such evidence. |
| `refused` | `WITHDRAWAL_NOT_OWNER` | Withdrawal, or a versioned assert CEG refused because another writer owns the evidence (contract v1 D-2). Permanent: another provider or source carried it. |
| `refused` | `WITHDRAWAL_ROW_INVALID` | Withdrawal only (or a versioned assert CEG refused). Permanent: CEG found the row invalid. |
| `synced` | `REINSTATED` | Flag on only: an assert of evidence CEG had withdrawn. Mark sent. |
| `synced` | `VERSION_ADVANCED` | Flag on only: a strictly newer assert of live evidence; the edge's version moved. Mark sent. |
| `refused` | `ASSERTION_NOT_NEWER` | Flag on only: an equal-or-lower assert of withdrawn evidence; nothing changed. Permanent. |
| `refused` | `EVIDENCE_VERSION_NOT_RECORDED` | Withdrawal only. Permanent: EIE recorded no version for this evidence and does not guess. |
| `refused` | `EVIDENCE_VERSION_REQUIRED` | Flag on only: an assert without `evidence_version` of evidence EIE recorded a version for (contract v1 D-3). Nothing is sent. Permanent: resend with `evidence_version`. |
| `retryable` | `LEDGER_UNAVAILABLE` | Flag on only: a withdrawal, or an assert without `evidence_version`. Retry under a new idempotency header: EIE could not read the evidence it carried. |

### Retry and the idempotency header

**Correction (2026-12-22).** This table previously told the caller to retry a
`retryable` answer "with backoff, same idempotency header". Against Gate that
retry is never evaluated: it is answered from Gate's cache.

Every answer in the table is an ordinary response, not a failure packet
(`handle_observed_association_ingest` never raises for a refusal). Gate caches
every answer that is not a transport `failure` packet, whatever its payload
says: for 24 hours by default (`GATE_IDEMPOTENCY_TTL_SECONDS`), in a
process-local cache keyed on the tenant, the tenant actor, the action and
`header.idempotency_key`. The payload is not part of the key
(Constellation.Gate `services/execute_service.py` `_is_terminal_success`,
`resilience/idempotency.py` `idempotency_namespace_key`). A request repeated
under the same header inside that window is answered with the cached answer
and never reaches EIE, whether that answer was `synced`, `retryable` or
`refused`.

- **Same header: only to repeat the same attempt when its answer was never
  received** (a timeout, a dropped connection). If the attempt completed, Gate
  returns its answer; if it did not, the request runs.
- **New header: to have the request evaluated again** after a `retryable` or
  `refused` answer, for example the first header with the attempt number
  appended. A corrected request after a refusal needs one too: Gate does not
  compare payloads.
- A new header cannot duplicate evidence. EIE does not read the header key for
  this action, and CEG keeps one row per `evidence_ref` (§4): a repeat that
  reaches CEG is answered as a replay (`synced`, `replayed: true`), never as a
  second row.

`PROVIDER_UNAVAILABLE` and `SOURCE_NOT_AVAILABLE` belong to the HubSpot pull
path; this handler never emits them. A `SYNCED` core answer whose ack does not
confirm exactly one cross-checked row is answered `retryable/NOT_ACKNOWLEDGED`.
HTTP 200 is not proof: a caller marks a row sent only from a parsed `synced`
result.

Handler order, each step refusing before the next runs:

1. `DISABLED` unless `L9_OBSERVED_ASSOCIATION_INGEST_ENABLED` and
   `OBSERVED_ASSOCIATION_SEND_ENABLED` are both on.
2. `INVALID_INPUT` when `provider` is missing or not a string.
3. `PROVIDER_NOT_BOUND` (§4), with zero mapping resolutions and zero sends.
4. `INVALID_INPUT` when the adapter refuses the request.
5. The core, with the tenant from the packet (`packet.tenant.org_id`, the
   handler's `tenant` argument), never from the payload:
   `CONTRACT_NOT_DECLARED` before any send, else the router's typed answer.

## 4. Trust chain and onward row

1. **Caller -> Gate.** Gate verifies the signature; the signer must equal the
   key's policy node, the tenant must be in the policy's tenants and the action
   in its actions; a caller cannot claim `origin_kind=gate`, and a
   caller-supplied `original_source_node` must equal the signer.
2. **Gate -> EIE.** Gate re-authors the child (`original_source_node` = the
   attested caller, `origin_kind = gate`), re-signs it and passes the payload
   untouched. `app/middleware/gate_ingress.py` admits only Gate-originated
   packets with a bound key id. Gate binds no payload field to the tenant; EIE
   does (the payload contract forbids a tenant key).
3. **EIE binding.** The handler admits `payload.provider == p` only if
   `packet.provenance.original_source_node` is in
   `observed_association_ingest_sources[p]`, read from
   `L9_OBSERVED_ASSOCIATION_INGEST_SOURCES_JSON` (for example
   `{"odoo": ["odoo"]}`). The map is empty by default; malformed JSON reads as
   empty and is logged as an error. A missing provenance, an empty map, a
   provider not in the map or another attested node is refused before any
   mapping resolution or send, so another consumer key cannot impersonate a
   provider.
4. **EIE -> CEG.** The row carries the association key
   (`observed_association_send_enabled` must be on). CEG refuses any key its
   own `observedfrom` does not declare, before persisting
   (`MAPPING_REJECTED_BY_CEG`).
5. **What CEG can and cannot see.** CEG attests only `enrichment-engine` as the
   sync writer. The CRM origin of a row is EIE's assertion, backed by step 3.

The onward row is the existing `RelationshipAssertion`, built exactly as the
HubSpot producer builds it: labels and relation from the tenant contract;
`subject_id = "{subject_ref_namespace}:{from_record_id}"` and likewise for the
object (for a `refnamespace` of `res.partner`, `res.partner:101`);
`confidence = 1.0`, `assertion_status = "observed"`, `polarity = "positive"`;
`evidence_ref = evidence:{provider}:association:{sha256[:24]}` over tenant,
provider, ordered from/to `[type, id]`, category, type id and both ref
namespaces (not `source_record_id`, so one `evidence_ref` per record pair, and
a re-send replays in CEG); `source_revision = None`, `expires_at = None`;
`observed_association` = the 5-field key.

## 5. Meaning and lifecycle

- `confidence = 1.0` means **association membership only**: the association
  was present in the source when pushed. It states no interest, readiness,
  suitability or relevance; relevance is CEG's tenant-approved
  `evidencerelevance`.
- **No withdrawal path exists in v1 while `L9_RELATIONSHIP_WITHDRAWAL_ENABLED` is
  off** (the default): a pushed association is never retracted by this action, and `expires_at` is not a withdrawal mechanism (CEG honours it
  in scoring only, never in gates or GDS). Production activation waits on the
  withdrawal lifecycle decision (campaign OD-16, BLOCKERS P-7).

## 6. Configuration (all default off or empty)

| Setting | Env | Default |
| --- | --- | --- |
| `l9_observed_association_ingest_enabled` | `L9_OBSERVED_ASSOCIATION_INGEST_ENABLED` | `False` |
| `l9_observed_association_ingest_sources_json` (read through `observed_association_ingest_sources`) | `L9_OBSERVED_ASSOCIATION_INGEST_SOURCES_JSON` | `""` (no provider bound) |
| `observed_association_send_enabled` (existing) | `OBSERVED_ASSOCIATION_SEND_ENABLED` | `False` |
| `l9_relationship_withdrawal_enabled` | `L9_RELATIONSHIP_WITHDRAWAL_ENABLED` | `False` |

## 7. Withdrawal (lane N21; joint v1 with CEG M2-L9)

Authority: the N21 contract v1 acceptance,
`docs/campaigns/eie-capability-realization-ii-12-03-26/lanes/N21_CONTRACT_V1_ACCEPTANCE.md`
(EIE #558), against CEG #666
`lanes/M2-L9/CONTRACT-V1-RECONCILIATION.md` at `bb053e1c`.

Only while `L9_RELATIONSHIP_WITHDRAWAL_ENABLED` is on; with it off the keys
below are unknown and refused as `INVALID_INPUT`, no row carries
`evidence_version`, nothing is recorded, and every answer is byte-identical
to §2-§4. Wire names: `app/engines/relationship_withdrawal_wire.py` (the only
module that spells them), pinned to CEG M2-L9 (Cognitive.Engine.Graphs PR #666,
head `054b37f`, `lanes/M2-L9/EVIDENCE.md` "Hand-off to EIE (row contract)");
they apply with CEG's `relationship_withdrawal_enabled` on.

**Request additions** (top level, beside `association`):

| Field | Rule |
| --- | --- |
| `op` | `"assert"` (the default when absent) or `"withdraw"`; anything else is refused. |
| `evidence_version` | int in [0, 2^63 - 1], not bool (CEG's lower bound; the upper is the signed 64-bit range CEG's graph and EIE's BIGINT ledger store; a larger value is refused, never truncated). Set by the source owner and carried unchanged; EIE never synthesizes one. Required for a withdrawal, optional on an assert. |
| `reason` | Required for a withdrawal, forbidden on an assert: `facility_deactivated`, `partner_merged`, `partner_archived`, `facility_flag_changed` or `source_invalidated`. |

A withdrawal names the same `association` it asserted. It never names an
`evidence_ref`: EIE recomputes it with the function that built the asserted row
(tenant, provider, endpoints, category, type id, namespaces; not the version).

**Assert.** The row carries `op: "assert"`, and `evidence_version` when the
request did (CEG stores it on the edge; EIE does not send the optional
`relationship_type`). CEG answers a versioned assert row `created`, `replayed`,
`version_advanced`, `reinstated` or `assertion_not_newer` (and may answer
`stale_evidence_version` or `withdrawal_row_invalid`). `created` and `replayed`
are decided by the counts as before; `version_advanced` (a strictly newer assert
of live evidence, both counts 0) answers `synced/VERSION_ADVANCED` and
`reinstated` (withdrawn evidence asserted again) `synced/REINSTATED`, and both
are recorded as carried at the new version; `assertion_not_newer` and the
other refusals answer the matching `refused` status and are not recorded.
`withdrawal_not_owner` on an assert row (a newer assert of evidence another
writer owns, contract v1 D-2) answers `refused/WITHDRAWAL_NOT_OWNER`, never the
count-based fallback.

An assert without `evidence_version` first reads the ledger (contract v1 D-3).
If EIE recorded a version for that evidence under that relationship type, the
assert is refused as `EVIDENCE_VERSION_REQUIRED` and nothing is sent: CEG
would refuse the whole batch, and EIE never invents a version. An unreadable
ledger answers `retryable/LEDGER_UNAVAILABLE`. A versioned assert reads
nothing first. Once CEG acknowledges it, EIE records the evidence in `relationship_evidence_ledger`
(migration 008; keyed per relationship type by migration 009, contract v1
D-4): tenant, relationship type, `evidence_ref`, the provider and attested source node
that first carried it, the endpoint, and the highest version seen. A ledger
write failure answers `retryable/NOT_ACKNOWLEDGED`; the resend replays in CEG
and records it.

**Withdraw.** Same flag gate, provider binding (`PROVIDER_NOT_BOUND`) and
mapping resolution (`CONTRACT_NOT_DECLARED`) as an assert, then the ledger,
refusing locally with nothing sent:

1. no record of this `evidence_ref` under this relationship type for the tenant: `WITHDRAWAL_EVIDENCE_NOT_FOUND`;
2. recorded for another provider or attested source: `WITHDRAWAL_NOT_OWNER`;
3. no version recorded: `EVIDENCE_VERSION_NOT_RECORDED`;
4. a version equal to the recorded one: `WITHDRAWAL_NOT_NEWER`; lower: `STALE_EVIDENCE_VERSION`.

Otherwise one row goes through the same `PacketRouter.notify_relationship_sync`
(Gate `sync`, the same relationship endpoint, `{"entity_type", "batch": [row]}`):

```text
{relationship_type, evidence_ref, from_id, to_id, evidence_version, op: "withdraw", reason}
```

with its own idempotency key (`eie:relwithdraw:<tenant>:<evidence_ref>:<digest>`).
`from_id` and `to_id` are the endpoints the evidence was recorded on (the same
association, so the same ids). CEG answers with `relationship_ack_schema`
equal to `"ceg.relationship_withdrawal_ack.v1"` and `relationship_rows`, in batch order,
each `{index, evidence_ref, op, outcome, stored_version, incoming_version}`
(`detail` added on `withdrawal_row_invalid`). EIE reads exactly the entry with
`index` 0 whose `evidence_ref` and `op` are the row's; its outcome is
`withdrawn`, `reinstated`, `withdrawal_not_newer`, `stale_evidence_version`,
`withdrawal_evidence_not_found`, `withdrawal_not_owner` or
`withdrawal_row_invalid`, mapped onto the §3 statuses. EIE records each answer in the ledger; only `withdrawn` moves the
evidence to `withdrawn` at that version and answers `synced/WITHDRAWN`. An ack
without the schema, or without exactly one recognised index-0 entry for this
row on this endpoint (or answering a withdraw row `reinstated`), is
`retryable/NOT_ACKNOWLEDGED`. CEG's own `withdrawal_not_owner` stays as the
second ownership check.

`expires_at` is unchanged and is not a withdrawal mechanism.

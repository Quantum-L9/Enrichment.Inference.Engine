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
(Constellation.Gate PR #117, **pending, not merged**;
`docs/contracts/observed-association-ingest-route.md` on that branch).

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
| `retryable` | `TRANSPORT_UNAVAILABLE` | Retry with backoff, same idempotency header. |
| `retryable` | `NOT_ACKNOWLEDGED` | Retry with backoff, same idempotency header. |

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
- **No withdrawal path exists in v1.** A pushed association is never retracted
  by this action, and `expires_at` is not a withdrawal mechanism (CEG honours it
  in scoring only, never in gates or GDS). Production activation waits on the
  withdrawal lifecycle decision (campaign OD-16, BLOCKERS P-7).

## 6. Configuration (all default off or empty)

| Setting | Env | Default |
| --- | --- | --- |
| `l9_observed_association_ingest_enabled` | `L9_OBSERVED_ASSOCIATION_INGEST_ENABLED` | `False` |
| `l9_observed_association_ingest_sources_json` (read through `observed_association_ingest_sources`) | `L9_OBSERVED_ASSOCIATION_INGEST_SOURCES_JSON` | `""` (no provider bound) |
| `observed_association_send_enabled` (existing) | `OBSERVED_ASSOCIATION_SEND_ENABLED` | `False` |

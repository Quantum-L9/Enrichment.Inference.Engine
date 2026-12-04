# Contracts: the one new transport payload, and the existing contracts it maps onto

Freeze §1-§3 and §5 at **G0**. UP-3, UP-4, UP-5 and UP-6 are resolved by the assistant's reading of OD-3, OD-8 and OD-9
([OPERATOR_DECISIONS.md](OPERATOR_DECISIONS.md) §D); G0 confirms them by non-objection. The fixture **values**
(`plasticos.load`, `PLASTICOS_LOAD`, the endpoint fields) are UP-9 and are admitted only at G3; the transport shape does
not depend on them. If G3 changes UP-9, regenerate both examples and [SHA256SUMS](SHA256SUMS) before W1 or W3 copy them.
After G0, W1 (Odoo) and W3 (EIE) build against these bytes in parallel. Any change after G0 needs a CTO-QUESTION and a
new G0 answer, because it changes both sides at once.

The example files in [contracts/](contracts/) are **golden fixtures**. W1 copies the request example byte-for-byte into
the Odoo test suite, and W3 copies both into the EIE test suite. [SHA256SUMS](SHA256SUMS) pins them. Each repository's
test asserts the checksum, so neither side can drift silently.

## 1. Gate action

| Item | Value | Source |
|---|---|---|
| Action | `observed-association-ingest` (UP-3) | — |
| Owner | `eie` | Gate `hand_curated_owners.py` |
| Class | `CONSUMER_ACTIONS` (not seam, not operator-only, not a manifest action) | Gate `action_ownership.py:79-82` |
| Retry | `WORKER_OWNED_RETRY_ACTIONS`: Gate makes one attempt and never replays | Gate `replay_safety.py:33-92` |
| Caller | Consumer key `odoo-plasticos-v1` (node `odoo`). Deployment config only (`L9_KEY_ALLOWED_ACTIONS_JSON`). **Never** the sync key `odoo-plasticos-sync-v1`. | Gate `settings.py:92-133`; `.env.example:135-151` |
| Idempotency header | Required. Set `L9_REQUIRE_IDEMPOTENCY_FOR_ACTIONS` to include the action. Value is `odoo:oai:{tenant}:{source_model}:{source_record_id}:{sha256(request body)[:16]}`. | Gate `settings.py:690`; `idempotency.py:34-47` |

Gate's idempotency cache is process-local and caches only terminal success. Durable de-duplication is CEG's
`evidence_ref` replay (§4), not Gate's cache.

## 2. Request `l9.observed_association_ingest/v1` (Odoo → EIE)

Example: [contracts/observed-association-ingest.v1.request.example.json](contracts/observed-association-ingest.v1.request.example.json).
One association per packet: CEG acknowledges exactly one row (IC-10), and Gate makes one attempt.

| Field | Type and rule | Owner of meaning |
|---|---|---|
| `contract` | Exactly `"l9.observed_association_ingest/v1"`. | EIE |
| `provider` | Provider token (IC-3 grammar). Must be bound to the attested caller (UP-6). | EIE binding config |
| `association.source_model` | Odoo model name, `^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*$`, ≤ 63 characters. It becomes the category (UP-4). | Odoo |
| `association.source_record_id` | int ≥ 1, not bool. Used for audit (`source_ref`) and the idempotency header; **not** part of `evidence_ref`. Odoo chooses a record that stays stable for the association: for the UP-9 load pair, the id of the first closed load published for the pair, stored in the outbox row and reused on every re-send (never recomputed: loads close out of id order, so a minimum would change). `source_ref` and the header are therefore pair-level and stable. | Odoo |
| `association.from` / `association.to` | Objects with exactly the keys `model` (same grammar), `record_id` (int ≥ 1, not bool) and `field` (`^[a-z][a-z0-9_]{0,63}$`). `from` and `to` are not the same record. | Odoo (direction is Odoo's extraction) |

**Refused, with nothing sent:**
- any unknown key, at any level;
- any `tenant`, `tenant_id`, `org_id` or tenant-shaped key;
- `source_revision`, `observed_at` or any other time key (UP-5: v1 carries no time field);
- a batch or list where an object is required;
- a body larger than Gate's 262 144-byte packet limit, which Gate rejects first.

**Translation (UP-4). This is the whole of the Odoo adapter's structural logic:**

| Fact field | Value |
|---|---|
| `provider` | `payload.provider` |
| `from_object_type` / `to_object_type` | `model.replace(".", "_")` (`res.partner` → `res_partner`), then checked against the IC-3 grammar |
| `from_record_id` / `to_record_id` | `str(record_id)`. `record_id` is the **resolved facility** id; `field` names the source field it was resolved from (the facility may be a child of the partner in that field). |
| `category` | `source_model.replace(".", "_").upper()` (`plasticos.load` → `PLASTICOS_LOAD`), then checked against the IC-3 grammar |
| `type_id` | `1` |
| `source_ref` | `odoo:{source_model}/{source_record_id}#{from.field}->{to.field}` |

The adapter checks every output against the IC-3 grammar, and refuses with `INVALID_INPUT` rather than truncate or
rewrite anything. The dot-to-underscore rule applies to the association-key object types only; the graph ref namespace
stays `res.partner` (§4, IC-4). The adapter holds no model list: `plasticos.load` reaches it as data.

## 3. Result `l9.observed_association_ingest.result/v1` (EIE → Odoo)

Example: [contracts/observed-association-ingest.v1.result.example.json](contracts/observed-association-ingest.v1.result.example.json).

| `outcome` | `status` values (the existing `ProducerStatus`, plus 2 ingress refusals) | Odoo outbox action |
|---|---|---|
| `synced` | `SYNCED`, **and** `mapping_verification == "MAPPING_VERIFIED_BY_CEG"`, **and** exactly one of `created` / `replayed` is true | Mark `sent`. Store `evidence_ref`. |
| `refused` (permanent) | `DISABLED`, `PROVIDER_NOT_BOUND` (new ingress refusals); `INVALID_INPUT`; `CONTRACT_NOT_DECLARED`; `MAPPING_REJECTED_BY_CEG` | Mark `refused`. Keep `status` and `detail`. No automatic retry; a person must act. |
| `retryable` | `TRANSPORT_UNAVAILABLE`, `NOT_ACKNOWLEDGED` | Increment `attempts`. Retry with backoff on the next drain, using the same idempotency header. |

`PROVIDER_UNAVAILABLE` and `SOURCE_NOT_AVAILABLE` belong to the HubSpot pull path. The ingest handler never emits them.

**OD-11, "HTTP 200 is not proof":** a Gate 200 whose body does not parse as this contract, or whose `outcome` is not
`synced` with `MAPPING_VERIFIED_BY_CEG`, is never treated as delivered. Odoo marks a row `sent` only from a parsed
`synced` result. The rail proof (W5) then reads the graph itself.

## 4. Onward row (EIE → CEG), unchanged existing contract

The core builds a `RelationshipAssertion` exactly as the producer does today
(`observed_relationship_producer.py:287-320`):

- `subject_label` / `relation_type` / `object_label` come from the resolved tenant contract.
- `subject_id = f"{subject_ref_namespace}:{from_record_id}"`, so `res.partner:101` when the Facility `refnamespace` is
  `res.partner` (UP-9 (b)). That is the same id Odoo's facility sync already sends (IC-8).
- `confidence = OBSERVED_MEMBERSHIP_CONFIDENCE` (1.0), `assertion_status = "observed"`, `polarity = "positive"`. These
  are the existing values, not new defaults.
- `evidence_ref = evidence:odoo:association:{sha256[:24]}` over tenant, provider, ordered from/to `[type, id]`,
  category, type id and both ref namespaces. It does not include `source_record_id`, so it is **one per facility pair**:
  every later closed load for the same pair re-sends an identical row (byte-identical only because `source_record_id`
  is stored, not recomputed: CEG stores `source_ref` (`engine/sync/generator.py:1133`) and on replay compares every row
  property, refusing a changed one (`engine/handlers.py:5377-5386`)), and CEG replays and creates nothing new.
  Parallel per-load edges cannot arise.
- `source_revision = None` and `expires_at = None` (UP-5). `expires_at` would be honoured only by CEG scoring, never by
  gates or GDS, so it is not a withdrawal mechanism (BLOCKERS P-7).
- `observed_association` = the 5-field key. Always present, because the handler requires
  `observed_association_send_enabled` (UP-6).
- `idempotency_key = eie:relsync:{tenant}:{evidence_ref}:{sha16}` (`packet_router.py:1850-1872`).

## 5. EIE configuration (all default off or empty)

| Setting | Env | Default | Purpose |
|---|---|---|---|
| `l9_observed_association_ingest_enabled` | `L9_OBSERVED_ASSOCIATION_INGEST_ENABLED` | `False` | Advertise, register and run the action. |
| `observed_association_ingest_sources` | `L9_OBSERVED_ASSOCIATION_INGEST_SOURCES_JSON` | `{}` | Provider → allowed Gate-attested source nodes, e.g. `{"odoo": ["odoo"]}`. |
| `observed_association_send_enabled` (existing) | existing | `False` | Must be on, or the action refuses `DISABLED`. |

`l9_observed_association_ingest_enabled` is a **separate, default-off advertise flag**: it gates the action in
`ADVERTISED_ACTIONS` exactly as `l9_enrichment_sweep_enabled` gates `SWEEP_ACTIONS` (`app/main.py:225-249`), and does
not reuse the sweep flag. Before writing the settings code, W3 confirms the env naming against that precedent
(`config.py:214`, contract C-09). Turn it on only where W2's Gate registration is live (GATE-OWN-01, AUDIT F-14).

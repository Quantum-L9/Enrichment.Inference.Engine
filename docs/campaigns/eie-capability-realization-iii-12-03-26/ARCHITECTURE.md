# Architecture decision frontier: Gate-only, Odoo-first observations

Status: PROPOSED, NOT FROZEN OR SEMANTICALLY ADMITTED. This document compares alternatives rather than asserting a final transport binding that has not been approved.

## Actual boundaries

- **Odoo** owns the authoritative CRM facts, domain semantics, record lifecycle, source permissions, consent/data minimization, and any relationship extraction from its own objects. Reuse `plasticos_gate` sole SDK bridge; preserve distinct consumer and sync identities.
- **Gate** owns caller identity, action admission, tenant authorization, transport, action ownership/registration and routing. It does not invent association semantic meaning.
- **EIE** owns generic enrichment/evidence normalization and already can produce a `RelationshipAssertion` from a verified HubSpot association. It does not invent Odoo business roles, CRM contacts, intent or relationship types.
- **CEG** owns tenant `observedfrom` and `refnamespace` mapping validation, graph node and relationship persistence, graph inference and scoring. An 'observed' edge means source-confirmed membership, not commercial relevance.
- **Global semantic authority** remains with actual L9 owner sources. This candidate pack supplies no admitted new action or projection and does not mutate authority.

## Compare two minimal routes before choosing

### Option A: Odoo -> Gate `sync` -> CEG (smallest currently documented route)

Odoo identifies an explicit source association -> `plasticos_gate.send_sync_action` under its existing **sync identity only** -> Gate authorizes the canonical CEG `sync` action -> CEG validates the tenant-declared relationship mapping, endpoint refs and graph write.

Advantages: already-registered action ownership (`sync` -> `ceg`), no EIE inbound action, no new Odoo/EIE network or runtime dependency, simplest causal path. Disadvantages: may require Odoo-specific evidence proof to be constructed inside Odoo rather than EIE; must verify CEG's `sync` payload supports the exact association metadata, source reference, stable evidence identity, and inference/score contract. If these are not available, avoid pretending a bare edge is equivalent to EIE's producer.

**Default evaluation preference:** Try this option first. If its existing contracts fully preserve required provenance, mapping cross-check, replay, lifecycle and consumer score semantics, realize here and keep the EIE observed producer unchanged. That is a valid campaign completion, not a failure to activate code.

### Option B: Odoo -> Gate -> EIE -> Gate `sync` -> CEG (conditional EIE processing hop)

Odoo source proves an association and sends a typed, bounded CRM-association evidence request under a **new, owner-admitted EIE consumer action**, through the *existing* Odoo Gate SDK transport. EIE validates only source evidence, provider-neutral identity, tenant binding, and resolves one approved `observedfrom` mapping. EIE builds the existing `RelationshipAssertion` and calls `PacketRouter.notify_relationship_sync`; Gate independently authorizes the EIE worker -> CEG `sync`; CEG verifies its own tenant spec and writes only an acknowledged edge.

Advantages: reuses EIE evidence/refusal semantics and common provider-neutral normalization across CRMs, no source credentials needed within EIE, allows a future HubSpot/Salesforce producer to use the same Gate ingress. Disadvantages: a new action/owner/payload/consumer permission is currently **NOT RESOLVED**; a second hop adds complexity and may duplicate CEG's existing checks. No implementation before explicit Gate action ownership, EIE handler advertisement, Odoo identity policy and tenant schema contracts are admitted.

**Admission criterion for B:** provide a concrete requirement that fails under Option A but passes under Option B, along with a witness. Examples might include provenance semantics that CEG cannot already enforce or a cross-CRM normalization obligation already owned by EIE. Mere symmetry with the HubSpot producer is not sufficient.

### Rejected shortcuts

1. Odoo -> EIE `/api/v1/enrich`, `/v1/converge`, `/crm/*`, or any direct worker route: prohibited by operator.
2. EIE polls Odoo XML-RPC using the optional `OdooClient` as its primary source: creates a direct ungoverned source network path and extra credentials; no such activation authorized.
3. Put relationship JSON into `converge`'s arbitrary field map: violates existing converge contract and confuses relationship evidence with field enrichment.
4. Route source relationship publication through the Odoo consumer key's `sync` action: rejected by Odoo `gate_client.py`; `odoo-plasticos-sync` is the existing separate identity.
5. Hardcode 'buyer', 'supplier', plastic material/weight/freight meaning in EIE/CEG; domain owner Odoo and CEG tenant spec must provide meaning.
6. Treat existence of a HubSpot producer function or its synthetic integration test as a consumer-facing Gate action: no inbound action is currently advertised.
7. Add a standalone CRM ingestion microservice, scheduler, background worker, storage/journal or parallel Gate client without demonstrated obligation and approved owner.

## Provider-neutral observed-association semantics

A candidate observed source assertion (not a newly frozen wire schema) must be able to explain:

- authenticated provider, tenant, connector/source account, object family, source record IDs and canonical direction;
- an association **actually present** in source as of a known observation time, with source version if provider has one;
- association type/key with immutable namespace, and a tenant-approved mapping, not caller-chosen graph edge name;
- stable evidence reference and idempotency key scoped to tenant + provider/account + association key + endpoints + direction;
- state `observed`, polarity positive, confidence 1.0 only for **membership certainty**, not sales intent, compatibility, purchasing likelihood or scoring relevance;
- provenance and source reference, with no leaked secrets or unnecessary PII in logs, transport or graph;
- independent CEG acknowledgment, positive/negative outcome and duplicate replay. A transport timeout is not a confirmed graph write; `false` or missing ack is not `SYNCED`;
- source deletion/reversal/supersession behavior: Unknown until an owner contract explicitly establishes reliable full-snapshot or change-data semantics. Do not infer absence from a failed read or partial page.

## Source truth must be demonstrated per Odoo association

Potential evidence classes (EXAMPLES ONLY, not operator-approved semantic mapping): `res.partner.parent_id` company/branch linkage, `crm.lead.partner_id` opportunity-to-account association, and explicitly governed facility-to-partner relation. They are not automatically business-affinity, ownership, buyer/supplier roles or deal influence. The Odoo owner must select actual model fields, inspect access rights and record rules, and approve an explicit provider association key. Only the tenant spec may bind that key to the relationship endpoint.

A single object ID is not a meaningful global graph identity. Determine how Odoo record ids are namespace-scoped across database, company, tenant, connector and model. Enforce stable normalization consistent with CEG's `refnamespace` contract. Never coalesce `res.partner:1` from two databases or a contact and company with id `1`.

## Concurrency and cross-repo dependencies

| Concern | Actual / proposed owner | Must be verified before code |
|---|---|---|
| Source association extraction and read rules | `cryptoxdog/IB-Odoo_19` | Model fields, company access, `sudo` avoidance, cron vs explicit invocation, stable identity, data minimization |
| Odoo Gate egress and two-key caller identities | `IB-Odoo_19/plasticos_gate` | Action caller policy, no second SDK import, no direct worker URL, retry and idempotency |
| New EIE consumer action (only if Option B) | Constellation.Gate + EIE | Exact owner, action class, static/manifest registry, EIE `ADVERTISED_ACTIONS`, runtime handler, payload, caller policy and rollout compatibility |
| Existing EIE association conversion | EIE | Provider-neutral refactor does not regress HubSpot; avoid duplicate `RelationshipAssertion` models |
| Tenant mapping and observed relationship semantics | CEG tenant-domain owner | `observedfrom`, `refnamespace`, endpoint schema, CEG mirror check, graph node existence |
| Graph sync and acknowledgment | CEG via Gate | Writer identity, immutable mapping, no false positive on partial/ambiguous ack |
| Graph outcome and score utility | CEG / consumer | Real measured query/score improvement, not mere storage counter |
| EIE Campaign II | EIE, separate campaign | Shared packet router, convergence/ingress, rule/evidence write sets; enforce a clean integration order |
| Operational acceptance Campaign I | CTO / EIE-Odoo-Gate-CEG owners | Do not alter its pinned release and green acceptance evidence without requalification |

## Owner choice and risk

**Candidate preference:** Option A when it can uphold the evidence guarantees; Option B only on a source-demonstrated unmet obligation. A candidate action name, schema or new file must not be preemptively introduced into production repositories by this pack. Preserve every existing provider registration; avoid feature flag, permission and network changes without owner authorization.

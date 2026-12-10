# Architecture: Odoo CRM ingress through Gate into EIE, first capability observed associations

The route is settled (OD-2) and is not reopened (OD-12, OD-14 §6). This file says where each piece lives and why, and
which existing contract each piece consumes.

## 1. Route

```text
Odoo (plasticos_gate, consumer node "odoo", key odoo-plasticos-v1)
  └─ action observed-association-ingest  ──►  Constellation.Gate
        (signature, policy node == "odoo", tenant ∈ policy.tenants, action ∈ policy.actions,
         re-authors the packet: origin_kind=gate, original_source_node="odoo", re-signed)
  └─►  EIE  /v1/execute (SDK runtime; gate_ingress middleware: origin_kind == gate, key-id binding)
        handler observed-association-ingest
          1. flags on? (UP-6)                     else refuse DISABLED
          2. provider bound to attested caller?   else refuse PROVIDER_NOT_BOUND        ← OD-8
          3. Odoo adapter: structural translation → ObservedAssociationFact             ← OD-14 §2
          4. neutral core: resolve tenant mapping from EIE's spec mirror → RelationshipAssertion
          5. PacketRouter.notify_relationship_sync  ──►  Constellation.Gate  action sync
  └─►  CEG handle_sync: refnamespace check, observedfrom cross-check (D-9), MERGE with evidence_ref identity,
        per-type (_tenant, evidence_ref) uniqueness  ──►  ack {success, synced_count, created_count, replayed_count}
  ◄── EIE maps the ack to a result status; Gate returns it to Odoo; Odoo marks its outbox row
```

All inter-node traffic is Gate-mediated (OD-5, OD-14 §6). Nobody calls EIE or CEG directly.

## 2. Responsibilities (OD-3, OD-14 §2)

| Node | Owns in this capability | Must not do |
|---|---|---|
| **Odoo** | Which associations exist (for UP-9: which facility pairs have a closed load); extraction; resolving each endpoint to one facility; company isolation; private-partner visibility; record identity; direction (which side is `from`); deciding when a contribution is invalid (OD-16); publishing through `plasticos_gate`. | Send business meaning that EIE would interpret. Publish with superuser visibility and no access filter (OD-6). |
| **Gate** | Signature, caller policy, tenant binding, one action registration, routing, re-authoring and re-signing. | Inspect the payload (Gate treats payloads as opaque, ADR-GATE-003). |
| **EIE** | A **reusable Odoo CRM ingress adapter**: structural translation of Odoo record references and association descriptors into provider-neutral facts. The **provider-neutral core**: binding the provider to the attested caller, resolving the tenant mapping, building the `RelationshipAssertion`, sending it, interpreting the ack. | Hold any Odoo business word or rule (`exclusion`, `facility`, `supplier`, `buyer`, `plasticos` never appear in EIE code). Hold a list of Odoo models. Hold an ontology. Hold credentials. Call Odoo. |
| **CEG** | Graph identity, relationship type and direction (tenant spec), mapping verification (`observedfrom`), persistence, replay identity, reconciliation of withdrawn evidence (OD-16), Louvain communities and scoring. | Accept a row its own tenant spec does not declare. |

Domain meaning, i.e. what a closed-load facility pair *is* in the graph, comes only from the governed tenant
specification. The domain owner declares it there (UP-9, gate G3); no node infers it.

## 3. EIE module layout (UP-3, UP-4, UP-6; finalized at G0)

The adapter is a reusable Odoo CRM ingress adapter whose **first and only capability in this campaign** is observed
associations (OD-14 §2). No other ingestion capability is built, and no abstraction layer is added beyond what one
provider and one capability need.

| Module (new unless noted) | Holds | Must not hold |
|---|---|---|
| `app/services/crm/observed_association_core.py` | `ObservedAssociationFact` (frozen: `provider`, `from_object_type`, `from_record_id`, `to_object_type`, `to_record_id`, `category`, `type_id`); `observed_evidence_ref(tenant, contract, fact)`; `assert_observed_association(...)`. Code is **moved, not rewritten**, from the producer's provider-free parts (`observed_relationship_producer.py:87-126`, :162-192, :226-237, :241-373). | Any provider name or read. It must not import `observed_relationship_producer`. |
| `app/services/crm/observed_relationship_producer.py` (existing, staged) | HubSpot pre-validation, read and matching. It builds a fact with `provider="hubspot"` and delegates to the core. Its `PROVIDER`, source-ref format and resolve-before-read order are unchanged. | A changed `evidence_ref` digest for HubSpot (pinned by tests :409 and :438). |
| `app/services/crm/odoo_ingress.py` | The Odoo adapter. It validates the Odoo-structural payload (`CONTRACTS.md` §2), translates model names to object-type tokens and the source model to a category (UP-4), and builds the fact plus an Odoo `source_ref`. | Model allow-lists, business words, direction logic, credentials, XML-RPC. It must not import `odoo_client.py` (the writeback client, OD-4). |
| `app/engines/observed_association_ingest.py` | The action handler: flag gate, provider binding from `packet.provenance.original_source_node`, dispatch to the one adapter, result mapping to the wire result, typed refusals. | Tenant from the payload (tenant comes only from `packet.tenant.org_id`, EIE-SEC-01). |
| `app/core/config.py` (existing) | `l9_observed_association_ingest_enabled: bool = False`; `observed_association_ingest_sources: dict[str, list[str]] = {}` from `L9_OBSERVED_ASSOCIATION_INGEST_SOURCES_JSON`. | Defaults that admit anything. |

Registration follows the sweep precedent exactly ([lanes/W3_EIE_ODOO_ADAPTER.md](lanes/W3_EIE_ODOO_ADAPTER.md)
§Registration): the action is advertised and registered only while its flag is on.

Why a separate core module: `tests/unit/test_eie_native_e6_observed_association.py:474` and :491 forbid any runtime
module from importing the staged producer. The handler must reach the shared logic without that import, so the shared
logic has to live outside the producer.

## 4. Contracts consumed, not created (OD-14 §1)

| Need | Existing contract consumed | Owner | Change |
|---|---|---|---|
| Relationship row to CEG | CEG relationship `sync` row, built by EIE `RelationshipAssertion` | CEG (IC-1) | None |
| Type, direction, labels | Tenant spec `sync.endpoints[]`, `observedfrom`, `refnamespace` | Domain owner via CEG (IC-2) | Declaration only, at G3 (UP-9) |
| Edge meaning | `TRANSACTED_WITH` ontology edge, plasticos pack (UP-9, provisional; OD-15's conditions apply) | Domain owner (IC-6) | None. G3 confirms the meaning is compatible. |
| Association key | 5-field key, grammar IC-3 | CEG, mirrored by EIE | None |
| Expiry | `expires_at` (IC-5) | CEG | None. Honoured by scoring only, never gates or GDS; not a withdrawal mechanism (BLOCKERS P-7). |
| Withdrawal | None exists for relationship evidence. Assess CEG D3 (scalar and inferred) with the CEG CTO first (OD-16). | CEG CTO | Production blocker; no mechanism is added in this campaign's development units. |
| Transport | `TransportPacket`, Gate consumer action, Gate `sync` seam | Gate / Gate_SDK | One new action registration (W2) |
| Ingress payload Odoo → EIE | **New, but a transport payload, not a semantic contract**: `l9.observed_association_ingest/v1` ([CONTRACTS.md](CONTRACTS.md)) | EIE (action owner) | New. It carries Odoo structural references only, and every semantic field maps one-to-one onto the existing key and row. |

The ingress payload is the only new artifact. It is the smallest carrier that lets an Odoo-structural fact reach the
adapter. It adds no semantics: no field in it has meaning beyond what the existing association key and relationship row
already carry.

## 5. Trust chain (OD-8)

1. **Odoo → Gate.** Gate verifies the signature. Then the signer's `source_node` must equal `policy.node` (`odoo`), the
   tenant must be in `policy.tenants`, the action must be in `policy.actions`, the caller may not claim `origin_kind=gate`,
   and any caller-supplied `original_source_node` must equal the signer (Gate `ingress_validator.py:166-276`).
2. **Gate → EIE.** Gate re-authors the packet: `original_source_node = "odoo"`, `origin_kind = gate`, re-signed
   (`dispatch.py:99-125`). EIE's `gate_ingress` middleware admits only Gate-originated packets with a bound key id
   (`gate_ingress.py:42-63`).
3. **EIE binding.** The handler admits `payload.provider == p` only if `packet.provenance.original_source_node` is in
   `observed_association_ingest_sources[p]`. An empty map, a missing provenance, or a mismatch is refused **before**
   any mapping resolution or send. A different consumer key (any node other than those listed for `odoo`) therefore
   cannot impersonate the Odoo provider.
4. **EIE → CEG.** The row carries the association key (`observed_association_send_enabled` must be on, UP-6). CEG
   refuses any key its own `observedfrom` does not declare, **before persisting**.
5. **What CEG can and cannot see.** CEG attests only `enrichment-engine` as the sync writer (IC-9). The Odoo origin of
   a row is EIE's assertion, backed by step 3. This limit is accepted under OD-8 ("Reuse existing enforcement where
   sufficient") and recorded in [AUDIT.md](AUDIT.md) F-9. It is not hidden.

Gate does not bind any payload field to the envelope tenant. EIE never reads a tenant from the payload: the payload
contract forbids a tenant key, and the handler uses `packet.tenant.org_id` only.

## 6. Route A, and why it is not the route (OD-12)

**Route A**: Odoo adds relationship rows to its existing `sync` payload, sent with the sync identity
`odoo-plasticos-sync-v1` directly through Gate `sync` to CEG.

**Why Route A is technically sufficient for graph writes:**
- CEG's relationship sync accepts rows from any authorized `sync` caller.
- CEG maps `odoo-plasticos-sync` to `observed` provenance (Gate `docs/contracts/sync-route.md:61-62`, :139-142). Gate
  therefore attests the Odoo origin all the way to CEG, which is stronger than Route 1's step 5.
- No EIE change and no new Gate action would be needed.

**Why the operator requires EIE-owned translation anyway (OD-1, OD-2, OD-3):**
- **One translation seam for every CRM.** HubSpot already reaches CEG through EIE's provider-neutral evidence path
  (`evidence_ref` identity, mapping resolution, D-9 cross-check, ack interpretation). Route A would give Odoo a second,
  Odoo-specific path into the same graph contract, so each CRM would end up with its own relationship-writing logic.
- **CEG's relationship schema stays out of Odoo.** Under Route A, Odoo code would have to know the tenant edge names,
  the evidence-ref identity and the association-key grammar. Under Route 1, Odoo publishes only structural facts.
- **Evidence semantics stay in EIE** (OD-14 §2: "Generic enrichment and evidence processing belong in EIE").

The cost of Route 1 is §5 step 5. It is accepted, not reopened.

## 7. Non-goals (OD-10, OD-14 §2, §6)

- No other Odoo ingestion (leads, contacts, orders, activity), and no HubSpot or Salesforce push ingress.
- No new edge, label, node type, ontology or semantic primitive. No grammar change to the association key.
- No change to HubSpot or Salesforce behaviour. No use of the Odoo XML-RPC writeback client.
- No n-ary inference, no hierarchical synthesis, no Campaign IV scope.
- No production flag, key, deployment config, Neo4j upgrade or paid call.
- No relationship withdrawal mechanism in the development units. Withdrawal is a production blocker with a set
  direction (OD-16, BLOCKERS P-7), designed with the CEG CTO.

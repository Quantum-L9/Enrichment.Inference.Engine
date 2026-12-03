# Revision-bound source census: relevant seams, not exhaustive

Frozen observation time: 2026-12-03 ~18:15 UTC. Exact GitHub branch heads at lookup:

| Repository | Default branch | Inspected SHA |
|---|---|---|
| Quantum-L9/.github | main | `95015fcb19fa5125073d38b1f706088676853598` |
| Quantum-L9/Enrichment.Inference.Engine | main | `1a639d173e5815e9d55bbf76c4cb07e2225eb298` |
| Quantum-L9/Constellation.Gate | main | `142dec4950be30e152dfa15211c6620e6993fc1a` |
| cryptoxdog/IB-Odoo_19 | Staging | `0b24cd9d5ced6f5967b2bb6f5769dc94410e8962` |
| Quantum-L9/Cognitive.Engine.Graphs | main | `84bd422d45d01b86fc92034ccacf92307a766346` |

Every link below is to the exact SHA, not floating `main`.

## EIE observed relationship producer: implemented but HubSpot-bound

- [`app/services/crm/observed_relationship_producer.py`](https://github.com/Quantum-L9/Enrichment.Inference.Engine/blob/1a639d173e5815e9d55bbf76c4cb07e2225eb298/app/services/crm/observed_relationship_producer.py): 374 lines; `PROVIDER = "hubspot"`; types `ObservedAssociationKey`, `ObservedRelationshipResult`, `ProducerStatus`; `produce_observed_relationship` accepts a `HubSpotClient` and validates HubSpot canonical numeric record IDs; reads one HubSpot association, constructs `RelationshipAssertion`, uses `PacketRouter.notify_relationship_sync` to send CEG `sync` via Gate. It is explicit/operator invoked, unscheduled, and does not mutate CRM. `SYNCED` requires CEG ack; mirror-only mappings are not CEG-verified until CEG cross-checks. It does not expose a consumer Gate ingress action. Status: EXISTING, NOT ODOO-CAPABLE AS WRITTEN.
- [`app/engines/observed_association_contract.py`](https://github.com/Quantum-L9/Enrichment.Inference.Engine/blob/1a639d173e5815e9d55bbf76c4cb07e2225eb298/app/engines/observed_association_contract.py): tenant spec `sync.endpoints[].observedfrom` binds provider association keys; node `refnamespace` binds graph reference identity. Mapping resolves before provider read; ambiguity/mirror drift fails closed. No provider-neutral source mapping may silently bypass this.
- [`tests/integration/test_observed_relationship_producer.py`](https://github.com/Quantum-L9/Enrichment.Inference.Engine/blob/1a639d173e5815e9d55bbf76c4cb07e2225eb298/tests/integration/test_observed_relationship_producer.py): synthetic HubSpot HTTP server -> EIE function -> signed Gate -> CEG sync -> Neo4j -> CEG scoring. Real transport/graph in harness; synthetic provider and tenant data. **Important gap:** it starts by calling the EIE function, so it does not prove Odoo/consumer -> Gate -> EIE inbound ingress.
- [`docs/contracts/dependencies/hubspot-crm.yaml`](https://github.com/Quantum-L9/Enrichment.Inference.Engine/blob/1a639d173e5815e9d55bbf76c4cb07e2225eb298/docs/contracts/dependencies/hubspot-crm.yaml): existing HubSpot association API and outcomes; requires HubSpot credentials only for live HubSpot operations, NOT for Odoo lane.

## EIE CRM adapters: registry exists, but existing OdooClient is not the desired ingress

- [`app/services/crm/__init__.py`](https://github.com/Quantum-L9/Enrichment.Inference.Engine/blob/1a639d173e5815e9d55bbf76c4cb07e2225eb298/app/services/crm/__init__.py): eagerly imports `OdooClient`, `HubSpotClient`, `SalesforceClient`, registering built-in adapters. Preserve all three.
- [`app/services/crm/providers.py`](https://github.com/Quantum-L9/Enrichment.Inference.Engine/blob/1a639d173e5815e9d55bbf76c4cb07e2225eb298/app/services/crm/providers.py): enum includes `odoo`, `salesforce`, `hubspot`, registry intentionally open.
- [`app/services/crm/base.py`](https://github.com/Quantum-L9/Enrichment.Inference.Engine/blob/1a639d173e5815e9d55bbf76c4cb07e2225eb298/app/services/crm/base.py): provider-neutral records, connector and tenant scoped identity, typed read failures, guarded write permit and acknowledgment. It deliberately does not own Gate transport or connector authority.
- [`app/services/crm/odoo_client.py`](https://github.com/Quantum-L9/Enrichment.Inference.Engine/blob/1a639d173e5815e9d55bbf76c4cb07e2225eb298/app/services/crm/odoo_client.py): an existing 322-line `OdooClient` using credential-bound XML-RPC with `defusedxml`. Supports read/query/metadata, guarded update-by-id and refuses unsafe create/upsert. This client is an OPTIONAL OUTBOUND writeback target; its presence does not prove ingress from Odoo through Gate. Do not build a duplicate XML-RPC client.
- [`docs/contracts/dependencies/odoo-crm.yaml`](https://github.com/Quantum-L9/Enrichment.Inference.Engine/blob/1a639d173e5815e9d55bbf76c4cb07e2225eb298/docs/contracts/dependencies/odoo-crm.yaml): explicitly calls XML-RPC connector optional `writeback`, disabled by default; states live PlasticOS EIE flow is Odoo -> Gate -> EIE via `converge` and no direct EIE HTTP. EIE's old `odoo_modules/plasticos_research_enrichment` is NOT installed in the live Odoo app.
- [`config/crm/odoo_mapping.yaml`](https://github.com/Quantum-L9/Enrichment.Inference.Engine/blob/1a639d173e5815e9d55bbf76c4cb07e2225eb298/config/crm/odoo_mapping.yaml): mapping of `res.partner` and `crm.lead` fields for optional writeback. NOT a governed observed-relationship association mapping. Its fields may not all exist in the target Odoo revision; current target compatibility remains unproven.
- [`app/main.py`](https://github.com/Quantum-L9/Enrichment.Inference.Engine/blob/1a639d173e5815e9d55bbf76c4cb07e2225eb298/app/main.py): Gate-advertised actions include `converge`, `graph-inference-result`, `enrich`, `enrich-and-sync` and conditional sweep pair, NOT a CRM observed-relationship action. Existence of internal HTTP endpoints is not authorization to call them from CRM consumers.
- [`app/engines/handlers.py`](https://github.com/Quantum-L9/Enrichment.Inference.Engine/blob/1a639d173e5815e9d55bbf76c4cb07e2225eb298/app/engines/handlers.py): `handle_converge` implements canonical request/response, not a documented relationship-assertion ingress envelope. Do not overload `converge` with an invented payload.

## Gate owns routing, not payload semantics

- [`routing/hand_curated_owners.py`](https://github.com/Quantum-L9/Constellation.Gate/blob/142dec4950be30e152dfa15211c6620e6993fc1a/constellation-gate/src/constellation_gate/routing/hand_curated_owners.py): action owner `converge`/`enrich` = EIE; `sync` = CEG; sweep action pair = EIE. No hand-curated observed-relationship EIE ingress action.
- [`routing/action_ownership.py`](https://github.com/Quantum-L9/Constellation.Gate/blob/142dec4950be30e152dfa15211c6620e6993fc1a/constellation-gate/src/constellation_gate/routing/action_ownership.py): canonical action-owner partition and registry; unknown action advertisement refused. Gate may also register manifest-derived actions, so any proposed new action requires a fresh, complete ownership census before concluding 'not registered'.
- [`docs/contracts/enrichment-sweep-route.md`](https://github.com/Quantum-L9/Constellation.Gate/blob/142dec4950be30e152dfa15211c6620e6993fc1a/docs/contracts/enrichment-sweep-route.md): established consumer -> Gate -> EIE pattern for two actions, caller policy, idempotency and denial. It is a transport design precedent, NOT an already admitted CRM-association contract.

## Existing Odoo ingress: preserve and reuse

- [`plasticos_gate/services/gate_client.py`](https://github.com/cryptoxdog/IB-Odoo_19/blob/0b24cd9d5ced6f5967b2bb6f5769dc94410e8962/plasticos_gate/services/gate_client.py): sole Odoo Gate SDK import/egress. Two separated caller identities: consumer `odoo` (match/converge plus specifically admitted extra actions) and `odoo-plasticos-sync` (only `sync`). No HTTP shortcut.
- [`docs/adr/ADR-011-intelligence-action-topology.md`](https://github.com/cryptoxdog/IB-Odoo_19/blob/0b24cd9d5ced6f5967b2bb6f5769dc94410e8962/docs/adr/ADR-011-intelligence-action-topology.md): accepted routing Odoo -> Gate `match` -> CEG, Odoo -> Gate `converge` -> EIE; bypass prohibited. `converge` stays enrichment action; `match` stays matching, and relationship sync must obey dedicated identity.
- [`plasticos_gate/services/gate_allowlists.py`](https://github.com/cryptoxdog/IB-Odoo_19/blob/0b24cd9d5ced6f5967b2bb6f5769dc94410e8962/plasticos_gate/services/gate_allowlists.py): existing field allowlists govern CRM enrichment, not automatically observed graph association vocabulary.
- [`plasticos_enrichment/models/enrichment_sweep.py`](https://github.com/cryptoxdog/IB-Odoo_19/blob/0b24cd9d5ced6f5967b2bb6f5769dc94410e8962/plasticos_enrichment/models/enrichment_sweep.py): existing gated candidate selection and review path for EIE sweeps; do not overload this as a relationship publication path without a proved contract.

## CEG tenant-semantic owner

- [`engine/config/tenant_mapping.py`](https://github.com/Quantum-L9/Cognitive.Engine.Graphs/blob/84bd422d45d01b86fc92034ccacf92307a766346/engine/config/tenant_mapping.py): `observedfrom`, `refnamespace`, and `evidencerelevance` are tenant domain spec declarations. Actual scoring relevance activates only for `reviewed` or `production` spec version stages; association certainty != commercial relevance.

## Global L9 authority observation

- [`semantics/canonical_sources.yaml`](https://github.com/Quantum-L9/.github/blob/95015fcb19fa5125073d38b1f706088676853598/semantics/canonical_sources.yaml) and [`semantics/authority_model.yaml`](https://github.com/Quantum-L9/.github/blob/95015fcb19fa5125073d38b1f706088676853598/semantics/authority_model.yaml): candidates are not canonical, and neither compilation nor validation implies admission.
- [`semantics/projection_profiles.yaml`](https://github.com/Quantum-L9/.github/blob/95015fcb19fa5125073d38b1f706088676853598/semantics/projection_profiles.yaml): contains the `l9.projection/gar-architecture-observer@1` profile. No emitted projection bundle/digest/source-closure verification was obtained. Do not claim the GAR projection was verified or consumed.

## Facts vs inferences vs unknowns

**Observed:** the Odoo XML-RPC client exists; the registry has all three providers; live Odoo has one Gate SDK bridge; HubSpot observed producer is callable as function and sends graph evidence through Gate; CEG has tenant-governed observed mapping; Gate has no observed action in hand-curated owner list; EIE does not advertise one.

**Inference:** reusing Odoo-side extraction + Gate transport may require less code and fewer credentials than enabling direct EIE-to-Odoo XML-RPC reads. An Odoo-specific observed evidence normalization adapter could reuse EIE's generic `RelationshipAssertion` and mapping logic if a Gate inbound action is admitted.

**Unknown / must prove:** any existing *manifest* action sufficient for inbound CRM associations; current deployed Gate version; Odoo Staging or Production operational availability; relevant Odoo business relation candidates with authoritative source meaning; tenant-reviewed domain spec; caller roles and action policies; CEG relationship write ack/graph persistence for Odoo associations; real output consumed by Quantum Match; current upstream operational acceptance closure; latest heads at campaign execution time.

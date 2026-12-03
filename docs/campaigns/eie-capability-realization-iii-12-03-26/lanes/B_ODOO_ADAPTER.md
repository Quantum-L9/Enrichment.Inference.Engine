# Lane B: Odoo-first CRM source adapter, Gate-only ingress

Status: DISCOVERY/COMPARISON; IMPLEMENTATION CONDITIONAL.

## Existing state (do not rebuild)

`OdooClient` and `config/crm/odoo_mapping.yaml` already exist inside EIE, as part of the optional **outbound XML-RPC writeback** connector. It supports reads, record normalization and permit-bound update-by-id but is not the current PlasticOS ingress pipeline. The EIE CRM provider registry loads `odoo`, `hubspot` and `salesforce`, and `CRMRecordRef` carries tenant/connector/provider account identity.

`IB-Odoo_19/plasticos_gate/services/gate_client.py` is the sole live SDK bridge, carrying converge/sweep through Gate. `send_sync_action` uses a distinct authorized Odoo publisher identity. These are the first implementation candidates, not a new Odoo RPC SDK or a new worker.

## Objective

One controlled Odoo source association with stable provider-neutral record identities and typed evidence can enter the governed constellation via Gate; existing adapters remain intact and future adapters still follow the same route. Do not require an external HubSpot/Salesforce account.

## Discovery checklist

B01. Census all `OdooClient` call sites: distinguish optional trusted writeback from any live Odoo source reads. Audit `CRMClientBase`/`FieldMapper` registry, connector activation flags and credential provenance. Do not repurpose an outbound connector into direct ingest.

B02. Inspect Odoo model APIs, installed modules, company/tenant access checks, and source relationship availability. Determine which exact association to transmit and whether Odoo's own producer (already authenticated internally) can assert it without an XML-RPC credential round trip.

B03. Verify that the one `plasticos_gate` SDK path constructs and signs every outgoing action, including any observed-evidence transport, and no add-on imports Gate SDK a second time. Odoo's consumer identity cannot send `sync`. Keep the existing separate sync identity; any additional consumer action requires explicit Gate `CallerPolicy` admission.

B04. Check Gate's canonical owner registry and manifest registrations. If a new action is unavoidable, request exact owner and consumer-action classification at Gate before EIE implementation. No action name is decided by this pack. No implicit alias to `converge`.

B05. Design a minimal bounded provider-neutral assertion input. Prefer existing `CRMRecordRef` and `RelationshipAssertion` shapes after confirming compatibility, not a new general-purpose broker schema. Never accept caller-supplied arbitrary edge types; use tenant mapping.

B06. Inspect any Odoo mapping file references that do not actually exist on IB-Odoo_19 `Staging` and reconcile *only* fields touched by selected source association. Do not widen CRM profile mapping or writeback allowlists.

B07. Preserve built-in `HubSpotClient` and `SalesforceClient` registration, normalization, read/write error semantics, and all existing tests. Keep integrations disabled or synthetic when credentials are absent; absence of accounts is not a failing acceptance prerequisite.

## Required test cases

- Odoo provider remains registered exactly once; HubSpot and Salesforce remain available in the registry after import and under feature-off conditions.
- A caller trying `httpx` or a direct EIE URL as CRM ingress is rejected by structural and real-network tests; only Gate's documented address is used.
- A source record normalization collision across tenants or Odoo DBs fails or produces distinct namespaced identities.
- No Odoo source record, or an authorization denial, does not become 'empty associations' or a graph observation.
- Unknown model/field/association is refused; disallowed field/writeback attempt fails closed; no CRM writes occur in read-only observation path.
- Odoo source -> signed Gate -> (EIE, if B admitted) -> signed Gate -> CEG -> graph acceptance works with test evidence; exactly one durable relation and one replay id.
- Failing Gate caller policy, missing action ownership, wrong destination worker, bad signatures, wrong tenant, stale mapping and transport ambiguity prevent success.
- Existing Odoo enrichment sweep, converge v2 and review-only writeback tests remain green; no direct worker network regression.

## Close condition

Return one minimal code delta or explicit `NOT_NEEDED`: either the Odoo adapter already does all it needs at the source/Gate boundary, or a concrete missing read/normalization capability is proven. Do not activate XML-RPC writeback to satisfy a source-ingestion request.

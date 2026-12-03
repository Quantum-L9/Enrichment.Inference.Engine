# Operator decision register (2026-12-03)

| ID | Type | Decision/observation | Consequence |
|---|---|---|---|
| D1 | EXPLICIT OPERATOR DECISION | N-ary inference: DEFER. | No tests, adapter wiring, runtime exposure, implementation or activation in this campaign. Existing tests stay untouched. |
| D2 | EXPLICIT OPERATOR DECISION | Observed CRM relationships are a next strategic capability. | Work from real CRM association facts, authenticated source and governed CEG graph edges; not speculative relationships or intent inference. |
| D3 | EXPLICIT OPERATOR DECISION | Prioritize Odoo CRM; the operator has no HubSpot or Salesforce account. | First operational implementation and real acceptance must use Odoo. No HubSpot/Salesforce credentials or live calls as gates. |
| D4 | EXPLICIT OPERATOR DECISION | Keep existing HubSpot and Salesforce adapters. | No removal, disabled-by-default breaking change or regressions; synthetic coverage remains. |
| D5 | EXPLICIT OPERATOR DECISION | All CRM adapters accept inbound data through Constellation.Gate; nobody calls EIE directly. | No new direct EIE API/SDK calls, ports or endpoint shortcuts. Gate action ownership, caller policy, registration and node identity must be checked. |
| D6 | EXPLICIT OPERATOR DECISION | Add/fix Odoo adapter. | Inspect what already exists; complete only missing source-ingestion concerns, reuse Odoo's Gate SDK bridge and EIE's provider-neutral types. Do not duplicate existing writeback connector. |
| D7 | EXPLICIT OPERATOR DECISION | Hierarchical synthesis: still DEFER. | Remains with PlasticOS Semantic Kernel future joint campaign; no scope expansion. |
| C1 | RETAINED CONTEXT | Campaign I lanes sweep, corrective retrieval and governed schema evolution merged; operational acceptance was distinct. | New campaign must not silently reopen earlier release blockers or change convergence contracts. |
| C2 | RETAINED CONTEXT | Campaign II includes outcome feedback, rule consolidation, provider intelligence, data hygiene. | Coordinate write sets; do not assume independence or substitute this campaign for Campaign II. |
| C3 | RETAINED CONTEXT | Odoo owns domain-specific business meaning; EIE generic enrichment/evidence; CEG graph/score; Gate routes and authorizes. | PlasticOS mapping/association semantics live with Odoo and tenant domain spec, not hardcoded EIE. |
| P1 | ARCHITECTURAL PROPOSAL, NOT YET APPROVED | Resolve Odoo association mapping through existing `observedfrom` + `refnamespace` contract before any graph sync. | Requires an admitted Odoo provider association grammar and identical EIE/CEG tenant mapping. |
| P2 | ARCHITECTURAL PROPOSAL, NOT YET APPROVED | Prefer Odoo-native fact extraction and Gate transport rather than EIE polling Odoo XML-RPC. | Test if existing Gate `sync` to CEG is sufficient; do not design new EIE action until its necessity is proven. |

## Explicitly not decided

- The exact new Gate action name, payload schema, adapter caller identity, tenant relationship vocabulary, or schema admission.
- Whether the best Odoo observed-relationship path needs an EIE processing hop or can use the existing Odoo sync identity through Gate to CEG.
- Whether any Odoo production tenant already has published mapping declarations and provisioned relationship node endpoints.
- Any direct Odoo credential use by EIE; no credentials provided.
- Deployment authorization, live data handling approval, paid calls, production flags or promotion.

No assistant recommendation may be misrepresented as an accepted operator decision. A new canonical action/semantic meaning must be explicitly reviewed/admitted at its owner.

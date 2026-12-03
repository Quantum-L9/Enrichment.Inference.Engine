# Lane A: observed CRM associations -> governed graph relationships

Status: DISCOVERY/COMPARISON ADMITTED AS PLANNING; CODE CHANGES CONDITIONAL.
Priority: strategic capability, after minimal route proof.

## Existing state

`app/services/crm/observed_relationship_producer.py` already reads one authenticated HubSpot association, resolves the tenant's declared mapping before provider read, creates stable `evidence_ref` / `source_ref`, proposes a `RelationshipAssertion`, and returns `SYNCED` only if `PacketRouter.notify_relationship_sync` receives a CEG ack through Gate. This logic is HubSpot-specific (`PROVIDER='hubspot'`, HubSpot numeric record ID rules). `tests/integration/test_observed_relationship_producer.py` already proves the synthetic HubSpot -> EIE invocation -> Gate -> CEG -> Neo4j -> local score seam, but not CRM consumer -> Gate -> EIE inbound. Observed relationship publication is not a live Gate-advertised inbound EIE action.

## Objective

Source-verified Odoo association, tenant-approved mapping, graph edge with evidence/provenance and measurable CEG consumer outcome. The goal is not to invent relationships, run social/CRM inference or turn co-occurrence into a business relationship.

## Discovery obligations

A01. Identify Odoo CRM relation semantics at actual model/migration revision and company record rules, e.g. an approved parent/child account relationship or lead-to-account link. Document true source owner, field, direction and access rights; examples alone are not authority.

A02. For each candidate, enumerate typed provider source assertion key, tenant+connector+object namespace, source and target record IDs, relation validity, empty/nonexistent/ambiguous/reversed outcomes. Distinguish missing association from failed read.

A03. Inspect CEG tenant spec for one unique `observedfrom` mapping and both node `refnamespace` bindings. The caller supplies no graph edge label. Any duplicate/reverse/unknown mapping fails closed *before* an external read or graph call.

A04. Determine whether existing Odoo Gate `sync` -> CEG can transport all evidence, mapping cross-check and ack semantics. If yes, keep EIE unmodified and relocate source projection to Odoo. If no, prove the missing invariant and propose one minimal Gate-routed EIE action.

A05. Verify graph endpoints exist with exact tenant refs; a missing endpoint must not create a phantom node/edge or report success. Preserve CEG's actual receipt distinction between ack and indeterminate transport.

A06. Examine lifecycle: repeated same observation, source update, source deletion and stale association, exact same idempotency ref, and no inferred delete from partial source search. Label unresolved deletion protocol `Unknown` until owner supplies source completeness/revision evidence.

## Paired proof requirements

- No source observation: zero graph calls and zero fabricated edges.
- One valid association: one deduplicated observed edge, correct directed type, stable evidence id, source/tenant/connector identity, CEG receipt.
- Twice replay: one logical edge and identical evidence identity.
- Another tenant's identical numeric Odoo record ids: independent graph identities and no cross-tenant edge.
- Association with wrong source direction or undeclared provider key: refusal before graph write.
- Missing graph endpoint: `NOT_ACKNOWLEDGED`, never `SYNCED`.
- Gate 403, transport timeout, worker failure packet: distinct typed outcomes and no false positive.
- CEG mirror drift: report rejection; never downgrade to mirror-only 'verified'.
- 'Observed' association membership confidence does not become interest or financial likelihood.
- Business value: at least one graph query or scoring consumer sees the edge with controlled positive difference; no reduction of unrelated graph integrity.
- HubSpot's existing synthetic tests continue to pass unchanged. No HubSpot token required.

## Allowed write frontier, when authorized

Prefer to modify only the minimum owner: Odoo source projection or EIE's provider-neutral conversion function, its existing relationship assertion module, and narrowly relevant tests. Gate action ownership and EIE advertised-handler surface are touched ONLY for proved Option B after explicit contract admission. No schema mutation or direct EIE HTTP route. If other owner work is required, issue a bounded handoff, do not cross-write.

## Definition of done

Either (1) complete source-to-CEG observed edge through Gate with verified tenant mapping and consumption, or (2) close the EIE-specific lane with `RELOCATE_TO_ODOO_OR_CEG` when Option A suffices. Never claim implementation completeness solely because the HubSpot function exists.

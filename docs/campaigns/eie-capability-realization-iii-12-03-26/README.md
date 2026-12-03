# EIE Capability Realization III: Odoo-first CRM relationships

Status: CANDIDATE_CAMPAIGN_PACK / ARCHITECT_REVIEW_READY / NOT_EXECUTION_ADMITTED
Prepared: 2026-12-03. Scope: capability realization after EIE Campaign I and II.

## Bottom line
Two proposed active lanes: (A) Odoo-first observed CRM relationships and (B) the existing Odoo CRM adapter's integration/normalization through the Gate-only ingress boundary. HubSpot and Salesforce stay installed and test-covered; neither requires accounts or credentials for this campaign. N-ary inference and hierarchical synthesis are DEFERRED, not targets for code changes or experimental activation.

There is already an `OdooClient` in EIE, but its current declared role is *optional XML-RPC writeback*, not Odoo-to-EIE ingest. The existing `produce_observed_relationship` function is explicitly HubSpot-specific and has no production ingress action. `IB-Odoo_19` already sends `converge` / sweep traffic exclusively via its Gate_SDK bridge. Reuse the latter; do not claim that the former establishes a usable inbound adapter.

## Nonnegotiable routing rule

    Odoo/other CRM consumer -> Gate -> EIE [EIE-owned action, if duly admitted]
    EIE -> Gate -> CEG sync [existing authorized worker route]

Never `Odoo/consumer -> EIE HTTP` or `Odoo/consumer -> EIE SDK/host` directly. The independent optional XML-RPC connector in EIE currently reaches *outbound* to Odoo for permit-bound writeback; do not activate that as an ingestion shortcut, and investigate any requirement to retire or reclassify it separately. No new direct inbound path to EIE may be introduced or enabled.

## Reading order

1. `OPERATOR_INTENT.md`: explicit decisions vs assumptions.
2. `SOURCE_CENSUS.md`: exact pinned repository evidence, confirmed facts, and unknowns.
3. `ARCHITECTURE.md`: candidate options, Gate routing, ownership, trust boundaries, conflicts.
4. `CAMPAIGN.md`: phases, dependency graph, tasks, cross-repo handoffs and scope fences.
5. `lanes/A_OBSERVED_RELATIONSHIPS.md` and `lanes/B_ODOO_ADAPTER.md`: scoped tasks, acceptance and exit criteria.
6. `ACCEPTANCE.md`: test census, negative safety cases, measured outcomes.
7. `DEFERRED.md`: n-ary and hierarchical decisions and future entry requirements.
8. `HANDOFF.md`: direct CTO/Claude Code assignment; never interpret as validated execution permission.
9. `SHA256SUMS`: archive content digest manifest.

## Evidence and assurance

Source paths were read via the connected GitHub repository API at immutable SHAs (listed in `SOURCE_CENSUS.md`). The research is a *bounded relevant-seam source investigation*, not an exhaustive repository audit, not a full GAR projection consumption, not producer-validated EvidenceAssessment, not semantic compiler output, and not live conformance. Canonical source registry/authority model/projection-profile text was read; the produced and attested GAR architecture observer projection was not independently resolved or verified. Therefore architectural placement is a proposal pending owner review, and no runtime change, PR, merge, credential provisioning, payment or deployment was executed.

## Success definition

A verified Odoo-controlled, tenant-declared CRM association can be submitted *only through Gate*, validated by EIE against a single authoritative domain mapping, proposed back through Gate to CEG, and acknowledged/persisted as an observed graph relationship with stable identity, provenance, idempotency, tenant isolation, negative-case fail-closed behavior and a demonstrable consumer or measurable graph outcome. A narrower direct `Odoo -> Gate -> CEG` solution must be considered first if it satisfies the same requirements without EIE mutation. In that case, the EIE adapter lane may close with consolidation or no-code recommendation.

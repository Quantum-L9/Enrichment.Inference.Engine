# Operator decisions binding this pack

This pack is self-contained. It supersedes, and does not reference, the candidate packs once proposed in
Quantum-L9/Enrichment.Inference.Engine#533 (Campaign III "Odoo-first CRM relationships" and Campaign IV "residual
closure"). The operator directed that #533 be closed and forgotten (OD-13). Every decision from those packs that
still binds is restated below in full, so no reader needs them.

Ids here are **pack-local** (`OD-n`). They are not yet campaign-ledger entries
(`.l9/cto-mode/decisions.json`, schema `l9.cto-decisions/v1`, rendered for this campaign in
`docs/campaigns/eie-capability-realization-ii-12-03-26/DECISIONS.md`). Gate **G0** in [EXECUTION.md](EXECUTION.md)
enters them into the ledger with the ids the ledger assigns. Do **not** use `D14`: open PR #532 cites a `D14` that
is not on `main` ([PHASE0_REBIND.md](PHASE0_REBIND.md) §4). Nothing here is backdated.

## A. Decisions given 2026-12-03 in governed session `session_01FYrDGXC4pZSp5Gtk5BuULu`

| Id | Decision | Operator words (verbatim extract) |
|---|---|---|
| OD-1 | EIE gets an Odoo **port/adapter** with **no Odoo logic**. | "Enrichment.Inference.Engine gets an odoo port/adapter no odoo logic" |
| OD-2 | Route: **Odoo pushes via Constellation.Gate.** `Odoo → Constellation.Gate → EIE translation adapter → Constellation.Gate (sync) → CEG` | "Select Option 1, Odoo pushes via Constellation.Gate." |
| OD-3 | Fixed responsibilities. **Odoo:** CRM data, association extraction, access control, company isolation, visibility filtering, record identities, source revisions; publishes through its existing Gate SDK bridge. **Gate:** authentication, caller authorization, action registration, routing; introduces the smallest necessary EIE-owned action through existing registration mechanisms. **EIE:** provider-neutral validation and translation of association facts into the existing `RelationshipAssertion` contract, reusing the existing producer, mapping resolver and `PacketRouter`; no Odoo business rules, no independent relationship ontology, no CRM credentials. **CEG:** graph identity, relationship semantics, tenant-spec authority, mapping verification, persistence, scoring; relationship type, direction, node labels and relevance come from the governed tenant spec. | "No Odoo business rules, independent relationship ontology or CRM credentials." |
| OD-4 | EIE's existing Odoo XML-RPC client (`app/services/crm/odoo_client.py`) is a separate optional writeback capability, not the ingress adapter. HubSpot and Salesforce adapters and their contracts are preserved; neither needs credentials or live activation. | "Do not confuse it with the required Gate-ingress association adapter." |
| OD-5 | No consumer invokes EIE directly; all ingress passes through Gate. | "No consumer may invoke EIE directly. All ingress must pass through Gate." |
| OD-6 | **Isolation.** Odoo enforces company and private-partner visibility before publishing. No copied superuser sync pattern without access filtering. Negative tests prove cross-company and private-record associations cannot leak. | "Do not copy a superuser-based synchronization pattern without proper access filtering." |
| OD-7 | **First fixture:** an association between two existing, authorized **facility partners** with already established graph nodes. Lead→partner and parent-company relationships are separately scoped follow-ups needing endpoint identity and node-type proof. | "Select the first implementation fixture as an association between two existing, authorized facility partners with already established graph nodes." |
| OD-8 | **Trust.** A valid Gate caller identity is not sufficient to impersonate an arbitrary CRM provider. Bind the claimed provider to an authorized source identity or other Gate-verified provenance. Refuse mismatches and fabricated provenance before graph persistence. Reuse existing enforcement where sufficient. | "Bind the association's claimed provider to an authorized source identity or other Gate-verified provenance contract." |
| OD-9 | Verify the listed blockers independently (Neo4j Enterprise, the three CEG pack names, `observed_at`, pre-existing endpoints, existing `sync` authorization/signing/ack/idempotency/tenant isolation). Separate production-release blockers from development blockers. **Never** carry an observation timestamp as `source_revision` without an explicit compatible contract. | "Never disguise an observation timestamp as a source revision without an explicit compatible contract." |
| OD-10 | **Campaign IV stays a distinct residual campaign.** Reconcile #531, #532, #534 before touching overlapping EIE implementation files, preserving their changes and classifying conflicts by file, semantic owner and contract. III does not reopen IV; IV does not alter the new ingress contract. N-ary inference and hierarchical synthesis stay deferred and are not expanded because an independent PR touches a dormant module. Resolve #532's D14 against the real register; never invent or backdate. Non-conflicting discovery, synthetic fixtures and comparative tests may run in parallel. | "Do not expand either scope because another independent PR touches a dormant module." |
| OD-11 | **Sequence:** (1) rebind SHAs and authority; (2) revise the plan; (3) prove the Odoo source association model, identity, privacy filters and existing node identities; (4) define the minimal EIE ingress payload and Gate action, reusing current contracts; (5) implement the smallest provider-neutral EIE adapter; (6) verify EIE → Gate `sync` → CEG with positive ack and accurate refusal states; (7) negative tests: cross-tenant, provider impersonation, mapping drift, missing endpoints, duplicate delivery, malformed input, unauthorized writeback; (8) no regression to Odoo `converge`/`match`/`sync` or HubSpot/Salesforce; (9) Campaign IV only after shared paths are reconciled. | "An HTTP 200 or successful Gate transport is not proof that CEG persisted a valid relationship. Require end-to-end evidence." |
| OD-12 | **Publication and authority.** Use existing approved publication governance. No merge, production activation, paid operation or infrastructure upgrade is authorized. Each work unit names its writable repository and the evidence for its authorization; this is not blanket permission to mutate EIE, Gate, Odoo and CEG. The plan shows the route-A analysis, why it suffices for graph writes, and why the operator nevertheless requires EIE-owned translation. Do not reopen the route because the simpler route also works. | "This is not blanket permission to mutate all four." / "Do not reopen the route decision merely because the simpler route also works." |
| OD-13 | **This pack supersedes #533 entirely.** It is published as a new PR without the source packs; #533 is closed and forgotten. It must be CTO-execution-ready and detailed enough to avoid errors and redo. | "i want the revised consolidated improved audited and fixed plan as a new pr to supersede 533 entirely - you must make it cto execution ready, rich, detailed enough to avoid errors mistakes and redo's" / "NO new means without the source packs … i want to close 533 and forget it and use YOUR PACK" |

## B. Earlier operator decisions carried forward (originally recorded 2026-12-03 in the superseded packs)

Restated here because the source is retired. Where section A changes one, the change is named.

| Id | Decision | Status |
|---|---|---|
| OD-P1 | **N-ary inference: DEFER.** No tests, adapter wiring, runtime exposure, implementation or activation in this campaign. Existing tests stay untouched. | In force (OD-10) |
| OD-P2 | **Observed CRM relationships are the next strategic capability.** Work from real CRM association facts, authenticated sources and governed CEG graph edges; never speculative relationships or intent inference. | In force |
| OD-P3 | **Prioritize Odoo CRM.** The operator has no HubSpot or Salesforce account. The first operational implementation and real acceptance use Odoo. No HubSpot/Salesforce credentials or live calls are gates. | In force |
| OD-P4 | **Keep the existing HubSpot and Salesforce adapters.** No removal, no disabled-by-default breaking change, no regression; synthetic coverage remains. | In force (OD-4) |
| OD-P5 | **All CRM adapters accept inbound data through Constellation.Gate; nobody calls EIE directly.** No new direct EIE API/SDK calls, ports or endpoint shortcuts. | In force (OD-5) |
| OD-P6 | **Add/fix the Odoo adapter.** Inspect what exists; complete only missing source-ingestion concerns; reuse Odoo's Gate SDK bridge and EIE's provider-neutral types; do not duplicate the writeback connector. | In force, **sharpened by OD-1/OD-2**: the adapter is an EIE Gate-ingress translation port with no Odoo logic |
| OD-P7 | **Hierarchical synthesis: still DEFER.** Remains with the future joint PlasticOS Semantic Kernel campaign; no scope expansion. | In force (OD-10) |

Retained context, not decisions: Campaign I lanes (sweep, corrective retrieval, governed schema evolution) merged;
its operational acceptance is separate and must not be silently reopened. Campaign II (outcome feedback, rule
consolidation, provider intelligence, data hygiene) is in flight in #531, #532 and #534. Odoo owns domain business
meaning; EIE owns generic enrichment/evidence; CEG owns graph and score; Gate routes and authorizes.

## C. Carried-forward HOLD recommendations (not operator decisions)

These were proposals in the retired residual pack, never confirmed by the operator. They stay HOLD here; only their
resumption prerequisites are recorded ([lanes/IV_RESIDUALS.md](lanes/IV_RESIDUALS.md) §Holds).

- CRM writeback stays disabled pending a trusted connector, approval, journal and owner.
- MCP serving stays held pending a real consumer and a Gate boundary.
- The synthetic simulation bridge stays an offline test/demo artifact.

## D. What these decisions do not authorize

- Merging any PR, enabling any production flag, provisioning credentials or keys, paid provider calls, or upgrading
  Neo4j (OD-12).
- Writing to Gate, Odoo or CEG before gate **G2** in [EXECUTION.md](EXECUTION.md) records the operator's
  per-repository write authorization for the specific work unit.

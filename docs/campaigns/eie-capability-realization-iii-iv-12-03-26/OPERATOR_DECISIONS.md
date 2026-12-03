# Decision register: what binds this pack, and on whose authority

This pack is self-contained. It supersedes, and does not reference, the candidate packs once proposed in
Quantum-L9/Enrichment.Inference.Engine#533 (Campaign III "Odoo-first CRM relationships" and Campaign IV "residual
closure"). The operator directed that #533 be closed and forgotten (OD-13).

Every entry below carries exactly one **provenance class**. Read the class before acting on the entry.

| Class | Meaning | May an executor act on it? |
|---|---|---|
| **OP** | Explicit operator decision. The quoted words are the operator's own, copied from a user message in governed session `session_01FYrDGXC4pZSp5Gtk5BuULu` on 2026-12-03. | Yes. |
| **AR** | Architectural recommendation the assistant presented and the operator explicitly selected. The selection is OP; the content was assistant-authored. | Yes, as selected. |
| **IC** | Implementation constraint: a fact of the code at the pinned SHAs ([PHASE0_REBIND.md](PHASE0_REBIND.md)), with file and line evidence. It is not a decision. Re-verify it at G1. | Yes, after G1 re-verifies it. |
| **UP** | Unapproved proposal written by the assistant. It has **no authority** until the operator answers it at the gate named. | No. Each UP names its gate. |
| **CU** | Carried from the superseded #533 packs as "operator decisions", but not re-established in this session. The assistant cannot verify its provenance. | Only after G0 confirms it in the operator's words. Otherwise drop it. |

Ids are **pack-local** (`OD-n`, `IC-n`, `UP-n`). They are not campaign-ledger entries (`.l9/cto-mode/decisions.json`,
schema `l9.cto-decisions/v1`, ending at `D13` on `main` e44d211). Gate **G0** ([EXECUTION.md](EXECUTION.md)) enters
the OP entries into the ledger under caller-chosen ids starting at the first id unused on `main` and on every open PR
branch (`D15` at planning time), and asks the operator each UP and CU. Do **not** use `D14`:
three open PRs cite three different meanings for it, and none is on `main` ([PHASE0_REBIND.md](PHASE0_REBIND.md) §4).
Nothing here is backdated.

## A. Operator decisions (OP), verbatim

The quotes are exact extracts. "Decision" is the assistant's one-line index of the quote; where the two differ, the quote
governs.

| Id | Class | Decision (index) | Operator words (exact extract) |
|---|---|---|---|
| OD-1 | OP | EIE gets an Odoo port/adapter with no Odoo logic. | "https://github.com/Quantum-L9/Enrichment.Inference.Engine gets an odoo port/adapter no odoo logic" |
| OD-2 | OP selecting AR | Route: Odoo pushes through Gate. Option 1 was presented by the assistant. | "Decision: Select Option 1, Odoo pushes via Constellation.Gate." / "The required route is: `Odoo → Constellation.Gate → EIE translation adapter → Constellation.Gate (sync) → CEG`" |
| OD-3 | OP | Responsibilities of Odoo, Gate, EIE and CEG. | "Odoo: Owns CRM data, association extraction, access control, company isolation, visibility filtering, record identities and source revisions. Publish association facts using its existing Gate SDK bridge." / "Gate: Owns authentication, caller authorization, action registration and routing. Introduce the smallest necessary EIE-owned action through its existing registration mechanisms." / "EIE: Owns provider-neutral validation and translation of association facts into the existing `RelationshipAssertion` contract. Reuse the existing relationship producer, mapping resolver and `PacketRouter` where applicable. No Odoo business rules, independent relationship ontology or CRM credentials." / "CEG: Owns graph identity, relationship semantics, tenant-spec authority, mapping verification, graph persistence and downstream scoring. Relationship type, direction, node labels and relevance must derive from the governed tenant specification, not from Odoo-specific code in EIE." |
| OD-4 | OP | The existing Odoo XML-RPC client is writeback, not ingress. HubSpot and Salesforce are preserved. | "The existing Odoo XML-RPC client is primarily a separate, optional writeback capability. Do not confuse it with the required Gate-ingress association adapter." / "Preserve existing HubSpot and Salesforce adapters and their contracts. Neither requires account credentials or live activation in this campaign." |
| OD-5 | OP | Gate-only ingress. | "No consumer may invoke EIE directly. All ingress must pass through Gate." |
| OD-6 | OP | Isolation is Odoo's, proven by negative tests. | "Odoo must enforce company and private-partner visibility before publishing. Do not copy a superuser-based synchronization pattern without proper access filtering. Add negative tests proving cross-company and private-record associations cannot leak." |
| OD-7 | OP, **narrowed by OD-14 §3** | First fixture: two facility partners. | "Select the first implementation fixture as an association between two existing, authorized facility partners with already established graph nodes. This minimizes dependencies. Keep lead-to-partner and parent-company relationships as separately scoped follow-ups requiring endpoint identity and node-type proof." |
| OD-8 | OP | Trust: bind the provider claim to Gate-verified provenance. | "A valid Gate caller identity must not be sufficient to impersonate arbitrary CRM providers. Bind the association's claimed provider to an authorized source identity or other Gate-verified provenance contract. Refuse mismatches and fabricated source provenance before graph persistence. Reuse existing enforcement where sufficient." |
| OD-9 | OP | Verify the blockers; observation time only through a verified contract. | "Preserve observation time through the existing, verified source-revision contract if semantically valid. Never disguise an observation timestamp as a source revision without an explicit compatible contract." / "Separate existing production-release blockers from implementation-development blockers." |
| OD-10 | OP, **narrowed by OD-14 §5** | Campaign IV stays distinct. N-ary inference and hierarchical synthesis stay deferred. D14 is reconciled honestly. | "Keep Campaign IV as a distinct residual capability campaign." / "Reconcile open PRs #531, #532 and #534 before touching overlapping EIE implementation files. Preserve their actual changes and classify conflicts by file, semantic owner and contract." / "N-ary inference and hierarchical synthesis remain deferred by these campaigns. Do not expand either scope because another independent PR touches a dormant module." / "Resolve PR #532's D14 citation against the actual decision register. Do not invent or backdate an approval." / "Allow nonconflicting discovery, synthetic fixtures and comparative tests to run in parallel." |
| OD-11 | OP | Nine-step sequence; HTTP 200 is not proof. | "1. Rebind the current repository SHAs and applicable governing authority. … 9. Complete Campaign IV's independent work only after shared implementation paths are reconciled." / "An HTTP 200 or successful Gate transport is not proof that CEG persisted a valid relationship. Require end-to-end evidence." |
| OD-12 | OP | Publication and authority. Route A is shown, not reopened. | "No merge, production activation, paid operations or infrastructure upgrades are authorized by this decision." / "This is not blanket permission to mutate all four." / "The revised plan must show the original Option A analysis, why that route is technically sufficient for graph writes, and why the operator nevertheless requires EIE-owned translation for the product architecture." / "Do not reopen the route decision merely because the simpler route also works." |
| OD-13 | OP | This pack supersedes #533 with no source packs. #533 is closed. | "i want the revised consolidated improved audited and fixed plan as a new pr to supersede 533 entirely - you must make it cto execution ready, rich, detailed enough to avoid errors mistakes and redo's" / "that's how i get drift later - NO new means without the source packs otherwise i'd have you commit your version to 533 - i want to close 533 and forget it and use YOUR PACK" |
| OD-14 | OP | Six bounded corrections (below), applied throughout this pack. | Quoted per section below. |

The instruction in the same message (its §6) "Keep the revised audited plan with PR #533 … as a separately identified execution-plan addendum"
was itself superseded by OD-13 in the operator's later words, and is not in force.

### OD-14: corrections of 2026-12-03 (exact extracts)

1. **Canonical semantic integrity.** "Do not introduce any new semantic primitive, relationship ontology or duplicate
   contract." / "RelationshipAssertion is an existing implementation contract, not automatically a canonical semantic
   primitive. Verify its ownership, compatibility and relationship to existing canonical semantics before mandating its
   reuse." / "If an existing authoritative contract already expresses the required meaning, consume that contract. Do
   not introduce a parallel representation or extend a frozen contract without separate approval." Resolved by
   IC-1 and IC-2 below.
2. **Adapter scope.** "EIE gets a reusable Odoo CRM ingress adapter, not a relationship-only architectural component."
   / "Observed CRM associations are the first bounded implementation capability. Do not hardcode the adapter
   architecture around facility partners, PlasticOS or relationships alone." / "Keep provider-specific structural
   translation at the adapter boundary. Generic enrichment and evidence processing belong in EIE. Domain business
   meaning belongs to the authoritative domain owner and is consumed through governed tenant specifications." / "Do
   not build additional ingestion capabilities or speculative abstraction layers during this campaign."
3. **First fixture.** "The facility-to-facility association is a preferred low-dependency fixture, conditional on a
   real, source-verifiable Odoo association and an existing tenant-declared mapping." / "Do not fabricate a
   relationship, invent a semantic mapping or add a graph node type simply to satisfy the fixture." / "If no legitimate
   facility-to-facility association exists, select the smallest real association that satisfies the existing contracts
   and report any necessary dependency." Resolved by IC-6 and dependency [BLOCKERS.md](BLOCKERS.md) D-1 (with P-3).
4. **Decision provenance.** "Distinguish explicit operator decisions, approved architectural recommendations,
   implementation constraints and unapproved proposals." / "Only label wording as a verbatim operator decision when the
   governed session actually establishes that provenance." / "Do not promote assistant-generated recommendations into
   operator authority without confirmation." Applied in this register.
5. **Dependency reconciliation.** "Rebind #531, #532 and #534 against current repository state during Phase 0." /
   "Block implementation only on demonstrated shared write paths, contract dependencies or actual merge-dependent
   obligations." / "Independent work may proceed concurrently. Related work may stack against exact predecessor
   revisions where permitted." / "Do not impose a blanket wait for all three PRs to merge."
6. **Settled boundaries.** "Odoo pushes through Gate." / "EIE owns translation, not Odoo business logic." / "CEG owns
   graph interpretation, persistence and scoring." / "All inter-node traffic remains Gate-mediated." / "Preserve
   HubSpot and Salesforce adapters." / "Campaign IV remains independently scoped." / "N-ary inference and hierarchical
   synthesis remain deferred." / "No production activation or infrastructure expansion is implied." / "Do not reopen
   the selected architecture or introduce additional scope."

## B. Implementation constraints (IC)

These are code facts at the pinned SHAs, not decisions. Each has an id that [ACCEPTANCE.md](ACCEPTANCE.md) and the lane
briefs cite.

| Id | Constraint | Evidence |
|---|---|---|
| IC-1 | `RelationshipAssertion` is an **EIE implementation dataclass**. It builds one row of CEG's relationship `sync` contract. The owner of that contract is CEG. `.github` at 95015fc defines no relationship or association semantic primitive. Reusing it therefore consumes CEG's existing contract; it does not create one. All the fields this campaign needs already exist (`subject_*`, `relation_type`, `object_*`, `evidence_ref`, `source_ref`, `confidence`, `assertion_status`, `polarity`, `source_revision`, `expires_at`, `observed_association`), so **no extension is needed or permitted**. | EIE `app/engines/packet_router.py:1673-1698`; EIE `docs/contracts/data/graph-schema.yaml:13` (`owner: Cognitive.Engine.Graphs (CEG)`), :49-56; EIE `app/engines/observed_association_contract.py:1-25` ("The authority is the tenant domain spec as CEG validates it"); CEG `engine/sync/generator.py:1002-1008`, :1117-1120 (unknown row keys refused); `.github/semantics/contracts.yaml` and `vocabulary.yaml` contain no relationship or association entry. |
| IC-2 | Relationship type, direction and endpoint labels come from the **tenant spec** (`sync.endpoints[]` with `targetedge`/`fromnode`/`tonode` plus `observedfrom`, and node `refnamespace`). EIE reads its lockstep mirror and fails closed; CEG validates its own copy. No second mapping source exists or may be added. | EIE `observed_association_contract.py:4-25`, :231-311; CEG `engine/config/schema.py:1052-1077`. |
| IC-3 | Association-key grammar (identical in EIE and CEG): provider `[a-z][a-z0-9_-]{1,31}`; object type `[a-z][a-z0-9_]{0,63}\|\d+-\d+` (**no dots**, so `res.partner` fails and `res_partner` passes); category `[A-Z][A-Z0-9_]{0,63}`; type id a non-bool int ≥ 1; exactly five keys. A grammar change would need a lockstep change in both repositories plus the mirror test, and is **out of scope**. | EIE `observed_association_contract.py:39-47`, :109-113; CEG `schema.py:1052-1077`; EIE `tests/contracts/test_observed_association_mirror_contract.py:82-104`. |
| IC-4 | Graph refs are `<refnamespace>:<record id>`. The namespace grammar `[a-z0-9_.-]{1,64}` allows dots. CEG refuses an endpoint id outside the declared namespace (`_ref_defect`). | CEG `engine/sync/generator.py:1198-1235`; EIE `observed_association_contract.py:43`. |
| IC-5 | Time fields. `source_revision` is an optional free string (≤ 512 characters) stored ON CREATE, with no defined meaning and no monotonicity. **A different revision on the same `evidence_ref` is refused.** The only accepted time field is `expires_at` (ISO-8601 with a UTC offset). No `observed_at` field exists, and unknown row keys are refused. | CEG `generator.py:1008`, :1082-1095, :1138-1139, :1328; CEG `engine/handlers.py:5358-5366`. |
| IC-6 | The plasticos domain pack declares two Facility→Facility ontology edges: `EXCLUDED_FROM` (DIRECTED, `managedby: sync`, category `exclusion`, "Facility A is excluded from matching with Facility B", read by gate `exclusion_check`) and `TRANSACTED_WITH` (DIRECTED, `managedby: sync`, category `transaction`). **Neither the CEG design pack nor EIE's mirror `domains/plasticos/spec.yaml` declares a relationship sync endpoint, an `observedfrom` key, or a Facility `refnamespace`.** | CEG `tests/fixtures/design_packs/plasticos/spec.yaml` edges block (`EXCLUDED_FROM`, `TRANSACTED_WITH`) and :406-411; `grep targetedge\|observedfrom\|refnamespace` over both specs finds none. |
| IC-7 | Odoo `plasticos.match.exclusion` is a **stored, human-authored** pair `supplier_partner_id → buyer_partner_id`, unique per pair, with `active` and `expiry_date`. Nothing forces either partner to be a facility. Sister sites (two sites sharing `parent_id`) are **derived** from the hierarchy, not stored as an association. | Odoo `plasticos_matching/models/match_exclusion.py:16-33`, :63-68, :82-85; `plasticos_facility_profile/models/res_partner.py:175-197`. |
| IC-8 | Odoo's facility node id is `res.partner:<id>`, sent under the configured id property. | Odoo `plasticos_gate/services/gate_sync.py:192-199`, :417. |
| IC-9 | Gate gives EIE one attested caller identity: `packet.provenance.original_source_node` on a Gate-signed child packet. EIE's installed SDK exposes that attribute. CEG attests only `enrichment-engine` for EIE's onward `sync`. | Gate `routing/dispatch.py:99-125`, `boundary/ingress_validator.py:199-242`; EIE SDK `constellation_node_sdk/gate/policy.py:53`. |
| IC-10 | The CEG relationship ack must show `status == "success"`, `synced_count == 1` and `created_count + replayed_count == 1`. A row sent to CEG with its association attached (`observed_association_send_enabled`, default off) is cross-checked against CEG's own `observedfrom`. A row with no matching declaration is refused as `ObservedAssociationRejectedError`, which EIE reports as `MAPPING_REJECTED_BY_CEG`. | EIE `packet_router.py:501-537`, :1875-1894; CEG `handlers.py:2146-2155`, :5511-5517; EIE `app/core/config.py:135-141`. |

## C. Carried entries (CU), to confirm at G0

These were recorded as operator decisions in the superseded packs. This session did not re-establish them. G0 asks the
operator to confirm each one in their own words; any entry not confirmed is dropped.

| Id | Entry | Status in this session |
|---|---|---|
| OD-P1 | N-ary inference: DEFER. | **Re-established by OD-10 and OD-14 §6 (OP).** No G0 question needed. |
| OD-P2 | Observed CRM relationships are the next strategic capability; work only from real association facts. | CU. Consistent with OD-14 §2 and §3. G0 confirms. |
| OD-P3 | Prioritize Odoo CRM; no HubSpot or Salesforce account exists; no live HubSpot or Salesforce call is a gate. | CU. Partly re-established by OD-4 ("Neither requires account credentials or live activation"). G0 confirms the remainder. |
| OD-P4 | Keep the HubSpot and Salesforce adapters, with no regression. | **Re-established by OD-4 and OD-14 §6 (OP).** |
| OD-P5 | All CRM ingress goes through Gate. | **Re-established by OD-5 and OD-14 §6 (OP).** |
| OD-P6 | Add or fix the Odoo adapter; do not duplicate the writeback connector. | CU, **superseded in substance by OD-1, OD-4 and OD-14 §2 (OP).** No G0 question needed. |
| OD-P7 | Hierarchical synthesis: DEFER. | **Re-established by OD-10 and OD-14 §6 (OP).** |

Context, not decisions: Campaign I lanes (sweep, corrective retrieval, governed schema evolution) merged. Campaign II
(outcome feedback, rule consolidation, provider intelligence, data hygiene) is in flight in #531, #532 and #534.

## D. Unapproved proposals (UP)

The assistant wrote these. They have no authority until the operator answers them at the gate named. The plan is built
so that the recommended answer causes no rework, and the alternative answer changes only the units named.

| Id | Proposal | Recommendation | Gate | Units affected by a different answer |
|---|---|---|---|---|
| UP-1 | **First fixture = Odoo `plasticos.match.exclusion` → CEG `EXCLUDED_FROM`.** This is the only stored Facility↔Facility association in Odoo with a matching domain-owner-declared edge. Sister sites are derived (fabrication under OD-14 §3). `TRANSACTED_WITH` comes from commercial events, not a CRM association. `parent_id` needs a Company node type, which OD-14 §3 forbids adding. | Accept, conditional on UP-2. | G0 | W1, W4, W5 fixture data only. |
| UP-2 | **Mapping admission (dependency BLOCKERS D-1).** The domain owner adds to the plasticos tenant spec, in the CEG pack and EIE's lockstep mirror: (a) Facility `refnamespace: res.partner` (IC-4, IC-8); (b) a relationship sync endpoint `targetedge: EXCLUDED_FROM`, `fromnode: Facility`, `tonode: Facility`; (c) one `observedfrom` key `{provider: odoo, fromobjecttype: res_partner, toobjecttype: res_partner, associationcategory: PLASTICOS_MATCH_EXCLUSION, associationtypeid: 1}`. This consumes the existing `EXCLUDED_FROM` meaning and introduces no new edge, label or ontology. **The campaign may not make this change on its own authority.** The domain owner must approve it, because publishing an exclusion edge changes what CEG's `exclusion_check` gate excludes. | The operator, as domain owner, approves or refuses it. | G3 | If refused: W4 and W5 run only on the existing synthetic test tenant pattern; BLOCKERS D-1 and P-3 stay open. |
| UP-3 | **Gate action name `observed-association-ingest`**: one consumer action owned by `eie`, provider-neutral, specific to this one capability. | Accept. | G0 | W1, W2, W3 constants. |
| UP-4 | **Odoo structural translation rule**, applied only in EIE's Odoo adapter: model `a.b.c` → object type `a_b_c`; association category = the source model token in upper snake (`plasticos.match.exclusion` → `PLASTICOS_MATCH_EXCLUSION`); type id `1` (Odoo has no numeric association type ids); direction = the payload's `from`/`to`, as Odoo's extraction declares it. The adapter carries no list of models, no business words and no direction logic. | Accept. | G0 | W1 payload builder, W3 adapter. |
| UP-5 | **No time field in v1.** `source_revision` is not a verified revision contract (IC-5), and a change of revision on a re-sent fact is refused, so carrying Odoo `write_date` there would disguise observation time (OD-9). `expires_at` *is* an existing, verified contract. An Odoo exclusion's `expiry_date` maps to it only if the domain owner confirms that the meanings match (UP-2 review). | Accept. | G0 (field), G3 (expiry meaning) | W1, W3. |
| UP-6 | **EIE ingress provider binding.** Admit a payload `provider` only when the Gate-attested `packet.provenance.original_source_node` is on that provider's allow-list (`L9_OBSERVED_ASSOCIATION_INGEST_SOURCES_JSON`, default empty, so everything is refused). The action also refuses unless `observed_association_send_enabled` is on, so that CEG cross-checks every row before persisting it (IC-10). This is "existing enforcement" reused (OD-8). An extra CEG-side `writers` binding is **not** proposed: CEG can only ever see `enrichment-engine` (IC-9), so it would add schema surface without new evidence. | Accept. | G0 | W3. |
| UP-7 | **Odoo publisher shape.** A dedicated association outbox model plus an `ir.cron` created `active=False`, a new root ADR-023, and module version bumps. These are "Ask" items under Odoo `AGENTS.md:94-96`. Publishing runs with an explicit company allow-list domain and `is_private = False` filter, never with superuser visibility alone. | Accept as part of G2-Odoo. | G2 | W1. |
| UP-8 | **Retraction.** v1 publishes only active, unexpired exclusions. Deactivating or deleting an exclusion in Odoo does **not** remove the CEG edge; there is no relationship retraction in the reused contract. This is recorded as a production-release blocker (BLOCKERS P-7), not built. | Accept the limitation. | G0 | None in this campaign. |

## E. Carried HOLD recommendations (UP, not decisions)

Proposals from the retired residual pack. The operator never confirmed them; they stay HOLD and are not work.
Resumption prerequisites are in [lanes/IV_RESIDUALS.md](lanes/IV_RESIDUALS.md) §Holds.

- CRM writeback stays disabled until it has a trusted connector, an approval, a journal and an owner.
- MCP serving stays held until it has a real consumer and a Gate boundary.
- The synthetic simulation bridge stays an offline test and demo artifact.

## F. What this register does not authorize

- Merging any PR, enabling any production flag, provisioning credentials or keys, paid provider calls, or upgrading
  Neo4j (OD-12, OD-14 §6).
- Writing to Gate, Odoo or CEG, or EIE product code, before gate **G2** records the operator's write authorization for
  that repository and work unit (OD-12).
- Changing a tenant spec before **G3** (UP-2).
- Treating any UP or CU entry as authority before its gate.

# Decision register: what binds this pack, and on whose authority

This pack is self-contained. It supersedes, and does not reference, the candidate packs once proposed in
Quantum-L9/Enrichment.Inference.Engine#533 (Campaign III "Odoo-first CRM relationships" and Campaign IV "residual
closure"). The operator directed that #533 be closed and forgotten (OD-13).

Every entry below carries exactly one **provenance class**. Read the class before acting on the entry.

| Class | Meaning | May an executor act on it? |
|---|---|---|
| **OP** | Explicit operator decision. The quoted words are the operator's own, copied from a user message in governed session `session_01FYrDGXC4pZSp5Gtk5BuULu` on 2026-12-03 (OD-1 … OD-14) or 2026-12-04 (OD-15 … OD-27; OD-21 onward from the second 2026-12-04 message). | Yes. |
| **AR** | Architectural recommendation the assistant presented and the operator explicitly selected. The selection is OP; the content was assistant-authored. | Yes, as selected. |
| **IC** | Implementation constraint: a fact of the code at the pinned SHAs ([PHASE0_REBIND.md](PHASE0_REBIND.md)), with file and line evidence. It is not a decision. Re-verify it at G1. | Yes, after G1 re-verifies it. |
| **UP** | Unapproved proposal written by the assistant. It has **no authority** until the operator answers it at the gate named. | No. Each UP names its gate. |
| **CU** | Carried from the superseded #533 packs as "operator decisions", but not re-established in this session. The assistant cannot verify its provenance. | Only after G0 confirms it in the operator's words. Otherwise drop it. |

Ids are **pack-local** (`OD-n`, `IC-n`, `UP-n`). They are not campaign-ledger entries (`.l9/cto-mode/decisions.json`,
schema `l9.cto-decisions/v1`, still ending at `D13` on `main` `db2cf4bb`). Gate **G0** ([EXECUTION.md](EXECUTION.md))
enters the OP entries into the ledger under caller-chosen ids starting at the first id unused on `main` and on every
open PR branch (`D15`), and asks the operator each open UP and CU. Do **not** use `D14`: `main` now cites it with two
meanings (merged #531 and #532) and #534's body gave a third, while the ledger has no `D14` entry
([PHASE0_REBIND.md](PHASE0_REBIND.md) §4). Nothing here is backdated.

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
| OD-15 | OP | DQ-1: the `plasticos.match.exclusion` → `EXCLUDED_FROM` fixture is rejected. The quoted conditions apply to any transaction-based fixture; the selection itself is UP-9 (provisional, G3). | "A buyer–supplier-specific exclusion must never inadvertently exclude the buyer from every supplier." / "Do not silently discard legitimate transaction history merely because a record can be reopened." / "Do not publish mutable evidence that cannot subsequently be corrected or withdrawn." / "If the existing transaction model cannot satisfy these requirements, present the smallest viable alternative." / "Do not introduce a new semantic primitive or relationship type." |
| OD-16 | OP | DQ-3: relationship-evidence withdrawal must have a correct lifecycle before production. It is a production blocker. | "Do not assume scalar evidence withdrawal automatically covers relationship withdrawal. Do not introduce a separate relationship-specific mechanism until the existing authoritative mechanisms have been assessed." / "This is a production activation blocker, not a blanket blocker for synthetic adapter development." |
| OD-17 | OP | DQ-4: N16, CEG D3 (JOINT) and CEG D4 (A) are cross-campaign coordination inputs. This pack does **not** record them in the owning repositories; the CEG CTO records CEG's. | "The CEG CTO owns their formal reconciliation, decision recording and implementation. Do not backdate or invent ledger entries. If CEG still records these decisions as open, route the discrepancy to its CTO." |
| OD-18 | OP | DQ-2, DQ-5, DQ-9: answer from existing authority where it already resolves the item. | "Do not manufacture unnecessary operator decisions." |
| OD-19 | OP | #535 corrections authorized; publication through the governed PR mechanism; no merge. Immediate preparation work authorized. | "Publication is authorized through the existing governed PR mechanism. Merging is not authorized by this instruction." / "Do not wait for my answers to unrelated decisions." / "I want to move into implementation, not another planning cycle." |
| OD-20 | OP | Campaign IV: reuse valid evidence; do not reopen or expand. Scope limits of the 2026-12-04 instruction. | "Do not reopen completed capabilities or expand deferred work." / "No production activation, paid provider calls, infrastructure upgrades, new semantic admission or unrestricted product implementation are authorized by this instruction." |
| OD-21 | OP | G0-1: UP-3 … UP-6 confirmed; existing contract shapes preserved. | "G0-1: APPROVED. Confirm UP-3 through UP-6 as documented: `observed-association-ingest`, provider-neutral structural translation, no new observation-time field in v1, and Gate-attested provider identity enforcement. Preserve existing contract shapes." |
| OD-22 (C-K2 ratification) | OP | G0-2: #534's C-K2 change to a P3 deferral on `main` is ratified under this fresh, pack-local id. Any EIE ledger entry is a new `D`-id assigned by the EIE ledger owner at G0 transcription; this pack invents no ledger number and backdates nothing. | "G0-2: RATIFIED. Record the #534 C-K2 P3 deferral under a fresh, unambiguous decision ID. Do not backdate it." |
| OD-23 | OP | G0-3: #537's simulation bridge retirement ratified; census row 35 is "Retired (#537, ratified OD-23)". | "G0-3: RATIFIED. Accept #537's simulation bridge retirement. Update the residual census; do not reopen that completed work." |
| OD-24 | OP | G2: write authorization for five bounded work units (EXECUTION §1a). No merge, no production flag, no paid operation. | "I approve the listed, bounded write scopes for:" / "G2-Gate W2: Gate action registration, ownership, replay policy, registries and tests." / "G2-EIE W3: Provider-neutral Odoo ingress adapter, existing contract integration, flags, fixtures and tests." / "G2-CEG W4-S: Synthetic acceptance tests only. No engine modifications." / "G2-EIE W5-S: End-to-end synthetic rail tests, with verified CEG graph readback." / "G2-EIE Campaign IV rows 23–25: Retirement of the three specified unreachable agents and their obsolete test/CI references, preserving the MCP interfaces and contracts." / "Each authorization is restricted to the listed repository and paths, subject to current authority and repository-specific controls. Rebind exact base revisions before implementation." / "Do not merge, activate production flags or perform paid operations under this authorization." |
| OD-25 | OP | G3: UP-9 is **not admitted** to the production PlasticOS tenant spec. It is the preferred candidate; admission waits on CEG coordination (five questions, §A index). Synthetic acceptance proceeds without G3. G2-Odoo W1 stays deferred. | "Do not admit UP-9 into the production PlasticOS tenant specification yet." / "The closed-load facility-pair aggregate is the preferred candidate, and its source evidence appears stronger than the original transaction proposal." / "However, CEG's Louvain tenant isolation and potential negative scoring effects are material blockers to admitting this association as production matching intelligence." / "Do not add domain-specific scoring policy to CEG's generic engine." / "Synthetic acceptance may proceed without G3. Do not fabricate a real production mapping to unblock development." / "G2-Odoo W1 remains deferred pending the source mapping decision and confirmation of the exact Odoo work-unit scope." |
| OD-26 | OP | CEG coordination: D3, D4, P-11, P-12, P-13 routed to the CEG CTO through the existing campaign coordination mechanism; CEG returns evidence-bound dispositions. | "Route the following directly to the CEG CTO using the existing campaign coordination mechanism:" / "Do not modify CEG's decision ledger from EIE, duplicate its campaign or silently expand its implementation scope." / "CEG must return evidence-bound dispositions and identify whether corrections belong to existing work or a separately authorized lane." |
| OD-27 | OP | Execution: W2, W3, W4-S and rows 23–25 in parallel; W5-S when its predecessor interfaces exist; independent audit per PR; the eight-probe rail's scope is limited. | "Start W2, W3, W4-S and the three-agent retirement work in parallel, subject to actual write-path independence." / "Begin W5-S once its required predecessor interfaces are available; no unnecessary merge wait." / "The eight-probe deterministic rail is accepted as evidence for exactly the revisions and behaviors it tested, not as proof of the new adapter." / "Have the independent auditor validate each implementation PR and the combined cross-engine acceptance." / "Correct the stale provider documentation in its proper owner without enlarging these work units." |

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

### OD-15 … OD-20: the 2026-12-04 instruction (index of the parts not quoted above)

The table quotes are the only exact extracts this pack carries from the 2026-12-04 message. The rest is indexed here in
the assistant's words and must not be cited as the operator's wording. G0 transcribes the full message into the ledger
from the governed session.

- **DQ-1 conditions (OD-15).** The provisional `TRANSACTED_WITH` selection must establish: business meaning; endpoints
  that resolve to the correct facility identities; the six lifecycle checks; enduring fact versus mutable state;
  company isolation and private-record protection; the actual CEG grouping and scoring consequences; deterministic
  identity and de-duplication across multiple transactions. The final mapping is subject to G3. The verification result
  and the smallest viable alternative are UP-9.
- **DQ-3 direction (OD-16).** The source owner decides invalidity. EIE translates and communicates the affected
  contribution via Gate. CEG owns reconciliation, persistence and downstream consequences. Withdrawing one contribution
  must not destroy independently supported relationships. Duplicate and stale withdrawals are safe. Matching and
  scoring stop consuming invalidated evidence. Coordinate with the CEG CTO on reusing or generalizing existing
  lifecycle contracts.
- **DQ-4 inputs (OD-17).**
  - N16: reconcile with the EIE CTO; do not assume the identifier is canonical; reuse valid receipts; rerun only
    invalidated surfaces. EIE `main` now carries a lane N16 (`docs/campaigns/eie-capability-realization-ii-12-03-26/lanes/N16_M2_FIRST_PROOF_RAIL.md`, merged in #536).
  - CEG D3: JOINT, for scalar and inferred evidence withdrawal: stale withdrawals cannot remove newer contributions;
    duplicates are idempotent; downstream state is recomputed; withdrawal is distinct from unknown, conflicting,
    negative, null and known-zero evidence; Gate-mediated; the postal-code counterexample is covered by graph
    persistence and cross-repository tests; no expansion to relationship retraction without establishing compatibility.
  - CEG D4: A, bounded startup and periodic recovery of undelivered inference results: reuse the durable delivery
    records and retry machinery; the `engine/boot.py` change is permitted; idempotency keys preserved; retry
    eligibility, refusals, backoff and tenant isolation respected; no duplicate effects from concurrent workers; bounded
    startup; no new queue, persistence or scheduler; flag default off; acceptance covers restart, interruption after
    remote acceptance but before local ack, Gate unavailable, and duplicate recovery.
- **#535 (OD-19).** Apply the D7 corrections to this pack; keep #535 the sole successor; do not resurrect #533;
  distinguish provisional from admitted decisions; an independent auditor then verifies the corrections in a targeted
  pass against the original findings.
- **Immediate execution (OD-19).** The deterministic-provider rail rerun on isolated infrastructure; the remaining Odoo
  transaction lifecycle checks; comparative-test fixture preparation; the targeted verification; these doc
  corrections; and G2 requests with exact repository and write-path boundaries.
- **Campaign IV (OD-20).** Reconcile proven rows against current `main`; reuse the evidence for rows 2, 5, 6, 7, 10, 14
  and 15; rerun only where a change materially affects the proof; prepare the remaining residual units for dispatch.

### OD-21 … OD-27: the second 2026-12-04 instruction (index of the parts not quoted above)

Assistant's words; cite the table quotes, not this index.

- **G3 coordination questions (OD-25).** With the CEG CTO, establish: (1) tenant isolation in Louvain projections and
  community persistence; (2) exclusion of withdrawn, expired, negative or invalid relationship evidence; (3) actual
  scoring behavior for facilities with and without transaction history; (4) whether `TRANSACTED_WITH` should influence
  matching at all, and under which tenant-declared policy; (5) stable identity and correct retraction behavior when
  source facilities or their eligibility change.
- **Routed items (OD-26).** D3 (JOINT evidence withdrawal, scalar/inference scope distinguished from relationship
  retraction); D4 (A, bounded durable inference-delivery recovery); P-11; P-12; P-13 (BLOCKERS.md).
- **OD-16 wording restored.** The DQ-3 quote now carries the operator's sentence on synthetic development, at the
  operator's instruction in this message.
- **Execution (OD-27).** Publish through `make pr`, run appropriate tests, obtain independent audits; return with
  published PRs, audit results, verified tests, remaining blockers and the smallest next action.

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
| IC-7 | (Evidence for the rejected UP-1.) Odoo `plasticos.match.exclusion` is a **stored, human-authored** pair `supplier_partner_id → buyer_partner_id`, unique per pair, with `active` and `expiry_date`. Nothing forces either partner to be a facility. Sister sites (two sites sharing `parent_id`) are **derived** from the hierarchy, not stored as an association. | Odoo `plasticos_matching/models/match_exclusion.py:16-33`, :63-68, :82-85; `plasticos_facility_profile/models/res_partner.py:175-197`. |
| IC-8 | Odoo's facility node id is `res.partner:<id>`, sent under the configured id property. | Odoo `plasticos_gate/services/gate_sync.py:192-199`, :417. |
| IC-9 | Gate gives EIE one attested caller identity: `packet.provenance.original_source_node` on a Gate-signed child packet. EIE's installed SDK exposes that attribute. CEG attests only `enrichment-engine` for EIE's onward `sync`. | Gate `routing/dispatch.py:99-125`, `boundary/ingress_validator.py:199-242`; EIE SDK `constellation_node_sdk/gate/policy.py:53`. |
| IC-10 | The CEG relationship ack must show `status == "success"`, `synced_count == 1` and `created_count + replayed_count == 1`. A row sent to CEG with its association attached (`observed_association_send_enabled`, default off) is cross-checked against CEG's own `observedfrom`. A row with no matching declaration is refused as `ObservedAssociationRejectedError`, which EIE reports as `MAPPING_REJECTED_BY_CEG`. | EIE `packet_router.py:501-537`, :1875-1894; CEG `handlers.py:2146-2155`, :5511-5517; EIE `app/core/config.py:177` (moved from :135-141). |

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
(outcome feedback, rule consolidation, provider intelligence, data hygiene) is merged: #531, #532 and #534, plus the
follow-ups #536 (N16 rail) and #537 (simulation demo retired).

## D. Unapproved proposals (UP) and their current disposition

The assistant wrote these. An **open** UP has no authority until the operator answers it at the gate named. A UP marked
**resolved** is settled by the OP entry named (OD-18: no manufactured decision); the operator may still override it. A
UP marked **rejected** or **superseded** is not in force.

| Id | Proposal | Disposition (2026-12-04) | Gate | Units affected |
|---|---|---|---|---|
| UP-1 | First fixture = Odoo `plasticos.match.exclusion` → CEG `EXCLUDED_FROM`. | **REJECTED by OD-15.** CEG's `exclusion_check` is not scoped to a supplier–buyer pair, so one edge would exclude the buyer from every supplier; the supplier side is a company, not a facility; and the edge could never be withdrawn. Replaced by UP-9. | — | W1, W4-M, W3-M, W5-P fixture data |
| UP-2 | Mapping admission on `EXCLUDED_FROM` (Facility `refnamespace`, an `EXCLUDED_FROM` sync endpoint, an `observedfrom` key with category `PLASTICOS_MATCH_EXCLUSION`). | **REJECTED by OD-15** with UP-1. The `refnamespace: res.partner` part (IC-4, IC-8) carries over unchanged into UP-9 (b). | — | — |
| UP-3 | Gate action name `observed-association-ingest`: one consumer action owned by `eie`, provider-neutral. | **Confirmed (OD-21).** Earlier reading of OD-3 ("Introduce the smallest necessary EIE-owned action through its existing registration mechanisms"): an implementation choice. The operator may override the spelling; nothing else depends on it. | — | W1, W2, W3 constants |
| UP-4 | Odoo structural translation rule in EIE's adapter: model `a.b.c` → object type `a_b_c`; category = the source model token in upper snake; type id `1`; direction = the payload's `from`/`to`. No model list, business word or direction logic in the adapter. | **Confirmed (OD-21).** Earlier reading of OD-3 and OD-14 §2 (provider-specific structural translation at the adapter boundary) as implementation. The **values** it produces for a given source model are mapping data, admitted at G3 (UP-9 (c)). | G3 (values only) | W1 payload builder, W3 adapter |
| UP-5 | No time field in v1. | **Confirmed (OD-21).** Earlier reading of OD-9 + IC-5. `source_revision` is not a verified revision contract, so Odoo `write_date` is never carried there. `expires_at` stays unused unless G3 confirms a meaning (only CEG scoring honours `expires_at`, never a gate or GDS: BLOCKERS P-7). | G3 (expiry meaning only) | W1, W3 |
| UP-6 | EIE ingress provider binding: admit `provider` only when the Gate-attested `packet.provenance.original_source_node` is on that provider's allow-list (default empty); require `observed_association_send_enabled` so CEG cross-checks every row. No CEG-side writer binding. | **Confirmed (OD-21).** Earlier reading of OD-8 + OD-3. This is existing enforcement reused. | — | W3 |
| UP-7 | Odoo publisher shape: a dedicated association outbox model, an `ir.cron` created `active=False`, a new root ADR-023, module version bumps. These are "Ask" items under Odoo `AGENTS.md:94-96`. Publishing uses an explicit company allow-list and an `is_private = False` filter, never superuser visibility alone. | **Authorized 2026-12-20 (OD-29, §G), as amended there** (a bridge module, withdrawal v1, the next free ADR number). Before that: open, part of **G2-Odoo**. OD-6 already covers the isolation rule. | G2-Odoo | W1 |
| UP-8 | No retraction in v1; recorded as a production blocker. | **Superseded by OD-16.** Withdrawal is a production blocker with a defined direction, coordinated with the CEG CTO (BLOCKERS P-7). Development proceeds. | — | None in development |
| UP-9 | **First fixture, smallest viable alternative under OD-15:** a facility-pair aggregate on the existing `TRANSACTED_WITH`, sourced from closed `plasticos.load` rows. Detail in §D.1. | **Admitted for staging qualification 2026-12-20 (OD-28, OD-29, §G); production activation not decided.** Before that: not admitted (OD-25); preferred candidate. Introduces no node type, edge type or semantic primitive. | G3 | W1, W4-M, W3-M, W5-P |

### D.1 UP-9: why not per-transaction, and the load-pair aggregate

**Per-transaction `plasticos.transaction` → `TRANSACTED_WITH` fails OD-15's conditions** (Odoo `Staging` `eddd3fc`):

| Condition | Finding | Evidence |
|---|---|---|
| Endpoints resolve to facilities | `supplier_id` / `buyer_id` are company-level partners; the transaction carries no site field. | `plasticos_transaction/models/transaction.py:106-121` |
| Enduring fact | The parties are editable in every state, including Closed: the closed guard omits them; `_lock_loads_for_party_write` is a no-op; the logistics override only re-reconciles. | `transaction.py:1259-1272`, :1118-1119; `plasticos_logistics/models/transaction_inherit.py:48-74` |
| Enduring fact | States move backward, or to cancelled, after delivery through the bulk wizard; legacy closed records can be reopened. | `transaction_bulk_update_wizard.py:16-26`, :74-94; `transaction.py:1391-1447` (`action_reopen_historical`) |
| Company isolation | No `company_id` on the transaction; company comes only through the SO/PO. | `transaction.py:1756`, :1763 |
| Private-record protection | `plasticos_transaction` does not depend on `plasticos_security_base`, which defines `is_private`. | module manifests |
| Business meaning | Each party traded with Plasticos, not with the other party. | transaction model |

**Proposal (UP-9).**
- (a) **Source.** `plasticos.load` rows in state `closed`, read as `pickup_partner_id` → `delivery_partner_id` (the BOL
  sites; `plasticos_logistics/models/load.py:389-409`). Why a closed load is an enduring fact:
  - the load state machine is forward-only and `closed` is terminal (`plasticos_logistics/services/state_machine.py:9-20`,
    `"closed": []`); `exception` is reachable only from pre-closed states and returns to `draft`;
  - state changes only through `_transition` (`load.py:1089`, `_transition` and `VALID_TRANSITIONS` at `:2662-2687`);
  - the endpoints are locked from `dispatched` onward (`load.py:1117-1154`);
  - `company_id` is fixed after `draft` (enforced at `load.py:561-583` and `:1071-1075`; field at `:154-162`);
  - a dispatched or evidenced load cannot be deleted (`load.py:938-952`).
- (b) **Admission.** A pair is published when at least one closed load exists for it, and:
  - both endpoints resolve to exactly one facility through `is_facility` (`plasticos_facility_profile/models/res_partner.py:175-197`):
    the partner itself if it is a facility, else its single site child, else the pair is unresolved and skipped;
  - the load's company is the configured company;
  - neither endpoint, nor its commercial partner, has `is_private = True` (guarded by `"is_private" in Partner._fields`).
  Facility `refnamespace: res.partner` (carried from UP-2).
- (c) **Identity.** One association per `(tenant, from facility, to facility)` pair, so one `evidence_ref`, derived
  deterministically. The request's `source_record_id` is the id of the first closed load published for the pair, stored in the outbox row and reused on every re-send, so `source_ref`
  and the idempotency header are pair-level and stable. A later closed load for the same pair replays an identical row
  (confidence 1.0). Per-load edges are rejected: parallel edges would weight CEG's unweighted Louvain by multiplicity
  (GDS relationship aggregation defaults to NONE, I). Proposed `observedfrom` key: `{provider: odoo, fromobjecttype:
  res_partner, toobjecttype: res_partner, associationcategory: PLASTICOS_LOAD, associationtypeid: 1}`, on a
  `TRANSACTED_WITH` relationship sync endpoint (`fromnode: Facility`, `tonode: Facility`). All values are proposed, for
  G3.
- (d) **Direction and meaning.** Supplier site → buyer site, i.e. material flow: "facility A delivered to facility B
  under a Plasticos transaction". G3 must confirm that this is compatible with the pack's `TRANSACTED_WITH` meaning
  ("historical transaction success", CEG plasticos pack :24-26).
- (e) **Still open under OD-16.** Facility deactivated, partner merged or archived, `is_facility` changed: these need
  the withdrawal lifecycle before production.
- (f) **CEG consequences to verify with the CEG CTO before G3** (findings, not changes; BLOCKERS P-11, P-12):
  - CEG `engine/gds/scheduler.py:735-797` (`_run_louvain`, projection at :775-779) projects every `Facility` node and
    `TRANSACTED_WITH` edge in the domain database, with no `_tenant` or evidence-state filter. Several tenants in one
    database would share communities, and withdrawn, expired or negative evidence would still count.
  - `community_match` (plasticos pack :506-515; `engine/scoring/assembler.py:674-725`) scores a null community 0.5,
    an equal one with bias 0.92, and otherwise 0.2. Once Louvain writes `community_id`, a facility with no
    `TRANSACTED_WITH` edge becomes a singleton (I, GDS default) and scores 0.2 instead of the neutral 0.5 when the
    query supplies `community_id` (a null query side still scores 0.5). Publishing any edge therefore changes scores for facilities with no trade history.

## E. Carried HOLD recommendations (UP, not decisions)

Proposals from the retired residual pack. The operator never confirmed them; they stay HOLD and are not work.
Resumption prerequisites are in [lanes/IV_RESIDUALS.md](lanes/IV_RESIDUALS.md) §Holds.

- CRM writeback stays disabled until it has a trusted connector, an approval, a journal and an owner.
- MCP serving stays held until it has a real consumer and a Gate boundary.
- ~~The synthetic simulation bridge stays an offline test and demo artifact.~~ Retired (#537, ratified OD-23).

## F. What this register does not authorize

- Merging any PR, enabling any production flag, provisioning credentials or keys, paid provider calls, or upgrading
  Neo4j (OD-12, OD-14 §6).
- Writing to Gate, Odoo or CEG, or EIE product code, outside a work unit **G2** authorized (OD-12; OD-24 authorizes
  W2, W3, W4-S, W5-S and IV rows 23–25 only; Odoo W1 is deferred).
- Changing a tenant spec before **G3** (UP-9, not admitted: OD-25). **Since 2026-12-20 (§G):** G3 is admitted for
  staging qualification only; the production send and ingest flags stay off.
- Recording any CEG decision (D3, D4) or any N16 status in another repository's ledger (OD-17).
- Treating any UP or CU entry as authority before its gate.

## G. Lane D records of 2026-12-20 (relationship intelligence)

Governed session `session_013kCcgPP2Bbx3AofceiaLqc`, 2026-12-20. Lane D runs beside lanes A (enrichment) and B
(learning) and joins them at one combined qualification. The classes are those of the table at the top of this file.

| Id | Class | Decision (index) | Operator words (exact extract) |
|---|---|---|---|
| OD-28 | OP | Lane D starts now. G3 is to be closed on the UP-9 values: the existing `TRANSACTED_WITH`, Facility to Facility, sourced from the closed-load facility pair, one relationship per ordered pair. W1 is to be implemented, with withdrawals. Results reach live matching only after the combined qualification. | "Start D now, concurrently with A and B." / "integrate its results into live matching only after the three lanes pass a combined qualification." / "complete G3 and the associated UP-9 decision for the existing directed relationship:" / "The first source should remain the previously proposed closed-load facility pair." / "One relationship per ordered facility pair, not one per load." / "Both facilities must have verified identities." / "Repeated transactions must not produce duplicate relationships." / "A reopened or invalidated load must not erase a relationship still supported by other valid loads." / "No new relationship vocabulary is necessary." / "Implement the previously deferred W1 work unit." / "Reuse existing outbox and publisher patterns." / "Emit the existing observed-association-ingest contract." / "Preserve stable evidence identity across delivery retries." / "Support corrections and withdrawals." / "Prove the projection consumes only qualified evidence, and close any remaining filtering gap before admission." / "facilities without trading history must remain unknown, not automatically become poor candidates." / "Test cold-start facilities independently and ensure genuinely better new buyers can outrank historical partners." |
| OD-29 | AR | The operator approved the assistant's Lane D plan in that session. The plan recorded three decisions, listed below. The content is assistant-authored; the approval is the operator's. | Plan approval in session `session_013kCcgPP2Bbx3AofceiaLqc` (plan section "Decisions approving this plan records"). |

**OD-29, as approved:**

1. **G3, scoped.** UP-9 is admitted for **staging qualification**, with the values of §D.1 unchanged: Facility
   `refnamespace: res.partner`; a `TRANSACTED_WITH` sync endpoint (`fromnode: Facility`, `tonode: Facility`);
   `observedfrom {provider: odoo, fromobjecttype: res_partner, toobjecttype: res_partner, associationcategory:
   PLASTICOS_LOAD, associationtypeid: 1}`; direction pickup site to delivery site. This supersedes OD-25's "not yet"
   for the spec files. The production send and ingest flags stay off. Production activation is decided at the combined
   A+B+D qualification.
2. **G2-ODOO.** W1 is authorized with these Odoo `AGENTS.md` "Ask" items: one new bridge module, one new model (the
   association outbox), one new `ir.cron` created `active=False`, one Gate integration change (the consumer action
   `observed-association-ingest`), and one new ADR.
3. **OD-25 question 4** (whether `TRANSACTED_WITH` should influence matching, and under which policy) stays open
   until the combined qualification, on the measured evidence below.

**The five OD-25 questions, as they stand on 2026-12-20.** Evidence is in Cognitive.Engine.Graphs: PR #807 (open, not
merged), `docs/evidence/p11-p12-louvain-disposition.md` and `docs/evidence/lane-d-relationship-intelligence.md`.

| # | Question | Status | Evidence |
|---|---|---|---|
| 1 | Tenant isolation in Louvain projections and community persistence | Answered: opt-in `gds_tenant_scoped_projection_enabled` projects and writes per tenant. Observed on the PlasticOS pack: two tenants in one database share no community. | CEG `engine/gds/scheduler.py` `louvain_projection_cypher`; CEG `tests/integration/test_plasticos_relationship_intelligence.py` (R12) |
| 2 | Exclusion of withdrawn, expired, negative or invalid evidence | Answered once CEG #807 merges: withdrawn and expired were already opt-in; negative, reported and inferred evidence are left out by the new default-off `gds_projection_qualified_evidence_enabled`. | CEG #807; CEG `tests/integration/m2_gds/test_qualified_evidence.py` |
| 3 | Scoring for facilities with and without transaction history | Measured on the PlasticOS pack (bias 0.92, weight 0.1): a trading buyer scores 0.92 on `community_match`; a facility with no qualified relationship scores 0.5 with `communitymatch_singleton_as_unknown_enabled` and 0.2 without it. | CEG `docs/evidence/lane-d-relationship-intelligence.md` (R11, R13) |
| 4 | Whether `TRANSACTED_WITH` should influence matching, and under which policy | **Open** (OD-29 item 3). Measured bound: the historical partner leads an otherwise equal new buyer by 0.042; a better-placed new buyer ranks first. Odoo sends no `community_id` in a match request today, so no live ranking moves until one is supplied. | Same evidence; IB-Odoo_19 `plasticos_gate`, `plasticos_matching` (no `community_id`) |
| 5 | Stable identity and correct retraction when facilities or their eligibility change | Answered in design: one `evidence_ref` per ordered pair; withdrawal v1 exists (EIE #548, CEG #666); the Odoo publisher withdraws a pair only when an endpoint stops being eligible, never while the pair is still supported. Proven end to end only when W1 and W5-P exist. | EIE `app/services/crm/observed_association_core.py`; W1 amendment |

**What this section does not authorize:** merging any PR; any production flag; any deploy; activating the Odoo cron;
a transaction-based history source (rejected in §D.1; the legacy ERP import creates no `plasticos.load` rows, so the
backfill covers Odoo-native closed loads only).

# Successor: L9 intelligence acquisition and domain compilation

Operator directive (2026-12-05): "L9 Intelligence Acquisition and Domain Compilation". The
primary owner is EIE. The collaborating owners are CEG, l9-semantic-compiler-engine and `.github`.

This is a reconciliation and a dependency-ordered work order. It admits, publishes and deploys
nothing. Existing execution, admission and publication gates stay in force.

## 1. Reconciled state

Revisions read: EIE `main` `33eb77f4`, compiler `main` `6fa635d9`. CEG revisions are cited per
item.

| Item | State |
|---|---|
| E1 cartridge (#551), VERIFY commitment (#552), E3 (#555), E2 extractor + frozen run + E4 (#557, collapsed #553/#556), docs (#554) | Merged. Independent audit PASS at every head. |
| N21 contract v1 EIE acceptance record (#558) | Merged `eae69ce6`. ACCEPT-WITH-CHANGES. |
| #548 relationship withdrawal v1 (D-2/D-3/D-4) | Head `06fcbbc0`. Audit PASS, CI green, CEG cross-check passed. Merges after CEG #666, by agreement with the CEG CTO. |
| #559 E5 repair | Head `1be75552`, CI green. Its `response.v2.md` amendment is in progress. Independent audit is pending. |
| CEG S4-R experiment | CEG-owned. Untouched, and no EIE lane reads or tunes against it. |
| E6, E7 | Still unadmitted. |
| Memory | OFF for this campaign (OD-MEM). |

## 2. Architecture decision as applied

One authoritative domain **SemanticSpec** produces two deterministic native derivatives: the
**CEG DomainSpec** and the **EIE enrichment/inference cartridge**. Each derivative has its own
schema, version and digest. Both cite the same SemanticSpec source revision and digest in their
compilation receipts. Neither derivative is a semantic authority.

The compiler owns lowering, rendering and provenance. CEG and EIE own their native contracts and
validators.

This supersedes the November assumption in compiler #16, CEG #400 and EIE #280 that both engines
consume identical DomainSpec bytes. Section 7 lists what that changes.

## 3. Disposition of E5 (Phase A)

E5 completes under its approved scope: the five repairs, flag-off byte identity and existing
regression coverage. It is not widened. The `response.v2.md` amendment documents E5's own fields
only. E5 merges on independent audit PASS with green required checks at the exact head.

## 4. Successor inference repair: E5b, the generic field-reference operand (Phase B)

Assigned to the E1/E3/E4/E5 builder. It starts from `main` after #559 merges and is not stacked.

- **Scope:** the smallest field-reference operand on the existing rule model. The candidate is
  `value_from: <field>`, which is proposed and not yet a contract. Before coding, trace every
  consumer of rule input dependencies: `rule_loader.py`, `rule_engine.py`,
  `domain_spec_schema.py`, `inference_bridge_v2.py`, `convergence_controller.py`, validation,
  confidence, trigger indexing, unlock and missing-field targeting, cascade, and provenance.
- **Behaviour:**
  - literal and reference operands are explicitly distinct;
  - ambiguous or undeclared references are rejected;
  - scope, type and unit are checked;
  - both operands must be available and qualified, otherwise the result is `unknown`;
  - both operands appear in dependencies, unlock and provenance (with their actual
    `source_ref`s);
  - confidence bounds are preserved;
  - a changed premise re-evaluates or retracts the derivation;
  - literal rules behave byte-identically;
  - an unsupported comparison is refused deterministically.
  An inequality operator is added only if R1's first rule needs one. There are no expressions,
  no DSL, no domain branches and no revision literals.
- **Acceptance tests:**
  - equal operands, and unequal operands under a supported comparison;
  - a missing left operand and a missing right operand;
  - conflicting observations and inadmissible evidence;
  - incompatible types or units;
  - zero and false treated as values;
  - a changed premise invalidating an earlier derivation;
  - both operands contributing to provenance, confidence and targeting;
  - literal-rule equivalence;
  - one non-L9 application (the freight-carriers fixture).
- **Not in E5b:** any L9 rule or any change to `l9-org-eie`. The frozen experimental cartridge is
  preserved.

## 5. The six intelligence rules

None of these is admitted. Each gets a placement. Only the EIE column runs in EIE's scalar
evaluator.

| Rule | EIE deterministic inference | CEG relational | Meta / Topology | CI Debt Intelligence | Disposition |
|---|---|---|---|---|---|
| R1 Dependency inconsistency | Field-to-field comparison of qualified declared and implemented refs, after both resolve to a comparable revision identity | Dependency closure and provider identity | Declarations and structural edges (frozen inputs) | Executed-CI witness, when one exists | **First.** Blocked on E5b and on the CEG vocabulary (§6). Incompatibility is classified only under stated compatibility criteria. Inequality alone is "disagreement", never "incompatible". |
| R2 Operational readiness | Readiness determined from typed declared, implemented, configured and demonstrated witnesses; abstains on a missing witness | — | Declarations | Executed and runtime witnesses | **Second.** Needs readiness criteria from their owner. A missing runtime witness is never read as "broken". |
| R3 Systemic bottleneck discovery | Qualification of missing evidence only | Correlation and shared-dependency traversal | Structure | Failure identities and recurrence | **Route to CEG and CI Debt Intelligence.** Correlation is not causation. EIE only acquires. |
| R4 Prevention effectiveness | Qualification of the evidence | — | — | Baseline versus post-intervention measurement | **Route to CI Debt Intelligence.** A green PR is not effectiveness. |
| R5 Change re-evaluation | Retraction or re-evaluation of derivations whose premises changed (E5b's changed-premise behaviour) | Affected closure | Revision delta | — | **Follows R1.** It reuses E5b's invalidation. A revision change is not automatically incompatibility. |
| R6 Capability reuse | Acquisition and qualification of missing evidence | Structural matching | Capability declarations | Provider readiness (R2) | **Route to CEG, after R2.** A match confers no authority and no readiness. |

## 6. First positive L9 inference proof (after E5b is independently verified)

1. Resolve the shared dependency vocabulary. CEG's answer at `main` `2326d928`: CEG defines no
   dependency vocabulary in `engine/`, because vocabulary is declared per pack. Its L9 design pack
   `tests/fixtures/design_packs/l9-org-r/spec.yaml` has `Repository`, `Capability` and `Contract`
   with edges `PROVIDES`, `DECLARES`, `GOVERNED_BY` and Capability→Capability `DEPENDS_ON`. It has
   **no** repository→repository dependency edge, **no** declared, implemented or witness
   relations, and **no** provider-revision property. CEG's S2 compile lowered none of Topology's 61
   `DEPENDS_ON` records, because they target packages and work refs. R1's vocabulary is therefore
   new shared meaning. It must be declared once, in the authoritative SemanticSpec (§10), and
   reuse `Repository` and `DEPENDS_ON` where the meanings match. No engine may invent it alone.
   The CEG S4-R frozen inputs (`l9-org-r`, `lanes/S2*`, `lanes/VERIFY/*`) stay untouched.
2. Create a **successor** L9 cartridge with declared `evidence_classes`. `l9-org-eie` stays
   frozen.
3. Bind the successor cartridge to exact source and engine revisions.
4. Author the smallest legitimate R1 rule: field relations only, holding for any
   consumer/provider pair.
5. Exercise it with independently acquired observations (E2 run). Show one valid derivation and
   one justified abstention.
6. Show invalidation through the admitted mechanism: E5b's changed premise, or relationship
   withdrawal once #548 has merged.
7. Produce a before/after ledger: acquired, qualified, newly derived, unresolved, cost, lineage.

Repackaging acquired observations does not count as success.

The revision-identity caveat applies: E2's `implemented_ref` values include a 40-hex SHA and
`main`. The `declared_ref` values include `#117` and `69cebd3`. These are not comparable until
resolved. Resolution is an acquisition step (Meta, Topology or E2), not an EIE inference.

## 7. Reconciled scope of compiler #16, CEG #400 and EIE #280

| Item | Disposition under the two-derivative decision |
|---|---|
| compiler #16 C1–C8 | C1 stays as the CEG target. A sibling EIE cartridge target is added, from the same SemanticSpec. C2–C7 stay and apply to both targets. C8 (PlasticOS equivalence) stays. Final disposition comes from the Compiler CTO's frontier report. |
| CEG #400 WS-A, WS-B, WS-E, WS-G | Valid; the CEG CTO agrees. At CEG `main` `2326d928`, B1 is done (`docs/contracts/data/models/domain-spec.schema.json`) and A5/A7 are done (packs moved to `tests/fixtures/design_packs/`). A1–A3 touch protected Docker files and need explicit approval. The remaining items are unverified, so treat them as open. The issue's checkboxes are stale. |
| CEG #400 WS-F F3, and "same bytes" acceptance | Superseded on the EIE side. Equality becomes the same SemanticSpec revision and digest in both receipts, with each engine serving its own derivative. The CEG CTO treats this as reasonable but CEG-owned, and records it only on CEG's operator's word. Until then #400 stands as written (§10). |
| EIE #280 E1–E3 (CRM evidence as semantic input) | Valid. Drafts are SemanticSpec, never DomainSpec. |
| EIE #280 E4–E7 (serve the delivered spec, digest check, reload, expose digest) | Valid, re-scoped. EIE serves its own cartridge derivative and verifies it against its receipt. |
| EIE #280 E8–E9 (retire divergent paths) | Valid and unchanged. |
| #400 D1 (delivery) and D2 (who declares the SemanticSpec) | Still open operator decisions. |

## 8. Dependency-ordered lanes

1. **E5 (#559):** amend the contract docs, then audit and merge.
2. **E5b:** generic field-reference operand, then independent audit.
3. **Two parallel lanes, writing to no EIE files:**
   - CEG: export the dependency vocabulary, plus #400 WS-B1–B4.
   - Compiler: capability frontier report (§9).
4. **EIE cartridge contract export:** what the compiler needs to pin. EIE's half of the two-target
   decision. Scope is set by the frontier report.
5. **R1 successor cartridge and positive proof (§6):** needs lanes 2 and 3, plus revision
   resolution.
6. **Compiler targets for both derivatives, with the smallest L9 dependency slice and PlasticOS
   equivalence:** Compiler-owned. Needs lanes 3 and 4.
7. **R2:** needs readiness criteria from their owner.
8. **R5:** follows R1.

## 9. Compiler frontier and verified gaps

Verified at compiler `main` `6fa635d9`, from issue #16 dated `e07a143`:

- The compiler has target bindings, structural validation, equivalence and receipts.
- It has no CEG DomainSpec binding or TargetIR, no tenant SemanticSpec and no EIE cartridge
  target.

These remain **UNKNOWN**, pending the Compiler CTO's report: the current SemanticSpec input
contract, whether one SemanticSpec can feed two bindings, the `_l9_projection_metadata`
behaviour, and which receipt mechanism replaces it.

## 10. Cross-owner decisions required

- **#400 D2:** who declares the tenant SemanticSpec (operator, EIE draft plus operator, or both).
- **#400 D1:** delivery, by Gate action or by mounted volume.
- **R1:** compatibility criteria, and their owner.
- **R2:** readiness criteria, and their owner.
- **Owner of tenant-specific semantic declarations** versus global Semantic Foundation
  (`.github`).
- **CEG adoption of the two-derivative decision.** The CEG CTO has not received the directive.
  CEG's operator must confirm it before #400 F3 and its acceptance are re-scoped.
- **Owner of the R1 dependency vocabulary** (repository→repository dependency, declared,
  implemented and witness relations, provider revision). It is new shared meaning, and no engine
  holds it today.

## 11. Blockers and unknowns

- **E5b:** not started. It waits for #559.
- **Compiler frontier:** requested, not yet received.
- **CEG capacity:** none committed. The CEG CTO's operator keeps CEG on its own campaign.
- **`.github` Semantic Foundation owner:** no CTO session is identified.
- **Executed-CI and runtime witnesses:** none are acquired for L9, so R2 abstains everywhere today.

## 12. Earliest safely usable capability

E5 (flag-gated) can be used now: observations become premises with lineage, supersession is kept
distinct from contradiction, admissibility is enforced, and there is no provider spend. It derives
nothing new for L9 until the R1 rule exists.

The earliest new intelligence for L9 is R1 on the successor cartridge (lane 5).

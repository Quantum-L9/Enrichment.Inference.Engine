# Successor: L9 intelligence acquisition and domain compilation

Operator directive (2026-12-05): "L9 Intelligence Acquisition and Domain Compilation". The
primary owner is EIE. The collaborating owners are CEG, l9-semantic-compiler-engine and `.github`.

This is a reconciliation and a dependency-ordered work order. It admits, publishes and deploys
nothing. Existing execution, admission and publication gates stay in force.

**Status at stand-down (2026-12-05):** lanes 1, 2 and 4 of §8 have merged: E5 (#559), E5b (#561) and the
cartridge export (#563). Lanes 3 and 5–8 wait on the cross-owner decisions in §10. For the current state, read
[CLOSEOUT.md](CLOSEOUT.md). §1 records the state at the time of writing.

## 1. Reconciled state

Revisions read: EIE `main` `33eb77f4`, compiler `main` `6fa635d9`. CEG revisions are cited per
item.

| Item | State |
|---|---|
| E1 cartridge (#551), VERIFY commitment (#552), E3 (#555), E2 extractor + frozen run + E4 (#557, collapsed #553/#556), docs (#554) | Merged. Independent audit PASS at each final, merged head. #553, #554 and #558 had findings at earlier heads, fixed before merge. |
| N21 contract v1 EIE acceptance record (#558) | Merged `eae69ce6`. ACCEPT-WITH-CHANGES. |
| #548 relationship withdrawal v1 (D-2/D-3/D-4) | Merged as `9e6562f3` (head `06fcbbc0`), after CEG #666 merged as `2760b2fb`, by agreement with the CEG CTO. Audit PASS, CI green, CEG cross-check passed. |
| #559 E5 repair | Open, under remediation after its audit at `1b4e9fbe` (two items: the `response.v2.md` §11.1 wording, and A5 derived confidence). Not merged. |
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
| compiler #16 C1–C8 | No work is completed under #16, so none is lost. C1 splits into two targets (`ceg-domain-spec`, `eie-cartridge`). C2 is valid for each consumer schema, but needs the external-schema pin. C3 and C4 are valid; C4 is CEG-specific. C5's generic receipt exists; tenant id and target schema digest are still to be added, and "travels with the spec bytes" is superseded. C6 and C7: the generic mechanisms exist but are unproven for these targets. C8 becomes a two-derivative equivalence. |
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
4. **EIE cartridge contract export:** EIE's half of the two-target decision. Scope, from §9:
   - a static JSON Schema of the cartridge, generated from `domain_spec_schema.py` and the
     loader contract, with a drift check in CI;
   - an index entry recording path, sha256 and schema version;
   - a deterministic validator CLI that returns typed pass/fail.
   It needs no compiler capacity, and EIE can start it after E5b.
5. **R1 successor cartridge and positive proof (§6):** needs lanes 2 and 3, plus revision
   resolution.
6. **Compiler targets for both derivatives, with the smallest L9 dependency slice and PlasticOS
   equivalence:** Compiler-owned. Needs lanes 3 and 4.
7. **R2:** needs readiness criteria from their owner.
8. **R5:** follows R1.

## 9. Compiler frontier and verified gaps

The Compiler CTO reported this read-only, at compiler `main` `6fa635d9`. F marks a fact the report
cites by path and line at that commit. I marks an inference.

- **Input contract exists (F).** `l9.semantic-compiler.contract/semantic-spec@1` defines the
  schema `l9.semantic-spec/v1`, fed through `l9.semantic-compile-request/v1`. A request carries
  `semantic_inputs`, `semantic_algebra` and `domain_calculi`, each by ref, revision and digest.
  Nothing named DomainSpec or cartridge exists there, and there is no tenant SemanticSpec or
  tenant input contract. The word "tenant" does occur, but in unrelated places: `tenant_isolation`
  in `authority/admitted/.github/product_kinds.yaml:286` and `tenant_ref` in
  `fixture_ir.schema.yaml` (independent audit, correcting the frontier report).
- **Where a tenant declaration lives (I).** A tenant declaration is an `l9.semantic-spec/v1`
  document. Its owner is the tenant's semantic owner, not `.github`. It references the admitted
  `.github` catalogs (`semantics.lock.yaml`, source revision `95015fcb`) through
  `semantic_inputs`, by exact digest.
- **One spec, several native outputs: supported today (F).** Each output gets its own binding
  chain, and one receipt (`l9.receipt/compilation@1`) binds the spec digest, every binding digest
  and every output. It decides `NO_CHANGE`.
- **Genuinely missing, per target (I):**
  1. bindings and TargetIR contracts for `ceg-domain-spec` and `eie-cartridge`;
  2. projection shapes from `body` to each native structure, using `$select` and `$literal`.
     Reshaping beyond those needs new algebra operators, because only `copy_path` is admitted;
  3. post-render validation against an externally pinned owner JSON Schema;
  4. a hook for the owner's admission validator, plus the `-proposed` stage;
  5. tenant id and target schema version and digest in the receipt;
  6. a lock key and resolver for external target schemas.
  All six are compiler-owned.
- **`_l9_projection_metadata`.** It is injected as a root key only when a binding declares
  `projection` (F). Native CEG and EIE targets should use a no-embed binding mode, with provenance
  carried only in the external receipt (I). The emitted dictionary does not match its own schema's
  required field names. That is a compiler-side finding.
- **What each engine must export for the compiler to pin:**
  - an exact owner commit;
  - an owner-side index entry naming the native schema file once, with path, sha256 and version;
  - the exported JSON Schema as a static file;
  - a deterministic validator entry point with typed pass/fail output.
  For EIE, that means a static schema exported from `app/engines/domain_spec_schema.py` and the
  cartridge loader contract, plus a validator CLI.
- **Related caveat.** RepositorySpec and WorkflowSpec have no admitted `.github` owner (filed as
  `.github#307`).
- **Capacity.** Implementation needs the compiler operator's allocation. That pool is committed
  to compiler decisions D10–D12.

## 10. Cross-owner decisions required

- **#400 D2:** who declares the tenant SemanticSpec (operator, EIE draft plus operator, or both).
- **#400 D1:** delivery, by Gate action or by mounted volume.
- **R1:** compatibility criteria, and their owner.
- **R2:** readiness criteria, and their owner.
- **Owner of tenant-specific semantic declarations** versus global Semantic Foundation
  (`.github`).
- **Compiler allocation** for the six missing items in §9: the compiler operator.
- **CEG adoption of the two-derivative decision.** The CEG CTO has not received the directive.
  CEG's operator must confirm it before #400 F3 and its acceptance are re-scoped.
- **Owner of the R1 dependency vocabulary** (repository→repository dependency, declared,
  implemented and witness relations, provider revision). It is new shared meaning, and no engine
  holds it today.

## 11. Blockers and unknowns

- **E5b:** not started. It waits for #559.
- **Compiler implementation capacity:** none allocated. That is the compiler operator's call (§10).
- **CEG capacity:** none committed. The CEG CTO's operator keeps CEG on its own campaign.
- **`.github` Semantic Foundation owner:** no CTO session is identified.
- **Executed-CI and runtime witnesses:** none are acquired for L9, so R2 abstains everywhere today.

## 12. Earliest safely usable capability

E5 (flag-gated) becomes usable once #559 is remediated, re-audited and merged. It is not usable yet: observations become premises with lineage, supersession is kept
distinct from contradiction, admissibility is enforced, and there is no provider spend. It derives
nothing new for L9 until the R1 rule exists.

The earliest new intelligence for L9 is R1 on the successor cartridge (lane 5).

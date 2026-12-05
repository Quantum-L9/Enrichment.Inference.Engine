# Operator decisions

Answered 2026-12-04 in operator chat. They are recorded in the governed CTO ledger (`.l9/cto-mode/decisions.json`, campaign `eie-dn-dogfood`) and transcribed here.

## Launch set

| ID | Decision | Answer |
|---|---|---|
| **OD-1** | Admit this successor and authorize E1–E5 only: no `app/` change, offline, zero spend, edits confined to EIE (tests, fixtures, this campaign directory). Merge #550 under the governed merge. | **APPROVED.** E6 and E7 remain unadmitted. |
| **OD-2** | Fixture cartridge id `l9-org-eie`, distinct from CEG's `l9-org` design pack. | **APPROVED**, bound by C6: the distinct ids must not create competing ontologies. |
| **OD-3** | Acquire specialist evidence offline over pinned sources, with no per-source budget. | **APPROVED.** |
| **OD-4** | A bounded, default-off generic engine change for observation-as-premise with lineage. | **DEFERRED** until E3 produces discriminating evidence. Nothing is implemented before an answer. |
| **OD-5** | CEG VERIFY confirms that Q-E1 and Q-E2 do not overlap its key. | **APPROVED.** The operator coordinates this with the CEG CTO directly. |

## Launch constraints (binding; ledger entry `C-LAUNCH`)

| ID | Constraint | Where it binds |
|---|---|---|
| **C1** | The deterministic extractor acquires source observations only. It never precomputes the conclusions EIE is meant to produce. Acquisition, evidence qualification and inference contributions are measured separately. | E2 and [ACCEPTANCE.md](ACCEPTANCE.md) A11 |
| **C2** | Q-E1 is a known-answer regression and reproducibility witness, not discovery. The Q-E2 answer is held independently. Pinned Meta and Topology source evidence is included for both dependency directions. No expected conclusion is hardcoded in the extractor or the harness. | [FIRST-PROOF.md](FIRST-PROOF.md), [lanes/VERIFY/PREREG.md](lanes/VERIFY/PREREG.md) |
| **C3** | CI configuration and peer pins are distinct from evidence of successful execution. A temporally stale declaration is distinct from a simultaneous contradiction. | `source_kind` classes; A6, A6b |
| **C4** | Processing observations successfully is distinct from inferring successfully. If observations cannot serve as qualified premises with lineage, E3 reports the exact missing capability and the smallest generic repair. A8 is never faked, acceptance is never weakened, and no repair happens before OD-4 is answered. | E3, A8 |
| **C5** | Reuse request v2.1 observations. No universal provider framework, no new orchestration loop, no unnecessary abstraction. Existing source authority and passive graph-return semantics are preserved. | E2–E4 |
| **C6** | One shared L9 domain meaning across CEG and EIE. Every `l9-org-eie` term maps to a CEG `l9-org` term (`Cognitive.Engine.Graphs` main `fe9d86d`, pack sha256 `cf83c837…4482`). Any term without a mapping is a *proposed shared extension*, routed to the CEG CTO, never an EIE-only meaning. | E1, [OWNERSHIP.md](OWNERSHIP.md) |
| **C7** | Stale documentation is not kept on current `main` for testing; the frozen source revision preserves the witness. Documentation corrections go to their existing owner independently. | Replaces former OD-7 |

## Decisions that do not gate launch

| ID | Decision | Note |
|---|---|---|
| OD-6 | Record D14 (disambiguated) and D15–D19 in `docs/campaigns/eie-capability-realization-ii-12-03-26/decisions.json`. Merged code (#544) and open code (#548) cite them. | Ledger hygiene. Owned by the Realization lanes. |
| OD-7 | *Superseded by C7.* The stale `docs/contracts/dependencies/constellation-gate.yaml` v2.2.0 header ("Gate PR #117 … PENDING, NOT MERGED"; #117 merged as `1b599afb`) is corrected independently by its owner. The E5 witness reads EIE at the frozen `856901f8`. | Routed, not held. |
| OD-8 | E6 prerequisites: require full mode with `F_provenance` for the L9 tenant, or abstain from sync. The CEG CTO decides on premise lineage for EIE-derived findings. #548 and CEG #666 are settled first. | Before any E6 admission. |
| OD-9 | #535 III/IV pack: admit, amend or close. | Untouched by this campaign. |
| OD-10 | Retirement candidates IV rows 22, 26, 27, 28; IV row 9 delivery semantics. | From #535. Unchanged here. |

## Decisions after launch (2026-12-04 to 2026-12-05)

These are transcribed from the governed CTO ledger. The full machine-readable copy is
[decisions.json](decisions.json).

**ID note:** ledger `OD-6` (relationship-withdrawal direction) is a different decision from this
file's `OD-6` (ledger hygiene) above. The ledger reused the number. Cite ledger entries by the IDs
below.

### Operator decisions

| Ledger ID | Decision | Answer |
|---|---|---|
| OD-6 (ledger) | Relationship-withdrawal contract v1 (EIE #548 / CEG #666) | **APPROVE-DIRECTION.** Formal admission waits on the joint reconciliation. |
| OD-MEM | Memory for this campaign | **OFF.** No Memory reads or writes. Local records only. |
| OD-MERGE | E1/E2 merge rule | **APPROVE** on independent audit PASS with green required checks at the exact head. |
| OD-S2C | VERIFY S2c publication revision | **APPROVE.** The S2c artifact is CEG `81d4138b`; its subject is `0c0a3d92`. |
| OD-E3 | E3 start | **APPROVE.** Measure before proposing engine changes. |
| OD-DOCS | Campaign docs corrections | **APPROVE.** Delivered in #554. |
| OD-SCOPE | Campaign repository scope | **EIE only.** Other repositories are read only at frozen pins. |
| OD-MERGE2 | Merge rule (2026-12-05) | **APPROVE.** Merge when the independent audit passes at the exact head and the PR is green and mergeable. |
| OD-OWN | EIE lane ownership (2026-12-05) | **The EIE CTO owns** everything in this repository. It coordinates the work and does not build it. |
| OD-4R | OD-4 re-ruled (2026-12-05) | **APPROVE.** The E5 engine repair lane was admitted after E3 and E4 evidence. |
| OD-CV1 | Contract v1, EIE side | **ACCEPT-WITH-CHANGES**, recorded in [N21_CONTRACT_V1_ACCEPTANCE.md](../eie-capability-realization-ii-12-03-26/lanes/N21_CONTRACT_V1_ACCEPTANCE.md) (#558). D-2/D-3/D-4 landed in #548. |
| OD-SUCC | Successor directive "L9 Intelligence Acquisition and Domain Compilation" | **ADOPTED.** One SemanticSpec feeds two native derivatives. See [SUCCESSOR-ACQUISITION-COMPILATION.md](SUCCESSOR-ACQUISITION-COMPILATION.md). |

### CTO rulings

| Ledger ID | Ruling |
|---|---|
| R-A5 | A derived confidence with any unstated premise is `null`, with `confidence_basis: unstated_premise`. When all premises state a confidence, it is min(rule, premises). (#559) |
| R-CFGCI | Configured CI pins stay on `implemented_ref`, per E1 `MAPPING.md:32` ("code or configuration pins"). `source_kind` keeps C3's distinction. |
| R-SUBJ | A provider commit subject has no E1 field, so it stays unrepresented. It is recorded as E2 run gap 4. |
| R-COLLAPSE | The stacked #553/#556/#557 were collapsed into #557 and squash-merged. #553 and #556 were closed as landed through #557. |

### Open, awaiting the operator

| Ledger ID | Question |
|---|---|
| Q-R1VOCAB | Who owns the R1 dependency vocabulary? It covers repo-to-repo dependency, the declared/implemented/witness relations, and provider revision. This blocks the R1 positive proof. |
| Q-SECTRIAGE | Assign a builder to triage EIE's 14 open gitleaks alerts and fix the 3 broad `except` handlers (ADV-DIGEST D26)? |
| Q-COMPILER | Will the compiler operator allocate capacity for the six missing compiler items (SUCCESSOR §9)? |
| Q-CEG2D | Will the CEG operator adopt the two-derivatives decision, which re-scopes CEG #400 F3? |
| Q-D1D2 | CEG #400 D2: who declares the tenant SemanticSpec? D1: is delivery by Gate action or mounted volume? |
| Q-CRITERIA | Who owns the R1 compatibility criteria and the R2 readiness criteria? |

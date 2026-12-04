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

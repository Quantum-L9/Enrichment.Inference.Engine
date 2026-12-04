# Operator decisions

## Smallest set to launch the first dogfooding lanes

| ID | Decision | Recommendation |
|---|---|---|
| **OD-1** | Admit this successor and authorize E1, E2, E3 (measure only), E4 and E5, under these limits: no `app/` change, offline only, zero spend, and no edits outside EIE (tests, fixtures, this campaign directory). | **Admit.** E6 and E7 need separate admission. |
| **OD-2** | Cartridge id for the L9 reference fixture. | `l9-org-eie`, distinct from CEG's `l9-org` design pack. Converging the two ids is decided at E6 with the CEG CTO. |
| **OD-3** | Specialist evidence acquisition stays offline: a lane-run extractor over pinned clones and committed receipts. No per-source budget is created. | **Accept.** Online Meta and Topology access is an E7 request to their owners. |
| **OD-4** | If E3 shows the existing path cannot use a qualified observation as a rule premise, or cannot record premise lineage: may one bounded, default-off engine change be made (generic, not L9-specific)? | **Decide after E3 measurement.** E3 reports first, and nothing is built speculatively. |
| **OD-5** | Ask the CEG VERIFY lane, through the CEG CTO, to confirm that Q-E1 and Q-E2 do not overlap its key, without disclosing the key. | **Relay before E5.** |

## Decisions that do not gate launch

| ID | Decision | Note |
|---|---|---|
| OD-6 | Record D14 (disambiguated) and D15–D19 in `docs/campaigns/eie-capability-realization-ii-12-03-26/decisions.json`. Merged code (#544) and open code (#548) cite them. | Ledger hygiene. Owned by the Realization lanes. |
| OD-7 | Repair the stale `docs/contracts/dependencies/constellation-gate.yaml` v2.2.0 header ("Gate PR #117 — PENDING, NOT MERGED"; #117 merged as `1b599afb`) **after** E5 runs. | Kept stale until then because it is the blind witness for A6. |
| OD-8 | E6 prerequisites. Either require full mode with `F_provenance` for the L9 tenant, or abstain from sync. Have the CEG CTO decide on premise lineage for EIE-derived findings. Settle #548 / CEG #666. | Before any E6 admission. |
| OD-9 | #535 III/IV pack: admit, amend or close. | Untouched by this campaign. |
| OD-10 | Retirement candidates IV rows 22, 26, 27 and 28; IV row 9 delivery semantics. | From #535. Unchanged here. |

# EIE Capability Realization III + IV: consolidated, audited execution pack

**Status (2026-12-04):** G0 answered (OD-21 … OD-23). G2 authorized for W2, W3, W4-S, W5-S and IV rows 23–25
(OD-24); implementation is in progress in their own PRs. G3 not admitted (OD-25): UP-9 is the preferred candidate,
waiting on CEG coordination (OD-26). Odoo W1 deferred. Nothing here authorizes a merge, a production flag, a key, a
paid call or an infrastructure change (OD-12, OD-24).
**Supersedes:** Quantum-L9/Enrichment.Inference.Engine#533 **entirely**. That PR is to be closed. This pack is
self-contained: it carries no source packs and needs none (OD-13).

## What this campaign does

- **Campaign III.** EIE gets a **reusable Odoo CRM ingress adapter**. Its first and only capability here is
  **observed CRM associations**.
  - Route (fixed): Odoo pushes through Constellation.Gate to EIE, which translates the structural fact into the
    existing CEG relationship contract and sends it back through Gate `sync` to CEG.
  - CEG keeps graph meaning, persistence and scoring.
  - The first fixture is **provisional** (UP-9): a facility-pair aggregate of closed Odoo `plasticos.load` rows on the
    existing CEG `TRANSACTED_WITH` edge. It needs the operator's mapping admission at G3, after the CEG Louvain findings
    (BLOCKERS P-11, P-12) are verified with the CEG CTO. The earlier `plasticos.match.exclusion` → `EXCLUDED_FROM`
    fixture is rejected (OD-15).
  - Development (W2, W3, W4-S, W5-S) does not depend on the fixture and proceeds on the synthetic tenant pattern.
    Relationship-evidence withdrawal is a production blocker (OD-16, BLOCKERS P-7).
- **Campaign IV.** Residual capability closure, independent of III. Campaign II's PRs (#531, #532, #534) are merged;
  IV reconciles the ledger ids they cite, reuses the evidence that remains valid, and closes the remaining rows.

## Reading order

1. [OPERATOR_DECISIONS.md](OPERATOR_DECISIONS.md): what binds, by provenance class. Admitted operator decisions
   (OD-1 … OD-20), approved recommendations, implementation constraints, and provisional proposals (UP) are kept
   apart; each UP shows whether it is open, resolved, rejected or superseded.
2. [AUDIT.md](AUDIT.md): findings, verified facts, the 35-row census, and the Campaign III write set against open PRs.
3. [ARCHITECTURE.md](ARCHITECTURE.md): route, responsibilities, module layout, contracts consumed, trust chain, Route A.
4. [CONTRACTS.md](CONTRACTS.md) and [contracts/](contracts/): the one new transport payload and its golden fixtures.
5. [EXECUTION.md](EXECUTION.md): gates G0-G4, the G2 write requests, work units, dependency graph, CTO runbook, stop
   conditions.
6. [ACCEPTANCE.md](ACCEPTANCE.md): every proof row.
7. [BLOCKERS.md](BLOCKERS.md): development versus production-release blockers.
8. [PHASE0_REBIND.md](PHASE0_REBIND.md): pinned SHAs, open PRs, ledger findings, and the anchors G1 must re-verify.
9. Lane briefs:
   - [lanes/W1_ODOO_PUBLISHER.md](lanes/W1_ODOO_PUBLISHER.md)
   - [lanes/W2_GATE_ACTION.md](lanes/W2_GATE_ACTION.md)
   - [lanes/W3_EIE_ODOO_ADAPTER.md](lanes/W3_EIE_ODOO_ADAPTER.md)
   - [lanes/W4_CEG_MAPPING_PROOF.md](lanes/W4_CEG_MAPPING_PROOF.md)
   - [lanes/W5_RAIL_PROOF.md](lanes/W5_RAIL_PROOF.md)
   - [lanes/IV_RESIDUALS.md](lanes/IV_RESIDUALS.md)

## Integrity

Run `sha256sum -c SHA256SUMS` in this directory. W1 and W3 copy the two golden fixtures byte-for-byte, and their tests
assert the same checksums.

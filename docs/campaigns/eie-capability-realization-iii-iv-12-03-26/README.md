# EIE Capability Realization III + IV: consolidated, audited execution pack

**Status:** spec only. Nothing here authorizes a merge, a production flag, a key, a paid call or an infrastructure
change (OD-12).
**Supersedes:** Quantum-L9/Enrichment.Inference.Engine#533 **entirely**. That PR is to be closed. This pack is
self-contained: it carries no source packs and needs none (OD-13).

## What this campaign does

- **Campaign III.** EIE gets a **reusable Odoo CRM ingress adapter**. Its first and only capability here is
  **observed CRM associations**.
  - Route (fixed): Odoo pushes through Constellation.Gate to EIE, which translates the structural fact into the
    existing CEG relationship contract and sends it back through Gate `sync` to CEG.
  - CEG keeps graph meaning, persistence and scoring.
  - The first fixture is a stored Odoo association whose meaning the domain owner has already declared:
    `plasticos.match.exclusion` → CEG `EXCLUDED_FROM`. This is conditional on the operator's mapping admission at G3.
- **Campaign IV.** Residual capability closure, independent of III. It starts by honestly reconciling the open
  Campaign II PRs (#531, #532, #534) and the ledger ids they cite.

## Reading order

1. [OPERATOR_DECISIONS.md](OPERATOR_DECISIONS.md): what binds, by provenance class. Explicit operator decisions,
   approved recommendations, implementation constraints, and unapproved proposals are kept apart.
2. [AUDIT.md](AUDIT.md): findings, verified facts, the 35-row census, and the Campaign III write set against open PRs.
3. [ARCHITECTURE.md](ARCHITECTURE.md): route, responsibilities, module layout, contracts consumed, trust chain, Route A.
4. [CONTRACTS.md](CONTRACTS.md) and [contracts/](contracts/): the one new transport payload and its golden fixtures.
5. [EXECUTION.md](EXECUTION.md): gates G0-G4, work units, dependency graph, CTO runbook, stop conditions.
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

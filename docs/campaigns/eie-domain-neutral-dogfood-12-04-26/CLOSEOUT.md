# Closeout: campaign eie-dn-dogfood (stand-down 2026-12-05)

The operator ordered this stand-down. Every authorized lane has merged. No campaign PR is open, and
no lane is running. The campaign resumes only on an answer to one of the open decisions in
[DECISIONS.md](DECISIONS.md) ("Open, awaiting the operator").

## Final state

The EIE `main` at stand-down is `74a8b5de`.

| PR | Lane | Merge commit | Independent audit |
|---|---|---|---|
| #550 | Successor planning pack | `3c58141e` | — |
| #551 | E1 `l9-org-eie` fixture cartridge and CEG mapping | `4e544089` | PASS |
| #552 | VERIFY salted commitment | `cb2fedc9` | PASS |
| #554 | Pack corrections (D19 claim, S2c revision) | `0b9b3f3a` | PASS at its final head |
| #555 | E3 measurement of the existing observation-to-inference path | `8609e69f` | PASS |
| #557 | E2 extractor, frozen run and E4 measurement. Collapsed from #553 and #556. | `33eb77f4` | PASS at its final head |
| #558 | N21 contract v1 EIE acceptance record | `eae69ce6` | PASS at its final head |
| #548 | Relationship-evidence withdrawal v1 (D-2/D-3/D-4). Merged after CEG #666 (`2760b2fb`). | `9e6562f3` | PASS, plus a CEG cross-check |
| #559 | E5 repair: observation premises with lineage, behind `L9_OBSERVATION_PREMISES_ENABLED` | `a8fe8d02` | PASS at its final head |
| #560 | Successor plan for L9 intelligence acquisition and domain compilation | `024e7ad8` | PASS at its final head |
| #561 | E5b generic field-reference operand `value_from`, behind `L9_RULE_FIELD_REFERENCES_ENABLED` | `9083a5f1` | PASS |
| #562 | Fix: `build_unlock_index` lists each rule once per field | `d5cb59f2` | PASS |
| #563 | Lane 4: EIE cartridge JSON Schema export, index and validator CLI | `74a8b5de` | PASS |

Every engine change is behind a flag that is off by default. With the flag off, behaviour is
byte-identical.

## What the campaign proved and what it did not

- **Proved, with acquisition and qualification separated (C1, C4):**
  - Independently acquired observations become typed evidence with exact `source_ref`s.
  - Observations can serve as inference premises with lineage (A8).
  - Supersession is distinct from contradiction (A6 and A6b).
  - Evidence-class admissibility holds.
  - Requests that carry observations spend nothing on paid providers.
  - Rules can compare two acquired fields generically.
- **Not proved:** EIE has not yet derived new L9 intelligence. On the frozen L9 data the inference
  column is empty (E4 and E5 ledgers), because no L9 rule exists. The first positive proof is R1
  (SUCCESSOR §6). It is blocked on `Q-R1VOCAB`.

## Cross-repository state

| Item | State |
|---|---|
| CEG #666 contract v1 | Merged `2760b2fb`. CEG readers #712 and #713 exclude withdrawn evidence behind `withdrawn_edges_excluded_enabled`. Deploy order: both CEG flags on, then EIE's `L9_RELATIONSHIP_WITHDRAWAL_ENABLED`. |
| Semantic Compiler | Has recorded the EIE pin candidate: EIE `74a8b5de`, schema sha256 `7eb88bc7…9caa9d`, version `1.0.0`, validator `tools/cartridge_contract.py validate`. No compiler work starts until its operator allocates capacity (`Q-COMPILER`). |
| CEG #400, compiler #16, EIE #280 | Reconciled in SUCCESSOR §7. CEG keeps #400 as written until its operator adopts the two-derivatives decision (`Q-CEG2D`). |

## Known findings not addressed by this campaign

- ADV-DIGEST D26 (advisory) reports:
  - 14 open gitleaks alerts, cost UNKNOWN;
  - 3 broad `except` handlers: `tools/audit_engine.py:288`, `chassis/middleware.py:32` and
    `perplexity_client.py:36`.
  They are routed as `Q-SECTRIAGE`.
- #548's squash history carries one commit subject that cites "D19 A". A correction comment of
  record is on #548, and the N21 acceptance record is the authority.

## Records

- Decisions: [DECISIONS.md](DECISIONS.md) and the machine copy [decisions.json](decisions.json).
- Plan and lanes: [SUCCESSOR-ACQUISITION-COMPILATION.md](SUCCESSOR-ACQUISITION-COMPILATION.md) and
  `lanes/E2` to `lanes/E5b`.
- Memory was OFF for the whole campaign (`OD-MEM`). No Memory record exists.

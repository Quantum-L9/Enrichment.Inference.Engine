# Acceptance matrix (test specifications, not executed tests)
Use existing owning suites and native commands after discovery. For defects, capture known-red witness before fix and known-green after; for existing invariants prove behavior without manufacturing failure. Test with real disposable PostgreSQL where transaction semantics matter, deterministic provider doubles for cost control, and real Gate integration where routing is the claim.

| ID | Scenario | Required assertion |
|---|---|---|
| S01 | Disabled sweep | No sweep admission; existing converge remains available |
| S02 | Missing Gate action ownership | No activation; no bypass or collateral converge outage in accepted deployment |
| S03 | Authorized candidate through Gate | Readiness checked, pinned cartridge used, result stored and consumed |
| S04 | Not-ready candidate | Skipped with reason, no provider research |
| S05 | Concurrent reservations near budget | Atomic ledger prevents over-reservation; tenant/day isolated |
| S06 | Duplicate operation/retry | No duplicate research or double charge for same admitted operation |
| S07 | Unknown provider spend | Existing reservation charged conservatively; no false zero cost |
| S08 | Stale worker and partial failure | Recovery closes stale work; no false completed count |
| S09 | Result paging and expiry | Contract-defined paging, TTL and tenant isolation preserved |
| S10 | Bounded live proof | Real consumer retrieves results; actual spend reconciled where available; operator-approved cap respected |
| C01 | Paired baseline/candidate | Incremental valid-field recovery demonstrated or no-op disposition |
| C02 | Off-schema/withheld target | Never researched or emitted contrary to existing authorization |
| C03 | Refused derivation cascade | Descendants of refused inputs cannot survive |
| C04 | Graph feedback alone | No autonomous research or sweep launch |
| C05 | Target consumption and retry | Existing claim lifecycle prevents stale leakage/duplicate application |
| C06 | Exhausted pass/budget | Correction cannot bypass existing stopping or cost limits |
| C07 | Combined sweep/corrective | Same contract, provenance and accounting invariants hold end to end |
| G01 | Discovery and proposal | Candidate does not become effective schema |
| G02 | Wrong owner/domain/node/digest | Approval refused; effective pointer unchanged |
| G03 | Rejected or stale approval | Cannot publish; no effective mutation |
| G04 | Exact approved bytes | Immutable spec and receipt match digest; explicit reviewer/reference |
| G05 | Concurrent publication | CAS rejects stale predecessor; no lost update |
| G06 | Native reader | Reads published bytes only; proposal DB cannot override |
| G07 | Rollback | Prior valid immutable publication restored through existing operator path |
| G08 | Legacy promotion event | Does not alter effective native schema |
| G09 | Chassis acknowledgment | Never represented as approval/publication success |
| X01 | Scope guard | No hierarchical synthesis activation, implementation or new consumer integration |
| X02 | Regression | Existing converge, graph-return, persistence, tenant isolation and domain publication tests pass on combined revision |

Metrics: sweep eligible/completed/skipped counts, valid gap coverage, estimated/actual spend distinction; corrective valid-field recovery, calls, cost and provenance errors against baseline; schema publication integrity, rejection behavior and reader-visible version. Numeric improvement threshold and live spend cap require operator agreement before paid proof. No claimed PASS in this pack.

## Completion evidence format (local reporting guidance)
For every case record case ID, target SHA, dependency SHAs, environment, fixture identity, observed expected/actual behavior, evidence pointer, disposition and residual risk. Distinguish estimated spend from vendor billed spend. Record baseline/candidate comparison even if no code changes are justified. A blocked live proof is not PASS. Do not count a mock Gate or mocked consumer as proof of live routing or consumption. Existing 28 cases remain specifications, not executed tests.

# Comparative tests and closure
All tests below are specifications, not executed results. Freeze fixtures, oracle, baseline SHA, candidate SHA, provider scripts, budgets and comparison metrics before evaluating candidates. Use deterministic doubles and isolated persistence. Same inputs and authorized call budget for baseline and candidate; report per-case deltas and regressions, not only aggregate averages.

| ID | Required witness | Expected outcome |
|---|---|---|
| A01 | rejected graph output with actionable missing evidence | valid target persisted and consumed once on authorized convergence |
| A02 | duplicate/replayed feedback | no duplicate target or provider charge |
| A03 | feedback without consumer authorization | zero provider calls |
| A04 | wrong tenant/entity/cartridge or undeclared target | refused without contamination |
| A05 | failed claim/retry and exhausted budget | recoverable durable state; no bypass |
| A06 | paired actionable versus already-resolved cases | improvement in valid resolution or avoided futile work; no regression |
| B01 | useful missing rule with all premises | correct admitted output and provenance, zero extra calls |
| B02 | missing or refused premise | no derived descendant contamination |
| B03 | conflicting facts, wrong type/unit | fail closed under existing policy |
| B04 | duplicate rule and cyclic dependency | no duplicate or unbounded derivation |
| B05 | different tenant/domain cartridge | no domain leakage |
| B06 | paired equivalent and novel rule cases | incremental correct inference or no activation |
| C01 | healthy primary provider | no unnecessary fallback |
| C02 | timeout/unavailable/malformed primary | bounded authorized fallback if supported |
| C03 | exhausted budget/deadline or unapproved provider | no further calls |
| C04 | low quality/conflicting source | no confidence inflation; preserve provenance |
| C05 | retry/replay | no duplicate billable work beyond existing contract |
| C06 | paired provider scenarios | improved admitted evidence or lower cost/calls without quality regression |
| D01 | malformed or incompatible evidence | rejected at existing owner |
| D02 | valid unusual evidence | preserved without false rejection |
| D03 | duplicate/conflicting observations | existing evidence-state policy preserved |
| D04 | observed fact and immutable consumer field | no silent rewrite or direct CRM write |
| D05 | unit/domain/tenant mismatch | no contamination |
| D06 | paired dirty and clean fixtures | fewer invalid admissions with no valid-evidence loss |
| X01 | Realization I sweep, corrective retrieval and schema publication | no regression against exact baseline contracts |
| X02 | combined candidate head | shared convergence state, provenance, persistence and budget invariants hold |
| X03 | Gate/CEG/Odoo acceptance seams affected by changes | pinned peer contract tests and required rerun; no synthetic result called production proof |
| X04 | deferred and excluded capabilities | no hierarchical synthesis, autonomous agents or n-ary activation |
| X05 | no-benefit candidate | documented no-op/retirement proposal, not forced activation |

## Evidence deliverables
Per lane: source inventory with immutable coordinates, eight-stage traces, baseline and candidate comparison table, rejected alternatives, exact write set and dependency matrix, proposed minimal delta, test receipts and residuals. Cross-lane: combined head and peer pins, regression receipts, acceptance impact report, independent review and closure ledger. Metrics: valid admitted fields, invalid admissions, rule provenance, repeated targets, provider calls/tokens/estimated spend/latency. Actual vendor cost and business outcome remain unknown until separately authorized live proof. Report actual values, no fabricated PASS. No fixed percentage uplift mandated; require at least one material predeclared improvement and no consequential regression. CTO must approve any tradeoff rather than average away a safety failure.

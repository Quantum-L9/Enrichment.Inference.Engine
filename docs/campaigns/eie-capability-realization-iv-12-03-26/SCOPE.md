# Exhaustive predecessor partition

| Census row | Capability | Destination |
|---|---|---|
| 1 | Single entity enrichment | A |
| 2 | Multi-pass convergence | A |
| 3 | Inference rule engine | A |
| 4 | Inference-unlock ranking | A |
| 5 | Budgeted sweep | I |
| 6 | Graph-return enrichment targets | A |
| 7 | Graph sync | A |
| 8 | CRM scanner | B |
| 9 | Event emission | C |
| 10 | Idempotent persistence/recovery | C |
| 11 | Domain spec reader/publication | B |
| 12 | Batch enrichment | B |
| 13 | Schema discovery | B |
| 14 | Governed schema proposal/approval | I |
| 15 | Corrective retrieval | I |
| 16 | Legacy inference registry | II |
| 17 | Waterfall engine | II |
| 18 | Provider quality scoring | II |
| 19 | Outcome dispatcher | II |
| 20 | Data hygiene agent | II |
| 21 | Separate audit persistence | C |
| 22 | Local scoring/decay | D |
| 23 | Lead routing | D |
| 24 | Deal risk | D |
| 25 | Sales handoff | D |
| 26 | Legacy graph sync client | E |
| 27 | Automatic schema promotion | I boundary / IV residual only |
| 28 | Legacy transport enforcement | E |
| 29 | Hierarchical synthesis | DEFER |
| 30 | N-ary inference | DEFER |
| 31 | Observed CRM relationships | III |
| 32 | CRM writeback | HOLD |
| 33 | CRM source adapters | III |
| 34 | MCP server | HOLD |
| 35 | Synthetic simulation bridge | HOLD |

I: sweep, corrective retrieval, governed schema evolution. II: inference registry, waterfall/provider quality, outcome dispatcher, hygiene. III: Odoo-first adapters and observed relationships. DEFER: explicit operator deferral; no changes. HOLD: retained earlier proposed deferral, not new operator approval; only record resumption prerequisites. IV covers 19 residual rows plus the narrow automatic-promotion retirement check (no duplicate schema work). Existing active rows require evidence of use, not mandatory code. No new CRM writeback, MCP serving or simulation activation.

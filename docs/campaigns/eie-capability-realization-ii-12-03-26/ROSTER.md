# Agent roster: the recon and close-out pool

This roster is the CTO's pool for campaign `eie-capability-realization`, as of 2026-12-03 ~13:50 EST.

The pool has five agents, launched through `cto_mode.py launch-spec` with the canonical child prompt. All of them:
- start from `Quantum-L9/Cursor-Governance` as their session source;
- run `/coding-agent` mode with projection `l9.projection/coding-agent-execution@1` (ACTIVE before any change);
- report only by `CTO-STATUS`, `CTO-QUESTION` and `CTO-BLOCKER` lines in their own transcripts;
- never merge.

The CTO reads transcripts, relays audit heads and merges under D10. The machine record is `.l9/cto-mode/campaign.json` in the CTO workspace; a new CTO adopts the pool from it without relaunching anyone.

| Slot | Session | Title | Lane | Role | Model / effort | Repositories | Brief | Since |
|---|---|---|---|---|---|---|---|---|
| agent-1 | `session_01FYrDGXScwT1odmGJeUAo6A` | eie-S10 | **S10** (Realization I close-out): bounded live sweep proof | builder | opus / medium | EIE (push); Gate, CEG, Gate_SDK (read-only) | Realization I `lanes/S10_LIVE_PROOF.md` (its spec, written by the agent) | 2026-12-03 17:40Z |
| agent-2 | `session_01FYrDGYxYHb42hXnZ2sFqJ4` | eie-phase0 | **N12** (Realization I close-out): P05 synthneutral sync `ExecutionError` | builder | opus / medium | EIE (push); CEG, Gate, Gate_SDK (read-only) | CTO ASSIGN N12, 2026-12-03 18:15Z | 2026-12-03 03:56Z |
| agent-3 | `session_01FYrDGaBC5XQnaW1i1kRtfr` | eie-R2-ad | **R2-AD**: Phase 0 refresh, plus Lane A (outcome feedback) and Lane D (data hygiene) recon | recon / builder (docs) | opus / medium | EIE (push); CEG, Gate (read-only) | [briefs/R2-AD.md](briefs/R2-AD.md) | 2026-12-03 18:44Z |
| agent-4 | `session_01FYrDGXaQVHRQ2f9L1WzhCH` | eie-R2-bc | **R2-BC**: Lane B (inference rules) and Lane C (provider intelligence) recon | recon / builder (docs) | opus / medium | EIE (push); CEG, Gate (read-only) | [briefs/R2-BC.md](briefs/R2-BC.md) | 2026-12-03 18:44Z |
| agent-5 | `session_01FYrDGZdA13Z2b9beEqWuBc` | eie-L2 | **Audit**: independent auditor for every lane PR | auditor | opus / medium | EIE, plus clean read-only peer checkouts | relayed `CTO AUDIT <pr> <head>` | 2026-12-03 03:56Z |

## What the recon agents produce (D0-D2)

| Agent | Documents | Gate | Must contain |
|---|---|---|---|
| R2-AD | `PHASE0_REFRESH.md`, `lanes/A_OUTCOME_FEEDBACK.md`, `lanes/D_DATA_HYGIENE.md`, `OVERLAP.md` | D0, D1, D2 | See below |
| R2-BC | `lanes/B_INFERENCE_RULES.md`, `lanes/C_PROVIDER_INTELLIGENCE.md`, `lanes/BC_OVERLAP.md` | D1, D2 | See below |

**R2-AD must deliver:**
- the baseline SHA, open PR heads and the governing bundle revision;
- for each candidate, an eight-stage trace, observed/inferred/unknown labels and a disposition;
- the exact proposed delta, as files and symbols;
- A01-A06 and D01-D06 as frozen executable specs;
- the overlap matrix, naming the owner and predecessor for every overlap.

**R2-BC must deliver:**
- a rule-by-rule inventory, classed as duplicate, useful-missing, invalid, domain-owned or unknown;
- the F17-ARCH004 blockers re-enumerated, each marked current, fixed or stale;
- the active and dormant provider paths, the cost tracker and the S10a clamp;
- B01-B06 and C01-C06 as frozen executable specs;
- the overlap matrix.

Every recon lane is **read-only** against product code. It publishes Markdown under this directory through `PR_REMEDIATE=0 make pr`, and agent-5 audits it for completeness against the code.

## Retired slots

These slots were stood down on 2026-12-03 17:37Z at the operator's direction ("archive idle children"). Each lane had merged, with no unpushed work.

| Session | Title | Last lane | Merged PR |
|---|---|---|---|
| `session_01FYrDGW6B6PTHdeeKuzifa9` | eie-503 — docs | S10a sonar clamp | #522 |
| `session_01FYrDGYGP4PeHpw3VEc4zN6` | eie-L1 | N10 close-out fixes | #523 |
| `session_01FYrDGaGAxtAjZ43RHW9VKq` | eie-L3 | N9 converge e2e signing-key list | #521 |

## Coordination facts a new CTO needs

- **Cross-CTO messaging is not available.** The governance hook (G13) blocks this CTO from messaging sessions outside its pool, including the `Cognitive.Engine.Graphs campaign` CTO. CEG-side fixes therefore go to the operator to relay (P05 went this way: CEG #652).
- **Operator approval does not carry across sessions.** An approval the operator gives in the CTO session does not reach a child's permission checker. A child that hits a permission denial needs the operator to approve inside that child's session; that is how S10's egress relay was unblocked.
- **The rail is CTO-run.** The CTO keeps a local gate_loop rail in its workspace, with images built at the pins. It reruns the affected cases before merging any PR that changes rail behavior.

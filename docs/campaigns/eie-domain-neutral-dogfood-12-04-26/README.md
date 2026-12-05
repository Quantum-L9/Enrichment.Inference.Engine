# EIE Domain-Neutral Evolution and Recursive Dogfooding (EIE-DN-DOGFOOD)

Status: **Stood down 2026-12-05.** All authorized lanes have merged; see [CLOSEOUT.md](CLOSEOUT.md). Admitted 2026-12-04. The operator approved OD-1, OD-2, OD-3 and OD-5, deferred OD-4, and bound launch constraints C1–C7 ([DECISIONS.md](DECISIONS.md)). Only E1–E5 are authorized; E6 and E7 are unadmitted.
Target: `Quantum-L9/Enrichment.Inference.Engine`
Census head: EIE `main` `856901f889ea3e006e34aaee8539e0cf7445976d` (2026-12-04). CEG `main` `81d4138`. Gate `1b599afb`.
Refresh `main`, open PRs and peer heads before any lane starts. Nothing here is asserted current at execution.

## Objective

Make EIE L9's generic, goal-directed engine for acquiring knowledge and drawing inferences, and use it first on one real knowledge gap of L9's own. RevOps (plasticos and Odoo) and L9 become two independent reference domains that use the same native mechanisms. The aim is a faster L9 flywheel built from existing capabilities, not more EIE features.

## Read order

| # | File | Deliverable |
|---|---|---|
| 1 | [CENSUS.md](CENSUS.md) | Reconciled capability and campaign census, residual classification |
| 2 | [ROADMAP.md](ROADMAP.md) | Revised domain-neutral roadmap, and the dependency order for E1–E7 |
| 3 | [OWNERSHIP.md](OWNERSHIP.md) | Cross-campaign ownership and collision matrix |
| 4 | [EVIDENCE-SOURCES.md](EVIDENCE-SOURCES.md) | Discovery of evidence providers and specialist sources, and reuse assessment |
| 5 | [FIRST-PROOF.md](FIRST-PROOF.md) | Minimum L9 reference-domain proof, pre-registered |
| 6 | [ACCEPTANCE.md](ACCEPTANCE.md) | Acceptance matrix and independent verification protocol |
| 7 | [DECISIONS.md](DECISIONS.md) | Remaining operator decisions, the smallest launch set first |

## Phase 0 activation record

- EIE campaign state was recovered from `docs/campaigns/eie-capability-realization-12-02-26/` (I), `docs/campaigns/eie-capability-realization-ii-12-03-26/` (II), and PR #535 at `3529aac9` (III/IV, open, **not admitted by this PR**).
- **Agent pool.** The 140 most recent account sessions contain no active EIE CTO and no EIE lane. The last EIE CTO (last-mile, 2026-11-30) is archived. The CEG-DOMAIN-NEUTRAL-DOGFOOD CTO and its S1, S2c, VERIFY and AUDIT lanes are idle and waiting on review. This Phase 0 launched no children. It duplicated no CTO and relaunched no lane.
- **Discovery.** Five read-only discovery tracks ran (D1–D5); their results are folded into the files above. No tests were run and no repository changed apart from this directory.
- **Projections.** The CTO and Architect mode projections were not re-verified in this session: `NOT RUN`. A lane that needs them must verify them at its own start.

## Boundaries

- Docs only. No new repositories or infrastructure, no production flags, no paid provider calls, no live graph mutation.
- No change to CEG, Gate, Meta, Topology, Memory or CI repositories under this campaign.
- No reopening of completed Realization I–IV work. The Odoo adapter lane (#542/#543) stays an independent commercial lane. #535 stays unadmitted.
- Hierarchical synthesis and n-ary inference stay deferred (`docs/campaigns/eie-capability-realization-12-02-26/DEFERRED.md`).
- Admitting this PR authorizes only the lanes named in [DECISIONS.md](DECISIONS.md) OD-1. It is not unrestricted implementation authority.

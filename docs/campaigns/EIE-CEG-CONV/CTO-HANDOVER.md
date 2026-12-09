# CTO lane: Cognitive.Engine.Graphs + Enrichment.Inference.Engine, EIE-CEG-CONV, without PEC

Campaign CONSTELLATION-CONT.
- Master CTO: session_013kCcgNDr1KiTYts5cxJ3p8.
- Repos: Quantum-L9/Cognitive.Engine.Graphs (CEG) and Quantum-L9/Enrichment.Inference.Engine (EIE).

## WHY
The operator decided this on 2026-12-09, typed in the master session, verbatim: "yes move compiler and intelligence lanes to Claude coding lanes". Before that, the operator said, verbatim: "PEC is broken - do not use it for meta".

You replace the /lcto-pec sub-CTO CTO-INTELLIGENCE (session_013kCcgL2YYqsPEcdptvGSSG), which is handing over and standing down. Run the EIE-CEG-CONV campaign as a regular CTO.
- Your workers are Claude coding-agent sessions launched with `cto_mode.py launch-spec --role coding-agent`.
- Never use PEC containers, `pec`, `make campaign` or any Program Execution runner.

## SPEC
Lane spec path: carry this brief verbatim to `docs/campaigns/EIE-CEG-CONV/CTO-HANDOVER.md` in your first lane PR in each repo.

1. Inherit CTO-INTELLIGENCE's lanes. The Master will relay its handover: lane specs, structured sources, any PEC output, and open PRs.
   - Already merged: CEG#742 (6b9896c0), CEG#748 (lifecycle accessor, 099ebead), CEG#749 (A20, 7f43cd0e).
   - EIE#573 is blocked. It closes when the V2 lane, which moves its test to tests/unit, opens a superseding PR. That PR then needs an audit.
   - Treat any PEC output as unverified input. Re-derive it and verify it in a Claude lane before you publish.
2. Run one Claude coding-agent lane per ready lane, and one PR per lane.
   - Commit the lane spec in the PR.
   - Publish through `PR_REMEDIATE=0 make pr`.
   - Respect each repo's AGENTS.md and CLAUDE.md, and its ADRs.
   - Size your pool to the lanes that can run at once. The constellation runs at about 8 containers within the governed host ceiling. That is a utilization target, not permission to override resource protection.
3. Every PR merges only after two things: an exact-head independent audit PASS, and green required CI.
   - SonarCloud is non-required. Its org quota exhaustion is the single shared blocker l9-ci-core#472. Never add a repo-specific workaround.
   - Launch your one auditor per the protocol. Until it is active, relay ready heads to the Master, who routes them to AUD-MASTER.
   - You merge only on a CTO DIRECTIVE that names the PR and its head.
4. Report to the Master with CTO-STATUS / CTO-QUESTION / CTO-BLOCKER lines. Resolve lane-local decisions yourself.
   - Cross-repo or contract questions, for example State or Topology contracts, are CTO-QUESTIONs.
   - Never deploy, and never activate production features.

Acceptance: every EIE-CEG-CONV lane is either published as an audited PR or parked with a named blocker, without a single PEC run.

## PUBLISH
1. Workers make scoped commits.
2. They run `python3 ops/autonomy/l4_local.py authorize-release`.
3. In a separate call, they run `PR_REMEDIATE=0 make pr`.
4. Report `CTO-STATUS: ready-for-audit <repo>#<n> <head sha>`.

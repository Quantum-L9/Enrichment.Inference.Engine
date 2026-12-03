# CTO / Claude Code handoff (read-first campaign)

## Mission, without historical chat

Create a second-generation, Odoo-first observed CRM association realization plan and minimal implementation path for EIE/CEG, using only Constellation.Gate for consumer traffic to EIE. The operator has NO HubSpot or Salesforce accounts and wants existing adapters preserved. An `OdooClient` already exists in EIE as a disabled optional outbound XML-RPC writeback target: DO NOT duplicate or mistake it for the missing Odoo-source inbound adapter. An existing HubSpot-specific observed producer and synthetic EIE -> Gate -> CEG integration witness exist; however a Gate -> EIE observed-relationship inbound action is not currently advertised. Try Odoo's existing Gate `sync` identity -> CEG first, and add EIE to the ingress route only if evidence demonstrates an essential missing EIE-owned behavior. No direct Odoo/CRM client calls EIE under any circumstance. N-ary and hierarchical synthesis are DEFERRED.

## Repository access bounds for this planning handoff

```
repository_access:
  writable: []
  read_only:
    - https://github.com/Quantum-L9/.github
    - https://github.com/Quantum-L9/Enrichment.Inference.Engine
    - https://github.com/Quantum-L9/Constellation.Gate
    - https://github.com/Quantum-L9/Cognitive.Engine.Graphs
    - https://github.com/cryptoxdog/IB-Odoo_19
  unlisted_repositories: no_access
```

This is READ-ONLY Phase 0. No repository edits, branches, PRs, releases, env/credential changes, paid calls, deployment or schema admission. If a code task is approved separately, emit a NEW access header with one individually authorized writable repository and exact read-only dependencies; do not silently promote the above list to writable. GitHub connector access itself does not grant authorization. The separate, validated implementation-delegation workflow controls actual coding.

## First assignment: bounded source and option assessment

1. Re-resolve current branch heads, semantic authority and actual consumer projections (or record Unknown); identify any newer PRs touching the relevant seams.
2. Inspect this pack's `SOURCE_CENSUS.md` and reproduce the key source facts against current SHAs. Complete 8-stage realization traces for observed relationship producer and Odoo source adapter.
3. Reconcile Odoo model/record rules, Gate caller identities/action ownership (including manifest-derived registrations), EIE handler/advertisement, CEG tenant observedfrom/refnamespace and endpoint identity.
4. Compare two routes: **A** Odoo -> Gate `sync` -> CEG vs **B** Odoo -> Gate -> EIE -> Gate `sync` -> CEG. Demand a failing counterexample proving B necessary before choosing it. Do not fabricate the EIE action or its admission.
5. Write deterministic tests and expected outcomes for Odoo association membership, provider identity, negative failures and graph proof. During Phase 0 this is a *test specification* only, not repository mutations.
6. Check conflicts with operational acceptance and Capability Realization II; return exact shared symbols/files, peer revisions, staging and dependency order.
7. Return the smallest executable next task, necessary owner authorization and corresponding acceptance witness.

## If future implementation is authorized

- Option A: implement at Odoo/CEG existing owners. Do not patch EIE to force it into a needless path.
- Option B: preserve active EIE contracts and existing CRM adapters; work only after Gate action owner and caller policy, EIE advertised handler and Odoo use of sole SDK bridge are owner-approved. Never issue a direct request to EIE.
- Every change must be independently verified against its exact target. Do not invent tests, scripts, build targets, publication paths, external credentials or a new service.
- Publish only through the organization-admitted controlled path after independent read of its current authority; do not direct-push or merge as a side effect of this campaign text.

## Expected report to operator

One table per lane: intent -> code -> caller -> Gate path -> config -> schema -> persistence -> consumer -> observable outcome; classification confirmed/inferred/unknown; Option A/B result; red/green witnesses and measured graph/score outcome; minimal owner task list; no-change proof for HubSpot/Salesforce, n-ary and hierarchical synthesis; separate operational acceptance status; exact SHAs and any blocked authority or scope.

## Main traps to avoid

- 'Odoo adapter missing' is false. The existing adapter exists but serves a different purpose.
- Existing EIE HubSpot producer -> Gate -> CEG witness does not prove Odoo -> Gate -> EIE ingress.
- Gate `sync` is CEG-owned and the Odoo consumer key is explicitly forbidden from sending it. The sync identity is separate.
- A tenant spec mirror alone is not CEG-verified.
- `confidence=1.0` is certainty that a source association exists, not proof that a company wants to buy.
- `converge` payload must not be overloaded with relationship assertions.
- A green synthetic graph test does not establish production source permissions, approval, score value or deployment readiness.

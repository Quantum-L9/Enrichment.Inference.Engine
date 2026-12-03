# Explicit deferred capabilities

## N-ary inference: DEFER (operator instruction 2026-12-03)

What it is: infer a result from several jointly necessary facts rather than one observed edge or one rule. The earlier audit identified `app/engines/inference/nary_inference_engine.py` (NAryFact, NAryRule, confidence/decay/provenance and combined inference) as implemented but lacking a verified active runtime data/contract/inference-bridge path.

Why deferred: it is not required to prove Odoo-source relationship evidence and could introduce more meanings, causal assertions, tenant rules and graph-vs-EIE ownership before the source facts and consumers are settled. This is a complex capability, not a cheap wiring fix. No activation, new n-ary test campaign, refactor, inferred n-ary graph edges, source-specific rules or integration work in Campaign III. Preserve existing tests and feature defaults. Owner or reason may be revisited ONLY under separately approved scope.

When to resume: a real, named consumer use case requires a jointly necessary multi-fact derivation that EIE's existing rules and CEG's current graph reasoning cannot faithfully represent; domain/tenant semantic owner agrees source facts, rule placement and provenance; a minimal paired test proves incremental benefit; the operator explicitly authorizes a new campaign. No date-based trigger.

## Hierarchical synthesis: STILL DEFER (operator instruction repeated 2026-12-03)

Earlier EIE audit: `app/engines/convergence/hierarchical_synthesis.py` generates deterministic composites grouped by convergence pass rather than domain meaning, with no verified production consumer. It must not be reactivated as a surrogate for Odoo semantic intelligence.

Why deferred: requires alignment with `cryptoxdog/IB-Odoo_19` PlasticOS Semantic Kernel initiative and existing CEG graph meaning. Current campaign is CRM associations and routing, not higher-level evidence synthesis. No activation, testing, rewrite, output-contract extension or automatic node creation in Campaign III.

When to resume: the existing PlasticOS Semantic Kernel Activation and Integration campaign is restarted, authoritative Odoo semantic record families are reviewed, an actual downstream need cannot be met by field-level evidence or existing graph relationships, and EIE-vs-CEG composition responsibility/provenance/invalidation/tenant isolation are agreed. Explicit future authorization required. No date-based trigger.

## Scope guard

N-ary and hierarchical modules may appear in the codebase and baseline tests; their mere presence is not permission to wire them, clean them up, or introduce another semantic layer. Both deferrals survive any A/B route decision.

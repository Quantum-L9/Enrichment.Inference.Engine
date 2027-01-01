# EIE internal-intelligence census (l9-ops)

Mandate: make `Enrichment.Inference.Engine` (EIE) L9's internal
evidence-enrichment and deterministic inference engine — derive additional
intelligence from evidence L9 already produces, with zero external research
and zero paid provider calls, without duplicating CEG (relationships/graph
intelligence, scoring, ranking) or absorbing Memory/State/Command Center
responsibilities. PlasticOS behavior is preserved. Nothing here authorizes
production activation or publication of the `l9-ops` cartridge; publication
still needs a named human reviewer and approval reference
(`docs/runbooks/native-domain-publication.md`, `CARTRIDGE-REVIEW-0.3.0.md`).

Baseline reproduced in this sandbox on `main` @ `766bc392`:

- Producer replay byte-clean:
  `python tools/l9_ops_observation_requests.py --evidence tests/fixtures/l9_ops_topology/inputs --out tests/fixtures/l9_ops_topology --check` → exit 0.
- `tests/contracts/test_l9_ops_cartridge.py`,
  `tests/unit/test_l9_ops_observation_requests.py`,
  `tests/unit/test_observation_premises_tenants.py` → 84 passed.
- Synthetic run shape: 14 repositories, 54 observations, 13 inferred,
  45 unknown — matching the campaign record (0 provider calls, 0 tokens).

## What exists today

### Producers (authoritative internal evidence)

| Producer | Evidence | Carried into EIE today? |
|---|---|---|
| Topology lowering (`l9-ops.topology-lower/v1`, CEG slice 1) | `repositories`, `capabilities` (kind/name), `provides`, `depends-on` batches; per-edge `confidence`, `source_revision`, file:line `source_ref`; packet `published_at` | Yes — via `tools/l9_ops_observation_requests.py` as request-v2.1 observations (`source_kind: l9.observed.topology`) |
| CI evidence | Not lowered into EIE requests | No |
| Telemetry / runtime | Not lowered | No |
| State / Memory / deployment | Not lowered | No |

Only Topology evidence reaches the `l9-ops` cartridge today. Every other
opportunity below is blocked on a producer/lowering contract, not on EIE
inference machinery.

### EIE machinery (recovered, mostly unconsumed by l9-ops)

- **Rule engine** (`app/engines/inference/rule_engine.py`): deterministic
  firing to a fixed point, cascade depth 3, priority-then-confidence
  conflict resolution, derivation chains. Operators: `CONTAINS`, `EQUALS`,
  `GT/LT/GTE/LTE`, `IN`, `NOTIN`, `ISTRUE`, `ISFALSE`, `EXISTS`; optional
  field-reference (`value_from`) comparisons behind
  `L9_RULE_FIELD_REFERENCES_ENABLED`.
- **Observation premises** (`app/engines/convergence/observation_premises.py`):
  per-field qualification — admissibility by `evidence_classes`, unit
  identity, supersession only when one value's observations are strictly
  later than every other's, otherwise `conflicting` with no premise.
  Derived confidence is bounded by premise confidence; every derivation
  names premise `source_ref`s, rule id and rule version.
- **Unlock targeting** (`rule_loader.build_unlock_index`,
  `score_unlock_potential`, `rank_fields_by_unlock`; wired in
  `convergence_controller` and `meta_prompt_planner`; corrective retrieval
  in `app/engines/convergence/corrective_retrieval.py`): ranks missing
  fields by downstream rules unlocked. Today it steers *provider* prompts.
  For `l9-ops` (premises on, `max_passes: 1`, zero providers) there is no
  consumer of that ranking — the highest-value missing evidence is computed
  but never surfaced to an L9 agent.
- **Tenant narrowing** (`L9_OBSERVATION_PREMISES_TENANTS`, #665): premises
  can be enabled for `l9-ops` only, so PlasticOS research is unaffected.
  The bare flag must never be enabled alone (Odoo requests also carry
  observations).

### The `l9-ops` cartridge today (fixture 0.3.0, unpublished)

One node (`Repository`), 4 observed aggregates (`provided_capability_count`,
`provided_capability_kinds`, `repository_dependency_count`,
`repository_dependent_count`), 2 computed booleans that merely restate a
count ≥ 1. Only `repository_id`, `revision`, `packet_id` (+ provenance
companions) sync to CEG — and CEG's own feed writes the same facts, so the
graph write stays off. Unknown stays unknown: no edge ⇒ no observation ⇒
never an invented zero/false. This is correct behavior; the gap is that no
rule derives anything a consumer cannot read directly off the premises.

## Ranked opportunity census

Ranking criterion: demonstrable downstream consumer value per unit of new
contract surface, with hard vetoes — no CEG duplication (graph traversal,
scoring, ranking), no certainty from missing/stale evidence, no new
ingestion/storage machinery.

| # | Opportunity | Evidence needed | Consumer value | Verdict |
|---|---|---|---|---|
| 1 | **Evidence-acquisition prioritization** — surface unlock-ranked missing fields per repository ("which missing topology fact unlocks the most downstream derivation?") | Existing premises + existing unlock index | Agents/Topology producers stop guessing what to emit next; directly answers "what evidence to obtain next" | **Implement now** (increment 1): deterministic, zero-provider, no new producer |
| 2 | **Capability-surface classification** — per-kind provision flags (e.g. provides `command` / `http-route` / `library-export`) and multi-kind surface, from `provided_capability_kinds` | Existing premises | Command Center / agents filter repositories by surface without re-deriving from counts; CEG keeps edges, EIE qualifies the surface per repository answer | **Implement now** (increment 1) |
| 3 | **Dependency posture** — chained classification: has observed dependencies / is depended on / both (integration point vs leaf), via cascade over existing counts | Existing premises | Readiness conversations get a qualified posture with lineage instead of raw counts | **Implement now** (increment 1), cascade rules only |
| 4 | Capability-adoption gaps (topology × deployment) | Deployment observations lowered as a second source kind | High, but needs a producer + CEG pack decision on derived properties | Blocked — needs operator/CEG contract |
| 5 | Operational-readiness discrepancies (CI × qualification × runtime) | CI + runtime evidence kinds | High | Blocked — no producer exists |
| 6 | Stale-evidence detection | Multiple packets over time + freshness policy | Medium-high; supersession machinery exists, but single-publication producer emits no withdrawals and refuses manifests that do | Blocked — needs continuous feed + retraction contract |
| 7 | Contradiction detection | Multiple authoritative observations of same field | Medium; qualification already marks `conflicting` and withholds premises — surfacing exists in field evidence | Partially exists; consumer surfacing is increment-2 material |
| 8 | Recurring-failure classification; correction effectiveness | CI findings + correction receipts + outcomes over time | Medium | Blocked — no such evidence in EIE today |
| 9 | Missing-evidence identification (contract coverage) | Existing contracts + observations | Medium; subsumed by #1 for the topology slice | Covered by #1 |

Devil's-advocate check (mandate): increments 2–3 must not merely restate
counts the way the current booleans do. The defense is composition —
per-kind flags classify *which* surface a repository provides (not derivable
from the count alone), posture chains two counts through the cascade, and
#1 converts silent unknowns into an explicit, ranked acquisition target.
Anything CEG already answers by traversal (dependents lists, provider
search) is explicitly out of scope.

## Increment 1 (this change)

Fixture cartridge `l9-ops` 0.3.0 → 0.4.0 (still a fixture; nothing
published, no flag touched, `domains/plasticos` and `app/` untouched):

- New computed, evidence-only fields on `Repository`, each `managed_by:
  computed`, derived only from present premises (unknown stays unknown):
  - `provides_command_capability`, `provides_http_route_capability`,
    `provides_library_export_capability` — `provided_capability_kinds`
    contains the kind. (Kinds are Topology's vocabulary; rules name the
    kinds the lowering emits. A kind with no rule stays observable via
    `provided_capability_kinds` itself.)
  - `has_multi_kind_capability_surface` — kind-count is not a premise, so
    this is expressed as three pairwise `CONTAINS` conditions across the
    three known kinds (command ∧ http-route ∧ … requires all three pairs;
    implemented as: command+http-route, command+library-export,
    http-route+library-export → any pair ⇒ multi-kind). Each pair is a
    separate rule so no rule needs counting.
  - `has_observed_dependencies` — restatement sibling of
    `has_observed_dependents` (closes the asymmetry: dependency count was
    observed but never derived).
  - `is_dependency_integration_point` — cascade: `has_observed_dependents`
    ∧ `has_observed_dependencies` (both ISTRUE) ⇒ integration point.
    Demonstrates chained derivation with lineage through intermediate
    computed fields.
- Producer (`tools/l9_ops_observation_requests.py`): targets list gains the
  new computed fields (never observed, rule-derived only, like the existing
  two); receipt gains a deterministic **missing-evidence section**: per
  repository, the still-unknown premise fields ranked by unlock potential
  against the cartridge's rule set (direct rule-condition counting — the
  producer stays dependency-free and does not import `app/`). This is the
  evidence-targeting surface agents consume; it makes no provider call and
  invents no value.
- Tests: cartridge contract updated for the new fields/rules; producer +
  converge tests assert per-kind flags, cascade posture, unknown
  preservation (no false from absence), lineage (rule id/version +
  premise `source_ref`), confidence bounded by premise, zero provider
  calls with premises on for `l9-ops` only, and PlasticOS isolation
  (premises tenant narrowing unchanged).

Explicitly not in increment 1: publishing `domains/l9-ops`, enabling any
flag, graph sync to CEG, new source kinds, continuous feed/retraction,
readiness/risk verdicts (no evidence supports them), and any `app/` change.

## Increment 2 (consumer qualification, PR #671 baseline)

Recorded in [CONSUMER-QUALIFICATION.md](CONSUMER-QUALIFICATION.md). The
existing consumer surface (converge `field_evidence`/`fields`) was qualified
end-to-end: cross-publication supersession and equal-time contradiction
through the real converge path, withdrawal-manifest refusal, and unlock
parity. One divergence was found and fixed: the producer receipt ranked by
distinct-field count, while EIE's canonical credit
(`inference_bridge_adapter._condition_unlock_values`) counts solely-blocked
rules — divergent on 3 of 14 fixture repositories
(`provided_capability_kinds` 4 vs 6). The receipt now reports the canonical
credit; parity is asserted per request. CI/telemetry/deployment census:
the dogfood taxonomy (`l9.executed.ci`, `l9.demonstrated.runtime`, …)
exists, but no executed-CI or runtime producer does, so those lowerings
remain producer-blocked, not machinery-blocked. Nothing published or
enabled; `app/` and `domains/plasticos` untouched.

## Remaining blockers (operator-owned)

1. Reviewer + approval reference to publish `l9-ops` (unchanged gate).
2. Whether CEG's pack declares properties for EIE-derived values; until
   then derived fields stay evidence-only (by design — CEG gains no fact,
   EIE answers gain qualified intelligence).
3. A named consumer (Command Center / agent) reading `l9-ops` answers.
4. What runs the producer per Topology publication, and the withdrawal
   contract for dropped edges.
5. Producers for CI/telemetry/deployment evidence (opportunities 4–6, 8).

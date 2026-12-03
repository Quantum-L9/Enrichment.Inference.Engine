# L2 Corrective retrieval consolidation

Lane L2 of the EIE capability-realization campaign (capability 4). Decisions D7, D8 and D9 (items 6 and 7) bind it.

## Objective

Consolidate corrective retrieval into the existing MetaPromptPlanner and inference-unlock ranking. There is no parallel loop and no new orchestration.

1. Build C01 first: a paired, deterministic comparison of `convergence_controller` with a scripted provider double. Run it on main, then with the candidate signal, over the five baseline cases: unresolved required field, low confidence, contradictory evidence, withheld field, off-schema target. Record valid-field completion, provider calls and cost.
2. Integrate only the incremental signal that C01 proves gives a strictly positive valid-field gain, with no extra provider calls and cost no higher than baseline (D9.6). The static reading: the planner already receives everything except per-field `missing_inputs` and `unlock_score` (`corrective_retrieval.py:116-138`).
3. The proven signal enters `plan_pass` inputs directly, with no new flag default (D9.7).
4. If C01 shows no gain, the lane closes with the C01 evidence and a written retirement proposal for the redundant helpers. That close still publishes a PR containing the C01 test and the evidence.

What stays fixed:

- Graph-return never launches a converge, sweep or provider call (F4).
- The unlock map only reorders.
- The planner never receives `U_mean`.

No hierarchical-synthesis work belongs to this lane.

## Acceptance

- C01: a committed, deterministic paired test over the five baseline cases records valid-field completion, provider calls and cost for main against the candidate, and the evidence section states the delta.
- C02: off-schema and withheld targets never appear in `priority_fields` and are never emitted.
- C03: a refused input's descendants are absent.
- C04: a graph-return target alone starts no converge, sweep or provider call.
- C05: on disposable PostgreSQL, graph-return targets lease, settle and expire, and are applied exactly once.
- C06: when the budget is exhausted or max passes is reached, corrective adds no pass and no tokens.
- Converge request and response v2 and provenance are unchanged.
- `make test-fast` and `make check` pass, and the pg-integration job passes, at the PR's head.

## Preserved contracts

- `docs/contracts/data/graph_return_intake.md` states and rules 1-8.
- The `CostTracker` budget and stopping reasons.
- The unlock map only reorders.

## Evidence

### What the candidate signal is

After each pass's inference, the controller builds `state.planner_unlock_inputs`: the still-missing inputs of blocked derivations (`inputs_missing` / `below_threshold`), each with the bridge's `unlock_map` score. `MetaPromptPlanner.plan_pass(..., unlock_inputs=...)` treats them as candidate gaps, the same way it treats the domain's hint fields. A field is offered only when it is a searchable leaf input (a blocked derivation target, or a field declared computed or `derived_from`, is produced by its rule and never offered, so in `raw -> mid -> final` only `raw` is), the spec declares it, it is not graph-only excluded, an earlier reply did not withhold it, the admission boundary did not refuse it, and the derivation naming it is not a descendant of a refused input. The signal changes no mode, variation budget, threshold or pass count. It is empty on pass 1.

The live inference result is the adapter's shape (`blocked_fields: dict[str, str]` plus `rule_trace` entries carrying `field`, `status`, `missing`), not the v2 `blocked: dict[str, FieldInferenceResult]` the freeze named. `planner_unlock_inputs` reads the live shape and also accepts the v2 shape. The existing `corrective_retrieval_enabled` flag and its default are untouched and are not consulted (D9.7).

### C01 — paired result (scripted provider double, `tests/unit/test_corrective_paired_baseline.py`)

The double answers only fields the pass request asks for. Completion counts the declared fields the entity did not seed (`region`, `grade`, `tier`) present in the final response.

| Case | Completion main | Completion candidate | Provider calls main / candidate | Tokens main / candidate |
|---|---|---|---|---|
| unresolved required field | 1 | 1 | 2 / 2 | 200 / 200 |
| low confidence | 1 | 3 | 2 / 2 | 200 / 200 |
| contradictory evidence | 1 | 3 | 3 / 3 | 300 / 300 |
| withheld field | 1 | 1 | 2 / 2 | 200 / 200 |
| off-schema target | 1 | 1 | 2 / 2 | 200 / 200 |

Delta: +2 valid fields in two cases, 0 in three, no extra provider calls, no extra tokens. The candidate also asks the provider for `grade` on pass 2 in the two gaining cases; that changes which fields a call asks for, not how many calls run.

Limits of this evidence: it is a fixture proof over a scripted double (no live provider, no spend), and a caller-supplied schema is the writeback contract, so a request that names its fields gains nothing (case 1).

### Guards

| ID | Test |
|---|---|
| C02 | `tests/contracts/tier2/test_corrective_consolidation_guards.py`: an undeclared, withheld or excluded input is never returned; the loop never asks for `grade` (withheld) or `phantom` (off-schema) |
| C03 | the same file: a blocked derivation naming a refused input contributes nothing; a derivation target (blocked or declared computed) is never offered, so in `raw -> mid -> final` only `raw` is; the loop asks for a refused `grade` once and not again |
| C04 | the same file: the signal module imports no orchestrator, sweep, handler or graph-return channel, and runs with the provider forbidden |
| C05 | `tests/integration/test_corrective_graph_return_pg.py`: a graph-return target is leased, consumed once with outcome `seeded`, and not re-offered; provider calls equal the baseline; concurrent leases stay exclusive. Lease expiry and fencing stay proven in `test_graph_return_store_pg.py` |
| C06 | the same guards file: with `max_passes=1` or an exhausted token budget, calls and tokens equal the baseline |

C05 is a new `*_pg.py` file under `tests/integration/` because the CI pg-integration job runs `tests/integration/*_pg.py`; a file elsewhere would not run there.

### Redundant helpers

`CorrectiveTarget`, `CorrectiveState`, `extract_corrective_targets`, `should_apply_corrective`, `apply_corrective_override`, `consume_corrective_override` and `build_corrective_state_for_next_pass` still have no runtime caller and read a `blocked_fields` / `FieldTrace` shape the live loop does not produce. Proposal: retire them, with their 15 tests, in a follow-up once the operator has merged this signal; they were left in place here so this change adds a path without deleting a tested one.

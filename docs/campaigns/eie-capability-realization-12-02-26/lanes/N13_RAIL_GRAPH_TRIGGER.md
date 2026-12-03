# N13: retire the rail's ceg-gl inference stand-in (F-A1-02)

Lane N13, campaign `eie-capability-realization`. Builder branch: `agent/eie/n13-rail-graph-trigger-feedback`, from `origin/main` `0ebdeaeb` (includes #527). Read-only pins: CEG `84bd422d45d0`, Gate `9e4d943`. Per M-CEG-SHA, this doc cites CEG commits at 12 characters or fewer.

## Spec (from the CTO brief)

The operator asked for an inference trigger that Gate can route, so the rail no longer needs a dummy. Retarget `c_feedback` (P27 and P30), and P23/P24 wherever they use the ceg-gl stand-in, to drive CEG's real graph-read trigger:
1. send a Station `sync` through Gate with the changed fact (a new `postal_code`, a raised `sync_version`, `line_provenance` as the two-writer contract requires);
2. await CEG's `graph-inference-result` at EIE;
3. assert the changed fact, the resync and the consumption as before.

Retire the driver-signed ceg-gl `graph-inference-result` rig from these cases. Keep the key only where a case deliberately tests key misassignment (P17). Never weaken a check.

## The trigger (CEG's answer, 2026-12-03)

No new CEG action is needed. The A3 graph-read trigger (CEG #540) is the sanctioned Gate-routable origin, and the already-routed `sync` action drives it. Sources:
- CEG `docs/FEATURE_GATES.md`, "Graph-read trigger (A3)";
- `engine/handlers.py`, `_schedule_graph_inference`;
- `engine/feedback/graph_inference_trigger.py`.

It fires on a committed NODE sync when all of these hold:
- both flags are on and `GATE_URL` is set (the rail's `compose.gate_loop.yml` already sets them);
- the tenant authorizes the rule (synthneutral: `infer_geography_from_postal_code`);
- `admin init_schema` has run;
- the `(evidence_revision, rule_revision)` pair changed.

It proposes nothing in three cases:
- the graph already holds the value;
- the finding set equals the last accepted one;
- the pair is unchanged.

The P22 case (`c_graph_trigger`) already passes on this trigger and is the model here.

## Change (EIE rail harness only)

### `tests/e2e/gate_loop/rail.py`, `c_feedback`

The driver no longer sends any `graph-inference-result`. Every step is an EIE converge through Gate, signed by `odoo-gl`, and EIE's own sync is the only write to CEG.

The steps:
1. **Operator step.** CEG's own `admin init_schema` runs for synthneutral, as in P22.
2. **Baseline.** A converge syncs a new Station without `postal_code`. The rule finds nothing (`no_findings`).
3. **Changed fact.** A converge on the same Station adds `postal_code` 94105. EIE's sync carries it, with a raised `sync_version` and `line_provenance`. CEG's trigger reads the stored Station and sends one `graph-inference-result` (region West) through Gate. EIE retains it under CEG's key.
4. **Consume.** A converge whose schema names `region` seeds it from the retained target. Its sync writes `Station.region` back. CEG evaluates that resync and proposes nothing, because the graph already holds the value.
5. **Plasticos justified no-op.** A Facility converge goes through Gate. Plasticos authorizes no inference rule, so its sync sends nothing.

P27 requires all of these:
- **Accepted:** CEG's obligation is `accepted`, which is EIE's complete intake ack, and exactly one result from graph reached Gate and completed there.
- **Retained:** the target is `retained` and cites CEG's rule and key.
- **Consuming converge completed.**
- **Consumed:** the converge answered `region=West`.
- **Consumed row:** the row reads `consumed_by converge:<op>`, outcome `seeded`.

`p27_requirements` and `c1_consumed_rows` are unchanged.

P30 requires all of the parts in `p30_requirements`:
- **Integrated origin:** one result, completed, with the obligation accepted and both revisions cited.
- **Changed fact:** the converge answer carries it.
- **Resync:** `Station.region = West`.
- **Resync evaluated:** CEG evaluated the resync through Gate, and it sent no further result.
- **Plasticos no-op:** its converge completed and its sync completed through Gate. It sent no result from graph, EIE holds no target for it, and its answer has no `region`.

P30 was hard-coded `BLOCKED`. It now earns `PASS` or `FAIL` from these requirements.

### `tests/e2e/gate_loop/test_rail_harness.py`

New tests:
- `c_feedback` drives only converges signed `odoo-gl`. The base, change and consume schemas are as described above, and no reason names the ceg-gl rig.
- P30 fails on each missing part.
- A table test for `p30_requirements`.
- `graph_ingress` counts only results that graph sent.

No EIE product code, cartridge, compose, CEG or Gate file changes. P10's ceg-gl cells are its key-policy matrix, which checks that only graph may originate `graph-inference-result`. They are not a feedback rig and are unchanged.

## P23 and P24 (CTO REMEDIATE #530, 2026-12-03)

The operator's intent is no dummy. The CTO answered the P23/P24 question as follows.

### P23: an end-to-end replay witness, ceg-gl rig retired

`c_inference_dup` no longer sends a driver-signed `graph-inference-result`. Its steps:
1. An EIE converge through Gate syncs a new Station with `postal_code` 94105. CEG's trigger sends one result through Gate, and EIE's intake ack makes CEG's obligation `accepted`. EIE holds exactly one target.
2. The CEG container is restarted. The restart is proven by `State.StartedAt` moving and Gate answering ready again. A CEG that does not come back raises `StackUnusableError`, which stops the run.
3. An identical converge replays the same facts through Gate.

`p23_requirements` then asserts that nothing new happened:
- CEG evaluated the replay (the sync completed at Gate, CEG logged its evaluation, and this Station's graph leg synced);
- CEG's logged decision is `unchanged` or `same_findings`, never `emit`;
- no `graph-inference-result` was sent from graph;
- EIE's target count is unchanged;
- the obligation's revisions, accepted key and status are unchanged.

The dedup lives in CEG's durable obligation in Neo4j, so it survives the restart.

**Not witnessed: EIE's intake dedup of a replayed delivery.** No node sync can produce a replayed delivery:
- CEG never resends an accepted finding set (`unchanged`, `same_findings`, `already_in_graph`);
- `admin` `emit_inference_feedback` with `retry: true` resends only `pending`, `blocked` or `unconfirmed` obligations, never `accepted` ones.

A second delivery of an accepted packet would need a driver holding CEG's key, which is the rig. That half stays with EIE's intake unit tests. P23's evidence records this under `observed.unwitnessed`.

### P24: covered by P30 plus CEG unit tests, no rail case

The ledger row is "disallowed rule, below threshold or malformed: no target".
- **Disallowed rule.** P30's plasticos no-op half witnesses it on the rail. Plasticos authorizes no `plugins.inference_rules`, so a Facility sync through Gate sends no `graph-inference-result` and EIE holds no target.
- **Below threshold and malformed.** These are CEG-internal skips in `engine/feedback/graph_inference_trigger.py` (`evaluate_entity`, `_finding_defect`), owned and tested by CEG. No synthneutral input reaches them. CEG `84bd422d45d0`, `tests/unit/test_graph_inference_trigger.py`, `test_unsendable_findings_are_skipped_with_a_reason` (read-only), skips each with its reason and sends nothing:
  - confidence 0.54: `no_confident_inference`;
  - NaN confidence: `nonfinite_confidence`;
  - empty field name: `malformed_field`.

P24 is therefore marked "covered by P30 plus CEG unit tests", not BLOCKED.

### Harness tests

New tests in `tests/e2e/gate_loop/test_rail_harness.py`:
- P23 drives only two identical `odoo-gl` converges and restarts CEG.
- P23 fails on each missing part.
- A CEG that does not come back stops the run.
- `p23_no_new_work` reads CEG's decision counts.

## Rail evidence (this container)

The images are the N12 build from Gate's `build_images.sh`; `release_set.json` records their revisions:

| Image | Revision |
|---|---|
| Gate | `9e4d943` |
| CEG | `84bd422d45d0` |
| EIE | `f9463f73` |

- EIE `f9463f73` and this branch's base `0ebdeaeb` differ outside `tests/` and `docs/` only in `.gitleaksignore`, so the EIE image is product-identical to main. The harness is not part of any image.
- The SDK is 1.3.4 on all three images, and all three sign with ed25519.

Run `20261203T194406Z-ed25519`, cases `feedback,graph_trigger,inference_dup`, key leak check clean:

| Case | Verdict | Evidence (excerpt) |
|---|---|---|
| P27 | PASS | All five requirements hold. CEG's obligation is `accepted` (decision `emit`, attempts 1). EIE retained the target under CEG's key `ceg:graph-inference:synthneutral:Station:<id>:c868bc45...`, and the consuming converge consumed it (`consumed_by converge:<op>`, outcome `seeded`). |
| P30 | PASS | All fourteen requirements hold. The baseline obligation was `no_findings`. The `postal_code` resync moved `evidence_revision`, and one result came from graph through Gate and completed there. The consuming converge answered `region=West`, and the Station read back `postal_code 94105, region West`. CEG evaluated that resync and sent nothing. The plasticos Facility sync sent no result and left no target. |
| P22 | PASS | Unchanged by this lane, and still passing alongside it. |
| P23 | PASS | Ran in this run on the ceg-gl rig, which the REMEDIATE retired. Superseded by the run below. |

After the Codex review fix, P30's resync evaluation also requires this Station's own synced graph leg. A rerun of `feedback` on the same rail, run `20261203T201545Z-ed25519` (key leak check clean), gave P27 PASS and P30 PASS, with the resync's graph leg observed synced.

### After the CTO REMEDIATE (P23 replay witness)

Run `20261203T204525Z-ed25519`: a fresh boot from the same images (Gate `9e4d943`, CEG `84bd422d45d0`, EIE `f9463f73`), ed25519 on all three, cases `inference_dup,feedback`, key leak check clean.

| Case | Verdict | Evidence (excerpt) |
|---|---|---|
| P23 | PASS | All eleven requirements hold. CEG's trigger sent one finding, which EIE accepted with one target. CEG's `StartedAt` moved from 20:45:54 to 20:46:22 and Gate was ready again. CEG logged the identical replay as `graph inference after sync tenant=synthneutral: {'unchanged': 1}`. No result was sent, EIE still held one target, and the obligation was unchanged. EIE's intake dedup of a replayed delivery is recorded as unwitnessed. |
| P27 | PASS | Unchanged from the runs above. |
| P30 | PASS | Unchanged from the runs above. |

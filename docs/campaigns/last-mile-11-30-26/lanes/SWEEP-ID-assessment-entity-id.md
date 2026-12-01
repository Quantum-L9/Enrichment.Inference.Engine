# Lane SWEEP-ID — read the assessed entity id where CEG puts it

- Implements: M-SWEEP-ID ([`../DECISIONS.md`](../DECISIONS.md))
- Status: dispatched 2026-12-01 ~04:52Z; in review as #445
- Merge method: squash, off `main`, not stacked
- Found by: Gate's live seam rail, test b2 (relayed by the master, 2026-12-01)

## Defect

`app/engines/enrichment_sweep.py` `parse_assessment` reads the id of each
assessed entity from the top level of the reply entry
(`entity_id = entry.get("entity_id")`, line 312 on `main` `a8a35c3`). CEG's
`health_batch_assess` reply has no top-level `entity_id`: each entry is an
`EntityHealthResponse` (CEG `engine/health/health_schemas.py`) whose only id is
`entity_health.entity_id` (`EntityHealth.entity_id`). CEG has had that shape
since the batch path was introduced (CEG `777a1fc`, 2026-10-22) and still has
it on CEG `main`. So EIE skips every entry and reports every candidate as
`readiness_absent`, and the EIE-owned enrichment trigger never selects an
entity.

EIE drifted, not CEG. The code came in with #352 (`a606791`, 2026-11-15),
together with a test double (`tests/unit/test_enrichment_sweep.py` `healthy()`)
that calls itself "CEG's real shape" but adds a top-level `entity_id` CEG never
sends. EIE's own contract doc (`docs/contracts/enrichment-sweep.md` §3.4 item 2)
already says only `entities[i].entity_health.{…}` is read.

## Scope

1. Failing test first. A reply in CEG's real shape (no top-level `entity_id`,
   the id only in `entity_health.entity_id`) must yield a readiness for every
   requested candidate. It fails on `main`.
2. `parse_assessment` takes the id from `entity_health.entity_id`. An entry
   whose `entity_health` is not a mapping, or whose `entity_health.entity_id`
   is not a string, is not matched to a candidate. That candidate ends
   `readiness_absent` if no entry names it. This deliberately changes today's
   outcome for such entries. Today they are matched by a top-level id and get
   whatever their `entity_health` yields: a readiness or `readiness_malformed`.
   Under the fix they all become `readiness_absent` (see the acceptance
   criteria).
3. A top-level `entity_id` is not CEG's contract and is not read. Do not keep it
   as a fallback; the test double is corrected instead.
4. Correct `healthy()` to CEG's shape. Every existing sweep test keeps its
   intent and passes against the corrected double.
5. Correct `docs/contracts/enrichment-sweep.md` to match the runtime:
   - §3.4 item 2 names `entity_health.entity_id` as the key that matches an
     entry to a candidate;
   - the skip-reason table (today the row "an entry whose `entity_health` is
     malformed → `readiness_malformed`") and any other malformed-shape wording
     distinguish the two cases: no `entity_health` or no string
     `entity_health.entity_id` → the candidate is `readiness_absent`; an
     `entity_health` that names a requested id but has malformed readiness
     fields → `readiness_malformed`.

## Exclusive write paths

- `app/engines/enrichment_sweep.py` (`parse_assessment` only)
- `tests/unit/test_enrichment_sweep.py`
- `tests/integration/test_sweep_interrupted_pg.py`, limited to moving `entity_id`
  into `entity_health` in its `_assess` double (the same test-double
  correction as `healthy()`), so the test still reaches the converge it
  interrupts
- `docs/contracts/enrichment-sweep.md` (§3.4 and the skip-reason table only)
- one `CHANGELOG.md` entry

## Not touched

C-13: `enrichment_sweep.py` is not in the transport lockstep set, and no
lockstep file changes. The request side (`assessment_payload`) is unchanged.
Nothing on CEG changes.

## Acceptance criteria and required tests

- The new real-shape test fails on `main` and passes on the branch.
- Outcomes, each tested in the real shape:
  - duplicate, unknown and missing ids keep their current outcomes;
  - an entry whose `entity_health` carries a requested `entity_id` but whose
    other readiness fields are malformed stays `readiness_malformed`;
  - an entry whose `entity_health` is absent, not a mapping, or carries no
    string `entity_id` cannot be matched to a candidate, so that candidate ends
    `readiness_absent` unless another entry names it. This is a deliberate
    change. Today, matched by a top-level id, such an entry gets whatever its
    `entity_health` yields (a readiness, as for `{}`, or `readiness_malformed`,
    as for a non-mapping or invalid readiness fields). CEG never sends a
    top-level id, and every `EntityHealth` it sends carries `entity_id`.
- When `CEG_REPO` is available, an optional contract test builds the reply with
  CEG's own `EntityHealthResponse` and feeds it to `parse_assessment`. It is
  skipped with a stated reason when CEG is absent, as the existing cross-engine
  tests are.
- `make check` green; scoped pytest (`tests/unit tests/contracts`) green apart
  from the known N-1 set; CI green.

## Dependencies

None.

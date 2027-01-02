# Lane EIE-682-REPLY-KEPT (campaign L9-DOMAIN-OPERATIONALIZATION-01)

Brief-SHA256: de1fe87959e63464554a1b9f45b5aa98c0527e771a8b65d107ce5ad66289db5a

- Repository: Quantum-L9/Enrichment.Inference.Engine. Pull request: #682, branch
  `agent/claude/EIE-CONVERGE-DEADLINE`, repaired from the audited head
  `17d76c1eef60c55480a6f56cd557f0b97a216dbd`.
- Source: the AUDIT FAIL on #682, comment 8309099606.

## Objective

1. A reply that arrived in time and is paid for stays an answer, also when the deadline
   keeps the next pass from starting.
2. An answer store that hangs does not cost the caller a finished, saved answer.

A run that found nothing, or whose provider never answered, stays as honest as before.

## Acceptance criteria

1. The auditor's `tests/unit/test_converge_reply_kept.py` is applied unchanged through
   `audit_patch.py receive`, and its five cases pass.
2. The expectation at 19 s changes with the repair, and this page says why.
3. A test shows that the 5 s rule also holds for the calls inside a later pass.
4. The answer says that time cut the run short. Both contracts, `openapi.yaml` and the
   changelog state how, and it is additive.
5. What the audit measured as right still holds: one call of 23 s with a silent provider,
   the circuit breaker's counting, no worker thread that normally outlives the answer.
6. Both clients that ask in response v2 and read `state` are checked and named.
7. No other test is skipped, weakened or removed. `main` is merged in, never rebased.

## Decision 1: a run that found a requested value is `completed`

When the deadline stops the loop, the run is `completed` if a pass that got an answer found
a value for a requested field, from a reply or by a rule. Otherwise it stays `degraded` with
`deadline_exhausted`. A value that only the graph had supplied does not count, and neither
does a field the request did not name.

The answer says that time cut it short:

- `feature_vector.passes_cut_by_deadline` also lists the pass that could not start. Its
  number is above `pass_count`.
- `convergence_reason` is `deadline_exhausted`. `failure_reason` is null, as on every
  `completed` answer.

Rejected:

| Option | Why not |
|---|---|
| Let a further pass start with 1 s left again | It brings back a call that cannot finish and may be billed. That is the fault #682 repairs. |
| Keep `degraded`, but save it and fill v2 `fields` | Odoo does not inject a `degraded` answer, and contract v1 says that it is not saved. The value would stay lost to its caller. |
| A new `state`, or a new top-level member | The published answer has a closed list for both, so a consumer could refuse it. |
| A second `feature_vector` key for the pass that did not start | Two keys for one question: did time cut this run short? `pass_count` already tells the two cases apart. |

## Decision 2: the answer store stops when the answer must leave

`_stored_answer` now waits at most until 0.5 s before the limit, as the run itself does.
When the store is too slow, the answer is saved and returned, and only a repeat of the same
request is researched again.

Rejected: letting the store write go on after the answer, as `enrich` does with its side
effects. It would keep the answer for a repeat in more cases, but it needs more code in a
protected file, and a store that takes longer than that is failing anyway.

## The changed expectation at 19 s

`test_a_pass_that_cannot_finish_is_not_started_and_what_was_found_is_kept` expected
`degraded` and now expects `completed`, one saved result and both signs of the time stop.

- **The behaviour of the base.** At `1fca2d45` the audit measured the same case at 18.5 s
  and 19.5 s as `completed` and saved. The second pass started, was cut, and the value of
  the first one stood.
- **Contract v1, rule 2.** `degraded` is not saved, and Odoo does not inject it. The rule
  protects a consumer from a run that time stopped without a result. Here there is a result:
  the values passed the same checks as in any other run. The pull request already called the
  run `completed` when the second pass was started and cut. The caller would have lost the
  value only because a call was *not* made.
- **What the contract said before.** "A partial result is never `completed`" did not
  describe the base: a run that ends on its budget or its number of passes with fields
  missing has always been `completed`. The sentence now says what it protects.

The rest of the test is unchanged: one call, and the same `fields`.

## The two clients

Both ask in response v2 and read `state`. Read in their code, not run.

| Client | What it does with `state` | Effect of this change |
|---|---|---|
| L9-Ops-MCP, `src/l9_ops_mcp/hosted/eie_intelligence.py` (at `7734be5`) | `completed` sets `complete: true`; `degraded` sets `false`; `failed` is an error | None: it asks with `max_passes: 1` |
| Cursor-Governance, `ops/autonomy/eie_intelligence.py` (at `0db01a5`) | `completed` reads as `OK`, `degraded` as `PARTIAL` | None: `MAX_PASSES = 1` |

With one pass there is no later pass that time could keep from starting, so neither client
can receive the changed answer today. Should one of them ask for more passes, `completed`
would no longer tell it that every pass was made. It would then have to read
`passes_cut_by_deadline`. `response.v2.md`, Revision 7, says so.

## Protected file

`app/engines/handlers.py` is T4 in `AGENTS.md` and needs human review. This lane changes one
line of code there, the time limit in `_stored_answer`, and the comment above
`restrict_fields_to_schema` that described a deadline stop.

## Limits

Merge only: no version change, release, deployment or paid provider call. All tests use
fakes. 5 s stays a judgement; no run times were measured for it.

# Lane L10-c4 — echo guard and companion resync (M-XCONF-2)

- Implements: M-XCONF, M-XCONF-2, M-A2 ([`../DECISIONS.md`](../DECISIONS.md));
  CEG addendum A2 (b)
- Status: spec ordered by the master 2026-12-01 ~19:37Z ("spec the EIE lane now
  (docs only), build after #466 and before #455's final proof"). Option C ruled
  by the master ~19:40Z with five conditions (M-L10C4-C, below). #466 merged
  (`5f0ab29`); build after L5-GUARD (M16, master ~21:19Z). Red tests: auditor PR
  #469, retargeted onto this lane's branch when it opens (never merged into
  `main` red)
- C-13: touches no C-13 file (`app/engines/sync_field_set.py` and
  `app/services/pg_store.py` are not in the C-13 bundle)
- Flag: none. The echo guard is not flag-gated (it runs whenever the request
  has full-mode provenance and a contract, `app/engines/handlers.py:378-379`), so
  this lane is a correctness fix of the guard and ships unflagged (condition 4)
- Merge method: squash, off `main`, not stacked; after #466 (L10-c3) and
  L5-GUARD

## Facts

- CEG (M-XCONF-2; CEG CTO answer 2026-12-01 ~19:38Z, CEG `main` `58ea7226`):
  CEG removes a stored `X_confidence` when an enriched write changes **or
  re-sends the same** X without its companion (`engine/sync/generator.py:203-213`
  `_confidence_entries`, line items `:218+`). Witnesses in CEG
  `tests/integration/test_a2_confidence_stale.py` (CEG #629 @ `77e6cf61`, 12/12
  on real Neo4j, not merged yet): `test_declared_1`, `test_declared_2`,
  `test_declared_3`, `test_declared_5`, `test_declared_6`, `test_captured_1`,
  `test_captured_2`, `test_captured_3_5`, `test_captured_6`,
  `test_line_declared_1_2`, `test_line_captured_1_2`. Only an X kept by
  precedence, or an omitted or null X, leaves the stored confidence.
- The sync ack says nothing about a cleared confidence: `sync_ack`
  (`engine/sync/row_contract.py:1753-1795`) and `extensions_ack` (`:1798-1828`)
  carry no field, status, reason or counter for it.
- EIE's echo guard (`app/engines/sync_field_set.py` `apply_echo_guard`, L10-c)
  drops a full-mode field whose value and `X_provenance` equal the settled
  history (`pg_store.graph_sync_settled_fields`: fields whose every sent
  intent ended acknowledged). A field that carries `X_confidence` is suppressed
  only when the settled history holds the same confidence. A field that carries
  no `X_confidence` is compared on value and provenance alone.

## Sequences

**(a) Unscored repeat after a scored write.** Run 1 sends `X = v`,
`X_confidence = 0.8`; CEG acknowledges; the graph holds both. Run 2 admits
`X = v` with no consensus score (M-XCONF: no companion). The guard compares
value and provenance only, finds them settled and drops X. CEG never receives
the re-write, so its M-XCONF-2 cleanup never runs, and the graph keeps
`X_confidence = 0.8` for a run that stated none. **In scope**: this is exactly
the state M-XCONF-2 exists to remove, and the guard is the only reason it
survives.

**(b) Restored score after a cleanup.** Run 1 sends `X = v`, `0.8`
(acknowledged). Run 2 sends `X = w` with no companion; CEG stores w and clears
the companion. Run 3 sends `X = w`, `0.8`. If EIE's settled history still holds
`X_confidence = 0.8` from run 1, the guard finds value, provenance and
confidence all settled and drops X, and the graph never regains the companion.
It does: `settled_graph_fields` (`app/services/pg_store.py:1488-1522`) keys
`X_confidence` as a field of its own and keeps the latest intent that carries
it; run 2 carries only X, so run 1's `0.8` stays settled. Sequence (b) is
established. The builder writes its failing test first.

## Ruling (M-L10C4-C, master ~19:40Z): option C, no wire or A2 change

EIE derives the graph's companion state from its own acknowledged writes:
an acknowledged write of X without a companion settles the confidence as
"none", and the guard treats "settled present, current absent" (and the
reverse) as a difference.

Only intents written by this lane's code settle the confidence state. Each
new intent records its companion state for every value field it carries
("present: v" or "none"). An intent from before this lane carries no such
record, so for confidence it is "unknown" and never settles "none". An
unscored acknowledged write from before the upgrade could have left a
companion in the graph, because it was recorded as acknowledged while the
graph still held the old companion. After the upgrade, the first post-upgrade
write of each such field is therefore sent (condition 1, pre-lane history).
CEG's M-XCONF-2 rule clears any stale companion on that write, and later
matching repeats are suppressed. Conditions, each with a test:

1. **Fail toward re-send.** Where EIE cannot establish the settled companion
   state, the guard does not suppress: no history; unreadable history; history
   written before this lane (no recorded confidence state); a write whose ack
   was not received. One test per case.
2. **Settled means acknowledged by CEG**, never merely sent: a sent but
   unacknowledged companion change does not update the settled state.
3. **Second writer** (below): every sequence classified.
4. **No flag** (above).
5. **Seam tests** (acceptance).

## Second writer and CEG-side writers (condition 3)

Confirmed by the CEG CTO (2026-12-01 ~19:43Z, CEG `main` `58ea722`, two-writer,
precedence and capture flags on). Class (i): CEG's rules keep EIE's derived
state harmless (an unsuppressed EIE write would change nothing).

| # | Sequence | CEG behaviour | Class | Witness |
|---|---|---|---|---|
| S1 | EIE wrote enriched X=v, 0.8; Odoo writes observed X=u (confidence nulled); EIE resends v, 0.8 | An enriched write never replaces a stored non-null observed X; X, X_provenance and X_confidence stay as stored (`generator.py:70-85`, `:203-215`) | (i) | CEG `test_extension_capture.py::test_x4_a_declared_confidence_moves_with_its_value`; `test_a2_confidence_stale.py::test_declared_3`, `test_declared_5` |
| S2 | After S1, Odoo omits or nulls X | Omission and null are "keep": X stays u, confidence absent; the old enriched v/0.8 is not retained (`generator.py:83`) | (i) | `test_extension_capture.py::test_x3_omitted_is_no_change_and_null_never_clears`; `test_declared_6` |
| S3a | graph-inference trigger, sync_version counters, rollback, sweep/TTL | No write of X, X_provenance, X_confidence or `xenr_*` (`graph_inference_trigger.py:405-430`, `generator.py:618-625`; no rollback writer, no sweep in `engine/`) | (i) | code reading (CEG CTO) |
| S3b | D22 promotion | Only inside a sync statement: copies `xenr_X` into a null declared X with its confidence and label, removes the capture (`generator.py:241-296`) | (i): it runs on EIE's own write | `test_extension_capture.py::test_x6_*` |
| S3c | GDS write-back | Only for a domain that names X as a GDS `write_property`; the pinned PlasticOS pack (`tests/fixtures/ceg/plasticos.spec.yaml`) declares none | (i) for PlasticOS | EIE CTO, grep of the pinned pack |
| S3d | CEG `handle_enrich` local writer | Dormant (`enrich_local_writer_enabled=False`, `settings.py:1208-1215`); since CEG #634 (CEG `main` `efa6b16c`) it refuses the generated two-writer names (`<X>_confidence`, `xenr_*`) | (i) | CEG #634 |
| S4a | EIE omits its own line / sends `[]` | Writer-scoped delete of the line edge only (`generator.py:764-781`) | (i): EIE's own write | `test_two_writer_lines.py::test_w6_*`, `::test_an_omitted_list_touches_no_line` |
| S4b | Odoo never deletes EIE lines | — | (i) | `test_w1`, `test_w2`, `test_w6` (observed) |
| S4c | Odoo sends the same line_id and child as an EIE line | Edge merged; Odoo's non-null values overwrite, ownership passes to observed, each X_confidence Odoo sends a value for is nulled, kept where Odoo's X is null; an EIE resend then fills nulls only | (i) | CEG #635 (merged, CEG `main` `efa6b16c`), `tests/integration/test_line_takeover_witness.py`, case (a) |
| S4d | Odoo sends the same line_id with a different child | A second edge; the EIE edge is retained (`retained_foreign`, `:778-779`) | (i) | CEG #635, `test_line_takeover_witness.py::test_c_the_same_line_id_on_another_child_is_a_second_edge` (`lines.retained_foreign == 1`, `removed_stale == 0`); case (b): an Odoo null or omitted value keeps EIE's value and confidence |

No class (iii) residual divergence. Every row is witnessed or read from code
with no writer path; line identity on CEG is (`line_id`, target).

## Scope

1. Settled history: an acknowledged intent for X that carried no
   `X_confidence` records the settled confidence as absent, superseding an
   earlier settled value.
2. Echo guard: suppress X only when value, provenance and confidence state
   (present with an equal value, or absent on both sides) all match the
   settled history. "Settled present, current absent" and "settled absent,
   current present" both resend.
3. Nothing else about the guard changes: legacy fields are never suppressed,
   and `line_provenance` stays row metadata.

## Exclusive write paths

- `app/engines/sync_field_set.py` (`apply_echo_guard`)
- `app/services/pg_store.py` (`settled_graph_fields` /
  `graph_sync_settled_fields`, the settled confidence state only)
- `tests/unit/test_echo_guard_companion_resync.py`
- `tests/integration/test_two_writer_companion_resync_seam.py` (seam test, below)
- `docs/contracts/data/graph_sync_intents.md`, the *Confidence companions*
  subsection: one paragraph on the guard
- `tests/contracts/tier2/test_confidence_companion_contract.py`, adding the
  guard cases
- one `CHANGELOG.md` entry

## Acceptance criteria and required tests

- Failing tests first, one per sequence, as unit tests on `apply_echo_guard`
  plus the settled history: (a) on `main` X is dropped in run 2, on the branch
  it is sent without a companion; (b) on `main` X is dropped in run 3 if the
  settled confidence survived run 2, on the branch it is sent with `0.8`.
- A seam-level test for each sequence, using Constellation.Gate's seam harness
  (`constellation-gate/tests/e2e/seam/harness.py`, imported read-only from the
  sibling checkout, as `tests/integration/test_observed_relationship_producer.py`
  does) in its two-writer configuration, against real Gate, CEG and Neo4j. It
  asserts the graph's stored `X_confidence` after each run. If the harness has
  no two-writer configuration, that is a CTO-QUESTION (Gate's repository is
  read-only for this lane). The seam test is skipped without the environment,
  and fails under `EIE_REQUIRE_INTEGRATION=1`, like the existing seam test. It
  stays NOT_RUN until an environment with Neo4j runs it.
- Condition 1: one test per unknown-state case (no history, unreadable
  history, pre-lane history, unacknowledged write): the guard sends.
- Condition 2: a sent but unacknowledged companion change leaves the settled
  state unchanged.
- A repeat of a scored value with an equal score is still suppressed (no
  regression in L10-c's guard).
- Seam tests are NOT_RUN in this container (no Neo4j). The master has the Gate
  CTO run them in the full re-run; the PR names their test ids.
- `make check` green; CI green; independent audit PASS at the exact head.

## Dependencies

#466 (L10-c3) merged (`5f0ab29`). L5-GUARD merged first (M16). CEG #629
(merged, `8e90ef0d`) and #635 (merged, `efa6b16c`) carry the witnesses.

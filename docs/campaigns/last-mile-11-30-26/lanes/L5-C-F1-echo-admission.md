# Lane L5-C-F1 — an echoed request line list is never sent as `enriched`

- Implements: finding L5-C-F1 ([`../LANES.md`](../LANES.md)), within D1,
  M-F11, M-A1.1 and the L5 objective in [`../CONTRACT.md`](../CONTRACT.md)
  ("EIE never re-emits an Odoo-observed value as its own")
- Status: spec published 2026-12-01 by the EIE CTO
  (`session_013kCcgMPzvCf8kfAwN9P4Ah`). Dispatch is held until #454 (L10-b)
  and #459 (L10-c2) merge, because both edit `app/engines/handlers.py`
  (sequencing, never concurrent edits of one file)
- C-13: touches no C-13 file
- Merge method: squash, off `main`, not stacked; merges after #455 (L5-C),
  whose witness test it tightens

## Defect

L5-C's acceptance criteria say "an Odoo profile list arriving only in the
request entity is never sent". That holds when the request does not target
`processed_polymers`. When a converge request does target it, the provider can
return the request entity's own list (an echo of what Odoo published), that
evidence is admitted, and `converge_graph_fields` sends it on the graph leg as
EIE lines labelled `enriched`. Odoo's list is Odoo's `observed` contribution
(master ledger §3); sending it back as EIE's own claim breaks the two-writer
contract's meaning even though CEG accepts the row.

The #455 audit (PASS @ `b69a81f`) recorded the related observation: the
rewritten witness
`tests/contracts/test_converge_sync_provenance_contract.py::test_plasticos_two_writer_witness_labels_every_line_enriched`
only checks that each line sent is one of the shaped lines, so it accepts the
echo. This lane tightens it.

## Scope

1. Admission for the graph leg: a line of a two-writer line field
   (`processed_polymers` on PlasticOS 0.6.3) whose value equals a line the
   request entity itself carried is not sent as an EIE line. The line identity
   is the CEG `edgeidentity` (`line_id`, decision Q1). Only lines EIE derived
   from evidence other than the request echo are sent, labelled `enriched`.
   When every line is an echo, the field is omitted (Q-L5-1: omit, never `[]`).
   The builder locates the narrowest point (admission in
   `app/engines/handlers.py` `converge_graph_fields`, or the shaper boundary it
   calls) and records the choice in the PR.
2. The converge response (the CRM answer) is unchanged. Only the graph leg
   changes.
3. A domain that declares no two-writer line field, and the synthneutral
   tenant, are unchanged. `converge_graph_sync_enabled` off: unchanged.
4. Tighten the witness test so a request that carries the entity list and
   targets `processed_polymers` asserts that no echoed line is sent. Keep every
   existing assertion.

## Exclusive write paths

- `app/engines/handlers.py` (`converge_graph_fields` and a private helper it
  calls, nothing else)
- `tests/contracts/test_converge_sync_provenance_contract.py` (the PlasticOS
  witness test only)
- `tests/unit/test_l5c_f1_echo_admission.py` (new)
- one subsection sentence in `docs/contracts/data/graph_sync_intents.md`
  (*Field set and provenance*): the contract companion the Contract-Bound
  Change Gate requires for `app/engines/` changes
- one `CHANGELOG.md` entry

`polymer_capability.py` is frozen (M-CTX-4): no change there. If the fix
needs one, that is a CTO-QUESTION.

## Acceptance criteria and required tests

- Failing test first: on `main` after #455 merges, a PlasticOS converge
  request targeting `processed_polymers` whose provider echoes the request
  entity's list sends those lines; on the branch it does not.
- Mixed case: an echoed line plus one new line → only the new line is sent,
  labelled `enriched`.
- All lines echoed → the field is absent from the graph fields.
- No row carries `*_provenance: "observed"` (A1.1).
- Synthneutral and legacy-mode tests unchanged and passing.
- The tightened witness test fails on `main` after #455 and passes on the
  branch.
- `make check` green; CI green; independent audit PASS at the exact head.

## Dependencies

#455 (L5-C) merged. #454 and #459 merged (shared file `handlers.py`).

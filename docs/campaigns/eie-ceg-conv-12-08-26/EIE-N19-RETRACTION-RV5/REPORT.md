# EIE-N19-RETRACTION-RV5 — Lane Report

Campaign: `eie-ceg-conv-12-08-26`
Lane: `EIE-N19-RETRACTION-RV5`
Workstream: `eie_n19_retraction_rv5` (WS-01)
Task: `TASK-002` (Lane report)
Repository: `Quantum-L9/Enrichment.Inference.Engine`

## Lane spec (verbatim from this campaign)

### Objective

> Write docs/campaigns/eie-ceg-conv-12-08-26/EIE-N19-RETRACTION-RV5/REPORT.md: the lane spec (objective, write paths, acceptance) verbatim from this campaign, the change made, the tests and their result before and after the change, and a section titled "Hosted receipt" stating that CI on the PR head is UNKNOWN until it runs.

### Write paths

- `docs/campaigns/eie-ceg-conv-12-08-26/EIE-N19-RETRACTION-RV5/REPORT.md`

### Acceptance

- `AC-TASK-002`: "Report carries the spec and the Hosted receipt section."
- Validation command: `grep -q "Hosted receipt" docs/campaigns/eie-ceg-conv-12-08-26/EIE-N19-RETRACTION-RV5/REPORT.md` — expected `PASS`.

## Change made

The lane repairs the RV-5 verdict of the N19 retraction rail. The committed change
is `2689830e` (`pec: rail output`), which touches one file:

`tests/unit/test_retraction_rail_requirements.py` (+12 / −1)

1. Added the negative test `test_rv5_fails_when_the_withdrawal_version_does_not_strictly_advance`.
   It proves that a withdrawal whose `sync_version` strictly advances past the asserted
   version passes `rv5_withdrawn`, while an equal `sync_version` (`"3"`) and a lower
   `sync_version` (`"2"`) each fail RV-5.
2. Corrected the `_audit_rail` helper's `kept` dict comprehension from
   `if k not in (FIELD, f"{FIELD}_provenance")` to `if k != FIELD`, so the provenance
   field is retained in the `kept` node used by the RV-5 audit.

No file under `app/` changed, and `tests/e2e/gate_loop/rail.py` was not modified by
this repair commit.

## Tests and their result before and after the change

### Before the change

Base/head at the EIE #566 failing state: `e42c50b69cdb1ffca8a3b102521849a576f9aee5`
(branch `agent/eie/n19-retraction-rail`). Per the campaign problem statement, two
tests failed:

- `tests/unit/test_retraction_rail_requirements.py::test_audit_the_fake_rail_passes_every_verdict_on_consistent_evidence` — FAIL
- `tests/unit/test_retraction_rail_requirements.py::test_audit_rv5_passes_when_only_the_version_advanced` — FAIL

Failure mode recorded by the campaign: RV-5 rejected a faithful withdrawal whose
`sync_version` strictly advances.

### After the change

Head after the repair: `2689830e2c3a997ef630d85dd9bfc425f15bc0f3`. Results as recorded
by the TASK-001 attempt receipt:

| Command | Result |
| --- | --- |
| `env TESTING=true python -m pytest -q -p no:cacheprovider tests/unit/test_retraction_rail_requirements.py` | PASS — 21 passed, 1 warning |
| `env TESTING=true python -m pytest -q -p no:cacheprovider tests/unit` | PASS — 3325 passed, 1 skipped, 14 warnings |
| `ruff check tests/e2e/gate_loop/rail.py` | PASS — All checks passed |
| `ruff check tests/unit/test_retraction_rail_requirements.py` | PASS — All checks passed |

## Hosted receipt

CI on the PR head is UNKNOWN until it runs.

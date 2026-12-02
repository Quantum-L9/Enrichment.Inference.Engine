# Lane SINGLE-PIN-SCOPE — the single-pin scan reads only EIE's own files

- Decision: SINGLE-PIN-SCOPE (master ruling 2026-12-02 12:27Z, option 1)
- Merge method: squash, off `main` `22fe0b81`, not stacked
- Classification: test-scope defect. No revert of #492.

## Defect

The deep CI run 46880106905 (job 143456754397, "Integration Tests (Redis +
Neo4j Enterprise + Gate/CEG peers)", step 11 "Run the full catalog once")
failed in
`tests/contracts/test_native_yaml_integrity.py::test_ceg_revision_is_the_single_pin`
at `:324`. The assertion said the CEG pin is contained in a file whose first
line is `# Evidence`.

## Cause

The test scans every `.py`, `.yml`, `.yaml`, `.json` and `.md` file under
`ROOT` (the EIE checkout). In the deep job, the integration job clones its peers
inside `ROOT`: Gate at `.ci-subjects/gate-peer` and CEG at
`.ci-subjects/ceg-peer` (`.github/workflows/ci.yml`). Since #492, the Gate peer
is at `9e4d9431`, whose `docs/campaigns/last-mile-11-30-26/EVIDENCE.md` cites the
CEG pin as evidence. Three evidence bundle files beside it do too:
`docker-e2e-20261201T085012Z/{container_state,image_revisions,source_revisions}.json`.
Those are Gate's files, not a second EIE copy of the pin. The scan's
`skip_dirs` (`.git`, `.venv`, `__pycache__`) did not exclude the peer checkouts.

Not a #492 defect: #492 made the peer checkout carry such a file, but the
scan's scope was already wrong for any peer that cites the pin. Not a product
defect: no EIE file holds a second copy of the pin.

## Change

- `skip_dirs` gains `.ci-subjects`. The assertion, the allowlist and the
  workflow check are unchanged.
- New test `test_the_single_pin_scan_skips_only_peer_checkouts` builds a tmp
  tree with a `ROOT` monkeypatch, so no tracked file carries the sha. It checks
  that the scan passes with the pin cited under `.ci-subjects/gate-peer`, and
  still fails once the same text sits in an EIE-owned
  `docs/campaigns/EVIDENCE.md`. With `.ci-subjects` removed from `skip_dirs`,
  this new test fails (checked locally).

## Proof

- Both `-k single_pin` tests pass. `ruff check` and `ruff format --check` are
  clean on the test file.
- The deep run on `main` after merge is the CTO's dispatch.

## Exclusive paths

- `tests/contracts/test_native_yaml_integrity.py`
- this file

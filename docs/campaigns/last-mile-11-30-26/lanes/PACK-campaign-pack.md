# Lane PACK — this campaign pack

- Implements: M-PACK ([`../DECISIONS.md`](../DECISIONS.md))
- Author: the EIE CTO
- Merge method: squash. Docs only, never stacked; follow-up PRs keep it current.

## Exclusive write paths

- `docs/campaigns/last-mile-11-30-26/**`

## Acceptance criteria

- Contains START_HERE, the contract, every decision by id with source, one
  spec per lane, the lane matrix, every transcript-only design, open
  questions and evidence pointers.
- Links the master ledger; does not fork it.
- No code.
- CEG commit shas appear abbreviated to 12 characters or fewer, never in full
  (M-CEG-SHA): `tests/contracts/test_native_yaml_integrity.py`
  `test_ceg_revision_is_the_single_pin` refuses the pinned CEG sha in any file
  other than the three pin files, so a full GATE sha here breaks the branch
  that pins it. EIE shas are unaffected.

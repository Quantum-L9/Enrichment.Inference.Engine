# EIE-BROAD-EXCEPT-NARROW report

Lane `EIE-BROAD-EXCEPT-NARROW`, campaign `eie-ceg-conv-12-08-26`, task `TASK-002`
(branch `pec/w0/task-002`, base `755a4a76db8cf5e547cf9392603ebe0c94f03393`,
kernel profile `BUILD`, plan `plan-rev-0`).

## Lane spec (verbatim)

Objective (verbatim from the campaign contract):

> Write docs/campaigns/eie-ceg-conv-12-08-26/EIE-BROAD-EXCEPT-NARROW/REPORT.md: the lane spec (objective, write paths, acceptance) verbatim from this campaign, the change made, the tests and their result before and after the change, and a section titled "Hosted receipt" stating that CI on the PR head is UNKNOWN until it runs.

Write paths (verbatim):

> `["docs/campaigns/eie-ceg-conv-12-08-26/EIE-BROAD-EXCEPT-NARROW/REPORT.md"]`

Acceptance (verbatim):

> Acceptance obligation: `AC-TASK-002`.
> Verification `VAL-TASK-002` — method `command`, environment `repo_local`,
> expected result `PASS`:
>
> `grep -q "Hosted receipt" docs/campaigns/eie-ceg-conv-12-08-26/EIE-BROAD-EXCEPT-NARROW/REPORT.md`

## Change made

This lane is docs-only. The single change is the creation of this file,
`docs/campaigns/eie-ceg-conv-12-08-26/EIE-BROAD-EXCEPT-NARROW/REPORT.md`.
No `app/`, `tests/`, contract, or configuration file was modified. `git status
--porcelain` after the change reports exactly this one path and nothing else.

## Tests: result before and after the change

The lane's only validation check is `VAL-TASK-002`:

```
grep -q "Hosted receipt" docs/campaigns/eie-ceg-conv-12-08-26/EIE-BROAD-EXCEPT-NARROW/REPORT.md
```

- **Before the change:** the target path did not exist, so the command failed
  with exit code `2` (`grep: …: No such file or directory`).
- **After the change:** the file exists and contains the section titled
  `Hosted receipt`, so the command succeeds with exit code `0`.

## Hosted receipt

CI on the PR head is UNKNOWN until it runs.

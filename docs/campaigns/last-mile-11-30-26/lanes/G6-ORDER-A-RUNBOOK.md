# Lane G6-ORDER-A-RUNBOOK — the order-A deploy runbook (spec only)

- Implements: GAP-RANK (G6), M-ORDER-A, L5-C-F1-PREREQ, DEPLOY-BLOCKERS
  ([`../DECISIONS.md`](../DECISIONS.md))
- Status: GO as a docs lane on an idle slot; this file is the spec only
- Merge method: squash, off `main`, not stacked

## Objective

One runbook that describes deploy order A for EIE. It describes and never
authorizes: every production deploy, promotion and live flag flip stays with
the owner (OP-DELEGATE).

## Order A (M-ORDER-A)

1. EIE: #455 together with #473 (#455 never merges or deploys before #473).
2. CEG: flags plus writer map.
3. Odoo sync: shadow, then live.

## The runbook must

- Agree with CEG's `docs/campaigns/last-mile-11-30-26/deploy-checklist-two-writer.md`;
  any difference is named and resolved with the CEG CTO through the master.
- Name #473's deferral bounds and the observables that show a tenant held,
  probed and released.
- Put L5-C-F1 as a gate before order-A step 3 (L5-C-F1-PREREQ).
- Carry the owner deploy-readiness checklist (DEPLOY-BLOCKERS: B1-B6 and B12
  owner-held; B9 decided by DEPLOY-PROFILE; B7, B8 and B11 noted; B8 waits
  for the l9-deploy order).

## Exclusive paths

- `docs/campaigns/last-mile-11-30-26/designs/order-a-runbook.md` (new)
- this spec (status lines)

## Acceptance

- Every step cites its source decision or contract.
- No step authorizes a deploy, promotion or live flag flip.
- Docs only; CI green.

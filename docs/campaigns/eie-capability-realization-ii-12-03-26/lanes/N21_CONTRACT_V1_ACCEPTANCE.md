# N21: EIE decision on relationship-evidence withdrawal contract v1

**Decision: ACCEPT-WITH-CHANGES.** Recorded 2026-12-05 by the EIE CTO. This is the EIE side's
explicit decision on the joint CEG/EIE contract. It is not inferred from implementation.

**Authority.** An operator chat instruction to the EIE CTO on 2026-12-05 gave the EIE CTO
ownership of the Enrichment.Inference.Engine lane, including EIE's half of this contract. The
instruction is unrecorded in either repository; this record is its first written form. No D17
ruling is recorded in EIE or CEG. A CEG reconciliation, `DECISION-RECONCILIATION-D15-D19.md`, lists
EIE D17 as unresolved. This record relies on the ownership instruction alone.

## Exact revisions decided on

| Side | What | Revision |
|---|---|---|
| CEG | `docs/campaigns/ceg-m2-adaptive-graph-intelligence-12-03-26/lanes/M2-L9/CONTRACT-V1-RECONCILIATION.md` | PR #666 head `bb053e1c0b3243c68cbdcfc11c865922a6161b5b`; last file commit `cb6678e2`; file sha256 `2946959ff933fb2a2d87729e11fd7581c4d5c673e84f8db6f7d46588cd160248` (re-computed by the EIE CTO at that head) |
| EIE | #548, branch `agent/eie/n21-relationship-withdrawal` | head `5b9e1fd2` (unchanged as of 2026-12-05 02:35Z) |

## Position on each item (reconciliation §6)

| Item | Decision | EIE obligation |
|---|---|---|
| D-1: CEG refuses `evidence_version` above `2**63 - 1` | ACCEPT | None. EIE already refuses above the same bound and never truncates. |
| D-2: `withdrawal_not_owner` on a versioned assert | ACCEPT, EIE changes | Add `withdrawal_not_owner` to `ASSERT_OUTCOMES` as a refusal. The refusal reason must be recorded, not lost to the counts fallback. |
| D-3: unversioned re-assert of versioned evidence | ACCEPT, EIE changes | Send `evidence_version` on every assert of evidence the ledger holds a version for. Never send an unversioned assert for that evidence. |
| D-4: evidence identity scope | ACCEPT the recommended option, EIE changes | Key the ledger on `(tenant_id, relationship_type, evidence_ref)`. The uniqueness-statement option is rejected because nothing enforces it. |
| D-5: `detail` texts | ACCEPT | None. Only outcome codes are normative, and `detail` is informative. EIE already reads only outcome codes. |
| §4.2 activation order | ACKNOWLEDGED | CEG's `RELATIONSHIP_WITHDRAWAL_ENABLED` must be on before EIE's `L9_RELATIONSHIP_WITHDRAWAL_ENABLED`, in every environment. |

## What this does not do

- It does not admit #548 for merge. #548 must implement D-2, D-3 and D-4 and pass audit and CI
  first.
- #548 must also stop citing "operator decision D19 A" (reconciliation §7), and its PR title must
  drop "(D19 A)". No D19 ruling exists. This record is the authority #548 cites instead.
- It does not change either flag's default. Both stay off.

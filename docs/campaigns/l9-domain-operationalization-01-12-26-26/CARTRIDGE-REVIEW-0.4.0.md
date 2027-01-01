# Review packet: EIE cartridge `l9-ops` 0.4.0

**Not approved yet.** An agent prepared this packet. It is not a review.
Supersedes `CARTRIDGE-REVIEW-0.3.0.md` for the next approval decision; the
0.3.0 packet and bytes remain in Git history.

The question is whether to approve these exact bytes as the L9 domain that EIE serves, in staging and
then in production.

| | |
|---|---|
| Cartridge | `l9-ops` 0.4.0 |
| **sha256 to approve** | **`3988f3148c9644bdffc30fb5c22bd2a4eb95811c61d7a68a4dd3c63d3e9cc2bc`** |
| File | `tests/fixtures/cartridges/l9-ops/spec.yaml`, unchanged when published |
| CEG pack it was checked against | `0.12.0-proposed`, sha256 `ee6a887c9be63c4edd2fb9963a327d4b6f1af2fd436b6d8ccd29ee90700d67b1` (reconciled 2027-01-01 at CEG `b51932e1`, PR #979; compatibility verdict still `pass`, exactly `revision` + `packet_id` sync; 0.12.0 adds only the pack `feedbackloop` block + `ProviderOutcome` label, which EIE sends none of) |
| Replaces | nothing. No deployed EIE serves `l9-ops` |

Reproduce the digest: `sha256sum tests/fixtures/cartridges/l9-ops/spec.yaml`

## What it holds

One kind of record, a repository, with the facts an accepted Topology Packet states about it: its
revision, the packet, how many capabilities it provides and of which kinds, and how many repositories it
depends on or that depend on it.

Since 0.3.0 it also derives, from those same observed premises only:

- `has_observed_dependencies` — the dependency-side sibling of the existing
  dependents boolean.
- Per-kind capability-surface flags (`command`, `http-route`,
  `library-export`) and a multi-kind surface flag, classifying the observed
  kinds list.
- `is_dependency_integration_point` — a chained posture: both dependency
  booleans hold. Its lineage names the chain.

No rule can derive `false`. A fact no packet states stays unknown, never zero.
Derived confidence is bounded by premise confidence, and every derived value
names its rule, rule version and premise `source_ref`.

It holds nothing of the Strategic Plan, no person, no secret and no named repository.

## What it adds, and what it does not

- It adds qualified per-repository answers a consumer can act on without
  re-deriving from counts: which capability surface a repository provides,
  whether it is a dependency integration point, and — in the producer
  receipt — which missing topology fact would unlock the most further
  derivation next.
- CEG gains no fact from it. The two values EIE could write are the ones CEG's
  own feed writes, so the graph write stays off. All new fields are
  `evidenceonly` and never sync.
- It finds nothing in CI, telemetry, state or deployment evidence: no such
  producer lowers evidence into this cartridge yet (see
  `EIE-INTELLIGENCE-CENSUS.md`).

## What to check

1. **Order of release.** Without observation premises, EIE would send these questions to an outside
   research provider, which cannot know the answers and would be paid for guessing. So the release that
   serves this cartridge must also set `L9_OBSERVATION_PREMISES_ENABLED=true` and
   `L9_OBSERVATION_PREMISES_TENANTS=l9-ops`.
2. **PlasticOS.** The first of those settings alone would end PlasticOS research, because Odoo's
   requests carry observations. The second (#665) limits it to `l9-ops`. This cartridge must not ship in
   a release without #665.
3. **No consumer yet.** Nothing asks EIE for `l9-ops` today. Publication waits
   for a named consumer; approving releases nothing.

## Checked by machine

- EIE's own validator, reader and cartridge check pass.
- The sync declaration is compatible with the CEG pack named above.
- The existing publisher accepts these bytes in a throwaway copy of the store, and every PlasticOS file
  there stays byte for byte.
- The 14 synthetic requests give 0 provider calls with premises on, with the
  new derivations carrying rule lineage. That is not a live result.

## How to approve

Post this on the pull request that carries this file, from your own GitHub account. The comment's link
becomes the approval reference in the receipt.

```text
I have personally reviewed the EIE cartridge l9-ops 0.4.0, sha256
3988f3148c9644bdffc30fb5c22bd2a4eb95811c61d7a68a4dd3c63d3e9cc2bc.
I approve these exact bytes for staging, then production.
Reviewer: <full name>
```

Approving releases nothing.

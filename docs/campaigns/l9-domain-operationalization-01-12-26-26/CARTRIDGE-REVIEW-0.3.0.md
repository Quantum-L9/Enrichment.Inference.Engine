# Review packet: EIE cartridge `l9-ops` 0.3.0

**Not approved yet.** An agent prepared this packet. It is not a review.

The question is whether to approve these exact bytes as the L9 domain that EIE serves, in staging and
then in production.

| | |
|---|---|
| Cartridge | `l9-ops` 0.3.0 |
| **sha256 to approve** | **`0ee60291c838e12fbc5492c8921a41e419aefe4aef7ab8bfc798b70591c15c2e`** |
| File | `tests/fixtures/cartridges/l9-ops/spec.yaml`, unchanged when published |
| CEG pack it was checked against | `0.7.0-proposed`, sha256 `ff4e01de74bdce9a3d80f88360acc9279aa3fd5841c39192529176c6db6b031c` |
| Replaces | nothing. No deployed EIE serves `l9-ops` |

Reproduce the digest: `sha256sum tests/fixtures/cartridges/l9-ops/spec.yaml`

## What it holds

One kind of record, a repository, with the facts an accepted Topology Packet states about it: its
revision, the packet, how many capabilities it provides and of which kinds, and how many repositories it
depends on or that depend on it. Two rules restate a count as yes: "provides capabilities" and "has
observed dependents". Neither can say no. A fact no packet states stays unknown, never zero.

It holds nothing of the Strategic Plan, no person, no secret and no named repository.

## What it adds, and what it does not

- It adds one answer per repository in which every value names its source, its time and, when derived,
  the rule.
- It finds nothing new about L9. The two rules restate counts.
- CEG gains no fact from it. The two values EIE could write are the ones CEG's own feed writes, so the
  graph write stays off.

## What to check

1. **Order of release.** Without observation premises, EIE would send these questions to an outside
   research provider, which cannot know the answers and would be paid for guessing. So the release that
   serves this cartridge must also set `L9_OBSERVATION_PREMISES_ENABLED=true` and
   `L9_OBSERVATION_PREMISES_TENANTS=l9-ops`.
2. **PlasticOS.** The first of those settings alone would end PlasticOS research, because Odoo's
   requests carry observations. The second (#665) limits it to `l9-ops`. This cartridge must not ship in
   a release without #665.
3. **No consumer yet.** Nothing asks EIE for `l9-ops` today.

## Checked by machine

- EIE's own validator, reader and cartridge check pass.
- The sync declaration is compatible with the CEG pack named above.
- The existing publisher accepts these bytes in a throwaway copy of the store, and every PlasticOS file
  there stays byte for byte.
- The 14 real requests of 2026-12-26 give 0 provider calls with premises on. That is not a live result.

## How to approve

Post this on the pull request that carries this file, from your own GitHub account. The comment's link
becomes the approval reference in the receipt.

```text
I have personally reviewed the EIE cartridge l9-ops 0.3.0, sha256
0ee60291c838e12fbc5492c8921a41e419aefe4aef7ab8bfc798b70591c15c2e.
I approve these exact bytes for staging, then production.
Reviewer: <full name>
```

Approving releases nothing.

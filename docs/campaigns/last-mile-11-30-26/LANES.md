# Lane matrix

Updated 2026-12-01 ~01:00Z. Proof details: [`EVIDENCE.md`](EVIDENCE.md).
Decisions: [`DECISIONS.md`](DECISIONS.md).

| Lane | Spec | PR | Full head | Proof | Auditor verdict | Status |
|---|---|---|---|---|---|---|
| F17 | [`lanes/F17-waterfall-census.md`](lanes/F17-waterfall-census.md) | none | n/a | census verified by the CTO | none yet | done |
| L5-A | [`lanes/L5-A-syncobserved-optout.md`](lanes/L5-A-syncobserved-optout.md) | #433 | `8815951ccb23410a9589a9542dc0a66112e2b70b` | combined 2026-11-30; CI green | none yet | closed, superseded by #434 (`fcfdfd3`) |
| L5-A2 | [`lanes/L5-A2-line-provenance.md`](lanes/L5-A2-line-provenance.md) | #434 | `a4e9fe352e5b8d536a088b3266dfaff4f6bcd5f5` | combined 2026-12-01 on this head (contains `main` `2be0d2c` and #433); CI green | none yet | merged `fcfdfd3` (squash, contains #433) |
| L5-A3 | [`lanes/L5-A3-syncobserved-schema.md`](lanes/L5-A3-syncobserved-schema.md) | #436 | `9797da85f20f5936f871c562e1b8496083598f38` | combined 2026-11-30; CI green | none yet | merged `2be0d2c` |
| L5-B | [`lanes/L5-B-line-identity.md`](lanes/L5-B-line-identity.md) | #432 | `0d8d7170f08ef9c23b444c06e962370da4c0264c` | combined 2026-11-30; CI green | none yet | merged `040dcee` |
| L5-D | [`lanes/L5-D-sync-ack.md`](lanes/L5-D-sync-ack.md) | #435 | `3f81dc8c304dc5c7502143f9c64179d935e407ed` | combined 2026-11-30; CI green | none yet | merged `83f5dc3` |
| L5-C | [`lanes/L5-C-plasticos-0-6-3.md`](lanes/L5-C-plasticos-0-6-3.md) | not yet | local | pending; must resolve N-1 | none yet | in progress against CEG main `a39b1b65ffd9ff4a59408880a8cba24ebb957eb8` (GATE received 2026-12-01) |
| PACK | [`lanes/PACK-campaign-pack.md`](lanes/PACK-campaign-pack.md) | #437 | `5be714f96632ed9597ddc69ce043d284c3a68182` | docs only; CI green | none yet | merged `b30c6ce` (later updates are new docs PRs) |
| L10-d | [`lanes/L10-d-graphonly-marker.md`](lanes/L10-d-graphonly-marker.md) | #438 | `939210c70f1c52abed8a52ffc955c7b31b9e7300` (moving) | pending | none yet | in review |
| DOC-gate-key | [`lanes/DOC-gate-key-comment.md`](lanes/DOC-gate-key-comment.md) | not yet | n/a | n/a | none yet | dispatchable (approved 2026-12-01) |
| L10-e | [`lanes/L10-e-graph-only-toggle.md`](lanes/L10-e-graph-only-toggle.md) | not yet | n/a | n/a | none yet | dispatchable |
| L5-D2 | [`lanes/L5-D2-sync-ack-v1-1.md`](lanes/L5-D2-sync-ack-v1-1.md) | in progress | n/a | n/a | none yet | dispatched and approved 2026-12-01 |
| L10-c | [`lanes/L10-c-confidence.md`](lanes/L10-c-confidence.md) | not yet | n/a | n/a | none yet | held (L5-D2) |
| L10-b | [`lanes/L10-b-extension-capture.md`](lanes/L10-b-extension-capture.md) | not yet | n/a | n/a | none yet | held (L5-D2, L10-a, L10-e) |
| L10-a | [`lanes/L10-a-graph-only-field-set.md`](lanes/L10-a-graph-only-field-set.md) | not yet | n/a | n/a | none yet | held (L10-d, L10-e) |
| L10-f, g, h, NAMING | [`lanes/L10-held.md`](lanes/L10-held.md) | not yet | n/a | n/a | none yet | held |

Not lanes yet (designs, held): [`designs/l10-beyond-crm-fields.md`](designs/l10-beyond-crm-fields.md),
[`designs/l10-interop-defaults-and-toggle.md`](designs/l10-interop-defaults-and-toggle.md),
[`designs/infra-signing.md`](designs/infra-signing.md),
[`designs/f17-arch004.md`](designs/f17-arch004.md).

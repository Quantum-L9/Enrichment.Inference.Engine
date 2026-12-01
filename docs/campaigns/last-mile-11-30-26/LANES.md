# Lane matrix

Updated 2026-12-01 ~06:55Z. Proof details: [`EVIDENCE.md`](EVIDENCE.md).
Decisions: [`DECISIONS.md`](DECISIONS.md).

| Lane | Spec | PR | Full head | Proof | Auditor verdict | Status |
|---|---|---|---|---|---|---|
| F17 | [`lanes/F17-waterfall-census.md`](lanes/F17-waterfall-census.md) | none | n/a | census verified by the CTO | none yet | done |
| L5-A | [`lanes/L5-A-syncobserved-optout.md`](lanes/L5-A-syncobserved-optout.md) | #433 | `8815951ccb23410a9589a9542dc0a66112e2b70b` | combined 2026-11-30; CI green | none yet | closed, superseded by #434 (`fcfdfd3`) |
| L5-A2 | [`lanes/L5-A2-line-provenance.md`](lanes/L5-A2-line-provenance.md) | #434 | `a4e9fe352e5b8d536a088b3266dfaff4f6bcd5f5` | combined 2026-12-01 on this head (contains `main` `2be0d2c` and #433); CI green | none yet | merged `fcfdfd3` (squash, contains #433) |
| L5-A3 | [`lanes/L5-A3-syncobserved-schema.md`](lanes/L5-A3-syncobserved-schema.md) | #436 | `9797da85f20f5936f871c562e1b8496083598f38` | combined 2026-11-30; CI green | none yet | merged `2be0d2c` |
| L5-B | [`lanes/L5-B-line-identity.md`](lanes/L5-B-line-identity.md) | #432 | `0d8d7170f08ef9c23b444c06e962370da4c0264c` | combined 2026-11-30; CI green | none yet | merged `040dcee` |
| L5-D | [`lanes/L5-D-sync-ack.md`](lanes/L5-D-sync-ack.md) | #435 | `3f81dc8c304dc5c7502143f9c64179d935e407ed` | combined 2026-11-30; CI green | none yet | merged `83f5dc3` |
| L5-C | [`lanes/L5-C-plasticos-0-6-3.md`](lanes/L5-C-plasticos-0-6-3.md) | not yet | local `ee411f2` (unpublished) | pair check fails against GATE `a39b1b65`: CEG's PlasticOS pack lacks `Facility.line_provenance` (the only mismatch); with that property simulated locally, 3561 passed, 0 failed, N-1 resolved | none yet | blocked: CEG adds `Facility.line_provenance` as a CEG lane (master approved option (a), 2026-12-01 ~03:45Z); new GATE sha pending |
| PACK | [`lanes/PACK-campaign-pack.md`](lanes/PACK-campaign-pack.md) | #437 | `5be714f96632ed9597ddc69ce043d284c3a68182` | docs only; CI green | none yet | merged `b30c6ce` (later updates are new docs PRs) |
| L10-d | [`lanes/L10-d-graphonly-marker.md`](lanes/L10-d-graphonly-marker.md) | #438 | `939210c70f1c52abed8a52ffc955c7b31b9e7300` | combined 2026-12-01 on `main` `b30c6ce`; CI green | none yet | merged `1415571` (squash) |
| PACK-1 | [`lanes/PACK-campaign-pack.md`](lanes/PACK-campaign-pack.md) | #439 | `45ab9a5b4aefec878f6d09a66ee5ba46a4ac3c1e` | docs only; CI green | none yet | merged `aa5b766` (squash) |
| DOC-gate-key | [`lanes/DOC-gate-key-comment.md`](lanes/DOC-gate-key-comment.md) | #440 | `b81c935b2af8b66e919bb733aa7f26f14f926897` | comment only, checked against `gate_ingress.py`; CI green | none yet | merged `e79f12b` (squash) |
| L10-e | [`lanes/L10-e-graph-only-toggle.md`](lanes/L10-e-graph-only-toggle.md) | #443 | `d18ff5ddff4ce3243a3271dacecef8b0b585062e` | combined 2026-12-01 with #441 on `main` `a8a35c3`; CI green | none yet | merged `fb828b3` (squash) |
| L5-D2 | [`lanes/L5-D2-sync-ack-v1-1.md`](lanes/L5-D2-sync-ack-v1-1.md) | #441 | `45959324361245169f80a13e4159197b629f0e2f` | combined 2026-12-01 with #443 on `main` `a8a35c3`; CI green | none yet | merged `268c7e8` (squash) |
| L10-c | [`lanes/L10-c-confidence.md`](lanes/L10-c-confidence.md) | #447 | `26b9143d8823c1adfd8e8cf2a9cc0d075d9bfac8` (in review) | pending | none yet | in review; scope answers 2026-12-01 ~06:45Z (M-L10C-SCOPE): `handlers.py` wiring, contract doc subsection and Tier 2 test, unconditional companions, labeller is the sole source |
| L10-b | [`lanes/L10-b-extension-capture.md`](lanes/L10-b-extension-capture.md) | not yet | n/a | n/a | none yet | held (L10-a, L10-c; L5-D2 and L10-e merged) |
| L10-a | [`lanes/L10-a-graph-only-field-set.md`](lanes/L10-a-graph-only-field-set.md) | #448 | `09c9addadd014f106c141a02136bf38ef17f2559` (in review) | pending | none yet | in review; scope answers 2026-12-01 ~06:45Z (M-L10A-SCOPE): contract doc paragraph and Tier 2 test, v1 capture only (v2 is lane L10-a2) |
| L10-a2 | [`lanes/L10-a2-graph-only-v2.md`](lanes/L10-a2-graph-only-v2.md) | not yet | n/a | n/a | none yet | held until L10-a merges (shares `converge_graph_fields`) |
| SWEEP-ID | [`lanes/SWEEP-ID-assessment-entity-id.md`](lanes/SWEEP-ID-assessment-entity-id.md) | #445 | `8a477af40a9204e39f94269efe0313c9b2d620a0` | combined 2026-12-01 with #446 #449 #450 on `main` `fb828b3`; CI green; the PostgreSQL integration test `test_sweep_interrupted_pg.py` NOT RUN locally or in CI | none yet | merged `92ddf4c` (squash) |
| SYNC-ACK-A3 | [`lanes/SYNC-ACK-A3-member-set.md`](lanes/SYNC-ACK-A3-member-set.md) | #449 | `5dccf20e3ab59a6485a69b9db7e3b4198f0eccea` (in review) | combined 2026-12-01 with #445 #446 #450 on `main` `fb828b3`; CI green | none yet | in review: code accepted, and it matches M-A3-CLASSIFY (a); PR body correction requested (it still describes a conditional `extensions` rule the code dropped) |
| OPENAPI-EXTRA | [`lanes/OPENAPI-EXTRA-enrich-request.md`](lanes/OPENAPI-EXTRA-enrich-request.md) | #450 | `aed778b128b0245ffbc4471ba19bda24abf8e9bf` | combined 2026-12-01 with #445 #446 #449 on `main` `fb828b3`; CI green | none yet | merged `613104a` (squash) |
| PACK-3 | [`lanes/PACK-campaign-pack.md`](lanes/PACK-campaign-pack.md) | #446 | `ca1f8aee1ad9519ad81b961550ec44e242cd5704` | docs only; CI green | none yet | merged `dd84656` (squash) |
| L10-f, g, h, NAMING | [`lanes/L10-held.md`](lanes/L10-held.md) | not yet | n/a | n/a | none yet | held |

Not lanes yet (designs, held): [`designs/l10-beyond-crm-fields.md`](designs/l10-beyond-crm-fields.md),
[`designs/l10-interop-defaults-and-toggle.md`](designs/l10-interop-defaults-and-toggle.md),
[`designs/infra-signing.md`](designs/infra-signing.md),
[`designs/f17-arch004.md`](designs/f17-arch004.md).

All ready lines state `method=` (master rule, 2026-12-01 ~03:45Z); every lane in this campaign merges by squash.

## Findings not yet in a lane

| Id | Finding | Found by | Route |
|---|---|---|---|
| L5-C-F1 | A converge request that targets `processed_polymers` can still send an echoed entity list as `enriched`; admission in `app/engines/handlers.py` is outside lane C | L5-C, 2026-12-01 | a later lane, spec to be written in this pack before dispatch |

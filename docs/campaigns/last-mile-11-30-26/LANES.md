# Lane matrix

Updated 2026-12-01 ~16:45Z (EIE CTO resume). Proof details: [`EVIDENCE.md`](EVIDENCE.md).
Decisions: [`DECISIONS.md`](DECISIONS.md).

| Lane | Spec | PR | Full head | Proof | Auditor verdict | Status |
|---|---|---|---|---|---|---|
| F17 | [`lanes/F17-waterfall-census.md`](lanes/F17-waterfall-census.md) | none | n/a | census verified by the CTO | none yet | done |
| L5-A | [`lanes/L5-A-syncobserved-optout.md`](lanes/L5-A-syncobserved-optout.md) | #433 | `8815951ccb23410a9589a9542dc0a66112e2b70b` | combined 2026-11-30; CI green | none yet | closed, superseded by #434 (`fcfdfd3`) |
| L5-A2 | [`lanes/L5-A2-line-provenance.md`](lanes/L5-A2-line-provenance.md) | #434 | `a4e9fe352e5b8d536a088b3266dfaff4f6bcd5f5` | combined 2026-12-01 on this head (contains `main` `2be0d2c` and #433); CI green | none yet | merged `fcfdfd3` (squash, contains #433) |
| L5-A3 | [`lanes/L5-A3-syncobserved-schema.md`](lanes/L5-A3-syncobserved-schema.md) | #436 | `9797da85f20f5936f871c562e1b8496083598f38` | combined 2026-11-30; CI green | none yet | merged `2be0d2c` |
| L5-B | [`lanes/L5-B-line-identity.md`](lanes/L5-B-line-identity.md) | #432 | `0d8d7170f08ef9c23b444c06e962370da4c0264c` | combined 2026-11-30; CI green | none yet | merged `040dcee` |
| L5-D | [`lanes/L5-D-sync-ack.md`](lanes/L5-D-sync-ack.md) | #435 | `3f81dc8c304dc5c7502143f9c64179d935e407ed` | combined 2026-11-30; CI green | none yet | merged `83f5dc3` |
| L5-C | [`lanes/L5-C-plasticos-0-6-3.md`](lanes/L5-C-plasticos-0-6-3.md) | #455 | `704da4e696725ae95d5817e5e19056634e831bf2` | combined 2026-12-01 against CEG `296082d69f7c` at this head (contains `main` `0ea87aa`): 3816 passed, 1 skipped, 0 failed; `make check` green; CI green | audit PASS @ `b69a81f`; re-confirmed PASS @ `704da4e` (the delta is only the merge of `main` `0ea87aa`); L9-Audit-Review-check@704da4e | ready to merge; merges last of the code lanes (moves the CEG pin) |
| PACK | [`lanes/PACK-campaign-pack.md`](lanes/PACK-campaign-pack.md) | #437 | `5be714f96632ed9597ddc69ce043d284c3a68182` | docs only; CI green | none yet | merged `b30c6ce` (later updates are new docs PRs) |
| L10-d | [`lanes/L10-d-graphonly-marker.md`](lanes/L10-d-graphonly-marker.md) | #438 | `939210c70f1c52abed8a52ffc955c7b31b9e7300` | combined 2026-12-01 on `main` `b30c6ce`; CI green | none yet | merged `1415571` (squash) |
| PACK-1 | [`lanes/PACK-campaign-pack.md`](lanes/PACK-campaign-pack.md) | #439 | `45ab9a5b4aefec878f6d09a66ee5ba46a4ac3c1e` | docs only; CI green | none yet | merged `aa5b766` (squash) |
| DOC-gate-key | [`lanes/DOC-gate-key-comment.md`](lanes/DOC-gate-key-comment.md) | #440 | `b81c935b2af8b66e919bb733aa7f26f14f926897` | comment only, checked against `gate_ingress.py`; CI green | none yet | merged `e79f12b` (squash) |
| L10-e | [`lanes/L10-e-graph-only-toggle.md`](lanes/L10-e-graph-only-toggle.md) | #443 | `d18ff5ddff4ce3243a3271dacecef8b0b585062e` | combined 2026-12-01 with #441 on `main` `a8a35c3`; CI green | none yet | merged `fb828b3` (squash) |
| L5-D2 | [`lanes/L5-D2-sync-ack-v1-1.md`](lanes/L5-D2-sync-ack-v1-1.md) | #441 | `45959324361245169f80a13e4159197b629f0e2f` | combined 2026-12-01 with #443 on `main` `a8a35c3`; CI green | none yet | merged `268c7e8` (squash) |
| L10-c | [`lanes/L10-c-confidence.md`](lanes/L10-c-confidence.md) | #447 | `84c3a4f56eb0e5d6af3b760fbf39f4e45a00cb81` | combined 2026-12-01 with #448 #449 #451 on `main` `613104a`; CI green | L9-Audit-Review-check@84c3a4f | merged `f661590` (squash). PR body's C-13 paragraph is stale: it lists `handlers.py` as unchanged, but the head changes `converge_graph_fields` (M-L10C-SCOPE); this row is the record. Companions are converge v2 only; v1 is L10-c2 |
| L10-b | [`lanes/L10-b-extension-capture.md`](lanes/L10-b-extension-capture.md) | #454 | `e24a5e38e6cc804fc3b58f62fda83470f626ae7e` (in review; merges `main` `0ea87aa`, states the three limits) | combined 2026-12-01 against CEG `296082d69f7c` at `4f2d1bb`: 3879 passed, 1 skipped, 0 failed; re-proof due at `e24a5e3` | audit FAIL @ `4f2d1bb`; red test in audit PR #458, merged into the lane branch by the master; fix `ac668c7`; re-audit PASS @ `ac668c7`; re-audit due at `e24a5e3`. No dependency on CEG #614/#616/#617/#618: extension keys go only with the toggle ON and CEG reporting `ack_extensions`, which CEG `main` does not yet; end-to-end capture NOT_RUN until that stack merges | in review; may merge with reduced scope under M-L10B-SCOPE (*As built* in the spec); L10-b2 completes it |
| L10-a | [`lanes/L10-a-graph-only-field-set.md`](lanes/L10-a-graph-only-field-set.md) | #448 | `336fede984f858a726979e38909628f56656a0f4` | combined 2026-12-01 with #447 #449 #451 on `main` `613104a`; CI green | L9-Audit-Review-check@336fede | merged `c6156ac` (squash); v1 capture only, v2 is L10-a2 |
| L10-a2 | [`lanes/L10-a2-graph-only-v2.md`](lanes/L10-a2-graph-only-v2.md) | #453 | `c2bee0ce9a8e74fe5b32083a776bececaf189417` | combined 2026-12-01 against CEG `296082d69f7c`: 3879 passed, 1 skipped, 0 failed; CI green | audit FAIL @ `8de7f79`, red test via audit PR #456 (merged into the lane branch, `c2bee0c`); fix `666c497`; re-audit PASS by `session_017xwbxxZDpEKKa4p9v1442i` @ `c2bee0c`; L9-Audit-Review-check@c2bee0c | merged `0ea87aa` (squash, by the master); replay behaviour is rule 9 (M-REPLAY-RULE9) |
| L10-c2 | [`lanes/L10-c2-v1-confidence.md`](lanes/L10-c2-v1-confidence.md) | #459 | `9ddf43058dc697008cf6b48b651494cb27722ca5` (in review; one open review thread) | not yet | audit FAIL by `session_017xwbxxZDpEKKa4p9v1442i` @ `a08eca9` (v1 confidence read from the tracker's normalised value: overall confidence stands in, 1.3 clamped to 1.0, `"high"` becomes 0.0); red tests in audit PR #462 (`audit/459-a08eca9` @ `85aa996`, into the lane branch; ready line sent ~16:30Z); fix `9ddf430`; re-audit due after #462 merges | in review |
| SWEEP-ID | [`lanes/SWEEP-ID-assessment-entity-id.md`](lanes/SWEEP-ID-assessment-entity-id.md) | #445 | `8a477af40a9204e39f94269efe0313c9b2d620a0` | combined 2026-12-01 with #446 #449 #450 on `main` `fb828b3`; CI green; the PostgreSQL integration test `test_sweep_interrupted_pg.py` NOT RUN locally or in CI (no PR job provides PostgreSQL; it stays NOT_RUN until a deep `mode=apply` nightly, green again after CI-NIGHTLY, shows the test id passing in its job log, which the CTO then records in EVIDENCE.md) | none yet | merged `92ddf4c` (squash) |
| SYNC-ACK-A3 | [`lanes/SYNC-ACK-A3-member-set.md`](lanes/SYNC-ACK-A3-member-set.md) | #449 | `5dccf20e3ab59a6485a69b9db7e3b4198f0eccea` | combined 2026-12-01 with #445 #446 #450 on `main` `fb828b3`, and again with #447 #448 #451 on `main` `613104a`; CI green | L9-Audit-Review-check@5dccf20 | merged `5fe35b9` (squash). PR body's Problem paragraph predates `50d0ab4` (it describes `extensions` as permitted only with `ack_extensions`); the code permits both names unconditionally, as the spec requires; this row is the record |
| OPENAPI-EXTRA | [`lanes/OPENAPI-EXTRA-enrich-request.md`](lanes/OPENAPI-EXTRA-enrich-request.md) | #450 | `aed778b128b0245ffbc4471ba19bda24abf8e9bf` | combined 2026-12-01 with #445 #446 #449 on `main` `fb828b3`; CI green | none yet | merged `613104a` (squash) |
| PACK-3 | [`lanes/PACK-campaign-pack.md`](lanes/PACK-campaign-pack.md) | #446 | `ca1f8aee1ad9519ad81b961550ec44e242cd5704` | docs only; CI green | none yet | merged `dd84656` (squash) |
| PACK-4 | [`lanes/PACK-campaign-pack.md`](lanes/PACK-campaign-pack.md) | #451 | `8334d79950d96dcabf8e5ee9e2f06e55e5b7870d` | docs only; CI green | exempt (docs-only, M-AUDITOR-SESSION) | merged `3e50229` (squash) |
| PACK-5 | [`lanes/PACK-campaign-pack.md`](lanes/PACK-campaign-pack.md) | #452 | `5188f6d3e57b1dcbd900b9a6c5380053fecfcd41` | docs only; CI green | exempt (docs-only, M-AUDITOR-SESSION) | merged `b5a0f93` (squash) |
| L10-f, g, h, NAMING | [`lanes/L10-held.md`](lanes/L10-held.md) | not yet | n/a | n/a | none yet | held |
| CI-NIGHTLY | [`lanes/CI-NIGHTLY-sonar-test.md`](lanes/CI-NIGHTLY-sonar-test.md) | #461 | `12f32bafa37d4788b4a2e1fa620e7cd7e808b2ce` (in review; widening to `tests/ci/` in the PR selection per M-NIGHTLY-2) | not yet | queued with the auditor | in review |
| L10-c3 | [`lanes/L10-c3-v2-raw-confidence.md`](lanes/L10-c3-v2-raw-confidence.md) | not yet | n/a | n/a | none yet | approved (M-L10C3); held until L10-c2 merges |
| L10-b2 | [`lanes/L10-b2-extension-completeness.md`](lanes/L10-b2-extension-completeness.md) | not yet | n/a | n/a | none yet | approved (M-L10B-SCOPE); mandatory before L10 is reported done; held until L10-b merges |
| SCAN-72 | [`lanes/SCAN-72-app-alerts.md`](lanes/SCAN-72-app-alerts.md) | not yet | n/a | n/a | auditor writes failing tests first | approved (M-SCAN72); dispatch after this pack merges |
| L5-C-F1 | [`lanes/L5-C-F1-echo-admission.md`](lanes/L5-C-F1-echo-admission.md) | not yet | n/a | n/a | none yet | spec published; held until #454 and #459 merge (shared `handlers.py`) and after #455 |

Not lanes yet (designs, held): [`designs/l10-beyond-crm-fields.md`](designs/l10-beyond-crm-fields.md),
[`designs/l10-interop-defaults-and-toggle.md`](designs/l10-interop-defaults-and-toggle.md),
[`designs/infra-signing.md`](designs/infra-signing.md),
[`designs/f17-arch004.md`](designs/f17-arch004.md).

All ready lines state `method=` (master rule, 2026-12-01 ~03:45Z); every lane in this campaign merges by squash.

## Findings not yet in a lane

| Id | Finding | Found by | Route |
|---|---|---|---|
| L5-C-F1 | A converge request that targets `processed_polymers` can still send an echoed entity list as `enriched`; admission in `app/engines/handlers.py` is outside lane C | L5-C, 2026-12-01 | lane L5-C-F1, spec [`lanes/L5-C-F1-echo-admission.md`](lanes/L5-C-F1-echo-admission.md) |

## Pool (EIE CTO `session_013kCcgMPzvCf8kfAwN9P4Ah`)

| Slot | Session | Current lane |
|---|---|---|
| A | `session_013kCcgKu7KbnPUHr8QWkAj8` | SCAN-72 (#463) |
| B | `session_013kCcgL3tR9TEdq8tqHtjQg` | CI-NIGHTLY (#461) |
| C | `session_013kCcgMBGh5QVFUdTdZtPp1` | L10-c2 (#459) |
| Auditor | `session_013kCcgNtpJFHes6HUaTdLPx` | queue: #454 @ `e24a5e3`, #459 after #462, then #463, #461 |

Pool sized 3 + 1 under the 4 + 1 cap (M-POOL-4-1): L5-C-F1, L10-b2 and L10-c3 are sequenced behind open PRs on the same files and go to idle slots.

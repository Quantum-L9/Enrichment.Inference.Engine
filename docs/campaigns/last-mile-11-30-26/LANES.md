# Lane matrix

Updated 2026-12-02 (pack update 11, at the end of this file). Earlier: 2026-12-01 ~19:45Z. The five N-1 pair tests fail on `main` until #455 merges (M-N1-RED); that is not a regression.
Decisions: [`DECISIONS.md`](DECISIONS.md).

| Lane | Spec | PR | Full head | Proof | Auditor verdict | Status |
|---|---|---|---|---|---|---|
| F17 | [`lanes/F17-waterfall-census.md`](lanes/F17-waterfall-census.md) | none | n/a | census verified by the CTO | none yet | done |
| L5-A | [`lanes/L5-A-syncobserved-optout.md`](lanes/L5-A-syncobserved-optout.md) | #433 | `8815951ccb23410a9589a9542dc0a66112e2b70b` | combined 2026-11-30; CI green | none yet | closed, superseded by #434 (`fcfdfd3`) |
| L5-A2 | [`lanes/L5-A2-line-provenance.md`](lanes/L5-A2-line-provenance.md) | #434 | `a4e9fe352e5b8d536a088b3266dfaff4f6bcd5f5` | combined 2026-12-01 on this head (contains `main` `2be0d2c` and #433); CI green | none yet | merged `fcfdfd3` (squash, contains #433) |
| L5-A3 | [`lanes/L5-A3-syncobserved-schema.md`](lanes/L5-A3-syncobserved-schema.md) | #436 | `9797da85f20f5936f871c562e1b8496083598f38` | combined 2026-11-30; CI green | none yet | merged `2be0d2c` |
| L5-B | [`lanes/L5-B-line-identity.md`](lanes/L5-B-line-identity.md) | #432 | `0d8d7170f08ef9c23b444c06e962370da4c0264c` | combined 2026-11-30; CI green | none yet | merged `040dcee` |
| L5-D | [`lanes/L5-D-sync-ack.md`](lanes/L5-D-sync-ack.md) | #435 | `3f81dc8c304dc5c7502143f9c64179d935e407ed` | combined 2026-11-30; CI green | none yet | merged `83f5dc3` |
| L5-C | [`lanes/L5-C-plasticos-0-6-3.md`](lanes/L5-C-plasticos-0-6-3.md) | #455 | `704da4e696725ae95d5817e5e19056634e831bf2` | combined by the EIE CTO 2026-12-01 ~16:55Z at this head (contains `main` `0ea87aa`) against CEG `8c1d2a5` (docs-only delta from the gated `296082d`): `make check` pass; 3816 passed, 1 skipped (hosted-only), 0 failed; CI green | audit PASS @ `b69a81f`; restated PASS @ `704da4e` by `session_013kCcgNtpJFHes6HUaTdLPx` (merge-tree identical to `b69a81f` + `0ea87aa`; 324 passed, 1 skipped in the L5-C and L10-a2 test files); L9-Audit-Review-check@704da4e | ready; merges last of the code lanes (moves the CEG pin) |
| PACK | [`lanes/PACK-campaign-pack.md`](lanes/PACK-campaign-pack.md) | #437 | `5be714f96632ed9597ddc69ce043d284c3a68182` | docs only; CI green | none yet | merged `b30c6ce` (later updates are new docs PRs) |
| L10-d | [`lanes/L10-d-graphonly-marker.md`](lanes/L10-d-graphonly-marker.md) | #438 | `939210c70f1c52abed8a52ffc955c7b31b9e7300` | combined 2026-12-01 on `main` `b30c6ce`; CI green | none yet | merged `1415571` (squash) |
| PACK-1 | [`lanes/PACK-campaign-pack.md`](lanes/PACK-campaign-pack.md) | #439 | `45ab9a5b4aefec878f6d09a66ee5ba46a4ac3c1e` | docs only; CI green | none yet | merged `aa5b766` (squash) |
| DOC-gate-key | [`lanes/DOC-gate-key-comment.md`](lanes/DOC-gate-key-comment.md) | #440 | `b81c935b2af8b66e919bb733aa7f26f14f926897` | comment only, checked against `gate_ingress.py`; CI green | none yet | merged `e79f12b` (squash) |
| L10-e | [`lanes/L10-e-graph-only-toggle.md`](lanes/L10-e-graph-only-toggle.md) | #443 | `d18ff5ddff4ce3243a3271dacecef8b0b585062e` | combined 2026-12-01 with #441 on `main` `a8a35c3`; CI green | none yet | merged `fb828b3` (squash) |
| L5-D2 | [`lanes/L5-D2-sync-ack-v1-1.md`](lanes/L5-D2-sync-ack-v1-1.md) | #441 | `45959324361245169f80a13e4159197b629f0e2f` | combined 2026-12-01 with #443 on `main` `a8a35c3`; CI green | none yet | merged `268c7e8` (squash) |
| L10-c | [`lanes/L10-c-confidence.md`](lanes/L10-c-confidence.md) | #447 | `84c3a4f56eb0e5d6af3b760fbf39f4e45a00cb81` | combined 2026-12-01 with #448 #449 #451 on `main` `613104a`; CI green | L9-Audit-Review-check@84c3a4f | merged `f661590` (squash). PR body's C-13 paragraph is stale: it lists `handlers.py` as unchanged, but the head changes `converge_graph_fields` (M-L10C-SCOPE); this row is the record. Companions are converge v2 only; v1 is L10-c2 |
| L10-b | [`lanes/L10-b-extension-capture.md`](lanes/L10-b-extension-capture.md) | #454 | `e24a5e38e6cc804fc3b58f62fda83470f626ae7e` (in review) | combined 2026-12-01 against CEG `296082d69f7c` at `4f2d1bb`: 3879 passed, 0 failed; re-proof due at the fix head | audit FAIL @ `4f2d1bb` (#458, fixed `ac668c7`); re-audit PASS @ `ac668c7`; audit **FAIL** @ `e24a5e3` by `session_013kCcgNtpJFHes6HUaTdLPx`: an admitted value named `X_provenance` with value `enriched` marks an undeclared `X` as an extension key without the labeller, so `X` reaches the wire with the toggle OFF, with unreadable history and after CEG refused it; red tests in audit PR #464 (`audit/454-e24a5e3`, 3 tests) | in review; fix assigned to pool B; no dependency on CEG #614/#616-#618 (extension keys only with toggle ON and CEG `ack_extensions`); end-to-end capture NOT_RUN until that stack merges |
| L10-a | [`lanes/L10-a-graph-only-field-set.md`](lanes/L10-a-graph-only-field-set.md) | #448 | `336fede984f858a726979e38909628f56656a0f4` | combined 2026-12-01 with #447 #449 #451 on `main` `613104a`; CI green | L9-Audit-Review-check@336fede | merged `c6156ac` (squash); v1 capture only, v2 is L10-a2 |
| L10-a2 | [`lanes/L10-a2-graph-only-v2.md`](lanes/L10-a2-graph-only-v2.md) | #453 | `c2bee0ce9a8e74fe5b32083a776bececaf189417` | combined 2026-12-01 against CEG `296082d69f7c`: 3879 passed, 1 skipped, 0 failed; CI green | audit FAIL @ `8de7f79`, red test via audit PR #456 (merged into the lane branch, `c2bee0c`); fix `666c497`; re-audit PASS by `session_017xwbxxZDpEKKa4p9v1442i` @ `c2bee0c`; L9-Audit-Review-check@c2bee0c | merged `0ea87aa` (squash, by the master); replay behaviour is rule 9 (M-REPLAY-RULE9) |
| L10-c2 | [`lanes/L10-c2-v1-confidence.md`](lanes/L10-c2-v1-confidence.md) | #459 | `41967530a14d86ac65f61be86399214bd690cd5d` (in review; #462 merged into the branch at 16:32Z) | not yet | audit FAIL @ `a08eca9` (#462); audit PASS @ `41967530` by `session_013kCcgNtpJFHes6HUaTdLPx` | in review: one review thread open on the companion source; answered by M-XCONF (consensus field score, uncalibrated); in-lane wording, one test and a re-audit follow |
| SWEEP-ID | [`lanes/SWEEP-ID-assessment-entity-id.md`](lanes/SWEEP-ID-assessment-entity-id.md) | #445 | `8a477af40a9204e39f94269efe0313c9b2d620a0` | combined 2026-12-01 with #446 #449 #450 on `main` `fb828b3`; CI green; the PostgreSQL integration test `test_sweep_interrupted_pg.py` NOT RUN locally or in CI (no PR job provides PostgreSQL; it stays NOT_RUN until a deep `mode=apply` nightly, green again after CI-NIGHTLY, shows the test id passing in its job log, which the CTO then records in EVIDENCE.md) | none yet | merged `92ddf4c` (squash) |
| SYNC-ACK-A3 | [`lanes/SYNC-ACK-A3-member-set.md`](lanes/SYNC-ACK-A3-member-set.md) | #449 | `5dccf20e3ab59a6485a69b9db7e3b4198f0eccea` | combined 2026-12-01 with #445 #446 #450 on `main` `fb828b3`, and again with #447 #448 #451 on `main` `613104a`; CI green | L9-Audit-Review-check@5dccf20 | merged `5fe35b9` (squash). PR body's Problem paragraph predates `50d0ab4` (it describes `extensions` as permitted only with `ack_extensions`); the code permits both names unconditionally, as the spec requires; this row is the record |
| OPENAPI-EXTRA | [`lanes/OPENAPI-EXTRA-enrich-request.md`](lanes/OPENAPI-EXTRA-enrich-request.md) | #450 | `aed778b128b0245ffbc4471ba19bda24abf8e9bf` | combined 2026-12-01 with #445 #446 #449 on `main` `fb828b3`; CI green | none yet | merged `613104a` (squash) |
| PACK-3 | [`lanes/PACK-campaign-pack.md`](lanes/PACK-campaign-pack.md) | #446 | `ca1f8aee1ad9519ad81b961550ec44e242cd5704` | docs only; CI green | none yet | merged `dd84656` (squash) |
| PACK-4 | [`lanes/PACK-campaign-pack.md`](lanes/PACK-campaign-pack.md) | #451 | `8334d79950d96dcabf8e5ee9e2f06e55e5b7870d` | docs only; CI green | exempt (docs-only, M-AUDITOR-SESSION) | merged `3e50229` (squash) |
| PACK-5 | [`lanes/PACK-campaign-pack.md`](lanes/PACK-campaign-pack.md) | #452 | `5188f6d3e57b1dcbd900b9a6c5380053fecfcd41` | docs only; CI green | exempt (docs-only, M-AUDITOR-SESSION) | merged `b5a0f93` (squash) |
| PACK-7 | [`lanes/PACK-campaign-pack.md`](lanes/PACK-campaign-pack.md) | #460 | `58c2f47c0471d4a256bf2351db5dffbb9d9903ec` | docs only; CI green | exempt (docs-only, M-AUDITOR-SESSION) | merged `7e2e003` (squash) |
| L10-f, g, h, NAMING | [`lanes/L10-held.md`](lanes/L10-held.md) | not yet | n/a | n/a | none yet | held |
| CI-NIGHTLY | [`lanes/CI-NIGHTLY-sonar-test.md`](lanes/CI-NIGHTLY-sonar-test.md) | #461 | `45261260dfc8b17247f7f65261387fe767937f49` (in review; `tests/ci/` added to the PR selection per M-NIGHTLY-2) | CI green | audit in progress (`session_013kCcgNtpJFHes6HUaTdLPx`) | in review |
| L10-c3 | [`lanes/L10-c3-v2-raw-confidence.md`](lanes/L10-c3-v2-raw-confidence.md) | not yet | n/a | n/a | none yet | approved (M-L10C3); held until L10-c2 merges |
| L10-b2 | [`lanes/L10-b2-extension-completeness.md`](lanes/L10-b2-extension-completeness.md) | not yet | n/a | n/a | none yet | approved (M-L10B-SCOPE); mandatory before L10 is reported done; held until L10-b merges |
| SCAN-72 | [`lanes/SCAN-72-app-alerts.md`](lanes/SCAN-72-app-alerts.md) | #463 | `82581e3fe8ace6e53ad4c9370f7bd3d793be1173` (in review; Tier 2 contract test added, both review threads resolved) | CI green (gitleaks re-run green) | audit in progress (`session_013kCcgNtpJFHes6HUaTdLPx`) | in review |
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
| A | `session_013kCcgKu7KbnPUHr8QWkAj8` | L5-C (#455) prep: DO-NOT-DEPLOY note, merges last |
| B | `session_013kCcgL3tR9TEdq8tqHtjQg` | L-SEMGREP-EIE |
| C | `session_013kCcgMBGh5QVFUdTdZtPp1` | archived after #459 |
| Auditor | `session_013kCcgNtpJFHes6HUaTdLPx` | L5-GUARD red tests (`audit/l5-guard-red`); L10-c4 red tests #469 |

Pool sized 3 + 1 under the 4 + 1 cap (M-POOL-4-1): L5-C-F1, L10-b2 and L10-c3 are sequenced behind open PRs on the same files and go to idle slots.

## Since pack update 8

| PR | Lane | Head | Merge | Audit |
|---|---|---|---|---|
| #461 | CI-NIGHTLY | `45261260dfc8b17247f7f65261387fe767937f49` | `b92253d` | PASS @ `4526126` |
| #463 | SCAN-72 | `82581e3fe8ace6e53ad4c9370f7bd3d793be1173` | `91a6e8b` | PASS @ `82581e3` |
| #459 | L10-c2 | `bea62d8691a5480e24f5487578a874b9cb234ace` | `3de2e58` | PASS @ `bea62d8` (M-XCONF) |
| #464 | L10-b audit tests (into lane) | `f8b474d4391ff07425e13009122b663122387ec3` | `ce9763d` (lane branch) | auditor-authored F1-F3 |
| #454 | L10-b | `ce9763d5ea09f5e7d85f3f5e585b1eea4998e872` | `2d91395` | FAIL F1 @ `e24a5e3`, F2 @ `8e260b8`, F3 @ `0c8471f`; PASS @ `e91565e` + auditor tests at `ce9763d` |
| #465 | PACK-8 | `f976dc3a320566c3703480092d7a49918219d550` | `b784280` | exempt (docs) |
| #466 | L10-c3 | in review | — | FAIL F4 @ `1e31ed6` (audit PR #467); re-audit due |

| Lane | Spec | Status |
|---|---|---|
| L10-c4 | [`lanes/L10-c4-echo-guard-companion-resync.md`](lanes/L10-c4-echo-guard-companion-resync.md) | specced (M-L10C4); ack question open with the master; build after #466 |
| L10-b2 | [`lanes/L10-b2-extension-completeness.md`](lanes/L10-b2-extension-completeness.md) | held until #466 merges (shared files) |
| L5-C-F1 | [`lanes/L5-C-F1-echo-admission.md`](lanes/L5-C-F1-echo-admission.md) | held until #455 merges |

## Since pack update 9

| PR | Lane | Head | Merge | Audit |
|---|---|---|---|---|
| #467 | L10-c3 audit tests (into lane) | `c9ba6c99e9b46ea91611949ed2ccd2b6c80718d9` | `58335d2` (lane branch) | auditor-authored F4 |
| #466 | L10-c3 | `58335d24c33e9af4a832dbd9f85d1c86f453e7f3` | `5f0ab29` | FAIL F4 @ `1e31ed6`; PASS @ `d3b1baf`; head moved only by #467 |
| #469 | L10-c4 red tests | `4155485b7786a49234610dab42b9f894592e0805` | open, red by design | auditor-authored; retargeted onto the L10-c4 lane branch when it opens (M-CYCLE) |

| Lane | Spec | Status |
|---|---|---|
| L5-GUARD | [`lanes/L5-GUARD-two-writer-live.md`](lanes/L5-GUARD-two-writer-live.md) | approved (M16); red tests first; builds next |
| L10-c4 | [`lanes/L10-c4-echo-guard-companion-resync.md`](lanes/L10-c4-echo-guard-companion-resync.md) | every second-writer row witnessed (CEG #629, #634, #635); builds after L5-GUARD |
| L-SEMGREP-EIE | [`lanes/L-SEMGREP-EIE.md`](lanes/L-SEMGREP-EIE.md) | triage final (4 TRUE / 20 FP); TRUE fixes in progress; 7 FP rows refused by l9-ci-core |
| L5-C (#455) | [`lanes/L5-C-plasticos-0-6-3.md`](lanes/L5-C-plasticos-0-6-3.md) | requires L5-GUARD and CEG flags; merges last; final proof then |
| L10-b2 | [`lanes/L10-b2-extension-completeness.md`](lanes/L10-b2-extension-completeness.md) | held until L5-GUARD merges (shares `handlers.py`, `packet_router.py`, `pg_store.py`); after L5-GUARD merges, L10-c4 goes first, then L10-b2 (both touch `pg_store.py`) |
| L5-C-F1 | [`lanes/L5-C-F1-echo-admission.md`](lanes/L5-C-F1-echo-admission.md) | held until #455 merges |

## Final state at halt (2026-12-01 ~23:58Z)

Every lane below is merged, at a clean stop, or not started. The EIE merge tool refuses every merge until
Cursor-Governance #1337 lands. Detail per PR (40-character heads, CI, verdicts, next step):
[`handoff/EIE-CTO-END-SESSION-2026-12-01.md`](handoff/EIE-CTO-END-SESSION-2026-12-01.md).

| Lane | State | PR / head |
|---|---|---|
| L10-c3 | merged `5f0ab29` | #466 (with #467) |
| PACK-10 | merged `717a1a0` | #472 |
| L-SEMGREP-EIE PR 2 | ready, awaiting the merge tool | #471 @ `9faec330d949c4a63c8a054095c8dd308957d7a0` |
| L5-GUARD | clean stop; audit FAIL @ `1ff43d18`, final head not re-audited | #473 @ `8ee0a828ea70423b9a18202bf1b23cc18c88a034`; auditor tests #474 @ `c20cb32ec9ce4dbf2defc89418bbf8304939e325` |
| L-SEMGREP-EIE PR 1 | clean stop; gitleaks FAIL, audit FAIL | #475 @ `f3b35fea563e6ec80528fe862fc01594e63cc977` |
| L5-C | clean stop; must not merge before #473 | #455 @ `e20ee0e8fc9f3f352d0d37769194cd4f09fc5fd1` |
| L10-c4 | red tests only | #469 @ `4155485b7786a49234610dab42b9f894592e0805` |
| L10-b2, L5-C-F1 | not started | — |
| Handoff | this pack update | #476 |

## Pack update 11 (2026-12-02, live `gh api` read ~03:30Z)

| PR | Lane | Spec | Head | State | Audit |
|---|---|---|---|---|---|
| #473 | L5-GUARD | [`lanes/L5-GUARD-two-writer-live.md`](lanes/L5-GUARD-two-writer-live.md) | `bed1fa9b53961b102eb78d033f00b2674da7a78d` | open; CI 52 success, 0 failed; GitHub `blocked` | FAIL @ `1ff43d18` (EVIDENCE.md); this head not yet audited; L5-GUARD-C requires a full re-audit at the final head |
| #474 | L5-GUARD auditor tests | (into #473) | `c20cb32ec9ce4dbf2defc89418bbf8304939e325` | merged into the lane branch `3af5602` | auditor-authored |
| #475 | L-SEMGREP-EIE PR 1 | [`lanes/L-SEMGREP-EIE.md`](lanes/L-SEMGREP-EIE.md) | `f3b35fea563e6ec80528fe862fc01594e63cc977` | closed unmerged; replaced by #480 | FAIL @ `f3b35fea` |
| #480 | L-SEMGREP-EIE PR 1 (replacement) | [`lanes/L-SEMGREP-EIE.md`](lanes/L-SEMGREP-EIE.md) | `60f96af067c145efe9e03117691fec91aaee4367` | merged `7702425f` | PASS @ `60f96af0` |
| #481 | SWEEP-ISO | `lanes/SWEEP-ISO-sweep-test-isolation.md` (in #481) | `b7c1d076af6aac7caf28de92d70f547d36a500d6` | open; CI red at this head (`Test (pytest + coverage)`, `PR Pipeline Gate`); review rounds in progress | none posted |
| #482 | INFRA-D1 + DEPLOY-PROFILE | `lanes/INFRA-D1-gate-registration-off.md` (in #482) | `0537b59b818f2474b932c4e0550f6b958fe4ca98` | open; CI green; GitHub `clean`; ready-to-merge | PASS on content @ `0537b59b` |
| #483 | PG-IN-CI | `lanes/PG-IN-CI.md` (in #483) | `7aa7a1e589c21eeba6f2c37f48a2600dd16d3382` | open; CI running | none posted |
| #455 | L5-C | [`lanes/L5-C-plasticos-0-6-3.md`](lanes/L5-C-plasticos-0-6-3.md) | `e20ee0e8fc9f3f352d0d37769194cd4f09fc5fd1` | open; CI green (1 cancelled run superseded); GitHub `clean`; must not merge before #473, and not before PG-IN-CI merges with #473's PG tests green in CI on `main` (PG-IN-CI) | PASS @ `e20ee0e8` (delta re-audit) |
| #469 | L10-c4 red tests | [`lanes/L10-c4-echo-guard-companion-resync.md`](lanes/L10-c4-echo-guard-companion-resync.md) | `4155485b7786a49234610dab42b9f894592e0805` | open, red by design | auditor-authored |

New lane specs this update:

| Lane | Spec | Decision | Status |
|---|---|---|---|
| SCAN-WF | [`lanes/SCAN-WF.md`](lanes/SCAN-WF.md) | SCAN-55 | GO after PG-IN-CI (shared `ci.yml`) |
| SCAN-TEST | [`lanes/SCAN-TEST.md`](lanes/SCAN-TEST.md) | SCAN-55 | after L-SEMGREP-EIE settles; not release-blocking |
| RELEASE-3-0-0 | [`lanes/RELEASE-3-0-0.md`](lanes/RELEASE-3-0-0.md) | GAP-RANK G1+G2, VERSION | LAST, on the master's GATE |
| N1-CI-PROOF | [`lanes/N1-CI-PROOF.md`](lanes/N1-CI-PROOF.md) | GAP-RANK G4, H11 | GO after PG-IN-CI |
| G6-ORDER-A-RUNBOOK | [`lanes/G6-ORDER-A-RUNBOOK.md`](lanes/G6-ORDER-A-RUNBOOK.md) | GAP-RANK G6 | GO as a docs lane on an idle slot |
| SCAN-AUTH-hash-helper | `lanes/SCAN-AUTH-hash-helper.md` (ships in #488, SPEC-IN-PR) | H1 | code PR #488 open; auditor chassis review gate |
| L10-g-readiness | [`lanes/L10-g-readiness.md`](lanes/L10-g-readiness.md) | H8 | before release, after order 1-3 |

### Pool (EIE CTO `session_0144YsS42BM2MRgUQBysZp71`, POOL-CAP)

| Slot | Session |
|---|---|
| B1 | `session_0144YsS2n5k3a2CMkpVpV1Rf` |
| B2 | `session_0144YsS5eEJGH8uk55URNBwo` |
| B3 | `session_0144YsS1yDgvJqLo2Nv7W5aJ` |
| B4 | `session_0144YsS5JrUg74aLJB3Yx3PX` |
| AUD | `session_0144YsS29WZukcnLzYVgdueD` |

## Backlog (optional, not dispatched)

| Item | Note |
|---|---|
| Regenerate `plasticos.pair.json` at CEG `main` with CEG's venv and a re-recorded approval | optional; EIE pin == live rail's CEG |

## Pack update 12 (2026-12-02, docs only)

| Lane | Spec | Status |
|---|---|---|
| ENRICH-SYNC-OPID | [`lanes/ENRICH-SYNC-OPID.md`](lanes/ENRICH-SYNC-OPID.md) | specced; not dispatched |
| ENRICHBATCH-GRAPH-LEG | [`lanes/ENRICHBATCH-GRAPH-LEG.md`](lanes/ENRICHBATCH-GRAPH-LEG.md) | specced; not dispatched |

Go-live checklist: three preconditions added to [`lanes/G6-ORDER-A-RUNBOOK.md`](lanes/G6-ORDER-A-RUNBOOK.md)
(*Go-live checklist*). RELEASE-3-0-0 gains scope item 7 (ENRICH-GRAPH-SKIP caller visibility).

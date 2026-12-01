# Open questions

| Id | Question | Owner | Since |
|---|---|---|---|
| GATE-C | CEG `main` commit that contains the L-L5 pack (CEG #604), to pin L5-C's snapshot | master (CEG CTO) | 2026-11-30 |
| INFRA | Approve the infra/signing lane on protected `infra/k8s/**` ([`designs/infra-signing.md`](designs/infra-signing.md)) | operator via master | 2026-11-30 |
| F17-FOLLOW | Approve the ARCH-004 follow-up design once written ([`designs/f17-arch004.md`](designs/f17-arch004.md)); wiring or retiring the waterfall | master | 2026-11-30 |
| N-1 | Is the `KeyError: 'approvals'` in the native-release tests a CEG release-tool output change? ([`designs/n1-cross-engine-failures.md`](designs/n1-cross-engine-failures.md)) | L5-C, then master if outside EIE | 2026-11-30 |
| OBL-KEY | CEG confirms its `obligation_key` arrives as `header.idempotency_key`, and that "identical findings" includes confidence ([`designs/obligation-key-dedup.md`](designs/obligation-key-dedup.md)) | CEG CTO via master | 2026-11-30 |
| REPORT-CHANNEL | The master says CTOs may now message its session (Governance #1199); the EIE CTO's launch instructions still forbid it, so the EIE CTO reports by transcript only until those instructions change | master | 2026-12-01 |
| Q-L10-1 | `observed_association_send_enabled` cannot default on until the deployed CEG accepts `observed_association` (Cognitive.Engine.Graphs#422); confirm CEG's deployed state or keep it off | master (CEG CTO) | 2026-12-01 |
| Q-L10-4 | Recorded conflict: `gate_registration_enabled` defaults `True` (unchanged this campaign) while DG4a has EIE run `false` in staging/prod; the overlays are the held protected-file lane ([`designs/infra-signing.md`](designs/infra-signing.md)) | operator via master | 2026-12-01 |
| Q-L10-3-CONFIRM | Operator confirmation of `graph_only_targets` absent = OFF (built OFF) | operator via master | 2026-12-01 |

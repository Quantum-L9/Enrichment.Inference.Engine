# Open questions

| Id | Question | Owner | Since |
|---|---|---|---|
| INFRA | Approve the infra/signing lane on protected `infra/k8s/**` ([`designs/infra-signing.md`](designs/infra-signing.md)) | operator via master | 2026-11-30 |
| F17-FOLLOW | Approve the ARCH-004 follow-up design once written ([`designs/f17-arch004.md`](designs/f17-arch004.md)); wiring or retiring the waterfall | master | 2026-11-30 |
| N-1 | Resolved by #455 (pending merge): the five tests pass against CEG `296082d` (EVIDENCE.md 2026-12-01, 3860 passed, 0 failed); this row closes when #455 merges | lane L5-C | 2026-11-30 |
| OBL-KEY | CEG confirms its `obligation_key` arrives as `header.idempotency_key`, and that "identical findings" includes confidence ([`designs/obligation-key-dedup.md`](designs/obligation-key-dedup.md)); CEG asked by the master to close it now (2026-12-01 ~03:45Z) | CEG CTO via master | 2026-11-30 |
| REPORT-CHANNEL | The master says CTOs may now message its session (Governance #1199); the EIE CTO's launch instructions still forbid it, so the EIE CTO reports by transcript only until those instructions change | master | 2026-12-01 |
| Q-L10-4 | Recorded conflict: `gate_registration_enabled` defaults `True` (unchanged this campaign) while DG4a has EIE run `false` in staging/prod; the overlays are the held protected-file lane ([`designs/infra-signing.md`](designs/infra-signing.md)) | operator via master | 2026-12-01 |
| Q-L10-3-CONFIRM | Operator confirmation of `graph_only_targets` absent = OFF (built OFF) | operator via master | 2026-12-01 |
| GATE-KEY-IDS | Add Gate's ed25519 key ids as `L9_GATE_SIGNING_KEY_IDS` to the staging/prod overlays (EIE exits at startup without them there); joins the held infra/signing lane ([`designs/gate-ingress-key-binding.md`](designs/gate-ingress-key-binding.md)) | operator via master; Gate CTO supplies the key ids | 2026-12-01 |
| OPENAPI-EXTRA | Should converge v1 `EnrichRequest` refuse unknown members (`extra="forbid"`)? That changes the public contract for every CRM caller (Ask-First). Today unknown members are accepted and ignored, and the published document says so since #450 (`613104a`); the earlier document/runtime mismatch is resolved (M-OPENAPI-EXTRA) | operator via master | 2026-12-01 |
| CEG-REVIEWED-RECEIPT | A reviewed approval receipt for CEG's PlasticOS design pack (operator act: named reviewer, approval reference, digest); without it any EIE–CEG pair record is diagnostic only (approvals Unknown, exit 2). It does not block L5-C's merge, whose pair record is defined as the compatibility verdict only (lane spec); it does block a release-ready pair record | operator via master | 2026-12-01 |
| AUDITOR-SESSION | No auditor role exists in the tooling yet; the EIE auditor runs as a coding-agent pool session (`session_017xwbxxZDpEKKa4p9v1442i`, M-AUDITOR-SESSION) until the Governance auditor profile is rolled out. The master reports the gap to the operator | operator via master | 2026-12-01 |

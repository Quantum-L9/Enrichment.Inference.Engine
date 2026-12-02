# Open questions

| Id | Question | Owner | Since |
|---|---|---|---|
| INFRA | Approve the infra/signing lane on protected `infra/k8s/**` ([`designs/infra-signing.md`](designs/infra-signing.md)) | operator via master | 2026-11-30 |
| F17-FOLLOW | Approve the ARCH-004 follow-up design once written ([`designs/f17-arch004.md`](designs/f17-arch004.md)); wiring or retiring the waterfall | master | 2026-11-30 |
| N-1 | Resolved by #455 (pending merge): the five tests pass against CEG `296082d` (EVIDENCE.md 2026-12-01, 3860 passed, 0 failed); this row closes when #455 merges | lane L5-C | 2026-11-30 |
| Q-L10-4 | Recorded conflict: `gate_registration_enabled` defaults `True` (unchanged this campaign) while DG4a has EIE run `false` in staging/prod; the overlays are the held protected-file lane ([`designs/infra-signing.md`](designs/infra-signing.md)) | operator via master | 2026-12-01 |
| Q-L10-3-CONFIRM | Operator confirmation of `graph_only_targets` absent = OFF (built OFF) | operator via master | 2026-12-01 |
| GATE-KEY-IDS | Add Gate's ed25519 key ids as `L9_GATE_SIGNING_KEY_IDS` to the staging/prod overlays (EIE exits at startup without them there); joins the held infra/signing lane ([`designs/gate-ingress-key-binding.md`](designs/gate-ingress-key-binding.md)) | operator via master; Gate CTO supplies the key ids | 2026-12-01 |
| OPENAPI-EXTRA | Should converge v1 `EnrichRequest` refuse unknown members (`extra="forbid"`)? That changes the public contract for every CRM caller (Ask-First). Today unknown members are accepted and ignored, and the published document says so since #450 (`613104a`); the earlier document/runtime mismatch is resolved (M-OPENAPI-EXTRA) | operator via master | 2026-12-01 |
| CEG-REVIEWED-RECEIPT | A reviewed approval receipt for CEG's PlasticOS design pack (operator act: named reviewer, approval reference, digest); without it any EIE–CEG pair record is diagnostic only (approvals Unknown, exit 2). It does not block L5-C's merge, whose pair record is defined as the compatibility verdict only (lane spec); it does block a release-ready pair record | operator via master | 2026-12-01 |
| SCAN-AUTH | Code-scanning #2 `py/weak-sensitive-data-hashing` (high) on `app/core/auth.py`: the chassis module hashes the inbound API key with SHA-256 and compares it with `hmac.compare_digest` against a stored hash. Is that a defect for a high-entropy API key, and who changes chassis auth (AGENTS.md:251: no change without review)? | operator via master | 2026-12-01 |
| ODOO-ECHO | Does Odoo read graph lines back and republish them (a cross-system echo loop)? UNKNOWN; needed for the Odoo resume (L5-C-F1-PREREQ) | Odoo CTO via master | 2026-12-02 |

## Held items (HELD-ITEMS, master 2026-12-02 ~02:53Z)

| Item | State |
|---|---|
| H4, H6, H10 | closed (H6: accept-and-ignore kept) |
| H5, H7, H9, H13 | deferred past the release (H13 spec only, after release) |
| H12 | confirmed OFF |
| H3, H11 | owner-carried |
| H1 | lane [`lanes/SCAN-AUTH-hash-helper.md`](lanes/SCAN-AUTH-hash-helper.md) |
| H2 | approved as INFRA-D1 |
| H8 | lane [`lanes/L10-g-readiness.md`](lanes/L10-g-readiness.md), before release, after order 1-3 |

## Closed

| Id | Closed by | When |
|---|---|---|
| OBL-KEY | YES/YES from CEG `main` `1f849d2` (CEG #622): the obligation key arrives as `header.idempotency_key` and confidence is a key input in both modes; decision G9-OBL-KEY ([`DECISIONS.md`](DECISIONS.md)) | 2026-12-02 |
| AUDITOR-SESSION | The auditor is a member of the CTO's swarm (POOL-CAP) | 2026-12-02 |
| REPORT-CHANNEL | The EIE CTO messages the master directly | 2026-12-02 |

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
| Q-L10-2 | Name of the per-request graph-only toggle (proposed `graph_only_targets: bool`), aligned with the Odoo CTO | master | 2026-12-01 |
| Q-L10-3 | Default of the toggle when absent (master assumes OFF for cost safety, confirming with the operator) | operator via master | 2026-12-01 |
| Q-L10-4 | `gate_registration_enabled` default-on (interop) versus Gate's request for `false` in staging/prod; and the static-registry route that replaces it ([`designs/infra-signing.md`](designs/infra-signing.md)) | master (Gate CTO) | 2026-12-01 |
| CEG-EXT | CEG's frozen extension-key shape (D10-1 capture) and addendum A2 (confidence) | CEG CTO via master | 2026-12-01 |
| LEDGER-GATE-ROUTE | Master-ledger decision id for Gate's static-registry route for `enrichment-engine` (cited in [`designs/infra-signing.md`](designs/infra-signing.md)) | master | 2026-12-01 |

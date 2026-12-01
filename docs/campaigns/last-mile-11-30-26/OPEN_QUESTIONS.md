# Open questions

| Id | Question | Owner | Since |
|---|---|---|---|
| INFRA | Approve the infra/signing lane on protected `infra/k8s/**` ([`designs/infra-signing.md`](designs/infra-signing.md)) | operator via master | 2026-11-30 |
| F17-FOLLOW | Approve the ARCH-004 follow-up design once written ([`designs/f17-arch004.md`](designs/f17-arch004.md)); wiring or retiring the waterfall | master | 2026-11-30 |
| N-1 | Is the `KeyError: 'approvals'` in the native-release tests a CEG release-tool output change? ([`designs/n1-cross-engine-failures.md`](designs/n1-cross-engine-failures.md)) | L5-C; resolved locally once CEG declares `Facility.line_provenance` | 2026-11-30 |
| L5-C-LINEPROV | CEG main `a39b1b65` does not declare `Facility.line_provenance` on PlasticOS, so the pair check fails and CEG keeps PlasticOS single-writer; master approved CEG adding it as a CEG lane and will send a new `GATE eie-l5-C <sha>` | CEG CTO via master | 2026-12-01 |
| OBL-KEY | CEG confirms its `obligation_key` arrives as `header.idempotency_key`, and that "identical findings" includes confidence ([`designs/obligation-key-dedup.md`](designs/obligation-key-dedup.md)); CEG asked by the master to close it now (2026-12-01 ~03:45Z) | CEG CTO via master | 2026-11-30 |
| REPORT-CHANNEL | The master says CTOs may now message its session (Governance #1199); the EIE CTO's launch instructions still forbid it, so the EIE CTO reports by transcript only until those instructions change | master | 2026-12-01 |
| Q-L10-4 | Recorded conflict: `gate_registration_enabled` defaults `True` (unchanged this campaign) while DG4a has EIE run `false` in staging/prod; the overlays are the held protected-file lane ([`designs/infra-signing.md`](designs/infra-signing.md)) | operator via master | 2026-12-01 |
| Q-L10-3-CONFIRM | Operator confirmation of `graph_only_targets` absent = OFF (built OFF) | operator via master | 2026-12-01 |
| GATE-KEY-IDS | Add Gate's ed25519 key ids as `L9_GATE_SIGNING_KEY_IDS` to the staging/prod overlays (EIE exits at startup without them there); joins the held infra/signing lane ([`designs/gate-ingress-key-binding.md`](designs/gate-ingress-key-binding.md)) | operator via master; Gate CTO supplies the key ids | 2026-12-01 |
| OPENAPI-EXTRA | `docs/contracts/api/openapi.yaml` declares `additionalProperties: false` on `EnrichRequest`, but the Pydantic model sets no `extra` policy and silently ignores unknown members (verified on `main` `a8a35c3`); decide which is the contract and align the other | EIE CTO | 2026-12-01 |
| CEG-REVIEWED-RECEIPT | A reviewed approval receipt for CEG's PlasticOS design pack (operator act: named reviewer, approval reference, digest); without it any EIE–CEG pair record is diagnostic only (approvals Unknown, exit 2). Does not block L5-C | operator via master | 2026-12-01 |

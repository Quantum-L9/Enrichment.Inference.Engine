# Decisions EIE acts on

Every decision below was delivered to the EIE CTO by the master CTO
(`session_017xwbxvaCHZNqUUPmnzzuNf`) on 2026-11-30 or 2026-12-01, as a
cross-session message with the prefix shown. Operator decisions are recorded
canonically in the master ledger
([Cursor-Governance `MASTER_LEDGER.md`](https://github.com/Quantum-L9/Cursor-Governance/blob/main/docs/campaigns/last-mile-11-30-26/MASTER_LEDGER.md));
the ids here are this pack's, and each row names the ledger concept it cites.

| Id | Decision | Source | Used by |
|---|---|---|---|
| D1 | Both Odoo and EIE write buyer lines to CEG (operator, 2026-11-30) | CTO ASSIGN eie-l5-01 | all L5 lanes |
| M-CTX-1 | PlasticOS runs legacy mode on `main`; the lost 0.6.3 candidate is redone through the reviewed-revision workflow | CTO DIRECTIVE eie-l5-01 item 1 | L5-C |
| M-CTX-2 | F11 pinning tests (e4 T13/T14; e5 S07/S12/G10) are updated, never deleted | CTO DIRECTIVE eie-l5-01 item 2 | L5-C |
| M-CTX-3 | "Single writer of `processed_polymers`" is superseded by D1 | CTO DIRECTIVE eie-l5-01 item 3 | all L5 lanes |
| M-CTX-4 | `polymer_capability.py` is frozen (retired in slice L9); `test_eie_native_e5_shape_characterization.py` is a frozen baseline; the generic enriched `list<map>` → childsync path is the direction | CTO DIRECTIVE eie-l5-01 item 4 | L5-B (exception Q1) |
| M-CTX-5 | CEG treats an absent value or item provenance as `enriched` | CTO DIRECTIVE eie-l5-01 item 5 | L5-A2 |
| M-CTX-6 | F06 runtime wiring, L2-PB4, F17 census are unowned items to report | CTO DIRECTIVE eie-l5-01 item 6 | later lanes |
| Q1 | (c): the shaper's line key becomes the bare decimal Odoo material profile id; `capability_id` is not a key; a profile without `id` is skipped; the characterization test is updated, not deleted (operator) | CTO ANSWER eie-l5-01 | L5-B |
| Q2 | EIE CTO owns F06 wiring, L2-PB4 and the F17 census as lanes after L5; F17 may run now | CTO ANSWER eie-l5-01 | F17 |
| M-APPROVE | L5 design of record approved: lanes A, B, D, C; merge order A and B, then D, then C (operator "approve all") | CTO ANSWER eie, ~22:22Z and ~23:00Z | all L5 lanes |
| Q-L5-1 | When every profile of an admitted Odoo-shaped list is skipped, omit the field; `[]` only when the evidence itself is `[]` | CTO ANSWER eie ~22:22Z | L5-B |
| Q-L5-2 | `line_provenance` is a row property declared in the domain spec, not a TransportPacket field | CTO ANSWER eie ~22:22Z | L5-A2, L5-C |
| M-FROZEN-V1 | CEG FROZEN two-writer contract v1 with addendum A1 (writer attested by `provenance.original_source_node`; `enrichment-engine` → `enriched`) | FROZEN, ~23:00Z | L5-A2, L5-D, L5-C |
| M-A1.1 | Addendum A1.1: CEG default writer map `{}`, set by deployment; an `enriched` row with any `X_provenance: "observed"` is refused whole (`line_provenance_mismatch`); `sync_version_enriched` starts absent | CTO-DIRECTIVE ~23:51Z | L5-C |
| M-F11 | EIE never sends `observed` for PlasticOS: `syncobserved: false` on every governed Facility property; the generic engine keeps F11 for domains that do not opt out | CTO ANSWER eie ~23:20Z; operator confirmation via CTO-DIRECTIVE ~23:23Z | L5-C |
| M-MERGE | Merges are performed by the master on a `ready-to-merge` line; the full local `make test` is not required (NOT_RUN), scoped combined run with `CEG_REPO` plus each PR's CI is the accepted proof | CTO ANSWER eie ~22:45Z and ~23:20Z | all lanes |
| M-NOSTACK | No stacked PRs in this repository; #434 is squash-merged containing #433 and #433 is closed as superseded | CTO-DIRECTIVE ~23:51Z and ~00:32Z | L5-A, L5-A2 |
| M-CLEANUP | Legacy `capability_id` PROCESSES lines are a rollout prerequisite tracked by the master (Odoo publisher plus CEG flag) | CTO ANSWER eie ~23:20Z | L5-B |
| M-F17-FOLLOW | ARCH-004 / F17 cleanup: one EIE lane after L5, design first, no dispatch before approval | CTO ANSWER eie (master) | designs/f17-arch004.md |
| M-HOLD-INFRA | Infra/signing lane touches protected `infra/k8s/**`: held for explicit operator approval | CTO-DIRECTIVE ~23:51Z | designs/infra-signing.md |
| M-L10 | Slice L10 `beyond-crm-fields-01`: design only, held; D10-1..4 with the operator | CTO-DIRECTIVE ~23:41Z and ~23:51Z | designs/l10-beyond-crm-fields.md |
| M-PACK | Every CTO publishes and maintains this campaign pack; no lane is dispatched without its spec here (operator ruling) | CTO-DIRECTIVE ~00:44Z | this pack |
| M-L10-GO | L10 GO for the EIE side once each lane's spec is in this pack: D10-1 = capture (declared on the row; undeclared as CEG extension keys), D10-2 = per-field confidence (addendum A2), D10-3 = `graphonly: true`, D10-4 = record undeclared inference outputs as schema proposals; interoperability on by default; per-request graph-only toggle (operator) | CTO-DIRECTIVE ~00:53Z (2026-12-01) | lanes/L10-*.md |
| M-DOMAIN | Say "domain", never "cartridge", in messages, pack files, PR titles and bodies, docs and new identifiers; existing code identifiers are listed as a naming finding, not renamed in these lanes (operator) | CTO-DIRECTIVE ~00:53Z (2026-12-01) | lanes/L10-held.md (NAMING) |
| M-L10-ANS | Toggle key `graph_only_targets: bool` on converge v1 and v2 (Q-L10-2); absent = OFF, build OFF, operator confirmation still owed (Q-L10-3); `gate_registration_enabled` code default unchanged in this campaign, staging/prod overlays stay the held protected-file lane (Q-L10-4) | CTO-DIRECTIVE ~01:16Z (2026-12-01) | L10-e, designs/infra-signing.md |
| M-A2 | CEG froze addendum A2 (CEG PR #609, `docs/campaigns/last-mile-11-30-26/contracts/two-writer-contract-v1-A2.md`): undeclared enriched keys flat on the row and line items, captured as `xenr_<name>`; optional `X_confidence` 0.0–1.0; `ack_extensions: "l9.ceg.sync-ack/v1.1"`; reasons `extension_property_rejected`, `confidence_invalid`; a v1 consumer treats an unknown reason as a refusal | CTO-DIRECTIVE ~01:16Z; source read by the EIE CTO | L5-D2, L10-b, L10-c |
| DG4a | Gate static registry; `/v1/admin/register` refused in staging/prod; EIE and CEG run `GATE_REGISTRATION_ENABLED=false` there | master ledger §6 Gate (Cursor-Governance `docs/campaigns/last-mile-11-30-26/MASTER_LEDGER.md`) | designs/infra-signing.md |
| M-GATE-C | `GATE eie-l5-C a39b1b65ffd9`: CEG #604 merged; L5-C proceeds against it | message from the master, ~02:04Z (2026-12-01) | L5-C |
| M-Q-L10-1 | CEG answer: PR #422 merged 2026-11-08; the `observed_association` cross-check runs on every relationship sync batch (CEG `engine/handlers.py:1811-1812`, `engine/sync/generator.py:825-845`); a row carrying it must name exactly one entry of the endpoint's `observedfrom` and have `assertion_status: observed`, else the batch is refused; the key is never stored; CEG flag `observed_association_required` defaults False (`engine/config/settings.py:515`), stays off until EIE sends the key, on before production | message from the master, ~02:04Z | designs/l10-interop-defaults-and-toggle.md |
| M-DOC-GATE-KEY | Docs-only fix of the `app/core/config.py` comment on `L9_GATE_SIGNING_KEY_IDS` approved as a small lane, spec in the pack first; GATE-KEY-IDS recorded in the held infra/signing lane, recommended for approval | CTO-DIRECTIVE ~02:50Z (2026-12-01) | lanes/DOC-gate-key-comment.md |
| M-LINEPROV-CEG | L5-C option (a): CEG adds `Facility.line_provenance` (enum observed/enriched) to its PlasticOS design pack as a CEG lane; EIE keeps `line_provenance` in 0.6.3; L5-C waits for a new `GATE eie-l5-C <sha>` | CTO-DIRECTIVE ~03:45Z (2026-12-01) | L5-C |
| M-METHOD | Every ready line states `method=` | CTO-DIRECTIVE ~03:45Z (2026-12-01) | all lanes |
| M-D2-TEST | A2 reverses the v1 rule that an unknown refused reason is `ack_malformed` (a test defect under the test-fix policy); L5-D2's write paths gain `tests/unit/test_sync_ack_v1_classification.py`, limited to turning the `unknown_reason` malformed case into an asserted refusal | EIE CTO, 2026-12-01 ~03:35Z (within M-A2) | L5-D2 |
| M-L5C-DOC | L5-C may edit the status block of `docs/contracts/EIE_NATIVE_DOMAIN_SPEC.md` only, because `test_audit_provenance_status.py` forces it to change with 0.6.3 | EIE CTO, 2026-12-01 ~03:35Z | L5-C |
| M-CEG-SHA | The pack records CEG commit shas at 12 characters or fewer, never in full, because `test_ceg_revision_is_the_single_pin` refuses the pinned CEG sha outside the three pin files; the test stays unchanged (L5-C CTO-QUESTION 5, option (a)) | EIE CTO, 2026-12-01 ~04:15Z | lanes/PACK-campaign-pack.md, L5-C |
| M-L10E-OPENAPI | L10-e's write paths gain `docs/contracts/api/openapi.yaml`, limited to the `graph_only_targets` property on `EnrichRequest`; the OpenAPI lockstep contract test requires the model and the published API document to agree | EIE CTO, 2026-12-01 ~04:15Z | L10-e |
| M-D2-NUL | L5-D2 fixes the control-character case in #441 itself: a free-text refusal reason containing NUL (or another control character) is escaped before it enters `last_error` and logs, so the intent still settles as refused; regression test required | EIE CTO, 2026-12-01 ~04:15Z (no abandoned work) | L5-D2 |
| M-SWEEP-ID | EIE's `parse_assessment` must take the assessed id from `entity_health.entity_id`, CEG's established `EntityHealthResponse` shape since CEG `777a1fc` (2026-10-22); EIE drifted in #352 (`a606791`, 2026-11-15) with a test double that invented a top-level `entity_id`. EIE fixes it in one lane, failing test first; no CEG change | CTO-DIRECTIVE ~04:44Z (2026-12-01); finding traced by the EIE CTO | lanes/SWEEP-ID-assessment-entity-id.md |

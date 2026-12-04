# Cross-campaign ownership and collision matrix (D5)

## Authority split

Sources: CEG `docs/evolution/SUCCESSOR-DOMAIN-NEUTRAL.md:60`; CEG campaign `SUCCESSOR-CAMPAIGN.md:89`.

| Owner | Owns |
|---|---|
| **CEG** | Realizing the operational world model, graph synchronization and currentness, graph reasoning, contextual evaluation, world-model views |
| **EIE** | Evidence acquisition, entity-field inference, research prioritization, provider selection, budgets, enrichment convergence |
| **Gate** | All routing. TransportPacket is the only wire format. |

## Lanes and resources in flight (do not touch from this campaign)

| Resource | Owner, PR/lane | This campaign may |
|---|---|---|
| Relationship withdrawal: EIE `relationship_withdrawal_wire.py`, `relationship_evidence_ledger.py`, migration 008, `L9_RELATIONSHIP_WITHDRAWAL_ENABLED` | EIE #548 plus CEG #666. Contract v1 is **not** jointly admitted: no D19 ruling exists (operator, 2026-12-04). The operator approved the direction only (2026-12-04, campaign ledger; not a pack OD), and formal admission waits for the joint #548/#666 contract reconciliation. | Read only |
| Conflict-carrier proofs: `tests/gate_loop` N22 case, CEG pin `576b2df6` | EIE #549; CEG #664 merged | Read only |
| Odoo integration: `app/services/crm/*`, observed-association-ingest, W5-S rail | EIE #542 (merged) / #543; CEG #662 | Read only. Commercial counter-case only, through existing fixtures. |
| `tests/contracts/ceg_revision.py`, CI `GATE_SUBJECT_SHA` | Owners of #547 / #549 / #543 | **Never edit.** This campaign's proofs read the pins and never move them. |
| #535 III/IV pack | Unadmitted operator pack | Not admitted, not edited |
| CEG S1 pack `tests/fixtures/design_packs/l9-org/` (#670, merged `fe9d86d`); S2 lowering `s2-snapshot/` (CEG #671, open) | CEG S1 / S2 | Vocabulary reused read-only (Repository, Contract, Capability, `source_class`, `record_ref`). Never modified. |
| CEG S2 inputs and extract, `lanes/S2/**`, `tests/unit/test_s2c_*` | CEG S2c / AUDIT | Read only; cited by `record_id` and `record_sha256` |
| CEG `FIRST-PROOF.md`, `lanes/VERIFY/**` | CEG VERIFY (frozen by #668) | **Not read for key items.** Not cited as evidence. |
| CEG, Gate, Meta, Topology, Memory, CI repositories | their owners | No change |

## Files this campaign will own (after admission)

| Lane | Files (new unless stated) | Collision check |
|---|---|---|
| E1 | `tests/fixtures/cartridges/l9-org-eie/spec.yaml` (fixture only; never under `domains/`, never published) plus `MAPPING.md` beside it | The id is distinct (OD-2), the meaning is shared (C6). Every node, field and relation maps to a CEG `l9-org` term at `fe9d86d`, or is listed as a proposed shared extension for the CEG CTO. |
| E2 | `docs/campaigns/eie-domain-neutral-dogfood-12-04-26/lanes/E2/extract.py` plus a frozen output `*.jsonl` and `SHA256SUMS`; `tests/unit/test_l9_dogfood_extract.py` | No `app/` change |
| E3 | Only if OD-4 admits it: one bounded change in `app/engines/convergence/` or `app/engines/inference_bridge_adapter.py`, behind a default-off flag in `app/core/config.py` | Must not touch `packet_router.py`, `graph_return_channel.py`, `sync_field_set.py`, the retraction or conflict code, or migrations |
| E4 | `tests/unit/test_l9_dogfood_*`, `tests/integration/test_l9_dogfood_*` | — |
| E5 | `…/lanes/E5/` receipts | — |
| E6 | Deferred until the CEG CTO confirms the boundary | — |

## Echo and duplicate-lineage risks (EIE↔CEG)

| Risk | Guard | Status |
|---|---|---|
| Feedback intake starts converge, sweep or paid acquisition | `docs/contracts/data/graph_return_intake.md:114-118`; `graph_return_channel.py:930-944` | Guarded |
| A graph value is treated as provider evidence | `graph_return_intake.md:119-129`; `convergence_controller.py:1147,1167-1182` | Guarded |
| Tenant crossing | `graph_return_channel.py:319-325`; CEG `graph_inference_trigger.py:383-385` | Guarded |
| Replay | `graph_return_intake.md:44-45,93-97,170-172`; CEG `content_key` | Guarded |
| Legacy-mode sync returns a graph-seeded value as an EIE write | `sync_field_set.py:258-261` copies admitted values without a graph-origin check, and `field_evidence.py:125-130` marks graph seeds `admitted` | **GAP.** E6 is blocked until full mode with `F_provenance` is required for the L9 tenant. |
| A CEG finding built on EIE premises returns as independent evidence | CEG digests all properties (`graph_inference_trigger.py:124-142`); EIE intake records `rule` only | **GAP.** E6 must carry premise lineage, or abstain. Routed to the CEG CTO; not built here. |
| Specialist evidence counted as consensus | `observation_evidence.py:14-21` (`independent: null`, never scored) | Guarded by construction |

E1–E5 make no graph write, so neither gap is reachable before E6.

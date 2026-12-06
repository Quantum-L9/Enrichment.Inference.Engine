# Census: reconciled capabilities and campaigns (D1, D2)

Head: EIE `856901f`. Paths are repo-relative. `#535:` means `docs/campaigns/eie-capability-realization-iii-iv-12-03-26/` on `origin/agent/claude/cr-iii-iv-consolidated` @ `3529aac9`.

## 1. Campaign reconciliation (D1)

### Merged since Realization II packaging

#505, #506, #507, #525, #531, #532, #534, #537, #540, #541, #542, #544, #545, #546, #547.
#533 closed unmerged; #535 supersedes it.

### Open

| PR | Head | What | Owner lane |
|---|---|---|---|
| #535 | `3529aac9` | III/IV consolidated pack | Unadmitted. This campaign does not admit it. |
| #543 | `8b2815e8` | W5-S Odoo rail proof. Proves HMAC only, not ed25519. | Odoo commercial lane |
| #548 | `5b9e1fd2` | N21 relationship withdrawal (D19 A was never ruled; authority is the N21 acceptance record, #558) | EIE half of the joint contract with CEG #666 |
| #549 | `78871f24` | N22 conflict-marker rail | Pinned to CEG `576b2df6` |
| #502 | `dffc51ae` | CI fast-test coverage | CI |
| #488 | `948dbcc9` | auth hash helper | — |

**No pin drift.** CEG #662's head is `f356d574`, which equals the pin in #547 (`tests/contracts/ceg_revision.py:14`). Phase 0 misread `b43c7640` as the head; it is GitHub's test-merge commit. Corrected 2026-12-04.

### Residual classification

| Class | Items |
|---|---|
| **Satisfied** | I S01–S10 (#505, #525), C01–C07 (#506), G01–G09 (#507); II A-1/D-1/A-5 (#534); B rule registry (#531); C provider path (#532); IV rows 1, 2, 3, 6, 7, 10, 11, 23–25, 35; W2 (Gate `1b599afb`), W3 (#542) |
| **Necessary repair** | Keyless Perplexity primary is still called (`app/engines/enrichment_orchestrator.py:530-537`). N15 generic health: `app/engines/polymer_capability.py` and the `kb_resolver.py` allowlist (`tests/contracts/test_no_domain_vocabulary.py:62,70-75`). |
| **Configuration** | N17 retraction (`L9_GRAPH_RETRACTION_ENABLED`), N20 conflict carrier (`L9_GRAPH_CONFLICT_MARKER_ENABLED`), W3 adapter (`L9_OBSERVED_ASSOCIATION_INGEST_ENABLED`). All default off. Production blockers P-1…P-10 (#535 `BLOCKERS.md:21-30`). |
| **Proof gap** | Multi-provider keyed acceptance; IV rows 8, 12, 13; IV row 9 (event marked emitted on schedule, not on delivery: `side_effect_coordinator.py:1286`); N20 rail #549; W5-S ed25519; graph-return re-proof has run IDs only, no committed receipt. |
| **External dependency** | N21 withdrawal (CEG #666); W4-S (CEG #662); G3 / W1 Odoo publisher (CEG P-11/P-12); production sweep consumer (IB-Odoo_19). |
| **Retirement candidate** | IV rows 22, 26, 27, 28. Operator decision pending. |
| **Deferred** | II A-2, D-2, D-3; C-P provider provenance in the response; IV rows 21, 29, 30, 32, 34; hierarchical synthesis; n-ary inference. |
| **UNKNOWN** | II B-ADM direct-access admission defect; IV row 4 unlock ranking. |

**Unrecorded decisions.** The decision ledger (`docs/campaigns/eie-capability-realization-ii-12-03-26/decisions.json`) stops at D13. D14 is ambiguous. D15–D19 are cited by merged code (#544 "D16 A") and open code (#548 "D19 A") but are not recorded in the ledger. See [DECISIONS.md](DECISIONS.md) OD-6.

### Exhaustion verdict

The readily available capability-realization work is **sufficiently exhausted to shift strategic priority**. Every census row that EIE could close on its own is closed. The cheap remainder is:

- the keyless-Perplexity repair;
- N15;
- the IV row 12 test;
- read-only traces for rows 4, 8 and 13;
- the CEG re-pin once #662 merges;
- the decision-ledger catch-up.

These stay on the existing lanes and run in parallel. They do not block this campaign. Everything else waits on CEG, G3, the operator, or paid calls.

## 2. Generic intelligence capability census (D2)

| Mechanism | Owner (path:line) | Reachable | Domain-neutral? | Obstructions for the L9 case |
|---|---|---|---|---|
| Domain spec and publication | `app/engines/domain_yaml_reader.py:241`; `app/services/domain_spec_workflow.py:376,453,515` | Loader at `app/main.py:119`. Publish only through the operator CLI `scripts/domain_spec_operator.py`. | Yes. The fixture cartridge `tests/fixtures/cartridges/freight-carriers/spec.yaml` already exercises it. | None |
| Convergence loop | `app/engines/convergence_controller.py:211` | `handlers.py:1672`, `api/v1/converge.py:723,850` | Yes; stop conditions at :378–:762 | `has_website` at :496 is set but never read |
| MetaPromptPlanner and unlock | `app/engines/meta_prompt_planner.py:50,304`; `inference/rule_loader.py:332,357` | Built at controller :318 | Yes; priorities come from the spec's `enrichment_hints` | None |
| Providers, fallback, cost | `app/services/providers/catalog.py:106-138,186`; `enrichment_orchestrator.py:318-357` | Live | LLM providers: yes | **Lookups only for company/contact** (`providers/lookup.py:43-81`). Field-difficulty defaults use commercial names (`field_classifier.py:80-130`). Default sources are business databases (`:442-449`). Sonar-only optimizer cost table (`search_optimizer.py:34,478,1196-1202`). |
| KB resolver | `app/services/kb_resolver.py:61,123` | `app/main.py:104` | **No** | Polymer-shaped index (`:91-110,161-167`). Allowlisted "until N15". |
| Evidence and provenance | `app/engines/convergence/field_evidence.py:106,167,207`; `observation_evidence.py` | Live | Yes | Provider provenance deferred (C-P). `feature_evidence.py` vocabulary has no live caller. `ProvenanceSourceType.ODOO` at `feature_evidence.py:55`. |
| Request v2.1 observations | `app/engines/converge_request_v2.py:48,290-334`; `convergence/observation_evidence.py:14-21` | **Wired**: `handlers.py:1650` → controller :1442,:1517 | Yes | Never admitted, never scored, `independent: null`; disagreement stays `conflicting`. **Drift:** `tests/compliance/test_module_reachability.py:52` still lists `observation_evidence` as staged. |
| Deterministic inference | `app/engines/inference_bridge_adapter.py:116,177`; `inference/rule_engine.py:288` | Controller :284 | Yes; rules come from the cartridge (#531) | `inference_bridge_v2._default_rule` :243 is a zero-confidence placeholder |
| Graph-return intake, retraction, conflict | `app/services/graph_return_channel.py:273,482,930`; `retraction_wire.py`; `handlers.py:358`; `packet_router.py:688,1275,1765` | Live; flags off | Yes | None |
| Sweep and outcome feedback | `app/engines/sweep_handlers.py:330,421`; `enrichment_sweep.py:519` | Live; `l9_enrichment_sweep_enabled` off | Yes; targets are spec-declared fields | Depends on CEG `health-assess` |

### Material obstruction to the L9 reference case

Only two items block the L9 case. Everything else is neutral or inert.

1. **The provider and lookup layer** (company/contact only). It is not on the L9 path: the L9 proof runs with providers disabled.
2. **The KB resolver** (polymer-shaped). The L9 cartridge declares no KB. This is the existing N15 repair, not a new rewrite.

**No speculative neutrality rewrite is proposed.**

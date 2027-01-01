# Consumer qualification: the `l9-ops` path to an actual consumer

Mandate: continue L9 domain operationalization toward actual internal
intelligence consumption, on the merged PR #671 baseline (fixture cartridge
`l9-ops` 0.4.0). No new campaign, framework or machinery; no
publication, activation or flag change. `domains/plasticos` is
untouched; the vendored CEG pack is pinned by the contract tests
(0.11.0-proposed since increment 5; see the increment-5 section below).

## Highest-value existing consumer

The only consumer surface that exists today is the converge answer itself:
`handle_converge` → `field_evidence` + `fields` (response.v2), read by
whoever submitted the request. No Command Center or agent lane reads
`l9-ops` yet (census blocker 3 stands), so the highest-value work is making
that existing surface trustworthy for a consumer: correct targeting
guidance, proven cross-publication qualification, and explicit
contradiction/withdrawal behaviour. Nothing new was built to be consumed;
existing machinery was qualified and one receipt was aligned to it.

## Compatibility against the authoritative CEG pack

Unchanged and re-proven: `tests/contracts/test_l9_ops_cartridge.py` pins the
vendored pack digest, runs `check_compatibility` (verdict `pass`, 1 endpoint
checked), and asserts exactly `revision` + `packet_id` (with provenance
companions) are sync-eligible. All six 0.4.0 computed fields and the four
aggregates remain `evidenceonly` and are never sent. EIE-derived properties
stay out of CEG pending approval, as required.

## Producer scheduling, supersession, withdrawal

- **Scheduling.** No scheduler exists in this repository for the producer,
  and none was added: what runs the producer per Topology publication is an
  operator/Topology-lane decision (census blocker 4). What this increment
  qualifies is the contract that scheduler must honour: the producer is a
  pure function of the three lowered files, replay `--check` byte-clean.
- **Supersession (existing machinery, now qualified end-to-end).** When one
  request carries two observations of a field from two publications, the
  strictly later `observed_at` value is the premise and the earlier is
  reported `superseded` (`basis: observed_at`, candidates named). Derivations
  read only the current value, with lineage to its `source_ref`. Proven
  through the real converge path in
  `tests/unit/test_l9_ops_consumer_path.py`.
- **Withdrawal (existing machinery, refusal qualified).** A manifest with
  `withdrawals_emitted != 0` refuses the whole run — the producer never
  silently drops a retraction. The graph-association withdrawal lane
  (`relationship_withdrawal_wire`, N21, flag-gated) is a different surface
  (CEG edge facts) and is untouched; observation-premise withdrawal remains
  an operator contract, not built here.

## Contradiction detection and evidence targeting

- **Contradiction.** Equal-time disagreeing observations stay `conflicting`:
  no premise, no derivation from that field, `admitted: false`, candidates
  named in `field_evidence`. Undisputed fields still derive. This is the
  consumer-visible surfacing the census called increment-2 material; it
  already existed in `field_evidence` and is now pinned by test for
  `l9-ops`.
- **Evidence targeting / unlock ranking — verified against canonical EIE
  semantics, one divergence found and fixed.** Three unlock notions exist:
  (a) `rule_loader.score_unlock_potential` (direct rules × declared scoring
  weights — all zero for `l9-ops`, so it ranks nothing); (b) the canonical
  converge-time credit in `inference_bridge_adapter._condition_unlock_values`
  (sole-blocker: 1.0 per rule whose output is unknown, exactly one distinct
  condition field absent, present conditions holding; mirrored by
  `inference_bridge_v2._compute_unlock_values`); (c) the producer receipt's
  former distinct-field fixpoint count. Measured on the committed fixture,
  (c) diverged from (b) on 3 of 14 repositories
  (`provided_capability_kinds`: 4 distinct fields vs credit 6, because six
  rules read it). The receipt now reports the canonical credit (b) — still
  computed dependency-free from the pinned rule map — and names the distinct
  fields it could unlock as detail. Parity is asserted per-request against
  `_condition_unlock_values` in tests. Ranking changed on those 3
  repositories; no request byte changed.

## CI, telemetry, deployment evidence census

Authoritative taxonomy already exists in-repo
(`docs/campaigns/eie-domain-neutral-dogfood-12-04-26/EVIDENCE-SOURCES.md`):

| Source kind | Meaning | Producer into EIE today? |
|---|---|---|
| `l9.observed.topology` | Topology compiled record | Yes — this cartridge |
| `l9.declared.contract` | Versioned contract/registry declaration | No lowering |
| `l9.implemented.code` | Pinned code/config reference | Dogfood extractor only (tests) |
| `l9.configured.ci` | CI configuration pin — never execution evidence (C3) | Dogfood extractor only |
| `l9.executed.ci` | Completed successful check run on a frozen head | **No producer** |
| `l9.demonstrated.runtime` | Deployed-runtime witness | **None available offline** |

No telemetry or deployment source kind exists in this repository. The
frozen `l9-org-eie` predecessor already designed the consumer fields
(`ci_witness_revision` from `l9.executed.ci` only; `runtime_witness`) and
recorded why no rule derives its status: rules could not read
`source_kind`, compare two fields, or test absence. Two of those gaps are
now closed by existing machinery — premises carry qualified `source_kind`
(`evidence_classes`), and `value_from` field references exist behind
`L9_RULE_FIELD_REFERENCES_ENABLED` (default off, global). The third (no
absence test) stands by design: abstention is `unknown`, never a derived
value. A CI lowering is therefore *contract-supported but producer-blocked*:
it needs an executed-CI producer emitting `l9.executed.ci` observations and
a consumer decision; it is not built here, and no `value_from` rule is
qualified for `l9-ops` while the flag remains global and off.

## Measurable consumer value

- Unlock guidance now states the same number the engine itself computes at
  converge time (parity on 14/14 fixture requests; previously diverged on
  3/14). An agent planning the next Topology packet gets one consistent
  ranking from receipt and engine.
- Cross-publication behaviour is proven, not assumed: supersession picks
  the later publication with named lineage; contradiction withholds
  derivations and names both candidates; a withdrawal-emitting manifest
  refuses rather than silently producing stale counts.
- Zero provider calls preserved throughout (asserted through the real
  converge path); PlasticOS isolation unchanged (tenant narrowing #665).

## Remaining findings and irreducible Founder decisions

1. **Publish or not.** Cartridge `l9-ops` 0.4.0 still needs a named human
   reviewer + approval reference, and a named consumer, before publication
   under `domains/` (unchanged gate; approving releases nothing).
2. **CEG derived properties.** Whether CEG's pack ever declares properties
   for EIE-derived values remains CEG's decision; until then derived fields
   stay evidence-only.
3. **Producer scheduling + withdrawal contract.** Who runs
   `tools/l9_ops_observation_requests.py` per Topology publication, and how
   dropped edges/withdrawals are represented, is an operator/Topology-lane
   decision. The producer's refusal is the safe default until then.
4. **Executed-CI producer.** `l9.executed.ci` needs a producer (run id,
   conclusion, frozen-record digest) before any CI lowering can be
   qualified. Configuration (`l9.configured.ci`) must never be its evidence.
5. **`value_from` scope.** Field-reference rules are proven but behind a
   global flag. Binding `l9-ops` derivations to it needs a tenant-scoped
   decision analogous to #665; not taken here.

## Increment 3 (2026-12-31): CEG and Cursor-Governance as first operational consumers

Mandate: qualify CEG and Cursor-Governance as the first operational consumers
of EIE `l9-ops` intelligence, on the merged PR #673 baseline (`70d0e488`).
L9-Ops-MCP integration deferred by instruction. No new campaign, framework
or machinery; no flag change anywhere; no CEG graph writes of derived
properties; PlasticOS untouched.

### Reconciliation against the authoritative CEG pack

CEG `main` (`fe722b28`) carries `l9-ops` **0.10.0-proposed**; EIE vendored
0.7.0-proposed. The 0.7→0.10 delta is additive for EIE's purposes:
`RepositoryReference` node + `repository_references` direction (0.8.0),
fact currentness from stored edge evidence, withdrawn-aware scoring, and a
`sync_version` stale guard on synced nodes (0.10.0). Re-vendored byte-exact
(sha256 `48aac1da…c458`, CEG `fe722b28`); `check_compatibility` still
verdicts `pass` (1 endpoint checked), exactly `revision` + `packet_id` sync
in full mode, and the only newly not-produced property is `sync_version` —
row metadata the sender stamps from its durable intent, never a cartridge
field. Nothing was removed from the EIE mapping.

### CEG consumption path (qualified, EIE sender side)

The EIE→CEG seam already existed end to end and is now proven for `l9-ops`
in `tests/unit/test_l9_ops_ceg_consumer_path.py`:

- `sync_field_set.select` + `label` choose each full-mode field's value and
  provenance (`observed` from a consumer observation, `enriched` from an
  admitted derived value; absent stays absent — never a default).
- `packet_router.project_graph_sync_row` projects exactly the row CEG's
  pack declares; every evidence-only aggregate/computed field is excluded
  before projection, so derived intelligence cannot reach CEG.
- `_with_sync_version` stamps the durable intent version only when the
  endpoint declares `sync_version`, and never sends a data value of that
  name.
- **Withdrawal disposition:** refused, not emitted, for `l9-ops`. Joint
  retraction Half B (`withdrawn_fields`) requires `line_provenance:
  enriched` on the row; the `l9-ops` Repository node declares per-field
  provenance companions only, so `_split_withdrawal` refuses. Enabling
  withdrawal is a CEG pack + operator decision (declare `line_provenance`
  and enable CEG's `sync_enriched_withdrawal_enabled`), not sender work.

CEG-side admission of these exact row shapes is qualified in CEG's own
increment-3 test. Both engines' two-writer flags remain **off by default**;
flipping them is each operator's activation decision and was not done here.
Until then CEG refuses enriched rows whole (its
`test_unlive_contract_refusal` behaviour) — a safe default, not a defect.

### Cursor-Governance consumption path (qualified, CG side)

CG already consumes CEG `l9-ops` intelligence through bounded Gate SDK ports
(`planner_ceg.GateCegPort`, `topology_ceg.ask/dependents`) and qualifies CEG
readings as hypothesized claims in `strategic_reconcile` — never as
readiness rungs. EIE's `converge` is a registered Gate action
(`handlers.py`), so the same port pattern carries EIE intelligence without
new transport. CG's increment-3 adapter (`ops/autonomy/eie_intelligence.py`)
calls `converge` through a bounded port (tenant `l9-ops`, action `converge`
only), translates the response's `field_evidence` into reconcile claims
with lineage intact (conflicting fields yield no derivation claim; unknowns
stay unknown), and feeds them beside the existing CEG claims. No manual
transfer: the adapter is code on the existing seam, tested with a fake port.

### Producer scheduling and executed-CI (unchanged dispositions)

- **Scheduling:** still no scheduler runs the producer; the qualified
  contract is unchanged (pure function of the three lowered files,
  `--check` byte-clean on merged `main`). Who runs it per Topology
  publication remains an operator/Topology-lane decision.
- **Executed-CI:** contract-supported, producer-blocked (unchanged). No
  `l9.executed.ci` producer exists; configuration (`l9.configured.ci`) must
  never stand in for execution evidence. No `value_from` rule was qualified
  for `l9-ops` while `L9_RULE_FIELD_REFERENCES_ENABLED` remains global/off.

### Measurable utility

- One consistent row shape from EIE converge to CEG admission: observed and
  enriched values labelled, stale versions guarded, evidence-only fields
  structurally excluded (proven in both engines' test suites).
- CG investigation gains EIE's per-field evidence state (known /
  conflicting / unknown with candidates and lineage) as qualified claims,
  instead of re-deriving repository facts from prose or transcripts.
- Zero provider calls; PlasticOS isolation unchanged (tenant narrowing).

### Remaining Founder/operator decisions

1. Publish `l9-ops` (named reviewer + approval reference + named consumer).
2. CEG pack: declare `line_provenance` on Repository if EIE withdrawal of
   enriched values is wanted; approve any derived-property sync.
3. Enable two-writer flags in CEG (`sync_writer_scoped_line_delete_enabled`
   chain) and the EIE joint-retraction/conflict-marker flags — activation.
4. Producer scheduling per Topology publication.
5. Executed-CI producer; tenant-scoped `value_from`.

## Increment 5 (2026-12-31): closing remaining operationalization obligations

Mandate: close remaining EIE operationalization obligations within existing
grants — no new campaigns or frameworks, no unauthorized publication or
activation, zero paid calls, PlasticOS preserved. Three independently
qualified PRs: CEG #978 (pack 0.11.0), this EIE PR, and an Ops PR
(feed sidecar + health fix). Operator/Founder decisions are consolidated in
`OPERATOR-DECISIONS-2026-12-31.md`.

### Withdrawal resolved by declaration (flags still off)

CEG pack `l9-ops` **0.11.0-proposed** (CEG PR #978, squash `000572e2`)
declares `line_provenance: enum[observed, enriched]` on Repository — the
one semantic change. EIE re-vendored the bytes exactly (sha256
`6de3e3ee…8df02df`); `check_compatibility` still verdicts `pass`, exactly
`revision` + `packet_id` sync, and the not-produced list gains only
`line_provenance` (row metadata, never a cartridge field). EIE's sender
still refuses withdrawals for `l9-ops` today: the cartridge contract's row
schema does not declare the marker, so `_split_withdrawal`'s Half B
precondition cannot hold — adopting the marker in the contract is a
reviewer decision. Every withdrawal flag stays **off** in both engines
(EIE `l9_graph_retraction_enabled`; CEG writer-scoped/precedence chain);
declaration alone changed no runtime behavior, and the Topology producer
still refuses any manifest with `withdrawals_emitted != 0`.

### Executed-CI producer qualified (field adoption pending)

`tools/l9_ops_executed_ci_observations.py` validates frozen run records
against lane E2's contract (digest over the canonical record, workflow
repository pinned, `conclusion == success`, `head_sha` pinned) and emits
`l9.executed.ci` observations. `l9.configured.ci` records are refused
whole — configuration is never execution. The `l9-ops` cartridge declares
no CI field, so this qualifies the producer only; adopting a field is a
Founder/reviewer decision (see OPERATOR-DECISIONS).

### Live consumption acceptance

`tests/integration/test_l9_ops_live_converge.py` posts the deterministic
producer's request to a live EIE (`/v1/converge`) when
`EIE_LIVE_BASE_URL`/`EIE_LIVE_API_KEY`/`L9_OPS_LIVE_EVIDENCE_DIR` are
supplied, and asserts the v2 `field_evidence` shape. It skips — never
fails — without the environment, like the existing live CEG contract test.
No live run was performed in this increment.

### Remaining irreducible decisions

Cartridge publication (named reviewer + approval reference + named
consumer), Gate reader provisioning, producer scheduling per Topology
publication, two-writer flag enablement in both engines, executed-CI field
adoption, and tenant-scoped `value_from`. Nothing was published, activated,
or flag-flipped.

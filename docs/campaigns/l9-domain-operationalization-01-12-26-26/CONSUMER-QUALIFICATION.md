# Consumer qualification: the `l9-ops` path to an actual consumer

Mandate: continue L9 domain operationalization toward actual internal
intelligence consumption, on the merged PR #671 baseline (fixture cartridge
`l9-ops` 0.4.0, `a846bb5f`). No new campaign, framework or machinery; no
publication, activation or flag change. `domains/plasticos` and `app/` are
untouched; the vendored CEG pack (`0.7.0-proposed`,
`ff4e01de…031c`) is unchanged and re-verified by the existing contract tests.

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

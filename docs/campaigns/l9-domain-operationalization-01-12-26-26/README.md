# L9-DOMAIN-OPERATIONALIZATION-01 (EIE record)

## Authority

Operator mission of 2026-12-26: commission L9, the Quantum-L9 engineering
organization, as a second operational domain of CEG and EIE beside PlasticOS.

This is a new mission. It does not reopen the domain-neutral dogfood of
December 4 to 8 ([`../eie-domain-neutral-dogfood-12-04-26/`](../eie-domain-neutral-dogfood-12-04-26/)).
That campaign's [closeout](../eie-domain-neutral-dogfood-12-04-26/CLOSEOUT.md)
stands, and its fixture cartridge `tests/fixtures/cartridges/l9-org-eie` is
unchanged. A test pins its bytes.

The CEG record is `docs/campaigns/l9-domain-operationalization-01-12-26-26/` in
`Quantum-L9/Cognitive.Engine.Graphs`, branch `claude/gallant-goodall-ptbv66`.
Its slice-1 evidence was read at commit `da3b8dbff39da86a604e337f731772102dd494fd`
and its `l9-ops` pack first at `78244782693e9ef059c601e87e7942cfc3b1b777`
(`0.3.0-proposed`, then unmerged). The pack is now vendored from CEG `main` at
`b78f7cee577c492b5a54c392c18de34b78389b3c` (`0.7.0-proposed`); see the two
updates below.

## Slice 2: an `l9-ops` cartridge fed by deterministic observations

| Piece | File |
|---|---|
| Fixture cartridge `l9-ops` 0.3.0 | [`tests/fixtures/cartridges/l9-ops/spec.yaml`](../../../tests/fixtures/cartridges/l9-ops/spec.yaml) |
| Term mapping to CEG's pack | [`tests/fixtures/cartridges/l9-ops/MAPPING.md`](../../../tests/fixtures/cartridges/l9-ops/MAPPING.md) |
| CEG `l9-ops` pack, vendored read-only | [`tests/fixtures/ceg/l9-ops.spec.yaml`](../../../tests/fixtures/ceg/l9-ops.spec.yaml) |
| Producer | [`tools/l9_ops_observation_requests.py`](../../../tools/l9_ops_observation_requests.py) |
| Real run: counts and digests | [`REAL-RUN.md`](REAL-RUN.md) |
| Run of the same shape, identifiers replaced | [`tests/fixtures/l9_ops_topology/`](../../../tests/fixtures/l9_ops_topology/) |
| Cartridge contract tests | [`tests/contracts/test_l9_ops_cartridge.py`](../../../tests/contracts/test_l9_ops_cartridge.py) |
| Producer and converge tests | [`tests/unit/test_l9_ops_observation_requests.py`](../../../tests/unit/test_l9_ops_observation_requests.py) |

Replay:

```bash
python tools/l9_ops_observation_requests.py \
  --evidence tests/fixtures/l9_ops_topology/inputs \
  --out tests/fixtures/l9_ops_topology --check
```

No file under `app/` changed. `domains/plasticos` is unchanged.

## What the real run holds

Source: the 13 accepted Topology Packets published by run 51874236416 at
2026-12-26T00:58:23Z, as CEG's slice 1 lowered them (14 repositories, 57
capabilities, 57 `PROVIDES`, 5 `DEPENDS_ON`).

- 14 converge requests v2.1, one per repository, keyed `repo:<owner>/<name>`.
- 54 observations, every one `l9.observed.topology`, with `observed_at` the
  publication time and a stated confidence (1.0 for the packet's own row facts,
  0.9 for the aggregates; the basis is in the producer's docstring).
- `revision` and `packet_id` are stated for all 14. Capability count and kinds
  are stated for 11. Dependency and dependent counts are stated for 2: the only
  repository-to-repository dependencies the packets carry are between
  `l9-constellation-topology` and `l9-meta-injector`.
- Through the existing converge path with `L9_OBSERVATION_PREMISES_ENABLED` on:
  0 provider calls, 0 tokens, 54 fields `observed`, 13 `inferred` by the two
  declared rules (11 `provides_capabilities`, 2 `has_observed_dependents`), 45
  `unknown` with reason `no_evidence`. Every inferred value names its rule, rule
  version and its premise's `source_ref`, and its confidence is bounded by the
  premise.

## What this slice proves

- The existing cartridge mechanisms admit a second, non-commercial domain with
  no engine change: the reader, the native validator, the cartridge contract
  CLI, request v2.1 observations, `evidence_classes`, and the rule engine.
- Real organizational evidence reaches EIE deterministically and replays byte
  for byte, with packet-level provenance on every value.
- With the flag on, EIE qualifies and derives from that evidence without a
  provider, and leaves what no source states as `unknown`.

## What it does not prove

- **Nothing is published.** The cartridge is a test fixture. `domains/` holds no
  `l9-ops`. Publication needs a named human reviewer and an approval reference
  ([`docs/runbooks/native-domain-publication.md`](../../runbooks/native-domain-publication.md)).
- **Nothing is deployed, and no production flag changed.**
  `L9_OBSERVATION_PREMISES_ENABLED` is off by default. With it off, the same
  request still plans one provider pass; a test asserts that.
- **Graph sync to CEG is not exercised live.** The sync declaration passes
  `eie-ceg-sync/v2` against CEG's pack, and `revision` and `packet_id` are now
  eligible to sync labelled `observed` (see the update below). No row has been
  sent to a CEG.
- **No new intelligence.** The two rules restate an observed count as a boolean.
  They are a proof that the path derives with lineage, not a finding about L9.
  No readiness, risk or dependency verdict is derived, because no evidence
  supports one.
- **No continuous feed.** The producer ran once, on one publication. Nothing
  schedules it, and nothing retracts a value when a later packet drops an edge.
- **No downstream consumer** reads these answers yet.

## Open decisions

| Decision | Owner |
|---|---|
| Whether CEG's `l9-ops` pack declares properties for EIE-derived values (the counts, the kinds, the two booleans). Until then EIE can add no value the lowering does not already write. The `_provenance` companions for `revision` and `packet_id` are decided: CEG `0.5.0-proposed` declares them. | CEG pack owner |
| Running a live sync of `l9-ops` rows to a CEG: `CONVERGE_GRAPH_SYNC_ENABLED` (pinned false in production) for the tenant. | Operator |
| Reviewer and approval reference to publish `l9-ops` under `domains/`. | Operator |
| Turning on `L9_OBSERVATION_PREMISES_ENABLED` for the `l9-ops` tenant in any deployed environment. | Operator |
| What runs the producer on each Topology publication, and how a dropped edge is withdrawn. | Operator, with Topology and CEG |

## Update: provenance companions (cartridge 0.2.0, CEG pack 0.5.0-proposed)

What changed, in fixtures, tests, the producer's receipt text and docs only. No
file under `app/` changed, and `domains/plasticos` is unchanged.

- The vendored CEG pack is CEG `main`'s `0.5.0-proposed`, byte for byte. Since
  `0.3.0` it added the Strategic Plan types (`0.4.0`; not mapped here, another
  writer's) and `revision_provenance` and `packet_id_provenance` on Repository
  (`0.5.0`).
- The cartridge is 0.2.0 and declares the same two companions.
  `check_compatibility` passes, and exactly `revision` and `packet_id` are in
  full mode.
- `syncobserved` stays at its default (true). The earlier plan to set it false
  is withdrawn; [MAPPING.md](../../../tests/fixtures/cartridges/l9-ops/MAPPING.md)
  "Sync" says why.
- The producer was re-run, not hand-edited. `requests.jsonl` changed only in the
  cartridge version each request pins (0.1.0 to 0.2.0); the 54 observations are
  identical. The receipt's "A graph write" line was false and is corrected in
  the tool.

What is now eligible to sync: for each of the 14 real requests, the field set
the existing converge path builds projects onto the declared row as
`repository_id`, `revision`, `revision_provenance: observed`, `packet_id` and
`packet_id_provenance: observed`, and nothing else. A test asserts this through
`handle_converge` and `project_graph_sync_row`.

What is still not sent, and not exercised:

- The four aggregates and the two computed fields are never on the row. They are
  not CEG properties.
- No live sync to CEG has been run. The tests stub the Gate router.
- `CONVERGE_GRAPH_SYNC_ENABLED` is pinned false in production
  ([`.l9/deployment.yaml`](../../../.l9/deployment.yaml)), and
  `L9_OBSERVATION_PREMISES_ENABLED` is off by default. Turning either on for
  `l9-ops` is an operator decision. Nothing is published or deployed.

## Update 2026-12-30: cartridge 0.3.0, ready for review

- The vendored CEG pack is `0.7.0-proposed`. Between `0.5.0` and `0.7.0` only the Strategic Plan nodes
  changed; Repository, and so the sync declaration, did not.
- The cartridge's terms and rules are those of 0.2.0. Only its version and description changed, so that
  the published bytes do not call themselves a test fixture.
- The producer was re-run. `requests.jsonl` changed only in the cartridge version.
- [CARTRIDGE-REVIEW-0.3.0.md](CARTRIDGE-REVIEW-0.3.0.md) holds the digest to approve and the order of
  release.
- Two open decisions above are answered. Observation premises go on for `l9-ops` only, through
  `L9_OBSERVATION_PREMISES_TENANTS` (#665): the flag alone would end PlasticOS research. The graph write
  stays off for `l9-ops`: it would repeat what CEG's own feed writes.

## Update 2026-12-30: interoperation proven, no publication

- **Proof in an isolated stand.** EIE 3.2.0 and CEG 2.6.2 as released, over the same 13 packets. The 14 requests
  through EIE's packet ingress with observation premises on: 0 provider calls, 54 observed, 13 inferred, 45
  unknown. With premises off: 14 provider calls. For each of the three capability kinds both name the same
  repositories, and the revision and packet are equal for all 11 repositories CEG returned. Unsigned requests,
  a made-up reviewer, not a live result.
- **The cartridge is not put up for approval now.** Nobody asks EIE for `l9-ops`, it finds nothing new, and CEG
  gains nothing from it. It is published when a consumer needs it.
- **Never turn `L9_OBSERVATION_PREMISES_ENABLED` on without `L9_OBSERVATION_PREMISES_TENANTS`.** Alone it ends
  PlasticOS research, because Odoo's requests carry observations (#665).

## Update 2026-12-31: EIE intelligence census, cartridge 0.4.0 (fixture only)

- [EIE-INTELLIGENCE-CENSUS.md](EIE-INTELLIGENCE-CENSUS.md) ranks the internal-evidence
  opportunities, names the authoritative producers (Topology today; CI, telemetry, state,
  memory and deployment have no lowering into EIE yet), and records which EIE machinery was
  unconsumed by `l9-ops` — notably unlock-ranked missing-field targeting, which steered
  provider prompts but had no consumer surface for this tenant.
- The fixture cartridge is 0.4.0. Six computed fields are added, all `evidenceonly`, all
  derived only from present premises, none able to derive `false`:
  `has_observed_dependencies`, per-kind surface flags for `command`, `http-route` and
  `library-export`, `has_multi_kind_capability_surface`, and the chained
  `is_dependency_integration_point`. The sync row is unchanged: the new fields are not CEG
  properties and are never sent. [CARTRIDGE-REVIEW-0.4.0.md](CARTRIDGE-REVIEW-0.4.0.md) holds
  the new digest; the 0.3.0 packet stands in history.
- The producer was re-run, not hand-edited. The synthetic run now carries 14 targets per
  request; its receipt gains a missing-evidence section ranking each repository's unstated
  premises by the derivations they would unlock. On the synthetic evidence the derivations
  are 33 inferred (was 13), 0 provider calls, every unstated slot unknown with reason
  `no_evidence` — asserted through the real converge path in
  `tests/unit/test_l9_ops_observation_requests.py`.
- Nothing is published, deployed or enabled by this update. `domains/plasticos` and `app/`
  are unchanged. The open decisions above stand, with one sharpened: publication now waits
  on a named consumer for these qualified answers, not only on a reviewer.

## Update 2026-12-31: consumer qualification (increment 2, fixture only)

- [CONSUMER-QUALIFICATION.md](CONSUMER-QUALIFICATION.md) qualifies the existing
  consumer surface on the merged #671 baseline: cross-publication supersession,
  equal-time contradiction surfacing, and withdrawal-manifest refusal, all
  through the real converge path (`tests/unit/test_l9_ops_consumer_path.py`).
- Unlock verification found one divergence: the producer receipt ranked by
  distinct-field count while EIE's canonical credit counts solely-blocked
  rules (divergent on 3 of 14 fixture repositories). The receipt now reports
  the canonical credit, with per-request parity asserted against
  `_condition_unlock_values`. No request byte changed.
- CI/telemetry/deployment census: the dogfood source-kind taxonomy exists
  (`l9.executed.ci`, `l9.demonstrated.runtime`), but no executed-CI or runtime
  producer does; those lowerings stay producer-blocked. Nothing is published,
  deployed or enabled. `domains/plasticos` and `app/` are unchanged.

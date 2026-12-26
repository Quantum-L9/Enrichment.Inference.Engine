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
and its `l9-ops` pack at `78244782693e9ef059c601e87e7942cfc3b1b777`. Neither is
merged to CEG `main` yet.

## Slice 2: an `l9-ops` cartridge fed by deterministic observations

| Piece | File |
|---|---|
| Fixture cartridge `l9-ops` 0.1.0 | [`tests/fixtures/cartridges/l9-ops/spec.yaml`](../../../tests/fixtures/cartridges/l9-ops/spec.yaml) |
| Term mapping to CEG's pack | [`tests/fixtures/cartridges/l9-ops/MAPPING.md`](../../../tests/fixtures/cartridges/l9-ops/MAPPING.md) |
| CEG `l9-ops` pack, vendored read-only | [`tests/fixtures/ceg/l9-ops.spec.yaml`](../../../tests/fixtures/ceg/l9-ops.spec.yaml) |
| Producer | [`tools/l9_ops_observation_requests.py`](../../../tools/l9_ops_observation_requests.py) |
| CEG slice-1 evidence, copied verbatim | [`slice-2/inputs/`](slice-2/inputs/) |
| Real run: 14 requests and the receipt | [`slice-2/requests.jsonl`](slice-2/requests.jsonl), [`slice-2/RECEIPT.md`](slice-2/RECEIPT.md) |
| Cartridge contract tests | [`tests/contracts/test_l9_ops_cartridge.py`](../../../tests/contracts/test_l9_ops_cartridge.py) |
| Producer and converge tests | [`tests/unit/test_l9_ops_observation_requests.py`](../../../tests/unit/test_l9_ops_observation_requests.py) |

Replay:

```bash
python tools/l9_ops_observation_requests.py \
  --evidence docs/campaigns/l9-domain-operationalization-01-12-26-26/slice-2/inputs \
  --out docs/campaigns/l9-domain-operationalization-01-12-26-26/slice-2 --check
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
- **Graph sync to CEG is not exercised live, and would send nothing.** The sync
  declaration passes `eie-ceg-sync/v2` against CEG's pack, but its fields are in
  legacy mode, which never sends an observed value. See MAPPING.md "Sync".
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
| Whether CEG's `l9-ops` pack declares properties for EIE-derived values, or `_provenance` companions for `revision` and `packet_id` (then with `syncobserved: false` here). Until then EIE adds nothing to the graph. | CEG pack owner |
| Reviewer and approval reference to publish `l9-ops` under `domains/`. | Operator |
| Turning on `L9_OBSERVATION_PREMISES_ENABLED` for the `l9-ops` tenant in any deployed environment. | Operator |
| What runs the producer on each Topology publication, and how a dropped edge is withdrawn. | Operator, with Topology and CEG |

# ADR-013: `capacity_tons_month` is US short tons per month

**Status:** Accepted
**Date:** 2026-12-19
**Decision owner:** operator (decisions of 2026-12-19, business-constellation audit of the same date)
**Supersedes:** the metric-tonne unit of 2026-11-13 (`unit: t/month`, PlasticOS 0.6.0 to 0.6.3)
**Counterparts:** Cognitive.Engine.Graphs ADR-113; IB-Odoo_19 ADR-012 amendment (e)

## Context

Three repositories read and write the facility property `capacity_tons_month` and did not agree
on its unit.

- EIE declared `unit: t/month`, the metric tonne, from PlasticOS 0.6.0.
- CEG stated no unit and compares the property with a request's `volume_tons` unconverted.
- Odoo stores capacity in pounds per month and sends `pounds / 2000` to the graph, a US short ton.

EIE converts no units. It writes an admitted value to CEG as it stands
(`app/engines/packet_router.py` `project_graph_sync_row`), compares observation units as exact
strings (`app/engines/observation_premises.py`), and reads an unlabelled request entity value as
a fact in the declared unit (`app/engines/convergence_controller.py`). So the unit the cartridge
declares is the unit of the graph property. A value EIE supplied as 100 metric tonnes reached
Odoo as 220462 lb and returned to the graph as 110.231 under the same name.

## Decision

1. `capacity_tons_month` is **US short tons (2000 lb) per month**. The cartridge declares
   `unit: short_ton/month`. That string is the one Odoo sends on an observation and the one
   CEG's pack declares; EIE compares it exactly.
2. `tier-1-high-capacity` keeps the threshold `416.67`, which now means **5000 short tons per
   year / 12**. In real capacity the bar is about 9.3 % lower than the 5000 metric tonnes it
   stood for before.
3. The change is published as PlasticOS **0.6.4**
   (`domains/plasticos/revisions/05a57812981b3386e8c476247976c985fab42eeef7afec9ad4efb70b9f3bc42d/`),
   chained on 0.6.3 (`55e337c9…`). A retained version is never rebound to new bytes.

## Consequences

- A consumer that pins the cartridge moves its pin with this publication: converge v2 refuses a
  stale pin as `cartridge_pin_mismatch`.
- `tests/contracts/test_plasticos_capacity_unit.py` locks the declared unit, the published
  revision, the threshold, and agreement with the pinned CEG pack.
- `tests/fixtures/ceg/plasticos.pair.json` is regenerated for 0.6.4 against the CEG revision EIE
  pins today (`tests/contracts/ceg_revision.py`, pack 1.6.0, which states no unit). The rule set
  `eie-ceg-sync/v2` compares typed shapes, not units, and still passes.

## Follow-ups

- **Move the CEG pin once CEG's ADR-113 change is on its main.** `CEG_REVISION`, the snapshot
  `tests/fixtures/ceg/plasticos.spec.yaml`, its provenance and the pair record then move to that
  revision (pack 1.6.1). The contract test already requires the unit to match once the pinned
  pack is no longer 1.6.0. The pin cannot move earlier: CI checks CEG out at that revision, and
  a pull-request commit does not survive a squash merge.
- **The provider prompt does not carry the unit.** `app/services/prompt_builder.py` renders a
  target as `name (type)`. The target schema it receives holds typed shapes only, so showing
  `short_ton/month` to the provider needs the declared units passed through the enrichment
  orchestrator. Until then a provider may answer in metric tonnes.
- **Unit drift between the two packs cannot fail the pair check.** Units are outside the typed
  row contract by design (`app/engines/spec_types.py`). The contract test above is the guard.

## Not changed

- No engine code. EIE still converts nothing.
- Revisions 0.4.0 to 0.6.3 stay as published. `tests/contracts/test_plasticos_0_6_0_candidate.py`
  reads the pinned 0.6.0 bytes and still asserts `t/month` for that revision.
- Capacities EIE wrote to a graph under 0.6.0 to 0.6.3 are metric tonnes. They are not rewritten
  here; CEG ADR-113 carries the read-only query that counts them.

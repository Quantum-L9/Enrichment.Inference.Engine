# L10 — interoperability on by default, and the per-request graph-only toggle

Status: design, 2026-12-01. Implements M-L10-GO requirements (1) and (2)
([`../DECISIONS.md`](../DECISIONS.md)).

## (1) Settings that gate the EIE ↔ CEG path

Read from `app/core/config.py` on `main` `2be0d2c`.

| Setting | Default today | Gates | Default-on plan | Fails closed, not silently, when a peer is absent |
|---|---|---|---|---|
| `converge_graph_sync_enabled` (l.134) | `True` | the converge graph leg | already on | Graph leg is detached from the answer; a sync Gate or CEG does not acknowledge stays pending and is retried (L5-D classifies refusals). Missing endpoint contract logs `graph_sync_skipped_no_contract`. Gap: no readiness signal when `GATE_URL` is unset; lane L10-g adds one. |
| `line_provenance` stamping (L5-A2) | no setting: on wherever the domain spec declares it | row stamping | on by declaration | CEG refuses rows it cannot accept (`line_provenance_*` reasons), classified by L5-D as refused, logged with the reason. |
| `l9.ceg.sync-ack/v1` handling (L5-D) | no setting: on whenever CEG sends `ack_schema` | ack classification | on | An older CEG without `ack_schema` is classified as before. |
| Graph-only / extension send (L10-a, L10-b) | new, no global setting proposed | sending graph-only and extension values | on by declaration (`graphonly: true`) and by the request toggle | Extension keys are sent only when the deployed CEG declares it accepts them (contract version in the CEG ack or pack). Until then, admitted extension values are not dropped: they stay pending in EIE's durable graph-sync record for that entity, the run logs `graph_sync_extension_unsupported`, and they are delivered by the next sync after CEG declares support (lane L10-b owns the retention and replay). No loss policy is approved. |
| `observed_association_send_enabled` (l.126) | `False` | sending `observed_association` on relationship rows | CEG merged acceptance of the key in #422 (2026-11-08; M-Q-L10-1), so default-on is safe against any CEG at or after #422. A bad key refuses the whole relationship batch on CEG, so EIE must send it only with exactly one `observedfrom` entry and `assertion_status: observed` (as the producer does today). Proposed: default on in a small lane once the deployed CEG version is confirmed ≥ #422; CEG then turns `observed_association_required` on before production | CEG refuses a malformed batch loudly (refused, classified by L5-D); against a CEG older than #422 the unknown key refuses the batch, so the deployed-version check is the precondition |
| `gate_registration_enabled` (l.92) | `True` | runtime registration with Gate | conflicts with Gate's request for `false` in staging and prod ([`infra-signing.md`](infra-signing.md)) | Registration failure already degrades readiness. |

Deployment needs for default-on: `GATE_URL` set in every environment where the
graph leg runs; CEG deployed with the L-L5 pack and the writer map
(`enrichment-engine` → `enriched`); for extensions, CEG's frozen extension
shape deployed before EIE sends it.

## (2) Per-request graph-only toggle (cost)

Proposed key on `converge` (v1 body and v2 request, generic, CRM-agnostic):
`graph_only_targets: bool`. The master aligns the name with the Odoo CTO, who
adds the System-Admin setting in the PlasticOS tile.

Semantics (operator):

- OFF (and absent, pending the operator's confirmation of the default):
  enrichment runs on CRM fields, observed and inferred. The planner excludes
  every target whose declaration carries `graphonly: true`, so no research or
  inference budget is spent whose only purpose is a graph-only field; no
  graph-only or extension values are sent for that run. CRM-mapped fields
  still sync to CEG as today.
- ON: graph-only targets are included in planning and, when admitted, sent as
  `enriched` (L10-a / L10-b).

The response to the CRM is unchanged in both cases (contract v1: response
fields ⊆ request schema).

## Cost attribution per run

Today each pass records `tokens_used` (`app/engines/convergence_controller.py`
~512, ~554) and the response carries the total (`schemas.py` ~298, ~336).
Proposal (lane L10-e): record on the run's durable result and in the response
metadata the toggle value and a split of tokens by target set:
`tokens_crm_targets`, `tokens_graph_only_targets`. A pass's tokens are
attributed by the target set the pass was planned for; a pass that mixes both
splits in proportion to the targets it carried, and the record says so
(`attribution: "proportional"`). Exact per-field attribution is not available
from the provider calls (UNKNOWN), so the proportional rule is stated, not
hidden.

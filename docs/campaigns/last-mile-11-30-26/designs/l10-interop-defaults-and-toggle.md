# L10 — interoperability on by default, and the per-request graph-only toggle

Status: design, 2026-12-01. Implements M-L10-GO requirements (1) and (2)
([`../DECISIONS.md`](../DECISIONS.md)).

## (1) Settings that gate the EIE ↔ CEG path

Read from `app/core/config.py` on `main` `2be0d2c`.

| Setting | Default today | Gates | Default-on plan | Fails closed, not silently, when a peer is absent |
|---|---|---|---|---|
| `converge_graph_sync_enabled` (l.134) | `True` | the converge graph leg | already on | Graph leg is detached from the answer; a sync Gate or CEG does not acknowledge stays pending and is retried (L5-D classifies refusals). Missing endpoint contract logs `graph_sync_skipped_no_contract`. Readiness when `GATE_URL` is unset: closed by lane L10-g (audit row A1 below). |
| `line_provenance` stamping (L5-A2) | no setting: on wherever the domain spec declares it | row stamping | on by declaration | CEG refuses rows it cannot accept (`line_provenance_*` reasons), classified by L5-D as refused, logged with the reason. |
| `l9.ceg.sync-ack/v1` handling (L5-D) | no setting: on whenever CEG sends `ack_schema` | ack classification | on | An older CEG without `ack_schema` is classified as before. |
| Graph-only / extension send (L10-a, L10-b) | new, no global setting proposed | sending graph-only and extension values | on by declaration (`graphonly: true`) and by the request toggle | Extension keys are sent only when the deployed CEG declares it accepts them (contract version in the CEG ack or pack). Until then, admitted extension values are not dropped: they stay pending in EIE's durable graph-sync record for that entity, the run logs `graph_sync_extension_unsupported`, and they are delivered by the next sync after CEG declares support (lane L10-b owns the retention and replay). No loss policy is approved. |
| `observed_association_send_enabled` (l.126) | `False` | sending `observed_association` on relationship rows | CEG merged acceptance of the key in #422 (2026-11-08; M-Q-L10-1), so default-on is safe against any CEG at or after #422. A bad key refuses the whole relationship batch on CEG, so EIE must send it only with exactly one `observedfrom` entry and `assertion_status: observed` (as the producer does today). Proposed: default on in a small lane once the deployed CEG version is confirmed ≥ #422; CEG then turns `observed_association_required` on before production | CEG refuses a malformed batch loudly (refused, classified by L5-D); against a CEG older than #422 the unknown key refuses the batch, so the deployed-version check is the precondition |
| `gate_registration_enabled` (l.92) | `True` | runtime registration with Gate | conflicts with Gate's request for `false` in staging and prod ([`infra-signing.md`](infra-signing.md)) | Registration failure already degrades readiness. |

Deployment needs for default-on: `GATE_URL` set in every environment where the
graph leg runs; CEG deployed with the L-L5 pack and the writer map
(`enrichment-engine` → `enriched`); for extensions, CEG's frozen extension
shape deployed before EIE sends it.

### Default-on audit (lane L10-g, H8; `main` `22fe0b81`)

Every EIE ↔ CEG interoperability setting or behaviour that is on by default,
with its value and owner. **Owner** decides the default; the lane named in
brackets owns the code. A setting that defaults off is listed only where this
design proposes turning it on.

| # | Setting or behaviour | Default on `main` `22fe0b81` | Owner | Without the peer, or misconfigured |
|---|---|---|---|---|
| A1 | `converge_graph_sync_enabled` (`app/core/config.py:139`) | `True` | EIE (L5 graph leg); the operator may set it `false` per environment | A sync Gate or CEG does not acknowledge stays pending and is retried (L5-D). **L10-g:** with `GATE_URL` unset or blank, readiness answers 503 (`readiness_graph_leg_unsendable`, `reason=graph_leg_enabled_gate_url_unset`, `app/main.py` `_graph_leg_unsendable`) instead of starting Ready with a leg that cannot send. |
| A2 | `gate_url` (`app/core/config.py:81`) | `http://localhost:8080`, a placeholder | Operator: `GATE_URL` must be set wherever the graph leg runs | The placeholder is never treated as configured: readiness checks whether the environment provided `GATE_URL`, not the value (A1). |
| A3 | `gate_registration_enabled` (`app/core/config.py:92`) | `True` | **Master**: conflicts with Gate's request for `false` in staging and prod ([`infra-signing.md`](infra-signing.md)) | A failed or unattempted registration answers 503 (EIE-212-F003). With registration `false`, readiness no longer hides a missing `GATE_URL` (A1). |
| A4 | `l9_gate_reregistration_interval_seconds` (`app/core/config.py:100`) | `300.0` (the loop runs while registration is on) | EIE | Each failed cycle feeds readiness; never raises into the process. |
| A5 | `l9_graph_sync_deferred_max_count` / `_max_age_days` (`app/core/config.py:149-150`) | `10000` / `30.0` | EIE (L5-D) | Bounds the deferred-intent backlog while CEG refuses or is absent. |
| A6 | `line_provenance` stamping (L5-A2) | No setting: on wherever the domain spec declares it | Domain pack owner (declaration); EIE (L5-A2) | CEG refuses rows it cannot accept (`line_provenance_*`), classified by L5-D. |
| A7 | Echoed request lines never sent as EIE's (L5-C-F1, `handlers._without_echoed_lines`) | No setting: on for every two-writer row | EIE (L5-C-F1) | Peer-independent. |
| A8 | Echo guard and companion state (L10-c4, `sync_field_set.apply_echo_guard`, `record_companion_state`) | No setting: on for every guarded row | EIE (L10-c4) | Peer-independent; an unreadable settled history sends the full field set. |
| A9 | `l9.ceg.sync-ack/v1` classification (L5-D) | No setting: on whenever CEG sends `ack_schema` | EIE (L5-D) | An older CEG without `ack_schema` is classified as before. |
| A10 | Extension keys (L10-b, L10-b2) | On, gated twice: the run's `graph_only_targets` toggle is ON, and CEG's A2 `ack_extensions` has been seen for the tenant (`packet_router._extensions_supported`) | EIE (L10-b, L10-b2); CEG addendum A2 | Until CEG support is seen, values stay pending in the durable intent (never lost). An unreadable history holds them (`eie:extension_held`). |
| A11 | `graph-inference-result` ingress (advertised, `app/main.py:230`) | Always advertised | EIE | Gate refuses a registration naming an action it has no owner for (GATE-OWN-01); this action is owned. |

Settings that are **not** default on, for completeness: the per-request
`graph_only_targets` toggle (absent = OFF; the default is the operator's, see
(2)); `observed_association_send_enabled` (`app/core/config.py:131`, `False`,
owner the master: default-on only once the deployed CEG is confirmed at or
after #422); `l9_enrichment_sweep_enabled` (`False`, not an EIE ↔ CEG path).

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

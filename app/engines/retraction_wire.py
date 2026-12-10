"""Joint retraction v1 wire names (lane N17; operator decision D15 v1).

Every name EIE reads from a Half A retraction (CEG -> EIE) or writes on a Half B
withdrawal (EIE -> CEG) is defined here and nowhere else; code and tests import
these constants. Source: CEG M2-L3 (Cognitive.Engine.Graphs PR #660), relayed by
the CTO as W1-W4 and recorded in
docs/campaigns/eie-capability-realization-ii-12-03-26/lanes/N17_RETRACTION_EMITTER.md §2.

None of them is read or written while ``L9_GRAPH_RETRACTION_ENABLED`` is off.
"""

from __future__ import annotations

from typing import Final

# ── W1, Half A: a graph-inference-result output that retracts (CEG -> EIE) ──

#: The member naming the output's operation; absent means assert, as before.
OP: Final = "op"
#: The operation of a retraction.
OP_RETRACT: Final = "retract"
#: The wire key of the accepted emission being withdrawn.
RETRACTS_KEY: Final = "retracts_key"
#: Why CEG retracts; any other value is refused (CEG never sends one).
REASON: Final = "reason"
RETRACTION_REASONS: Final = frozenset({"premise_superseded", "rule_revision_changed"})
#: ``RETRACTS_KEY`` names the wire key CEG sent the asserting emission under: that
#: packet's header ``idempotency_key``, which EIE already records as the target's
#: ``producer_key`` (CEG ``engine/feedback/graph_inference_trigger.py`` at
#: ``baf8c42``). It is not a member of an assert output, so the intake records the
#: packet's key as each target's finding key (N17b).

# ── W2, Half B: the node sync row's withdrawal member (EIE -> CEG) ──

#: Row-level list of bare field names whose enriched value CEG removes. Every
#: name declares ``<field>_provenance``, and only an enriched writer's row
#: (``line_provenance: enriched``) carries it.
WITHDRAWN_FIELDS: Final = "withdrawn_fields"

# ── W3, the ack: whole-row refusals and the per-field withdrawals block ──

REFUSED_FIELD_NOT_GOVERNED: Final = "withdrawal_field_not_governed"
REFUSED_REQUIRES_ENRICHED_ROW: Final = "withdrawal_requires_enriched_row"
#: Top-level ack member reporting each field's withdrawal.
ACK_WITHDRAWALS: Final = "withdrawals"
ACK_WITHDRAWN: Final = "withdrawn"
ACK_NOT_APPLICABLE_OBSERVED: Final = "not_applicable_observed"
#: A ``rows`` entry for a field the withdrawal left untouched.
ROW_OUTCOME_NOT_APPLICABLE: Final = "not_applicable"
REASON_NOT_APPLICABLE_OBSERVED: Final = "withdrawal_not_applicable_observed"

# ── W4, version: a withdrawal applies only above the stored sync_version ──

#: An equal-version withdrawal is a no-op CEG reports with this reason.
REASON_NOT_NEWER: Final = "withdrawal_not_newer"

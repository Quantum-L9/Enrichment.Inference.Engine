"""Relationship-evidence withdrawal v1 wire names (lane N21; N21 contract v1 acceptance).

Every name EIE reads or writes for a relationship-evidence withdrawal is defined
here and nowhere else; code and tests import these constants. Source: CEG M2-L9,
Cognitive.Engine.Graphs PR #666 (branch m2b/l9-relationship-withdrawal), pinned
at head 054b37f28da10ab52219b5abb8697f5d0318ca14,
docs/campaigns/ceg-m2-adaptive-graph-intelligence-12-03-26/lanes/M2-L9/EVIDENCE.md
"Hand-off to EIE (row contract)", relayed by the CTO. They apply with CEG's
``relationship_withdrawal_enabled`` on.

None of them is read or written while ``L9_RELATIONSHIP_WITHDRAWAL_ENABLED`` is
off: the ingress refuses them as unknown keys, no row carries ``op``,
``evidence_version`` or ``relationship_type``, and no ack row is read.
"""

from __future__ import annotations

from typing import Final

from app.engines import retraction_wire

# ── Ingress (Odoo -> EIE), additions to l9.observed_association_ingest/v1 ──

#: The request member naming the operation; absent means assert, as before.
OP: Final = "op"
OP_ASSERT: Final = "assert"
OP_WITHDRAW: Final = "withdraw"
OPS: Final = frozenset({OP_ASSERT, OP_WITHDRAW})
#: The source owner's version of the evidence: an int >= 0, never a bool
#: (CEG M2-L9 owns the bound). EIE carries it unchanged and never synthesizes one.
EVIDENCE_VERSION: Final = "evidence_version"
#: The largest version EIE accepts: a signed 64-bit integer, the range CEG's
#: graph and EIE's ledger (BIGINT) store. A larger value is refused, never
#: truncated.
EVIDENCE_VERSION_MAX: Final = 2**63 - 1
#: Why the source withdraws; any other value is refused.
REASON: Final = "reason"
WITHDRAW_REASONS: Final = frozenset(
    {
        "facility_deactivated",
        "partner_merged",
        "partner_archived",
        "facility_flag_changed",
        "source_invalidated",
    }
)

# ── The withdraw row (EIE -> CEG), on the relationship sync endpoint ──

#: Row member carrying the relationship type (the endpoint's ``targetedge``).
#: Required on a withdraw row; CEG accepts it optionally on an assert row (it must
#: equal the endpoint's type and is not stored), and EIE does not send it there.
RELATIONSHIP_TYPE: Final = "relationship_type"
#: The row members, in the order EIE writes them; ``op`` and ``reason`` reuse
#: the ingress names above.
WITHDRAW_ROW_KEYS: Final = (
    RELATIONSHIP_TYPE,
    "evidence_ref",
    "from_id",
    "to_id",
    EVIDENCE_VERSION,
    OP,
    REASON,
)

# ── The ack (CEG -> EIE): one outcome per row, in batch order ──

#: Top-level ack member naming the row-answer schema, and its only accepted value.
ACK_SCHEMA_KEY: Final = "relationship_ack_schema"
ACK_SCHEMA: Final = "ceg.relationship_withdrawal_ack.v1"
#: Top-level ack member listing each row's answer, in batch order.
ACK_ROWS: Final = "relationship_rows"
#: Members of one ``relationship_rows`` entry; ``detail`` only on a row CEG
#: found invalid.
ACK_INDEX: Final = "index"
ACK_EVIDENCE_REF: Final = "evidence_ref"
ACK_OP: Final = "op"
ACK_OUTCOME: Final = "outcome"
ACK_STORED_VERSION: Final = "stored_version"
ACK_INCOMING_VERSION: Final = "incoming_version"
ACK_DETAIL: Final = "detail"
#: Outcomes of a withdraw row. Only ``withdrawn`` is a success; every other
#: outcome is recorded.
ACK_WITHDRAWN: Final = "withdrawn"
#: Outcomes of a versioned assert row (CEG #666 engine/handlers.py). ``created``,
#: ``replayed``, ``version_advanced`` (a strictly newer assert of live evidence:
#: both counts 0, the edge's version moved) and ``reinstated`` (an assert of
#: withdrawn evidence) are successes; ``assertion_not_newer`` (an equal-or-lower
#: assert of withdrawn evidence) changes nothing and is a refusal.
ACK_CREATED: Final = "created"
ACK_REPLAYED: Final = "replayed"
ACK_VERSION_ADVANCED: Final = "version_advanced"
ACK_REINSTATED: Final = "reinstated"
ACK_ASSERTION_NOT_NEWER: Final = "assertion_not_newer"
#: An equal version: a no-op. The same reason N17's node-sync withdrawal uses,
#: so it is defined once, in retraction_wire.
ACK_NOT_NEWER: Final = retraction_wire.REASON_NOT_NEWER
#: A lower version than CEG holds.
ACK_STALE: Final = "stale_evidence_version"
ACK_NOT_FOUND: Final = "withdrawal_evidence_not_found"
ACK_NOT_OWNER: Final = "withdrawal_not_owner"
ACK_ROW_INVALID: Final = "withdrawal_row_invalid"
#: The outcomes CEG may give a withdraw row.
WITHDRAW_OUTCOMES: Final = frozenset(
    {ACK_WITHDRAWN, ACK_NOT_NEWER, ACK_STALE, ACK_NOT_FOUND, ACK_NOT_OWNER, ACK_ROW_INVALID}
)
#: The successful outcomes of a versioned assert row.
ASSERT_SUCCESS_OUTCOMES: Final = frozenset(
    {ACK_CREATED, ACK_REPLAYED, ACK_VERSION_ADVANCED, ACK_REINSTATED}
)
#: The outcomes CEG may give a versioned assert row. ``withdrawal_not_owner``
#: refuses a newer assert of evidence another writer owns (contract v1 D-2).
ASSERT_OUTCOMES: Final = ASSERT_SUCCESS_OUTCOMES | frozenset(
    {ACK_ASSERTION_NOT_NEWER, ACK_STALE, ACK_ROW_INVALID, ACK_NOT_OWNER}
)
ACK_OUTCOMES: Final = WITHDRAW_OUTCOMES | ASSERT_OUTCOMES

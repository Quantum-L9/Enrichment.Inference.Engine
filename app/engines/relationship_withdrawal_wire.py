"""Relationship-evidence withdrawal v1 wire names (lane N21; operator decision D19 A).

Every name EIE reads or writes for a relationship-evidence withdrawal is defined
here and nowhere else; code and tests import these constants. Source: the CTO's
v1 contract (CTO ASSIGN N21). **Provisional** until CEG's M2-L9 PR head is
relayed and checked against them; nothing is published before that.

None of them is read or written while ``L9_RELATIONSHIP_WITHDRAWAL_ENABLED`` is
off: the ingress refuses them as unknown keys and no row carries them.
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
#: The source owner's version of the evidence: an int >= 1, never a bool. EIE
#: carries it unchanged and never synthesizes one.
EVIDENCE_VERSION: Final = "evidence_version"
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

# ── The ack (CEG -> EIE): one status per withdraw row ──

#: Top-level ack member listing each withdraw row's answer.
ACK_WITHDRAWALS: Final = "relationship_withdrawals"
#: Members of one entry of that list.
ACK_EVIDENCE_REF: Final = "evidence_ref"
ACK_STATUS: Final = "status"
#: The only success.
ACK_WITHDRAWN: Final = "withdrawn"
#: An equal version: a no-op. The same reason N17's node-sync withdrawal uses,
#: so it is defined once, in retraction_wire.
ACK_NOT_NEWER: Final = retraction_wire.REASON_NOT_NEWER
#: A lower version than CEG holds.
ACK_STALE: Final = "stale_evidence_version"
ACK_NOT_FOUND: Final = "withdrawal_evidence_not_found"
ACK_NOT_OWNER: Final = "withdrawal_not_owner"
ACK_STATUSES: Final = frozenset(
    {ACK_WITHDRAWN, ACK_NOT_NEWER, ACK_STALE, ACK_NOT_FOUND, ACK_NOT_OWNER}
)

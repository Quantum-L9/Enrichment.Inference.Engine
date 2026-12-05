"""Contract: relationship-evidence withdrawal v1 (lane N21, contract v1 acceptance).

Pins docs/contracts/observed-association-ingest.md §7 against the code:

* the documented reasons, request members, row and ack names are exactly the
  wire module's (`app/engines/relationship_withdrawal_wire.py`), and no other
  module under app/ spells a withdrawal-only wire string;
* the flag is declared in the settings (default off) and the env contract;
* migration 008 creates exactly the ledger table the model declares, and its
  downgrade removes it;
* the handler answers the golden withdraw request in the golden result's shape.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.core.config import Settings
from app.engines import relationship_withdrawal_wire as relwire
from app.engines.packet_router import PacketRouter
from app.services.relationship_evidence_ledger import RelationshipEvidenceRecord
from tests.unit.test_observed_association_ingest_handler import (
    env,  # noqa: F401  (fixture)
    router,  # noqa: F401  (fixture)
)
from tests.unit.test_relationship_withdrawal import (
    FakeLedger,
    _assert_request,
    run,
    withdrawal_ack,
)

pytestmark = [pytest.mark.unit, pytest.mark.enforcement]

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs/contracts/observed-association-ingest.md"
FIXTURES = ROOT / "tests/fixtures/observed_association_ingest"
REQUEST = FIXTURES / "observed-association-ingest.v1.withdraw.request.example.json"
RESULT = FIXTURES / "observed-association-ingest.v1.withdraw.result.example.json"
MIGRATION = ROOT / "migrations/versions/008_relationship_evidence_ledger.py"

#: Wire strings that exist only because of withdrawal (``op``, ``reason`` and
#: ``evidence_ref`` are shared with other contracts and are not checked here).
WITHDRAWAL_ONLY = (
    relwire.EVIDENCE_VERSION,
    relwire.RELATIONSHIP_TYPE,
    relwire.ACK_SCHEMA_KEY,
    relwire.ACK_SCHEMA,
    relwire.ACK_ROWS,
    relwire.ACK_REINSTATED,
    relwire.ACK_ROW_INVALID,
    relwire.ACK_NOT_NEWER,
    relwire.ACK_STALE,
    relwire.ACK_NOT_FOUND,
    relwire.ACK_NOT_OWNER,
    *relwire.WITHDRAW_REASONS,
)


def _section() -> str:
    text = DOC.read_text(encoding="utf-8")
    return text[text.index("## 7. Withdrawal") :]


def test_the_doc_names_every_wire_name() -> None:
    section = _section()
    for reason in relwire.WITHDRAW_REASONS:
        assert f"`{reason}`" in section, reason
    for outcome in relwire.ACK_OUTCOMES:
        assert f"`{outcome}`" in section, outcome
    for name in (
        relwire.OP,
        relwire.EVIDENCE_VERSION,
        relwire.REASON,
        relwire.ACK_SCHEMA_KEY,
        relwire.ACK_ROWS,
    ):
        assert f"`{name}`" in section, name
    row = "{" + ", ".join(relwire.WITHDRAW_ROW_KEYS) + "}"
    assert row.replace("op, reason", 'op: "withdraw", reason') in section
    assert "L9_RELATIONSHIP_WITHDRAWAL_ENABLED" in section
    assert f'"{relwire.ACK_SCHEMA}"' in section
    entry = (
        "{"
        + ", ".join(
            (
                relwire.ACK_INDEX,
                relwire.ACK_EVIDENCE_REF,
                relwire.ACK_OP,
                relwire.ACK_OUTCOME,
                relwire.ACK_STORED_VERSION,
                relwire.ACK_INCOMING_VERSION,
            )
        )
        + "}"
    )
    assert entry in section
    assert "054b37f" in section and "#666" in section


def test_no_other_app_module_spells_a_withdrawal_wire_string() -> None:
    #: The wire module, and N17's, which owns the shared `withdrawal_not_newer`.
    owners = {
        ROOT / "app/engines/relationship_withdrawal_wire.py",
        ROOT / "app/engines/retraction_wire.py",
    }
    offenders = []
    for path in sorted((ROOT / "app").rglob("*.py")):
        if path in owners:
            continue
        text = path.read_text(encoding="utf-8")
        for name in WITHDRAWAL_ONLY:
            if re.search(rf"[\"']{re.escape(name)}[\"']", text):
                offenders.append(f"{path.relative_to(ROOT)}: {name}")
    assert offenders == []


def test_the_flag_defaults_off_and_is_in_the_env_contract() -> None:
    assert Settings.model_fields["l9_relationship_withdrawal_enabled"].default is False
    contract = yaml.safe_load((ROOT / "docs/contracts/config/env-contract.yaml").read_text())
    (entry,) = [
        v for v in contract["variables"] if v["name"] == "L9_RELATIONSHIP_WITHDRAWAL_ENABLED"
    ]
    assert (entry["type"], entry["default"], entry["sensitive"]) == ("boolean", False, False)


def test_migration_008_creates_exactly_the_ledger_table() -> None:
    text = MIGRATION.read_text(encoding="utf-8")
    assert 'revision = "008"' in text and 'down_revision = "007"' in text
    created = set(re.findall(r'sa\.Column\(\s*"([a-z_]+)"', text))
    assert created == set(RelationshipEvidenceRecord.__table__.columns.keys())
    assert 'op.drop_table("relationship_evidence_ledger")' in text
    assert "uq_relationship_evidence_ref" in text
    assert 'sa.Column("evidence_version", sa.BigInteger(), nullable=True)' in text


async def test_the_golden_withdraw_request_answers_in_the_golden_shape(
    router: PacketRouter,  # noqa: F811
    env: dict[str, str],  # noqa: F811
) -> None:
    request: dict[str, Any] = json.loads(REQUEST.read_text(encoding="utf-8"))
    golden: dict[str, Any] = json.loads(RESULT.read_text(encoding="utf-8"))
    assert request[relwire.OP] == relwire.OP_WITHDRAW
    ledger = FakeLedger()
    asserted, _ = await run(
        router, env, _assert_request(request[relwire.EVIDENCE_VERSION] - 1), ledger
    )
    ref = asserted["evidence_ref"]
    result, _ = await run(
        router, env, request, ledger, gate=withdrawal_ack(ref, relwire.ACK_WITHDRAWN)
    )
    assert list(result) == list(golden)
    for key, value in golden.items():
        if key != "evidence_ref":
            assert result[key] == value, key
    assert re.fullmatch(r"evidence:odoo:association:[0-9a-f]{24}", result["evidence_ref"])

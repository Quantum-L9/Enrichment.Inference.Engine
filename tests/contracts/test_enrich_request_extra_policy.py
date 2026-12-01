"""OpenAPI `EnrichRequest` and the Pydantic model agree on unknown members.

`docs/contracts/api/openapi.yaml#EnrichRequest` documents the body that
`app.models.schemas.EnrichRequest` validates. The two must state the same rule
for members the schema does not name:

- model ``extra="forbid"``  <->  document ``additionalProperties: false``
  (unknown members are refused);
- model ``extra="ignore"`` (Pydantic's default) or ``"allow"``  <->  document
  ``additionalProperties: true`` (unknown members are accepted).

Either side changing alone fails here. Converge v1 accepts unknown members and
ignores them (campaign LAST-MILE-MATCHING-2026-11-30, M-OPENAPI-EXTRA); making
the runtime refuse them is a public-contract change for every CRM caller and is
not decided by this test.

Source: app/models/schemas.py, docs/contracts/api/openapi.yaml
Markers: unit
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from app.models.schemas import EnrichRequest

OPENAPI = Path(__file__).resolve().parents[2] / "docs" / "contracts" / "api" / "openapi.yaml"

_MINIMAL_BODY: dict[str, Any] = {
    "entity": {"id": "acct-1", "name": "Acme Recycling"},
    "object_type": "Account",
    "objective": "Fill missing firmographics.",
}


def _documented_schema() -> dict[str, Any]:
    spec = yaml.safe_load(OPENAPI.read_text(encoding="utf-8"))
    return spec["components"]["schemas"]["EnrichRequest"]


def _model_extra_policy() -> str:
    """Pydantic's effective policy: an unset ``extra`` means ``"ignore"``."""
    return EnrichRequest.model_config.get("extra") or "ignore"


def _documented_accepts_unknown(schema: dict[str, Any]) -> bool:
    """`additionalProperties` absent or true admits unknown members (JSON Schema)."""
    additional = schema.get("additionalProperties", True)
    assert isinstance(additional, bool), "EnrichRequest.additionalProperties must be a boolean"
    return additional


@pytest.mark.unit
def test_model_extra_policy_and_document_agree() -> None:
    schema = _documented_schema()
    model_accepts_unknown = _model_extra_policy() != "forbid"
    assert _documented_accepts_unknown(schema) is model_accepts_unknown, (
        f"EnrichRequest: model extra={_model_extra_policy()!r} but openapi.yaml "
        f"additionalProperties={schema.get('additionalProperties')!r}"
    )


@pytest.mark.unit
def test_document_states_the_rule_explicitly() -> None:
    """The document names the rule rather than relying on JSON Schema's default."""
    schema = _documented_schema()
    assert "additionalProperties" in schema
    if schema["additionalProperties"] is True:
        assert "ignored" in schema["description"].lower()


@pytest.mark.unit
def test_runtime_behaviour_matches_the_documented_rule() -> None:
    """The policy read above is the behaviour a caller observes."""
    body = {**_MINIMAL_BODY, "not_a_documented_member": "x"}
    if _documented_accepts_unknown(_documented_schema()):
        request = EnrichRequest.model_validate(body)
        if _model_extra_policy() == "ignore":
            assert "not_a_documented_member" not in request.model_dump()
    else:
        with pytest.raises(ValueError):
            EnrichRequest.model_validate(body)

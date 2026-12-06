"""
Odoo CRM ingress adapter: structural translation only.

Translates one ``l9.observed_association_ingest/v1`` request that Odoo pushes
through Gate (docs/contracts/observed-association-ingest.md §2) into the
provider-neutral ``ObservedAssociationFact`` and its ``source_ref``. It is the
whole of EIE's Odoo-specific logic for that action, and it is structural: it
checks the request shape exactly, rewrites Odoo model names into the
association-key grammar and refuses anything else.

It holds no model list, no business vocabulary and no direction logic: which
models, which records and which direction are Odoo's extraction, and what the
association means is the tenant spec's ``observedfrom``. It reads nothing from
Odoo and never imports the Odoo XML-RPC client. Every output is checked against
the association-key grammar owned by ``observed_association_contract`` and
refused, never truncated or rewritten, when it does not fit.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.engines import relationship_withdrawal_wire as relwire
from app.engines.observed_association_contract import (
    PROVIDER_ASSOCIATION_CATEGORY,
    PROVIDER_OBJECT_TYPE,
    PROVIDER_TOKEN,
)
from app.engines.packet_router import is_evidence_version, is_withdraw_reason

from .observed_association_core import ObservedAssociationFact

REQUEST_CONTRACT = "l9.observed_association_ingest/v1"
# Every association this action carries is membership type 1: the category
# (the source model) is what distinguishes one kind of association from another.
ASSOCIATION_TYPE_ID = 1

_MODEL = re.compile(r"[a-z][a-z0-9_]*(\.[a-z0-9_]+)*")
_MODEL_MAX_LENGTH = 63
_FIELD = re.compile(r"[a-z][a-z0-9_]{0,63}")

_REQUEST_KEYS = frozenset({"contract", "provider", "association"})
_ASSOCIATION_KEYS = frozenset({"source_model", "source_record_id", "from", "to"})
_ENDPOINT_KEYS = frozenset({"model", "record_id", "field"})
# Named so a refusal says why, not only that the key is unknown. Every unknown
# key is refused whatever its name.
_TENANT_KEYS = frozenset({"tenant", "tenant_id", "org_id", "organization_id", "tenant_ref"})
_TIME_KEYS = frozenset({"source_revision", "observed_at", "expires_at", "timestamp", "updated_at"})


class OdooIngressRefusedError(ValueError):
    """A request refused whole by the adapter: always ``INVALID_INPUT``, nothing sent."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.code = "INVALID_INPUT"
        self.detail = detail


def _key_defects(where: str, value: dict[str, Any], allowed: frozenset[str]) -> list[str]:
    defects: list[str] = []
    for key in sorted(str(k) for k in value):
        if key in allowed:
            continue
        lowered = key.lower()
        if lowered in _TENANT_KEYS or "tenant" in lowered:
            defects.append(f"{where}.{key}: the tenant comes from the packet, never the payload")
        elif lowered in _TIME_KEYS or lowered.endswith("_at"):
            defects.append(f"{where}.{key}: v1 carries no time field")
        else:
            defects.append(f"{where}.{key}: unknown key")
    defects.extend(f"{where}.{key} missing" for key in sorted(allowed - set(value)))
    return defects


def _is_record_id(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _is_model(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) <= _MODEL_MAX_LENGTH
        and _MODEL.fullmatch(value) is not None
    )


def _endpoint_defects(where: str, endpoint: Any) -> list[str]:
    if not isinstance(endpoint, dict):
        return [f"{where} must be an object"]
    defects = _key_defects(where, endpoint, _ENDPOINT_KEYS)
    if "model" in endpoint and not _is_model(endpoint["model"]):
        defects.append(f"{where}.model must match the model grammar (at most 63 characters)")
    if "record_id" in endpoint and not _is_record_id(endpoint["record_id"]):
        defects.append(f"{where}.record_id must be an integer >= 1")
    if "field" in endpoint and (
        not isinstance(endpoint["field"], str) or _FIELD.fullmatch(endpoint["field"]) is None
    ):
        defects.append(f"{where}.field must match ^[a-z][a-z0-9_]{{0,63}}$")
    return defects


#: Lane N21: request members recognised only with L9_RELATIONSHIP_WITHDRAWAL_ENABLED
#: on; with it off they are unknown keys, refused exactly as before.
_WITHDRAWAL_KEYS = frozenset({relwire.OP, relwire.EVIDENCE_VERSION, relwire.REASON})


def _withdrawal_defects(payload: dict[str, Any]) -> list[str]:
    """Lane N21: the op, evidence_version and reason rules."""
    defects: list[str] = []
    op = payload.get(relwire.OP, relwire.OP_ASSERT)
    if not isinstance(op, str) or op not in relwire.OPS:
        defects.append(f"request.{relwire.OP} must be one of {sorted(relwire.OPS)}")
    version = payload.get(relwire.EVIDENCE_VERSION)
    if relwire.EVIDENCE_VERSION in payload and not is_evidence_version(version):
        defects.append(f"request.{relwire.EVIDENCE_VERSION} must be an integer in [0, 2**63 - 1]")
    withdraws = op == relwire.OP_WITHDRAW
    if withdraws and relwire.EVIDENCE_VERSION not in payload:
        defects.append(f"a withdrawal requires request.{relwire.EVIDENCE_VERSION}")
    reason = payload.get(relwire.REASON)
    if withdraws and not is_withdraw_reason(reason):
        defects.append(
            f"a withdrawal requires request.{relwire.REASON}, one of "
            f"{sorted(relwire.WITHDRAW_REASONS)}"
        )
    if not withdraws and relwire.REASON in payload:
        defects.append(f"request.{relwire.REASON} is sent only with a withdrawal")
    return defects


def _request_key_defects(payload: dict[str, Any], *, withdrawal_enabled: bool) -> list[str]:
    """Top-level key defects; the withdrawal members are known only with the flag on."""
    if not withdrawal_enabled:
        return _key_defects("request", payload, _REQUEST_KEYS)
    core = {k: v for k, v in payload.items() if k not in _WITHDRAWAL_KEYS}
    return [*_key_defects("request", core, _REQUEST_KEYS), *_withdrawal_defects(payload)]


def _shape_defects(payload: Any, *, withdrawal_enabled: bool = False) -> list[str]:
    if not isinstance(payload, dict):
        return ["the request must be an object"]
    defects = _request_key_defects(payload, withdrawal_enabled=withdrawal_enabled)
    if "contract" in payload and payload["contract"] != REQUEST_CONTRACT:
        defects.append(f"request.contract must be {REQUEST_CONTRACT!r}")
    provider = payload.get("provider")
    if "provider" in payload and (
        not isinstance(provider, str) or PROVIDER_TOKEN.fullmatch(provider) is None
    ):
        defects.append("request.provider must match the provider token grammar")
    if "association" in payload:
        defects.extend(_association_defects(payload["association"]))
    return defects


def _association_defects(association: Any) -> list[str]:
    """The ``association`` object's defects (unchanged rules, split out of the request check)."""
    if not isinstance(association, dict):
        return ["request.association must be an object"]
    defects = _key_defects("association", association, _ASSOCIATION_KEYS)
    if "source_model" in association and not _is_model(association["source_model"]):
        defects.append(
            "association.source_model must match the model grammar (at most 63 characters)"
        )
    if "source_record_id" in association and not _is_record_id(association["source_record_id"]):
        defects.append("association.source_record_id must be an integer >= 1")
    for side in ("from", "to"):
        if side in association:
            defects.extend(_endpoint_defects(f"association.{side}", association[side]))
    origin, target = association.get("from"), association.get("to")
    if (
        isinstance(origin, dict)
        and isinstance(target, dict)
        and (origin.get("model"), origin.get("record_id"))
        == (target.get("model"), target.get("record_id"))
    ):
        defects.append("association.from and association.to name the same record")
    return defects


def _object_type(model: str) -> str:
    return model.replace(".", "_")


@dataclass(frozen=True, slots=True)
class OdooIngressRequest:
    """One translated request: the fact, its ``source_ref``, the op and a withdrawal's reason."""

    fact: ObservedAssociationFact
    source_ref: str
    op: str = relwire.OP_ASSERT
    reason: str | None = None


def translate(payload: Any) -> tuple[ObservedAssociationFact, str]:
    """The fact and ``source_ref`` of a request read without withdrawal (flag off)."""
    request = translate_request(payload, withdrawal_enabled=False)
    return request.fact, request.source_ref


def translate_request(payload: Any, *, withdrawal_enabled: bool) -> OdooIngressRequest:
    """The request one payload states, or ``OdooIngressRefusedError``.

    With ``withdrawal_enabled`` off, ``op``, ``evidence_version`` and ``reason``
    are unknown keys, refused exactly as before lane N21.

    The translation rule is the contract's (§2, UP-4): object type = model with
    ``.`` -> ``_``; category = source model with ``.`` -> ``_``, upper-cased;
    record ids as strings; type id 1; ``source_ref`` =
    ``odoo:{source_model}/{source_record_id}#{from.field}->{to.field}``.
    """
    defects = _shape_defects(payload, withdrawal_enabled=withdrawal_enabled)
    if defects:
        raise OdooIngressRefusedError("; ".join(defects))
    association = payload["association"]
    origin, target = association["from"], association["to"]
    source_model: str = association["source_model"]
    fact = ObservedAssociationFact(
        provider=payload["provider"],
        from_object_type=_object_type(origin["model"]),
        from_record_id=str(origin["record_id"]),
        to_object_type=_object_type(target["model"]),
        to_record_id=str(target["record_id"]),
        category=_object_type(source_model).upper(),
        type_id=ASSOCIATION_TYPE_ID,
        evidence_version=payload.get(relwire.EVIDENCE_VERSION) if withdrawal_enabled else None,
    )
    grammar_defects = [
        f"{name} {value!r} does not fit the association-key grammar"
        for name, value, pattern in (
            ("from object type", fact.from_object_type, PROVIDER_OBJECT_TYPE),
            ("to object type", fact.to_object_type, PROVIDER_OBJECT_TYPE),
            ("category", fact.category, PROVIDER_ASSOCIATION_CATEGORY),
        )
        if pattern.fullmatch(value) is None
    ]
    if grammar_defects:
        raise OdooIngressRefusedError("; ".join(grammar_defects))
    source_ref = (
        f"odoo:{source_model}/{association['source_record_id']}"
        f"#{origin['field']}->{target['field']}"
    )
    return OdooIngressRequest(
        fact,
        source_ref,
        payload.get(relwire.OP, relwire.OP_ASSERT) if withdrawal_enabled else relwire.OP_ASSERT,
        payload.get(relwire.REASON) if withdrawal_enabled else None,
    )

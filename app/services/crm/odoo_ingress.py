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
from typing import Any

from app.engines.observed_association_contract import (
    PROVIDER_ASSOCIATION_CATEGORY,
    PROVIDER_OBJECT_TYPE,
    PROVIDER_TOKEN,
)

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


def _shape_defects(payload: Any) -> list[str]:
    if not isinstance(payload, dict):
        return ["the request must be an object"]
    defects = _key_defects("request", payload, _REQUEST_KEYS)
    if "contract" in payload and payload["contract"] != REQUEST_CONTRACT:
        defects.append(f"request.contract must be {REQUEST_CONTRACT!r}")
    provider = payload.get("provider")
    if "provider" in payload and (
        not isinstance(provider, str) or PROVIDER_TOKEN.fullmatch(provider) is None
    ):
        defects.append("request.provider must match the provider token grammar")
    association = payload.get("association")
    if "association" not in payload:
        return defects
    if not isinstance(association, dict):
        defects.append("request.association must be an object")
        return defects
    defects.extend(_key_defects("association", association, _ASSOCIATION_KEYS))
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


def translate(payload: Any) -> tuple[ObservedAssociationFact, str]:
    """The fact and ``source_ref`` one request states, or ``OdooIngressRefusedError``.

    The translation rule is the contract's (§2, UP-4): object type = model with
    ``.`` -> ``_``; category = source model with ``.`` -> ``_``, upper-cased;
    record ids as strings; type id 1; ``source_ref`` =
    ``odoo:{source_model}/{source_record_id}#{from.field}->{to.field}``.
    """
    defects = _shape_defects(payload)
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
    return fact, source_ref

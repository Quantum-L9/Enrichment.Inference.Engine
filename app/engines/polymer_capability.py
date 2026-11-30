"""Copy an Odoo material profile onto the PROCESSES element CEG stores.

Odoo keeps the polymer on ``plasticos.polymer.code`` (the stored selection
``plasticos.material.profile.polymer`` when that code is one of its keys),
and ``direction`` ``in`` for material entering a buyer. CEG's
``polymer_capability_gate`` reads ``PolymerFamily.code``, ``direction`` equal
to ``in``, and the PROCESSES relationship whose identity is ``line_id``.

A line is one ``plasticos.material.profile`` row, so ``line_id`` is the bare
decimal string of that profile's own ``id``. ``capability_id``
(``plasticos.capability``, the machine) is not a line key and is never copied
to the wire. A profile without a usable ``id`` is not a line and is left out;
no key is guessed for it. When an Odoo profile list yields no line at all,
``processed_polymers`` is omitted from the shaped fields rather than sent as
an empty list, so a list of unkeyable profiles never reads as "processes
nothing". An admitted empty list is still sent as ``[]``.

This module copies those stored values. It does not decide capacity,
contamination, grade, color, or which form is eligible.

L9_META:
  tier: 2
  domain: graph-sync
  authority: ceg processes gate field transport
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

PLASTICOS_CARTRIDGE = "plasticos"


# Keys only an Odoo material profile carries. Wire elements use ``code`` and
# ``line_id``, so a list whose members carry neither key is already shaped.
_PROFILE_KEYS = ("polymer", "polymer_id")


def shape_graph_fields(domain: str, fields: dict[str, Any]) -> dict[str, Any]:
    """Shape one cartridge's graph fields. Every other domain is returned unchanged.

    An Odoo profile list in which every profile was left out removes
    ``processed_polymers`` from the result instead of sending ``[]``.
    """
    if domain != PLASTICOS_CARTRIDGE:
        return fields
    polymers = fields.get("processed_polymers")
    if polymers is None:
        return fields
    shaped = dict(fields)
    prepared = prepare_processed_polymers(polymers)
    if _is_profile_list(polymers) and not prepared:
        del shaped["processed_polymers"]
        return shaped
    shaped["processed_polymers"] = prepared
    return shaped


def prepare_processed_polymers(value: Any) -> Any:
    """Return wire elements when ``value`` is a list of Odoo material profiles.

    A list is a profile list when any member carries ``polymer`` or
    ``polymer_id``; any other list (wire elements using ``code`` / ``line_id``,
    or an empty list) is unchanged. A profile with no polymer code or no usable
    ``id`` is not a PROCESSES line and is left out. Direction and form are
    copied only when Odoo stored them.
    """
    if not _is_profile_list(value):
        return value
    elements: list[dict[str, str]] = []
    for item in value:
        if isinstance(item, Mapping):
            element = _element(item)
            if element is not None:
                elements.append(element)
    return elements


def _is_profile_list(value: Any) -> bool:
    return isinstance(value, list) and any(
        isinstance(item, Mapping) and any(key in item for key in _PROFILE_KEYS) for item in value
    )


def _element(profile: Mapping[str, Any]) -> dict[str, str] | None:
    code = _polymer_code(profile)
    line_id = _line_id(profile.get("id"))
    if code is None or line_id is None:
        return None
    element = {"code": code, "line_id": line_id}
    direction = profile.get("direction")
    if isinstance(direction, str) and direction:
        element["direction"] = direction
    form = profile.get("form")
    if isinstance(form, str) and form:
        element["form"] = form
    return element


def _polymer_code(profile: Mapping[str, Any]) -> str | None:
    polymer = profile.get("polymer")
    if isinstance(polymer, str) and polymer.strip():
        return polymer.strip()
    polymer_id = profile.get("polymer_id")
    if isinstance(polymer_id, Mapping):
        code = polymer_id.get("code")
        if isinstance(code, str) and code.strip():
            return code.strip()
    return None


def _line_id(value: object) -> str | None:
    """The profile's own record id as a bare decimal string, or None.

    An int (never a bool) and a string of ASCII digits are ids; anything else,
    including ``False`` (Odoo's empty value) and the empty string, is not.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        text = value.strip()
        if text and text.isascii() and text.isdigit():
            # Normalise as a string: int() refuses digit strings past the
            # interpreter's conversion limit, which would abort the converge.
            return text.lstrip("0") or "0"
    return None

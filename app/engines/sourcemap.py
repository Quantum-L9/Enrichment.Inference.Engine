"""Declared line shaping: a cartridge's ``sourcemap`` turns source records into wire lines.

A ``list<map>`` ontology property that a ``sync.endpoints[*].childsync`` entry
names as its ``field`` may declare, on its ``items``, how a list of source
records (the shape a consumer stores) becomes the list of wire lines CEG reads::

    items:
      type: map
      properties: [...]
      sourcemap:
        detect: [<source key>, ...]     # a list is a source list when any member carries one
        keys:
          <line key>: {from: [<dotted path>, ...], as: trimmed|text|decimal_id, optional: bool}
        on_empty: omit|keep             # a source list yielding no line: drop the field, or send []

Per line key the first ``from`` path whose converted value is not ``None``
wins. Converters are a closed set (:data:`CONVERTERS`); nothing is evaluated.
A member that is not a mapping, or whose required key resolves to nothing, is
not a line and is left out. A list that is not a source list, and any field
the cartridge does not map, is returned unchanged; when nothing is mapped the
input mapping itself is returned.

The engine holds no domain vocabulary: the source keys, line keys and paths
all come from the cartridge (operator decision D14).

L9_META:
  tier: 2
  domain: graph-sync
  authority: operator decision D14 (EIE holds no domain logic); lane N15
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

SOURCEMAP_KEYS = frozenset({"detect", "keys", "on_empty"})
LINE_KEY_FIELDS = frozenset({"from", "as", "optional"})
ON_EMPTY = frozenset({"omit", "keep"})
DEFAULT_CONVERTER = "trimmed"


def _trimmed(value: object) -> str | None:
    """A string with content, stripped."""
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _text(value: object) -> str | None:
    """A non-empty string, verbatim."""
    if isinstance(value, str) and value:
        return value
    return None


def _decimal_id(value: object) -> str | None:
    """A record id as a bare decimal string, or None.

    An int (never a bool) and a string of ASCII digits are ids; anything else,
    including ``False`` and the empty string, is not. Leading zeros are
    removed as text: ``int()`` refuses digit strings past the interpreter's
    conversion limit.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        text = value.strip()
        if text and text.isascii() and text.isdigit():
            return text.lstrip("0") or "0"
    return None


CONVERTERS: Mapping[str, Callable[[object], str | None]] = {
    "trimmed": _trimmed,
    "text": _text,
    "decimal_id": _decimal_id,
}


def _at(record: Mapping[str, Any], path: str) -> object:
    value: object = record
    for part in path.split("."):
        if not isinstance(value, Mapping):
            return None
        value = value.get(part)
    return value


def _line(
    record: Mapping[str, Any], keys: Mapping[str, Mapping[str, Any]]
) -> dict[str, str] | None:
    line: dict[str, str] = {}
    for name, rule in keys.items():
        convert = CONVERTERS[rule.get("as", DEFAULT_CONVERTER)]
        value = next(
            (v for v in (convert(_at(record, path)) for path in rule["from"]) if v is not None),
            None,
        )
        if value is not None:
            line[name] = value
        elif rule.get("optional") is not True:
            return None
    return line


def is_source_list(value: object, sourcemap: Mapping[str, Any]) -> bool:
    detect = sourcemap["detect"]
    return isinstance(value, list) and any(
        isinstance(item, Mapping) and any(key in item for key in detect) for item in value
    )


def shape_lines(value: object, sourcemap: Mapping[str, Any]) -> object:
    """Wire lines for a source list; any other value is returned unchanged."""
    if not isinstance(value, list) or not is_source_list(value, sourcemap):
        return value
    lines: list[dict[str, str]] = []
    for item in value:
        if isinstance(item, Mapping):
            line = _line(item, sourcemap["keys"])
            if line is not None:
                lines.append(line)
    return lines


def _mappings(value: object) -> list[Mapping[str, Any]]:
    return [item for item in value if isinstance(item, Mapping)] if isinstance(value, list) else []


def _section(spec: Mapping[str, Any], key: str, member: str) -> list[Mapping[str, Any]]:
    block = spec.get(key)
    return _mappings(block.get(member)) if isinstance(block, Mapping) else []


def childsync_fields(spec: Mapping[str, Any]) -> set[tuple[object, object]]:
    """``(targetnode, field)`` of every childsync entry the spec's sync endpoints declare."""
    return {
        (endpoint.get("targetnode"), child.get("field"))
        for endpoint in _section(spec, "sync", "endpoints")
        for child in _mappings(endpoint.get("childsync"))
    }


def _item_sourcemap(prop: Mapping[str, Any]) -> Mapping[str, Any] | None:
    items = prop.get("items")
    sourcemap = items.get("sourcemap") if isinstance(items, Mapping) else None
    return sourcemap if isinstance(sourcemap, Mapping) else None


def declared_sourcemaps(
    domain_spec: Mapping[str, Any] | None, node_label: str | None
) -> dict[str, Mapping[str, Any]]:
    """``{field: sourcemap}`` for the childsync fields of ``node_label``'s sync endpoints."""
    if not isinstance(domain_spec, Mapping) or not node_label:
        return {}
    fields = {field for node, field in childsync_fields(domain_spec) if node == node_label}
    found: dict[str, Mapping[str, Any]] = {}
    for node in _section(domain_spec, "ontology", "nodes"):
        if node.get("label") != node_label:
            continue
        for prop in _mappings(node.get("properties")):
            sourcemap = _item_sourcemap(prop)
            if sourcemap is not None and prop.get("name") in fields:
                found[prop["name"]] = sourcemap
    return found


def shape_graph_fields(
    sourcemaps: Mapping[str, Mapping[str, Any]], fields: dict[str, Any]
) -> dict[str, Any]:
    """Apply each declared sourcemap to its field; ``fields`` itself when none applies."""
    present = {name: sm for name, sm in sourcemaps.items() if fields.get(name) is not None}
    if not present:
        return fields
    shaped = dict(fields)
    for name, sourcemap in present.items():
        value = fields[name]
        lines = shape_lines(value, sourcemap)
        if lines == [] and is_source_list(value, sourcemap) and sourcemap.get("on_empty") == "omit":
            del shaped[name]
        else:
            shaped[name] = lines
    return shaped


def bind_shaper(
    domain_spec: Mapping[str, Any] | None,
    node_label: str | None,
    fallback: Callable[[str, dict[str, Any]], dict[str, Any]],
) -> Callable[[str, dict[str, Any]], dict[str, Any]]:
    """The converge graph leg's ``shape(domain, fields)``.

    A spec that declares a sourcemap for ``node_label`` is shaped by it. A spec
    that declares none keeps ``fallback`` until its cartridge publishes one
    (lane N15: the fallback and this branch are removed together).
    """
    sourcemaps = declared_sourcemaps(domain_spec, node_label)
    if not sourcemaps:
        return fallback
    return lambda _domain, fields: shape_graph_fields(sourcemaps, fields)

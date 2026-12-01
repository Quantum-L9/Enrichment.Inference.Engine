"""Lane L5-GUARD: the failure-packet carve-out is the only worker class name entity sync reads.

Red test written by the auditor before the build (CTO AUDIT-8 addendum (d)).

GAR A5: EIE classifies a failed entity ``sync`` on Gate-client transport signals
only and never reads the worker's own error vocabulary
(``packet_router.graph_sync_failure_kind``). L5-GUARD adds one narrow exception:
a failure packet whose ``error`` is exactly ``"TwoWriterContractNotLiveError"``
defers instead of retrying. This test pins that the exception stays the only
one on the entity-sync path, and that it is documented where it lives, naming
its precedent (the observed-association class name read on the relationship
path, ``packet_router.CEG_OBSERVED_ASSOCIATION_REJECTED``).

L9_META:
  tier: 2
  domain: graph-sync
  authority: LAST-MILE-MATCHING-2026-11-30 lane L5-GUARD (auditor red tests, AUDIT-8)
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROUTER = Path(__file__).resolve().parents[3] / "app" / "engines" / "packet_router.py"
NOT_LIVE = "TwoWriterContractNotLiveError"
_CLASS_NAME = re.compile(r"^[A-Z][A-Za-z0-9]*Error$")

#: The entity-sync path: the failure classifier and the node-sync entry point
#: with every module-level helper whose name says it serves graph sync.
_ENTITY_SYNC = re.compile(r"(^graph_sync_|^notify_graph_sync$|_graph_sync_|graph_sync$)")


def _module() -> ast.Module:
    return ast.parse(ROUTER.read_text(encoding="utf-8"))


def _entity_sync_functions(module: ast.Module) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    found: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    for node in ast.walk(module):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and _ENTITY_SYNC.search(
            node.name
        ):
            found.append(node)
    return found


def _worker_class_names(module: ast.Module) -> set[str]:
    """Worker error-class names the entity-sync path compares, directly or via a constant."""
    constants = {
        target.id: node.value.value
        for node in module.body
        if isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
        and _CLASS_NAME.match(node.value.value)
        for target in node.targets
        if isinstance(target, ast.Name)
    }
    names: set[str] = set()
    for function in _entity_sync_functions(module):
        for node in ast.walk(function):
            if not isinstance(node, ast.Compare):
                continue
            for operand in (node.left, *node.comparators):
                # A membership test (``error in ("AError", B_ERROR)``) reads each element.
                members = (
                    operand.elts
                    if isinstance(operand, ast.Tuple | ast.List | ast.Set)
                    else [operand]
                )
                for member in members:
                    if isinstance(member, ast.Constant) and isinstance(member.value, str):
                        if _CLASS_NAME.match(member.value):
                            names.add(member.value)
                    elif isinstance(member, ast.Name) and member.id in constants:
                        names.add(constants[member.id])
    return names


def test_the_scanner_reads_names_inside_membership_operands() -> None:
    """A second worker class hidden in a tuple, list or set comparison is still found."""
    single = ast.parse(
        "NOT_LIVE = 'TwoWriterContractNotLiveError'\n"
        "def graph_sync_failure_kind(error):\n"
        "    return error == NOT_LIVE\n"
    )
    assert _worker_class_names(single) == {NOT_LIVE}
    for shape in ("({!r},)", "[{!r}]", "{{{!r}}}"):
        widened = ast.parse(
            "NOT_LIVE = 'TwoWriterContractNotLiveError'\n"
            "OTHER = 'SchemaMismatchError'\n"
            "def graph_sync_failure_kind(error):\n"
            "    if error == NOT_LIVE:\n"
            "        return 1\n"
            f"    return error in {shape.format('ValidationError')} or error in (OTHER,)\n"
        )
        assert _worker_class_names(widened) == {
            NOT_LIVE,
            "ValidationError",
            "SchemaMismatchError",
        }, shape


def test_the_carve_out_is_the_only_worker_class_name_entity_sync_reads() -> None:
    module = _module()
    assert _entity_sync_functions(module), "the entity-sync path was not found"
    assert _worker_class_names(module) == {NOT_LIVE}, (
        "entity sync must compare exactly one worker class name, the GAR A5 carve-out"
    )


def test_the_carve_out_is_documented_where_it_lives() -> None:
    from app.engines.packet_router import graph_sync_failure_kind

    doc = graph_sync_failure_kind.__doc__ or ""
    assert NOT_LIVE in doc, "the classifier documents its one exception"
    assert "GAR A5" in doc
    assert "CEG_OBSERVED_ASSOCIATION_REJECTED" in doc, "the exception names its precedent"

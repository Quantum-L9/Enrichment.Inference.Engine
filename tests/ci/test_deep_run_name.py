# --- L9_META ---
# l9_schema: 1
# origin: native
# engine: enrichment
# layer: [ci]
# tags: [ci, nightly-deep, regression]
# owner: platform
# status: active
# --- /L9_META ---
"""ci.yml run-name: a Core deep dispatch carries the title Core reads.

Core's nightly dispatcher finds the last successful deep apply only from a
dispatch run's title, ``deep <mode> <slot> <contract> <key>``
(l9-ci-core ``tools/nightly_apply.py`` ``parse_run_name``: five whitespace
tokens, the first ``deep``). Without a ``run-name`` every run was titled
"CI Pipeline", no run counted as a successful apply, and EIE's unchanged head
was re-dispatched every night (bf904a5, 2026-12-12 to 2026-12-16). Every other
event must get whitespace, so GitHub keeps its default title.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/ci.yml"
EXPECTED = re.compile(
    r"\$\{\{\s*github\.event_name == 'workflow_dispatch' && "
    r"format\('deep \{0\} \{1\} \{2\} \{3\}', inputs\.mode, inputs\.utc_slot, "
    r"inputs\.deep_contract, inputs\.dispatch_key\) \|\| '(?P<other>[^']*)'\s*\}\}"
)


def _workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _parse_run_name(title: str) -> tuple[str, str, str, str] | None:
    """Core's parser (l9-ci-core tools/nightly_apply.py parse_run_name)."""
    parts = title.split()
    if len(parts) != 5 or parts[0] != "deep":
        return None
    return parts[1], parts[2], parts[3], parts[4]


def _render(run_name: str, event: str, inputs: dict[str, str]) -> str:
    match = EXPECTED.fullmatch(run_name)
    assert match, f"run-name is not the expected dispatch title expression: {run_name!r}"
    if event != "workflow_dispatch":
        return match.group("other")
    order = ("mode", "utc_slot", "deep_contract", "dispatch_key")
    return "deep " + " ".join(inputs.get(name, "") for name in order)


def test_deep_dispatch_run_name_is_cores_title() -> None:
    run_name = _workflow()["run-name"]
    inputs = {
        "mode": "apply",
        "utc_slot": "2026-12-17",
        "deep_contract": "eie-deep/v1",
        "dispatch_key": "nd1-0000000000000000000000000000000000000000",
    }
    title = _render(run_name, "workflow_dispatch", inputs)
    assert _parse_run_name(title) == (
        "apply",
        "2026-12-17",
        "eie-deep/v1",
        "nd1-0000000000000000000000000000000000000000",
    )


def test_dispatch_inputs_feed_the_title_in_cores_order() -> None:
    declared = list(_workflow()[True]["workflow_dispatch"]["inputs"])
    assert declared == ["expected_sha", "utc_slot", "deep_contract", "dispatch_key", "mode"]


def test_other_events_keep_githubs_default_title() -> None:
    run_name = _workflow()["run-name"]
    for event in ("push", "pull_request", "schedule"):
        rendered = _render(run_name, event, {})
        assert rendered and not rendered.strip(), event


def test_a_manual_dispatch_without_inputs_is_not_a_deep_title() -> None:
    title = _render(_workflow()["run-name"], "workflow_dispatch", {})
    assert _parse_run_name(title) is None

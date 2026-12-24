# --- L9_META ---
# l9_schema: 1
# origin: native
# engine: enrichment
# layer: [ci]
# tags: [ci, node-mesh, untrusted-checkout, regression]
# owner: platform
# status: active
# --- /L9_META ---
"""Workflows fetch another revision only through Core's trusted-checkout.

CodeQL actions/untrusted-checkout flagged every checkout of a caller-chosen or
computed revision in accept-eie-ceg.yml, accept-gate-seam.yml (alerts
#2069-#2074) and l9-contract-control.yml (#1755): 40 hex digits can still name
a fork's or a pull request's commit, whose code would then run beside
SDK_TOKEN.

#600 put a proof step in front of each actions/checkout. The proof was right,
and the alerts stayed: the query has no notion of a guard, and a proof that
hands its answer to a separate checkout is only as good as the wiring between
the two. Quantum-L9/l9-ci-core's trusted-checkout is the proof and the checkout
in one step. It fetches only this run's own commit or one reachable from the
repository's default branch, and refuses everything else before git runs. Its
refusals (not a full SHA, ahead, diverged, no answer from the API) are proven
where the code lives, in Core's tests/actions/test_trusted_checkout.py, which
covers every case the copy of the proof script here used to be tested for.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
TRUSTED = re.compile(r"Quantum-L9/l9-ci-core/\.github/actions/trusted-checkout@[0-9a-f]{40}")
EIE = "Quantum-L9/Enrichment.Inference.Engine"
CEG = "Quantum-L9/Cognitive.Engine.Graphs"
GATE = "Quantum-L9/Constellation.Gate"
SDK_TOKEN = "${{ secrets.SDK_TOKEN }}"

# Every revision each job fetches: (repository, ref, path, token). No path is
# the workspace itself; no token is the action's default, the job's own.
CHECKOUTS = {
    ("accept-eie-ceg.yml", "accept"): [
        (EIE, "${{ inputs.eie_revision }}", None, SDK_TOKEN),
        ("${{ github.repository }}", "${{ github.sha }}", ".ci-subjects/ceg-peer", None),
        (GATE, "${{ env.GATE_SUBJECT_SHA }}", ".ci-subjects/gate-peer", SDK_TOKEN),
    ],
    ("accept-gate-seam.yml", "accept"): [
        (EIE, "${{ inputs.eie_revision }}", None, SDK_TOKEN),
        (CEG, "${{ env.CEG_SUBJECT_SHA }}", ".ci-subjects/ceg-peer", SDK_TOKEN),
        (GATE, "${{ github.sha }}", ".ci-subjects/gate-peer", None),
    ],
    ("l9-contract-control.yml", "select-and-run-gates"): [
        (CEG, "${{ steps.ceg_pin.outputs.sha }}", ".ci-subjects/ceg", SDK_TOKEN),
    ],
}
WORKFLOWS = sorted({workflow for workflow, _job in CHECKOUTS})


def _jobs(name: str) -> dict[str, dict]:
    return yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text("utf-8"))["jobs"]


@pytest.mark.parametrize(("name", "job"), sorted(CHECKOUTS))
def test_each_revision_is_fetched_by_the_pinned_trusted_checkout(name: str, job: str) -> None:
    found = []
    for step in _jobs(name)[job]["steps"]:
        if TRUSTED.fullmatch(str(step.get("uses", ""))):
            assert "if" not in step and "continue-on-error" not in step, step["name"]
            args = dict(step["with"])
            found.append(
                (args.pop("repository"), args.pop("ref"), args.pop("path", None))
                + (args.pop("token", None),)
            )
            # Nothing else is passed: admitted-tags would widen what is trusted.
            assert args == {}, f"{name}: {step['name']} passes {sorted(args)}"
    assert found == CHECKOUTS[(name, job)]


@pytest.mark.parametrize("name", WORKFLOWS)
def test_nothing_else_fetches_a_chosen_revision(name: str) -> None:
    """actions/checkout may only take its default: the commit that triggered the run."""
    for job in _jobs(name).values():
        for step in job["steps"]:
            if str(step.get("uses", "")).startswith("actions/checkout@"):
                assert not {"ref", "repository"} & set(step.get("with", {})), step
            assert not re.search(
                r"\bgit (?:clone|fetch|pull)\b|\bgh (?:pr checkout|repo clone)\b",
                str(step.get("run", "")),
            ), step.get("name")


@pytest.mark.parametrize("name", ["accept-eie-ceg.yml", "accept-gate-seam.yml"])
def test_no_step_before_the_first_checkout_holds_a_secret(name: str) -> None:
    steps = _jobs(name)["accept"]["steps"]
    first = next(i for i, s in enumerate(steps) if TRUSTED.fullmatch(str(s.get("uses", ""))))
    for step in steps[:first]:
        assert "secrets." not in yaml.safe_dump(step), step.get("name")

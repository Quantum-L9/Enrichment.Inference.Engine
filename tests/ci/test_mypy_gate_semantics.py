"""Regression coverage for the unconditional MyPy merge gate."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
# Target recipes live in Repo.mk; the root Makefile is Core's make-v1 facade.
MAKEFILE = REPO_ROOT / "Repo.mk"
WORKFLOWS = REPO_ROOT / ".github" / "workflows"


def _make_target_recipe(target: str) -> str:
    source = MAKEFILE.read_text(encoding="utf-8")
    match = re.search(
        rf"^{re.escape(target)}:.*\n(?P<recipe>(?:\t.*(?:\n|$))+)",
        source,
        flags=re.MULTILINE,
    )
    assert match, f"missing Repo.mk target {target!r}"
    return match.group("recipe")


def test_make_type_check_has_no_advisory_bypass() -> None:
    recipe = _make_target_recipe("type-check")

    assert "$(PYTHON) -m mypy app --show-error-codes" in recipe
    assert "$(PYTHON) tools/mypy_ratchet.py" in recipe
    assert "set +e" not in recipe
    assert "||" not in recipe
    assert "PR_MYPY_STRICT" not in MAKEFILE.read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
def test_make_type_check_propagates_a_mypy_failure(tmp_path: Path) -> None:
    failing_python = tmp_path / "failing-python"
    failing_python.write_text(
        "#!/bin/sh\n"
        "echo 'app/services/crm/field_mapper.py:1: error: simulated MyPy finding' >&2\n"
        "exit 1\n",
        encoding="utf-8",
    )
    failing_python.chmod(0o755)

    proc = subprocess.run(
        ["make", "type-check", f"PYTHON={failing_python}"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert proc.returncode != 0
    assert "simulated MyPy finding" in proc.stderr


def _workflow_mypy_steps() -> list[tuple[str, str, dict[str, object]]]:
    found = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job_id, job in (data.get("jobs") or {}).items():
            for step in job.get("steps", []):
                if re.search(r"\bmypy\b", str(step.get("run") or "")):
                    found.append((path.name, job_id, step))
    return found


def test_workflow_mypy_steps_have_no_nonblocking_shell_fallback() -> None:
    """Any workflow step that runs MyPy blocks on its findings.

    CI-DEDUP-EIE removed the ci.yml and pr-pipeline.yml lint jobs: Core's
    required `Analyze (central Core)` runs `make check`, whose `type-check`
    leaf is the gate below. A MyPy step added to a workflow again must still
    have no shell fallback.
    """
    for workflow, job_id, step in _workflow_mypy_steps():
        run = str(step["run"])
        assert "||" not in run, f"{workflow}:{job_id}"
        assert step.get("continue-on-error") is not True, f"{workflow}:{job_id}"


def test_mypy_runs_in_the_required_make_check() -> None:
    """The one MyPy owner on a pull request is `make check` (Core Analyze)."""
    recipe = _make_target_recipe("repo-check")
    assert "$(MAKE) --no-print-directory type-check" in recipe


def test_pr_pipeline_has_no_mypy_strict_opt_in() -> None:
    source = (WORKFLOWS / "pr-pipeline.yml").read_text(encoding="utf-8")

    assert "PR_MYPY_STRICT" not in source
    assert "mypy_strict" not in source

# --- L9_META ---
# l9_schema: 1
# origin: engine-specific
# engine: enrichment
# layer: [config]
# tags: [l9-deploy, deployment-profile, staging]
# owner: platform
# status: active
# --- /L9_META ---
"""Staging runs beside production on C2 and shares nothing it can write to.

The contract is one text for both targets, so these tests render it the way
l9-deploy does (``{container}`` in probes, ``str.format_map`` on backup commands)
and run the rendered text itself: the probes in a Python whose
``socket.create_connection`` only reports, the backup scripts with a ``docker``
that only records.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PROJECT = "enrichment-inference-engine"
TARGETS = ("production", "staging")
SUFFIX = {"production": "", "staging": "-staging"}
OTHER = {"production": "staging", "staging": "production"}
SERVICES = {"postgres": ("DATABASE_URL", 5432), "redis": ("REDIS_URL", 6379)}
# A slash and a leading digit: a generated password may hold either.
PASSWORD = "7/not-real"

# What production's container was given while the contract still fixed the addresses.
PRODUCTION_ENVIRONMENT = {
    "L9_NODE_NAME": "enrichment-engine",
    "GATE_URL": "http://constellation-gate-app-1:9000",
    "GATE_INTERNAL_URL": "http://enrichment-inference-engine-app-1:8000",
    "GATE_REGISTRATION_ENABLED": "false",
    "L9_REQUIRE_SIGNATURE": "true",
    "L9_ENFORCE_GATE_ONLY_INGRESS": "true",
    "HOST": "0.0.0.0",
    "L9_ENRICHMENT_PROVIDER": "perplexity",
    "REDIS_URL": "redis://enrichment-inference-engine-redis:6379/0",
    "L9_ENRICHMENT_SWEEP_ENABLED": "false",
    "CONVERGE_GRAPH_SYNC_ENABLED": "false",
    # Tenant-scoped observation premises, declared paired and still off
    # (2026-12-31, increment 5): enablement is a reviewed change to the
    # contract, and the tenant list keeps PlasticOS research untouched.
    "L9_OBSERVATION_PREMISES_ENABLED": "false",
    "L9_OBSERVATION_PREMISES_TENANTS": "l9-ops",
    "L9_SONAR_MODEL_CLAMP": "sonar",
    "L9_SONAR_CONTEXT_CLAMP": "low",
    # EIE sends its own telemetry; FastAPI's exporter beside it would send everything twice.
    "FASTAPI_OTEL_AUTO_CONFIGURE": "false",
}


def _load(path: str) -> dict[Any, Any]:
    return yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))


def _profile() -> dict[str, Any]:
    return _load(".l9/deployment.yaml")


def _container(target: str) -> str:
    """l9-deploy's ``release_container_name``."""
    return f"{PROJECT}{SUFFIX[target]}-app-1"


def _database(target: str, service: str) -> str:
    """The container of a target's PostgreSQL or Redis, as the contract declares it."""
    declared = _profile()["targets"][target]["host"]["prerequisites"]["containers"]
    (name,) = [item["name"] for item in declared if item["name"].endswith(f"-{service}")]
    return name


def _stored(target: str) -> dict[str, str]:
    """The addresses an environment's secret store holds."""
    suffix = SUFFIX[target]
    postgres, redis = _database(target, "postgres"), _database(target, "redis")
    return {
        "DATABASE_URL": f"postgresql+asyncpg://enrich:{PASSWORD}@{postgres}:5432/enrich",
        "REDIS_URL": f"redis://{redis}:6379/0",
        "GATE_URL": f"http://constellation-gate{suffix}-app-1:9000",
        "GATE_INTERNAL_URL": f"http://{_container(target)}:8000",
    }


def _probe(command: list[str], target: str) -> list[str]:
    return [part.replace("{container}", _container(target)) for part in command]


# --- the targets and the settings ---------------------------------------------


def test_staging_differs_from_production_only_in_its_names_and_secrets() -> None:
    """Same host, key and database settings; nothing it can write to is shared."""
    targets = _profile()["targets"]
    renamed = json.loads(
        re.sub(
            rf"{PROJECT}-(postgres|redis)",
            rf"{PROJECT}-staging-\1",
            json.dumps(targets["production"]),
        )
    )
    assert targets["staging"] == {**renamed, "secrets_environment": "staging"}
    for kind in ("containers", "volumes"):
        names = [
            {item["name"] for item in targets[target]["host"]["prerequisites"][kind]}
            for target in TARGETS
        ]
        assert len(names[0]) == 2 and not names[0] & names[1]


def test_the_contract_fixes_no_address_that_differs_per_environment() -> None:
    assert not _stored("staging").keys() & _profile()["runtime"]["environment"].keys()


def test_production_gets_the_settings_it_had() -> None:
    """Compose gives the contract precedence over the store."""
    stored = _stored("production")
    del stored["DATABASE_URL"]  # always came from the store
    assert stored | _profile()["runtime"]["environment"] == PRODUCTION_ENVIRONMENT


# --- the probes ---------------------------------------------------------------


@pytest.mark.parametrize("target", TARGETS)
def test_every_probe_runs_in_the_release_container_of_its_target(target: str) -> None:
    profile = _profile()
    probes = [profile["health"]["startup"], profile["health"]["post_deploy"]]
    probes += [service["probe"] for service in profile["services"].values()]
    for probe in probes:
        command = _probe(probe["command"], target)
        assert command[:5] == ["docker", "exec", _container(target), "python", "-c"]


def _run_service_probe(
    tmp_path: Path, target: str, service: str, stored: dict[str, str], *, down: bool = False
) -> subprocess.CompletedProcess[str]:
    """Run the contract's own probe text; a connection is reported, not made."""
    report = r"sys.stdout.write('connected %s %s\n' % address)"
    answer = "raise socket.gaierror('no such host')" if down else report
    (tmp_path / "sitecustomize.py").write_text(
        "import socket, sys, types\n"
        "def connect(address, timeout):\n"
        f"    {answer}\n"
        "    return types.SimpleNamespace(close=lambda: None)\n"
        "socket.create_connection = connect\n",
        encoding="utf-8",
    )
    command = _probe(_profile()["services"][service]["probe"]["command"], target)
    return subprocess.run(
        [sys.executable, *command[4:]],
        env={"PYTHONPATH": str(tmp_path), "PATH": os.environ["PATH"], **stored},
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("service", SERVICES)
def test_a_service_probe_reaches_its_own_environments_database(
    tmp_path: Path, target: str, service: str
) -> None:
    done = _run_service_probe(tmp_path, target, service, _stored(target))
    port = SERVICES[service][1]
    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout == f"connected {_database(target, service)} {port}\n"


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("service", SERVICES)
@pytest.mark.parametrize(
    "case", ["missing", "empty", "unreadable", "other_environment", "code_default", "host_in_query"]
)
def test_a_service_probe_refuses_any_other_address(
    tmp_path: Path, target: str, service: str, case: str
) -> None:
    name = SERVICES[service][0]
    stored = _stored(target)
    if case == "missing":
        del stored[name]
    else:
        scheme = stored[name].split("://")[0]
        other = _stored(OTHER[target])[name]
        stored[name] = {
            "empty": "",
            "unreadable": f"{scheme}://enrich:x@{_database(target, service)}:not-real/0",
            "other_environment": other,
            "code_default": f"{scheme}://enrich:{PASSWORD}@localhost/0",
            # Both clients connect to the host a query names.
            "host_in_query": f"{scheme}:///0?host={_database(OTHER[target], service)}",
        }[case]
    done = _run_service_probe(tmp_path, target, service, stored)
    assert done.returncode == 1
    assert done.stdout == ""  # nothing was contacted
    assert done.stderr.count("\n") == 1  # one line, no traceback
    assert name in done.stderr
    assert "not-real" not in done.stderr


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("name", ["GATE_URL", "GATE_INTERNAL_URL"])
@pytest.mark.parametrize("case", ["missing", "empty", "no_scheme", "other_environment"])
def test_a_release_is_refused_without_its_own_gate_addresses(
    tmp_path: Path, target: str, name: str, case: str
) -> None:
    """Hosts are compared only: a probe that passes connects to its database and nothing else."""
    stored = _stored(target)
    right = stored.pop(name)
    if case != "missing":
        stored[name] = {
            "empty": "",
            "no_scheme": right.removeprefix("http://"),
            "other_environment": _stored(OTHER[target])[name],
        }[case]
    done = _run_service_probe(tmp_path, target, "redis", stored)
    assert (done.returncode, done.stdout) == (1, "")
    assert done.stderr.count("\n") == 1
    assert name in done.stderr
    assert right.split("/")[2].split(":")[0] in done.stderr  # the host it must name


@pytest.mark.parametrize("service", SERVICES)
def test_an_unreachable_database_fails_without_showing_the_address(
    tmp_path: Path, service: str
) -> None:
    done = _run_service_probe(tmp_path, "staging", service, _stored("staging"), down=True)
    assert done.returncode == 1
    assert "no such host" in done.stderr
    assert "not-real" not in done.stderr
    assert "://" not in done.stderr


# --- the backup commands ------------------------------------------------------

DOCKER_STUB = """#!/bin/sh
printf '%s\\n' "$*" >> "$DOCKER_LOG"
case "$*" in
  *pg_dump*) echo '-- PostgreSQL database dump complete' ;;
  'exec -i '*) cat > /dev/null ;;
  *-tAc*) echo 1 ;;
esac
"""


@pytest.mark.parametrize("target", TARGETS)
def test_backup_commands_address_only_their_own_environment(tmp_path: Path, target: str) -> None:
    tools = tmp_path / "bin"
    tools.mkdir()
    for name, text in {
        "docker": DOCKER_STUB,
        "l9-backup-verify": '#!/bin/sh\ntest -s "$1"\n',
    }.items():
        (tools / name).write_text(text, encoding="utf-8")
        (tools / name).chmod(0o755)
    log = tmp_path / "docker.log"

    def run(command: str) -> tuple[str, list[str]]:
        log.write_text("", encoding="utf-8")
        values = {"project": PROJECT, "environment": target, "request_id": "req-1"}
        argv = [part.format_map(values) for part in _profile()["backup"][command]]
        argv[-1] = (
            argv[-1]
            .replace("/srv/l9/backups", str(tmp_path / "backups"))
            .replace("/usr/local/sbin", str(tools))
        )
        done = subprocess.run(
            argv,
            env={"PATH": f"{tools}:{os.environ['PATH']}", "DOCKER_LOG": str(log)},
            capture_output=True,
            text=True,
            check=False,
        )
        assert done.returncode == 0, done.stderr
        return done.stdout, log.read_text(encoding="utf-8").splitlines()

    dump = tmp_path / "backups" / PROJECT / target / "req-1.sql.gz"
    printed, calls = run("command")
    assert printed == f"{dump}\n"
    assert calls == [
        f"exec {_database(target, 'postgres')} pg_dump --format=plain --no-owner --no-privileges"
        " -U enrich -d enrich"
    ]
    assert sorted(p.name for p in dump.parent.iterdir()) == ["req-1.sql.gz", "req-1.sql.gz.sha256"]

    assert run("verify_command")[1] == []
    _, calls = run("restore_test_command")
    assert calls
    # The throwaway container carries the environment's name; no live one is touched.
    assert all(f"l9-restore-{PROJECT}-{target}" in call for call in calls)
    assert not re.search(r"-app-1|-postgres\b|-redis\b", "\n".join(calls))


# --- the release workflow -----------------------------------------------------


def test_the_release_workflow_offers_every_target() -> None:
    # YAML 1.1 reads the key `on` as true.
    inputs = _load(".github/workflows/l9-release.yml")[True]["workflow_dispatch"]["inputs"]
    assert sorted(inputs["environment"]["options"]) == sorted(_profile()["targets"])


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize(
    ("ref", "allowed"),
    [
        ("refs/tags/v3.1.0", True),
        ("refs/tags/v3.1", False),
        ("refs/tags/v3.1.0-rc1", False),
        ("refs/heads/main", False),
    ],
)
def test_a_release_needs_a_version_tag(target: str, ref: str, allowed: bool) -> None:
    (step,) = _load(".github/workflows/l9-release.yml")["jobs"]["source"]["steps"]
    done = subprocess.run(
        ["bash", "-c", step["run"]],
        env={"PATH": os.environ["PATH"], "TARGET": target, "GITHUB_REF": ref},
        capture_output=True,
        text=True,
        check=False,
    )
    assert (done.returncode == 0) is allowed, done.stderr

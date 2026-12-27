#!/usr/bin/env bash
# Install a dependency profile from uv.lock, the repository's single lock.
#
#   bash tools/deps/install_locked.sh full     # project (editable) + every group
#   bash tools/deps/install_locked.sh runtime  # [project] dependencies + licenses (Dockerfile.prod)
#   bash tools/deps/install_locked.sh group N  # one single-purpose dependency group only (release)
#   bash tools/deps/install_locked.sh uv       # uv only (for `uv lock --check`)
#
# `uv sync --locked` installs exactly the versions uv.lock records and verifies
# every distribution against the sha256 the lock holds; it fails when uv.lock
# no longer matches pyproject.toml instead of re-resolving. The Gate SDK is a
# git source pinned to the commit uv.lock records (scripts/validate_sdk_pin.py);
# every other package installs from a locked wheel
# (tests/unit/test_uv_lock.py). uv itself is installed first from
# tools/deps/uv-bootstrap.txt with pip --require-hashes.
#
# The project is a setuptools package: `full` installs it editable (what
# `pip install -e ".[dev]"` used to do). `runtime` installs its dependencies
# only: the production image runs the app from /app on PYTHONPATH and never
# pip-installs the tree, so its dependency layer needs nothing but
# pyproject.toml and uv.lock.
#
# Core-owned tools (pip, pre-commit, ruff, mypy, pytest) are not in uv.lock
# ([tool.uv] exclude-dependencies). The full profile installs them from
# Quantum-L9/l9-ci-core's installer pins at the commit ci.yml's
# install-consumer-ci step is pinned to (CORE_REF below). Every line must be an
# exact name==version pin.
#
# Target environment: UV_PROJECT_ENVIRONMENT when set (Docker: /opt/venv),
# otherwise the environment of $PYTHON (default: python on PATH), so a CI
# step's later `python -m pytest` sees what was installed.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PYTHON="${PYTHON:-python}"

# Single-purpose groups: installed alone by the one workflow that needs them,
# never part of the development profile.
SINGLE_PURPOSE_GROUPS=(release)

case "${1:-}" in
  full)
    args=(--all-groups)
    for group in "${SINGLE_PURPOSE_GROUPS[@]}"; do args+=(--no-group "$group"); done
    ;;
  runtime) args=(--no-default-groups --group licenses --no-install-project) ;;
  group)
    group="${2:-}"
    if [[ ! " ${SINGLE_PURPOSE_GROUPS[*]} " =~ " ${group} " ]]; then
      echo "usage: $0 group <${SINGLE_PURPOSE_GROUPS[*]// /|}>" >&2; exit 2
    fi
    # --only-group installs that group alone: no project, no default groups.
    args=(--only-group "$group")
    ;;
  uv) args=() ;;
  *) echo "usage: $0 full|runtime|group <name>|uv" >&2; exit 2 ;;
esac

# A venv created by `uv venv` (or `python -m venv --without-pip`) has no pip,
# and the uv bootstrap below needs it. Seed pip from the interpreter's own
# bundled wheel (ensurepip: no network, no resolver); the full profile then
# replaces it with Core's pinned pip.
if ! "$PYTHON" -m pip --version >/dev/null 2>&1; then
  "$PYTHON" -m ensurepip --upgrade >/dev/null
fi

# Keep --require-hashes on this command line. Scorecard's pin probe does not
# follow a bash array, so a split `pip install "${args[@]}"` is an unpinned pipCommand.
"$PYTHON" -m pip install --disable-pip-version-check --quiet --no-deps --require-hashes -r "$ROOT/tools/deps/uv-bootstrap.txt"
[[ "$1" == "uv" ]] && exit 0

if [[ -z "${UV_PROJECT_ENVIRONMENT:-}" ]]; then
  UV_PROJECT_ENVIRONMENT="$("$PYTHON" -c 'import sys; print(sys.prefix)')"
fi
export UV_PROJECT_ENVIRONMENT
export UV_PYTHON_DOWNLOADS=never

# --inexact keeps what the target already holds (pip, uv itself, a runner's
# own packages); --locked refuses a uv.lock that pyproject.toml has outgrown.
"$PYTHON" -m uv sync --project "$ROOT" --locked --inexact "${args[@]}"

case "$1" in
  full) ;;
  *) exit 0 ;;
esac

# The Core commit is the one ci.yml's install-consumer-ci step is pinned to, read
# from that line: a Core bump moves the workflows' pins, and a copy here would be
# left behind. No pin, a moving tag, or two different commits stops the install.
# L9_CI_CORE_REF overrides it. Only this profile needs the workflow file: the
# Docker images install `runtime` and copy no .github/.
if [[ -n "${L9_CI_CORE_REF:-}" ]]; then
  CORE_REF="$L9_CI_CORE_REF"
else
  CORE_REF="$("$PYTHON" - "$ROOT/.github/workflows/ci.yml" <<'PY'
import re
import sys

text = open(sys.argv[1], encoding="utf-8").read()
uses = r"^\s*(?:-\s+)?uses:\s*Quantum-L9/l9-ci-core/\.github/actions/install-consumer-ci@(\S+)"
refs = sorted(set(re.findall(uses, text, re.M)))
if len(refs) != 1 or not re.fullmatch(r"[0-9a-f]{40}", refs[0]):
    sys.exit(f"install_locked: ci.yml must pin install-consumer-ci to one commit, found {refs}")
print(refs[0])
PY
)"
fi
CORE_PINS_URL="https://raw.githubusercontent.com/Quantum-L9/l9-ci-core/${CORE_REF}/.github/actions/install-consumer-ci/requirements-consumer-ci.txt"
pins="$(mktemp)"
trap 'rm -f "$pins"' EXIT
# Python, not curl: the slim Docker base images carry no curl.
# GitHub's file server sometimes answers one runner "503 Backend.max_conn reached"
# for as long as it asks, while other runners get the file. So the same commit's
# archive, which another GitHub service serves, is the second source of each
# round. Any other refusal (a 404) means the commit or path is wrong: it fails at once.
CORE_ARCHIVE_URL="https://codeload.github.com/Quantum-L9/l9-ci-core/tar.gz/${CORE_REF}"
"$PYTHON" - "$CORE_PINS_URL" "$pins" "$CORE_ARCHIVE_URL" <<'PY'
import http.client
import io
import re
import sys
import tarfile
import time
import urllib.error
import urllib.request

url, dest, archive_url = sys.argv[1:]
PINS_PATH = ".github/actions/install-consumer-ci/requirements-consumer-ci.txt"


def fetch(source):
    with urllib.request.urlopen(source, timeout=60) as response:  # noqa: S310 - fixed https URL
        return response.read()


def from_archive():
    with tarfile.open(fileobj=io.BytesIO(fetch(archive_url)), mode="r:gz") as archive:
        for member in archive:
            # The archive has one top folder, <repository>-<commit>.
            if member.isfile() and member.name.partition("/")[2] == PINS_PATH:
                return archive.extractfile(member).read()
    sys.exit(f"install_locked: no {PINS_PATH} in {archive_url}")


def download():
    for wait in (2, 5, 15, None):
        for source, read in ((url, lambda: fetch(url)), (archive_url, from_archive)):
            try:
                return read().decode("utf-8")
            except (OSError, EOFError, tarfile.TarError, http.client.HTTPException) as exc:
                failure = f"{source}: {exc}"
                if isinstance(exc, urllib.error.HTTPError) and exc.code != 429 and exc.code < 500:
                    sys.exit(f"install_locked: cannot download Core's pins from {failure}")
                print(f"install_locked: {failure}", file=sys.stderr)
        if wait is None:
            sys.exit("install_locked: cannot download Core's pins from either source")
        time.sleep(wait)


text = download()
pins = []
for raw in text.splitlines():
    line = raw.strip()
    if not line or line.startswith("#"):
        continue
    if not re.fullmatch(r"[A-Za-z0-9._-]+==[0-9][^\s]*", line):
        sys.exit(f"install_locked: Core pin line is not name==version: {line!r}")
    pins.append(line)
if not pins:
    sys.exit(f"install_locked: no Core pins at {url}")
with open(dest, "w", encoding="utf-8") as stream:
    stream.write("\n".join(pins) + "\n")
print("install_locked: Core tools " + " ".join(pins))
PY

if [[ -x "$UV_PROJECT_ENVIRONMENT/bin/python" ]]; then
  target="$UV_PROJECT_ENVIRONMENT/bin/python"
else
  target="$PYTHON"
fi
# --only-binary :all: as Core's installer does: installing a tool never runs an sdist build.
# --no-config: `uv pip` otherwise reads [tool.uv] from pyproject.toml, whose
# exclude-dependencies drops exactly these tools and reports success.
"$PYTHON" -m uv pip install --no-config --python "$target" --only-binary :all: -r "$pins"
# Fail closed: prove each pin is what the target now imports.
"$target" - "$pins" <<'PY'
import sys
from importlib.metadata import PackageNotFoundError, version

wrong = []
for line in open(sys.argv[1], encoding="utf-8").read().split():
    name, pinned = line.split("==", 1)
    try:
        found = version(name)
    except PackageNotFoundError:
        found = "missing"
    if found != pinned:
        wrong.append(f"{name}: want {pinned}, have {found}")
if wrong:
    sys.exit("install_locked: Core tools not installed: " + "; ".join(wrong))
PY

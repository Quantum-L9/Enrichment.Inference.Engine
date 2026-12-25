# CI/CD Pipeline — Enrichment.Inference.Engine

**Version:** 1.5.0
**Date:** 2026-10-31
**Status:** Active
**Sibling Parity:** Cognitive.Engine.Graphs

---

## Overview

This document describes the production-grade CI/CD pipeline for the Enrichment.Inference.Engine. The pipeline enforces code quality, security, architecture compliance, and deployment automation as a unified governance layer. It is designed for **sibling uniformity** with the Cognitive.Engine.Graphs pipeline so that all L9 constellation nodes share identical engineering standards.

### Local `make pr` ↔ GitHub `pr-pipeline.yml` Parity

| Local | GitHub | Description |
|-------|--------|-------------|
| `make pr-check` | `pr-pipeline.yml` | Local validation: `make agent-check` (8 gates) + `local_pr_pipeline/` guards. Semgrep, Docker integration tests and gitleaks run only in GitHub. |
| `make pr PR_BASE=<ref>` | — | `pr-check`, then publish: the governance `make pr` pushes and opens or updates exactly one PR into `PR_BASE` and reports its URL. Never merges. |

Run **`make pr`** before opening a PR for local validation. The **`pr-pipeline.yml`** is the **intended canonical merge gate** for this repository. Its enforcement in branch protection is **Unknown** — verify in Settings → Branches before relying on it as a hard block.

**Environment variables (local):**
- `PR_SKIP_INTEGRATION=1` — Skip pytest with Postgres/Redis
- `PR_SKIP_SEMGREP=1` — Skip Semgrep policy checks
- `PR_SKIP_L9=1` — Skip L9 constitution/contract checks
- `PR_L9_MINIMAL=1` — Minimal L9 (no select-gates runner)
- `PR_SKIP_GITLEAKS=1` — Skip Gitleaks secret detection
- `ORDER=gate|failfast` — Phase execution order

**GitHub workflow inputs (manual dispatch):**
- `skip_integration` — Skip integration tests
- `skip_semgrep` — Skip Semgrep
- `skip_l9` — Skip L9 checks
- `l9_minimal` — Minimal L9 only

MyPy is always blocking in both local and GitHub validation; every finding
fails the type gate.

The local validation counterpart is `make pr-check` (agent-check plus the `local_pr_pipeline/` guards, via the `pr-guards` target); it never publishes. `make pr PR_BASE=<ref>` runs it and then publishes through the governance ceremony. `PR_BASE` is required and must resolve; a missing or unresolvable base, a failed check, or a missing governance checkout publishes nothing.

---

## Pipeline Architecture

### Workflow Summary

| Workflow | Trigger | Purpose | Blocking |
|----------|---------|---------|----------|
| **`pr-pipeline.yml`** | **PR, Push, Manual** | **Full PR gate (7 phases) — parity with `make pr`** | **Intended yes; enforcement Unknown — see branch protection** |
| `ci.yml` | Push, PR | Main pipeline (validate, lint, semgrep, test, SBOM, scorecard, Gate_SDK channel) | Yes |
| `compliance.yml` | PR (Python changes) | Architecture compliance (terminology, chassis isolation, KB schema, L9 contracts) | Yes |
| `supply-chain.yml` | PR, push, weekly | License compliance, dependency review | Partial |
| `codeql.yml` | PR, push, weekly | GitHub CodeQL semantic analysis | No |
| `docker-build.yml` | Push to main, tags | Build, scan, sign Docker images | No |
| `pr-review-enforcement.yml` | PR opened/sync | PR size limits and review policy | Yes (>1000 lines) |
| `refactoring-validation.yml` | refactor/* branches | Hard gate for refactoring PRs | Yes |
| `docs-sync.yml` | Docs changes | Validate documentation links | No |
| `docs-consistency.yml` | Docs / governance | ADR + INVARIANTS + governance markdown | Yes (if required) |
| `l9-constitution-gate.yml` | PR | Constitution + tier2 contract tests + optional PR-bound diff | Yes (if required) |
| `l9-contract-control.yml` | PR | `l9_contract_control.py` verify / select-gates | Yes (if required) |
| `l9-release.yml` | Manual dispatch on a `v*.*.*` tag | Core release analysis + immutable image, then `l9.release.requested.v2` to `Quantum-L9/l9-deploy` (the sole deploy path) | No |
| `perplexity-code-review.yml` | PR (optional) | Perplexity-assisted review | No |
| `sonarcloud.yml` | Push, PR | SonarQube Cloud analysis + coverage | No (skips if unset) |
| `gitguardian.yml` | Push, PR | GitGuardian ggshield secret scan | Fails with `NOT_EXECUTED` when the API key is missing or rejected, or the API is unreachable |
| `coderabbit-notify.yml` | PR review | CodeRabbit review notifications | No |

### PR Pipeline Phases (pr-pipeline.yml)

The **`pr-pipeline.yml`** workflow is the primary code review gate. It runs 7 parallel/sequential phases that mirror `make pr`:

```
validate → lint ──────┐
    │                 │
    ├─→ semgrep ──────┤
    │                 │
    ├─→ test ─────────┤
    │                 │
    ├─→ compliance ───┼─→ pr-pipeline-gate (fan-in)
    │                 │
    ├─→ l9 ───────────┤
    │                 │
    └─→ docs ─────────┘

Phase Details:
  validate   — Python syntax + workflow YAML + KB YAML
  lint       — Ruff check + format + MyPy type check
  semgrep    — Semgrep policy rules (.semgrep/)
  test       — pytest with coverage (Postgres + Redis services)
  compliance — Terminology guard + chassis isolation + KB schema + L9 contracts
  l9         — Constitution verify + tier2 tests + attestation + select-gates
  docs       — Docs consistency + markdown link check
```

The **`pr-pipeline-gate`** job posts a summary comment on the PR with pass/fail status for each phase.

### CI Pipeline Phases (ci.yml)

```
validate → lint → semgrep → test → sbom → scorecard → ci-gate
    │         │       │        │       │        │          │
    │         │       │        │       │        │          └─ Fan-in: PASS/FAIL
    │         │       │        │       │        └─ OpenSSF Scorecard
    │         │       │        │       └─ SPDX SBOM generation
    │         │       │        └─ pytest with coverage (Postgres + Redis services)
    │         │       └─ Semgrep policy rules (.semgrep/)
    │         └─ Ruff lint + format + MyPy type check
    └─ Python syntax + YAML validation + KB schema
```

The repository-local `Security Scanning` job was removed from both workflows in
the org-CI cutover. Gitleaks, pip-audit and Bandit run in Core's
`security / security` job inside the required `Analyze (central Core)` check
(gitleaks over the pull request's own range), and dependency review runs in
`supply-chain.yml`.

**Advisory `integration` job (ci.yml).** Runs `pytest tests/integration -p no:xdist`
with `EIE_REQUIRE_INTEGRATION=1` against everything those tests otherwise skip
without. It is not in `ci-gate`'s `needs` and is not a required check.

| Provides | Satisfies |
|----------|-----------|
| `redis:7-alpine` service, `REDIS_URL` | `test_redis_idempotency_tenant_isolation.py` |
| `neo4j:5.18-enterprise` service (evaluation licence accepted for CI), `NEO4J_TEST_URI` / `L9_SEAM_NEO4J_URI` | `tests/integration/conftest.py` `neo4j_container`; the seam test's per-tenant `CREATE DATABASE` (Enterprise only) |
| Pinned `Quantum-L9/Cognitive.Engine.Graphs` checkout with `.venv` (its `install_locked.sh runtime`), `CEG_REPO` / `CEG_PYTHON`, `L9_SEAM_CEG_ROOT` | `test_cross_engine_native_release.py`, `test_observed_relationship_producer.py` |
| Pinned `Quantum-L9/Constellation.Gate` checkout with `.venv` (`requirements.lock` + editable package), `L9_SEAM_GATE_ROOT` / `L9_SEAM_GATE_PYTHON` | `test_observed_relationship_producer.py` (seam harness) |
| EIE installed into a real `.venv` (`install_locked.sh full`), `L9_SEAM_EIE_ROOT` | the seam harness and the cross-engine proof, which launch EIE from `<root>/.venv/bin/python` |

Under `EIE_REQUIRE_INTEGRATION=1` (`1`/`true`/`yes`), `tests/conftest.py` turns every
skip under `tests/integration` into a failure (explicit `xfail` is left alone), so a
missing service fails the job instead of passing it vacuously. Without the flag —
the `test` jobs and local runs — skips are unchanged. Peer SHAs are pinned in the
job's `env` (`CEG_SUBJECT_SHA`, `GATE_SUBJECT_SHA`); both private peers are checked out
with `secrets.SDK_TOKEN`.

The cross-engine proof also accepts `L9_CEG_NATIVE_REPO` / `L9_CEG_NATIVE_PYTHON`, the
pinned native CEG subject the hosted `test` jobs already provision, so it runs there too.

**Note:** `ci-quality.yml` and `test.yml` were consolidated into `ci.yml` to eliminate redundant test runs. The `pr-pipeline.yml` workflow provides a unified gate that combines CI + compliance + L9 + docs checks.

---

## Pre-Commit Hooks

Local enforcement runs before code reaches the remote pipeline:

| Hook | Stage | Purpose |
|------|-------|---------|
| `ruff` | commit | Auto-fix lint issues |
| `ruff-format` | commit | Auto-format code |
| `gitleaks` | commit | Block committed secrets |
| `mypy` | commit | Type checking on `app/` |
| `pytest-unit` | commit | Fast unit test subset |
| `block-fastapi-in-engine` | commit | Chassis isolation enforcement |
| `l9-contract-audit` | commit | L9 contract compliance |
| `l9-contract-verify` | push | L9 contract file verification |
| `terminology-guard` | commit | Canonical term enforcement |
| `check-yaml` | commit | YAML validation |
| `end-of-file-fixer` | commit | POSIX compliance |
| `trailing-whitespace` | commit | Clean whitespace |
| `check-added-large-files` | commit | Block files >1MB |

### Installation

```bash
pip install pre-commit
pre-commit install
pre-commit install --hook-type pre-push
```

---

## Configuration

All workflows use **zero-config defaults** that work immediately. Customize via GitHub Repository Variables (Settings → Variables → Actions). See `.github/env.template` for the full list.

### Key Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `PYTHON_VERSION` | `3.12` | Python version for CI |
| `SOURCE_DIR` | `app` | Source directory for coverage and type checks |
| `COVERAGE_THRESHOLD` | `71` | Minimum test coverage percentage |
| `PR_WARN_LINES` | `300` | PR size warning threshold |
| `PR_BLOCK_LINES` | `1000` | PR size blocking threshold |

### Active CI Secrets

See `docs/contracts/config/env-contract.yaml` → `github_actions.secrets` for the authoritative contract.
All active CI secrets are platform-wide (org-level) and require no per-repo secret configuration beyond granting repository access.

| Secret | Scope | Required For |
|--------|-------|-------------|
| `GITGUARDIAN_API_KEY` | platform_wide | GitGuardian ggshield secret scan |
| `SONAR_TOKEN` | platform_wide | SonarCloud analysis |
| `CODECOV_TOKEN` | platform_wide | Coverage upload |
| `PERPLEXITY_API_KEY` | platform_wide | Perplexity PR review |

---

## Sibling Parity

This pipeline is structurally identical to `Cognitive.Engine.Graphs` with engine-specific adaptations:

| Aspect | Graph Engine | Enrichment Engine |
|--------|-------------|-------------------|
| Source directory | `engine/` | `app/` |
| Compliance checks | Cypher injection guard | Chassis isolation guard |
| KB validation | N/A | YAML rule schema validation |
| L9_META engine tag | `graph` | `enrichment` |
| Tool versions | `pyproject.toml` + `uv.lock` (Core toolchain lock) | Same: `pyproject.toml` + `uv.lock` |

---

## Deployment

EIE has one release path and one deploy path, both centralized. This repository
carries no bespoke release or deploy pipeline.

### Release (Core)

`Quantum-L9/l9-repo-template`'s Release schedule runs Core's release engine
(`Quantum-L9/l9-ci-core` `tools/l9_release`) for every repository that commits
`.l9/release.json`. It derives the version from `pyproject.toml`, takes the
release notes from the dated `CHANGELOG.md` section, creates the annotated
`v<MAJOR.MINOR.PATCH>` tag and the GitHub Release, and uploads the reproducible
wheel, sdist and `SHA256SUMS`. To release, merge a dated `CHANGELOG.md` section
with the new `pyproject.toml` version; nothing in this repository tags or
publishes.

### Deploy (l9-deploy)

`Quantum-L9/l9-deploy` is the sole deploy path. Dispatch **L9 Release**
(`.github/workflows/l9-release.yml`) on a `v<MAJOR.MINOR.PATCH>` tag, for
`production` or `staging`: it runs Core's release analysis, publishes one
immutable image from `Dockerfile.prod`, and sends `l9.release.requested.v2` to
l9-deploy, which validates the request against `.l9/deployment.yaml`
(`l9.deployment-profile/v2`) and then deploys it. No separate approval follows
(l9-deploy ADR 0010): dispatching the workflow is the decision to deploy.

Before you dispatch, the target's Infisical environment must hold these three
addresses. The contract used to fix them; a release without one of them is
refused by its service probes, but only after the database migration has run.

| Variable | `prod` | `staging` |
|---|---|---|
| `REDIS_URL` | `redis://enrichment-inference-engine-redis:6379/0` | `redis://enrichment-inference-engine-staging-redis:6379/0` |
| `GATE_URL` | `http://constellation-gate-app-1:9000` | `http://constellation-gate-staging-app-1:9000` |
| `GATE_INTERNAL_URL` | `http://enrichment-inference-engine-app-1:8000` | `http://enrichment-inference-engine-staging-app-1:8000` |

`DATABASE_URL` names `enrichment-inference-engine-postgres` in `prod` and
`enrichment-inference-engine-staging-postgres` in `staging`, each with its own
password. l9-deploy refuses any other host before the backup and the migration.

### Docker Build

`docker-build.yml` builds and scans images on push to `main` and on tags, and
pushes them to `ghcr.io` (branch, SHA, semver, latest). These images are CI
artifacts; deployment uses only the image `l9-release.yml` publishes.

---

## Troubleshooting

**CI Gate fails on lint:** Run `ruff check . --fix && ruff format .` locally before pushing.

**Coverage below threshold:** Add tests for uncovered modules. Check `pytest --cov=app --cov-report=term-missing` locally.

**Pre-commit hooks fail:** Run `pre-commit run --all-files` to see all issues. Fix and re-commit.

**Architecture compliance fails:** Check for FastAPI imports outside `app/api/` and `app/main.py`. Engine modules must remain chassis-agnostic.

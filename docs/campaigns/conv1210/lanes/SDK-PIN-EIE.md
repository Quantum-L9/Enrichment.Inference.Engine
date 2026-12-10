# Lane SDK-PIN-EIE — align EIE's Gate_SDK pin to the qualified release (campaign conv1210)

Brief-Kind: builder

## CONTEXT

Convergence Day 2026-12-10, ARCHITECTURE FROZEN, no new features. First Light
II found "Inconsistent Gate SDK pins". The master directs compatibility-tested
alignment of this CTO's Gate_SDK consumers (Constellation.Gate, CEG, EIE) to
one qualified Gate_SDK version.

Target: v1.3.4 (latest release, 2026-11-24). If the census proves it
unsuitable, report CTO-QUESTION with evidence first.

Do not change EIE's version or its released contracts. #488 and #587 stay
parked: do not touch them.

## SCOPE

Write: Quantum-L9/Enrichment.Inference.Engine only — the files that declare or
lock the Gate_SDK dependency (pyproject, uv.lock, requirements, CI install
steps, .l9/bindings.yaml if it pins a version), plus the lane spec.

Read: Gate_SDK and all consumers.

Non-goals: no SDK code change, no EIE version bump, no feature work, no skip or
xfail.

Stacking base: origin/main.

## SPEC

- P1: the PR body lists every Gate_SDK reference in EIE (file:line, pin style
  and resolved version) before the change.
- P2: every reference resolves to Gate_SDK v1.3.4 in one consistent style
  matching the repo's convention; the lock is regenerated with uv.
- P3: EIE's SDK-exercising tests (unit, contract, in-process integration) pass
  at the PR head; the commands and results are in the PR body. Report the full
  suite as NOT RUN (gate) if the gate blocks it.
- P4: if EIE already pins v1.3.4 consistently, or does not consume Gate_SDK at
  runtime, publish only the lane spec plus the census as an evidence record.
- P5: required CI is green at the PR head and mergeable is clean.

## Census (P1) — EIE at origin/main `5465402`

Gate_SDK tags (`git ls-remote https://github.com/Quantum-L9/Gate_SDK.git`):
`refs/tags/v1` = `refs/tags/v1.3.4` = `5c1cfc2049b7d8d762d6a08289b465929d6f732e`.

| File:line | Role | Pin style | Resolves to |
|---|---|---|---|
| `pyproject.toml:22` | runtime dependency | bare name `constellation-node-sdk` (source below) | v1.3.4 |
| `pyproject.toml:104` | `[tool.uv.sources]` | git, moving major tag `v1` (policy EIE-001, CEG#266) | v1.3.4 (`5c1cfc20`) |
| `uv.lock:171-173` | lock | `version = "1.3.4"`, `git …?tag=v1#5c1cfc20…` | v1.3.4 |
| `uv.lock:331` | lock requires-dist | git, tag `v1` | v1.3.4 |
| `.l9/bindings.yaml:21-35` | binding | channel `v1`, lock `uv.lock`, compared by version | v1.3.4 (via lock) |
| `.github/workflows/ci.yml:91-97` | CI offline check | `scripts/validate_sdk_pin.py` (no direct install allowed anywhere) | — |
| `.github/workflows/ci.yml:1233-1243` | CI networked check | `validate_sdk_pin.py --verify-tag`, `uv lock --check` | — |
| `Dockerfile.prod:11-35` | image build | `tools/deps/install_locked.sh runtime` syncs `uv.lock` | v1.3.4 (via lock) |
| `tests/e2e/gate_loop/rail.py:4523` | integrated rerun judge | names release v1.3.4 = v1 = `5c1cfc20` | v1.3.4 |

No `requirements*.txt` exists. Docs and historical reports (`AGENTS.md:330`,
`FINAL_FINDINGS.md`, `docs/gap-fixes-sdk-README.md`, `reports/…`) are prose,
not install sites; the offline validator enforces that no workflow, Dockerfile
or devcontainer installs the SDK directly.

Verdict: EIE already resolves Gate_SDK to v1.3.4 consistently, in its one
convention (manifest names channel `v1`; the lock records the commit). P4
applies: no manifest or lock change. Changing the manifest to tag `v1.3.4`
would break the repository's recorded convention (pyproject comment, EIE-001,
`tests/unit/test_uv_lock.py:106`, `scripts/validate_sdk_pin.py`).

## Evidence (P3)

At `5465402` plus this spec (installed `constellation_node_sdk-1.3.4`):

- `python scripts/validate_sdk_pin.py` → `PASS EIE declares Quantum-L9/Gate_SDK@v1 (offline) -> 5c1cfc20…`
- `python scripts/validate_sdk_pin.py --verify-tag` → `NETWORK: Quantum-L9/Gate_SDK@v1 == uv.lock 5c1cfc20…`; PASS
- `uv lock --check` → `Resolved 83 packages` (lock current, nothing to regenerate)
- `pytest -q tests/unit/test_sdk_pin.py tests/unit/test_uv_lock.py tests/contracts tests/services/test_gate_registration.py`
  → 2004 passed, 2 skipped. The skips are CEG-checkout conditions
  (`test_native_yaml_integrity.py:474`, `test_observed_association_mirror_contract.py:107`), not SDK.
- Full suite NOT RUN (gate).

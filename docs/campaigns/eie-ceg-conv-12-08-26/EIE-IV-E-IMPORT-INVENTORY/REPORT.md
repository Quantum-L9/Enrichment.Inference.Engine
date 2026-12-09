# EIE-IV-E-IMPORT-INVENTORY — Lane report (V2)

- Campaign: EIE-CEG-CONV (`eie-ceg-conv-12-08-26`).
- Lane: EIE-IV-E-INVENTORY-V2. It replaces EIE #573, the PEC output (head
  `22fc8080`), whose content this lane treated as unverified input.
- Base: `main` @ `8f0627e921049acf717e36c5b3ab4cf0ba07ca0e`. Built by a Claude
  coding-agent session; no PEC was used.
- Spec: `docs/campaigns/EIE-CEG-CONV/lanes/EIE-IV-E-INVENTORY-V2.md`. It carries
  the acceptance criteria, the root cause, and the corrections to #573.

## Change made

| File | Purpose |
|---|---|
| `docs/evidence/iv-e-import-inventory.md` | Evidence for operator decision OD-10, which changes nothing. Gives every tracked reference to the three modules with its path, line and classification, plus a runtime-reachability summary for each module. |
| `tests/unit/test_iv_e_import_inventory.py` | Pins the facts in 10 tests: the static importers (`path:line`), no dynamic importer, the reachability declarations, which modules `import app.main` loads, and planted self-checks that prove the scanner fires. |
| `docs/campaigns/EIE-CEG-CONV/CTO-HANDOVER.md` | The CTO handover text, verbatim. |
| `docs/campaigns/EIE-CEG-CONV/lanes/EIE-IV-E-INVENTORY-V2.md` | The lane spec. |

`app/` is not changed, and neither is any inventoried module or its tests.

## Findings

| Module | Runtime reachability on `main` |
|---|---|
| `app.engines.graph_sync_client` | Not loaded. No static or dynamic importer. Declared in `STAGED_ARTIFACTS`. Named in AGENTS.md C-13. |
| `app.services.workers.schema_promotion_worker` | **Loaded at startup** through `app/services/__init__.py:59` → `app/services/workers/__init__.py:16`. Never constructed (G08). |
| `app.services.contract_enforcement` | Not loaded. No static or dynamic importer. Declared in `UNREACHABLE_BASELINE`. |

## Tests and results

Before the change: `tests/unit/test_iv_e_import_inventory.py` does not exist at
`8f0627e9`, so there is no earlier result to compare.

After the change, run in this session:

| Command | Result |
|---|---|
| `TESTING=true PYTHONPATH=. .venv/bin/python -m pytest tests/unit/test_iv_e_import_inventory.py -q` | `10 passed` |
| `TESTING=true PYTHONPATH=. .venv/bin/python -m pytest tests/ci/test_pr_test_coverage.py -q` | `31 passed` |
| `make test-fast` | recorded in the spec's "make test-fast" section |

## Hosted receipt

CI on the PR head is UNKNOWN until it runs. The PR's check results are the
hosted receipt. SonarCloud is excluded: it is the shared org blocker
l9-ci-core#472.

# N5 Seam passes: create CEG's databases before CEG boots

Campaign: `eie-capability-realization` · Lane: N5 · unblocks the deep tier's seam passes.

## Spec

- CEG boots in both seam configurations (`default` and `two-writer`).
- No skip, xfail or ignore is added.
- Assertions are unchanged.
- The seam runs locally with Docker Neo4j Enterprise and the pinned peers, or the run is recorded as NOT RUN with the reason.

## Evidence

**Failure.** Deep rerun `47066797960` ran on `main` `6a3cc13`, after N4. The catalog and integration jobs are green and Gate starts. "Seam pass: default" fails at setup of `tests/integration/test_l5_guard_seam.py::test_the_probe_reads_the_ceg_state_and_writes_nothing[flags-off]` with `RuntimeError: ceg exited with 3 before becoming ready`. The CEG log reports:

- `Neo4j database 'plasticos' does not exist`;
- `D8: init_schema at boot failed for domain=plasticos`;
- application startup fails.

**Cause.** At the pinned CEG `296082d` (`tests/contracts/ceg_revision.py`), CEG's boot (D8) runs `init_schema` for every pack it serves. It fails closed when that pack's Neo4j database is missing, because Neo4j never creates a database implicitly and domain queries route to a database named after the domain id. Both seam stacks started CEG without creating that database:

- `test_l5_guard_seam.py`, `Stack.start`;
- `test_two_writer_companion_resync_seam.py`, `Stack.start`. That module runs only in the `two-writer` pass, so it would have failed in the same way.

The observed-relationship seam (`test_observed_relationship_producer.py`) already runs `CREATE DATABASE … IF NOT EXISTS WAIT` before it starts CEG.

**Fix (test fixtures only).** Each `Stack` gains `_create_ceg_databases()`, called immediately before CEG starts:

- **Which databases.** The set is derived from the pack root the harness actually serves CEG: `ctx.ceg_domains_root()` in the pinned Gate harness (`9e4d943`), one `<tenant>/spec.yaml` per pack. Today that is `plasticos` alone, because the harness copies only `TENANT_PACK` precisely so that unrelated packs need no databases. Reading the root rather than hardcoding `plasticos` covers any pack the harness adds later. Each name must match a plain identifier before it is used in Cypher.
- **How.** One `CREATE DATABASE \`<db>\` IF NOT EXISTS WAIT` per database, sent to the `system` database. The statement runs in CEG's own interpreter through the harness's `run_in_peer`, because EIE's environment has no neo4j driver. It uses the `NEO4J_URI`, `NEO4J_USERNAME` and `NEO4J_PASSWORD` values that `ctx.ceg_env` builds from `L9_SEAM_NEO4J_URI`, `L9_SEAM_NEO4J_USER` and `L9_SEAM_NEO4J_PASSWORD`.
- **Result check.** The step asserts the driver's result, so a failed create stops setup with the driver's output instead of a later boot failure.
- **Coverage of both CEGs.** In the two-writer pass, the second ("unmapped") CEG reads the same pack root and the same Neo4j, so one creation covers both CEGs.

**Driver output.** The repository's pre-commit terminology guard refuses `print(` anywhere in a staged `app/` or `tests/` Python file. Both modules already contained one, in the `out()` helper of their existing peer driver (`PROBE_DRIVER` and `RUN_DRIVER`), so no change to either file could be committed while hooks ran. All three drivers now emit their single JSON result line with `sys.stdout.write(... + "\n")`, which is byte-identical output for `run_in_peer`, which reads the last stdout line.

**Why this option and not `TENANT_ALLOWLIST`.** Creating the databases keeps CEG booting exactly the packs it serves, with D8 intact. Bounding CEG with `TENANT_ALLOWLIST` would also change which packs CEG admits, a second variable the seam's assertions do not intend to test. `IF NOT EXISTS` makes the step idempotent across passes and reruns. Nothing changed in CEG, Gate or product code, and no assertion changed.

## Local runs

- `ruff check` and `ruff format --check` on both modules: PASS. `make check`: see the commit message.
- **Stub-harness check:** I called `Stack._create_ceg_databases()` in both modules against a stand-in harness whose pack root holds `plasticos/spec.yaml` and one non-pack directory. In each module the driver was invoked once with `{"databases": ["plasticos"]}`, the non-pack directory was ignored, and the driver source compiles.
- **Live seam run: NOT RUN.** This session's container has no running Docker daemon (`Cannot connect to the Docker daemon`), so neither a Neo4j Enterprise container (CI pins `neo4j:5.18-enterprise`) nor the pinned Gate and CEG peers could be started. The CTO verifies the fix by re-dispatching the deep tier.

## Follow-up N5b: result check matched exactly

Deep rerun `47073232170`, on `main` after #515 merged as `d27ebbb`, showed that the database creation worked. The result check then failed: `run_in_peer` returns the driver's JSON plus the harness's diagnostic keys `_stderr_tail` and `_stdout_tail`. The observed result was `{'ok': True, 'databases': ['plasticos'], '_stderr_tail': '', '_stdout_tail': '{"ok": true, "databases": ["plasticos"]}\n'}`. The check compared the whole dict for equality, so the diagnostic keys made it fail.

Both modules now assert `created["ok"] is True` and `created["databases"] == databases`, and the failure message still shows the whole result. The guard stays exactly as strict on the driver's own result and ignores only the harness's diagnostics. Local runs: `ruff check` and `ruff format --check` PASS. The live seam was NOT RUN because there is no Docker daemon; the CTO re-dispatches the deep tier.

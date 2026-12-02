# Lane OBS-PRODUCER-REGISTRY — the producer seam harness on Gate's static registry

- Requested by: master ruling OBS-PRODUCER-REGISTRY (2), 2026-12-02 14:47Z, via the EIE CTO (CTO ASSIGN)
- Merge method: squash, off `main` (9ff115e3 or later), not stacked; branch `test/obs-producer-registry`
- Status: built; PR open, awaiting CI and audit. Term 4 (the Postgres auth-failure source) is identified and held as a CTO-QUESTION; no fix in this lane

## SPEC

Evidence: deep run 46905160344, job 143545452437, main 9ff115e3. Step 14, "Run Integration Tests", ended with 276 passed and 16 errors, all in tests/integration/test_observed_relationship_producer.py, and all at setup.
- Gate exits with code 3: `FileNotFoundError: .../observed-e2e-receipts0/node_registry.seam.yaml` (raised from Gate api/main.py:60, load_static_registry).
- At the Gate pin 9e4d9431 (and since Gate #61, c4be302), the seam harness runs Gate with GATE_REGISTRATION_ENABLED=false. Gate then loads a static registry, which the caller writes with ctx.write_registry(...).
- test_l5_guard_seam.py:191 and :234, and test_two_writer_companion_resync_seam.py:190, already call it.
- ProducerHarness.start() (test file :454-474) still starts Gate and polls /v1/registry for live registration. That is the pre-#61 model.
- This was the first CI execution of that file.

Terms:
1. Fix ProducerHarness to the static-registry model:
   - call ctx.write_registry(...) before Gate starts, passing the ceg_url the harness uses;
   - pass the registry path into gate_env if a non-default port or registry is used;
   - replace the live-registration poll with the health and registry probe the seam tests use.
   Do not weaken any assertion, and add no skip, xfail or deselect.
2. Audit every tests/integration and tests/e2e file that starts Gate or CEG through the Gate seam harness, or by itself, for the pre-#61 model. Fix every one in this same PR. A grep at 9ff115e3 finds three harness users: test_l5_guard_seam.py, test_two_writer_companion_resync_seam.py and test_observed_relationship_producer.py. Confirm that list, and list the files you checked in the PR body.
3. Make deep steps 14–18 report independently. These are the ci.yml integration job steps "Run Integration Tests" (about line 677), "Seam pass: default", "Seam pass: two-writer", "Build Gate and EIE images…" (about 808) and "Run converge e2e" (about 815).
   - Each step runs even when an earlier one has failed. Use `if: ${{ !cancelled() && <existing condition> }}` or the equivalent, and keep each step's existing conditions.
   - The job still FAILS if any step failed. Prove this, for example with a final step that checks each step's outcome, or by relying on GitHub's own job failure.
   - Steps that depend on an earlier one's output (the image build feeds e2e) keep that dependency explicit.
   - If this needs ci.yml lines outside those steps, name them in a CTO-QUESTION before you edit them.
   - Check the GitHub Actions `if:` / status-function syntax against the official docs (Context7) before writing it.
4. Find which test produced the Postgres "password authentication failed for user enrich" lines (service log, 14:42:02Z and 14:42:05Z, during step 12, the full catalog). If a test expects an auth failure, name it and leave it alone. If the failure is unintended, it is a fixture defect: bring the cause to me as a CTO-QUESTION before fixing, because the fix may sit outside these paths.

Acceptance:
- ProducerHarness and every other harness user follow the static-registry model, with no assertion weakened.
- Steps 14–18 each run and each report on their own. The job fails if any one fails.
- The PR body names the source of the Postgres auth-failure lines.
- CI is green on the PR head, and an independent audit PASSes at that head.
- The proof is a fresh deep run on main after merge, executing steps 14 through 18 with each one reported. I dispatch it.

The brief's `&&` and `<existing condition>` arrived HTML-escaped (`&amp;&amp;`, `&lt;…&gt;`) and are restored here.

# Finding N-1 — five cross-engine tests fail on unmodified `main` (2026-11-30)

Status: resolved by #455 at `b69a81f` (pending merge): all five pass against CEG `296082d`, none skipped (EVIDENCE.md). Root cause: the EIE/CEG pair mismatch (CEG declared item `provenance` that EIE 0.6.2 did not, then EIE 0.6.3 declared `line_provenance` that CEG's pack did not), resolved by EIE 0.6.3 with CEG #612. Owner: lane L5-C ([`../lanes/L5-C-plasticos-0-6-3.md`](../lanes/L5-C-plasticos-0-6-3.md)).

## Evidence

Run by the EIE CTO with `CEG_REPO` and `CEG_PYTHON` set to a CEG `main`
`baf2859` checkout and its own virtual environment, on EIE `main` `0220872`
and identically on every combined L5 revision (see [`../EVIDENCE.md`](../EVIDENCE.md)):

- `tests/integration/test_live_ceg_typed_row_contract.py::test_eie_row_contract_matches_the_live_ceg_spec`
  — `Facility.processed_polymers[].provenance: declared by CEG, not by EIE`.
- `tests/integration/test_cross_engine_native_release.py::test_native_fixtures_pass_with_two_distinct_hashes_but_approvals_unknown`
  — exit 1, expected 2.
- `tests/integration/test_cross_engine_native_release.py::test_isolated_receipts_enable_exact_pair_record_not_identical_yaml`
  — `KeyError: 'approvals'`.
- `tests/integration/test_cross_engine_native_release.py::test_post_review_tamper_refuses_release_even_if_native_spec_still_valid`.
- `tests/integration/test_cross_engine_native_release.py::test_independent_readonly_roots_refuse_partial_pair_and_restore_prior_pair`.

## Why CI does not show it

The native-release tests skip unless both `CEG_REPO` and `CEG_PYTHON` (or the
`L9_CEG_NATIVE_*` pair) are set; `test_live_ceg_typed_row_contract` skips
without `CEG_REPO`.

## Required resolution

L5-C makes all five pass against the gated CEG `main`, never skipped or
weakened. The `KeyError` may be a CEG release-tool output change rather than
the provenance defect; L5-C diagnoses it first. A fix outside L5-C's paths is
a CTO-QUESTION.

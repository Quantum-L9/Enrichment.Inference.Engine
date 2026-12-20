# GMP-131

**Task:** Build /Users/ib-mac/.cursor/plans/otel_sdk_disabled_nary_clamp_45b4cac1.plan.md
**Tier:** RUNTIME

## TODOs

- T1:  REPLACE Honor OTEL_SDK_DISABLED in setup_telemetry with an early return before exporter and instrumentor construction
- T2:  REPLACE Set OTEL_SDK_DISABLED=true in tests/conftest.py before tests import app.main
- T3:  REPLACE Keep tests/test_telemetry.py exercising real setup by clearing OTEL_SDK_DISABLED and add a disabled-path test that exporters are skipped
- T4:  REPLACE Add tests/contracts/test_nary_inference_clamp_contract.py pinning _clamp_unit finite clamp, NaN passthrough, and no numpy import

# Dependabot PRs closed 2026-12-02 (owner: "close EIE's dependabot PRs too")

Closed to keep the open-PR count down while the critical path merges. A manually closed Dependabot PR is not recreated for the same version; Dependabot opens a new PR only when a newer version is released. To apply one of these bumps before then, reopen the closed PR (restoring its branch if it was deleted), then comment `@dependabot recreate` on it; this was not done. Nothing was ignored or suppressed. The updates they carried:

- #429 actions-minor-patch group (.github/workflows/ci.yml, release-drafter.yml, sonarcloud.yml):
  - ossf/scorecard-action v2.5.0 fa7117db83c52d787ae5a89f350999701505d78e → v2.6.0 23f22cd43608bae7a1f1fa2603d7314dee9538a5
  - release-drafter/release-drafter v7.10.0 978bb0b30c5ee8cdd332ced253758157150d43f0 → v7.11.0 d1a19e60e81a7e650d00a7de9277f87e439117ea
  - SonarSource/sonarqube-scan-action v8.4.1 e805d875275f728fac1885b413934be6d7c63f65 → v8.5.1 70bad232163b09d998ea0707ee80c0ec80798c16
- #430 python-minor-patch group (pyproject.toml, uv.lock): fastapi 0.163.1→0.165.0; pydantic 2.14.3→2.14.4; pyyaml 6.0.3→6.0.4; redis 8.1.0→8.2.0; perplexityai 0.46.1→0.49.0; coverage 7.17.3→7.17.5
- #431 types-pyyaml 6.0.12.20261113 → 6.0.12.20261122 (uv.lock)

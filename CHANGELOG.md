# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [1.2.1] - 2026-12-17

### Fixed

- `workflow-lint.yml` checks out `edge-dash/b-team-checks` at `checks_ref` into `.bteam-checks` under `workflow_call` so caller repos do not need vendored `ci/*.py`.
- README caller examples use the correct `permissions` (including `pull-requests: write` for first-red-guard).
- Removed duplicate `pull_request` trigger on `workflow-lint.yml` that cancelled runs (lint now runs via `workflow_call` only).

### Added

- Caller sim workflow and `tests/simulate_caller_workflow_lint.py` to catch missing script checkout regressions.

## [1.2.0] - 2026-12-16

### Added

- `ci/guard-weakening.py` — broader “faked green” detection (CI shell masks, coverage/lint loosening, suppressions, test env branching).
- Reusable `workflow-lint.yml` — actionlint (pinned binary + checksum) and zizmor (pinned).
- `ci/workflow_hygiene.py` — unpinned actions, permissions, timeouts, PR concurrency hygiene.
- `CHANGELOG.md`, `docs/RELEASING.md`, `AGENTS.md`, optional `.pre-commit-hooks.yaml`.
- Report-only aware behavior across new checks; findings use `BTEAM_FINDING` + `bteam-findings` artifact.

### Changed

- `first-red-guard` keys on head SHA + workflow; clears `retry-ok` after one use; report-only aware.
- `safe-merge.sh` accepts `--match-head-commit` for the reviewed SHA.
- `launch-guard.py` reads policy from base ref; requires `task_id`; rejects fast variant.
- `weekly-findings.py` groups by repo/rule with counts and “would have blocked”.
- All workflows in this repo pin third-party actions to full commit SHAs.
- `unit-tests.yml` adds Python cache, workflow lint job, hygiene self-check.

## [1.1.0] - 2026-12-16

### Added

- `report_only` input on reusable workflows; `BTEAM_FINDING` lines and `bteam-findings` artifact.
- `ci/bteam_findings.py`, `bin/weekly-findings.py`, prepush `--report-only` mode.

## [1.0.0] - 2026-12-16

### Added

- Initial checks: safe merge, prepush, actions hygiene, launch guard, first-red breaker, weakened-test detector, `config/repos.json` and reusable workflows.

[1.2.1]: https://github.com/edge-dash/b-team-checks/compare/v1.2.0...v1.2.1
[1.2.0]: https://github.com/edge-dash/b-team-checks/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/edge-dash/b-team-checks/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/edge-dash/b-team-checks/releases/tag/v1.0.0
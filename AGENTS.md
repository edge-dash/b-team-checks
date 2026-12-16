# Agent contract (b-team-checks)

Short rules for coding agents working in B Team app repos or this checks repo.

## Before you push

1. Run **prepush** from the app repo root: `path/to/b-team-checks/bin/prepush-check.sh <repo-key>` (or use report-only during adoption: `--report-only` / `BTEAM_REPORT_ONLY=1`).
2. Stop on **first red** CI — do not push a train of fixes; report and wait (unless a human added `retry-ok`).
3. Never merge with **`--admin`** or bypass protections.

## Merges (humans / box)

Use `bin/safe-merge.sh` with `--match-head-commit <reviewed SHA>` after checks are green on that exact commit. Risky paths need the owner's quoted `--his-merge` message.

## Launches

`bin/launch-guard.py` must pass: explicit model, `fast` false, `task_id` set, policy read from `main`.

## This repo

- Add tests (positive + negative) for every new rule.
- Respect **`report_only`**: emit `BTEAM_FINDING` + artifact; do not fail jobs when report-only is true.
- Pin third-party Actions to full SHAs. Do not tag or release from the agent unless explicitly asked.
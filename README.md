# b-team-checks

Shared, versioned guard scripts and reusable GitHub Actions workflows for B Team repos.

**Public repo** — no secrets, tokens, or internal data. Pin consumers to **`v1.2.0`** (or a commit SHA). The floating tag **`v1`** is frozen at **1.0**; see `CHANGELOG.md` and `docs/RELEASING.md`.

## Layout

| Path | Check | Where it runs |
| --- | --- | --- |
| `bin/safe-merge.sh` | Safe merge helper (green checks, main health, risky paths) | Box (`gh`) |
| `bin/prepush-check.sh` | Pre-push commands + markers / optional hook | Local clone |
| `bin/actions-hygiene.py` | Actions usage report (read-only) | Box (`gh`) |
| `bin/launch-guard.py` | Cloud-agent launch policy | Box |
| `ci/first-red-breaker.sh` | First-red circuit breaker (CI half) | GitHub Actions |
| `ci/weakened-tests.py` | Weakened-test detector | GitHub Actions |
| `ci/bteam_findings.py` | Annotations + summary + JSON artifact helper | GitHub Actions |
| `bin/weekly-findings.py` | Weekly findings rollup (`gh` + artifacts) | Box |
| `config/repos.json` | Per-repo prepush, risky paths, test globs, main CI names |
| `config/launch-policy.json` | Allowed models, escalation rules |
| `config/hygiene.json` | Repos scanned by hygiene script |

Labels referenced (created on **app** repos in phase 2): `retry-ok`, `test-change-reviewed`.

## Reusable workflows (phase 2 callers)

Pin `ref` to the same tag as **`checks_ref`** (e.g. **`v1.2.1`** or **`v1.2.0`**). The floating tag **`v1`** stays frozen at 1.0.

### Caller permissions

Reusable workflows run in the **caller** repository context. Pass the `permissions` below on each `uses:` job (narrower caller defaults cause `startup_failure`).

| Reusable workflow | Required `permissions` on the calling job |
| --- | --- |
| `first-red-guard.yml` | `actions: read`, `pull-requests: write`, `contents: read` |
| `test-integrity.yml` | `contents: read`, `pull-requests: read` |
| `workflow-lint.yml` | `contents: read` |

`pull-requests: write` on first-red-guard is required so the guard can remove the `retry-ok` label after it is consumed once.

### Report-only mode (one-week adoption)

Set `report_only: true` on reusable workflow calls. Checks still run the same detection, but the job **always succeeds** (no red check, no merge/push block). Findings appear as `::warning::` annotations, lines like `BTEAM_FINDING {"repo":...}` in the job summary, and a `bteam-findings` artifact (JSON, 14-day retention).

- **Do not** use `needs: [first_red_guard]` while report-only is enabled — heavy jobs must not wait on the guard.
- `first-red-guard` exposes `would_block` (`true`/`false`) if you want telemetry without blocking.

### First-red guard

Blocks heavy CI when this branch already had a failing run of the same workflow (P23). Skipped when the PR has label `retry-ok`.

**Enforcing (default):**

```yaml
jobs:
  first_red_guard:
    if: github.event_name == 'pull_request'
    uses: edge-dash/b-team-checks/.github/workflows/first-red-guard.yml@v1.2.0
    permissions:
      actions: read
      pull-requests: write
      contents: read
    with:
      workflow_file: ci.yml
      workflow_name: ci
      checks_ref: v1.2.0

  checks:
    needs: [first_red_guard]
    # ...
```

**Report-only (app repos — brea, certifyrep, wholesale-deals, setupedge):**

```yaml
jobs:
  first_red_guard:
    if: github.event_name == 'pull_request'
    uses: edge-dash/b-team-checks/.github/workflows/first-red-guard.yml@v1.2.0
    permissions:
      actions: read
      pull-requests: write
      contents: read
    with:
      workflow_file: ci.yml
      workflow_name: ci
      checks_ref: v1.2.0
      report_only: true

  checks:
    # no needs: first_red_guard in report-only mode
    # ...
```

### Test integrity

Fails when tests are weakened unless label `test-change-reviewed` is set **and** the PR body has a `Test changes` section.

**Enforcing:**

```yaml
name: Test integrity
on:
  pull_request:
    types: [opened, synchronize, reopened, labeled, unlabeled]

concurrency:
  group: test-integrity-${{ github.ref }}
  cancel-in-progress: true

permissions:
  contents: read
  pull-requests: read

jobs:
  integrity:
    if: github.event_name == 'pull_request'
    uses: edge-dash/b-team-checks/.github/workflows/test-integrity.yml@v1.2.0
    with:
      repo_key: brea
      checks_ref: v1.2.0
```

**Report-only:**

```yaml
jobs:
  integrity:
    if: github.event_name == 'pull_request'
    uses: edge-dash/b-team-checks/.github/workflows/test-integrity.yml@v1.2.0
    with:
      repo_key: brea
      checks_ref: v1.2.0
      report_only: true
```

`repo_key` values shipped today: `brea`, `certifyrep`, `wholesale-deals`, `setupedge`, `b-team-operating-manual`.

### Workflow lint

Lint caller `.github/workflows` with actionlint, zizmor, and hygiene rules. Scripts always come from `edge-dash/b-team-checks` at `checks_ref` (`.bteam-checks` checkout inside the job); callers do not vendor `ci/*.py`.

```yaml
jobs:
  workflow_lint:
    uses: edge-dash/b-team-checks/.github/workflows/workflow-lint.yml@v1.2.0
    permissions:
      contents: read
    with:
      checks_ref: v1.2.0
      report_only: true
```

### Alternative: checkout scripts in a job step

```yaml
- uses: actions/checkout@v4
  with:
    repository: edge-dash/b-team-checks
    ref: v1
    path: b-team-checks
- run: bash b-team-checks/ci/first-red-breaker.sh
  env:
    REPO: ${{ github.repository }}
    BRANCH: ${{ github.head_ref }}
    WORKFLOW_FILE: ci.yml
    LABELS: ${{ join(github.event.pull_request.labels.*.name, ',') }}
    GH_TOKEN: ${{ github.token }}
```

## Box scripts

### `bin/safe-merge.sh`

```bash
export BTEAM_CHECKS_ROOT=/path/to/b-team-checks   # optional if run from clone
cd /path/to/app-clone
bash "$BTEAM_CHECKS_ROOT/bin/safe-merge.sh" konstantinbozukov/brea 42 <head-sha> --dry-run
```

Requires `gh` auth. For repos with no CI (`setupedge`), run `prepush-check.sh` first so `.git/bteam-prepush/<sha>` exists.

### `bin/prepush-check.sh`

From app repo root (with `BTEAM_CHECKS_ROOT` or scripts copied):

```bash
bash /path/to/b-team-checks/bin/prepush-check.sh brea
bash /path/to/b-team-checks/bin/prepush-check.sh --install brea
```

Report-only (always exit 0; append `BTEAM_FINDING` lines to `.git/bteam-prepush/findings.log`):

```bash
bash /path/to/b-team-checks/bin/prepush-check.sh --report-only brea
# or: BTEAM_REPORT_ONLY=1 bash .../prepush-check.sh brea
```

### `bin/weekly-findings.py`

Read-only rollup of `bteam-findings` artifacts from GitHub Actions (requires `gh` and `GH_TOKEN`):

```bash
export GH_TOKEN=...   # repo read + actions read on app repos
python3 /path/to/b-team-checks/bin/weekly-findings.py \
  konstantinbozukov/brea konstantinbozukov/certifyrep \
  --days 7
```

### `bin/actions-hygiene.py`

```bash
python3 bin/actions-hygiene.py --root .
```

### `bin/launch-guard.py`

```bash
python3 bin/launch-guard.py --request launch.json
```

## Tests

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -v
bash -n ci/first-red-breaker.sh bin/safe-merge.sh bin/prepush-check.sh
python3 -m py_compile ci/bteam_findings.py bin/weekly-findings.py
```

CI runs the same on every PR (`Unit tests` workflow).

## Adoption checklist (phase 2, per app repo)

1. Add `first_red_guard` job via reusable workflow; set `workflow_file` to your main PR workflow.
2. Add `test-integrity` workflow (skip for `setupedge` until tests exist).
3. Vendor or document `prepush-check.sh` wrapper under `scripts/bteam/`.
4. Create labels `retry-ok` and `test-change-reviewed`.
5. Confirm `config/repos.json` risky paths / test globs for that repo (open PR here if adjustments are needed).
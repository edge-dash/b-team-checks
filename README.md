# b-team-checks

Shared, versioned guard scripts and reusable GitHub Actions workflows for B Team repos.

**Public repo** — no secrets, tokens, or internal data. Pin consumers to tag `v1` after release.

## Layout

| Path | Check | Where it runs |
| --- | --- | --- |
| `bin/safe-merge.sh` | Safe merge helper (green checks, main health, risky paths) | Box (`gh`) |
| `bin/prepush-check.sh` | Pre-push commands + markers / optional hook | Local clone |
| `bin/actions-hygiene.py` | Actions usage report (read-only) | Box (`gh`) |
| `bin/launch-guard.py` | Cloud-agent launch policy | Box |
| `ci/first-red-breaker.sh` | First-red circuit breaker (CI half) | GitHub Actions |
| `ci/weakened-tests.py` | Weakened-test detector | GitHub Actions |
| `config/repos.json` | Per-repo prepush, risky paths, test globs, main CI names |
| `config/launch-policy.json` | Allowed models, escalation rules |
| `config/hygiene.json` | Repos scanned by hygiene script |

Labels referenced (created on **app** repos in phase 2): `retry-ok`, `test-change-reviewed`.

## Reusable workflows (phase 2 callers)

Pin `ref` to tag **`v1`** (after Konstantin tags `main`).

### First-red guard

Blocks heavy CI when this branch already had a failing run of the same workflow (P23). Skipped when the PR has label `retry-ok`.

```yaml
jobs:
  first_red_guard:
    if: github.event_name == 'pull_request'
    uses: edge-dash/b-team-checks/.github/workflows/first-red-guard.yml@v1
    permissions:
      actions: read
      pull-requests: read
      contents: read
    with:
      workflow_file: ci.yml          # file under .github/workflows/
      workflow_name: ci               # optional fallback display name
      checks_ref: v1

  checks:
    needs: [first_red_guard]
    # ...
```

### Test integrity

Fails when tests are weakened unless label `test-change-reviewed` is set **and** the PR body has a `Test changes` section.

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
    uses: edge-dash/b-team-checks/.github/workflows/test-integrity.yml@v1
    with:
      repo_key: brea    # key in config/repos.json
      checks_ref: v1
```

`repo_key` values shipped today: `brea`, `certifyrep`, `wholesale-deals`, `setupedge`, `b-team-operating-manual`.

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
```

CI runs the same on every PR (`Unit tests` workflow).

## Adoption checklist (phase 2, per app repo)

1. Add `first_red_guard` job via reusable workflow; set `workflow_file` to your main PR workflow.
2. Add `test-integrity` workflow (skip for `setupedge` until tests exist).
3. Vendor or document `prepush-check.sh` wrapper under `scripts/bteam/`.
4. Create labels `retry-ok` and `test-change-reviewed`.
5. Confirm `config/repos.json` risky paths / test globs for that repo (open PR here if adjustments are needed).
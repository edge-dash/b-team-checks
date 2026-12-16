#!/usr/bin/env bash
# Check 1: refuse unsafe merges. Uses gh + config from b-team-checks root.
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT="${BTEAM_CHECKS_ROOT:-$SCRIPT_DIR/..}"
CONFIG="${ROOT}/config/repos.json"

usage() {
  echo "Usage: safe-merge.sh <owner/repo> <pr-number> [--match-head-commit <reviewed SHA>] [--method squash|merge|rebase] [--his-merge \"quote\"] [--dry-run]" >&2
  echo "  Legacy: safe-merge.sh <owner/repo> <pr-number> <expected-head-sha> ..." >&2
  exit 2
}

die() { echo "safe-merge refused: $*" >&2; exit 1; }

for arg in "$@"; do
  [[ "$arg" == *"--admin"* ]] && die "no admin path"
done
[[ -n "${SAFE_MERGE_ADMIN:-}" ]] && die "SAFE_MERGE_ADMIN is set"

[[ $# -lt 2 ]] && usage
REPO_SLUG=$1
PR_NUM=$2
shift 2
METHOD=squash
HIS_MERGE=""
DRY_RUN=false
EXPECTED_SHA=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --match-head-commit) EXPECTED_SHA=$2; shift 2 ;;
    --method) METHOD=$2; shift 2 ;;
    --his-merge) HIS_MERGE=$2; shift 2 ;;
    --dry-run) DRY_RUN=true; shift ;;
    *)
      if [[ -z "$EXPECTED_SHA" && "$1" =~ ^[0-9a-f]{40}$ ]]; then
        EXPECTED_SHA=$1
        shift
      else
        die "unknown arg $1"
      fi
      ;;
  esac
done

[[ -z "$EXPECTED_SHA" ]] && die "missing reviewed head SHA (--match-head-commit or positional)"

repo_name=${REPO_SLUG##*/}
REPO_CFG=$(python3 -c "
import json,sys
cfg=json.load(open('$CONFIG'))
print(json.dumps(cfg.get('$repo_name', {})))
")

[[ "$REPO_CFG" == "{}" ]] && die "no config for repo key $repo_name"

pr_json=$(gh pr view "$PR_NUM" --repo "$REPO_SLUG" --json state,isDraft,headRefOid,labels 2>/dev/null) || die "cannot load PR"
state=$(echo "$pr_json" | python3 -c "import json,sys; print(json.load(sys.stdin)['state'])")
draft=$(echo "$pr_json" | python3 -c "import json,sys; print(json.load(sys.stdin)['isDraft'])")
head_sha=$(echo "$pr_json" | python3 -c "import json,sys; print(json.load(sys.stdin)['headRefOid'])")
labels=$(echo "$pr_json" | python3 -c "import json,sys; print(','.join(l['name'] for l in json.load(sys.stdin).get('labels',[])))")

[[ "$state" != "OPEN" ]] && die "PR not open ($state)"
[[ "$draft" == "True" || "$draft" == "true" ]] && die "PR is draft"
[[ "$head_sha" != "$EXPECTED_SHA" ]] && die "head SHA mismatch (expected $EXPECTED_SHA got $head_sha)"

# Checks on head SHA
checks_json=$(gh pr checks "$PR_NUM" --repo "$REPO_SLUG" --json name,state,bucket 2>/dev/null || echo "[]")
bad_checks=$(echo "$checks_json" | python3 -c "
import json,sys
items=json.load(sys.stdin)
bad_bucket={'fail','pending','cancel'}
bad_state={'FAILURE','CANCELLED','TIMED_OUT','ACTION_REQUIRED','STARTUP_FAILURE','STALE'}
for c in items:
    b=c.get('bucket','')
    s=c.get('state','')
    if b in bad_bucket or s in bad_state:
        print(c.get('name'), b or s)
" || true)

main_wfs=$(echo "$REPO_CFG" | python3 -c "import json,sys; print(' '.join(json.load(sys.stdin).get('main_ci_workflows',[])))")
no_ci=$([[ -z "$main_wfs" ]] && echo true || echo false)

if [[ -z "$checks_json" || "$checks_json" == "[]" ]]; then
  if [[ "$no_ci" == "true" ]]; then
    git_dir=$(git rev-parse --git-dir 2>/dev/null || echo ".git")
    [[ -f "${git_dir}/bteam-prepush/${EXPECTED_SHA}" ]] || die "no CI checks and no local pre-push marker for SHA (run prepush-check from app clone)"
  fi
fi

if [[ -n "$bad_checks" ]]; then
  die "checks not green on head SHA:\n$bad_checks"
fi

fixes_main=false
[[ ",$labels," == *",fixes-main,"* ]] && fixes_main=true

default_branch=$(echo "$REPO_CFG" | python3 -c "import json,sys; print(json.load(sys.stdin).get('default_branch','main'))")

if [[ -n "$main_wfs" && "$fixes_main" != "true" ]]; then
  for wf in $main_wfs; do
    wf_path=$(gh api "repos/${REPO_SLUG}/actions/workflows" --jq ".workflows[] | select(.name == \"$wf\" or .path == \".github/workflows/${wf}.yml\" or .path == \".github/workflows/${wf}.yaml\") | .path" 2>/dev/null | head -1)
  if [[ -z "$wf_path" ]]; then
    wf_path=$(gh api "repos/${REPO_SLUG}/actions/workflows" --jq ".workflows[] | select(.name|ascii_downcase|contains(\"$(echo "$wf" | tr '[:upper:]' '[:lower:]')\")) | .path" 2>/dev/null | head -1)
  fi
    [[ -z "$wf_path" ]] && continue
    seg=$(basename "$wf_path")
    runs=$(gh api "repos/${REPO_SLUG}/actions/workflows/${seg}/runs?branch=${default_branch}&per_page=5" 2>/dev/null || echo '{"workflow_runs":[]}')
    conclusion=$(echo "$runs" | python3 -c "
import json,sys
runs=(json.load(sys.stdin).get('workflow_runs') or [])
completed=[r for r in runs if r.get('status')=='completed']
if not completed:
    print('unknown')
    sys.exit(0)
latest=completed[0]
c=latest.get('conclusion')
print(c or 'unknown')
if c in ('failure','timed_out'):
    sys.exit(1)
if c=='cancelled':
    sys.exit(2)
")
    red_main=$?
    if [[ $red_main -eq 2 ]]; then
      prev=$(echo "$runs" | python3 -c "
import json,sys
runs=[r for r in json.load(sys.stdin).get('workflow_runs',[]) if r.get('status')=='completed']
if len(runs)<2:
    sys.exit(1)
c=runs[1].get('conclusion')
sys.exit(0 if c=='success' else 1)
")
      [[ $prev -ne 0 ]] && die "default branch CI unknown (latest cancelled, previous not green) for workflow $wf"
    elif [[ $red_main -ne 0 ]]; then
      die "default branch latest run failed for workflow $wf (label fixes-main to merge a fix)"
    fi
  done
fi

# Risky paths
files=$(gh pr diff "$PR_NUM" --repo "$REPO_SLUG" --name-only 2>/dev/null || true)
risky=$(printf '%s\n' "$files" | python3 -c "
import json, sys, fnmatch
config_path, repo_name = '''$CONFIG''', '''$repo_name'''
files = [l for l in sys.stdin.read().splitlines() if l.strip()]
cfg = json.load(open(config_path))[repo_name]
risky_paths = cfg.get('risky_paths', [])
rf = cfg.get('risky_if_user_facing', [])
def match(path, patterns):
    path = path.replace(chr(92), '/')
    for p in patterns:
        g = p.replace('**', '*')
        if fnmatch.fnmatch(path, g):
            return True
        if p.endswith('/**') and path.startswith(p[:-3]):
            return True
    return False
hits = []
for f in files:
    if match(f, risky_paths):
        hits.append(('risky', f))
        continue
    if match(f, rf):
        low = f.lower()
        if '/docs/' in low or low.endswith('.md') or 'test' in low or 'spec' in low:
            continue
        hits.append(('user-facing', f))
for kind, f in hits:
    print(f'{kind}:{f}')
")

if [[ -n "$risky" && -z "$HIS_MERGE" ]]; then
  die "risky path changes without --his-merge:\n$risky"
fi

if [[ -n "$HIS_MERGE" && -n "$risky" ]]; then
  mkdir -p "${HOME}/.local/state/bteam"
  printf '%s PR=%s SHA=%s quote=%s\n' "$(date -Iseconds)" "$PR_NUM" "$EXPECTED_SHA" "$HIS_MERGE" >> "${HOME}/.local/state/bteam/safe-merge.log"
fi

if [[ "$DRY_RUN" == "true" ]]; then
  echo "safe-merge dry-run: would merge $REPO_SLUG#$PR_NUM at $EXPECTED_SHA method=$METHOD"
  exit 0
fi

result=$(gh api -X PUT "repos/${REPO_SLUG}/pulls/${PR_NUM}/merge" \
  -f sha="$EXPECTED_SHA" -f merge_method="$METHOD" 2>&1) || die "merge API failed: $result"
# GitHub merge API uses sha= expected head; --match-head-commit documents reviewed SHA contract

merge_sha=$(echo "$result" | python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('sha',''))" 2>/dev/null || true)
echo "Merged. commit=${merge_sha:-(see gh)}"
echo "FYI for Chieftain: low-risk merge $REPO_SLUG#$PR_NUM $EXPECTED_SHA"
exit 0
#!/usr/bin/env bash
# Check 2 local half: run prepush commands and maintain markers / optional hook.
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT="${BTEAM_CHECKS_ROOT:-$(cd "$SCRIPT_DIR/.." && pwd)}"
CONFIG="${ROOT}/config/repos.json"

usage() {
  echo "Usage: prepush-check.sh <repo-key>   # from repo root" >&2
  echo "       prepush-check.sh --report-only <repo-key>" >&2
  echo "       prepush-check.sh --install <repo-key>  # install pre-push hook" >&2
  echo "  Env: BTEAM_REPORT_ONLY=1 same as --report-only" >&2
  exit 2
}

REPORT_ONLY=false
if [[ "${BTEAM_REPORT_ONLY:-}" == "1" || "${BTEAM_REPORT_ONLY:-}" == "true" ]]; then
  REPORT_ONLY=true
fi

FINDINGS_COUNT=0

log_finding() {
  local check=$1
  local detail=$2
  FINDINGS_COUNT=$((FINDINGS_COUNT + 1))
  local repo_slug=${BTEAM_REPO:-unknown}
  local marker_dir
  marker_dir="$(git rev-parse --git-dir 2>/dev/null)/bteam-prepush"
  mkdir -p "$marker_dir"
  local log="${marker_dir}/findings.log"
  local ts
  ts=$(date -Iseconds)
  printf '%s check=%s detail=%s\n' "$ts" "$check" "$detail" >> "$log"
  printf 'BTEAM_FINDING {"repo":"%s","check":"%s","severity":"error","detail":"%s"}\n' \
    "$repo_slug" "$check" "$detail"
}

install_hook() {
  local key=$1
  local hook="${GIT_DIR:-$(git rev-parse --git-dir)}/hooks/pre-push"
  cat > "$hook" <<EOF
#!/usr/bin/env bash
set -euo pipefail
export BTEAM_CHECKS_ROOT="${ROOT}"
exec "${SCRIPT_DIR}/prepush-check.sh" --hook "${key}" "\$@"
EOF
  chmod +x "$hook"
  echo "Installed pre-push hook -> $hook"
}

run_commands() {
  local key=$1
  mapfile -t cmds < <(python3 -c "
import json
cfg=json.load(open('$CONFIG'))['$key']
for c in cfg.get('prepush', []):
    print(c)
")
  heavy_map=$(python3 -c "
import json
cfg=json.load(open('$CONFIG'))['$key']
import pprint
pprint.pprint(cfg.get('prepush_heavy_if_paths', {}))
" 2>/dev/null || echo "{}")

  changed=$(git diff --name-only origin/main...HEAD 2>/dev/null || git diff --name-only HEAD~1 2>/dev/null || echo "")

  for cmd in "${cmds[@]}"; do
    [[ -z "$cmd" ]] && continue
    needs_run=true
    if python3 -c "
import ast, fnmatch, sys
heavy = $heavy_map
cmd = '''$cmd'''
changed = '''$changed'''.splitlines()
if cmd not in heavy:
    sys.exit(0)
patterns = heavy[cmd]
for path in changed:
    for p in patterns:
        p = p.replace('**','*')
        if fnmatch.fnmatch(path.replace(chr(92),'/'), p) or any(path.startswith(x.rstrip('*')) for x in patterns):
            sys.exit(0)
sys.exit(1)
" 2>/dev/null; then
      :
    else
      echo "skip heavy prepush (no matching paths): $cmd"
      continue
    fi
    echo ">> $cmd"
    if $REPORT_ONLY; then
      set +e
      bash -c "$cmd"
      st=$?
      set -e
      if [[ $st -ne 0 ]]; then
        log_finding prepush-command "command failed ($st): $cmd"
      fi
    else
      bash -c "$cmd"
    fi
  done
}

hook_mode=false
if [[ "${1:-}" == "--report-only" ]]; then
  REPORT_ONLY=true
  shift
fi
if [[ "${1:-}" == "--install" ]]; then
  [[ $# -lt 2 ]] && usage
  install_hook "$2"
  exit 0
fi
if [[ "${1:-}" == "--hook" ]]; then
  hook_mode=true
  shift
fi

[[ $# -lt 1 ]] && usage
REPO_KEY=$1

cd "$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "not in a git repo" >&2; exit 1; }

BTEAM_REPO=$(git remote get-url origin 2>/dev/null | sed -E 's#.*github.com[:/](.+/.+?)(\.git)?$#\1#' || echo "unknown")

if $hook_mode; then
  if $REPORT_ONLY; then
    echo "report-only: pre-push hook not enforcing markers or CI red runs."
    exit 0
  fi
  while read -r _remote _url; do
    :
  done
  local_sha=$(git rev-parse HEAD)
  marker_dir="$(git rev-parse --git-dir)/bteam-prepush"
  marker="${marker_dir}/${local_sha}"
  if [[ ! -f "$marker" ]]; then
    echo "pre-push refused: no pre-push marker for $local_sha. Run: prepush-check.sh $REPO_KEY" >&2
    exit 1
  fi
  branch=$(git rev-parse --abbrev-ref HEAD)
  if command -v gh >/dev/null 2>&1; then
    remote=$(git remote get-url origin 2>/dev/null | sed -E 's#.*github.com[:/](.+/.+?)(\.git)?$#\1#')
    labels=""
    red=$(GH_TOKEN="${GH_TOKEN:-}" gh run list --repo "$remote" --branch "$branch" --json conclusion --limit 20 2>/dev/null || echo "[]")
    if [[ ",${labels}," != *",retry-ok,"* ]]; then
      if python3 -c "
import json,sys
runs=json.loads('''$red''')
bad={'failure','timed_out','startup_failure'}
for r in runs:
    c=r.get('conclusion')
    if c in bad:
        sys.exit(1)
" 2>/dev/null; then
        :
      else
        echo "pre-push refused: branch has recorded red CI run (add retry-ok on PR to override)" >&2
        exit 1
      fi
    fi
  fi
  exit 0
fi

run_commands "$REPO_KEY"

sha=$(git rev-parse HEAD)
marker_dir="$(git rev-parse --git-dir)/bteam-prepush"
mkdir -p "$marker_dir"
if $REPORT_ONLY; then
  printf '%s\ncommands ok (report-only)\n' "$(date -Iseconds)" > "${marker_dir}/${sha}"
  echo "report-only: prepush finished (exit 0). See .git/bteam-prepush/findings.log"
  exit 0
fi
printf '%s\ncommands ok\n' "$(date -Iseconds)" > "${marker_dir}/${sha}"
echo "pre-push marker written for ${sha}"
exit 0
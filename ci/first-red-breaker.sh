#!/usr/bin/env bash
# P23 first-red circuit breaker (CI half). Uses git, gh, python3 only.
set -euo pipefail

if [[ -z "${REPO:-}" || -z "${BRANCH:-}" ]]; then
  echo "first-red-breaker: REPO and BRANCH must be set" >&2
  exit 2
fi

REPORT_ONLY="${BTEAM_REPORT_ONLY:-0}"
FINDINGS_FILE="${BTEAM_FINDINGS_FILE:-}"
SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PUBLISH_PY="${SCRIPT_DIR}/bteam_findings.py"

init_findings() {
  if [[ -n "$FINDINGS_FILE" ]]; then
    echo '[]' > "$FINDINGS_FILE"
  fi
}

record_finding() {
  local detail=$1
  local severity=${2:-error}
  if [[ -z "$FINDINGS_FILE" ]]; then
    return 0
  fi
  extra=()
  if [[ -n "${PR_NUMBER:-}" ]]; then
    extra+=(--pr "$PR_NUMBER")
  fi
  python3 "$PUBLISH_PY" add --findings "$FINDINGS_FILE" --check first-red-guard \
    --detail "$detail" --severity "$severity" \
    --repo "${REPO:-}" "${extra[@]}"
}

finish_report_only() {
  local would_block=$1
  if [[ "$REPORT_ONLY" == "1" || "$REPORT_ONLY" == "true" ]]; then
    if [[ "$would_block" == "1" ]]; then
      echo "report-only: would have blocked (first-red guard)."
    else
      echo "report-only: would not block (first-red guard)."
    fi
    if [[ -n "$FINDINGS_FILE" && -f "$PUBLISH_PY" ]]; then
      python3 "$PUBLISH_PY" publish --findings "$FINDINGS_FILE" --check first-red-guard \
        --repo "${REPO:-}" --report-only || true
    fi
    exit 0
  fi
  return 1
}

LABELS="${LABELS:-}"
HEAD_SHA="${HEAD_SHA:-}"
init_findings
if [[ ",${LABELS}," == *",retry-ok,"* ]]; then
  echo "retry-ok label present; guard skipped for this run."
  if [[ -n "${PR_NUMBER:-}" && -n "${REPO:-}" ]] && command -v gh >/dev/null 2>&1; then
    label_id=$(gh api "repos/${REPO}/labels/retry-ok" --jq .name 2>/dev/null || true)
    if [[ "$label_id" == "retry-ok" ]]; then
      gh api -X DELETE "repos/${REPO}/issues/${PR_NUMBER}/labels/retry-ok" >/dev/null 2>&1 || true
      echo "cleared retry-ok label after one use."
    fi
  fi
  finish_report_only 0 || exit 0
fi

WORKFLOW_FILE="${WORKFLOW_FILE:-}"
WORKFLOW_ID="${WORKFLOW_ID:-}"
if [[ -z "$WORKFLOW_FILE" && -z "$WORKFLOW_ID" ]]; then
  WF_NAME="${WF:-}"
  if [[ -z "$WF_NAME" ]]; then
    echo "first-red-breaker: set WORKFLOW_FILE (e.g. ci.yml) or WORKFLOW_ID or WF (workflow name)" >&2
    exit 2
  fi
  read -r WORKFLOW_FILE WORKFLOW_ID < <(
    gh api "repos/${REPO}/actions/workflows" --jq "[.workflows[] | select(.name == \"${WF_NAME}\") | .path, (.id|tostring)] | @tsv" 2>/dev/null | head -1 || true
  )
  WORKFLOW_FILE="${WORKFLOW_FILE:-}"
fi

if [[ -n "$WORKFLOW_FILE" ]]; then
  WF_SEGMENT=$(basename "$WORKFLOW_FILE")
  WF_PATH="repos/${REPO}/actions/workflows/${WF_SEGMENT}/runs"
else
  WF_PATH="repos/${REPO}/actions/workflows/${WORKFLOW_ID}/runs"
fi

CURRENT_RUN_ID="${GITHUB_RUN_ID:-}"
EVENT_FILTER="${EVENT_FILTER:-pull_request}"

runs_json=$(gh api "${WF_PATH}?branch=${BRANCH}&event=${EVENT_FILTER}&per_page=50" 2>/dev/null) || runs_json='{"workflow_runs":[]}'

if ! python3 - "$runs_json" "$CURRENT_RUN_ID" "$HEAD_SHA" <<'PY'; then
import json, sys
runs_json, current, head_sha = sys.argv[1], sys.argv[2], sys.argv[3]
try:
    data = json.loads(runs_json)
except json.JSONDecodeError:
    data = {"workflow_runs": []}
bad = {"failure", "timed_out", "startup_failure"}
for run in data.get("workflow_runs") or []:
    rid = str(run.get("id", ""))
    if current and rid == str(current):
        continue
    concl = run.get("conclusion")
    if concl in (None, "cancelled", "skipped"):
        continue
    run_head = run.get("head_sha") or run.get("head_commit", {}).get("id") or ""
    if head_sha and run_head and run_head != head_sha:
        continue
    if concl in bad:
        print(f"Earlier run id={rid} head={run_head} conclusion={concl}", file=sys.stderr)
        sys.exit(1)
sys.exit(0)
PY
  detail="P23: this workflow already had a red run for the current head commit; stop and report instead of pushing fixes."
  echo "$detail"
  echo "Konstantin can add the label retry-ok to allow another run."
  record_finding "$detail"
  finish_report_only 1 || exit 1
fi

echo "first-red guard: no prior failing run on this branch for this workflow."
finish_report_only 0 || exit 0
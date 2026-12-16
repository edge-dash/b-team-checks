#!/usr/bin/env bash
# P23 first-red circuit breaker (CI half). Uses git, gh, python3 only.
set -euo pipefail

if [[ -z "${REPO:-}" || -z "${BRANCH:-}" ]]; then
  echo "first-red-breaker: REPO and BRANCH must be set" >&2
  exit 2
fi

LABELS="${LABELS:-}"
if [[ ",${LABELS}," == *",retry-ok,"* ]]; then
  echo "retry-ok label present; guard skipped."
  exit 0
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

if ! python3 - "$runs_json" "$CURRENT_RUN_ID" <<'PY'; then
import json, sys
runs_json, current = sys.argv[1], sys.argv[2]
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
    if concl in bad:
        print(f"Earlier run id={rid} conclusion={concl}", file=sys.stderr)
        sys.exit(1)
sys.exit(0)
PY
  echo "P23: this branch already had a red CI run; stop and report instead of pushing fixes."
  echo "Konstantin can add the label retry-ok to allow another run."
  exit 1
fi

echo "first-red guard: no prior failing run on this branch for this workflow."
exit 0
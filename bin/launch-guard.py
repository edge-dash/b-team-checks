#!/usr/bin/env python3
"""Check 5: cloud-agent launch policy. Stdlib only."""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

LOG_PATH = Path.home() / ".local/state/bteam/launches.log"


def load_policy(root: Path, policy_ref: str | None = None) -> dict:
    rel = "config/launch-policy.json"
    if policy_ref:
        import subprocess

        r = subprocess.run(
            ["git", "show", f"{policy_ref}:{rel}"],
            capture_output=True,
            text=True,
            cwd=root,
            check=False,
        )
        if r.returncode == 0 and r.stdout.strip():
            return json.loads(r.stdout)
    with (root / rel).open(encoding="utf-8") as f:
        return json.load(f)


def refuse(msg: str) -> int:
    print(f"launch-guard refused: {msg}", file=sys.stderr)
    return 1


def model_banned(name: str, policy: dict) -> bool:
    low = name.lower()
    for pat in policy.get("banned_patterns", []):
        if pat in low:
            return True
    if " fast" in low or low.endswith("fast"):
        return True
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--request", required=True, help="JSON file with launch request")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument(
        "--policy-ref",
        default="origin/main",
        help="Git ref to read config/launch-policy.json from (base/main; PR cannot weaken)",
    )
    ap.add_argument("--running-json", default=None, help="JSON list of running agents [{repo,branch}]")
    args = ap.parse_args()

    root = Path(args.root)
    policy = load_policy(root, args.policy_ref)

    with open(args.request, encoding="utf-8") as f:
        req = json.load(f)

    model = (req.get("model") or "").strip()
    if policy.get("require_explicit_model") and not model:
        return refuse("model is missing or empty (pass explicitly)")

    if req.get("fast") is True or str(req.get("variant", "")).lower() == "fast":
        return refuse("fast variant must be false")

    if policy.get("require_fast_off") and req.get("fast") not in (False, None, ""):
        return refuse("fast must be explicitly false")

    if model_banned(model, policy):
        return refuse(f"model {model!r} matches banned pattern (never fast)")

    allowed = set(policy.get("allowed_models", []))
    escalation = set(policy.get("escalation_models", []))

    if model not in allowed:
        if model in escalation:
            if not req.get("composer_failed"):
                return refuse("grok-4.7 requires composer_failed: true")
            if not (req.get("konstantin_ok_quote") or "").strip():
                return refuse("grok-4.7 requires konstantin_ok_quote")
        else:
            return refuse(f"model {model!r} not in allowed_models")

    task = (req.get("task") or req.get("brief") or "").strip()
    task_id = (req.get("task_id") or req.get("taskId") or "").strip()
    repo = (req.get("repo") or "").strip()
    if not repo or not task:
        return refuse("launch must be a code change with repo and task brief")
    if not task_id:
        return refuse("task_id is required (stable id for the launch)")

    parallel_quote = (req.get("parallel_ok_quote") or "").strip()
    running = []
    if args.running_json:
        running = json.loads(Path(args.running_json).read_text())
    elif req.get("running_agents"):
        running = req["running_agents"]

    branch = req.get("branch") or "main"
    for agent in running:
        if agent.get("repo") == repo and agent.get("branch") == branch:
            if not parallel_quote:
                return refuse("another agent running on same repo/branch without parallel_ok_quote")

    local_sha = req.get("local_checks_sha")
    follow_up = req.get("follow_up_push", False)
    if follow_up and not local_sha:
        return refuse("follow-up push requires local_checks_sha (pre-push marker)")

    if req.get("branch_latest_ci_red") and "retry-ok" not in (req.get("pr_labels") or []):
        return refuse("branch latest CI is red without retry-ok label")

    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(
            json.dumps(
                {
                    "time": datetime.now(timezone.utc).isoformat(),
                    "repo": repo,
                    "branch": branch,
                    "model": model,
                    "fast": False,
                }
            )
            + "\n"
        )

    print(json.dumps({"model": model, "fast": False, "allowed": True}))
    print("Reminder: archive the agent when its PR merges or closes (P2).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
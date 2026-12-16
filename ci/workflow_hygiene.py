#!/usr/bin/env python3
"""Local workflow hygiene: pinned actions, permissions, timeouts, concurrency."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

SHA_RE = re.compile(r"^[0-9a-f]{40}$", re.I)
USES_RE = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)", re.M)
PERMS_RE = re.compile(r"^permissions:\s*", re.M)
TIMEOUT_RE = re.compile(r"timeout-minutes:\s*\d+", re.M)
CONCURRENCY_RE = re.compile(r"^concurrency:\s*", re.M)
CANCEL_RE = re.compile(r"cancel-in-progress:\s*true", re.I)


def scan_workflow(path: Path, text: str) -> list[dict]:
    findings: list[dict] = []
    rel = str(path)
    low = text.lower()
    has_pr = "workflow_call" in low or "pull_request" in low or "pull_request_target" in low

    for m in USES_RE.finditer(text):
        ref = m.group(1).strip()
        if ref.startswith("./") or ref.startswith("docker://"):
            continue
        if "@" not in ref:
            findings.append(
                {"rule_id": "wf-unpinned-action", "file": rel, "line": None, "reason": f"unpinned uses: {ref}"}
            )
            continue
        pin = ref.split("@", 1)[1]
        if not SHA_RE.match(pin):
            findings.append(
                {
                    "rule_id": "wf-unpinned-action",
                    "file": rel,
                    "line": None,
                    "reason": f"action not pinned to full SHA: {ref}",
                }
            )

    if has_pr and not PERMS_RE.search(text):
        findings.append(
            {
                "rule_id": "wf-missing-permissions",
                "file": rel,
                "line": None,
                "reason": "missing top-level permissions: (use least privilege, default contents: read)",
            }
        )

    if has_pr and not TIMEOUT_RE.search(text):
        findings.append(
            {"rule_id": "wf-missing-timeout", "file": rel, "line": None, "reason": "missing timeout-minutes on job(s)"}
        )

    if has_pr and ("pull_request" in low or "pull_request_target" in low):
        if not CONCURRENCY_RE.search(text) or not CANCEL_RE.search(text):
            findings.append(
                {
                    "rule_id": "wf-missing-concurrency",
                    "file": rel,
                    "line": None,
                    "reason": "PR workflow missing concurrency with cancel-in-progress: true",
                }
            )

    return findings


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".", help="repo root")
    ap.add_argument("--findings-out", default=None)
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--check", default="workflow-hygiene")
    args = ap.parse_args()

    root = Path(args.root)
    wf_dir = root / ".github" / "workflows"
    raw: list[dict] = []
    if wf_dir.is_dir():
        for path in sorted(wf_dir.glob("*.yml")) + sorted(wf_dir.glob("*.yaml")):
            try:
                text = path.read_text(encoding="utf-8")
            except OSError as exc:
                raw.append(
                    {
                        "rule_id": "scan-incomplete",
                        "file": str(path),
                        "line": None,
                        "reason": str(exc),
                    }
                )
                continue
            raw.extend(scan_workflow(path, text))

    repo = os.environ.get("GITHUB_REPOSITORY", "")
    pr = os.environ.get("GITHUB_EVENT_PULL_REQUEST_NUMBER", "")
    pr_int = int(pr) if str(pr).isdigit() else None
    payload = [
        {
            "repo": repo,
            "pr": pr_int,
            "check": args.check,
            "severity": "error",
            "rule_id": r["rule_id"],
            "file": r["file"],
            "line": r.get("line"),
            "detail": f"[{r['rule_id']}] {r['file']}: {r['reason']}",
        }
        for r in raw
    ]

    if args.findings_out:
        Path(args.findings_out).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    for p in payload:
        print(f"- {p['detail']}")

    if payload and not args.report_only:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
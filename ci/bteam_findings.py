#!/usr/bin/env python3
"""Publish B Team CI findings to annotations, step summary, and JSON artifact."""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any


def default_repo() -> str:
    return os.environ.get("GITHUB_REPOSITORY", os.environ.get("REPO", ""))


def default_pr() -> int | None:
    for key in ("GITHUB_EVENT_PULL_REQUEST_NUMBER", "PR_NUMBER"):
        raw = os.environ.get(key, "")
        if raw.isdigit():
            return int(raw)
    return None


def normalize_finding(
    item: dict[str, Any] | str,
    *,
    check: str,
    repo: str,
    pr: int | None,
) -> dict[str, Any]:
    if isinstance(item, str):
        return {
            "repo": repo,
            "pr": pr,
            "check": check,
            "severity": "error",
            "detail": item,
        }
    out = {
        "repo": item.get("repo") or repo,
        "pr": item.get("pr", pr),
        "check": item.get("check") or check,
        "severity": item.get("severity") or "error",
        "detail": item.get("detail") or "",
    }
    return out


def publish(
    findings: list[dict[str, Any]],
    *,
    report_only: bool,
    summary_path: str | None = None,
) -> int:
    summary_path = summary_path or os.environ.get("GITHUB_STEP_SUMMARY", "")
    for f in findings:
        detail = f.get("detail", "")
        msg = f"[{f.get('check')}] {detail}"
        print(f"::warning::{msg.replace('%', '%25').replace('\n', '%0A').replace('\r', '%0A')}")
        line = "BTEAM_FINDING " + json.dumps(f, separators=(",", ":"), ensure_ascii=False)
        print(line)
        if summary_path:
            with open(summary_path, "a", encoding="utf-8") as fh:
                fh.write(f"### {f.get('check')} — {f.get('severity')}\n\n")
                fh.write(f"{detail}\n\n")
                fh.write(f"`{line}`\n\n")
    if findings and not report_only:
        return 1
    return 0


def write_findings_file(path: str, findings: list[dict[str, Any]]) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(findings, fh, indent=2)
        fh.write("\n")


def load_findings_file(path: str) -> list[dict[str, Any]]:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("findings"), list):
        return data["findings"]
    raise ValueError("findings file must be a JSON list or {findings: [...]}")


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    pub = sub.add_parser("publish", help="Emit annotations and summary from findings file")
    pub.add_argument("--findings", required=True)
    pub.add_argument("--check", required=True)
    pub.add_argument("--repo", default=None)
    pub.add_argument("--pr", type=int, default=None)
    pub.add_argument("--report-only", action="store_true")

    add = sub.add_parser("add", help="Append one finding to a JSON file")
    add.add_argument("--findings", required=True)
    add.add_argument("--check", required=True)
    add.add_argument("--detail", required=True)
    add.add_argument("--severity", default="error")
    add.add_argument("--repo", default=None)
    add.add_argument("--pr", type=int, default=None)

    args = ap.parse_args()
    repo = args.repo or default_repo()
    pr = args.pr if getattr(args, "pr", None) is not None else default_pr()

    if args.cmd == "add":
        path = args.findings
        existing: list[dict[str, Any]] = []
        if os.path.isfile(path):
            existing = load_findings_file(path)
        existing.append(
            normalize_finding(
                {
                    "detail": args.detail,
                    "severity": args.severity,
                    "check": args.check,
                    "repo": repo,
                    "pr": pr,
                },
                check=args.check,
                repo=repo,
                pr=pr,
            )
        )
        write_findings_file(path, existing)
        return 0

    raw = load_findings_file(args.findings)
    findings = [
        normalize_finding(x, check=args.check, repo=repo, pr=pr) for x in raw
    ]
    write_findings_file(args.findings, findings)
    return publish(findings, report_only=args.report_only)

if __name__ == "__main__":
    sys.exit(main())
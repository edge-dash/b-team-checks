#!/usr/bin/env python3
"""Convert actionlint / zizmor stdout into BTEAM_FINDING JSON records."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

# actionlint: file:line:col: message [check]
ACTIONLINT = re.compile(r"^(?P<file>[^:]+):(?P<line>\d+)(?::\d+)?:\s+(?P<msg>.+)$")
# zizmor: warning[path/to.yml]: message
ZIZMOR = re.compile(r"^(?:error|warning|info|note|help)\[(?P<file>[^\]]+)\]:\s+(?P<msg>.+)$", re.I)


def parse_lines(text: str, tool: str) -> list[dict]:
    out: list[dict] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if tool == "actionlint":
            m = ACTIONLINT.match(line)
            if m:
                out.append(
                    {
                        "file": m.group("file"),
                        "line": int(m.group("line")),
                        "reason": m.group("msg"),
                        "rule_id": f"actionlint",
                    }
                )
            else:
                out.append({"file": "", "line": None, "reason": line, "rule_id": "actionlint"})
        elif tool == "zizmor":
            m = ZIZMOR.match(line)
            if m:
                out.append(
                    {
                        "file": m.group("file"),
                        "line": None,
                        "reason": m.group("msg"),
                        "rule_id": "zizmor",
                    }
                )
            else:
                out.append({"file": "", "line": None, "reason": line, "rule_id": "zizmor"})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tool", choices=("actionlint", "zizmor"), required=True)
    ap.add_argument("--input", required=True)
    ap.add_argument("--findings-out", required=True)
    ap.add_argument("--check", default="workflow-lint")
    ap.add_argument("--severity", default="error")
    args = ap.parse_args()

    text = Path(args.input).read_text(encoding="utf-8")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    pr = os.environ.get("GITHUB_EVENT_PULL_REQUEST_NUMBER", "")
    pr_int = int(pr) if str(pr).isdigit() else None

    parsed = parse_lines(text, args.tool)
    payload = [
        {
            "repo": repo,
            "pr": pr_int,
            "check": args.check,
            "severity": args.severity,
            "rule_id": item["rule_id"],
            "file": item.get("file") or "",
            "line": item.get("line"),
            "detail": f"[{item['rule_id']}] {item.get('file') or '(workflow)'}: {item['reason']}",
        }
        for item in parsed
    ]
    existing: list = []
    out_path = Path(args.findings_out)
    if out_path.is_file():
        existing = json.loads(out_path.read_text(encoding="utf-8"))
    existing.extend(payload)
    out_path.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
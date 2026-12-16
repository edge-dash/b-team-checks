#!/usr/bin/env python3
"""Convert actionlint / zizmor output into BTEAM_FINDING JSON records."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

# actionlint: file:line:col: message [check]
ACTIONLINT = re.compile(r"^(?P<file>[^:]+):(?P<line>\d+)(?::\d+)?:\s+(?P<msg>.+)$")


def parse_actionlint(text: str) -> list[dict]:
    out: list[dict] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = ACTIONLINT.match(line)
        if not m:
            continue
        out.append(
            {
                "file": m.group("file"),
                "line": int(m.group("line")),
                "reason": m.group("msg"),
                "rule_id": "actionlint",
            }
        )
    return out


def parse_zizmor_json(data: list[dict[str, Any]]) -> list[dict]:
    out: list[dict] = []
    for item in data:
        if item.get("ignored"):
            continue
        rule_id = str(item.get("ident") or "zizmor")
        desc = str(item.get("desc") or "")
        locations = item.get("locations") or []
        if not locations:
            out.append({"file": "", "line": None, "reason": desc, "rule_id": rule_id})
            continue
        for loc in locations:
            sym = loc.get("symbolic") or {}
            ann = sym.get("annotation") or ""
            reason = f"{desc}: {ann}".strip(": ").strip() or desc
            path = ""
            key = sym.get("key") or {}
            local = key.get("Local") or {}
            if isinstance(local, dict):
                path = str(local.get("given_path") or "")
            line_no: int | None = None
            conc = loc.get("concrete") or {}
            loc_info = conc.get("location") or {}
            start = loc_info.get("start_point") or {}
            if isinstance(start, dict) and "row" in start:
                line_no = int(start["row"]) + 1
            out.append(
                {
                    "file": path,
                    "line": line_no,
                    "reason": reason,
                    "rule_id": rule_id,
                }
            )
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tool", choices=("actionlint", "zizmor"), required=True)
    ap.add_argument("--input", required=True)
    ap.add_argument("--findings-out", required=True)
    ap.add_argument("--check", default="workflow-lint")
    ap.add_argument("--severity", default="error")
    args = ap.parse_args()

    in_path = Path(args.input)
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    pr = os.environ.get("GITHUB_EVENT_PULL_REQUEST_NUMBER", "")
    pr_int = int(pr) if str(pr).isdigit() else None

    if args.tool == "actionlint":
        parsed = parse_actionlint(in_path.read_text(encoding="utf-8"))
    else:
        raw = json.loads(in_path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise SystemExit("zizmor JSON must be an array of findings")
        parsed = parse_zizmor_json(raw)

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
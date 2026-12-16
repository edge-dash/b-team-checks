#!/usr/bin/env python3
"""Check 4: read-only GitHub Actions hygiene report. Stdlib only; parses YAML-like with regex."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path


def gh_api(path: str) -> dict | list:
    r = subprocess.run(
        ["gh", "api", path],
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode != 0:
        raise RuntimeError(r.stderr or r.stdout)
    return json.loads(r.stdout)


def fetch_workflow_files(owner_repo: str) -> list[tuple[str, str]]:
    """Return list of (name, decoded_content)."""
    try:
        items = gh_api(f"repos/{owner_repo}/contents/.github/workflows")
    except RuntimeError:
        return []
    if isinstance(items, dict):
        return []
    out: list[tuple[str, str]] = []
    for it in items:
        if it.get("type") != "file":
            continue
        name = it["name"]
        if not (name.endswith(".yml") or name.endswith(".yaml")):
            continue
        detail = gh_api(f"repos/{owner_repo}/contents/.github/workflows/{name}")
        import base64

        raw = base64.b64decode(detail["content"]).decode("utf-8", errors="replace")
        out.append((name, raw))
    return out


def analyze_workflow(repo: str, wf_name: str, text: str) -> list[tuple[str, str]]:
    findings: list[tuple[str, str]] = []
    low = text.lower()

    if "pull_request" in low or "push:" in low:
        if "concurrency:" not in low or "cancel-in-progress" not in low:
            findings.append((wf_name, "missing concurrency with cancel-in-progress"))
    if "pull_request" in low or re.search(r"push:\s*\n", text):
        if "paths-ignore" not in low and "paths:" not in low:
            findings.append((wf_name, "no paths-ignore for docs/**/*.md (consider adding)"))

    has_pr = "pull_request" in low
    has_push_branch = bool(re.search(r"push:\s*\n(\s+branches:|\s+-\s)", text))
    if has_pr and has_push_branch and "branches: [main]" not in text.replace(" ", ""):
        if re.search(r"push:\s*\n\s*branches:", text) and has_pr:
            findings.append((wf_name, "CI may run on both push (non-default) and pull_request"))

    for m in re.finditer(r"upload-artifact", text):
        chunk = text[m.start() : m.start() + 400]
        if "retention-days" not in chunk:
            findings.append((wf_name, "upload-artifact without retention-days <= 7"))

    heavy = ["db:", "e2e", "playwright", "matrix:", "macos", "macos-latest"]
    if "pull_request" in low:
        for h in heavy:
            if h in low and h != "matrix:":
                findings.append((wf_name, f"heavy indicator {h!r} on pull_request"))
        if re.search(r"strategy:\s*\n\s*matrix:", text) and "pull_request" in low:
            findings.append((wf_name, "matrix job on pull_request"))

    if re.search(r"cron:\s*['\"][^'\"]+['\"]", text):
        for cron in re.findall(r"cron:\s*['\"]([^'\"]+)['\"]", text):
            if cron.count("*") >= 2 and cron.startswith("0 "):
                findings.append((wf_name, f"scheduled cron {cron} (review frequency)"))

    if "macos" in low and "workflow_dispatch" in low:
        if "pull_request" in low:
            findings.append((wf_name, "macOS on pull_request"))
    elif "macos" in low and "pull_request" in low:
        findings.append((wf_name, "macOS on pull_request"))

    for m in re.finditer(r"timeout-minutes:\s*(\d+)", text):
        val = int(m.group(1))
        if has_pr and val > 15:
            findings.append((wf_name, f"timeout-minutes {val} > 15 on PR workflow"))

    if "runs-on:" in low:
        for line in text.splitlines():
            if "runs-on:" in line and "ubuntu-latest" not in line:
                if "self-hosted" not in line and "workflow_dispatch" not in low:
                    pass  # flag only obvious wrong runners on PR
                if re.search(r"runs-on:\s*macos", line, re.I):
                    findings.append((wf_name, f"runner: {line.strip()}"))

    return findings


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=None, help="hygiene.json path")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    args = ap.parse_args()

    root = Path(args.root)
    config_path = Path(args.config) if args.config else root / "config/hygiene.json"
    with config_path.open(encoding="utf-8") as f:
        repos = json.load(f)

    rows: list[tuple[str, str, str, str]] = []
    for slug, meta in repos.items():
        if meta.get("not_readable"):
            rows.append((slug, "-", "not readable", "token cannot read workflows"))
            continue
        if meta.get("deprioritized"):
            pass
        wfs = fetch_workflow_files(slug)
        if not wfs:
            rows.append((slug, "-", "no workflows", "add CI or note intentional"))
            continue
        for name, content in wfs:
            for wf, finding in analyze_workflow(slug, name, content):
                fix = "tune triggers, concurrency, timeouts per P23"
                rows.append((slug, wf, finding, fix))

    print("| repo | workflow | finding | suggested fix |")
    print("| --- | --- | --- | --- |")
    for r in rows:
        print(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
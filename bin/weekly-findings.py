#!/usr/bin/env python3
"""Aggregate bteam-findings artifacts from GitHub Actions runs (read-only)."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable


def list_runs(
    repo: str,
  *,
    days: int,
    gh_run: Callable[..., subprocess.CompletedProcess],
) -> list[dict[str, Any]]:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    since_s = since.strftime("%Y-%m-%d")
    proc = gh_run(
        [
            "gh",
            "run",
            "list",
            "--repo",
            repo,
            "--limit",
            "200",
            "--json",
            "databaseId,workflowName,headBranch,conclusion,createdAt,url,event",
        ],
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr or proc.stdout or "gh run list failed")
    runs = json.loads(proc.stdout or "[]")
    filtered: list[dict[str, Any]] = []
    for r in runs:
        created = r.get("createdAt") or ""
        if created and created[:10] < since_s:
            continue
        filtered.append(r)
    return filtered


def download_artifact_json(
    repo: str,
    run_id: int,
    *,
    gh_run: Callable[..., subprocess.CompletedProcess],
    work_dir: Path,
) -> list[dict[str, Any]] | None:
    dest = work_dir / f"run-{run_id}"
    dest.mkdir(parents=True, exist_ok=True)
    proc = gh_run(
        ["gh", "run", "download", str(run_id), "--repo", repo, "--name", "bteam-findings", "--dir", str(dest)],
        check=False,
    )
    if proc.returncode != 0:
        return None
    for path in dest.rglob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if isinstance(data, list):
            return data
    return None


def pr_link(repo: str, pr: Any) -> str:
    if pr is None or pr == "":
        return ""
    return f"https://github.com/{repo}/pull/{pr}"


def would_have_blocked(f: dict[str, Any]) -> bool:
    sev = str(f.get("severity") or "error").lower()
    return sev not in ("info", "notice", "warning")


def render_markdown(by_repo: dict[str, list[dict[str, Any]]]) -> str:
    lines: list[str] = ["# B Team weekly findings", ""]
    for repo in sorted(by_repo):
        items = by_repo[repo]
        lines.append(f"## {repo}")
        lines.append("")
        if not items:
            lines.append("_No findings in window._")
            lines.append("")
            continue
        # Group by check + rule_id (or detail prefix)
        groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for it in items:
            check = str(it.get("check") or "unknown")
            rule = str(it.get("rule_id") or it.get("detail", "")[:60])
            groups[(check, rule)].append(it)
        lines.append("| check | rule | count | would have blocked | example |")
        lines.append("| --- | --- | ---: | --- | --- |")
        for (check, rule) in sorted(groups):
            chunk = groups[(check, rule)]
            block_n = sum(1 for f in chunk if would_have_blocked(f))
            would = "yes" if block_n else "no"
            example = chunk[0]
            pr = example.get("pr")
            link = pr_link(repo, pr)
            ex_bit = f"[PR#{pr}]({link})" if link else (example.get("detail") or "")[:80]
            lines.append(f"| {check} | {rule} | {len(chunk)} | {would} | {ex_bit} |")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def aggregate(
    repos: list[str],
    *,
    days: int,
    gh_run: Callable[..., subprocess.CompletedProcess],
    work_dir: Path,
) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {r: [] for r in repos}
    seen: set[tuple[str, str, Any, str]] = set()
    for repo in repos:
        runs = list_runs(repo, days=days, gh_run=gh_run)
        for run in runs:
            rid = int(run["databaseId"])
            payload = download_artifact_json(repo, rid, gh_run=gh_run, work_dir=work_dir)
            if not payload:
                continue
            for f in payload:
                key = (
                    str(f.get("check") or ""),
                    str(f.get("detail") or ""),
                    f.get("pr"),
                    repo,
                )
                if key in seen:
                    continue
                seen.add(key)
                if not f.get("repo"):
                    f = {**f, "repo": repo}
                out[repo].append(f)
    return out


def default_gh_run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    if "GH_TOKEN" not in env and "GITHUB_TOKEN" in env:
        env["GH_TOKEN"] = env["GITHUB_TOKEN"]
    return subprocess.run(cmd, capture_output=True, text=True, env=env, check=check)


def main() -> int:
    ap = argparse.ArgumentParser(description="Summarize bteam-findings artifacts (read-only).")
    ap.add_argument("repos", nargs="+", help="owner/repo slugs")
    ap.add_argument("--days", type=int, default=7, help="Look back N days (default 7)")
    ap.add_argument("--out", default="-", help="Write markdown to file (default stdout)")
    args = ap.parse_args()

    work_dir = Path(os.environ.get("TMPDIR", "/tmp")) / "bteam-weekly-findings"
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        by_repo = aggregate(args.repos, days=args.days, gh_run=default_gh_run, work_dir=work_dir)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    md = render_markdown(by_repo)
    if args.out == "-":
        sys.stdout.write(md)
    else:
        Path(args.out).write_text(md, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
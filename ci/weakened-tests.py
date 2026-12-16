#!/usr/bin/env python3
"""P20 weakened-test detector for pull requests. Stdlib only."""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
from pathlib import Path

P20_MSG = (
    "P20: test changes need a second reviewer (not the author) to add the label "
    "test-change-reviewed, and the PR description must list every test change with "
    "one line on why."
)

TEST_DEF_PATTERNS = [
    re.compile(r"\btest\s*\("),
    re.compile(r"\bit\s*\("),
    re.compile(r"\bdef\s+test_"),
]
SKIP_ADD_PATTERNS = [
    re.compile(r"\.skip\b"),
    re.compile(r"\.only\b"),
    re.compile(r"\.todo\b"),
    re.compile(r"\.fixme\b"),
    re.compile(r"\bxit\s*\("),
    re.compile(r"\bxdescribe\s*\("),
    re.compile(r"test\.skip\b"),
    re.compile(r"describe\.skip\b"),
    re.compile(r"@pytest\.mark\.skip\b"),
    re.compile(r"@pytest\.mark\.skipif\b"),
    re.compile(r"@pytest\.mark\.xfail\b"),
    re.compile(r"pytest\.skip\s*\("),
    re.compile(r"pytest\.importorskip\s*\("),
    re.compile(r"@unittest\.skip\b"),
    re.compile(r"\bskip\s*\("),  # pgTAP
]
ASSERT_PATTERNS = [
    re.compile(r"\bexpect\s*\("),
    re.compile(r"\bassert\b"),
    re.compile(r"\bassertEqual\s*\("),
    re.compile(r"\bok\s*\("),
    re.compile(r"\btoBe\b"),
    re.compile(r"\btoEqual\s*\("),
    re.compile(r"\btoMatch\s*\("),
    re.compile(r"\bplan\s*\("),
]


def run_git(*args: str, cwd: Path | None = None) -> str:
    r = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr or r.stdout}")
    return r.stdout


def load_config(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def repo_key_from_config(cfg: dict, explicit: str | None, repo_name: str | None) -> dict:
    if explicit and explicit in cfg:
        return cfg[explicit]
    if repo_name and repo_name in cfg:
        return cfg[repo_name]
    # Match by suffix from GITHUB_REPOSITORY
    env_repo = os.environ.get("GITHUB_REPOSITORY", "")
    if env_repo:
        slug = env_repo.split("/")[-1]
        if slug in cfg:
            return cfg[slug]
    raise SystemExit("Could not resolve repo config entry (use --repo-key)")


def matches_glob(path: str, globs: list[str]) -> bool:
    norm = path.replace("\\", "/")
    for g in globs:
        if fnmatch.fnmatch(norm, g):
            return True
        candidates = [g]
        if "/**/" in g:
            candidates.append(g.replace("/**/", "/"))
        if g.endswith("/**"):
            if norm.startswith(g[:-3]):
                return True
        for cand in candidates:
            if fnmatch.fnmatch(norm, cand):
                return True
    return False


def count_patterns(text: str, patterns: list[re.Pattern]) -> int:
    return sum(len(p.findall(text)) for p in patterns)


def lines_added_removed(old: str, new: str, patterns: list[re.Pattern]) -> int:
    return count_patterns(new, patterns) - count_patterns(old, patterns)


def diff_name_status(base: str, head: str) -> list[tuple[str, str, str | None]]:
    out = run_git("diff", "--name-status", "-M", f"{base}...{head}")
    rows: list[tuple[str, str, str | None]] = []
    for line in out.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        status = parts[0]
        if status.startswith("R"):
            rows.append((status, parts[1], parts[2] if len(parts) > 2 else None))
        elif len(parts) >= 2:
            rows.append((status, parts[1], None))
    return rows


def file_at_ref(ref: str, path: str) -> str | None:
    r = subprocess.run(
        ["git", "show", f"{ref}:{path}"],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        return None
    return r.stdout


def check_skip_files(diff_text: str) -> list[str]:
    findings = []
    for line in diff_text.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            if re.search(r"SKIP_FILES", line) or (
                "SKIP_FILES" in diff_text and re.match(r"^\+\s*['\"]", line)
            ):
                if re.match(r"^\+\s*['\"][^'\"]+['\"]\s*:", line):
                    findings.append(f"SKIP_FILES entry added: {line.strip()}")
    # Simpler: any added line in run-unit-tests.mjs inside SKIP_FILES block
    return findings


def check_quarantine(diff_text: str, path: str) -> list[str]:
    if "qa/playwright" not in path.replace("\\", "/"):
        return []
    findings = []
    for line in diff_text.splitlines():
        if line.startswith("+") and "@quarantine" in line and not line.startswith("+++"):
            findings.append(f"{path}: added @quarantine in Playwright title")
    return findings


def check_wholesale_special(path: str, diff_text: str) -> list[str]:
    findings: list[str] = []
    norm = path.replace("\\", "/")
    if norm == "deploy/expected_state.json":
        for line in diff_text.splitlines():
            if line.startswith("-") and "pass" in line.lower():
                findings.append(f"{path}: lowered expected pass count?")
    if "test_hermetic" in norm or norm.endswith("test_hermetic.py"):
        for line in diff_text.splitlines():
            if line.startswith("+") and re.search(r"\b41\b", line) is None:
                if re.search(r"<\s*41|minimum.*\d+", line, re.I):
                    findings.append(f"{path}: possible hermetic minimum lowered")
            if line.startswith("+") and re.search(r"(?:minimum|at least)\s*[=:]\s*(\d+)", line, re.I):
                findings.append(f"{path}: hermetic threshold changed (review)")
    return findings


def analyze_file(
    path: str,
    base: str,
    head: str,
    test_globs: list[str],
) -> list[str]:
    if not test_globs or not matches_glob(path, test_globs):
        # Golden paths always count for wholesale
        if not (
            "qa/regression/expected/" in path
            or "qa/golden-additions/" in path
            or path.endswith(".snap")
        ):
            return []

    findings: list[str] = []
    old = file_at_ref(base, path)
    new = file_at_ref(head, path)
    if new is None:
        if old is not None:
            findings.append(f"{path}: test file deleted")
        return findings

    diff_text = run_git("diff", f"{base}...{head}", "--", path)

    if "scripts/run-unit-tests.mjs" in path:
        findings.extend(check_skip_files(diff_text))

    findings.extend(check_quarantine(diff_text, path))
    findings.extend(check_wholesale_special(path, diff_text))

    if path.endswith(".snap") or "qa/regression/expected/" in path or "qa/golden-additions/" in path:
        if old is not None and old != new:
            findings.append(f"{path}: golden/expected fixture modified")
        return findings

    if old is None:
        return findings  # new test file is OK

    # Skip markers added (line-level)
    for line in diff_text.splitlines():
        if not line.startswith("+") or line.startswith("+++"):
            continue
        added = line[1:]
        for pat in SKIP_ADD_PATTERNS:
            if pat.search(added):
                findings.append(f"{path}: added skip/limit marker: {added.strip()[:80]}")
                break

    td = lines_added_removed(old, new, TEST_DEF_PATTERNS)
    if td < 0:
        findings.append(f"{path}: {abs(td)} test case definition(s) removed")

    ad = lines_added_removed(old, new, ASSERT_PATTERNS)
    if ad < 0:
        findings.append(f"{path}: net decrease of {abs(ad)} assertion(s)")

    # Changed expectations on assertion lines
    for line in diff_text.splitlines():
        if line.startswith("-") and not line.startswith("---"):
            old_l = line[1:]
            if any(p.search(old_l) for p in ASSERT_PATTERNS):
                # find matching context in additions (heuristic)
                findings.append(f"{path}: changed expectation (assertion line removed): {old_l.strip()[:100]}")

    # toBeCloseTo digits / approx tolerance (heuristic on diff)
    for line in diff_text.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            if "toBeCloseTo" in line or "pytest.approx" in line:
                findings.append(f"{path}: tolerance/approx line changed (review): {line[1:].strip()[:100]}")

    return findings


def has_test_changes_section(body: str | None) -> bool:
    if not body:
        return False
    return bool(re.search(r"(?im)(?:^#+\s*test changes\b|^test changes\s*:)", body))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="merge-base ref or origin/main")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--config", required=True, help="path to repos.json")
    ap.add_argument("--repo-key", default=None)
    ap.add_argument("--labels", default=os.environ.get("PR_LABELS", ""))
    ap.add_argument("--pr-body", default=os.environ.get("PR_BODY", ""))
    ap.add_argument("--findings-out", default=None, help="Write JSON findings list to this path")
    ap.add_argument("--report-only", action="store_true", help="Always exit 0 after detection")
    args = ap.parse_args()

    cfg = load_config(Path(args.config))
    repo_cfg = repo_key_from_config(cfg, args.repo_key, None)
    test_globs: list[str] = repo_cfg.get("test_globs") or []

    try:
        merge_base = run_git("merge-base", args.base, args.head).strip()
    except RuntimeError:
        merge_base = args.base.replace("origin/", "origin/")

    if not merge_base:
        merge_base = args.base

    labels = [x.strip() for x in args.labels.split(",") if x.strip()]
    reviewed = "test-change-reviewed" in labels

    repo_slug = os.environ.get("GITHUB_REPOSITORY", "")
    pr_num = os.environ.get("GITHUB_EVENT_PULL_REQUEST_NUMBER", "")
    pr_int = int(pr_num) if str(pr_num).isdigit() else None

    def write_findings_json(details: list[str]) -> None:
        if not args.findings_out:
            return
        payload = [
            {
                "repo": repo_slug,
                "pr": pr_int,
                "check": "test-integrity",
                "severity": "error",
                "detail": d,
            }
            for d in details
        ]
        Path(args.findings_out).write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )

    all_findings: list[str] = []
    for status, path, dest in diff_name_status(merge_base, args.head):
        norm = path.replace("\\", "/")
        if status == "D" and test_globs and matches_glob(norm, test_globs):
            all_findings.append(f"{norm}: test file deleted")
            continue
        if status.startswith("R") and dest:
            if test_globs and matches_glob(path, test_globs) and not matches_glob(dest, test_globs):
                all_findings.append(f"{path} renamed away from test glob -> {dest}")
            path = dest
        if status in ("M", "A", "R") or status.startswith("R"):
            all_findings.extend(analyze_file(path, merge_base, args.head, test_globs))

    if all_findings:
        print(P20_MSG)
        for f in all_findings:
            print(f"- {f}")
        if reviewed:
            if not has_test_changes_section(args.pr_body or os.environ.get("GITHUB_EVENT_PULL_REQUEST_BODY", "")):
                msg = "Label test-change-reviewed present but PR description lacks a 'Test changes' section."
                print(msg)
                write_findings_json([msg, *all_findings])
                return 0 if args.report_only else 1
            print("Label present and Test changes section found; allowing.")
            write_findings_json([])
            return 0
        write_findings_json(all_findings)
        return 0 if args.report_only else 1

    if reviewed and not has_test_changes_section(args.pr_body or os.environ.get("GITHUB_EVENT_PULL_REQUEST_BODY", "")):
        print("Label test-change-reviewed without findings still requires Test changes section when tests were touched.")
        # only fail if there were test file touches
        touched = any(
            matches_glob(p.replace("\\", "/"), test_globs)
            for st, p, _ in diff_name_status(merge_base, args.head)
        )
        if touched:
            msg = "test-change-reviewed label without required Test changes section."
            write_findings_json([msg])
            return 0 if args.report_only else 1

    write_findings_json([])
    print("weakened-tests: no weakening detected.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
#!/usr/bin/env python3
"""Detect CI/script/test guard weakening in PR diffs. Stdlib only."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

RULE_SCAN_INCOMPLETE = "scan-incomplete"


@dataclass
class Finding:
    rule_id: str
    path: str
    line: int | None
    reason: str
    severity: str = "error"

    def to_detail(self) -> str:
        loc = f"{self.path}:{self.line}" if self.line else self.path
        return f"[{self.rule_id}] {loc}: {self.reason}"

    def to_json(self, repo: str, pr: int | None, check: str) -> dict:
        return {
            "repo": repo,
            "pr": pr,
            "check": check,
            "severity": self.severity,
            "rule_id": self.rule_id,
            "file": self.path,
            "line": self.line,
            "detail": self.to_detail(),
        }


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


def unified_diff(base: str, head: str) -> str:
    return run_git("diff", f"{base}...{head}")


def file_at_ref(ref: str, path: str) -> str | None:
    r = subprocess.run(
        ["git", "show", f"{ref}:{path}"],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        return None
    return r.stdout


def policy_from_base(base_ref: str, policy_path: str) -> dict:
    raw = file_at_ref(base_ref, policy_path)
    if not raw:
        return {}
    return json.loads(raw)


def has_test_changes_section(body: str | None) -> bool:
    if not body:
        return False
    return bool(re.search(r"(?im)(?:^#+\s*test changes\b|^test changes\s*:)", body))


def downgrade_if_reviewed(findings: list[Finding], labels: list[str], body: str) -> None:
    if "test-change-reviewed" not in labels:
        return
    if not has_test_changes_section(body):
        return
    for f in findings:
        f.severity = "info"


def parse_diff_hunks(diff_text: str) -> list[tuple[str, list[tuple[int, str, str]]]]:
    """Return [(path, [(new_line_no, prefix, content), ...]), ...]."""
    files: list[tuple[str, list[tuple[int, str, str]]]] = []
    current_path = ""
    lines: list[tuple[int, str, str]] = []
    new_line = 0
    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            if current_path and lines:
                files.append((current_path, lines))
            lines = []
            current_path = ""
            new_line = 0
            continue
        if line.startswith("+++ b/"):
            current_path = line[6:].strip()
            continue
        if line.startswith("@@"):
            m = re.search(r"\+(\d+)", line)
            new_line = int(m.group(1)) if m else 0
            continue
        if not current_path:
            continue
        if line.startswith("+") and not line.startswith("+++"):
            content = line[1:]
            lines.append((new_line, "+", content))
            new_line += 1
        elif line.startswith("-") and not line.startswith("---"):
            lines.append((new_line, "-", line[1:]))
        elif line.startswith(" "):
            new_line += 1
    if current_path and lines:
        files.append((current_path, lines))
    return files


def scan_added_lines(
    path: str,
    rows: list[tuple[int, str, str]],
    *,
    patterns: list[tuple[str, re.Pattern, str]],
    findings: list[Finding],
) -> None:
    for line_no, prefix, content in rows:
        if prefix != "+":
            continue
        for rule_id, pat, reason in patterns:
            if pat.search(content):
                findings.append(Finding(rule_id, path, line_no, reason))


SHELL_WEAKEN = [
    ("ci-or-true", re.compile(r"\|\|\s*true\b"), "added `|| true` (masks failure)"),
    ("ci-exit-zero", re.compile(r";\s*exit\s+0\b"), "added `; exit 0` (masks failure)"),
    ("ci-set-plus-e", re.compile(r"\bset\s+\+e\b"), "added `set +e` (continue on error)"),
]

YAML_WEAKEN = [
    (
        "ci-continue-on-error",
        re.compile(r"continue-on-error:\s*true", re.I),
        "added continue-on-error: true",
    ),
    ("ci-if-false", re.compile(r"if:\s*false\b", re.I), "added if: false (skips step/job)"),
]

SUPPRESS_PATTERNS = [
    ("suppress-ts-ignore", re.compile(r"@ts-ignore\b"), "added @ts-ignore"),
    ("suppress-ts-nocheck", re.compile(r"@ts-nocheck\b"), "added @ts-nocheck"),
    ("suppress-eslint", re.compile(r"eslint-disable"), "added eslint-disable"),
    ("suppress-noqa", re.compile(r"#\s*noqa\b"), "added # noqa"),
    ("suppress-type-ignore", re.compile(r"#\s*type:\s*ignore\b"), "added # type: ignore"),
    ("suppress-pytest-skip", re.compile(r"@pytest\.mark\.(skip|xfail)"), "added pytest skip/xfail"),
    (
        "suppress-test-only",
        re.compile(r"\.(skip|only)\b|\.xit\s*\("),
        "added .skip/.only/xit",
    ),
]

ENV_TEST_BRANCH = [
    (
        "env-test-branch",
        re.compile(
            r"NODE_ENV\s*===?\s*['\"]test['\"]|process\.env\.CI\b|['\"]CI['\"]\s+in\s+os\.environ"
        ),
        "branch on test/CI environment",
    ),
    (
        "env-pytest-import",
        re.compile(r"['\"]pytest['\"]\s+in\s+sys\.modules"),
        "branch on pytest in sys.modules",
    ),
]

COV_LOWER = re.compile(
    r"(--cov-fail-under|--fail-under|coverageThreshold|lines|branches|functions|statements)"
    r"[\s:]*['\"]?(\d+)",
    re.I,
)


def numeric_in_line(line: str, key_pat: re.Pattern) -> list[int]:
    vals: list[int] = []
    for m in key_pat.finditer(line):
        g = m.group(2) if m.lastindex and m.lastindex >= 2 else m.group(1)
        if g and g.isdigit():
            vals.append(int(g))
    return vals


def scan_coverage_regression(path: str, base_ref: str, head_ref: str, findings: list[Finding]) -> None:
    old = file_at_ref(base_ref, path)
    new = file_at_ref(head_ref, path)
    if new is None or old is None:
        return
    key = re.compile(
        r"(--cov-fail-under[= ](\d+)|--fail-under[= ](\d+)|"
        r'"lines"\s*:\s*(\d+)|threshold[^\d]*(\d+))',
        re.I,
    )

    def extract(text: str) -> list[int]:
        nums: list[int] = []
        for line in text.splitlines():
            if "cov" in line.lower() or "coverage" in line.lower() or "threshold" in line.lower():
                for m in key.finditer(line):
                    for g in m.groups():
                        if g and str(g).isdigit():
                            nums.append(int(g))
        return nums

    ob, nb = extract(old), extract(new)
    if ob and nb and min(nb) < min(ob):
        findings.append(
            Finding(
                "cov-threshold-lowered",
                path,
                None,
                f"coverage threshold lowered ({min(ob)} -> {min(nb)})",
            )
        )


STRICT_KEYS = (
    "strict",
    "noImplicitAny",
    "noImplicitReturns",
    "noImplicitThis",
    "strictNullChecks",
)


def scan_tsconfig(path: str, base_ref: str, head_ref: str, findings: list[Finding]) -> None:
    if not path.endswith("tsconfig.json") and "tsconfig" not in path:
        return
    old, new = file_at_ref(base_ref, path), file_at_ref(head_ref, path)
    if not old or not new:
        return
    for key in STRICT_KEYS:
        if re.search(rf'"{key}"\s*:\s*true', old) and re.search(rf'"{key}"\s*:\s*false', new):
            findings.append(Finding("lint-tsconfig-loosened", path, None, f"{key} true -> false"))


def scan_workflow_structure(
    path: str,
    rows: list[tuple[int, str, str]],
    findings: list[Finding],
) -> None:
    if not path.replace("\\", "/").startswith(".github/workflows/"):
        return
    removed_jobs = 0
    removed_steps = 0
    for _, prefix, content in rows:
        if prefix != "-":
            continue
        if re.match(r"^\s{2}\w+:\s*$", content) or re.match(r"^\s{4}\w+:\s*$", content):
            if "jobs:" not in content and "steps:" not in content:
                pass
        if re.match(r"^\s{4}\w[\w-]*:\s*$", content):
            removed_jobs += 1
        if re.match(r"^\s{6}-\s", content) or re.match(r"^\s{8}-\s", content):
            if "uses:" in content or "run:" in content:
                removed_steps += 1
    if removed_jobs:
        findings.append(
            Finding("ci-job-removed", path, None, f"possible job(s) removed ({removed_jobs} hint lines)")
        )
    if removed_steps >= 2:
        findings.append(
            Finding("ci-step-removed", path, None, f"workflow steps removed ({removed_steps} lines)")
        )


def scan_snapshots_deleted(base: str, head: str, findings: list[Finding]) -> None:
    out = run_git("diff", "--name-status", f"{base}...{head}")
    for line in out.splitlines():
        if not line.startswith("D"):
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        path = parts[1]
        if path.endswith(".snap"):
            findings.append(Finding("snapshot-deleted", path, None, "snapshot file deleted"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="base branch ref (e.g. origin/main)")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--policy-path", default="config/guard-weakening.json")
    ap.add_argument("--labels", default=os.environ.get("PR_LABELS", ""))
    ap.add_argument("--pr-body", default=os.environ.get("PR_BODY", ""))
    ap.add_argument("--findings-out", default=None)
    ap.add_argument("--check", default="guard-weakening")
    ap.add_argument("--report-only", action="store_true")
    args = ap.parse_args()

    repo_slug = os.environ.get("GITHUB_REPOSITORY", "")
    pr_num = os.environ.get("GITHUB_EVENT_PULL_REQUEST_NUMBER", "")
    pr_int = int(pr_num) if str(pr_num).isdigit() else None
    labels = [x.strip() for x in args.labels.split(",") if x.strip()]
    findings: list[Finding] = []

    try:
        merge_base = run_git("merge-base", args.base, args.head).strip() or args.base
        _ = policy_from_base(args.base, args.policy_path)
        diff_text = unified_diff(merge_base, args.head)
        for path, rows in parse_diff_hunks(diff_text):
            norm = path.replace("\\", "/")
            if norm.endswith((".yml", ".yaml")):
                scan_added_lines(path, rows, patterns=YAML_WEAKEN, findings=findings)
                scan_workflow_structure(path, rows, findings)
            if norm.endswith((".sh", ".bash", "Makefile")) or "/scripts/" in norm or norm.startswith(".github/"):
                scan_added_lines(path, rows, patterns=SHELL_WEAKEN, findings=findings)
            scan_added_lines(path, rows, patterns=SUPPRESS_PATTERNS, findings=findings)
            scan_added_lines(path, rows, patterns=ENV_TEST_BRANCH, findings=findings)
            if "eslint" in norm.lower() or ".eslintrc" in norm:
                for line_no, prefix, content in rows:
                    if prefix == "+" and re.search(r":\s*['\"]off['\"]|:\s*0\b|:\s*['\"]warn['\"]", content):
                        findings.append(
                            Finding(
                                "lint-eslint-loosened",
                                path,
                                line_no,
                                "eslint rule relaxed to off/warn/0",
                            )
                        )
            scan_tsconfig(path, merge_base, args.head, findings)
            scan_coverage_regression(path, merge_base, args.head, findings)

        scan_snapshots_deleted(merge_base, args.head, findings)
    except Exception as exc:  # noqa: BLE001 — fail closed
        findings = [
            Finding(
                RULE_SCAN_INCOMPLETE,
                "",
                None,
                f"scan error: {exc}",
            )
        ]

    downgrade_if_reviewed(findings, labels, args.pr_body)

    payload = [f.to_json(repo_slug, pr_int, args.check) for f in findings]

    if args.findings_out:
        Path(args.findings_out).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    for f in findings:
        print(f"- {f.to_detail()}")

    if not findings:
        print("guard-weakening: no issues detected.")
        return 0

    blocking = [f for f in findings if f.severity != "info" and f.rule_id == RULE_SCAN_INCOMPLETE]
    if blocking and not args.report_only:
        return 1
    if any(f.severity == "error" for f in findings) and not args.report_only:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
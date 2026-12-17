#!/usr/bin/env python3
"""Simulate an app repo that has workflows but no vendored b-team-checks ci/."""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BTEAM = ROOT  # stands in for .bteam-checks checkout at pinned ref
FIXTURE = ROOT / "tests/fixtures/caller-sim"


def main() -> int:
    workflow_path = ROOT / ".github/workflows/workflow-lint.yml"
    text = workflow_path.read_text(encoding="utf-8")
    for needle in (
        "repository: edge-dash/b-team-checks",
        "path: .bteam-checks",
        "$BTEAM_DIR/ci/workflow_hygiene.py",
    ):
        if needle not in text:
            print(f"workflow-lint.yml missing required caller pattern: {needle!r}", file=sys.stderr)
            return 1

    with tempfile.TemporaryDirectory() as td:
        caller = Path(td)
        dest = caller / ".github/workflows"
        dest.mkdir(parents=True)
        shutil.copytree(FIXTURE / ".github/workflows", dest, dirs_exist_ok=True)
        if (caller / "ci").exists():
            print("fixture must not include ci/", file=sys.stderr)
            return 1

        r = subprocess.run(
            [sys.executable, str(BTEAM / "ci/workflow_hygiene.py"), "--root", str(caller), "--report-only"],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            print(r.stdout, r.stderr, file=sys.stderr)
            return r.returncode

    print("caller-sim: hygiene OK using b-team-checks scripts on caller tree without top-level ci/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
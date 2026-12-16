#!/usr/bin/env python3
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUARD = ROOT / "ci/guard-weakening.py"
FIX = ROOT / "tests/fixtures/guard-repo"


def run_guard(base: str = "base", head: str = "HEAD", **kw) -> subprocess.CompletedProcess:
    cmd = [
        "python3",
        str(GUARD),
        "--base",
        base,
        "--head",
        head,
        "--policy-path",
        "config/guard-weakening.json",
    ]
    for k, v in kw.items():
        cmd.append(f"--{k.replace('_', '-')}")
        cmd.append(v)
    return subprocess.run(cmd, cwd=FIX, capture_output=True, text=True)


class TestGuardWeakening(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        FIX.mkdir(parents=True, exist_ok=True)
        cfg = FIX / "config"
        cfg.mkdir(exist_ok=True)
        (cfg / "guard-weakening.json").write_text('{"version":1}\n', encoding="utf-8")
        if (FIX / ".git").exists():
            return
        subprocess.check_call(["git", "init", "-b", "main"], cwd=FIX)
        subprocess.check_call(["git", "config", "user.email", "t@example.com"], cwd=FIX)
        subprocess.check_call(["git", "config", "user.name", "t"], cwd=FIX)
        wf = FIX / ".github/workflows/ci.yml"
        wf.parent.mkdir(parents=True)
        wf.write_text(
            "name: ci\non: push\njobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n      - run: npm test\n",
            encoding="utf-8",
        )
        subprocess.check_call(["git", "add", "."], cwd=FIX)
        subprocess.check_call(["git", "commit", "-m", "base"], cwd=FIX)
        subprocess.check_call(["git", "branch", "base"], cwd=FIX)
        subprocess.check_call(["git", "checkout", "-b", "feature"], cwd=FIX)

    def setUp(self):
        subprocess.check_call(["git", "checkout", "feature"], cwd=FIX)
        subprocess.check_call(["git", "reset", "--hard", "base"], cwd=FIX)

    def test_continue_on_error_detected(self):
        wf = FIX / ".github/workflows/ci.yml"
        wf.write_text(
            wf.read_text(encoding="utf-8")
            + "      - run: flaky\n        continue-on-error: true\n",
            encoding="utf-8",
        )
        subprocess.check_call(["git", "add", wf], cwd=FIX)
        subprocess.check_call(["git", "commit", "-m", "weaken"], cwd=FIX)
        r = run_guard()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("continue-on-error", r.stdout)

    def test_clean_passes(self):
        r = run_guard()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_downgrade_with_label(self):
        wf = FIX / "scripts/run.sh"
        wf.parent.mkdir(exist_ok=True)
        wf.write_text("#!/bin/sh\nset -e\ntrue || true\n", encoding="utf-8")
        subprocess.check_call(["git", "add", wf], cwd=FIX)
        subprocess.check_call(["git", "commit", "-m", "or true"], cwd=FIX)
        body = "## Test changes\n- ci tweak\n"
        r = run_guard(labels="test-change-reviewed", pr_body=body)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ci-or-true", r.stdout)


if __name__ == "__main__":
    unittest.main()
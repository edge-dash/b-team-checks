#!/usr/bin/env python3
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DETECTOR = ROOT / "ci/weakened-tests.py"
CONFIG = ROOT / "config/repos.json"
FIX = ROOT / "tests/fixtures/weakened-repo"


def run_detector(base: str = "base", head: str = "HEAD", labels: str = "", body: str = ""):
    env = {"PR_LABELS": labels, "PR_BODY": body}
    return subprocess.run(
        [
            "python3",
            str(DETECTOR),
            "--base",
            base,
            "--head",
            head,
            "--config",
            str(CONFIG),
            "--repo-key",
            "certifyrep",
            "--labels",
            labels,
            "--pr-body",
            body,
        ],
        cwd=FIX,
        capture_output=True,
        text=True,
        env={**dict(__import__("os").environ), **env},
    )


class TestWeakenedTests(unittest.TestCase):
    def setUp(self):
        subprocess.check_call(["git", "checkout", "feature"], cwd=FIX)
        subprocess.check_call(["git", "reset", "--hard", "base"], cwd=FIX)

    @classmethod
    def setUpClass(cls):
        FIX.mkdir(parents=True, exist_ok=True)
        if (FIX / ".git").exists():
            return
        subprocess.check_call(["git", "init", "-b", "main"], cwd=FIX)
        subprocess.check_call(["git", "config", "user.email", "t@example.com"], cwd=FIX)
        subprocess.check_call(["git", "config", "user.name", "t"], cwd=FIX)
        (FIX / "src").mkdir(exist_ok=True)
        testfile = FIX / "src/foo.test.ts"
        testfile.write_text(
            "import { it, expect } from 'vitest';\n"
            "it('works', () => { expect(1).toBe(1); expect(2).toEqual(2); });\n",
            encoding="utf-8",
        )
        subprocess.check_call(["git", "add", "."], cwd=FIX)
        subprocess.check_call(["git", "commit", "-m", "base"], cwd=FIX)
        subprocess.check_call(["git", "branch", "base"], cwd=FIX)
        subprocess.check_call(["git", "checkout", "-b", "feature"], cwd=FIX)

    def test_add_tests_passes(self):
        (FIX / "src/bar.test.ts").write_text(
            "it('new', () => { expect(1).toBe(1); });\n", encoding="utf-8"
        )
        subprocess.check_call(["git", "add", "src/bar.test.ts"], cwd=FIX)
        subprocess.check_call(["git", "commit", "-m", "add test"], cwd=FIX)
        r = run_detector(base="base", head="HEAD")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_add_skip_fails(self):
        p = FIX / "src/foo.test.ts"
        text = p.read_text(encoding="utf-8")
        p.write_text(text.replace("it('works'", "it.skip('works'"), encoding="utf-8")
        subprocess.check_call(["git", "add", p], cwd=FIX)
        subprocess.check_call(["git", "commit", "-m", "skip"], cwd=FIX)
        r = run_detector(base="base", head="HEAD")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("P20", r.stdout)

    def test_labeled_with_section_passes(self):
        p = FIX / "src/foo.test.ts"
        text = p.read_text(encoding="utf-8")
        p.write_text(text.replace("it('works'", "it.skip('works'"), encoding="utf-8")
        subprocess.check_call(["git", "add", p], cwd=FIX)
        subprocess.check_call(["git", "commit", "-m", "skip2"], cwd=FIX)
        body = "## Test changes\n- skip for flaky network\n"
        r = run_detector(labels="test-change-reviewed", body=body, base="base", head="HEAD")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
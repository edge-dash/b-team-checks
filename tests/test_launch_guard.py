#!/usr/bin/env python3
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUARD = ROOT / "bin/launch-guard.py"


def run_guard(req: dict, extra: list[str] | None = None) -> subprocess.CompletedProcess:
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(req, f)
        path = f.name
    cmd = ["python3", str(GUARD), "--request", path, "--root", str(ROOT)]
    if extra:
        cmd.extend(extra)
    return subprocess.run(cmd, capture_output=True, text=True)


class TestLaunchGuard(unittest.TestCase):
    def base(self, **kw):
        d = {
            "repo": "konstantinbozukov/brea",
            "model": "composer-2.5",
            "fast": False,
            "variant": "default",
            "branch": "main",
            "task": "fix the thing",
            "task_id": "brea-fix-1",
        }
        d.update(kw)
        return d

    def test_allows_composer(self):
        r = run_guard(self.base())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("composer-2.5", r.stdout)

    def test_refuses_missing_model(self):
        r = run_guard(self.base(model=""))
        self.assertNotEqual(r.returncode, 0)

    def test_refuses_fast_true(self):
        r = run_guard(self.base(fast=True))
        self.assertNotEqual(r.returncode, 0)

    def test_refuses_fast_variant(self):
        r = run_guard(self.base(variant="fast"))
        self.assertNotEqual(r.returncode, 0)

    def test_refuses_missing_task_id(self):
        d = self.base()
        del d["task_id"]
        r = run_guard(d)
        self.assertNotEqual(r.returncode, 0)

    def test_refuses_fast_in_name(self):
        r = run_guard(self.base(model="grok-4.7-fast"))
        self.assertNotEqual(r.returncode, 0)

    def test_refuses_grok_without_escalation(self):
        r = run_guard(self.base(model="grok-4.7"))
        self.assertNotEqual(r.returncode, 0)

    def test_allows_grok_with_quotes(self):
        r = run_guard(
            self.base(
                model="grok-4.7",
                composer_failed=True,
                konstantin_ok_quote="use grok for this",
            )
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_refuses_parallel(self):
        r = run_guard(
            self.base(running_agents=[{"repo": "konstantinbozukov/brea", "branch": "main"}])
        )
        self.assertNotEqual(r.returncode, 0)

    def test_allows_parallel_with_quote(self):
        r = run_guard(
            self.base(
                parallel_ok_quote="go ahead",
                running_agents=[{"repo": "konstantinbozukov/brea", "branch": "main"}],
            )
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_refuses_red_branch(self):
        r = run_guard(self.base(branch_latest_ci_red=True))
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
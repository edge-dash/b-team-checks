#!/usr/bin/env python3
"""safe-merge tests with a fake gh on PATH."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "bin/safe-merge.sh"


class FakeGh:
    def __init__(self):
        self.merge_called = False
        self.pr_state = {
            "state": "OPEN",
            "isDraft": False,
            "headRefOid": "abc123",
            "labels": [],
        }
        self.checks = [{"name": "ci", "state": "SUCCESS", "bucket": "pass"}]
        self.files = ["README.md"]

    def script(self) -> str:
        state = self

        class Builder:
            pass

        b = Builder()
        b.merge_called = False

        code = f'''
import json, sys, os
merge_called = [False]

def main():
    cmd = sys.argv[1:]
    if len(cmd) >= 2 and cmd[0] == "pr" and cmd[1] == "view":
        print({json.dumps(json.dumps(self.pr_state))})
        return
    if len(cmd) >= 2 and cmd[0] == "pr" and cmd[1] == "checks":
        print({json.dumps(json.dumps(self.checks))})
        return
    if len(cmd) >= 2 and cmd[0] == "pr" and cmd[1] == "diff":
        for f in {json.dumps(self.files)}:
            print(f)
        return
    if cmd[0] == "api":
        path = next((a for a in cmd[1:] if not a.startswith("-")), "")
        if "-X" in cmd:
            merge_called[0] = True
            print(json.dumps({{"sha": "mergedsha"}}))
            return
        if "workflows" in path and "/runs" not in path:
            print(json.dumps({{"workflows":[{{"name":"ci","path":".github/workflows/ci.yml"}}]}}))
            return
        if "/runs" in path:
            print(json.dumps({{"workflow_runs":[{{"status":"completed","conclusion":"success"}}]}}))
            return
    print("unknown gh", cmd, file=sys.stderr)
    sys.exit(1)

if __name__ == "__main__":
    main()
'''
        return code


class TestSafeMerge(unittest.TestCase):
    def run_sm(self, fake: FakeGh, *args: str) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as td:
            gh = Path(td) / "gh"
            gh.write_text("#!/usr/bin/env python3\n" + fake.script(), encoding="utf-8")
            gh.chmod(0o755)
            e = os.environ.copy()
            e["PATH"] = f"{td}:{e.get('PATH','')}"
            e["BTEAM_CHECKS_ROOT"] = str(ROOT)
            return subprocess.run(
                [
                    "bash",
                    str(SCRIPT),
                    "konstantinbozukov/certifyrep",
                    "1",
                    "--match-head-commit",
                    "abc123",
                    *args,
                ],
                capture_output=True,
                text=True,
                env=e,
            )

    def test_dry_run_merges_nothing(self):
        f = FakeGh()
        r = self.run_sm(f, "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("dry-run", r.stdout)

    def test_draft_refused(self):
        f = FakeGh()
        f.pr_state["isDraft"] = True
        r = self.run_sm(f, "--dry-run")
        self.assertNotEqual(r.returncode, 0)

    def test_sha_mismatch(self):
        f = FakeGh()
        f.pr_state["headRefOid"] = "other"
        r = self.run_sm(f, "--dry-run")
        self.assertNotEqual(r.returncode, 0)

    def test_failing_check_refused(self):
        f = FakeGh()
        f.checks = [{"name": "ci", "state": "FAILURE", "bucket": "fail"}]
        r = self.run_sm(f, "--dry-run")
        self.assertNotEqual(r.returncode, 0)

    def test_risky_without_his_merge(self):
        f = FakeGh()
        f.files = ["package.json"]
        r = self.run_sm(f, "--dry-run")
        self.assertNotEqual(r.returncode, 0)

    def test_admin_refused(self):
        f = FakeGh()
        r = subprocess.run(
            ["bash", str(SCRIPT), "o/r", "1", "abc", "--admin"],
            capture_output=True,
            text=True,
            env={**os.environ, "BTEAM_CHECKS_ROOT": str(ROOT)},
        )
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
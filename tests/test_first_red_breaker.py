#!/usr/bin/env python3
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "ci/first-red-breaker.sh"


class TestFirstRedBreaker(unittest.TestCase):
    def run_script(self, env: dict, runs_payload: dict) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as td:
            fake_gh = Path(td) / "gh"
            fake_gh.write_text(
                "#!/usr/bin/env python3\n"
                "import json, os, sys\n"
                "path = sys.argv[2] if len(sys.argv) > 2 else ''\n"
                "if path.endswith('/workflows') or path.endswith('/workflows/'):\n"
                "  print(json.dumps({'workflows':[{'name':'ci','path':'.github/workflows/ci.yml','id':1}]}))\n"
                "  sys.exit(0)\n"
                "if '/runs' in path:\n"
                f"  print({json.dumps(json.dumps(runs_payload))})\n"
                "  sys.exit(0)\n"
                "print('{}')\n",
                encoding="utf-8",
            )
            fake_gh.chmod(0o755)
            e = os.environ.copy()
            for k in list(e):
                if k.startswith("BTEAM_"):
                    del e[k]
            e.update(env)
            e["PATH"] = f"{td}:{e.get('PATH','')}"
            return subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, env=e)

    def test_retry_ok_skips(self):
        r = self.run_script(
            {"REPO": "o/r", "BRANCH": "b", "WORKFLOW_FILE": "ci.yml", "LABELS": "retry-ok"},
            {"workflow_runs": []},
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("retry-ok", r.stdout)

    def test_prior_failure_blocks(self):
        r = self.run_script(
            {
                "REPO": "o/r",
                "BRANCH": "b",
                "WORKFLOW_FILE": "ci.yml",
                "LABELS": "",
                "GITHUB_RUN_ID": "999",
                "HEAD_SHA": "deadbeef",
            },
            {
                "workflow_runs": [
                    {"id": 999, "conclusion": None},
                    {"id": 1, "conclusion": "failure", "head_sha": "deadbeef"},
                ]
            },
        )
        self.assertEqual(r.returncode, 1)
        self.assertIn("P23", r.stdout + r.stderr)

    def test_prior_failure_other_sha_ignored(self):
        r = self.run_script(
            {
                "REPO": "o/r",
                "BRANCH": "b",
                "WORKFLOW_FILE": "ci.yml",
                "GITHUB_RUN_ID": "999",
                "HEAD_SHA": "newsha",
            },
            {
                "workflow_runs": [
                    {"id": 1, "conclusion": "failure", "head_sha": "oldsha"},
                ]
            },
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_clean_passes(self):
        r = self.run_script(
            {"REPO": "o/r", "BRANCH": "b", "WORKFLOW_FILE": "ci.yml", "GITHUB_RUN_ID": "2"},
            {"workflow_runs": [{"id": 1, "conclusion": "success"}]},
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_report_only_exits_zero_on_prior_failure(self):
        with tempfile.TemporaryDirectory() as td:
            findings = Path(td) / "f.json"
            e = os.environ.copy()
            e.update(
                {
                    "REPO": "o/r",
                    "BRANCH": "b",
                    "WORKFLOW_FILE": "ci.yml",
                    "LABELS": "",
                    "GITHUB_RUN_ID": "999",
                    "BTEAM_REPORT_ONLY": "1",
                    "BTEAM_FINDINGS_FILE": str(findings),
                }
            )
            fake_gh = Path(td) / "gh"
            fake_gh.write_text(
                "#!/usr/bin/env python3\n"
                "import json, sys\n"
                "path = sys.argv[2] if len(sys.argv) > 2 else ''\n"
                "if '/runs' in path:\n"
                + f"  print({json.dumps(json.dumps({'workflow_runs':[{'id':1,'conclusion':'failure'}]}))})\n"
                "  sys.exit(0)\n"
                "print('{}')\n",
                encoding="utf-8",
            )
            fake_gh.chmod(0o755)
            e["PATH"] = f"{td}:{e.get('PATH','')}"
            r = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, env=e)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("report-only", r.stdout)
            data = json.loads(findings.read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(data), 1)


if __name__ == "__main__":
    unittest.main()
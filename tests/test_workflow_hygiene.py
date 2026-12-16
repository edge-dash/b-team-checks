#!/usr/bin/env python3
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HYGIENE = ROOT / "ci/workflow_hygiene.py"


class TestWorkflowHygiene(unittest.TestCase):
    def test_flags_unpinned_action(self):
        with tempfile.TemporaryDirectory() as td:
            wf = Path(td) / ".github/workflows/x.yml"
            wf.parent.mkdir(parents=True)
            wf.write_text(
                "name: x\non: pull_request\npermissions:\n  contents: read\n"
                "concurrency:\n  group: x-${{ github.ref }}\n  cancel-in-progress: true\n"
                "jobs:\n  j:\n    runs-on: ubuntu-latest\n"
                "    timeout-minutes: 5\n    steps:\n      - uses: actions/checkout@v4\n",
                encoding="utf-8",
            )
            r = subprocess.run(
                ["python3", str(HYGIENE), "--root", td],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r.returncode, 1)
            self.assertIn("wf-unpinned-action", r.stdout)

    def test_passes_pinned_workflow(self):
        with tempfile.TemporaryDirectory() as td:
            wf = Path(td) / ".github/workflows/x.yml"
            wf.parent.mkdir(parents=True)
            sha = "11d5960a326750d5838078e36cf38b85af677262"
            wf.write_text(
                f"name: x\non: pull_request\npermissions:\n  contents: read\n"
                f"concurrency:\n  group: x\n  cancel-in-progress: true\n"
                f"jobs:\n  j:\n    runs-on: ubuntu-latest\n    timeout-minutes: 5\n"
                f"    steps:\n      - uses: actions/checkout@{sha} # v4\n",
                encoding="utf-8",
            )
            r = subprocess.run(
                ["python3", str(HYGIENE), "--root", td],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
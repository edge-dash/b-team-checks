#!/usr/bin/env python3
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "ci/bteam_findings.py"


class TestBteamFindings(unittest.TestCase):
    def test_publish_report_only_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "f.json"
            path.write_text(
                json.dumps(
                    [
                        {
                            "repo": "o/r",
                            "pr": 1,
                            "check": "test-integrity",
                            "severity": "error",
                            "detail": "sample",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            r = subprocess.run(
                ["python3", str(PY), "publish", "--findings", str(path), "--check", "test-integrity", "--report-only"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("BTEAM_FINDING", r.stdout)

    def test_publish_blocking_fails_without_report_only(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "f.json"
            path.write_text(
                json.dumps([{"detail": "x", "check": "first-red-guard", "severity": "error", "repo": "o/r"}]),
                encoding="utf-8",
            )
            r = subprocess.run(
                ["python3", str(PY), "publish", "--findings", str(path), "--check", "first-red-guard"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r.returncode, 1)


if __name__ == "__main__":
    unittest.main()
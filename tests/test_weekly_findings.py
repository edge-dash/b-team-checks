#!/usr/bin/env python3
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "bin/weekly-findings.py"
FIX = ROOT / "tests/fixtures/weekly-findings"


class TestWeeklyFindings(unittest.TestCase):
    def _load_mod(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("weekly_findings", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        assert spec.loader
        spec.loader.exec_module(mod)
        return mod

    def test_render_from_fixtures(self) -> None:
        mod = self._load_mod()

        sample = json.loads((FIX / "findings-a.json").read_text(encoding="utf-8"))
        md = mod.render_markdown({"konstantinbozukov/brea": sample})
        self.assertIn("konstantinbozukov/brea", md)
        self.assertIn("test-integrity", md)
        self.assertIn("would have blocked", md)
        self.assertIn("PR#42", md)

    def test_aggregate_with_fake_gh(self) -> None:
        mod = self._load_mod()

        runs_payload = [
            {
                "databaseId": 100,
                "workflowName": "Test integrity",
                "createdAt": "2099-01-02T00:00:00Z",
            }
        ]
        findings = json.loads((FIX / "findings-a.json").read_text(encoding="utf-8"))

        def fake_gh(cmd, check=True):
            joined = " ".join(cmd)
            if "run list" in joined:
                return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(runs_payload), stderr="")
            if "run download" in joined:
                out_dir = cmd[cmd.index("--dir") + 1]
                dest = Path(out_dir) / "bteam-findings.json"
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(json.dumps(findings), encoding="utf-8")
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="missing")

        with tempfile.TemporaryDirectory() as td:
            by_repo = mod.aggregate(
                ["konstantinbozukov/brea"],
                days=7,
                gh_run=fake_gh,
                work_dir=Path(td),
            )
        self.assertEqual(len(by_repo["konstantinbozukov/brea"]), 1)


if __name__ == "__main__":
    unittest.main()
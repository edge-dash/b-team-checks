#!/usr/bin/env python3
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PARSER = ROOT / "ci/parse_external_linters.py"


class TestParseExternalLinters(unittest.TestCase):
    def test_zizmor_json_ignores_info_noise(self):
        payload = [
            {
                "ident": "artipacked",
                "desc": "credential persistence",
                "ignored": False,
                "locations": [
                    {
                        "symbolic": {
                            "key": {"Local": {"given_path": ".github/workflows/a.yml"}},
                            "annotation": "does not set persist-credentials: false",
                        },
                        "concrete": {"location": {"start_point": {"row": 10, "column": 0}}},
                    }
                ],
            }
        ]
        with tempfile.TemporaryDirectory() as td:
            inp = Path(td) / "z.json"
            out = Path(td) / "out.json"
            inp.write_text(json.dumps(payload), encoding="utf-8")
            subprocess.check_call(
                [
                    "python3",
                    str(PARSER),
                    "--tool",
                    "zizmor",
                    "--input",
                    str(inp),
                    "--findings-out",
                    str(out),
                ]
            )
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(len(data), 1)
            self.assertEqual(data[0]["rule_id"], "artipacked")
            self.assertNotIn("INFO audit", data[0]["detail"])

    def test_actionlint_skips_non_diagnostic_lines(self):
        text = "random noise\n.github/workflows/x.yml:1:2: bad thing [syntax]\n"
        with tempfile.TemporaryDirectory() as td:
            inp = Path(td) / "a.out"
            out = Path(td) / "out.json"
            inp.write_text(text, encoding="utf-8")
            subprocess.check_call(
                [
                    "python3",
                    str(PARSER),
                    "--tool",
                    "actionlint",
                    "--input",
                    str(inp),
                    "--findings-out",
                    str(out),
                ]
            )
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(len(data), 1)
            self.assertIn("bad thing", data[0]["detail"])


if __name__ == "__main__":
    unittest.main()
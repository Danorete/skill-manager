from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout

from tests.helpers import TempClaudeHome, make_skill
from skillmgr.cli import main


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class CliCoreTests(TempClaudeHome):
    def setUp(self):
        super().setUp()
        make_skill(self.paths.skills_dir, "a", "Alpha does things",
                   {"scripts/run.sh": "echo hi\n", "notes.md": "x"})
        plug = self.paths.plugins_dir / "synced" / "u" / "myplug" / "skills"
        make_skill(plug, "b")

    def test_list_empty_hint(self):
        code, out, _ = run(["list"])
        self.assertEqual(code, 0)
        self.assertIn("skillm scan", out)

    def test_cli_list_json(self):
        self.assertEqual(run(["scan"])[0], 0)
        code, out, _ = run(["list", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual({d["name"] for d in data}, {"a", "b"})
        for key in ("name", "scope", "source_type", "installed_at", "last_used_at", "description"):
            self.assertIn(key, data[0])
        plug = json.loads(run(["list", "--json", "--scope", "plugin"])[1])
        self.assertEqual([d["name"] for d in plug], ["b"])
        unk = json.loads(run(["list", "--json", "--unknown"])[1])
        self.assertEqual([d["name"] for d in unk], ["a"])

    def test_list_human(self):
        run(["scan"])
        code, out, _ = run(["list"])
        self.assertIn("Alpha does things", out)
        self.assertIn("personal", out)

    def test_scan_json(self):
        code, out, _ = run(["scan", "--json"])
        self.assertEqual(json.loads(out)["total"], 2)

    def test_cli_info_ambiguous(self):
        proj = self.tmp / "proj"
        dup_p = make_skill(proj / ".claude" / "skills", "dup")
        dup_s = make_skill(self.paths.skills_dir, "dup")
        run(["scan", "--project", str(proj)])
        code, _, err = run(["info", "dup"])
        self.assertEqual(code, 2)
        self.assertIn(str(dup_p), err)
        self.assertIn(str(dup_s), err)
        code, out, _ = run(["info", "dup", "--path", str(dup_s)])
        self.assertEqual(code, 0)

    def test_info_files_marks_scripts(self):
        run(["scan"])
        code, out, _ = run(["info", "a"])
        self.assertEqual(code, 0)
        self.assertIn("scripts/run.sh [script]", out)
        self.assertIn("notes.md", out)
        self.assertNotIn("notes.md [script]", out)
        data = json.loads(run(["info", "a", "--json"])[1])
        self.assertIn("scripts/run.sh", data["scripts"])

    def test_info_not_found(self):
        run(["scan"])
        code, _, err = run(["info", "zzz"])
        self.assertEqual(code, 1)
        self.assertIn("zzz", err)

    def test_cli_report(self):
        run(["scan"])
        outdir = self.tmp / "out"
        code, _, _ = run(["report", "--out", str(outdir)])
        self.assertEqual(code, 0)
        md = (outdir / "skills-report.md").read_text()
        self.assertIn("| a |", md)
        csv_text = (outdir / "skills-report.csv").read_text()
        self.assertTrue(csv_text.startswith("name,scope,path"))


if __name__ == "__main__":
    unittest.main()

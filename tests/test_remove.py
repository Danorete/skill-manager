from __future__ import annotations

import io
import json
import os
import re
import unittest
from contextlib import redirect_stderr, redirect_stdout

from tests.helpers import TempClaudeHome, make_skill
from skillmgr.cli import main
from skillmgr.registry import Registry


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class RemoveTests(TempClaudeHome):
    def setUp(self):
        super().setUp()
        os.environ["SKILLM_NOW"] = "2026-12-06T12:00:00Z"
        self.a = make_skill(self.paths.skills_dir, "a", extra_files={"x.txt": "1"})
        self.b = make_skill(self.paths.skills_dir, "b")
        self.plug = make_skill(self.paths.plugins_dir / "synced" / "u" / "myplug" / "skills", "p")
        run(["scan"])

    def plan(self, *names):
        code, out, err = run(["remove", *names, "--json"])
        self.assertEqual(code, 3, err)
        return json.loads(out)

    def test_remove_plan_shows_code_only(self):
        code, out, err = run(["remove", "a"])
        self.assertEqual(code, 3)
        self.assertIn(str(self.a), out)
        self.assertIn("2 files", out)
        self.assertRegex(out, r"--confirm [0-9a-f]{8}")
        self.assertTrue(self.a.exists())

    def test_remove_with_code(self):
        c = self.plan("a")["code"]
        code, out, err = run(["remove", "a", "--confirm", c])
        self.assertEqual(code, 0, err)
        trashed = self.paths.trash_dir / "2026-12-06" / "a"
        self.assertTrue((trashed / "x.txt").exists())
        self.assertFalse(self.a.exists())
        row = Registry.load(self.paths).rows[str(self.a)]
        self.assertEqual((row.status, row.removed_at, row.trash_path),
                         ("removed", "2026-12-06T12:00:00Z", str(trashed)))

    def test_remove_stale_code(self):
        c = self.plan("a")["code"]
        (self.a / "new.txt").write_text("added later")
        code, _, err = run(["remove", "a", "--confirm", c])
        self.assertEqual(code, 3)
        self.assertTrue(self.a.exists())

    def test_remove_plugin_refused(self):
        code, _, err = run(["remove", "p"])
        self.assertEqual(code, 1)
        self.assertIn("plugin", err)
        self.assertIn("/plugin", err)
        self.assertTrue(self.plug.exists())

    def test_remove_ambiguous(self):
        proj = self.tmp / "proj"
        dup_p = make_skill(proj / ".claude" / "skills", "a")
        run(["scan", "--project", str(proj)])
        code, _, err = run(["remove", "a"])
        self.assertEqual(code, 2)
        self.assertIn(str(dup_p), err)
        c = json.loads(run(["remove", "a", "--path", str(dup_p), "--json"])[1])["code"]
        self.assertEqual(run(["remove", "a", "--path", str(dup_p), "--confirm", c])[0], 0)
        self.assertFalse(dup_p.exists())
        self.assertTrue(self.a.exists())

    def test_remove_multiple(self):
        c = self.plan("a", "b")["code"]
        self.assertEqual(run(["remove", "a", "b", "--confirm", c])[0], 0)
        self.assertFalse(self.a.exists() or self.b.exists())

    def test_code_for_other_set_rejected(self):
        c = self.plan("a")["code"]
        self.assertEqual(run(["remove", "b", "--confirm", c])[0], 3)
        self.assertTrue(self.b.exists())

    def test_trash_name_collision(self):
        c = self.plan("a")["code"]
        run(["remove", "a", "--confirm", c])
        make_skill(self.paths.skills_dir, "a")
        run(["scan"])
        c = self.plan("a")["code"]
        self.assertEqual(run(["remove", "a", "--confirm", c])[0], 0)
        self.assertTrue((self.paths.trash_dir / "2026-12-06" / "a-2").exists())


if __name__ == "__main__":
    unittest.main()

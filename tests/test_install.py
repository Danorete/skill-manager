from __future__ import annotations

import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout

from tests.helpers import TempClaudeHome, git, make_git_repo, make_skill
from skillmgr.cli import main
from skillmgr.github import parse_spec
from skillmgr.registry import Registry

SKILL = "---\nname: sql-coach\ndescription: Coaches you on SQL\n---\nbody\n"


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class ParseSpecTests(unittest.TestCase):
    def test_parse_spec(self):
        self.assertEqual(parse_spec("o/r"), ("o", "r", ""))
        self.assertEqual(parse_spec("o/r/skills/x"), ("o", "r", "skills/x"))
        self.assertEqual(parse_spec("https://github.com/o/r/tree/main/skills/x"), ("o", "r", "skills/x"))
        self.assertEqual(parse_spec("https://github.com/o/r.git"), ("o", "r", ""))
        with self.assertRaises(ValueError):
            parse_spec("justone")


class InstallTests(TempClaudeHome):
    def setUp(self):
        super().setUp()
        self.gh = self.tmp / "gh"
        os.environ["SKILLM_GIT_BASE"] = "file://" + str(self.gh) + "/"
        os.environ["SKILLM_NOW"] = "2026-12-06T12:00:00Z"
        self.repo = make_git_repo(self.gh / "o" / "r", {
            "SKILL.md": SKILL, "scripts/run.sh": "#!/bin/sh\necho one\necho two\n", "README.md": "x"})

    def preview(self, spec="o/r"):
        code, out, err = run(["preview", spec, "--json"])
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def test_preview_single_skill(self):
        p = self.preview()
        self.assertEqual((p["name"], p["description"]), ("sql-coach", "Coaches you on SQL"))
        self.assertIn("scripts/run.sh", p["files"])
        self.assertEqual(p["scripts"][0][0], "scripts/run.sh")
        self.assertIn("echo one", p["scripts"][0][1])
        self.assertRegex(p["code"], r"^[0-9a-f]{8}$")
        self.assertEqual(p["commit"], git(self.repo, "rev-parse", "HEAD"))

    def test_preview_human_shows_code(self):
        p = self.preview()
        code, out, _ = run(["preview", "o/r"])
        self.assertIn(p["code"], out)
        self.assertIn("scripts/run.sh", out)

    def test_preview_multiple_requires_choice(self):
        make_git_repo(self.gh / "o" / "multi", {"skills/a/SKILL.md": SKILL, "skills/b/SKILL.md": SKILL})
        code, _, err = run(["preview", "o/multi"])
        self.assertEqual(code, 2)
        self.assertIn("o/multi/skills/a", err)
        self.assertIn("o/multi/skills/b", err)
        self.assertEqual(run(["preview", "o/multi/skills/b"])[0], 0)

    def test_preview_no_skill(self):
        make_git_repo(self.gh / "o" / "empty", {"README.md": "x"})
        code, _, err = run(["preview", "o/empty"])
        self.assertEqual(code, 1)
        self.assertIn("SKILL.md", err)

    def test_preview_missing_repo(self):
        code, _, err = run(["preview", "o/nope"])
        self.assertEqual(code, 1)
        self.assertIn("o/nope", err)

    def test_install_requires_code(self):
        code, _, err = run(["install", "o/r"])
        self.assertEqual(code, 3)
        self.assertIn("preview", err)
        self.assertFalse((self.paths.skills_dir / "sql-coach").exists())

    def test_install_with_code(self):
        p = self.preview()
        code, out, err = run(["install", "o/r", "--confirm", p["code"], "--json"])
        self.assertEqual(code, 0, err)
        target = self.paths.skills_dir / "sql-coach"
        self.assertTrue((target / "scripts" / "run.sh").exists())
        self.assertFalse((target / ".git").exists())
        row = Registry.load(self.paths).rows[str(target)]
        self.assertEqual((row.source_type, row.source_repo, row.source_path, row.source_commit, row.installed_at),
                         ("github", "o/r", "", p["commit"], "2026-12-06T12:00:00Z"))
        self.assertEqual(row.scope, "personal")

    def test_install_code_mismatch(self):
        p = self.preview()
        (self.repo / "SKILL.md").write_text(SKILL + "evil\n")
        git(self.repo, "commit", "-qam", "change")
        code, _, err = run(["install", "o/r", "--confirm", p["code"]])
        self.assertEqual(code, 3)
        self.assertFalse((self.paths.skills_dir / "sql-coach").exists())

    def test_install_refuses_overwrite(self):
        make_skill(self.paths.skills_dir, "sql-coach", "mine")
        run(["scan"])
        p = self.preview()
        code, _, err = run(["install", "o/r", "--confirm", p["code"]])
        self.assertEqual(code, 1)
        self.assertIn("--replace", err)
        code, _, err = run(["install", "o/r", "--confirm", p["code"], "--replace"])
        self.assertEqual(code, 0, err)
        trashed = list((self.paths.trash_dir / "2026-12-06").iterdir())
        self.assertEqual([t.name for t in trashed], ["sql-coach"])
        self.assertIn("mine", (trashed[0] / "SKILL.md").read_text())
        row = Registry.load(self.paths).rows[str(self.paths.skills_dir / "sql-coach")]
        self.assertEqual(row.source_type, "github")

    def test_install_project(self):
        proj = self.tmp / "proj"
        proj.mkdir()
        p = self.preview()
        code, _, err = run(["install", "o/r", "--confirm", p["code"], "--project", str(proj)])
        self.assertEqual(code, 0, err)
        target = proj.resolve() / ".claude" / "skills" / "sql-coach"
        self.assertTrue((target / "SKILL.md").exists())
        self.assertEqual(Registry.load(self.paths).rows[str(target)].scope, "project")

    def test_install_survives_rescan(self):
        p = self.preview()
        run(["install", "o/r", "--confirm", p["code"]])
        run(["scan"])
        row = Registry.load(self.paths).get_by_name("sql-coach")[0]
        self.assertEqual(row.source_repo, "o/r")


if __name__ == "__main__":
    unittest.main()

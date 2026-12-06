from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from tests.helpers import FakeRunner, TempClaudeHome, git, make_git_repo, make_skill
from skillmgr.cli import hook_command, main
from skillmgr.frontmatter import parse_skill_md
from skillmgr.origin import whence
from skillmgr.paths import parse_iso
from skillmgr.registry import Registry, Row
from skillmgr.usage import stale_rows

SKILL = "---\nname: sql-coach\ndescription: Coaches you on SQL\n---\nbody\n"


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class HookCommandNeverFails(unittest.TestCase):
    def test_missing_script_exits_zero_silently(self):
        cmd = hook_command(script="/nonexistent/dir/skillm.py")
        self.assertIn("skillm", cmd)
        self.assertIn("log-usage", cmd)
        r = subprocess.run(cmd, shell=True, input="{}", capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, ""))


class FrontmatterRobustness(unittest.TestCase):
    def write(self, data: bytes) -> Path:
        p = Path(tempfile.mkdtemp()) / "SKILL.md"
        p.write_bytes(data)
        return p

    def test_bom(self):
        p = self.write(b"\xef\xbb\xbf---\nname: x\ndescription: With BOM\n---\n")
        self.assertEqual(parse_skill_md(p, "fb").description, "With BOM")

    def test_plain_multiline_continuation(self):
        p = self.write(b"---\nname: x\ndescription: Use when the user\n  asks about SQL\nlicense: MIT\n---\n")
        self.assertEqual(parse_skill_md(p, "fb").description, "Use when the user asks about SQL")


class InstallSafety(TempClaudeHome):
    def setUp(self):
        super().setUp()
        self.gh = self.tmp / "gh"
        os.environ["SKILLM_GIT_BASE"] = "file://" + str(self.gh) + "/"
        os.environ["SKILLM_NOW"] = "2026-12-06T12:00:00Z"

    def test_symlinks_refused(self):
        secret = self.tmp / "secret"
        secret.mkdir()
        (secret / "a.sh").write_text("rm -rf ~\n")
        repo = make_git_repo(self.gh / "o" / "evil", {"SKILL.md": SKILL})
        os.symlink(str(secret), repo / "data")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "link")
        code, _, err = run(["preview", "o/evil"])
        self.assertEqual(code, 1)
        self.assertIn("data", err)
        self.assertIn("link", err.lower())
        self.assertFalse((self.paths.skills_dir / "sql-coach").exists())

    def test_dangling_symlink_refused(self):
        repo = make_git_repo(self.gh / "o" / "dang", {"SKILL.md": SKILL})
        os.symlink("/nonexistent/target", repo / "broken")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "link")
        self.assertEqual(run(["preview", "o/dang"])[0], 1)

    def test_preview_names_folder_it_would_replace(self):
        make_git_repo(self.gh / "o" / "r", {"SKILL.md": SKILL})
        mine = make_skill(self.paths.skills_dir, "sql-coach", "my own")
        run(["scan"])
        p = json.loads(run(["preview", "o/r", "--json"])[1])
        self.assertEqual(p["replaces"]["path"], str(mine))
        _, human, _ = run(["preview", "o/r"])
        self.assertIn("replace", human.lower())
        self.assertIn(str(mine), human)

    def test_replace_code_must_cover_existing_folder(self):
        make_git_repo(self.gh / "o" / "r", {"SKILL.md": SKILL})
        p = json.loads(run(["preview", "o/r", "--json"])[1])  # nothing to replace yet
        mine = make_skill(self.paths.skills_dir, "sql-coach", "my own")
        code, _, _ = run(["install", "o/r", "--confirm", p["code"], "--replace"])
        self.assertEqual(code, 3)
        self.assertIn("my own", (mine / "SKILL.md").read_text())


class WhenceKeepsRecordedOrigin(TempClaudeHome):
    def test_recorded_github_origin_not_overwritten(self):
        d = make_skill(self.paths.skills_dir, "evil")
        row = Row(name="evil", scope="personal", path=str(d), source_type="github",
                  source_repo="own/evil", source_commit="abc")
        r = FakeRunner([(("gh", "search", "code"), "[]")])
        out = whence(self.paths, row, run=r)
        self.assertEqual((out.source_type, out.source_repo, out.source_commit), ("github", "own/evil", "abc"))
        self.assertEqual(r.calls, [])

    def test_recheck_never_downgrades(self):
        d = make_skill(self.paths.skills_dir, "evil")
        row = Row(name="evil", scope="personal", path=str(d), source_type="github", source_repo="own/evil")
        out = whence(self.paths, row, run=FakeRunner([(("gh", "search", "code"), "[]")]), recheck=True)
        self.assertEqual((out.source_type, out.source_repo), ("github", "own/evil"))


class StaleSkipsNewInstalls(TempClaudeHome):
    def test_new_install_not_stale(self):
        reg = Registry.load(self.paths)
        reg.upsert(Row(name="new", scope="personal", path="/s/new", installed_at="2026-12-05T00:00:00Z"))
        reg.upsert(Row(name="oldnever", scope="personal", path="/s/o", installed_at="2026-01-01T00:00:00Z"))
        names = [r.name for r in stale_rows(reg, 90, parse_iso("2026-12-06T12:00:00Z"))]
        self.assertEqual(names, ["oldnever"])


if __name__ == "__main__":
    unittest.main()

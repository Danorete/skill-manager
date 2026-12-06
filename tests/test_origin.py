from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from tests.helpers import FakeRunner, TempClaudeHome, git, make_git_repo, make_skill
from skillmgr.cli import main
from skillmgr.origin import git_blob_sha, whence
from skillmgr.registry import Registry
from skillmgr.runner import GhMissing


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


def search_out(*items):
    return json.dumps([{"path": p, "repository": {"nameWithOwner": r}, "sha": s} for r, p, s in items])


class OriginTests(TempClaudeHome):
    def row(self, name):
        run(["scan"])
        return Registry.load(self.paths).get_by_name(name)[0]

    def test_git_blob_sha_matches_git(self):
        d = make_skill(self.tmp / "g", "x")
        repo = make_git_repo(self.tmp / "r", {"SKILL.md": (d / "SKILL.md").read_text()})
        self.assertEqual(git_blob_sha(d / "SKILL.md"), git(repo, "rev-parse", "HEAD:SKILL.md"))

    def test_whence_git_checkout(self):
        repo = make_git_repo(self.paths.skills_dir / "cloned", {
            "SKILL.md": "---\nname: cloned\ndescription: d\n---\n"})
        git(repo, "remote", "add", "origin", "https://github.com/x/y.git")
        r = FakeRunner([])
        row = whence(self.paths, self.row("cloned"), run=r)
        self.assertEqual((row.source_type, row.source_repo, row.source_commit),
                         ("github", "x/y", git(repo, "rev-parse", "HEAD")))
        self.assertEqual(r.calls, [])

    def test_whence_ssh_remote(self):
        repo = make_git_repo(self.paths.skills_dir / "c2", {"SKILL.md": "---\nname: c2\n---\n"})
        git(repo, "remote", "add", "origin", "git@github.com:x/z.git")
        self.assertEqual(whence(self.paths, self.row("c2"), run=FakeRunner([])).source_repo, "x/z")

    def test_whence_hash_match(self):
        d = make_skill(self.paths.skills_dir, "sql")
        sha = git_blob_sha(d / "SKILL.md")
        r = FakeRunner([(("gh", "search", "code"), search_out(
            ("other/repo", "SKILL.md", "deadbeef"), ("real/repo", "skills/sql/SKILL.md", sha)))])
        row = whence(self.paths, self.row("sql"), run=r)
        self.assertEqual((row.source_type, row.source_repo, row.source_path), ("github", "real/repo", "skills/sql"))

    def test_whence_name_only(self):
        make_skill(self.paths.skills_dir, "sql")
        r = FakeRunner([(("gh", "search", "code"), search_out(
            ("a/one", "SKILL.md", "1"), ("b/two", "x/SKILL.md", "2")))])
        row = whence(self.paths, self.row("sql"), run=r)
        self.assertEqual(row.source_type, "guessed")
        self.assertIn("a/one", row.notes)
        self.assertIn("b/two/x", row.notes)

    def test_whence_nothing(self):
        make_skill(self.paths.skills_dir, "sql")
        row = whence(self.paths, self.row("sql"), run=FakeRunner([(("gh", "search", "code"), "[]")]))
        self.assertEqual(row.source_type, "unknown")

    def test_whence_all_without_gh(self):
        repo = make_git_repo(self.paths.skills_dir / "cloned", {"SKILL.md": "---\nname: cloned\n---\n"})
        git(repo, "remote", "add", "origin", "https://github.com/x/y.git")
        make_skill(self.paths.skills_dir, "mystery")
        run(["scan"])
        boom = FakeRunner([(("gh",), GhMissing("gh is not installed"))])
        with mock.patch("skillmgr.origin.runner.run", boom):
            code, out, err = run(["whence", "--all"])
        self.assertEqual(code, 0)
        self.assertIn("brew install gh", err)
        reg = Registry.load(self.paths)
        self.assertEqual(reg.get_by_name("cloned")[0].source_repo, "x/y")
        self.assertEqual(reg.get_by_name("mystery")[0].source_type, "unknown")

    def test_whence_one_without_gh_fails(self):
        make_skill(self.paths.skills_dir, "mystery")
        run(["scan"])
        boom = FakeRunner([(("gh",), GhMissing("gh is not installed"))])
        with mock.patch("skillmgr.origin.runner.run", boom):
            code, _, err = run(["whence", "mystery"])
        self.assertEqual(code, 1)
        self.assertIn("gh auth login", err)

    def test_confirm_origin(self):
        make_skill(self.paths.skills_dir, "sql")
        reg = Registry.load(self.paths)
        run(["scan"])
        reg = Registry.load(self.paths)
        row = reg.get_by_name("sql")[0]
        row.source_type, row.notes = "guessed", "candidates: a/one"
        reg.save()
        code, _, err = run(["confirm-origin", "sql", "a/one/skills/sql"])
        self.assertEqual(code, 0, err)
        row = Registry.load(self.paths).get_by_name("sql")[0]
        self.assertEqual((row.source_type, row.source_repo, row.source_path, row.notes),
                         ("github", "a/one", "skills/sql", ""))


if __name__ == "__main__":
    unittest.main()

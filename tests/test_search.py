from __future__ import annotations

import base64
import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from tests.helpers import FakeRunner, TempClaudeHome
from skillmgr.cli import main
from skillmgr.github import search
from skillmgr.runner import GhMissing


def b64(text):
    return base64.b64encode(text.encode()).decode()


def fm(name, desc):
    return f"---\nname: {name}\ndescription: {desc}\n---\n"


SEARCH_OUT = json.dumps([
    {"path": "skills/sql/SKILL.md", "repository": {"nameWithOwner": "small/repo"}, "sha": "1"},
    {"path": "SKILL.md", "repository": {"nameWithOwner": "big/repo"}, "sha": "2"},
])


def fake():
    return FakeRunner([
        (("gh", "search", "code"), SEARCH_OUT),
        (("gh", "api", "repos/small/repo/contents/skills/sql/SKILL.md"), json.dumps({"content": b64(fm("sql", "Small SQL helper"))})),
        (("gh", "api", "repos/big/repo/contents/SKILL.md"), json.dumps({"content": b64(fm("bigsql", "Big SQL coach"))})),
        (("gh", "api", "repos/small/repo"), json.dumps({"stargazers_count": 3, "pushed_at": "2026-01-01T00:00:00Z"})),
        (("gh", "api", "repos/big/repo"), json.dumps({"stargazers_count": 900, "pushed_at": "2026-11-01T00:00:00Z"})),
    ])


class SearchTests(TempClaudeHome):
    def test_search_results(self):
        r = fake()
        hits = search("sql", run=r)
        self.assertEqual([h.repo for h in hits], ["big/repo", "small/repo"])
        self.assertEqual((hits[0].name, hits[0].description, hits[0].stars), ("bigsql", "Big SQL coach", 900))
        self.assertEqual(hits[1].install_spec, "small/repo/skills/sql")
        self.assertEqual(hits[0].install_spec, "big/repo")
        cmd = r.calls[0]
        self.assertIn("--filename", cmd)
        self.assertIn("SKILL.md", cmd)

    def test_search_cli_json(self):
        out = io.StringIO()
        with mock.patch("skillmgr.github.runner.run", fake()), redirect_stdout(out):
            self.assertEqual(main(["search", "sql", "--json"]), 0)
        self.assertEqual(json.loads(out.getvalue())[0]["install_spec"], "big/repo")

    def test_search_gh_missing(self):
        err = io.StringIO()
        boom = FakeRunner([(("gh",), GhMissing("gh is not installed"))])
        with mock.patch("skillmgr.github.runner.run", boom), redirect_stderr(err), redirect_stdout(io.StringIO()):
            self.assertEqual(main(["search", "sql"]), 1)
        self.assertIn("brew install gh", err.getvalue())
        self.assertIn("gh auth login", err.getvalue())


if __name__ == "__main__":
    unittest.main()

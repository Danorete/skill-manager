from __future__ import annotations

import unittest

from tests.helpers import REPO
from skillmgr.frontmatter import parse_skill_md

SKILL = REPO / "skill" / "skill-manager" / "SKILL.md"


class SkillMdTests(unittest.TestCase):
    def setUp(self):
        self.meta = parse_skill_md(SKILL, "x")
        self.body = SKILL.read_text().lower()

    def test_skill_md_frontmatter(self):
        self.assertEqual(self.meta.name, "skill-manager")
        d = self.meta.description.lower()
        for word in ("list", "find", "install", "remove", "clean", "came from"):
            self.assertIn(word, d)

    def test_skill_md_rules(self):
        for phrase in ("--json", "skillm scan", "skillm preview", "--confirm", "never",
                       "plugin", "exit code 2", "brew install gh", "gh auth login", "trash",
                       "get a yes", "scripts"):
            self.assertIn(phrase, self.body, phrase)

    def test_mentions_every_command(self):
        for cmd in ("scan", "list", "info", "search", "preview", "install", "remove", "stale",
                    "whence", "confirm-origin", "report"):
            self.assertIn(f"skillm {cmd}", self.body, cmd)


if __name__ == "__main__":
    unittest.main()

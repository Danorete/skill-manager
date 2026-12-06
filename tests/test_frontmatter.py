from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from skillmgr.frontmatter import SkillMeta, parse_skill_md


class FrontmatterTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def write(self, text: str, newline: str = "\n") -> Path:
        p = self.dir / "SKILL.md"
        p.write_bytes(text.replace("\n", newline).encode())
        return p

    def test_basic(self):
        p = self.write("---\nname: sql-coach\ndescription: Helps with SQL\n---\nbody")
        self.assertEqual(parse_skill_md(p, "fb"), SkillMeta("sql-coach", "Helps with SQL"))

    def test_quoted(self):
        p = self.write('---\nname: \'q\'\ndescription: "Has: colon"\n---\n')
        self.assertEqual(parse_skill_md(p, "fb"), SkillMeta("q", "Has: colon"))

    def test_folded_multiline(self):
        for marker in (">", "|", ">-"):
            p = self.write(f"---\nname: m\ndescription: {marker}\n  line one\n  line two\nother: x\n---\n")
            self.assertEqual(parse_skill_md(p, "fb").description, "line one line two")

    def test_no_frontmatter(self):
        p = self.write("# Title\ntext")
        self.assertEqual(parse_skill_md(p, "fallback"), SkillMeta("fallback", "(no description)"))

    def test_crlf(self):
        p = self.write("---\nname: sql-coach\ndescription: Helps with SQL\n---\nbody", "\r\n")
        self.assertEqual(parse_skill_md(p, "fb"), SkillMeta("sql-coach", "Helps with SQL"))

    def test_missing_file(self):
        self.assertEqual(parse_skill_md(self.dir / "nope.md", "fb"),
                         SkillMeta("fb", "(no description)"))

    def test_missing_name_uses_fallback(self):
        p = self.write("---\ndescription: d\n---\n")
        self.assertEqual(parse_skill_md(p, "fb"), SkillMeta("fb", "d"))


if __name__ == "__main__":
    unittest.main()

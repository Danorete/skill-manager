from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO, make_git_repo


class EndToEndTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="skillm-e2e-"))
        self.home, self.claude, self.gh = self.tmp / "home", self.tmp / "claude", self.tmp / "gh"
        self.home.mkdir()
        self.claude.mkdir()
        self.env = dict(os.environ, HOME=str(self.home), CLAUDE_HOME=str(self.claude),
                        SKILLM_GIT_BASE=f"file://{self.gh}/")
        self.env.pop("SKILLM_NOW", None)
        make_git_repo(self.gh / "someone" / "skills", {
            "skills/sql-coach/SKILL.md": "---\nname: sql-coach\ndescription: Coaches SQL\n---\n",
            "skills/sql-coach/scripts/check.sh": "echo ok\n",
            "skills/other/SKILL.md": "---\nname: other\ndescription: Other\n---\n"})
        self.skillm = str(self.home / ".local" / "bin" / "skillm")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def sh(self, *cmd, stdin=None, ok=(0,)):
        r = subprocess.run(list(cmd), env=self.env, capture_output=True, text=True, input=stdin)
        self.assertIn(r.returncode, ok, f"{cmd}: {r.stderr}{r.stdout}")
        return r

    def test_full_lifecycle(self):
        self.sh("bash", str(REPO / "install.sh"))
        self.sh(self.skillm, "scan")
        r = self.sh(self.skillm, "preview", "someone/skills", ok=(2,))
        self.assertIn("someone/skills/skills/sql-coach", r.stderr)
        p = json.loads(self.sh(self.skillm, "preview", "someone/skills/skills/sql-coach", "--json").stdout)
        self.assertEqual(p["scripts"][0][0], "scripts/check.sh")
        self.sh(self.skillm, "install", "someone/skills/skills/sql-coach", "--confirm", p["code"])
        self.assertTrue((self.claude / "skills" / "sql-coach" / "SKILL.md").exists())

        hook = json.loads((self.claude / "settings.json").read_text())["hooks"]["PostToolUse"][-1]["hooks"][0]["command"]
        event = json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Skill",
                            "tool_input": {"skill": "sql-coach"}, "cwd": "/w"})
        r = subprocess.run(hook, shell=True, env=self.env, input=event, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.sh(self.skillm, "scan")

        rows = {d["name"]: d for d in json.loads(self.sh(self.skillm, "list", "--json").stdout)}
        self.assertEqual(rows["sql-coach"]["source_repo"], "someone/skills")
        self.assertTrue(rows["sql-coach"]["last_used_at"])
        self.assertIn("skill-manager", rows)

        plan = json.loads(self.sh(self.skillm, "remove", "sql-coach", "--json", ok=(3,)).stdout)
        self.sh(self.skillm, "remove", "sql-coach", "--confirm", plan["code"])
        self.assertFalse((self.claude / "skills" / "sql-coach").exists())
        trashed = list((self.claude / "skill-manager" / "trash").glob("*/sql-coach"))
        self.assertEqual(len(trashed), 1)

        self.sh("bash", str(REPO / "uninstall.sh"))
        self.assertNotIn("log-usage", (self.claude / "settings.json").read_text())
        self.assertFalse((self.claude / "skills" / "skill-manager").is_symlink())


if __name__ == "__main__":
    unittest.main()

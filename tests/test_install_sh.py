from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO


class InstallScriptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="skillm-sh-"))
        self.home = self.tmp / "home"
        self.claude = self.tmp / "claude"
        self.home.mkdir()
        self.claude.mkdir()
        self.env = dict(os.environ, HOME=str(self.home), CLAUDE_HOME=str(self.claude))
        self.env.pop("SKILLM_NOW", None)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def sh(self, script, *args):
        return subprocess.run(["bash", str(REPO / script), *args], env=self.env,
                              capture_output=True, text=True)

    def test_install_then_uninstall(self):
        r = self.sh("install.sh")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        link = self.claude / "skills" / "skill-manager"
        self.assertTrue(link.is_symlink())
        self.assertEqual(link.resolve(), (REPO / "skill" / "skill-manager").resolve())
        bin_link = self.home / ".local" / "bin" / "skillm"
        self.assertTrue(bin_link.is_symlink())
        h = subprocess.run([str(bin_link), "--help"], env=self.env, capture_output=True, text=True)
        self.assertEqual(h.returncode, 0, h.stderr)
        settings = json.loads((self.claude / "settings.json").read_text())
        self.assertIn("log-usage", json.dumps(settings["hooks"]))
        self.assertTrue((self.claude / "skill-manager" / "registry.csv").exists())
        self.assertIn("PATH", r.stdout)  # ~/.local/bin is not on this test PATH: warn

        self.assertEqual(self.sh("install.sh").returncode, 0)  # idempotent

        r = self.sh("uninstall.sh")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertFalse(link.exists() or link.is_symlink())
        self.assertFalse(bin_link.exists() or bin_link.is_symlink())
        self.assertNotIn("log-usage", (self.claude / "settings.json").read_text())
        self.assertTrue((self.claude / "skill-manager" / "registry.csv").exists())

    def test_refuses_foreign_skill_folder(self):
        (self.claude / "skills" / "skill-manager").mkdir(parents=True)
        r = self.sh("install.sh")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("skill-manager", r.stderr)


if __name__ == "__main__":
    unittest.main()

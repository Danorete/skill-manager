from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest import mock

from skillmgr.paths import Paths, iso, now


class PathsTests(unittest.TestCase):
    def test_env_override(self):
        with mock.patch.dict(os.environ, {"CLAUDE_HOME": "/tmp/x", "SKILLM_NOW": "2026-01-02T03:04:05Z"}):
            p = Paths.from_env()
            self.assertEqual(p.registry_file, Path("/tmp/x/skill-manager/registry.csv"))
            self.assertEqual(p.skills_dir, Path("/tmp/x/skills"))
            self.assertEqual(p.settings_file, Path("/tmp/x/settings.json"))
            self.assertEqual(iso(now()), "2026-01-02T03:04:05Z")

    def test_default_home(self):
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_HOME"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(Paths.from_env().claude_home, Path.home() / ".claude")


if __name__ == "__main__":
    unittest.main()

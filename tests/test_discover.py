from __future__ import annotations

import json
import os
import time
import unittest

from tests.helpers import TempClaudeHome, make_skill
from skillmgr.discover import discover, project_dirs


class DiscoverTests(TempClaudeHome):
    def plugin_skill(self, version, name="b", plugin_json=True):
        base = self.paths.plugins_dir / "cache" / "mkt" / "myplug" / version
        if plugin_json:
            (base / ".claude-plugin").mkdir(parents=True, exist_ok=True)
            (base / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "myplug"}))
        return make_skill(base / "skills", name)

    def test_discover_personal(self):
        make_skill(self.paths.skills_dir, "a")
        found, roots = discover(self.paths, [])
        self.assertEqual([(f.name, f.scope) for f in found], [("a", "personal")])
        self.assertIn(self.paths.skills_dir, roots)

    def test_discover_plugin(self):
        self.plugin_skill("1.0.0")
        found, _ = discover(self.paths, [])
        self.assertEqual([(f.name, f.scope, f.plugin) for f in found], [("b", "plugin", "myplug")])

    def test_plugin_newest_version_wins(self):
        old = self.plugin_skill("1.0.0")
        new = self.plugin_skill("1.1.0")
        t = time.time()
        os.utime(old / "SKILL.md", (t - 1000, t - 1000))
        os.utime(new / "SKILL.md", (t, t))
        found, _ = discover(self.paths, [])
        self.assertEqual([f.path for f in found], [new])

    def test_plugin_without_manifest(self):
        base = self.paths.plugins_dir / "synced" / "abc" / "otherplug"
        make_skill(base / "skills", "c")
        found, _ = discover(self.paths, [])
        self.assertEqual(found[0].plugin, "otherplug")

    def test_discover_project(self):
        proj = self.tmp / "proj"
        make_skill(proj / ".claude" / "skills", "c")
        pd = self.paths.projects_dir / "-tmp-proj"
        pd.mkdir(parents=True)
        (pd / "s.jsonl").write_text('{"type":"summary"}\n' + json.dumps({"cwd": str(proj)}) + "\n")
        gone = self.paths.projects_dir / "-gone"
        gone.mkdir()
        (gone / "s.jsonl").write_text(json.dumps({"cwd": str(self.tmp / "gone")}) + "\n")
        self.assertEqual(project_dirs(self.paths), [proj])
        found, roots = discover(self.paths, [])
        self.assertEqual([(f.name, f.scope) for f in found], [("c", "project")])
        self.assertIn(proj / ".claude" / "skills", roots)
        self.assertNotIn(self.tmp / "gone" / ".claude" / "skills", roots)

    def test_extra_project(self):
        proj = self.tmp / "p2"
        make_skill(proj / ".claude" / "skills", "d")
        found, _ = discover(self.paths, [proj])
        self.assertEqual([f.name for f in found], ["d"])


if __name__ == "__main__":
    unittest.main()

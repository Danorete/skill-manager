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


class PluginManifestTests(TempClaudeHome):
    def plugin(self, rel, manifest):
        root = self.paths.plugins_dir / rel
        (root / ".claude-plugin").mkdir(parents=True, exist_ok=True)
        (root / ".claude-plugin" / "plugin.json").write_text(json.dumps(manifest))
        return root

    def found(self):
        return sorted((f.plugin, f.name, str(f.path.relative_to(self.paths.plugins_dir)))
                      for f in discover(self.paths, [])[0])

    def test_declared_skills_path_uses_manifest_name(self):
        root = self.plugin("synced/u/ui-ux-pro-max", {"name": "ui-ux-pro-max", "skills": "./.claude/skills/"})
        make_skill(root / ".claude" / "skills", "brand")
        make_skill(root / "cli" / "assets" / "skills", "brand")  # packaging copy, not loaded
        self.assertEqual(self.found(), [("ui-ux-pro-max", "brand", "synced/u/ui-ux-pro-max/.claude/skills/brand")])

    def test_declared_path_that_is_itself_a_skill(self):
        root = self.plugin("synced/u/coursera", {"name": "learn-with-coursera", "skills": ["./learn-with-coursera"]})
        make_skill(root, "learn-with-coursera")
        self.assertEqual([f[:2] for f in self.found()], [("learn-with-coursera", "learn-with-coursera")])

    def test_default_skills_dir_plus_declared(self):
        root = self.plugin("synced/u/abc123", {"name": "cellcog", "skills": "./extra/"})
        make_skill(root / "skills", "one")
        make_skill(root / "extra", "two")
        self.assertEqual([f[:2] for f in self.found()], [("cellcog", "one"), ("cellcog", "two")])

    def test_unlisted_nested_skills_ignored(self):
        root = self.plugin("synced/u/p", {"name": "p"})
        make_skill(root / "skills", "real")
        make_skill(root / "docs" / "examples" / "skills", "example")
        make_skill(root / ".claude" / "skills", "devonly")
        self.assertEqual([f[:2] for f in self.found()], [("p", "real")])

    def test_manifestless_dot_dir_uses_parent_name(self):
        make_skill(self.paths.plugins_dir / "synced" / "u" / "myplug" / ".claude" / "skills", "x")
        self.assertEqual([f[:2] for f in self.found()], [("myplug", "x")])

    def test_staging_copy_ignored(self):
        real = self.plugin("synced/u/ui-ux-pro-max", {"name": "ui-ux-pro-max", "skills": "./.claude/skills/"})
        make_skill(real / ".claude" / "skills", "ui-ux-pro-max")
        staged = self.plugin("synced/u/.staging/1213/ui-ux-pro-max/unzip-4c99",
                             {"name": "ui-ux-pro-max", "skills": "./.claude/skills/"})
        newer = make_skill(staged / ".claude" / "skills", "ui-ux-pro-max")
        t = time.time()
        os.utime(newer / "SKILL.md", (t + 1000, t + 1000))
        self.assertEqual(self.found(), [("ui-ux-pro-max", "ui-ux-pro-max",
                                         "synced/u/ui-ux-pro-max/.claude/skills/ui-ux-pro-max")])

    def test_manifestless_skill_in_hidden_dir_ignored(self):
        make_skill(self.paths.plugins_dir / "synced" / "u" / ".staging" / "9" / "plug" / "skills", "x")
        make_skill(self.paths.plugins_dir / "synced" / "u" / ".tmp" / "plug" / ".claude" / "skills", "y")
        self.assertEqual(self.found(), [])

    def test_declared_path_cannot_escape_plugin(self):
        outside = make_skill(self.tmp / "elsewhere", "escapee")
        self.plugin("synced/u/bad", {"name": "bad", "skills": "../../../../elsewhere"})
        self.assertEqual(self.found(), [])

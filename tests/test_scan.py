from __future__ import annotations

import json
import os
import shutil
import unittest

from tests.helpers import TempClaudeHome, make_skill
from skillmgr.registry import Registry, Row
from skillmgr.scan import scan


class ScanTests(TempClaudeHome):
    def setUp(self):
        super().setUp()
        os.environ["SKILLM_NOW"] = "2026-12-06T12:00:00Z"

    def test_scan_first_run(self):
        a = make_skill(self.paths.skills_dir, "a", "Alpha skill")
        os.utime(a, (1767225600, 1767225600))  # 2026-01-01T00:00:00Z
        base = self.paths.plugins_dir / "cache" / "m" / "myplug" / "1"
        (base / ".claude-plugin").mkdir(parents=True)
        (base / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "myplug"}))
        make_skill(base / "skills", "b")
        res = scan(self.paths)
        self.assertEqual(res.total, 2)
        self.assertEqual(len(res.added), 2)
        reg = Registry.load(self.paths)
        ra = reg.get_by_name("a")[0]
        self.assertEqual((ra.scope, ra.source_type, ra.description), ("personal", "unknown", "Alpha skill"))
        self.assertEqual(ra.installed_at, "2026-01-01T00:00:00Z")
        self.assertEqual(ra.last_seen_at, "2026-12-06T12:00:00Z")
        self.assertEqual(reg.get_by_name("b")[0].source_type, "plugin:myplug")

    def test_scan_marks_removed_only_in_scanned_roots(self):
        a = make_skill(self.paths.skills_dir, "a")
        make_skill(self.paths.skills_dir, "keep")
        reg = Registry.load(self.paths)
        ghost = str(self.tmp / "gone-project" / ".claude" / "skills" / "p")
        reg.upsert(Row(name="p", scope="project", path=ghost, source_type="unknown"))
        reg.save()
        scan(self.paths)
        shutil.rmtree(a)
        res = scan(self.paths)
        reg = Registry.load(self.paths)
        self.assertEqual([r.name for r in res.removed], ["a"])
        self.assertEqual(reg.rows[str(a)].status, "removed")
        self.assertEqual(reg.rows[str(a)].removed_at, "2026-12-06T12:00:00Z")
        self.assertEqual(reg.rows[ghost].status, "active")

    def test_scan_preserves_origin(self):
        a = make_skill(self.paths.skills_dir, "a", "old")
        reg = Registry.load(self.paths)
        reg.upsert(Row(name="a", scope="personal", path=str(a), description="old",
                       source_type="github", source_repo="o/r", source_commit="abc",
                       installed_at="2025-01-01T00:00:00Z"))
        reg.save()
        make_skill(self.paths.skills_dir, "a", "new desc")
        res = scan(self.paths)
        self.assertEqual(res.added, [])
        r = Registry.load(self.paths).rows[str(a)]
        self.assertEqual((r.source_type, r.source_repo, r.source_commit, r.installed_at),
                         ("github", "o/r", "abc", "2025-01-01T00:00:00Z"))
        self.assertEqual(r.description, "new desc")

    def test_reappearing_skill_reactivated(self):
        a = make_skill(self.paths.skills_dir, "a")
        scan(self.paths)
        shutil.rmtree(a)
        scan(self.paths)
        make_skill(self.paths.skills_dir, "a")
        scan(self.paths)
        self.assertEqual(Registry.load(self.paths).rows[str(a)].status, "active")


if __name__ == "__main__":
    unittest.main()

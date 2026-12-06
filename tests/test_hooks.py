from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout

from tests.helpers import TempClaudeHome
from skillmgr.cli import main
from skillmgr.hooks import install_hooks, uninstall_hooks

CMD = "/usr/bin/python3 /opt/skill-manager/skillm.py log-usage"


def ours(entries):
    return [e for e in entries if any("log-usage" in h.get("command", "") for h in e.get("hooks", []))]


class HooksTests(TempClaudeHome):
    def settings(self):
        return json.loads(self.paths.settings_file.read_text())

    def test_creates_settings_when_absent(self):
        install_hooks(self.paths, CMD)
        s = self.settings()
        self.assertEqual(s["hooks"]["PostToolUse"],
                         [{"matcher": "Skill", "hooks": [{"type": "command", "command": CMD}]}])
        self.assertEqual(s["hooks"]["UserPromptSubmit"], [{"hooks": [{"type": "command", "command": CMD}]}])

    def test_creates_settings_when_empty_file(self):
        self.paths.settings_file.write_text("")
        install_hooks(self.paths, CMD)
        self.assertEqual(len(ours(self.settings()["hooks"]["PostToolUse"])), 1)

    def test_preserves_existing(self):
        original = {"model": "x", "hooks": {"PostToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo hi"}]}]}}
        self.paths.settings_file.write_text(json.dumps(original, indent=2))
        before = self.paths.settings_file.read_text()
        backup = install_hooks(self.paths, CMD)
        s = self.settings()
        self.assertEqual(s["model"], "x")
        self.assertEqual(len(s["hooks"]["PostToolUse"]), 2)
        self.assertEqual(s["hooks"]["PostToolUse"][0]["matcher"], "Bash")
        self.assertRegex(backup.name, r"^settings\.json\.skillm-bak-\d{8}-\d{6}$")
        self.assertEqual(backup.read_text(), before)

    def test_idempotent(self):
        install_hooks(self.paths, CMD)
        self.assertIsNone(install_hooks(self.paths, CMD))
        s = self.settings()
        self.assertEqual(len(ours(s["hooks"]["PostToolUse"])), 1)
        self.assertEqual(len(ours(s["hooks"]["UserPromptSubmit"])), 1)

    def test_path_change_replaces_old_entry(self):
        install_hooks(self.paths, CMD)
        install_hooks(self.paths, "/usr/bin/python3 /new/skillm.py log-usage")
        entries = ours(self.settings()["hooks"]["PostToolUse"])
        self.assertEqual(len(entries), 1)
        self.assertIn("/new/", entries[0]["hooks"][0]["command"])

    def test_invalid_json_aborts(self):
        self.paths.settings_file.write_text("{bad")
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = main(["hooks", "install"])
        self.assertEqual(code, 1)
        self.assertEqual(self.paths.settings_file.read_text(), "{bad")
        self.assertEqual([p.name for p in self.paths.claude_home.iterdir() if "bak" in p.name], [])
        self.assertIn("settings.json", err.getvalue())

    def test_uninstall_removes_only_ours(self):
        self.paths.settings_file.write_text(json.dumps({"hooks": {"PostToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo hi"}]}]}}))
        install_hooks(self.paths, CMD)
        self.assertTrue(uninstall_hooks(self.paths))
        s = self.settings()
        self.assertEqual(s["hooks"], {"PostToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo hi"}]}]})
        self.assertFalse(uninstall_hooks(self.paths))

    def test_uninstall_drops_empty_hooks_key(self):
        install_hooks(self.paths, CMD)
        uninstall_hooks(self.paths)
        self.assertNotIn("hooks", self.settings())


if __name__ == "__main__":
    unittest.main()

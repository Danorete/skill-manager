from __future__ import annotations

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

from tests.helpers import TempClaudeHome, make_skill
from skillmgr.cli import main
from skillmgr.registry import Registry, Row
from skillmgr.scan import scan
from skillmgr.usage import backfill_transcripts, log_usage, read_usage_log, stale_rows
from skillmgr.paths import parse_iso


def tool_event(skill):
    return json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Skill",
                       "tool_input": {"skill": skill}, "cwd": "/w"})


def transcript_line(skill, ts):
    return json.dumps({"type": "assistant", "timestamp": ts, "message": {"content": [
        {"type": "tool_use", "id": "t", "name": "Skill", "input": {"skill": skill}}]}}) + "\n"


def run_main(argv, stdin_text=""):
    out = io.StringIO()
    with redirect_stdout(out), mock.patch.object(sys, "stdin", io.StringIO(stdin_text)):
        code = main(argv)
    return code, out.getvalue()


class UsageTests(TempClaudeHome):
    def setUp(self):
        super().setUp()
        os.environ["SKILLM_NOW"] = "2026-12-06T12:00:00Z"

    def log_lines(self):
        return [json.loads(l) for l in self.paths.usage_log.read_text().splitlines()]

    def test_log_tool_use(self):
        log_usage(self.paths, tool_event("sql-coach"))
        lines = self.log_lines()
        self.assertEqual(len(lines), 1)
        self.assertEqual((lines[0]["skill"], lines[0]["via"], lines[0]["cwd"]), ("sql-coach", "tool", "/w"))
        self.assertEqual(lines[0]["ts"], "2026-12-06T12:00:00Z")

    def test_log_ignores_other_tools(self):
        log_usage(self.paths, json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Bash",
                                          "tool_input": {"command": "ls"}}))
        self.assertFalse(self.paths.usage_log.exists())

    def test_log_slash_known_only(self):
        reg = Registry.load(self.paths)
        reg.upsert(Row(name="sql-coach", scope="personal", path="/s/sql-coach"))
        reg.save()
        for prompt in ("/sql-coach hi", "/compact", "hello /sql-coach"):
            log_usage(self.paths, json.dumps({"hook_event_name": "UserPromptSubmit", "prompt": prompt, "cwd": "/w"}))
        lines = self.log_lines()
        self.assertEqual([(l["skill"], l["via"]) for l in lines], [("sql-coach", "slash")])

    def test_log_garbage_is_silent(self):
        code, out = run_main(["log-usage"], "not json")
        self.assertEqual((code, out), (0, ""))
        self.paths.ensure_home()
        os.chmod(self.paths.home, 0o500)
        try:
            code, out = run_main(["log-usage"], tool_event("x"))
        finally:
            os.chmod(self.paths.home, 0o755)
        self.assertEqual((code, out), (0, ""))
        if self.paths.usage_log.exists():
            self.paths.usage_log.unlink()
        os.makedirs(self.paths.usage_log)  # a directory where the log file should be: open() fails even as root
        code, out = run_main(["log-usage"], tool_event("x"))
        self.assertEqual((code, out), (0, ""))

    def test_read_usage_log_latest(self):
        self.paths.ensure_home()
        self.paths.usage_log.write_text(
            json.dumps({"ts": "2026-01-01T00:00:00Z", "skill": "a"}) + "\n"
            + "garbage\n"
            + json.dumps({"ts": "2026-03-01T00:00:00Z", "skill": "a"}) + "\n")
        self.assertEqual(read_usage_log(self.paths), {"a": "2026-03-01T00:00:00Z"})

    def test_backfill_incremental(self):
        pd = self.paths.projects_dir / "-w"
        pd.mkdir(parents=True)
        t = pd / "s.jsonl"
        t.write_text(transcript_line("a", "2026-11-01T10:00:00.123Z"))
        self.assertEqual(backfill_transcripts(self.paths), {"a": "2026-11-01T10:00:00Z"})
        with open(t, "a") as fh:
            fh.write(transcript_line("a", "2026-11-05T10:00:00.000Z"))
            fh.write(json.dumps({"type": "user", "timestamp": "2026-11-06T00:00:00Z",
                                 "message": {"content": "<command-name>/b</command-name>"}}) + "\n")
        with mock.patch("skillmgr.usage._parse_line", wraps=__import__("skillmgr.usage", fromlist=["x"])._parse_line) as spy:
            result = backfill_transcripts(self.paths)
        self.assertEqual(spy.call_count, 2)
        self.assertEqual(result, {"a": "2026-11-05T10:00:00Z", "b": "2026-11-06T00:00:00Z"})

    def test_scan_sets_last_used(self):
        make_skill(self.paths.skills_dir, "a")
        log_usage(self.paths, tool_event("a"))
        self.assertEqual(run_main(["scan"])[0], 0)
        self.assertEqual(Registry.load(self.paths).get_by_name("a")[0].last_used_at, "2026-12-06T12:00:00Z")

    def test_plugin_prefixed_usage_matches(self):
        plug = self.paths.plugins_dir / "synced" / "u" / "superpowers" / "skills"
        make_skill(plug, "brainstorming")
        log_usage(self.paths, tool_event("superpowers:brainstorming"))
        run_main(["scan"])
        self.assertTrue(Registry.load(self.paths).get_by_name("brainstorming")[0].last_used_at)

    def test_stale(self):
        reg = Registry.load(self.paths)
        reg.upsert(Row(name="old", scope="personal", path="/s/old", last_used_at="2026-08-28T00:00:00Z"))
        reg.upsert(Row(name="never", scope="personal", path="/s/never"))
        reg.upsert(Row(name="recent", scope="personal", path="/s/recent", last_used_at="2026-11-26T00:00:00Z"))
        reg.upsert(Row(name="plug", scope="plugin", path="/p/plug", source_type="plugin:x"))
        reg.upsert(Row(name="gone", scope="personal", path="/s/gone", status="removed"))
        reg.save()
        now = parse_iso("2026-12-06T12:00:00Z")
        self.assertEqual(sorted(r.name for r in stale_rows(Registry.load(self.paths), 90, now)), ["never", "old"])
        _, out = run_main(["stale", "--json"])
        names_stale = sorted(d["name"] for d in json.loads(out))
        _, out = run_main(["list", "--stale", "90", "--json"])
        self.assertEqual(sorted(d["name"] for d in json.loads(out)), names_stale)
        _, human = run_main(["stale"])
        self.assertIn("no recorded use", human)
        self.assertNotIn("never used", human)


if __name__ == "__main__":
    unittest.main()

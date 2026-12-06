from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from .paths import Paths, iso, now, parse_iso
from .registry import Registry

SLASH_RE = re.compile(r"^/([A-Za-z0-9_.:-]+)")
COMMAND_TAG_RE = re.compile(r"<command-name>/?([^<\s]+)</command-name>")


def _norm_ts(ts: str) -> str:
    try:
        return iso(parse_iso(ts))
    except (ValueError, TypeError):
        return ""


def log_usage(paths: Paths, stdin_text: str) -> None:
    """Append one usage line for a Claude Code hook event. Never raises."""
    try:
        event = json.loads(stdin_text)
        if not isinstance(event, dict):
            return
        skill: Optional[str] = None
        via = ""
        if event.get("tool_name") == "Skill":
            skill = (event.get("tool_input") or {}).get("skill")
            via = "tool"
        elif isinstance(event.get("prompt"), str):
            m = SLASH_RE.match(event["prompt"].strip())
            if m:
                name = m.group(1)
                known = {r.name for r in Registry.load(paths).active()}
                if name in known or name.split(":")[-1] in known:
                    skill, via = name, "slash"
        if not skill:
            return
        paths.ensure_home()
        line = json.dumps({"ts": iso(now()), "skill": str(skill), "cwd": str(event.get("cwd") or ""), "via": via})
        with open(paths.usage_log, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:
        pass


def _merge(into: dict, skill: str, ts: str) -> None:
    if skill and ts and ts > into.get(skill, ""):
        into[skill] = ts


def read_usage_log(paths: Paths) -> dict:
    result: dict = {}
    try:
        with open(paths.usage_log, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    d = json.loads(line)
                    _merge(result, str(d.get("skill") or ""), _norm_ts(d.get("ts") or ""))
                except (ValueError, AttributeError):
                    continue
    except OSError:
        pass
    return result


def _parse_line(line: str) -> list:
    """Return (skill, ts) pairs found in one transcript line."""
    if '"Skill"' not in line and "<command-name>" not in line:
        return []
    try:
        d = json.loads(line)
    except ValueError:
        return []
    if not isinstance(d, dict):
        return []
    ts = _norm_ts(d.get("timestamp") or "")
    found = []
    content = (d.get("message") or {}).get("content")
    if isinstance(content, list):
        for item in content:
            if isinstance(item, dict) and item.get("type") == "tool_use" and item.get("name") == "Skill":
                skill = (item.get("input") or {}).get("skill")
                if skill:
                    found.append((str(skill), ts))
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                found += [(m, ts) for m in COMMAND_TAG_RE.findall(item["text"])]
    elif isinstance(content, str):
        found += [(m, ts) for m in COMMAND_TAG_RE.findall(content)]
    return found


def _load_state(paths: Paths) -> dict:
    try:
        return json.loads(paths.state_file.read_text())
    except (OSError, ValueError):
        return {}


def backfill_transcripts(paths: Paths) -> dict:
    state = _load_state(paths)
    offsets: dict = state.get("transcripts", {})
    known: dict = state.get("transcript_usage", {})
    root = paths.projects_dir
    if root.is_dir():
        for f in sorted(root.rglob("*.jsonl")):
            key = str(f)
            try:
                size = f.stat().st_size
                start = offsets.get(key, 0)
                if start > size:
                    start = 0  # file was replaced
                with open(f, "rb") as fh:
                    fh.seek(start)
                    data = fh.read()
                end = data.rfind(b"\n") + 1  # only complete lines
                for raw in data[:end].splitlines():
                    for skill, ts in _parse_line(raw.decode("utf-8", errors="replace")):
                        _merge(known, skill, ts)
                offsets[key] = start + end
            except OSError:
                continue
    state["transcripts"] = offsets
    state["transcript_usage"] = known
    try:
        paths.ensure_home()
        paths.state_file.write_text(json.dumps(state))
    except OSError:
        pass
    return dict(known)


def latest_usage(paths: Paths) -> dict:
    result = backfill_transcripts(paths)
    for skill, ts in read_usage_log(paths).items():
        _merge(result, skill, ts)
    return result


def stale_rows(registry: Registry, days: int, at: datetime) -> list:
    cutoff = iso(at - timedelta(days=days))
    def is_stale(r) -> bool:
        if r.last_used_at:
            return r.last_used_at < cutoff
        return not r.installed_at or r.installed_at < cutoff  # give new installs time to be used

    return sorted((r for r in registry.active() if r.scope != "plugin" and is_stale(r)),
                  key=lambda r: (r.last_used_at, r.name))

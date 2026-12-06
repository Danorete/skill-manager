from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Optional

from .paths import Paths, now

EVENTS = {
    "PostToolUse": {"matcher": "Skill"},
    "UserPromptSubmit": {},
}


class SettingsError(Exception):
    pass


def _is_ours(entry) -> bool:
    if not isinstance(entry, dict):
        return False
    for h in entry.get("hooks") or []:
        cmd = h.get("command", "") if isinstance(h, dict) else ""
        if "log-usage" in cmd and "skillm" in cmd:
            return True
    return False


def _load(paths: Paths) -> dict:
    f = paths.settings_file
    if not f.exists():
        return {}
    text = f.read_text(encoding="utf-8")
    if not text.strip():
        return {}
    try:
        data = json.loads(text)
    except ValueError as e:
        raise SettingsError(f"{f} is not valid JSON ({e}); not changing it.") from e
    if not isinstance(data, dict):
        raise SettingsError(f"{f} does not contain a JSON object; not changing it.")
    return data


def _write(paths: Paths, data: dict) -> Optional[Path]:
    f = paths.settings_file
    backup = None
    if f.exists():
        backup = f.with_name(f"settings.json.skillm-bak-{now().strftime('%Y%m%d-%H%M%S')}")
        shutil.copy2(f, backup)
    f.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(f.parent), prefix=".settings-", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, f)
    return backup


def install_hooks(paths: Paths, command: str) -> Optional[Path]:
    """Add the usage-logging hooks. Returns the backup path, or None if nothing changed."""
    data = _load(paths)
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        hooks = {}
    changed = False
    for event, extra in EVENTS.items():
        wanted = dict(extra, hooks=[{"type": "command", "command": command}])
        entries = [e for e in (hooks.get(event) or []) if not _is_ours(e)]
        mine = [e for e in (hooks.get(event) or []) if _is_ours(e)]
        if mine != [wanted]:
            changed = True
        hooks[event] = entries + [wanted]
    if not changed:
        return None
    data["hooks"] = hooks
    backup = _write(paths, data)
    return backup or paths.settings_file


def uninstall_hooks(paths: Paths) -> bool:
    data = _load(paths)
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        return False
    changed = False
    for event in list(hooks):
        entries = hooks[event] if isinstance(hooks[event], list) else []
        kept = [e for e in entries if not _is_ours(e)]
        if len(kept) != len(entries):
            changed = True
            if kept:
                hooks[event] = kept
            else:
                del hooks[event]
    if not changed:
        return False
    if not hooks:
        del data["hooks"]
    _write(paths, data)
    return True

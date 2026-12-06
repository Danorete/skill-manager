from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass(frozen=True)
class Paths:
    claude_home: Path

    @classmethod
    def from_env(cls) -> "Paths":
        raw = os.environ.get("CLAUDE_HOME")
        return cls(Path(raw).expanduser() if raw else Path.home() / ".claude")

    @property
    def skills_dir(self) -> Path:
        return self.claude_home / "skills"

    @property
    def plugins_dir(self) -> Path:
        return self.claude_home / "plugins"

    @property
    def projects_dir(self) -> Path:
        return self.claude_home / "projects"

    @property
    def settings_file(self) -> Path:
        return self.claude_home / "settings.json"

    @property
    def home(self) -> Path:
        return self.claude_home / "skill-manager"

    @property
    def registry_file(self) -> Path:
        return self.home / "registry.csv"

    @property
    def usage_log(self) -> Path:
        return self.home / "usage.log"

    @property
    def trash_dir(self) -> Path:
        return self.home / "trash"

    @property
    def state_file(self) -> Path:
        return self.home / "state.json"

    def ensure_home(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)


def now() -> datetime:
    fixed = os.environ.get("SKILLM_NOW")
    if fixed:
        return parse_iso(fixed)
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(text: str) -> datetime:
    text = text.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt

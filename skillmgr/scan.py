from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .discover import discover
from .paths import Paths, iso, now
from .registry import Registry, Row


@dataclass
class ScanResult:
    added: list = field(default_factory=list)
    removed: list = field(default_factory=list)
    total: int = 0


def _under(path: Path, roots: set) -> bool:
    return any(path == r or r in path.parents for r in roots)


def _mtime_iso(p: Path) -> str:
    try:
        return iso(datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc))
    except OSError:
        return ""


def _usage_for(name: str, usage: dict) -> str:
    best = ""
    for key, ts in usage.items():
        if key == name or key.split(":")[-1] == name:
            best = max(best, ts)
    return best


def scan(paths: Paths, extra_projects: Optional[list] = None, usage: Optional[dict] = None) -> ScanResult:
    found, roots = discover(paths, extra_projects or [])
    reg = Registry.load(paths)
    stamp = iso(now())
    res = ScanResult(total=len(found))
    seen = set()
    for f in found:
        key = str(f.path)
        seen.add(key)
        row = reg.rows.get(key)
        if row is None:
            row = Row(name=f.name, scope=f.scope, path=key,
                      source_type=f"plugin:{f.plugin}" if f.plugin else "unknown",
                      installed_at=_mtime_iso(f.path))
            res.added.append(row)
        row.name, row.scope, row.description = f.name, f.scope, f.description
        if f.plugin:
            row.source_type = f"plugin:{f.plugin}"
        row.last_seen_at = stamp
        if row.status != "active":
            row.status, row.removed_at, row.trash_path = "active", "", ""
        used = _usage_for(f.name, usage or {})
        if used and used > row.last_used_at:
            row.last_used_at = used
        reg.upsert(row)
    for key, row in reg.rows.items():
        if row.status == "active" and key not in seen and _under(Path(key), roots):
            row.status, row.removed_at = "removed", stamp
            res.removed.append(row)
    reg.save()
    return res

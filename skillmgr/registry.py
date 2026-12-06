from __future__ import annotations

import csv
import os
import shutil
import tempfile
from dataclasses import asdict, dataclass, fields

from .paths import Paths

COLUMNS = [
    "name", "scope", "path", "description", "source_type", "source_repo",
    "source_path", "source_commit", "installed_at", "last_used_at", "notes",
    "last_seen_at", "status", "removed_at", "trash_path",
]


@dataclass
class Row:
    name: str = ""
    scope: str = ""
    path: str = ""
    description: str = ""
    source_type: str = ""
    source_repo: str = ""
    source_path: str = ""
    source_commit: str = ""
    installed_at: str = ""
    last_used_at: str = ""
    notes: str = ""
    last_seen_at: str = ""
    status: str = "active"
    removed_at: str = ""
    trash_path: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


assert [f.name for f in fields(Row)] == COLUMNS


class Registry:
    def __init__(self, paths: Paths, rows: dict | None = None):
        self.paths = paths
        self.rows: dict = rows or {}

    @classmethod
    def load(cls, paths: Paths) -> "Registry":
        rows: dict = {}
        f = paths.registry_file
        if f.exists():
            with open(f, encoding="utf-8-sig", newline="") as fh:
                for raw in csv.DictReader(fh):
                    data = {c: (raw.get(c) or "") for c in COLUMNS}
                    if not data["status"]:
                        data["status"] = "active"
                    if data["path"]:
                        rows[data["path"]] = Row(**data)
        return cls(paths, rows)

    def get_by_name(self, name: str) -> list:
        return [r for r in self.rows.values() if r.name == name and r.status == "active"]

    def active(self) -> list:
        return [r for r in self.rows.values() if r.status == "active"]

    def upsert(self, row: Row) -> None:
        self.rows[row.path] = row

    def save(self) -> None:
        self.paths.ensure_home()
        target = self.paths.registry_file
        fd, tmp = tempfile.mkstemp(dir=str(self.paths.home), prefix=".registry-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(COLUMNS)
                for r in sorted(self.rows.values(), key=lambda r: (r.scope, r.name, r.path)):
                    w.writerow([getattr(r, c) for c in COLUMNS])
            if target.exists():
                shutil.copy2(target, target.with_name("registry.csv.bak"))
            os.replace(tmp, target)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

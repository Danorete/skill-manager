from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from typing import Optional

from . import runner
from .errors import CliError
from .github import _parse, _skill_dir, find_by_name, parse_spec
from .paths import Paths
from .registry import Registry, Row


def git_blob_sha(path: Path) -> str:
    data = Path(path).read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _remote_to_repo(url: str) -> Optional[str]:
    url = url.strip()
    if url.startswith("git@github.com:"):
        url = "github.com/" + url[len("git@github.com:"):]
    try:
        owner, repo, _, _ = _parse(url)
    except ValueError:
        return None
    return f"{owner}/{repo}" if "github.com" in url else None


def _git(folder: Path, *args: str) -> Optional[str]:
    try:
        r = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True)
    except FileNotFoundError:
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def _from_git(row: Row) -> bool:
    """The skill folder is itself a git checkout: read its origin remote and HEAD."""
    folder = Path(row.path)
    url = _git(folder, "remote", "get-url", "origin")
    commit = _git(folder, "rev-parse", "HEAD")
    repo = _remote_to_repo(url) if url else None
    if not repo or not commit:
        return False
    row.source_type, row.source_repo, row.source_commit = "github", repo, commit
    row.source_path, row.notes = "", ""
    return True


def whence(paths: Paths, row: Row, run=None, recheck: bool = False) -> Row:
    """Best-effort origin recovery. May raise GhMissing for the GitHub step.
    A recorded GitHub origin is kept unless recheck=True, and even then it is
    only replaced by an exact content match, never downgraded."""
    run = run or runner.run
    if row.scope == "plugin" or row.source_type.startswith("plugin:"):
        return row
    recorded = row.source_type == "github" and bool(row.source_repo)
    if recorded and not recheck:
        return row
    if (Path(row.path) / ".git").exists() and _from_git(row):
        return row
    md = Path(row.path) / "SKILL.md"
    local = git_blob_sha(md) if md.is_file() else ""
    candidates = find_by_name(row.name, run)
    exact = [c for c in candidates if local and c[2] == local]
    if exact:
        repo, path, _ = exact[0]
        if recorded and any(r == row.source_repo for r, _, _ in exact):
            return row
        if (repo, _skill_dir(path)) != (row.source_repo, row.source_path):
            row.source_commit = ""
        row.source_type, row.source_repo, row.source_path = "github", repo, _skill_dir(path)
        others = [f"{r}/{_skill_dir(p)}".rstrip("/") for r, p, _ in exact[1:6]]
        row.notes = f"identical copies also in: {'; '.join(others)}" if others else ""
        return row
    if recorded:
        return row
    if candidates:
        row.source_type = "guessed"
        row.notes = "candidates: " + "; ".join(f"{r}/{_skill_dir(p)}".rstrip("/") for r, p, _ in candidates[:5])
        return row
    row.source_type = "unknown"
    return row


def confirm_origin(paths: Paths, name: str, spec: str, path_opt: Optional[str]) -> Row:
    from .ops import resolve_one
    reg = Registry.load(paths)
    row = resolve_one(reg, name, path_opt)
    try:
        owner, repo, sub = parse_spec(spec)
    except ValueError as e:
        raise CliError(str(e))
    row.source_type, row.source_repo, row.source_path, row.notes = "github", f"{owner}/{repo}", sub, ""
    reg.upsert(row)
    reg.save()
    return row

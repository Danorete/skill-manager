from __future__ import annotations

import base64
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from . import runner
from .errors import CliError
from .runner import CommandError

_NAME = r"[A-Za-z0-9_.-]+"


def _parse(spec: str) -> tuple:
    """Return (owner, repo, subpath, ref)."""
    s = spec.strip().rstrip("/")
    ref = ""
    m = re.match(r"^(?:https?://)?(?:www\.)?github\.com/(.+)$", s)
    if m:
        parts = m.group(1).split("/")
        if len(parts) >= 4 and parts[2] in ("tree", "blob"):
            ref = parts[3]
            rest = parts[4:]
            if rest and rest[-1] == "SKILL.md":
                rest = rest[:-1]
            parts = parts[:2] + rest
        s = "/".join(parts)
    parts = s.split("/")
    if len(parts) < 2 or not re.fullmatch(_NAME, parts[0]) or not re.fullmatch(_NAME, parts[1]):
        raise ValueError(f"'{spec}' is not a GitHub skill address. Use owner/repo or owner/repo/path/to/skill.")
    repo = parts[1][:-4] if parts[1].endswith(".git") else parts[1]
    return parts[0], repo, "/".join(p for p in parts[2:] if p), ref


def parse_spec(spec: str) -> tuple:
    owner, repo, sub, _ = _parse(spec)
    return owner, repo, sub


@dataclass
class Fetched:
    repo: str
    commit: str
    root: Path
    skills: list  # relative paths (str) of dirs containing SKILL.md; "" for the repo root
    subpath: str


def git_base() -> str:
    base = os.environ.get("SKILLM_GIT_BASE", "https://github.com/")
    return base if base.endswith("/") else base + "/"


def fetch(spec: str, tmpdir: Path, run=runner.run) -> Fetched:
    try:
        owner, repo, sub, ref = _parse(spec)
    except ValueError as e:
        raise CliError(str(e))
    dest = Path(tmpdir) / "repo"
    cmd = ["git", "clone", "--depth", "1", "--quiet"]
    if ref:
        cmd += ["--branch", ref]
    try:
        run(cmd + [f"{git_base()}{owner}/{repo}", str(dest)])
    except CommandError as e:
        raise CliError(f"Couldn't download {owner}/{repo} from GitHub. Check the name, and that the repo is public.\n"
                       f"({e.stderr.strip()})")
    commit = run(["git", "rev-parse", "HEAD"], cwd=str(dest)).strip()
    skills = []
    for md in dest.rglob("SKILL.md"):
        rel = md.parent.relative_to(dest)
        if ".git" in rel.parts:
            continue
        skills.append("" if str(rel) == "." else rel.as_posix())
    if sub:
        skills = [s for s in skills if s == sub or s.startswith(sub + "/")]
    return Fetched(f"{owner}/{repo}", commit, dest, sorted(skills), sub)


@dataclass
class Hit:
    repo: str
    path: str
    name: str
    description: str
    stars: int
    updated: str
    install_spec: str = ""

    def to_dict(self) -> dict:
        from dataclasses import asdict
        return asdict(self)


def _skill_dir(path: str) -> str:
    parts = path.split("/")[:-1]
    return "/".join(parts)


def code_search(query: str, limit: int, run=None) -> list:
    """Return (repo, path, blob_sha) for SKILL.md files matching query."""
    run = run or runner.run
    out = run(["gh", "search", "code", query, "--filename", "SKILL.md",
               "--json", "repository,path,sha", "--limit", str(limit)])
    items = []
    for d in json.loads(out or "[]"):
        if not str(d.get("path", "")).endswith("SKILL.md"):
            continue
        items.append(((d.get("repository") or {}).get("nameWithOwner", ""), d["path"], d.get("sha", "")))
    return items


def search(topic: str, limit: int = 15, run=None) -> list:
    from .frontmatter import NO_DESCRIPTION, parse_frontmatter
    run = run or runner.run
    items = code_search(topic, limit, run)
    meta: dict = {}
    hits = []
    for repo, path, _ in items:
        if repo not in meta:
            try:
                info = json.loads(run(["gh", "api", f"repos/{repo}"]))
                meta[repo] = (int(info.get("stargazers_count") or 0), str(info.get("pushed_at") or ""))
            except (CommandError, ValueError):
                meta[repo] = (0, "")
        try:
            content = json.loads(run(["gh", "api", f"repos/{repo}/contents/{path}"])).get("content", "")
            fm = parse_frontmatter(base64.b64decode(content).decode("utf-8", errors="replace"))
        except (CommandError, ValueError):
            fm = {}
        sub = _skill_dir(path)
        hits.append(Hit(repo=repo, path=path, name=str(fm.get("name") or (sub.split("/")[-1] if sub else repo.split("/")[1])),
                        description=" ".join(str(fm.get("description") or NO_DESCRIPTION).split()),
                        stars=meta[repo][0], updated=meta[repo][1],
                        install_spec=f"{repo}/{sub}" if sub else repo))
    return sorted(hits, key=lambda h: (-h.stars, h.repo, h.path))


def find_by_name(name: str, run=None) -> list:
    return code_search(f'"name: {name}"', 30, run)

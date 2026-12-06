from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .frontmatter import parse_skill_md
from .paths import Paths


@dataclass(frozen=True)
class Found:
    name: str
    scope: str
    path: Path
    description: str
    plugin: Optional[str] = None


def _skills_in(skills_root: Path) -> list:
    if not skills_root.is_dir():
        return []
    return sorted(d for d in skills_root.iterdir() if d.is_dir() and (d / "SKILL.md").is_file())


def _found(d: Path, scope: str, plugin: Optional[str] = None) -> Found:
    meta = parse_skill_md(d / "SKILL.md", d.name)
    return Found(meta.name, scope, d, meta.description, plugin)


def _plugin_name(skills_root: Path) -> str:
    manifest = skills_root.parent / ".claude-plugin" / "plugin.json"
    try:
        name = json.loads(manifest.read_text()).get("name")
        if name:
            return str(name)
    except (OSError, ValueError, AttributeError):
        pass
    return skills_root.parent.name


def _plugin_skills(paths: Paths) -> list:
    root = paths.plugins_dir
    if not root.is_dir():
        return []
    best: dict = {}
    for md in root.rglob("SKILL.md"):
        d = md.parent
        if d.parent.name != "skills" or "marketplaces" in d.relative_to(root).parts:
            continue
        plugin = _plugin_name(d.parent)
        key = (plugin, d.name)
        mtime = md.stat().st_mtime
        if key not in best or mtime > best[key][0]:
            best[key] = (mtime, d, plugin)
    return [_found(d, "plugin", plugin) for _, d, plugin in sorted(best.values(), key=lambda v: str(v[1]))]


def project_dirs(paths: Paths) -> list:
    root = paths.projects_dir
    result: list = []
    if not root.is_dir():
        return result
    for pd in sorted(root.iterdir()):
        if not pd.is_dir():
            continue
        cwd = _first_cwd(pd)
        if cwd and Path(cwd).is_dir() and Path(cwd) not in result:
            result.append(Path(cwd))
    return result


def _first_cwd(project_dir: Path) -> Optional[str]:
    for f in sorted(project_dir.glob("*.jsonl")):
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                for i, line in enumerate(fh):
                    if i > 50:
                        break
                    if '"cwd"' not in line:
                        continue
                    try:
                        cwd = json.loads(line).get("cwd")
                    except ValueError:
                        continue
                    if cwd:
                        return cwd
        except OSError:
            continue
    return None


def discover(paths: Paths, extra_projects: list) -> tuple:
    found: list = []
    roots: set = set()
    if paths.skills_dir.is_dir():
        roots.add(paths.skills_dir)
    found += [_found(d, "personal") for d in _skills_in(paths.skills_dir)]
    if paths.plugins_dir.is_dir():
        roots.add(paths.plugins_dir)
    found += _plugin_skills(paths)
    projects = project_dirs(paths)
    for extra in extra_projects:
        p = Path(extra).expanduser().resolve()
        if p.is_dir() and p not in projects:
            projects.append(p)
    for proj in projects:
        sr = proj / ".claude" / "skills"
        if sr.resolve() == paths.skills_dir.resolve():
            continue  # the home directory's project skills are the personal skills
        roots.add(sr)
        found += [_found(d, "project") for d in _skills_in(sr)]
    return found, roots

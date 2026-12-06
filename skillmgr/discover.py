from __future__ import annotations

import json
import os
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


def _skills_at(loc: Path) -> list:
    """A skills location is either one skill folder or a folder of skill folders."""
    if (loc / "SKILL.md").is_file():
        return [loc]
    return _skills_in(loc)


def _declared(manifest: dict) -> list:
    value = manifest.get("skills")
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str)]
    return []


def _not_installed(root: Path, owner: Path) -> bool:
    """True for folders Claude Code does not load plugins from: marketplace checkouts and
    anything under a hidden folder, such as the .staging/<n>/<plugin>/unzip-* copies left
    while a plugin downloads or updates."""
    parts = owner.relative_to(root).parts
    return "marketplaces" in parts or any(p.startswith(".") for p in parts)


def _manifest_plugins(root: Path) -> tuple:
    """Plugins with a .claude-plugin/plugin.json: skills come from <plugin>/skills/ plus any
    paths the manifest declares. Other SKILL.md files inside the plugin are not loaded by
    Claude Code (examples, packaging copies) and are ignored."""
    found, roots = [], []
    for mf in sorted(root.rglob("plugin.json")):
        if mf.parent.name != ".claude-plugin":
            continue
        proot = mf.parent.parent
        if _not_installed(root, proot):
            continue
        try:
            manifest = json.loads(mf.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            manifest = {}
        if not isinstance(manifest, dict):
            manifest = {}
        name = str(manifest.get("name") or proot.name)
        roots.append(proot)
        real_root = proot.resolve()
        locs = [proot / "skills"]
        for rel in _declared(manifest):
            loc = Path(os.path.normpath(str(proot / rel)))
            real = loc.resolve()
            if real == real_root or real_root in real.parents:
                locs.append(loc)
        seen = set()
        for loc in locs:
            for d in _skills_at(loc):
                if d not in seen:
                    seen.add(d)
                    found.append((name, d))
    return found, roots


def _fallback_owner(skills_root: Path) -> Path:
    owner = skills_root.parent
    while owner.name.startswith(".") and owner.parent != owner:
        owner = owner.parent
    return owner


def _plugin_skills(paths: Paths) -> list:
    root = paths.plugins_dir
    if not root.is_dir():
        return []
    candidates, manifest_roots = _manifest_plugins(root)
    for md in root.rglob("SKILL.md"):
        d = md.parent
        if d.parent.name != "skills":
            continue
        owner = _fallback_owner(d.parent)
        if owner == root or _not_installed(root, owner):
            continue
        if any(r == d or r in d.parents for r in manifest_roots):
            continue
        candidates.append((owner.name, d))
    best: dict = {}
    for plugin, d in candidates:
        key = (plugin, d.name)
        mtime = (d / "SKILL.md").stat().st_mtime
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

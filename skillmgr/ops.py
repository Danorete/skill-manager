from __future__ import annotations

import re
import shutil
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from . import runner
from .confirm import code as make_code
from .confirm import file_sha256, install_payload
from .confirm import remove_payload
from .errors import Ambiguous, CliError, NotFound
from .frontmatter import parse_skill_md
from .github import fetch
from .paths import Paths, iso, now
from .registry import Registry, Row


SCRIPT_SUFFIXES = {".sh", ".py", ".js", ".ts", ".rb", ".pl", ".bash", ".zsh"}


def is_script(rel: str) -> bool:
    p = Path(rel)
    return p.suffix.lower() in SCRIPT_SUFFIXES or (len(p.parts) > 1 and p.parts[0] in ("scripts", "bin"))


def skill_files(folder: Path) -> list:
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*")
                  if p.is_file() and ".git" not in p.relative_to(folder).parts)


def safe_name(name: str, fallback: str) -> str:
    s = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")
    return s or re.sub(r"[^a-z0-9-]+", "-", fallback.lower()).strip("-") or "skill"


@dataclass
class PreviewResult:
    repo: str
    commit: str
    subpath: str
    name: str
    description: str
    files: list
    scripts: list = field(default_factory=list)  # [(relpath, first lines)]
    code: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _first_lines(p: Path, n: int = 5) -> str:
    try:
        with open(p, encoding="utf-8", errors="replace") as fh:
            return "".join(line for _, line in zip(range(n), fh))
    except OSError:
        return ""


def _select(fetched) -> str:
    if not fetched.skills:
        where = f"{fetched.repo}/{fetched.subpath}" if fetched.subpath else fetched.repo
        raise CliError(f"No skill (SKILL.md) found in {where}.")
    if len(fetched.skills) > 1:
        lines = "\n".join(f"  {fetched.repo}/{s}" if s else f"  {fetched.repo}" for s in fetched.skills)
        raise CliError(f"{fetched.repo} contains several skills. Pick one:\n{lines}", 2)
    return fetched.skills[0]


def _preview_from(fetched) -> tuple:
    sub = _select(fetched)
    folder = fetched.root / sub if sub else fetched.root
    files = skill_files(folder)
    meta = parse_skill_md(folder / "SKILL.md", Path(sub).name if sub else fetched.repo.split("/")[1])
    hashes = [(f, file_sha256(folder / f)) for f in files]
    result = PreviewResult(
        repo=fetched.repo, commit=fetched.commit, subpath=sub, name=meta.name,
        description=meta.description, files=files,
        scripts=[(f, _first_lines(folder / f)) for f in files if is_script(f)],
        code=make_code(install_payload(fetched.repo, fetched.commit, sub, hashes)))
    return result, folder


def preview(paths: Paths, spec: str, run=runner.run) -> PreviewResult:
    with tempfile.TemporaryDirectory(prefix="skillm-") as tmp:
        result, _ = _preview_from(fetch(spec, Path(tmp), run))
        return result


def render_preview(p: PreviewResult) -> str:
    lines = [f"{p.name} — from {p.repo}" + (f"/{p.subpath}" if p.subpath else ""),
             f"  {p.description}", "", f"  commit: {p.commit[:12]}", "  files:"]
    scripts = {s for s, _ in p.scripts}
    lines += [f"    {f}" + ("  [script]" if f in scripts else "") for f in p.files]
    for s, head in p.scripts:
        lines += ["", f"  first lines of {s}:"] + [f"    | {l}" for l in head.rstrip("\n").split("\n")]
    lines += ["", f"  confirmation code: {p.code}",
              f"  To install: skillm install {p.repo}" + (f"/{p.subpath}" if p.subpath else "")
              + f" --confirm {p.code}"]
    return "\n".join(lines)


def move_to_trash(paths: Paths, folder: Path) -> Path:
    day = paths.trash_dir / now().strftime("%Y-%m-%d")
    day.mkdir(parents=True, exist_ok=True)
    dest = day / folder.name
    n = 2
    while dest.exists():
        dest = day / f"{folder.name}-{n}"
        n += 1
    shutil.move(str(folder), str(dest))
    return dest


def _ask(prompt: str) -> bool:
    try:
        return input(prompt).strip().lower() in ("y", "yes")
    except EOFError:
        return False


def install(paths: Paths, spec: str, confirm: Optional[str], project: Optional[Path],
            replace: bool, interactive: bool, run=runner.run) -> Row:
    with tempfile.TemporaryDirectory(prefix="skillm-") as tmp:
        result, folder = _preview_from(fetch(spec, Path(tmp), run))
        if confirm is None:
            if not interactive:
                raise CliError("Installing needs a confirmation code. Run `skillm preview "
                               f"{spec}` first, show the user what it contains, then pass --confirm <code>.", 3)
            print(render_preview(result))
            if not _ask("Install this skill? [y/N] "):
                raise CliError("Not installed.", 3)
        elif confirm != result.code:
            raise CliError("The confirmation code doesn't match: the skill changed since the preview, "
                           "or the code is for a different skill. Run preview again.", 3)

        dirname = safe_name(result.name, Path(result.subpath).name if result.subpath else result.repo.split("/")[1])
        if project:
            skills_root = Path(project).expanduser().resolve() / ".claude" / "skills"
            scope = "project"
        else:
            skills_root, scope = paths.skills_dir, "personal"
        target = skills_root / dirname
        reg = Registry.load(paths)
        if target.exists() or target.is_symlink():
            if not replace:
                raise CliError(f"A skill already exists at {target}. Use --replace to move the old one "
                               "to the trash and install this one.")
            trashed = move_to_trash(paths, target)
            old = reg.rows.get(str(target))
            if old:
                reg.upsert(Row(**dict(old.to_dict(), path=str(trashed), status="removed",
                                      removed_at=iso(now()), trash_path=str(trashed))))
        skills_root.mkdir(parents=True, exist_ok=True)
        shutil.copytree(str(folder), str(target), ignore=shutil.ignore_patterns(".git"))

    stamp = iso(now())
    row = Row(name=result.name, scope=scope, path=str(target), description=result.description,
              source_type="github", source_repo=result.repo, source_path=result.subpath,
              source_commit=result.commit, installed_at=stamp, last_seen_at=stamp)
    reg.upsert(row)
    reg.save()
    return row


def resolve_one(registry: Registry, name: str, path_opt: Optional[str]) -> Row:
    if path_opt:
        key = str(Path(path_opt).expanduser())
        row = registry.rows.get(key) or registry.rows.get(str(Path(key).resolve()))
        if row is None or row.status != "active":
            raise CliError(f"No active skill at {path_opt}.")
        return row
    matches = registry.get_by_name(name)
    if not matches:
        raise NotFound(name)
    if len(matches) > 1:
        raise Ambiguous(name, matches)
    return matches[0]


@dataclass
class RemovePlan:
    rows: list
    code: str
    file_counts: list

    def to_dict(self) -> dict:
        return {"code": self.code, "skills": [dict(name=r.name, scope=r.scope, path=r.path, files=n)
                                              for r, n in zip(self.rows, self.file_counts)]}

    def render(self) -> str:
        lines = ["These skill folders would be moved to the trash (recoverable):"]
        for r, n in zip(self.rows, self.file_counts):
            lines.append(f"  {r.name}  ({r.scope}, {n} file{'s' if n != 1 else ''})  {r.path}")
        names = " ".join(r.name for r in self.rows)
        lines += ["", f"  confirmation code: {self.code}",
                  f"  To remove: skillm remove {names} --confirm {self.code}"]
        return "\n".join(lines)


def remove_plan(paths: Paths, names: list, path_opt: Optional[str]) -> RemovePlan:
    reg = Registry.load(paths)
    rows: list = []
    for name in names:
        row = resolve_one(reg, name, path_opt if len(names) == 1 else None)
        if row.scope == "plugin":
            plugin = row.source_type.split(":", 1)[-1]
            raise CliError(f"'{row.name}' comes from the plugin '{plugin}', so skill-manager won't delete it "
                           "(the plugin would bring it back on its next update). To stop using it, turn off "
                           "the plugin: run /plugin in Claude Code.")
        if not Path(row.path).is_dir():
            raise CliError(f"{row.path} no longer exists. Run `skillm scan` to refresh the registry.")
        if row not in rows:
            rows.append(row)
    code = make_code(remove_payload([Path(r.path) for r in rows]))
    return RemovePlan(rows, code, [len(skill_files(Path(r.path))) for r in rows])


def remove(paths: Paths, names: list, path_opt: Optional[str], confirm: str) -> list:
    plan = remove_plan(paths, names, path_opt)
    if confirm != plan.code:
        raise CliError("The confirmation code doesn't match: the skill folders changed since the plan, "
                       "or the code is for different skills. Run `skillm remove` again without --confirm.", 3)
    reg = Registry.load(paths)
    stamp = iso(now())
    done = []
    for r in plan.rows:
        dest = move_to_trash(paths, Path(r.path))
        row = reg.rows[r.path]
        row.status, row.removed_at, row.trash_path = "removed", stamp, str(dest)
        done.append(row)
    reg.save()
    return done

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Callable, Optional

from . import __doc__ as PKG_DOC
from .errors import Ambiguous, CliError, NotFound
from .ops import install, is_script, preview, remove, remove_plan, render_preview, resolve_one
from .paths import Paths
from .registry import COLUMNS, Registry, Row
from .scan import scan
from .paths import now
from .hooks import SettingsError, install_hooks, uninstall_hooks
from .usage import latest_usage, log_usage, stale_rows



def emit(args, data, human: Callable[[], str]) -> None:
    if getattr(args, "json", False):
        print(json.dumps(data, indent=2, default=str))
    else:
        text = human()
        if text:
            print(text)


def list_files(folder: Path) -> list:
    if not folder.is_dir():
        return []
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*")
                  if p.is_file() and ".git" not in p.relative_to(folder).parts)


def _table(rows: list, cols: list) -> str:
    widths = [max(len(c[0]), *(len(str(r[i])) for r in rows)) if rows else len(c[0])
              for i, c in enumerate(cols)]
    head = "  ".join(c[0].ljust(w) for c, w in zip(cols, widths))
    lines = [head, "  ".join("-" * w for w in widths)]
    for r in rows:
        lines.append("  ".join(str(v).ljust(w) for v, w in zip(r, widths)).rstrip())
    return "\n".join(lines)


def _short(text: str, n: int = 60) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


def _day(ts: str) -> str:
    return ts[:10] if ts else "-"


LIST_KEYS = ["name", "scope", "source_type", "source_repo", "installed_at", "last_used_at", "description", "path"]


def list_rows(args, paths: Paths) -> list:
    reg = Registry.load(paths)
    rows = reg.active()
    if args.scope:
        rows = [r for r in rows if r.scope == args.scope]
    if args.unknown:
        rows = [r for r in rows if r.source_type in ("unknown", "guessed")]
    if getattr(args, "stale", None) is not None:
        keep = {r.path for r in stale_rows(reg, args.stale, now())}
        rows = [r for r in rows if r.path in keep]
    return sorted(rows, key=lambda r: (r.scope, r.name))


def render_rows(rows: list) -> str:
    return _table(
        [(r.name, r.scope, r.source_repo or r.source_type, _day(r.installed_at),
          _day(r.last_used_at) if r.last_used_at else "no record", _short(r.description)) for r in rows],
        [("NAME",), ("SCOPE",), ("ORIGIN",), ("INSTALLED",), ("LAST USED",), ("DESCRIPTION",)])


# ---- commands -------------------------------------------------------------

def cmd_scan(args, paths: Paths) -> int:
    res = scan(paths, args.project or [], usage=latest_usage(paths))
    data = {"total": res.total, "added": [r.name for r in res.added], "removed": [r.name for r in res.removed]}
    emit(args, data, lambda: (
        f"Scanned {res.total} skills: {len(res.added)} new, {len(res.removed)} gone since last scan."
        + (f"\n  new: {', '.join(data['added'])}" if data["added"] else "")
        + (f"\n  gone: {', '.join(data['removed'])}" if data["removed"] else "")))
    return 0


def cmd_list(args, paths: Paths) -> int:
    if not paths.registry_file.exists():
        emit(args, [], lambda: "No skills recorded yet. Run `skillm scan` first.")
        return 0
    rows = list_rows(args, paths)
    emit(args, [{k: getattr(r, k) for k in LIST_KEYS} for r in rows],
         lambda: render_rows(rows) if rows else "No matching skills.")
    return 0


def cmd_info(args, paths: Paths) -> int:
    row = resolve_one(Registry.load(paths), args.name, args.path)
    files = list_files(Path(row.path))
    scripts = [f for f in files if is_script(f)]
    data = dict(row.to_dict(), files=files, scripts=scripts)

    def human() -> str:
        lines = [f"{row.name}  ({row.scope})", f"  {row.description}", "",
                 f"  path:        {row.path}",
                 f"  origin:      {row.source_type}" + (f" — {row.source_repo}" if row.source_repo else ""),
                 ]
        if row.source_path:
            lines.append(f"  repo path:   {row.source_path}")
        if row.source_commit:
            lines.append(f"  commit:      {row.source_commit}")
        lines += [f"  installed:   {row.installed_at or '-'}",
                  f"  last used:   {row.last_used_at or 'no recorded use'}"]
        if row.notes:
            lines.append(f"  notes:       {row.notes}")
        lines += ["", "  files:"] + [f"    {f}" + (" [script]" if f in scripts else "") for f in files]
        return "\n".join(lines)

    emit(args, data, human)
    return 0


def cmd_log_usage(args, paths: Paths) -> int:
    try:
        log_usage(paths, sys.stdin.read())
    except Exception:
        pass
    return 0


def cmd_stale(args, paths: Paths) -> int:
    rows = stale_rows(Registry.load(paths), args.days, now())
    emit(args, [{k: getattr(r, k) for k in LIST_KEYS} for r in rows], lambda: (
        f"{len(rows)} skill(s) with no recorded use in the last {args.days} days "
        "(suggestions only — nothing is removed):\n"
        + _table([(r.name, r.scope, _day(r.last_used_at) if r.last_used_at else "no recorded use",
                   _short(r.description)) for r in rows],
                 [("NAME",), ("SCOPE",), ("LAST USED",), ("DESCRIPTION",)])
        if rows else f"No stale skills: everything was used in the last {args.days} days."))
    return 0


def hook_command(script: Optional[str] = None) -> str:
    """Shell command for the hooks. It must never fail: a non-zero exit from a
    UserPromptSubmit hook would block the user's prompt."""
    import os
    import shlex
    script = script or os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "skillm.py"))
    return f"{shlex.quote(sys.executable)} {shlex.quote(script)} log-usage >/dev/null 2>&1 || true"


def cmd_hooks(args, paths: Paths) -> int:
    try:
        if args.action == "install":
            backup = install_hooks(paths, hook_command())
            msg = ("Usage-logging hooks already installed." if backup is None else
                   f"Added usage-logging hooks to {paths.settings_file}"
                   + (f" (backup: {backup})" if backup != paths.settings_file else ""))
        else:
            msg = ("Removed usage-logging hooks." if uninstall_hooks(paths)
                   else "No usage-logging hooks to remove.")
    except SettingsError as e:
        raise CliError(str(e))
    emit(args, {"message": msg}, lambda: msg)
    return 0


def cmd_preview(args, paths: Paths) -> int:
    p = preview(paths, args.spec, Path(args.project) if args.project else None)
    emit(args, p.to_dict(), lambda: render_preview(p))
    return 0


def cmd_install(args, paths: Paths) -> int:
    interactive = args.confirm is None and sys.stdin.isatty() and not args.json
    row = install(paths, args.spec, args.confirm, Path(args.project) if args.project else None,
                  args.replace, interactive)
    emit(args, row.to_dict(), lambda: f"Installed {row.name} from {row.source_repo} into {row.path}")
    return 0


def cmd_remove(args, paths: Paths) -> int:
    if args.confirm is None:
        plan = remove_plan(paths, args.names, args.path)
        if sys.stdin.isatty() and not args.json:
            print(plan.render())
            try:
                ok = input("Move these to the trash? [y/N] ").strip().lower() in ("y", "yes")
            except EOFError:
                ok = False
            if not ok:
                print("Nothing removed.")
                return 3
            args.confirm = plan.code
        else:
            emit(args, plan.to_dict(), plan.render)
            return 3
    rows = remove(paths, args.names, args.path, args.confirm)
    emit(args, [r.to_dict() for r in rows],
         lambda: "\n".join(f"Moved {r.name} to {r.trash_path}" for r in rows)
         + "\n(To undo, move the folder back and run `skillm scan`.)")
    return 0


def cmd_search(args, paths: Paths) -> int:
    from .github import search
    hits = search(" ".join(args.topic), limit=args.limit)

    def human() -> str:
        if not hits:
            return "No skills found on GitHub for that topic. Try different words."
        out = []
        for i, h in enumerate(hits, 1):
            out += [f"{i}. {h.name}  —  {h.repo}  (★ {h.stars}, updated {_day(h.updated)})",
                    f"   {_short(h.description, 110)}",
                    f"   preview: skillm preview {h.install_spec}"]
        return "\n".join(out) + "\n\nNothing is installed until you preview and confirm."

    emit(args, [h.to_dict() for h in hits], human)
    return 0


def cmd_whence(args, paths: Paths) -> int:
    from .origin import whence
    from .runner import GhMissing
    reg = Registry.load(paths)
    if args.all:
        targets = [r for r in reg.active() if r.source_type == "unknown" and r.scope != "plugin"]
    elif args.name:
        targets = [resolve_one(reg, args.name, args.path)]
    else:
        raise CliError("Give a skill name, or --all for every skill with an unknown origin.")
    results, gh_problem = [], None
    for row in targets:
        try:
            whence(paths, row, recheck=args.recheck)
        except GhMissing as e:
            gh_problem = e
            if not args.all and row.source_type in ("unknown", "guessed"):
                reg.save()
                raise
        reg.upsert(row)
        results.append(row)
    reg.save()
    if gh_problem:
        print(f"Some skills couldn't be checked on GitHub.\n{gh_problem}", file=sys.stderr)
    emit(args, [dict(name=r.name, path=r.path, source_type=r.source_type, source_repo=r.source_repo,
                     source_path=r.source_path, notes=r.notes) for r in results],
         lambda: "\n".join(f"{r.name}: {r.source_type}" + (f" — {r.source_repo}" if r.source_repo else "")
                           + (f"/{r.source_path}" if r.source_path else "")
                           + (f"  ({r.notes})" if r.notes else "") for r in results) or "Nothing to check.")
    return 0


def cmd_confirm_origin(args, paths: Paths) -> int:
    from .origin import confirm_origin
    row = confirm_origin(paths, args.name, args.spec, args.path)
    emit(args, row.to_dict(), lambda: f"Recorded {row.name} as coming from {row.source_repo}"
         + (f"/{row.source_path}" if row.source_path else ""))
    return 0


def cmd_report(args, paths: Paths) -> int:
    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    rows = sorted(Registry.load(paths).active(), key=lambda r: (r.scope, r.name))
    with open(out / "skills-report.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(COLUMNS)
        for r in rows:
            w.writerow([getattr(r, c) for c in COLUMNS])
    md = ["# My Claude Code skills", "",
          "| Name | Scope | Origin | Installed | Last used | Description |",
          "|---|---|---|---|---|---|"]
    for r in rows:
        desc = r.description.replace("|", "\\|")
        md.append(f"| {r.name} | {r.scope} | {r.source_repo or r.source_type} | {_day(r.installed_at)} | "
                  f"{_day(r.last_used_at) if r.last_used_at else 'no record'} | {desc} |")
    (out / "skills-report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    emit(args, {"csv": str(out / "skills-report.csv"), "markdown": str(out / "skills-report.md"),
                "count": len(rows)},
         lambda: f"Wrote {len(rows)} skills to {out / 'skills-report.md'} and {out / 'skills-report.csv'}")
    return 0


COMMANDS: dict = {}


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="machine-readable output")
    parser = argparse.ArgumentParser(prog="skillm", description=PKG_DOC)
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    p = sub.add_parser("scan", parents=[common], help="find all skills and update the registry")
    p.add_argument("--project", action="append", help="also scan this project folder (repeatable)")
    COMMANDS["scan"] = cmd_scan

    p = sub.add_parser("list", parents=[common], help="list skills")
    p.add_argument("--scope", choices=["personal", "project", "plugin"])
    p.add_argument("--unknown", action="store_true", help="only skills with unknown or guessed origin")
    p.add_argument("--stale", type=int, metavar="DAYS", help="only skills with no recorded use in DAYS days")
    COMMANDS["list"] = cmd_list

    p = sub.add_parser("stale", parents=[common], help="suggest skills to clean up")
    p.add_argument("--days", type=int, default=90)
    COMMANDS["stale"] = cmd_stale

    p = sub.add_parser("hooks", parents=[common], help="install/uninstall the usage-logging hooks")
    p.add_argument("action", choices=["install", "uninstall"])
    COMMANDS["hooks"] = cmd_hooks

    p = sub.add_parser("log-usage", help="(used by the Claude Code hook) record a skill use from stdin")
    COMMANDS["log-usage"] = cmd_log_usage

    p = sub.add_parser("info", parents=[common], help="everything known about one skill")
    p.add_argument("name")
    p.add_argument("--path", help="pick one when several skills share a name")
    COMMANDS["info"] = cmd_info

    p = sub.add_parser("preview", parents=[common], help="show what a GitHub skill contains, without installing")
    p.add_argument("spec", help="owner/repo or owner/repo/path/to/skill")
    p.add_argument("--project", metavar="DIR", help="preview installing into this project")
    COMMANDS["preview"] = cmd_preview

    p = sub.add_parser("install", parents=[common], help="install a skill from GitHub")
    p.add_argument("spec", help="owner/repo or owner/repo/path/to/skill")
    p.add_argument("--confirm", metavar="CODE", help="confirmation code from `skillm preview`")
    p.add_argument("--project", metavar="DIR", help="install into this project instead of your personal skills")
    p.add_argument("--replace", action="store_true", help="move an existing skill with the same name to the trash")
    COMMANDS["install"] = cmd_install

    p = sub.add_parser("remove", parents=[common], help="move skills to the trash (shows a plan first)")
    p.add_argument("names", nargs="+")
    p.add_argument("--path", help="pick one when several skills share a name")
    p.add_argument("--confirm", metavar="CODE", help="confirmation code from the plan")
    COMMANDS["remove"] = cmd_remove

    p = sub.add_parser("search", parents=[common], help="search GitHub for skills")
    p.add_argument("topic", nargs="+")
    p.add_argument("--limit", type=int, default=15)
    COMMANDS["search"] = cmd_search

    p = sub.add_parser("whence", parents=[common], help="work out where a skill came from")
    p.add_argument("name", nargs="?")
    p.add_argument("--all", action="store_true", help="every skill whose origin is unknown")
    p.add_argument("--recheck", action="store_true", help="search GitHub even if an origin is already recorded")
    p.add_argument("--path", help="pick one when several skills share a name")
    COMMANDS["whence"] = cmd_whence

    p = sub.add_parser("confirm-origin", parents=[common], help="record where a skill came from")
    p.add_argument("name")
    p.add_argument("spec", help="owner/repo or owner/repo/path/to/skill")
    p.add_argument("--path", help="pick one when several skills share a name")
    COMMANDS["confirm-origin"] = cmd_confirm_origin

    p = sub.add_parser("report", parents=[common], help="write a CSV + Markdown report")
    p.add_argument("--out", default=".", help="folder to write the report into")
    COMMANDS["report"] = cmd_report

    return parser


def main(argv: Optional[list] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    paths = Paths.from_env()
    try:
        return COMMANDS[args.command](args, paths)
    except CliError as e:
        print(str(e), file=sys.stderr)
        return e.code

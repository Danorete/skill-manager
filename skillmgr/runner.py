from __future__ import annotations

import shutil
import subprocess
from typing import Optional

from .errors import CliError

GH_HELP = ("This needs GitHub's `gh` tool, signed in. On a Mac run:\n"
           "  brew install gh\n"
           "  gh auth login")


class CommandError(CliError):
    def __init__(self, cmd: list, stderr: str):
        super().__init__(f"`{' '.join(cmd[:3])}` failed: {stderr.strip() or 'no details'}", 1)
        self.cmd = cmd
        self.stderr = stderr


class GhMissing(CliError):
    def __init__(self, detail: str = ""):
        super().__init__(GH_HELP + (f"\n({detail})" if detail else ""), 1)


_gh_ok: Optional[bool] = None


def _check_gh() -> None:
    global _gh_ok
    if _gh_ok:
        return
    if not shutil.which("gh"):
        raise GhMissing("gh is not installed")
    r = subprocess.run(["gh", "auth", "status"], capture_output=True, text=True)
    if r.returncode != 0:
        raise GhMissing("gh is not signed in")
    _gh_ok = True


def run(cmd: list, cwd=None) -> str:
    if cmd and cmd[0] == "gh":
        _check_gh()
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    except FileNotFoundError:
        if cmd and cmd[0] == "git":
            raise CliError("git is not installed. On a Mac run: xcode-select --install")
        raise CliError(f"{cmd[0]} is not installed.")
    if r.returncode != 0:
        raise CommandError(cmd, r.stderr)
    return r.stdout

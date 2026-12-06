from __future__ import annotations

import shutil
import subprocess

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


AUTH_HINTS = ("gh auth login", "not logged in", "authentication required", "HTTP 401", "requires authentication")


def run(cmd: list, cwd=None) -> str:
    if cmd and cmd[0] == "gh" and not shutil.which("gh"):
        raise GhMissing("gh is not installed")
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    except FileNotFoundError:
        if cmd and cmd[0] == "git":
            raise CliError("git is not installed. On a Mac run: xcode-select --install")
        raise CliError(f"{cmd[0]} is not installed.")
    if r.returncode != 0:
        if cmd and cmd[0] == "gh" and any(h.lower() in r.stderr.lower() for h in AUTH_HINTS):
            raise GhMissing("gh is not signed in")
        raise CommandError(cmd, r.stderr)
    return r.stdout

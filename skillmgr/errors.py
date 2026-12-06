from __future__ import annotations


class CliError(Exception):
    """An error shown to the user; `code` is the process exit code."""

    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


class Ambiguous(CliError):
    def __init__(self, name: str, matches: list):
        lines = "\n".join(f"  {r.path}  ({r.scope})" for r in matches)
        super().__init__(f"More than one skill is named '{name}'. Pick one with --path:\n{lines}", 2)
        self.matches = matches


class NotFound(CliError):
    def __init__(self, name: str):
        super().__init__(f"No skill named '{name}' in the registry. Try `skillm scan` first.", 1)

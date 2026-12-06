from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


class TempClaudeHome(unittest.TestCase):
    """Base TestCase: CLAUDE_HOME points at a fresh temp dir; self.paths is ready."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="skillm-test-"))
        self._env = dict(os.environ)
        os.environ["CLAUDE_HOME"] = str(self.tmp / "claude")
        os.environ.pop("SKILLM_NOW", None)
        (self.tmp / "claude").mkdir()
        from skillmgr.paths import Paths
        self.paths = Paths.from_env()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)
        for root, dirs, _ in os.walk(self.tmp):
            for d in dirs:
                try:
                    os.chmod(os.path.join(root, d), 0o755)
                except OSError:
                    pass
        shutil.rmtree(self.tmp, ignore_errors=True)


def make_skill(root: Path, name: str, description: str = "does X",
               extra_files: dict | None = None) -> Path:
    d = Path(root) / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n# {name}\n")
    for rel, content in (extra_files or {}).items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
    return d


def git(cwd: Path, *args: str) -> str:
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    return subprocess.run(["git", *args], cwd=cwd, check=True, env=env,
                          capture_output=True, text=True).stdout.strip()


def make_git_repo(root: Path, files: dict) -> Path:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "main")
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "init")
    return root


class FakeRunner:
    """Callable standing in for runner.run. responses: list of (prefix tuple, output or Exception)."""

    def __init__(self, responses=None):
        self.responses = list(responses or [])
        self.calls = []

    def __call__(self, cmd, cwd=None):
        self.calls.append(list(cmd))
        for prefix, out in self.responses:
            if tuple(cmd[:len(prefix)]) == tuple(prefix):
                if isinstance(out, BaseException):
                    raise out
                return out
        raise AssertionError(f"unexpected command: {cmd}")

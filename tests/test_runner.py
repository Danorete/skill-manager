from __future__ import annotations

import subprocess
import unittest
from unittest import mock

from skillmgr import runner
from skillmgr.runner import CommandError, GhMissing


def completed(code, out="", err=""):
    return subprocess.CompletedProcess([], code, out, err)


class RunnerTests(unittest.TestCase):
    def test_gh_not_installed(self):
        with mock.patch("skillmgr.runner.shutil.which", return_value=None):
            with self.assertRaises(GhMissing):
                runner.run(["gh", "search", "code", "x"])

    def test_no_auth_precheck(self):
        with mock.patch("skillmgr.runner.shutil.which", return_value="/usr/bin/gh"), \
             mock.patch("skillmgr.runner.subprocess.run", return_value=completed(0, "[]")) as sp:
            self.assertEqual(runner.run(["gh", "search", "code", "x"]), "[]")
        self.assertEqual(sp.call_count, 1)  # no separate `gh auth status` call

    def test_gh_auth_error_becomes_gh_missing(self):
        err = "To get started with GitHub CLI, please run:  gh auth login"
        with mock.patch("skillmgr.runner.shutil.which", return_value="/usr/bin/gh"), \
             mock.patch("skillmgr.runner.subprocess.run", return_value=completed(4, "", err)):
            with self.assertRaises(GhMissing):
                runner.run(["gh", "api", "repos/o/r"])

    def test_other_gh_error_is_command_error(self):
        with mock.patch("skillmgr.runner.shutil.which", return_value="/usr/bin/gh"), \
             mock.patch("skillmgr.runner.subprocess.run", return_value=completed(1, "", "HTTP 404")):
            with self.assertRaises(CommandError):
                runner.run(["gh", "api", "repos/o/r"])


if __name__ == "__main__":
    unittest.main()

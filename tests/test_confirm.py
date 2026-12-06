from __future__ import annotations

import unittest

from skillmgr.confirm import code, install_payload


class ConfirmTests(unittest.TestCase):
    def test_code_stable_and_sensitive(self):
        a = install_payload("o/r", "abc", "skills/x", [("SKILL.md", "h1"), ("run.sh", "h2")])
        b = install_payload("o/r", "abc", "skills/x", [("run.sh", "h2"), ("SKILL.md", "h1")])
        c = install_payload("o/r", "abc", "skills/x", [("SKILL.md", "h1"), ("run.sh", "CHANGED")])
        self.assertEqual(code(a), code(b))
        self.assertNotEqual(code(a), code(c))
        self.assertRegex(code(a), r"^[0-9a-f]{8}$")


if __name__ == "__main__":
    unittest.main()

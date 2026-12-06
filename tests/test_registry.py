from __future__ import annotations

import csv
import unittest
from unittest import mock

from tests.helpers import TempClaudeHome
from skillmgr.registry import COLUMNS, Registry, Row


def row(path, name="a", **kw):
    return Row(name=name, scope="personal", path=path, **kw)


class RegistryTests(TempClaudeHome):
    def test_load_missing_returns_empty(self):
        self.assertEqual(Registry.load(self.paths).rows, {})

    def test_roundtrip(self):
        r = Registry.load(self.paths)
        r.upsert(row("/s/a", description="has, comma", source_type="unknown"))
        r.upsert(row("/s/b", name="b"))
        r.save()
        loaded = Registry.load(self.paths)
        self.assertEqual(loaded.rows, r.rows)
        header = self.paths.registry_file.read_text().splitlines()[0]
        self.assertEqual(header, ",".join(COLUMNS))
        self.assertEqual(loaded.rows["/s/a"].status, "active")

    def test_backup_created(self):
        r = Registry.load(self.paths)
        r.upsert(row("/s/a"))
        r.save()
        first = self.paths.registry_file.read_text()
        r.upsert(row("/s/b", name="b"))
        r.save()
        bak = self.paths.registry_file.with_name("registry.csv.bak")
        self.assertEqual(bak.read_text(), first)

    def test_atomic_no_partial(self):
        r = Registry.load(self.paths)
        r.upsert(row("/s/a"))
        r.save()
        original = self.paths.registry_file.read_bytes()
        r.upsert(row("/s/b", name="b"))
        real_writer = csv.writer

        class Boom:
            def __init__(self, f, **kw):
                self.w = real_writer(f, **kw)
                self.n = 0

            def writerow(self, data):
                self.n += 1
                if self.n == 2:
                    raise RuntimeError("disk full")
                return self.w.writerow(data)

        with mock.patch("skillmgr.registry.csv.writer", Boom):
            with self.assertRaises(RuntimeError):
                r.save()
        self.assertEqual(self.paths.registry_file.read_bytes(), original)
        names = sorted(p.name for p in self.paths.home.iterdir())
        self.assertEqual(names, ["registry.csv"])

    def test_excel_resave(self):
        self.paths.ensure_home()
        content = "name,scope,path,EXTRA\r\nx,personal,/s/x,zzz\r\n"
        self.paths.registry_file.write_bytes(b"\xef\xbb\xbf" + content.encode())
        loaded = Registry.load(self.paths)
        self.assertEqual(loaded.rows["/s/x"].name, "x")
        self.assertEqual(loaded.rows["/s/x"].source_type, "")
        self.assertEqual(loaded.rows["/s/x"].status, "active")

    def test_get_by_name_skips_removed(self):
        r = Registry.load(self.paths)
        r.upsert(row("/s/a"))
        r.upsert(row("/p/a", status="removed"))
        self.assertEqual([x.path for x in r.get_by_name("a")], ["/s/a"])


if __name__ == "__main__":
    unittest.main()

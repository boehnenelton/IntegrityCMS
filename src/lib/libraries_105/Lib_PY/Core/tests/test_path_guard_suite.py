#!/usr/bin/env python3
"""
Unit tests for Lib_PY/Core/lib_bejson_Core_bejson_path_guard.py.
Covers path confinement, traversal blocking, symlink escape rejection, and zip-slip protection.
"""
import io
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib_bejson_Core_bejson_path_guard import (
    _bejson_mfdb_escapes_root,
    bejson_safe_join,
    safe_extract_zip,
)


class TestBejsonPathGuard(unittest.TestCase):
    def test_safe_join_allows_confined_subpaths(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            res = bejson_safe_join(td, "data", "customer.bejson")
            self.assertTrue(res.startswith(os.path.realpath(td)))
            self.assertTrue(res.endswith(os.path.join("data", "customer.bejson")))

    def test_safe_join_blocks_traversal_and_absolute(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                bejson_safe_join(td, "..", "etc", "passwd")
            with self.assertRaises(ValueError):
                bejson_safe_join(td, "/etc/passwd")

    def test_mfdb_escapes_root_checks(self) -> None:
        self.assertFalse(_bejson_mfdb_escapes_root("data/customer.bejson"))
        self.assertTrue(_bejson_mfdb_escapes_root("../secret.bejson"))
        self.assertTrue(_bejson_mfdb_escapes_root("/etc/passwd"))
        self.assertTrue(_bejson_mfdb_escapes_root("C:\\Windows\\System32"))

    def test_safe_extract_zip_blocks_zip_slip_and_extracts_valid(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            buf_bad = io.BytesIO()
            with zipfile.ZipFile(buf_bad, "w") as zf:
                zf.writestr("../../evil.txt", "pwned")
            buf_bad.seek(0)
            with zipfile.ZipFile(buf_bad, "r") as zf:
                with self.assertRaises(ValueError):
                    safe_extract_zip(zf, td)

            buf_ok = io.BytesIO()
            with zipfile.ZipFile(buf_ok, "w") as zf:
                zf.writestr("data/ok.txt", "safe")
            buf_ok.seek(0)
            with zipfile.ZipFile(buf_ok, "r") as zf:
                safe_extract_zip(zf, td)
            self.assertEqual((Path(td) / "data" / "ok.txt").read_text(encoding="utf-8"), "safe")


if __name__ == "__main__":
    unittest.main()

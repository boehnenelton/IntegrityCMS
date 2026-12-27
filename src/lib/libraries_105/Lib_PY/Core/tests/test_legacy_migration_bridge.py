#!/usr/bin/env python3
"""
Tests for Phase P0-P3 Audit Roadmap Remediation (AUD-01 through AUD-04):
- G-01: Zero exec()/eval() in Automation FSM runtime + report governance updated
- G-02: knownVersions across PY/JS/TS/SH include '1.40' with zero duplicates
- G-03: BEJSON_Switch.BEJSON exposes create105 / create105a with clean 105 docstrings
- G-05: Legacy 104db -> 105SF and legacy MFDB chunk -> MFDB 1.40 round-trip with zero data loss
"""

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
_LOCAL_CORE_DIR = Path(__file__).resolve().parent.parent
for _p in (REPO_ROOT / "Lib_PY" / "Core", _LOCAL_CORE_DIR, REPO_ROOT / "tools"):
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

_IS_CENTRAL_REPO = (
    (REPO_ROOT / "Lib_PY" / "Core").is_dir()
    and (REPO_ROOT / "tools" / "migrate_legacy.py").is_file()
)

import lib_bejson_Core_bejson_validator as bval
import lib_bejson_Core_legacy_core as lcore
import lib_bejson_Core_mfdb_validator as mval
try:
    import migrate_legacy as mig
except ImportError:
    mig = None


@unittest.skipUnless(
    _IS_CENTRAL_REPO and mig is not None,
    "Central libraries_105 migration suite; skipped in vendored consumer tree",
)
class TestAuditRoadmapGates(unittest.TestCase):
    def test_g01_zero_exec_eval_in_automation_runtime(self):
        auto_core = (REPO_ROOT / "Lib_PY" / "Automation" / "lib_bejson_Automation_automation_core.py").read_text(encoding="utf-8")
        # No raw exec(...) or eval(...) calls in runtime code
        self.assertIsNone(re.search(r"(?<!\.)\bexec\s*\(", auto_core))
        self.assertIsNone(re.search(r"(?<!\.)\beval\s*\(", auto_core))
        report = (REPO_ROOT / "Lib_PY" / "Automation" / "BEJSON_Automation_FSM_Pipeline_Architecture_Report.md").read_text(encoding="utf-8")
        self.assertIn("DEPRECATED", report)
        self.assertIn("_safe_ast_execute_inline_block", report)

    def test_g02_known_versions_parity_zero_duplicates(self):
        js_src = (REPO_ROOT / "Lib_JS" / "Core" / "lib_bejson_Core_bejson_chunking.js").read_text(encoding="utf-8")
        self.assertIn('knownVersions = ["1.40"]', js_src)
        self.assertNotIn('["1.40", "1.40"', js_src)

        sh_src = (REPO_ROOT / "Lib_SH" / "Core" / "lib_bejson_Core_bejson_chunking.sh").read_text(encoding="utf-8")
        self.assertIn('known_versions_csv="${2:-1.40}"', sh_src)
        self.assertNotIn('1.31,1.32,1.38', sh_src)

    def test_g03_js_browser_facade_create105(self):
        js_src = (REPO_ROOT / "Lib_JS" / "Core" / "lib_bejson_Core_bejson_bejson.js").read_text(encoding="utf-8")
        self.assertIn("create105(recordType", js_src)
        self.assertIn("create105a(recordType", js_src)

    def test_g05_migrate_104db_to_105sf_roundtrip_zero_data_loss(self):
        doc_104db = lcore.legacy_104db_create(
            {
                "User": [
                    {"name": "username", "type": "string"},
                    {"name": "age", "type": "integer"},
                ],
                "Order": [
                    {"name": "order_id", "type": "string"},
                    {"name": "total", "type": "number"},
                ],
            },
            emit_deprecation_warning=False,
        )
        lcore.legacy_104db_add_record(doc_104db, "User", {"username": "alice", "age": 30})
        lcore.legacy_104db_add_record(doc_104db, "User", {"username": "bob", "age": 42})
        lcore.legacy_104db_add_record(doc_104db, "Order", {"order_id": "ORD-1", "total": 99.5})

        with tempfile.TemporaryDirectory() as td:
            in_p = Path(td) / "legacy.104db.bejson"
            out_p = Path(td) / "migrated.105sf.bejson"
            in_p.write_text(json.dumps(doc_104db), encoding="utf-8")

            sf_doc = mig.migrate_104db_to_105sf(in_p, out_p)
            self.assertTrue(out_p.exists())
            self.assertEqual(sf_doc["Format_Version"], "105SF")
            self.assertEqual(sf_doc["Records_Type"], ["User", "Order"])
            self.assertEqual(len(sf_doc["Values_User"]), 2)
            self.assertEqual(len(sf_doc["Values_Order"]), 1)
            self.assertEqual(sf_doc["Values_User"][0][1:], ["alice", 30])
            self.assertEqual(sf_doc["Values_User"][1][1:], ["bob", 42])
            self.assertEqual(sf_doc["Values_Order"][0][1:], ["ORD-1", 99.5])

            v = bval.validate_sf_document(sf_doc)
            self.assertTrue(v["valid"] if isinstance(v, dict) else v.valid)

    def test_g05_rechunk_legacy_mfdb_to_140(self):
        legacy_user = {
            "Format": "BEJSON",
            "Format_Version": "104",
            "Format_Creator": "Elton Boehnen",
            "Records_Type": ["User"],
            "Fields": [
                {"name": "user_id", "type": "string"},
                {"name": "score", "type": "integer"},
            ],
            "Values": [["u1", 100], ["u2", 250]],
        }
        legacy_chunk = {
            "Format": "BEJSON",
            "Format_Version": "104",
            "Format_Creator": "Elton Boehnen",
            "Records_Type": ["ChunkedFile"],
            "Fields": [
                {"name": "version", "type": "string"},
                {"name": "file_path", "type": "string"},
                {"name": "file_name", "type": "string"},
                {"name": "content", "type": "string"},
                {"name": "is_binary", "type": "boolean"},
                {"name": "is_base64", "type": "boolean"},
            ],
            "Values": [
                ["1.0", "data/users.bejson", "users.bejson", json.dumps(legacy_user), False, False],
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            in_c = Path(td) / "legacy_mfdb_chunk.bejson"
            out_dir = Path(td) / "mfdb_140"
            repacked = Path(td) / "repacked.mfdb140.bejson"
            in_c.write_text(json.dumps(legacy_chunk), encoding="utf-8")

            res = mig.rechunk_legacy_mfdb(in_c, out_dir, db_name="LegacyMigrated", chunk_out_path=repacked)
            self.assertTrue(res["ok"])
            self.assertEqual(res["registered_entities"], 1)
            self.assertTrue(repacked.exists())

            vres = mval.validate_mfdb_database(res["manifest_path"], strict_fk=True)
            self.assertTrue(vres.valid, vres.errors)
            self.assertEqual(len(vres.errors), 0)

            migrated_users = json.loads((out_dir / "data" / "users.bejson").read_text(encoding="utf-8"))
            self.assertEqual(migrated_users["Format_Version"], "105")
            self.assertEqual(len(migrated_users["Values"]), 2)
            self.assertEqual(migrated_users["Values"][0][1:], ["u1", 100])


if __name__ == "__main__":
    unittest.main()

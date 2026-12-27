#!/usr/bin/env python3
"""Pure BEJSON 105 / 105a / 105SF / MFDB 1.40 / Chunked-105a / mfdb140 Verification Suite."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

CORE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = CORE_DIR.parent.parent
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

from lib_bejson_Core_bejson_core import (
    bejson_core_create_105,
    bejson_core_create_105a,
    bejson_core_add_record_105,
)
from lib_bejson_Core_bejson_validator import validate_bejson
from lib_bejson_Core_bejson_core import (
    sf_core_define_field,
    sf_core_create_document,
    sf_core_add_record,
    sf_core_delete_record,
    SFCoreError,
)
from lib_bejson_Core_bejson_validator import validate_sf_document
from lib_bejson_Core_mfdb_core import (
    mfdb_core_create_database,
    mfdb_core_add_entity_record_105,
    mfdb_core_enable_ref_integrity,
)
from lib_bejson_Core_mfdb_validator import (
    validate_mfdb_database,
    mfdb_validator_validate_mfdb140_package,
)
from lib_bejson_Core_bejson_chunking import (
    bejson_core_chunking_create_chunked_105a,
    bejson_core_chunking_unchunk_chunked_105a,
    bejson_core_chunking_create_mfdb140_package,
    bejson_core_chunking_unchunk_mfdb140_package,
)
from lib_bejson_Core_bejson_state_management import BEJSONState
from lib_bejson_Core_bejson_provider import BEJSONProvider


class TestPure105Ecosystem(unittest.TestCase):
    def test_105_and_105a_roundtrip(self):
        d105 = bejson_core_create_105(
            "Sensor",
            [{"name": "id", "type": "string"}, {"name": "tags", "type": "array"}],
            [["S1", ["indoor"]]],
        )
        self.assertTrue(validate_bejson(d105).valid)

        d105a = bejson_core_create_105a(
            "Config",
            [{"name": "key", "type": "string"}, {"name": "enabled", "type": "boolean"}],
            [["mode", True]],
            Schema_Version="1.0.0",
        )
        self.assertTrue(validate_bejson(d105a).valid)

    def test_legacy_versions_rejected(self):
        for legacy in ("104", "104a", "104db", "105db", "104SF"):
            doc = {
                "Format": "BEJSON",
                "Format_Version": legacy,
                "Format_Creator": "Elton Boehnen",
                "Records_Type": ["Item"],
                "Fields": [],
                "Values": [],
            }
            self.assertFalse(validate_bejson(doc).valid, f"{legacy} must be rejected")

    def test_105sf_fk_cascade_and_state_provider(self):
        doc = sf_core_create_document({
            "Department": [sf_core_define_field("dept_name", "string")],
            "Employee": [
                sf_core_define_field("emp_name", "string"),
                sf_core_define_field("dept_fk", "string", fk_target_entity="Department", fk_on_delete="cascade"),
            ],
        })
        dept_id = sf_core_add_record(doc, "Department", {"dept_name": "Engineering"})
        sf_core_add_record(doc, "Employee", {"emp_name": "Alice", "dept_fk": dept_id})
        self.assertTrue(validate_sf_document(doc, persisted=False, strict_fk=True).valid)

        sf_core_delete_record(doc, "Department", dept_id)
        self.assertEqual(len(doc["Values_Department"]), 0)
        self.assertEqual(len(doc["Values_Employee"]), 0)

        st = BEJSONState(initial_state={"x": 1})
        st.set("x", 2)
        self.assertTrue(st.undo())
        self.assertEqual(st.get("x"), 1)
        self.assertTrue(validate_bejson(st.export_bejson()).valid)
        self.assertTrue(validate_bejson(BEJSONProvider.get_paths_schema()).valid)
        self.assertTrue(validate_bejson(BEJSONProvider.get_index_schema()).valid)

    def test_mfdb_140_and_mfdb140_archive(self):
        with tempfile.TemporaryDirectory() as td:
            db_dir = os.path.join(td, "orgdb")
            mpath = mfdb_core_create_database(db_dir, "OrgDB", [
                {"name": "Department", "fields": [{"name": "dept_name", "type": "string"}]},
                {"name": "Employee", "fields": [
                    {"name": "emp_name", "type": "string"},
                    {"name": "dept_fk", "type": "string", "fk_target_entity": "Department", "fk_on_delete": "restrict"},
                ]},
            ])
            self.assertTrue(mpath.endswith("105a.mfdb.bejson"))
            mfdb_core_enable_ref_integrity(mpath)
            dept_doc = mfdb_core_add_entity_record_105(mpath, "Department", ["Core"])
            dept_id = dept_doc["Values"][-1][0]
            mfdb_core_add_entity_record_105(mpath, "Employee", ["Elton", dept_id])
            self.assertTrue(validate_mfdb_database(mpath, strict_fk=True).valid)

            # Chunked-105a general chunk
            c105a = bejson_core_chunking_create_chunked_105a(db_dir, version="1.0")
            self.assertEqual(c105a["Format_Version"], "105a")
            self.assertEqual(c105a["Schema_Name"], "Chunked-105a")
            self.assertEqual(c105a["Records_Type"], ["105_Chunk"])
            self.assertTrue(validate_bejson(c105a).valid)

            # Official mfdb140 archive
            pkg = bejson_core_chunking_create_mfdb140_package(db_dir, "OrgDB")
            self.assertEqual(pkg["Format_Version"], "105a")
            self.assertEqual(pkg["Schema_Name"], "mfdb140")
            self.assertEqual(pkg["Schema_Version"], "1.40")
            self.assertEqual(pkg["MFDB_Version"], "1.40")
            self.assertEqual(pkg["Records_Type"], ["mfdb140"])
            self.assertEqual(pkg["Package_Format"], "MFDB-Chunked-105a")
            self.assertTrue(validate_bejson(pkg).valid)
            self.assertTrue(mfdb_validator_validate_mfdb140_package(pkg)["valid"])

            out_dir = os.path.join(td, "restored")
            count, _ = bejson_core_chunking_unchunk_mfdb140_package(pkg, out_dir)
            self.assertEqual(count, 3)
            self.assertTrue(validate_mfdb_database(os.path.join(out_dir, "105a.mfdb.bejson"), strict_fk=True).valid)

    def test_repo_master_mfdb_and_project_file(self):
        if not (
            (REPO_ROOT / "Lib_PY" / "Core").is_dir()
            and (REPO_ROOT / "BEJSON" / "105a.mfdb.bejson").is_file()
        ):
            self.skipTest("Central libraries_105 master MFDB check; skipped in vendored consumer tree")
        self.assertTrue(validate_bejson(str(REPO_ROOT / "bejson_project.json"), is_file=True).valid)
        self.assertTrue(validate_mfdb_database(str(REPO_ROOT / "BEJSON/105a.mfdb.bejson"), strict_fk=True).valid)


if __name__ == "__main__":
    unittest.main()

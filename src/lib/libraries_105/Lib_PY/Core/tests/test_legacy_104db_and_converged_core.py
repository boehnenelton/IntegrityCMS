#!/usr/bin/env python3
"""
Tests for:
  1. Official BEJSON Core convergence (105, 105a, 105SF in bejson_core + bejson_validator)
  2. Legacy 104db CRUD & validation in lib_bejson_Core_legacy_core + lib_bejson_Core_legacy_validator
  3. Legacy Nested BEJSON validation & core in legacy modules
  4. Strict removal of legacy standalone modules (no compatibility shims)
"""
from __future__ import annotations

import importlib
import os
import sys
import tempfile
import unittest
import warnings
from pathlib import Path

CORE_DIR = Path(__file__).resolve().parent.parent
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

from lib_bejson_Core_bejson_core import (
    bejson_core_create_105,
    bejson_core_create_105a,
    bejson_core_create_105sf,
    bejson_core_get_field_map,
    sf_core_add_record,
    sf_core_create_document,
    sf_core_define_field,
    sf_core_get_records,
)
from lib_bejson_Core_bejson_validator import (
    validate_bejson,
    validate_sf_document,
)
from lib_bejson_Core_legacy_core import (
    LegacyCoreError,
    bejson_nesting_scan,
    legacy_104db_add_record,
    legacy_104db_create,
    legacy_104db_delete_record,
    legacy_104db_deprecation_notice,
    legacy_104db_get_field_map,
    legacy_104db_get_records,
    legacy_104db_load_file,
    legacy_104db_save_file,
    legacy_104db_update_record,
)
from lib_bejson_Core_legacy_validator import (
    LEGACY_104DB_DEPRECATION_NOTICE,
    LegacyValidationError,
    validate_104db,
    validate_104db_file,
    validate_104db_string,
    validate_nested_cell,
)


class TestOfficialCoreConvergence(unittest.TestCase):
    def test_no_legacy_shim_or_removed_modules_exist(self):
        for removed in (
            "lib_bejson_Core_sf_core",
            "lib_bejson_Core_sf_validator",
            "lib_bejson_Core_bejson_core_nesting",
            "lib_bejson_Core_legacy_compatibility",
        ):
            with self.assertRaises(ModuleNotFoundError):
                importlib.import_module(removed)

    def test_official_core_supports_105_105a_105sf(self):
        d105 = bejson_core_create_105("Note", [{"name": "title", "type": "string"}])
        self.assertTrue(validate_bejson(d105).valid)

        d105a = bejson_core_create_105a("Note", [{"name": "title", "type": "string"}])
        self.assertTrue(validate_bejson(d105a).valid)

        dsf = bejson_core_create_105sf({
            "Team": [sf_core_define_field("name", "string")],
            "Member": [
                sf_core_define_field("handle", "string"),
                sf_core_define_field("team_fk", "string", fk_target_entity="Team", fk_on_delete="cascade"),
            ],
        })
        team_id = sf_core_add_record(dsf, "Team", {"name": "Core"})
        sf_core_add_record(dsf, "Member", {"handle": "alice", "team_fk": team_id})

        self.assertTrue(validate_bejson(dsf).valid)
        self.assertTrue(validate_sf_document(dsf).valid)
        fmap = bejson_core_get_field_map(dsf)
        self.assertIn("Team", fmap["by_entity"])
        self.assertEqual(len(sf_core_get_records(dsf, "Member")), 1)


class TestLegacy104dbAndNesting(unittest.TestCase):
    def test_104db_deprecation_notice_and_warning(self):
        self.assertIn("DEPRECATED", legacy_104db_deprecation_notice())
        self.assertIn("105SF", LEGACY_104DB_DEPRECATION_NOTICE)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            doc = legacy_104db_create({
                "User": [{"name": "username", "type": "string"}, {"name": "age", "type": "integer"}],
                "Post": [{"name": "title", "type": "string"}, {"name": "published", "type": "boolean"}],
            })
            self.assertTrue(any(issubclass(w.category, DeprecationWarning) for w in caught))
        res = validate_104db(doc, emit_deprecation_warning=False)
        self.assertTrue(res.valid, res.errors)

    def test_104db_crud_null_padding_and_disk_roundtrip(self):
        doc = legacy_104db_create(
            {
                "User": [{"name": "username", "type": "string"}, {"name": "age", "type": "integer"}],
                "Post": [{"name": "title", "type": "string"}, {"name": "published", "type": "boolean"}],
            },
            emit_deprecation_warning=False,
        )
        u_row = legacy_104db_add_record(doc, "User", {"username": "elton", "age": 35})
        p_row = legacy_104db_add_record(doc, "Post", {"title": "Hello 104db", "published": True})

        # Verify null-padding on foreign columns
        self.assertEqual(u_row, ["User", "elton", 35, None, None])
        self.assertEqual(p_row, ["Post", None, None, "Hello 104db", True])

        # Verify field map and reads
        self.assertEqual(legacy_104db_get_field_map(doc, "User"), {"username": 1, "age": 2})
        self.assertEqual(legacy_104db_get_records(doc, "User"), [{"username": "elton", "age": 35}])
        self.assertEqual(legacy_104db_get_records(doc, "Post"), [{"title": "Hello 104db", "published": True}])

        # Verify update and strict type rejection (bool is not integer)
        legacy_104db_update_record(doc, 0, {"age": 36})
        self.assertEqual(doc["Values"][0][2], 36)
        with self.assertRaises(LegacyCoreError):
            legacy_104db_add_record(doc, "User", {"username": "bad", "age": True})

        # Save & reload round-trip
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "legacy.104db.bejson"
            legacy_104db_save_file(fp, doc, emit_deprecation_warning=False)
            self.assertTrue(validate_104db_file(fp, emit_deprecation_warning=False).valid)
            loaded = legacy_104db_load_file(fp, emit_deprecation_warning=False)
            self.assertEqual(loaded["Values"][0][2], 36)

        # Delete row
        removed = legacy_104db_delete_record(doc, 1)
        self.assertEqual(removed[0], "Post")
        self.assertEqual(len(doc["Values"]), 1)

    def test_104db_validator_catches_corruption(self):
        doc = legacy_104db_create(
            {
                "User": [{"name": "username", "type": "string"}],
                "Post": [{"name": "title", "type": "string"}],
            },
            emit_deprecation_warning=False,
        )
        legacy_104db_add_record(doc, "User", {"username": "ok"})
        # Corrupt null-padding (put string into Post's column on a User row)
        doc["Values"][0][2] = "LEAKED"
        res = validate_104db(doc, emit_deprecation_warning=False)
        self.assertFalse(res.valid)
        self.assertTrue(any("Null-padding violation" in e for e in res.errors))

        # Corrupt Fields[0]
        doc["Values"][0][2] = None
        doc["Fields"][0]["name"] = "WrongCol"
        res2 = validate_104db(doc, emit_deprecation_warning=False)
        self.assertFalse(res2.valid)

        # Invalid JSON string
        self.assertFalse(validate_104db_string("{not json", emit_deprecation_warning=False).valid)

    def test_legacy_nested_cell_validation(self):
        inner = bejson_core_create_105("Inner", [{"name": "k", "type": "string"}])
        import json
        res = validate_nested_cell(json.dumps(inner))
        self.assertTrue(res.valid, res.errors)
        bad = validate_nested_cell("not-json")
        self.assertFalse(bad.valid)


if __name__ == "__main__":
    unittest.main()

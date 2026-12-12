import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

CORE_DIR = Path(__file__).resolve().parents[1]
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

import lib_bejson_Core_mfdb_core as mfdb_core
from lib_bejson_Core_mfdb_core import (
    MFDBCoreError,
    mfdb_core_add_entity_record_105,
    mfdb_core_create_database,
    mfdb_core_enable_ref_integrity,
    mfdb_core_get_entity_doc,
    mfdb_core_update_entity_record_batch_105,
)


class TestMFDBBatchUpdate105(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        entities = [
            {
                "name": "Category",
                "fields": [{"name": "cat_name", "type": "string"}],
            },
            {
                "name": "Article",
                "fields": [
                    {"name": "art_title", "type": "string"},
                    {"name": "art_slug", "type": "string"},
                    {
                        "name": "art_cat_fk",
                        "type": "string",
                        "fk_target_entity": "Category",
                        "fk_on_delete": "restrict",
                    },
                ],
            },
        ]
        self.manifest = mfdb_core_create_database(
            root_dir=str(self.root),
            db_name="batch_test",
            entities=entities,
            mfdb_version="1.40",
        )
        mfdb_core_enable_ref_integrity(self.manifest)
        cat_doc = mfdb_core_add_entity_record_105(self.manifest, "Category", ["Tech"])
        self.cat_uuid = cat_doc["Values"][-1][0]
        art_doc = mfdb_core_add_entity_record_105(self.manifest, "Article", ["Initial", "init", self.cat_uuid])
        self.art_uuid = art_doc["Values"][-1][0]

    def tearDown(self):
        self._tmp.cleanup()

    def test_batch_update_single_flush_and_zero_torn_writes_on_fk_error(self):
        with mock.patch.object(mfdb_core, "_write_entity_doc", wraps=mfdb_core._write_entity_doc) as spy:
            mfdb_core_update_entity_record_batch_105(
                self.manifest,
                "Article",
                self.art_uuid,
                {"art_title": "Updated", "art_slug": "updated-slug"},
            )
            self.assertEqual(spy.call_count, 1)

        with self.assertRaises(MFDBCoreError):
            mfdb_core_update_entity_record_batch_105(
                self.manifest,
                "Article",
                self.art_uuid,
                {"art_title": "TornTitle", "art_cat_fk": "00000000-0000-4000-8000-000000000099"},
            )

        doc = mfdb_core_get_entity_doc(self.manifest, "Article")
        row = doc["Values"][0]
        self.assertEqual(row[1], "Updated")
        self.assertEqual(row[2], "updated-slug")
        self.assertEqual(row[3], self.cat_uuid)


if __name__ == "__main__":
    unittest.main()

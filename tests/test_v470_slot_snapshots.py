"""
V470 / PKG137 Verification Suite: One-Click Per-Slot MFDB Snapshot Backup & Validated Restore (R-12).
Verifies CLI_Chunker_105 Chunked-105a (.105a.bejson) schema parity, binary base64 encoding,
SHA-256 hash integrity, ZIP snapshot parity, Zip-Slip/symlink/tamper rejection, and Admin UI routes.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from PIL import Image

from src.infra.inf_db_105 import DB105Gateway
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms, factory_reset
from src.services.svc_media import MediaService
from src.services.svc_snapshot import (
    CHUNK_RECORD_TYPE_105,
    CHUNKED_105_FIELD_SPECS,
    create_slot_snapshot_chunked_105,
    create_slot_snapshot_zip,
    _extract_zip_entries,
    restore_slot_snapshot,
)
from src.web.app import create_app
from tests._test_env_guard import scrub_admin_token_env


class TestV470SlotSnapshots(unittest.TestCase):
    def setUp(self) -> None:
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmpdir = tempfile.TemporaryDirectory()
        self.work_root = Path(self.tmpdir.name)
        shutil.copytree(self.project_root / "resources", self.work_root / "resources")
        self.paths = CMSPaths.from_root(self.work_root)
        bootstrap_cms(self.paths, force_recreate=True)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _seed_sample_slot_content(self) -> None:
        crud = EntityCRUDService(self.paths)
        crud.create_record(
            "PageRecord",
            {
                "page_title": "Snapshot Sentinel Page",
                "page_slug": "snapshot-sentinel-page",
                "page_status": "published",
            },
        )
        crud.create_record(
            "BulletinRecord",
            {
                "bulletin_title": "Snapshot Bulletin",
                "bulletin_slug": "snapshot-bulletin",
                "bulletin_body": "Short news item for snapshot round-trip.",
                "bulletin_status": "published",
            },
        )
        icon_buf = io.BytesIO()
        Image.new("RGBA", (32, 32), color=(222, 38, 38, 255)).save(icon_buf, format="PNG")
        MediaService(self.paths).set_site_favicon("snap.png", icon_buf.getvalue())

    def test_chunked_105a_schema_matches_cli_chunker_105_and_roundtrips(self) -> None:
        self._seed_sample_slot_content()
        doc = create_slot_snapshot_chunked_105(self.paths, include_binary=True)

        self.assertEqual(doc["Format"], "BEJSON")
        self.assertEqual(doc["Format_Version"], "105a")
        self.assertEqual(doc["Records_Type"], [CHUNK_RECORD_TYPE_105])
        self.assertEqual(doc["Schema_Name"], "Chunked-105a")
        self.assertEqual(doc["Schema_Version"], "1.0.5")

        field_pairs = [(fld["name"], fld["type"]) for fld in doc["Fields"]]
        self.assertEqual(field_pairs, CHUNKED_105_FIELD_SPECS)
        self.assertTrue(all(fld.get("field_uuid") for fld in doc["Fields"]))
        self.assertGreater(len(doc["Values"]), 5)

        rel_paths = [row[6] for row in doc["Values"]]
        self.assertIn("site_master/105a.mfdb.bejson", rel_paths)
        binary_rows = [row for row in doc["Values"] if row[7] is True]
        self.assertGreater(len(binary_rows), 0)
        for row in binary_rows:
            decoded = base64.b64decode(row[3], validate=True)
            self.assertEqual(hashlib.sha256(decoded).hexdigest(), row[5])

        snapshot_bytes = json.dumps(doc, indent=2).encode("utf-8")

        # Wipe slot via factory reset, verify sample content gone, then restore snapshot
        factory_reset(self.paths)
        crud_after_reset = EntityCRUDService(self.paths)
        self.assertEqual(
            [row for row in crud_after_reset.list_records("PageRecord") if row.get("page_slug") == "snapshot-sentinel-page"],
            [],
        )

        res = restore_slot_snapshot(self.paths, snapshot_bytes, "slot_snapshot.105a.bejson")
        self.assertTrue(res["ok"])
        self.assertEqual(res["format"], "105a")
        self.assertEqual(res["verify_errors"], [])
        self.assertGreater(res["files_restored"], 5)

        crud_restored = EntityCRUDService(self.paths)
        pages = [row for row in crud_restored.list_records("PageRecord") if row.get("page_slug") == "snapshot-sentinel-page"]
        bulletins = [row for row in crud_restored.list_records("BulletinRecord") if row.get("bulletin_slug") == "snapshot-bulletin"]
        self.assertEqual(len(pages), 1)
        self.assertEqual(len(bulletins), 1)
        self.assertIsNotNone(MediaService(self.paths).get_site_favicon())
        self.assertEqual(DB105Gateway(self.paths).deep_verify(), [])

    def test_zip_snapshot_export_and_restore_roundtrip(self) -> None:
        self._seed_sample_slot_content()
        zip_out = self.work_root / "slot_backup.zip"
        meta = create_slot_snapshot_zip(self.paths, zip_out)
        self.assertTrue(meta["ok"])
        self.assertTrue(zip_out.is_file())
        raw_zip = zip_out.read_bytes()

        factory_reset(self.paths)
        res = restore_slot_snapshot(self.paths, raw_zip, "slot_backup.zip")
        self.assertTrue(res["ok"])
        self.assertEqual(res["format"], "zip")
        pages = [
            row
            for row in EntityCRUDService(self.paths).list_records("PageRecord")
            if row.get("page_slug") == "snapshot-sentinel-page"
        ]
        self.assertEqual(len(pages), 1)

    def test_adversarial_snapshots_rejected_without_touching_live_slot(self) -> None:
        self._seed_sample_slot_content()
        doc = create_slot_snapshot_chunked_105(self.paths, include_binary=True)

        # 1. Tampered SHA-256 hash rejected
        tampered = json.loads(json.dumps(doc))
        tampered["Values"][0][5] = "0" * 64
        with self.assertRaises(ValueError):
            restore_slot_snapshot(self.paths, json.dumps(tampered).encode("utf-8"), "tampered.105a.bejson")

        # 2. Path traversal in BEJSON snapshot rejected
        traversal = json.loads(json.dumps(doc))
        traversal["Values"][0][6] = "site_master/../../evil.txt"
        with self.assertRaises(ValueError):
            restore_slot_snapshot(self.paths, json.dumps(traversal).encode("utf-8"), "traversal.105a.bejson")

        # 3. Symlink entry in ZIP rejected
        sym_buf = io.BytesIO()
        with zipfile.ZipFile(sym_buf, "w") as archive:
            info = zipfile.ZipInfo("site_master/link.txt")
            info.external_attr = (0o120777 << 16)
            archive.writestr(info, "/etc/passwd")
        with self.assertRaises(ValueError):
            restore_slot_snapshot(self.paths, sym_buf.getvalue(), "symlink.zip")

        # 4. Missing MFDB manifest rejected
        empty_zip = io.BytesIO()
        with zipfile.ZipFile(empty_zip, "w") as archive:
            archive.writestr("assets/readme.txt", "hello")
        with self.assertRaises(ValueError):
            restore_slot_snapshot(self.paths, empty_zip.getvalue(), "no_manifest.zip")

        # Live slot content must remain untouched after all rejected restores
        pages = [
            row
            for row in EntityCRUDService(self.paths).list_records("PageRecord")
            if row.get("page_slug") == "snapshot-sentinel-page"
        ]
        self.assertEqual(len(pages), 1)

    def test_admin_system_snapshot_download_and_restore_routes(self) -> None:
        scrub_admin_token_env(self)
        app = create_app(self.paths)
        app.config["TESTING"] = True
        client = app.test_client()
        sys_html = client.get("/system?tab=snapshots").get_data(as_text=True)
        self.assertIn("/system/snapshot/download", sys_html)
        self.assertIn("/system/snapshot/restore", sys_html)

        with client.session_transaction() as sess:
            csrf_tok = sess.get("_cms_csrf_token", "")
        headers = {"Origin": "http://localhost", "X-CSRF-Token": csrf_tok}

        with client.post("/system/snapshot/download", data={"format": "bejson"}, headers=headers) as dl_resp:
            self.assertEqual(dl_resp.status_code, 200)
            snap_bytes = dl_resp.data
        parsed = json.loads(snap_bytes.decode("utf-8"))
        self.assertEqual(parsed["Schema_Name"], "Chunked-105a")

        with client.post("/system/snapshot/download", data={"format": "zip"}, headers=headers) as zip_resp:
            self.assertEqual(zip_resp.status_code, 200)
            self.assertEqual(zip_resp.data[:4], b"PK\x03\x04")

        # Restore without typed slot confirmation must be rejected (400 / flash redirect)
        bad_resp = client.post(
            "/system/snapshot/restore",
            data={
                "confirm_slot_key": "wrong_slot",
                "confirm_restore": "yes",
                "snapshot_file": (io.BytesIO(snap_bytes), "snap.105a.bejson"),
            },
            headers=headers,
            content_type="multipart/form-data",
        )
        self.assertEqual(bad_resp.status_code, 302)
        with client.session_transaction() as sess:
            self.assertEqual(sess.get("_cms_flash", {}).get("level"), "err")

        # Restore with valid confirmation succeeds
        active_slot = app.config["CMS_PATHS"].site_key
        ok_resp = client.post(
            "/system/snapshot/restore",
            data={
                "confirm_slot_key": active_slot,
                "confirm_restore": "yes",
                "snapshot_file": (io.BytesIO(snap_bytes), "snap.105a.bejson"),
            },
            headers=headers,
            content_type="multipart/form-data",
        )
        self.assertEqual(ok_resp.status_code, 302)
        self.assertNotIn("level=err", ok_resp.headers.get("Location", ""))


    def test_ea01_ea04_zip_bomb_stream_cap_and_same_second_back_to_back_restores(self) -> None:
        self._seed_sample_slot_content()
        # EA-01: actual decompressed bytes exceed custom max_bytes cap even for a valid ZIP
        big_zip = io.BytesIO()
        with zipfile.ZipFile(big_zip, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("assets/big.txt", "A" * 4096)
        with self.assertRaises(ValueError):
            _extract_zip_entries(big_zip.getvalue(), max_bytes=512)

        # EA-04: two restores in the same second must not collide on backup_root
        doc = create_slot_snapshot_chunked_105(self.paths, include_binary=True)
        snap_bytes = json.dumps(doc).encode("utf-8")
        res1 = restore_slot_snapshot(self.paths, snap_bytes, "snap1.105a.bejson")
        res2 = restore_slot_snapshot(self.paths, snap_bytes, "snap2.105a.bejson")
        self.assertTrue(res1["ok"] and res2["ok"])
        self.assertNotEqual(res1["backup_dir"], res2["backup_dir"])

if __name__ == "__main__":
    unittest.main()

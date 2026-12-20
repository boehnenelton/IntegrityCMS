"""
V493 / PKG160 Regression Tests:
Dead Code & Redundancy, Concurrency & Locking, and Performance & I/O Audit Remediations.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from src.domain.dom_security import sanitize_filename_stem
from src.infra.inf_db_105 import DB105Gateway
from src.infra.inf_paths import CMSPaths
from src.services.svc_build_assets import write_build_hash_digest
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import (
    _evict_stale_lock_if_unchanged,
    bootstrap_cms,
)
from src.services.svc_media import MediaService
from src.services.svc_preview_server import PreviewServerManager
from src.web import ui_components
from src.web.app import create_app


class TestV493AuditRemediation(unittest.TestCase):
    """Verify all V493 audit remediations remain enforced."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.paths = CMSPaths(self.root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # ── Audit #17: Dead Code, Bloat & Redundancy ────────────────────────────

    def test_dead_symbols_and_legacy_schemas_removed(self) -> None:
        self.assertFalse(hasattr(ui_components, "render_card"))
        self.assertFalse(hasattr(CMSPaths, "mfdb_root"))

        repo_root = Path(__file__).resolve().parent.parent
        for bp_name in ("editorial", "documentation", "portfolio", "video_hub"):
            bp_dir = repo_root / "blueprints" / bp_name
            self.assertFalse((bp_dir / "schemas").exists(), f"Legacy schemas dir should be removed: {bp_name}")
            self.assertTrue((bp_dir / "blueprint_manifest.bejson").is_file())

    def test_sanitize_filename_stem_helper(self) -> None:
        self.assertEqual(sanitize_filename_stem("Hero Banner (Final)!.png"), "Hero_Banner_Final_.png")
        self.assertEqual(sanitize_filename_stem("///...", fallback="fallback_name"), "fallback_name")
        long_stem = sanitize_filename_stem("a" * 120, max_len=40)
        self.assertEqual(len(long_stem), 40)

    # ── Audit #08: Concurrency, Locking & Race Conditions ───────────────────

    def test_cross_instance_same_thread_write_lock_reentrant(self) -> None:
        gw_outer = DB105Gateway(self.paths)
        gw_inner = DB105Gateway(self.paths)
        entered_inner = False
        with gw_outer.write_lock():
            with gw_inner.write_lock():
                entered_inner = True
        self.assertTrue(entered_inner)

    def test_stale_lock_eviction_verifies_inode(self) -> None:
        lock_file = self.root / "test_op.lock"
        lock_file.write_text('{"pid": 999999}', encoding="utf-8")
        orig_stat = os.stat(lock_file)

        # Simulate another process replacing the lock file with a new inode
        replacement = self.root / "test_op.lock.new"
        replacement.write_text('{"pid": 12345}', encoding="utf-8")
        os.replace(replacement, lock_file)
        new_stat = os.stat(lock_file)

        if new_stat.st_ino != orig_stat.st_ino:
            evicted = _evict_stale_lock_if_unchanged(lock_file, orig_stat.st_dev, orig_stat.st_ino)
            self.assertFalse(evicted)
            self.assertTrue(lock_file.exists())

        evicted_same = _evict_stale_lock_if_unchanged(lock_file, new_stat.st_dev, new_stat.st_ino)
        self.assertTrue(evicted_same)
        self.assertFalse(lock_file.exists())

    def test_preview_server_manager_rebind_updates_paths(self) -> None:
        manager = PreviewServerManager(self.paths)
        alt_root = self.root / "alt_slot"
        alt_paths = CMSPaths(alt_root)
        manager.rebind(alt_paths)
        self.assertEqual(manager.paths.root, alt_root.resolve())

    def test_media_delete_preserves_file_when_referenced_by_another_record(self) -> None:
        media_svc = MediaService(self.paths)
        db = DB105Gateway(self.paths)
        shared_name = "shared_asset_test.png"
        asset_path = self.paths.assets_dir / shared_name
        asset_path.parent.mkdir(parents=True, exist_ok=True)
        asset_path.write_bytes(b"png-bytes")

        rec_one = db.add_record(
            "MediaAsset",
            {
                "asset_filename": shared_name,
                "asset_original_name": shared_name,
                "asset_mime_type": "image/png",
                "asset_file_size": 9,
                "asset_domain": "content",
                "asset_media_type": "image",
                "asset_role": "unassigned",
            },
        )
        rec_two = db.add_record(
            "MediaAsset",
            {
                "asset_filename": shared_name,
                "asset_original_name": shared_name,
                "asset_mime_type": "image/png",
                "asset_file_size": 9,
                "asset_domain": "content",
                "asset_media_type": "image",
                "asset_role": "unassigned",
            },
        )

        # Deleting the first record must keep the file on disk because rec_two still references it
        self.assertTrue(media_svc.delete_asset(rec_one["record_uuid"]))
        self.assertTrue(asset_path.exists())

        # Deleting the second record removes the last reference and unlinks the file
        self.assertTrue(media_svc.delete_asset(rec_two["record_uuid"]))
        self.assertFalse(asset_path.exists())

    # ── Performance & I/O Efficiency Audit ──────────────────────────────────

    def test_db105_batch_update_and_cache_invalidation(self) -> None:
        db = DB105Gateway(self.paths)
        first = db.add_record(
            "BulletinRecord",
            {
                "bulletin_slug": "b-one",
                "bulletin_title": "One",
                "bulletin_body": "First body",
                "bulletin_status": "published",
            },
        )
        second = db.add_record(
            "BulletinRecord",
            {
                "bulletin_slug": "b-two",
                "bulletin_title": "Two",
                "bulletin_body": "Second body",
                "bulletin_status": "published",
            },
        )

        # Warm cache & verify O(1) lookup
        fetched = db.get_record_by_uuid("BulletinRecord", first["record_uuid"])
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched["bulletin_title"], "One")

        # Batch update both records in a single write
        updated_count = db.batch_update_records(
            "BulletinRecord",
            {
                first["record_uuid"]: {"bulletin_status": "draft"},
                second["record_uuid"]: {"bulletin_status": "draft"},
            },
        )
        self.assertEqual(updated_count, 2)

        # Verify cache was invalidated and reflects new values
        refetched_one = db.get_record_by_uuid("BulletinRecord", first["record_uuid"])
        refetched_two = db.get_record_by_uuid("BulletinRecord", second["record_uuid"])
        self.assertEqual(refetched_one["bulletin_status"], "draft")
        self.assertEqual(refetched_two["bulletin_status"], "draft")

        # deep_verify_cached returns valid result on consecutive calls
        errs_first = db.deep_verify_cached()
        errs_second = db.deep_verify_cached()
        self.assertEqual(errs_first, [])
        self.assertEqual(errs_second, [])

    def test_chunked_build_hash_digest_accuracy(self) -> None:
        dist_dir = self.root / "dist_stream_test"
        dist_dir.mkdir(parents=True, exist_ok=True)
        payload = b"0123456789abcdef" * 10000  # 160 KiB (> 64 KiB chunk size)
        target_file = dist_dir / "large.html"
        target_file.write_bytes(payload)

        log_lines: list[str] = []
        digest_one = write_build_hash_digest(dist_dir, log_lines, lambda lines, msg: lines.append(msg))
        self.assertEqual(len(digest_one), 64)
        self.assertTrue((dist_dir / ".build_hash.sha256").is_file())
        target_file.write_bytes(payload + b"extra")
        digest_two = write_build_hash_digest(dist_dir, log_lines, lambda lines, msg: lines.append(msg))
        self.assertNotEqual(digest_one, digest_two)

    def test_admin_list_pagination_helpers_and_routes(self) -> None:
        sliced, page_num, total_pages, total_items = ui_components.paginate_items(list(range(12)), page=2, per_page=5)
        self.assertEqual(sliced, [5, 6, 7, 8, 9])
        self.assertEqual((page_num, total_pages, total_items), (2, 3, 12))
        bar_html = ui_components.render_pagination_bar("/bulletins", 2, 3, 12)
        self.assertIn("Page 2 / 3 (12 total)", bar_html)
        self.assertIn("/bulletins?page=1", bar_html)
        self.assertIn("/bulletins?page=3", bar_html)

        crud = EntityCRUDService(self.paths)
        for idx in range(5):
            crud.create_record(
                "BulletinRecord",
                {
                    "bulletin_slug": f"bul-{idx}",
                    "bulletin_title": f"Bulletin {idx}",
                    "bulletin_body": f"Body {idx}",
                    "bulletin_status": "published",
                },
            )
            crud.create_record(
                "ExternalMedia",
                {
                    "extmedia_slug": f"vid-{idx}",
                    "extmedia_title": f"Video {idx}",
                    "extmedia_type": "youtube",
                    "extmedia_url": f"https://www.youtube-nocookie.com/embed/vid{idx}",
                    "extmedia_duration_sec": 60,
                    "extmedia_duration_formatted": "01:00",
                },
            )

        app = create_app(self.paths)
        client = app.test_client()
        resp_bul = client.get("/bulletins?page=2&per_page=2")
        self.assertEqual(resp_bul.status_code, 200)
        self.assertIn(b"Page 2 / 3 (5 total)", resp_bul.data)

        resp_vid = client.get("/videos?page=2&per_page=2")
        self.assertEqual(resp_vid.status_code, 200)
        self.assertIn(b"Page 2 / 3 (5 total)", resp_vid.data)


if __name__ == "__main__":
    unittest.main()

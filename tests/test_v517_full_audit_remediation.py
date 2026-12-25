# Domains: [global, python, data_bejson, branding, libraries_105]
"""
V517 / PKG185 Full Audit Remediation Regression Suite:
- H-01: _ImgBBOnlyRedirectHandler blocks cross-host/non-HTTPS redirects before dispatch; bounded HTTPError read.
- H-02: write_lock() across svc_gallery & svc_videos, update_image_metadata() project FK check,
        delete_video() reference cleanup, and delete_playlist() cross-taxonomy image-album guard.
- E-01: ImageGalleryService.get_album(), _unique_album_slug(), and delete_image() avoid full list_images() hydration
        and double album sidecar reads.
- E-02: _build_multipart_form_body() avoids percent-encoding expansion on base64 payloads.
- E-03: StaticSiteBuilder Stage 5 skips rewriting unchanged HTML pages via SHA-256 on incremental builds.
- B-01: All 5 blueprints/*/blueprint_manifest.bejson files conform to BEJSON 105a tabular structure.
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_gallery import ImageGalleryService
from src.services.svc_imgbb import _ImgBBOnlyRedirectHandler, _build_multipart_form_body
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from src.services.svc_videos import VideoHubService

UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


class TestV517FullAuditRemediation(unittest.TestCase):
    def setUp(self) -> None:
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmpdir = tempfile.TemporaryDirectory()
        self.work_root = Path(self.tmpdir.name)
        shutil.copytree(self.project_root / "resources", self.work_root / "resources")
        self.paths = CMSPaths.from_root(self.work_root)
        bootstrap_cms(self.paths, force_recreate=True)
        self.crud = EntityCRUDService(self.paths)
        self.gallery = ImageGalleryService(self.paths)
        self.videos = VideoHubService(self.paths)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_h01_imgbb_redirect_handler_blocks_cross_host_and_http_downgrade(self) -> None:
        handler = _ImgBBOnlyRedirectHandler()
        dummy_req = urllib.request.Request("https://api.imgbb.com/1/upload", method="POST")
        with self.assertRaises(urllib.error.HTTPError):
            handler.redirect_request(dummy_req, None, 307, "Temporary Redirect", {}, "https://evil.example/steal")
        with self.assertRaises(urllib.error.HTTPError):
            handler.redirect_request(dummy_req, None, 308, "Permanent Redirect", {}, "http://api.imgbb.com/1/upload")

    def test_e02_imgbb_multipart_avoids_percent_encoding_base64(self) -> None:
        b64_sample = "abc+def/ghi=="
        body, content_type = _build_multipart_form_body({"key": "k1", "image": b64_sample})
        self.assertIn("multipart/form-data; boundary=", content_type)
        self.assertIn(b64_sample.encode("ascii"), body)
        self.assertNotIn(b"%2B", body)
        self.assertNotIn(b"%2F", body)

    def test_h02_gallery_fk_validation_and_video_cleanup_and_cross_taxonomy_guard(self) -> None:
        img = self.gallery.import_external_image_and_track("https://i.ibb.co/v517/sample.png", caption="Sample")
        with self.assertRaises(ValueError):
            self.gallery.update_image_metadata(img["record_uuid"], {"project_uuid": "non-existent-project-uuid"})

        album = self.gallery.create_album({"album_title": "Protected Album"}, existing_asset_uuids=[img["record_uuid"]])
        # VideoHubService.delete_playlist must refuse deleting an Image Gallery album
        self.assertFalse(self.videos.delete_playlist(album["record_uuid"]))
        self.assertIsNotNone(self.gallery.get_album(album["record_uuid"]))

        # Video deletion must clean up editorial featured video map, hero pin, and video playlist references
        vid = self.videos.create_video(
            {
                "extmedia_title": "Cleanup Video",
                "extmedia_type": "youtube",
                "extmedia_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            }
        )
        page = self.crud.create_record(
            "PageRecord",
            {"page_slug": "v517-post", "page_title": "V517 Post", "page_type": "blog", "page_status": "published"},
        )
        self.videos.set_editorial_featured_video(page["record_uuid"], vid["record_uuid"])
        self.videos.save_feed_settings(
            {"video_feed_public": "on", "video_feed_hero_mode": "featured", "video_feed_featured_uuid": vid["record_uuid"]}
        )
        playlist = self.videos.create_playlist(
            {"playlist_title": "V517 Playlist", "playlist_extmedia_uuids": vid["record_uuid"]}
        )

        self.assertTrue(self.videos.delete_video(vid["record_uuid"]))
        self.assertEqual(self.videos.get_editorial_featured_video(page["record_uuid"]), "")
        self.assertEqual(self.videos.get_feed_settings()["video_feed_featured_uuid"], "")
        refreshed_pl = self.crud.get_record("MediaPlaylist", playlist["record_uuid"])
        self.assertEqual(json.loads(refreshed_pl["playlist_extmedia_uuids_json"]), [])

    def test_e01_get_album_and_unique_slug_do_not_call_list_images(self) -> None:
        img = self.gallery.import_external_image_and_track("https://i.ibb.co/v517/a.png", caption="A")
        album = self.gallery.create_album({"album_title": "Single Album"}, existing_asset_uuids=[img["record_uuid"]])

        with patch.object(self.gallery, "list_images", side_effect=AssertionError("list_images must not be called")):
            loaded = self.gallery.get_album(album["record_uuid"])
            self.assertIsNotNone(loaded)
            self.assertEqual(len(loaded["items"]), 1)
            next_slug = self.gallery._unique_album_slug("single-album")
            self.assertEqual(next_slug, "single-album-2")

    def test_e03_incremental_build_skips_unchanged_html_pages(self) -> None:
        builder = StaticSiteBuilder(self.paths)
        first = builder.build(clean=True)
        self.assertTrue(first["ok"])
        second = builder.build(clean=False)
        self.assertTrue(second["ok"])
        log_text = self.paths.build_log_path.read_text(encoding="utf-8")
        self.assertIn("unchanged skipped:", log_text)
        self.assertNotIn("unchanged skipped: 0)", log_text)

    def test_b01_all_blueprint_manifests_conform_to_bejson_105a(self) -> None:
        manifests = sorted((self.project_root / "blueprints").rglob("blueprint_manifest.bejson"))
        self.assertEqual(len(manifests), 5)
        for manifest_path in manifests:
            doc = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(doc.get("Format"), "BEJSON")
            self.assertEqual(doc.get("Format_Version"), "105a")
            self.assertEqual(doc.get("Format_Creator"), "Elton Boehnen")
            self.assertEqual(doc.get("Records_Type"), ["ArchetypeBlueprint"])
            fields = doc.get("Fields", [])
            values = doc.get("Values", [])
            self.assertGreaterEqual(len(fields), 3)
            self.assertGreaterEqual(len(values), 1)
            for field_def in fields:
                self.assertRegex(str(field_def.get("field_uuid", "")), UUID_RE)
            for row in values:
                self.assertEqual(len(row), len(fields) + 1)
                self.assertRegex(str(row[0]), UUID_RE)


if __name__ == "__main__":
    unittest.main()

# Domains: [global, python, data_bejson, branding, libraries_105]
"""
V515 / PKG183 End-to-End Follow-Through & Red-Team Cohesion Regression Gate:
- Admin CSP allows https: thumbnails for ImgBB & external previews
- Zero plaintext ImgBB API keys in SiteConfig (ENV:<VAR> pointer enforced)
- Portfolio banner & Editorial og:image emit clean https:// URLs for ImgBB assets (never assets/https://)
- blueprints/image_gallery/blueprint_manifest.bejson exists and matches default_archetype_rows()
- Image deletion strips dangling UUIDs from Image Albums
- Duplicate album slugs deduplicate cleanly
- ImgBB client rejects redirects away from api.imgbb.com
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.domain.dom_schema_105 import default_archetype_rows
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_gallery import ImageGalleryService
from src.services.svc_imgbb import resolve_imgbb_api_key, upload_bytes_to_imgbb
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app


class TestV515GalleryCohesionRedTeam(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "resources").symlink_to(Path(__file__).resolve().parents[1] / "resources")
        self.paths = CMSPaths(self.root)
        bootstrap_cms(self.paths)
        self.crud = EntityCRUDService(self.paths)
        self.gallery = ImageGalleryService(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_zero_plaintext_imgbb_key_in_site_config_and_resolver(self) -> None:
        with self.assertRaises(ValueError):
            self.gallery.save_gallery_settings(
                {"gallery_feed_public": "1", "imgbb_api_key_ref": "plaintext-api-key-12345"}
            )
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("IMGBB_API_KEY", None)
            resolved = resolve_imgbb_api_key({"imgbb_api_key_ref": "plaintext-api-key-12345"})
            self.assertEqual(resolved, "")

    def test_imgbb_client_rejects_unexpected_redirect_host(self) -> None:
        fake_resp = MagicMock()
        fake_resp.geturl.return_value = "http://127.0.0.1:8080/steal"
        fake_resp.read.return_value = b'{"success": true, "data": {"display_url": "https://i.ibb.co/x.png"}}'
        fake_resp.__enter__.return_value = fake_resp
        fake_resp.__exit__.return_value = False
        with patch("urllib.request.urlopen", return_value=fake_resp):
            with self.assertRaises(RuntimeError) as ctx:
                upload_bytes_to_imgbb(b"\x89PNG\r\n\x1a\n1234", api_key="key-test")
        self.assertIn("unexpected host", str(ctx.exception))

    def test_external_imgbb_project_banner_and_editorial_og_image_build_cleanly(self) -> None:
        self.crud.set_site_config("base_url", "https://example.org", group="site")
        img = self.gallery.import_external_image_and_track(
            "https://i.ibb.co/v515demo/banner.webp",
            caption="Demo Banner",
        )
        project = self.crud.create_record(
            "ProjectShowcase",
            {
                "project_slug": "v515-project",
                "project_title": "V515 Project",
                "project_sub": "External banner test",
                "project_status": "published",
            },
        )
        self.gallery.assign_image_to_project(img["record_uuid"], project["record_uuid"], slot="featured")

        post = self.crud.create_record(
            "PageRecord",
            {
                "page_slug": "v515-og-post",
                "page_title": "V515 OG Post",
                "page_type": "blog",
                "page_status": "published",
            },
        )
        self.crud.db.write_content_body(post["record_uuid"], "Testing external OG image.")
        self.gallery.assign_image_to_post(img["record_uuid"], post["record_uuid"], slot="og")

        builder = StaticSiteBuilder(self.paths)
        res = builder.build()
        self.assertTrue(res["ok"])

        proj_html = (self.paths.builds_dir / "projects" / "v515-project" / "index.html").read_text(encoding="utf-8")
        self.assertIn('src="https://i.ibb.co/v515demo/banner.webp"', proj_html)
        self.assertNotIn("assets/https://", proj_html)

        post_html = (
            self.paths.builds_dir / "blog" / "uncategorized" / "v515-og-post" / "index.html"
        ).read_text(encoding="utf-8")
        self.assertIn('<meta property="og:image" content="https://i.ibb.co/v515demo/banner.webp">', post_html)
        self.assertNotIn("assets/https://", post_html)

    def test_album_slug_dedup_and_delete_image_cleans_album_refs(self) -> None:
        img = self.gallery.import_external_image_and_track("https://i.ibb.co/v515/shot.png", caption="Shot 1")
        alb1 = self.gallery.create_album(
            {"album_title": "Release Shots"},
            existing_asset_uuids=[img["record_uuid"]],
        )
        alb2 = self.gallery.create_album({"album_title": "Release Shots"})
        self.assertEqual(alb1["playlist_slug"], "release-shots")
        self.assertEqual(alb2["playlist_slug"], "release-shots-2")

        self.assertTrue(self.gallery.delete_image(img["record_uuid"]))
        refreshed = self.gallery.get_album(alb1["record_uuid"])
        self.assertIsNotNone(refreshed)
        self.assertEqual(refreshed["asset_uuids"], [])

    def test_admin_csp_allows_https_images_and_blueprint_manifest_exists(self) -> None:
        app = create_app(self.paths)
        resp = app.test_client().get("/gallery-admin")
        self.assertEqual(resp.status_code, 200)
        csp = resp.headers.get("Content-Security-Policy", "")
        self.assertIn("img-src 'self' data: https:", csp)

        repo_root = Path(__file__).resolve().parents[1]
        gal_rows = [row for row in default_archetype_rows() if row["arch_id"] == "image_gallery"]
        self.assertEqual(len(gal_rows), 1)
        manifest_path = repo_root / gal_rows[0]["arch_manifest_path"]
        self.assertTrue(manifest_path.is_file(), f"Missing manifest: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest.get("Archetype_Id"), "image_gallery")


    def test_v516_author_avatar_and_ad_banner_external_urls_and_project_gallery(self) -> None:
        avatar_img = self.gallery.import_external_image_and_track(
            "https://i.ibb.co/v516/avatar.png",
            caption="Author Avatar",
        )
        ad_img = self.gallery.import_external_image_and_track(
            "https://i.ibb.co/v516/sponsor.webp",
            caption="Sponsor Banner",
        )
        gal_public = self.gallery.import_external_image_and_track(
            "https://i.ibb.co/v516/proj-shot.jpg",
            caption="Public Project Shot",
            visibility="public",
        )
        gal_private = self.gallery.import_external_image_and_track(
            "https://i.ibb.co/v516/proj-secret.jpg",
            caption="Private Project Shot",
            visibility="private",
        )

        author = self.crud.create_record(
            "AuthorProfile",
            {
                "author_display_name": "Elton Tester",
                "author_bio": "Testing external avatar.",
                "author_avatar_asset_fk": avatar_img["record_uuid"],
            },
        )
        self.crud.create_record(
            "AdUnit",
            {
                "ad_name": "External Sponsor",
                "ad_zone": "header",
                "ad_target_url": "https://example.org/sponsor",
                "ad_banner_asset_fk": ad_img["record_uuid"],
                "ad_active": True,
            },
        )
        project = self.crud.create_record(
            "ProjectShowcase",
            {
                "project_slug": "v516-gallery-proj",
                "project_title": "V516 Gallery Project",
                "project_sub": "Project gallery render verification",
                "project_status": "published",
            },
        )
        self.gallery.assign_image_to_project(gal_public["record_uuid"], project["record_uuid"], slot="gallery")
        self.gallery.assign_image_to_project(gal_private["record_uuid"], project["record_uuid"], slot="gallery")

        builder = StaticSiteBuilder(self.paths)
        res = builder.build()
        self.assertTrue(res["ok"])

        author_html = (self.paths.builds_dir / "author" / "elton-tester" / "index.html").read_text(encoding="utf-8")
        self.assertIn('src="https://i.ibb.co/v516/avatar.png"', author_html)
        self.assertNotIn("assets/https://", author_html)

        index_html = (self.paths.builds_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn('src="https://i.ibb.co/v516/sponsor.webp"', index_html)
        self.assertNotIn("assets/https://", index_html)

        proj_html = (self.paths.builds_dir / "projects" / "v516-gallery-proj" / "index.html").read_text(encoding="utf-8")
        self.assertIn("becss-project-gallery", proj_html)
        self.assertIn('src="https://i.ibb.co/v516/proj-shot.jpg"', proj_html)
        self.assertNotIn("proj-secret.jpg", proj_html)
        self.assertNotIn("assets/https://", proj_html)

if __name__ == "__main__":
    unittest.main()

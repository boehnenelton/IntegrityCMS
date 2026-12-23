"""V487 / PKG154 tests for #14 External Media & YouTube URL Registration (M-08)."""

from __future__ import annotations

import re
import shutil
import tempfile
import unittest
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_media import (
    MediaService,
    extract_youtube_video_id,
    is_external_media_url,
    normalize_external_media_url,
)
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app


class TestV487ExternalMediaRegistration(unittest.TestCase):
    """Verify external media URL & YouTube embed registration, security, dedup, UI, and static build."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)
        self.media_svc = MediaService(self.paths)
        self.crud = EntityCRUDService(self.paths)
        self.app = create_app(self.paths)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _get_csrf_token(self, path: str = "/media") -> str:
        resp = self.client.get(path)
        self.assertEqual(resp.status_code, 200)
        match = re.search(r'name="_csrf_token" value="([^"]+)"', resp.get_data(as_text=True))
        self.assertIsNotNone(match)
        return match.group(1)

    def test_youtube_url_extraction_and_normalization(self) -> None:
        sample_id = "dQw4w9WgXcQ"
        variants = (
            f"https://www.youtube.com/watch?v={sample_id}",
            f"https://youtu.be/{sample_id}?si=share123",
            f"https://www.youtube.com/embed/{sample_id}",
            f"https://www.youtube-nocookie.com/embed/{sample_id}",
            f"https://www.youtube.com/shorts/{sample_id}",
            f"https://m.youtube.com/live/{sample_id}",
        )
        for raw_url in variants:
            self.assertEqual(extract_youtube_video_id(raw_url), sample_id)
            canonical, mtype, mime, aspect = normalize_external_media_url(raw_url)
            self.assertEqual(canonical, f"https://www.youtube-nocookie.com/embed/{sample_id}")
            self.assertEqual(mtype, "youtube")
            self.assertEqual(mime, "text/html; profile=youtube-embed")
            self.assertEqual(aspect, "16:9")

        self.assertIsNone(extract_youtube_video_id("https://www.youtube.com/watch?v=short"))
        self.assertIsNone(extract_youtube_video_id("https://evil.example.org/watch?v=dQw4w9WgXcQ"))

    def test_security_rejects_unsafe_schemes_and_private_hosts(self) -> None:
        bad_urls = (
            "",
            "javascript:alert(1)",
            "data:text/html,<script>alert(1)</script>",
            "file:///etc/passwd",
            "ftp://example.org/video.mp4",
            "http://localhost/admin.png",
            "http://127.0.0.1:5000/secret.png",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.5/internal.webp",
            "http://[::1]/loopback.png",
            "http://mybox.local/private.jpg",
        )
        for bad_url in bad_urls:
            with self.assertRaises(ValueError, msg=f"Expected rejection for {bad_url!r}"):
                normalize_external_media_url(bad_url)

    def test_service_registration_dedup_orphan_audit_and_delete(self) -> None:
        first = self.media_svc.register_external_url(
            raw_url="https://youtu.be/dQw4w9WgXcQ",
            title="Demo Walkthrough",
            caption="Release overview video",
            domain="external",
            also_add_to_video_hub=True,
        )
        self.assertFalse(first["deduplicated"])
        self.assertTrue(first["video_hub_added"])
        asset = first["asset"]
        self.assertEqual(asset["asset_filename"], "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ")
        self.assertEqual(asset["asset_media_type"], "youtube")
        self.assertEqual(asset["asset_domain"], "external")
        self.assertEqual(asset["asset_file_size"], 0)
        self.assertTrue(is_external_media_url(asset["asset_filename"]))

        # Deduplication on equivalent YouTube URL in same domain
        dup = self.media_svc.register_external_url(
            raw_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            domain="external",
        )
        self.assertTrue(dup["deduplicated"])
        self.assertEqual(dup["asset"]["record_uuid"], asset["record_uuid"])

        # Video Hub entry created without duplicates
        ext_videos = self.crud.list_records("ExternalMedia")
        self.assertEqual(len(ext_videos), 1)
        self.assertEqual(ext_videos[0]["extmedia_url"], "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ")

        # Orphan audit must NOT flag external URL as missing disk file
        audit = self.media_svc.audit_orphan_assets()
        self.assertEqual(audit["missing_files"], [])

        # Delete removes DB record cleanly without raising confinement errors
        self.assertTrue(self.media_svc.delete_asset(asset["record_uuid"]))
        self.assertIsNone(self.crud.get_record("MediaAsset", asset["record_uuid"]))

    def test_admin_ui_register_url_csrf_and_static_build_external_image(self) -> None:
        # Missing CSRF rejected
        no_csrf = self.client.post(
            "/media/register-url",
            data={"external_url": "https://cdn.example.org/hero.webp"},
        )
        self.assertEqual(no_csrf.status_code, 403)

        token = self._get_csrf_token("/media")

        # Invalid URL redirects with error flash
        bad_resp = self.client.post(
            "/media/register-url",
            data={
                "_csrf_token": token,
                "external_url": "http://127.0.0.1/evil.png",
                "title": "Blocked",
            },
        )
        self.assertEqual(bad_resp.status_code, 302)
        with self.client.session_transaction() as sess:
            self.assertEqual(sess.get("_cms_flash", {}).get("level"), "err")

        # Register external image via UI
        ext_img_url = "https://cdn.example.org/photos/banner.webp"
        ok_resp = self.client.post(
            "/media/register-url",
            data={
                "_csrf_token": token,
                "external_url": ext_img_url,
                "title": "CDN Banner",
                "caption": "External hero banner",
                "domain": "content",
            },
        )
        self.assertEqual(ok_resp.status_code, 302)
        with self.client.session_transaction() as sess:
            self.assertIn("Registered external media URL", str(sess.get("_cms_flash", {}).get("msg", "")))

        # /media/list.json exposes external asset with uniform metadata
        list_resp = self.client.get("/media/list.json?type=image")
        self.assertEqual(list_resp.status_code, 200)
        assets = list_resp.get_json()["assets"]
        matched = [row for row in assets if row.get("asset_filename") == ext_img_url]
        self.assertEqual(len(matched), 1)
        ext_asset_uuid = matched[0]["record_uuid"]

        # /media UI renders external link cleanly
        page_html = self.client.get("/media").get_data(as_text=True)
        self.assertIn("Register External Media / YouTube URL", page_html)
        self.assertIn(ext_img_url, page_html)

        # Attach external image to a published PageRecord and run static build
        cat = self.crud.ensure_default_editorial_category()
        self.crud.create_record(
            "PageRecord",
            {
                "page_title": "External Media Post",
                "page_slug": "external-media-post",
                "page_type": "blog",
                "page_status": "published",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_featured_asset_fk": ext_asset_uuid,
            },
            body_markdown="Post using an external CDN image.",
        )
        build_result = StaticSiteBuilder(self.paths).build()
        self.assertTrue(build_result["ok"])
        self.assertEqual(build_result["fluff_violations"], {})
        self.assertEqual(build_result["token_violations"], {})

        post_html = (self.paths.builds_dir / "blog" / "uncategorized" / "external-media-post" / "index.html").read_text(
            encoding="utf-8"
        )
        blog_html = (self.paths.builds_dir / "blog" / "index.html").read_text(encoding="utf-8")
        self.assertIn(f'src="{ext_img_url}"', post_html)
        self.assertIn(f'src="{ext_img_url}"', blog_html)
        self.assertNotIn(f"assets/{ext_img_url}", post_html)
        self.assertNotIn(f"assets/{ext_img_url}", blog_html)


if __name__ == "__main__":
    unittest.main()

"""
Red-Team Remediation Regression Suite (V462 / PKG129):
Covers RT-01..RT-08 plus naive ISO date handling in RSS generation.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests._test_env_guard import scrub_admin_token_env

from src.domain.dom_security import sanitize_html, sanitize_url
from src.domain.dom_seo_generator import generate_json_feed, generate_robots_txt, generate_rss_xml, generate_sitemap_xml
from src.infra.inf_paths import CMSPaths
from src.services.svc_apps import StandaloneAppsService
from src.services.svc_cloudflare import deploy_to_cloudflare_pages
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_media import MediaService
from src.web.app import create_app


class TestV462RedTeamRemediation(unittest.TestCase):
    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(self._tmp.name)
        repo_root = Path(__file__).resolve().parent.parent
        shutil.copytree(repo_root / "resources", self.project_root / "resources")
        self.paths = CMSPaths.from_root(self.project_root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _csrf_headers(self, client) -> dict:
        client.get("/")
        with client.session_transaction() as sess:
            tok = sess.get("_cms_csrf_token", "")
        return {"X-CSRF-Token": tok, "Origin": "http://localhost"}

    def test_rt01_embed_void_tag_does_not_truncate_following_html(self) -> None:
        cleaned = sanitize_html('<p>Before</p><embed src="x"><p>After important text</p>')
        self.assertIn("<p>Before</p>", cleaned)
        self.assertIn("<p>After important text</p>", cleaned)
        self.assertNotIn("<embed", cleaned.lower())

    def test_rt02_sanitize_url_blocks_schemeless_netloc_http_payloads(self) -> None:
        self.assertEqual(sanitize_url("http:javascript:alert(1)", allow_relative=True), "#")
        self.assertEqual(sanitize_url("https:alert(1)", allow_relative=True), "#")
        self.assertEqual(sanitize_url("https://example.com/path", allow_relative=True), "https://example.com/path")

    def test_rt03_seo_generators_and_system_config_block_unsafe_base_url_and_robots(self) -> None:
        sitemap = generate_sitemap_xml("javascript:alert(1)", ["index.html"])
        self.assertNotIn("javascript:", sitemap)
        self.assertNotIn("127.0.0.1:8000", sitemap)

        rss = generate_rss_xml(
            "javascript:alert(1)",
            "Site",
            "Desc",
            [{"title": "Post", "url": "blog/p/", "summary": "S", "date": "2026-12-13T12:00:00"}],
        )
        self.assertNotIn("javascript:", rss)
        self.assertIn("<pubDate>", rss)

        robots = generate_robots_txt("javascript:alert(1)", "Evil-Header: boom\nUser-agent: *\nDisallow: /private")
        self.assertNotIn("javascript:", robots)
        self.assertNotIn("Evil-Header", robots)
        self.assertIn("Disallow: /private", robots)

        jfeed = generate_json_feed("javascript:alert(1)", "Site", "Desc", [])
        self.assertNotIn("javascript:", jfeed)

        app = create_app(self.paths)
        app.config["TESTING"] = True
        client = app.test_client()
        hdrs = self._csrf_headers(client)
        resp = client.post("/system/config", data={"base_url": "javascript:alert(1)"}, headers=hdrs)
        self.assertEqual(resp.status_code, 302)
        with client.session_transaction() as sess:
            self.assertEqual(sess.get("_cms_flash", {}).get("level"), "err")
        resp.close()

    def test_rt04_avif_magic_bytes_validated_on_upload(self) -> None:
        media_svc = MediaService(self.paths)
        with self.assertRaises(ValueError):
            media_svc.upload_bytes("fake.avif", b"<html><script>alert(1)</script></html>")
        valid_avif = b"\x00\x00\x00\x1cftypavif\x00\x00\x00\x00avifmif1" + b"\x00" * 16
        rec = media_svc.upload_bytes("real.avif", valid_avif)
        self.assertEqual(rec["asset"]["asset_media_type"], "image")

    def test_rt05_cloudflare_project_name_blocks_flag_injection(self) -> None:
        self.paths.builds_dir.mkdir(parents=True, exist_ok=True)
        (self.paths.builds_dir / "index.html").write_text("<html></html>", encoding="utf-8")
        res = deploy_to_cloudflare_pages(self.paths, project_name="--branch=evil", dry_run=True)
        self.assertFalse(res["ok"])
        self.assertIn("Invalid Cloudflare project name", res["error"])
        ok_res = deploy_to_cloudflare_pages(self.paths, project_name="integrity-demo-1", dry_run=True)
        self.assertTrue(ok_res["ok"])

    def test_rt06_app_upload_rolls_back_directory_on_db_failure(self) -> None:
        apps_svc = StandaloneAppsService(self.paths)
        with mock.patch.object(apps_svc.crud, "create_record", side_effect=RuntimeError("simulated DB failure")):
            with self.assertRaises(RuntimeError):
                apps_svc.upload_app_bundle("Demo App", b"<!doctype html><html></html>", "index.html")
        app_dir = self.paths.standalone_apps_dir / "demo-app"
        self.assertFalse(app_dir.exists())

    def test_rt07_category_delete_checks_non_editorial_fks_before_mutating_pages(self) -> None:
        app = create_app(self.paths)
        app.config["TESTING"] = True
        active_paths = app.config["CMS_PATHS"]
        crud = EntityCRUDService(active_paths)
        cat = crud.create_record(
            "Category",
            {
                "cat_uuid": "",
                "cat_slug": "shared-cat",
                "cat_name": "Shared Cat",
                "cat_parent_uuid_fk": None,
                "cat_description": "Shared",
                "cat_archetype_id": "editorial",
                "cat_order": 1,
                "cat_active": True,
            },
        )
        page = crud.create_record(
            "PageRecord",
            {
                "page_uuid": "",
                "page_slug": "linked-post",
                "page_title": "Linked Post",
                "page_type": "post",
                "page_status": "published",
                "page_cat_uuid_fk": cat["record_uuid"],
            },
            body_markdown="Body",
        )
        crud.create_record(
            "DocumentRecord",
            {
                "doc_slug": "linked-doc",
                "doc_title": "Linked Doc",
                "doc_cat_uuid_fk": cat["record_uuid"],
            },
            body_markdown="Doc body",
        )
        client = app.test_client()
        hdrs = self._csrf_headers(client)
        resp = client.post(f"/editorial/categories/delete/{cat['record_uuid']}", headers=hdrs)
        self.assertEqual(resp.status_code, 302)
        with client.session_transaction() as sess:
            self.assertEqual(sess.get("_cms_flash", {}).get("level"), "err")
        resp.close()
        reloaded_page = crud.get_record("PageRecord", page["record_uuid"])
        self.assertEqual(reloaded_page["page_cat_uuid_fk"], cat["record_uuid"])


    def test_dr02_dr03_backdrop_validation_and_brand_default_delete_guard(self) -> None:
        media_svc = MediaService(self.paths)
        with self.assertRaises(ValueError):
            media_svc.swap_default_backdrop("dark", b"not-an-image")

        brand_assets = [row for row in media_svc.list_assets(domain="branding") if row.get("asset_is_brand_default")]
        self.assertTrue(brand_assets)
        with self.assertRaises(ValueError):
            media_svc.delete_asset(brand_assets[0]["record_uuid"])

        app = create_app(self.paths)
        app.config["TESTING"] = True
        client = app.test_client()
        hdrs = self._csrf_headers(client)
        resp = client.post(f"/media/delete/{brand_assets[0]['record_uuid']}", headers=hdrs)
        self.assertEqual(resp.status_code, 302)
        with client.session_transaction() as sess:
            self.assertEqual(sess.get("_cms_flash", {}).get("level"), "err")
        resp.close()


if __name__ == "__main__":
    unittest.main()

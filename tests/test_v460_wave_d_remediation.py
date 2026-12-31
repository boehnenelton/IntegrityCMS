"""
V460 / PKG126 Wave D Regression Suite (Step 1: D1 Regressions).
Covers:
  - N-01 / N-19: Reset form renders confirm_slot_key + confirm_reset; browser POST flashes/redirects; valid slot+flag resets
  - N-02 / N-15: create_app(bind_host=...) auto-trusts configured non-loopback host; testserver only trusted when TESTING=True
  - N-03: Every var(--x) referenced in admin-shell.css and composed public CSS is defined in its own token set
  - N-05: page_type="page" (scaffold_content_page.html) emits canonical, RSS alternate, OpenGraph, and Twitter Card tags
  - N-21: bootstrap_cms() handles raw-row (list/tuple) manifest entries on re-boot without duplicate table errors
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.infra.inf_db_105 import DB105Gateway
from src.infra.inf_paths import CMSPaths
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app
from tests._test_env_guard import scrub_admin_token_env


class TestV460WaveDStep1(unittest.TestCase):
    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(self._tmp.name)
        self.repo_root = Path(__file__).resolve().parents[1]
        shutil.copytree(self.repo_root / "resources", self.project_root / "resources")
        self.paths = CMSPaths.from_root(self.project_root)
        bootstrap_cms(self.paths)
        self.db = DB105Gateway(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _csrf_headers(self, client, host: str = "localhost", extra: dict | None = None) -> dict:
        hdrs = {"Host": host}
        if extra:
            hdrs.update(extra)
        client.get("/", headers=hdrs)
        with client.session_transaction() as sess:
            csrf_tok = sess.get("_cms_csrf_token", "")
        out = {"Origin": f"http://{host}", "Host": host, "X-CSRF-Token": csrf_tok}
        if extra:
            out.update(extra)
        return out

    def test_n01_n19_reset_form_ui_and_html_flash_negotiation(self) -> None:
        app = create_app(self.paths)
        app.config["TESTING"] = True
        client = app.test_client()

        sys_html = client.get("/system?tab=reset").get_data(as_text=True)
        self.assertIn('name="confirm_slot_key"', sys_html)
        self.assertIn('name="confirm_reset"', sys_html)

        html_headers = self._csrf_headers(client, extra={"Accept": "text/html,application/xhtml+xml"})
        # Missing slot key / checkbox from browser redirects with flash error instead of raw JSON
        bad_resp = client.post(
            "/system/reset/confirm",
            data={"confirm_reset": "yes", "confirm_slot_key": "wrong-slot"},
            headers=html_headers,
            follow_redirects=True,
        )
        self.assertEqual(bad_resp.status_code, 200)
        self.assertIn("flash-err", bad_resp.get_data(as_text=True))

        # Valid slot key + checkbox from browser completes reset and flashes info
        ok_resp = client.post(
            "/system/reset/confirm",
            data={"confirm_reset": "yes", "confirm_slot_key": self.paths.site_key},
            headers=html_headers,
            follow_redirects=True,
        )
        self.assertEqual(ok_resp.status_code, 200)
        self.assertIn("flash-info", ok_resp.get_data(as_text=True))

    def test_n02_n15_bind_host_auto_trusted_and_testserver_gated(self) -> None:
        with mock.patch.dict(os.environ, {"INTEGRITY_CMS_ADMIN_TOKEN": "lan-secret-token-123"}):
            app = create_app(self.paths, bind_host="192.168.1.50")
            app.config["TESTING"] = False
            client = app.test_client()

            # Configured non-loopback bind host succeeds with valid token
            ok_lan = client.get(
                "/health",
                headers={"Host": "192.168.1.50:5001", "Authorization": "Bearer lan-secret-token-123"},
            )
            self.assertEqual(ok_lan.status_code, 200)

            # Unrelated Host still rejected with 400 (DNS-rebinding defense)
            bad_host = client.get(
                "/health",
                headers={"Host": "rebind.evil.test:5001", "Authorization": "Bearer lan-secret-token-123"},
            )
            self.assertEqual(bad_host.status_code, 400)

            # testserver is rejected when TESTING is False (N-15)
            prod_testserver = client.get(
                "/health",
                headers={"Host": "testserver", "Authorization": "Bearer lan-secret-token-123"},
            )
            self.assertEqual(prod_testserver.status_code, 400)

    def test_n03_css_custom_properties_all_defined_in_namespace(self) -> None:
        # 1. Admin stylesheet
        admin_css = (self.repo_root / "resources/scripts/admin-shell.css").read_text(encoding="utf-8")
        defined_admin = set(re.findall(r"(--[a-zA-Z0-9_-]+)\s*:", admin_css))
        used_admin = set(re.findall(r"var\(\s*(--[a-zA-Z0-9_-]+)", admin_css))
        missing_admin = sorted(used_admin - defined_admin)
        self.assertEqual(missing_admin, [], f"Undefined CSS vars in admin-shell.css: {missing_admin}")

        # 2. Composed public theme CSS (tokens + skeleton modules)
        styles_root = self.repo_root / "resources/themes/default/styles"
        public_css = "\n".join(
            css_file.read_text(encoding="utf-8")
            for css_file in sorted(styles_root.rglob("*.css"))
        )
        defined_pub = set(re.findall(r"(--[a-zA-Z0-9_-]+)\s*:", public_css))
        used_pub = set(re.findall(r"var\(\s*(--[a-zA-Z0-9_-]+)", public_css))
        missing_pub = sorted(used_pub - defined_pub)
        self.assertEqual(missing_pub, [], f"Undefined CSS vars in default public theme: {missing_pub}")

    def test_n05_content_page_emits_meta_head_tags(self) -> None:
        from src.services.svc_entity_crud import EntityCRUDService
        EntityCRUDService(self.paths).set_site_config("base_url", "https://example.com")
        cat = self.db.load_records("Category")[0]
        rec = self.db.add_record(
            "PageRecord",
            {
                "page_title": "About IntegrityCMS",
                "page_slug": "about-integritycms",
                "page_type": "page",
                "page_excerpt": "Standalone content page SEO check.",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_status": "published",
            },
        )
        self.db.write_content_body(rec["record_uuid"], body_markdown="Standalone page body.")
        result = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(result["ok"])

        page_html = (self.paths.builds_dir / "page/uncategorized/about-integritycms/index.html").read_text(
            encoding="utf-8"
        )
        self.assertIn('<link rel="canonical"', page_html)
        self.assertIn('type="application/rss+xml"', page_html)
        self.assertIn('<meta property="og:type" content="website">', page_html)
        self.assertIn('<meta property="og:title" content="About IntegrityCMS">', page_html)
        self.assertIn('<meta name="twitter:card" content="summary_large_image">', page_html)

    def test_n21_bootstrap_handles_raw_row_manifest_entries(self) -> None:
        live_manifest = self.db.load_manifest()
        raw_rows = [
            [
                entry["entity_name"],
                entry.get("file_path", ""),
                entry.get("description", ""),
                entry.get("record_count", 0),
                entry.get("schema_version", "1.0"),
                entry.get("primary_key", ""),
            ]
            for entry in live_manifest
            if isinstance(entry, dict)
        ]
        with mock.patch.object(DB105Gateway, "load_manifest", return_value=raw_rows):
            res = bootstrap_cms(self.paths)
        self.assertEqual(res["verify_errors"], [])




class TestV460WaveDStep2(unittest.TestCase):
    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(self._tmp.name)
        self.repo_root = Path(__file__).resolve().parents[1]
        shutil.copytree(self.repo_root / "resources", self.project_root / "resources")
        self.paths = CMSPaths.from_root(self.project_root)
        bootstrap_cms(self.paths)
        self.db = DB105Gateway(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_n06_rta32_metadata_and_widget_tokens_build_clean(self) -> None:
        cat = self.db.add_record(
            "Category",
            {
                "cat_name": "Braces {{ CAT_TOKEN }}",
                "cat_slug": "braces-cat",
                "cat_description": "Desc {{ DESC_TOKEN }}",
                "cat_active": True,
            },
        )
        rec = self.db.add_record(
            "PageRecord",
            {
                "page_title": "Title {{ TITLE_TOKEN }}",
                "page_slug": "title-token-test",
                "page_type": "blog",
                "page_excerpt": "Excerpt {{ EXCERPT_TOKEN }}",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_status": "published",
            },
        )
        self.db.write_content_body(rec["record_uuid"], body_markdown="Body {{ BODY_TOKEN }}")
        result = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(result["ok"], f"Expected clean build with metadata tokens: {result}")
        self.assertEqual(result["token_violations"], {})

    def test_n07_rta31_incremental_build_removes_standalone_apps_when_gate_off(self) -> None:
        app_dir = self.paths.standalone_apps_dir / "demo_app"
        app_dir.mkdir(parents=True, exist_ok=True)
        (app_dir / "index.html").write_text("<h1>Demo App</h1>", encoding="utf-8")

        builder = StaticSiteBuilder(self.paths)
        first = builder.build(clean=True)
        self.assertTrue(first["ok"])
        self.assertTrue((self.paths.builds_dir / "standalone_apps/demo_app/index.html").exists())

        # Disable apps archetype and run incremental build
        for row in self.db.load_records("ArchetypeRegistry"):
            if row.get("arch_id") == "apps":
                self.db.update_record("ArchetypeRegistry", row["record_uuid"], {"arch_enabled": False})
        second = builder.build(clean=False)
        self.assertTrue(second["ok"])
        self.assertFalse((self.paths.builds_dir / "standalone_apps").exists())

    def test_n04_n18_author_byline_matches_deduped_archive_and_empty_slug_fallback(self) -> None:
        author_a = self.db.add_record("AuthorProfile", {"author_display_name": "Jordan Lee", "author_bio": "Bio A"})
        author_b = self.db.add_record("AuthorProfile", {"author_display_name": "Jordan Lee", "author_bio": "Bio B"})
        sorted_uuids = sorted([author_a["record_uuid"], author_b["record_uuid"]])
        second_uuid = sorted_uuids[1]

        cat = self.db.load_records("Category")[0]
        rec = self.db.add_record(
            "PageRecord",
            {
                "page_title": "Second Jordan Post",
                "page_slug": "",
                "page_type": "blog",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_author_uuid_fk": second_uuid,
                "page_status": "published",
            },
        )
        self.db.write_content_body(rec["record_uuid"], body_markdown="Post by second Jordan.")

        result = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(result["ok"])
        self.assertTrue((self.paths.builds_dir / "author/jordan-lee-2/index.html").exists())

        # Post byline must point to jordan-lee-2, matching the emitted archive
        post_slug = rec["record_uuid"].lower()
        post_html = (self.paths.builds_dir / f"blog/uncategorized/{post_slug}/index.html").read_text(encoding="utf-8")
        self.assertIn("author/jordan-lee-2/index.html", post_html)

        # Archive card href must use record_uuid fallback (not "item")
        archive_html = (self.paths.builds_dir / "author/jordan-lee-2/index.html").read_text(encoding="utf-8")
        self.assertIn(f"{post_slug}/index.html", archive_html)

    def test_n08_l12_brand_rows_backfilled_and_legacy_flat_purged(self) -> None:
        # Simulate NULL fields on a brand row + a legacy flat duplicate brand row
        for row in self.db.load_records("MediaAsset"):
            if row.get("asset_filename") == "branding/feed_img_dark.webp":
                self.db.update_record(
                    "MediaAsset",
                    row["record_uuid"],
                    {"asset_domain": None, "asset_media_type": None, "asset_role": None},
                )
        self.db.add_record(
            "MediaAsset",
            {
                "asset_filename": "feed_img_dark.webp",
                "asset_is_brand_default": True,
            },
        )
        bootstrap_cms(self.paths)
        assets = self.db.load_records("MediaAsset")
        filenames = [row.get("asset_filename") for row in assets]
        self.assertNotIn("feed_img_dark.webp", filenames)
        dark_row = next(row for row in assets if row.get("asset_filename") == "branding/feed_img_dark.webp")
        self.assertEqual(dark_row.get("asset_domain"), "branding")
        self.assertEqual(dark_row.get("asset_media_type"), "image")
        self.assertEqual(dark_row.get("asset_role"), "backdrop_dark")

    def test_n12_n13_n17_loopback_omits_og_image_registry_rejects_unknown_and_scrubs_js(self) -> None:
        from src.services.svc_site_builder import _scrub_emitted_secrets
        from src.services.svc_site_registry import SiteRegistryService

        # N-12: Default loopback base_url omits og:image rather than emitting localhost/relative OG image
        cat = self.db.load_records("Category")[0]
        rec = self.db.add_record(
            "PageRecord",
            {
                "page_title": "Loopback OG Check",
                "page_slug": "loopback-og-check",
                "page_type": "blog",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_status": "published",
            },
        )
        self.db.write_content_body(rec["record_uuid"], body_markdown="Body.")
        res = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(res["ok"])
        post_html = (self.paths.builds_dir / "blog/uncategorized/loopback-og-check/index.html").read_text(
            encoding="utf-8"
        )
        self.assertNotIn('property="og:image"', post_html)
        self.assertNotIn('property="og:url"', post_html)
        self.assertNotIn('rel="canonical"', post_html)

        # N-13: SiteRegistryService._add_record rejects unknown keys
        reg = SiteRegistryService(self.paths)
        reg.bootstrap_registry()
        with self.assertRaises(ValueError):
            reg._add_record("SiteRegistryConfig", {"reg_key": "k", "reg_value": "v", "ghost_col": 1})

        # N-17: _scrub_emitted_secrets scrubs .js and .txt files too
        fake_secret = "SECRET_JS_TOKEN_987654321"
        with mock.patch.dict(os.environ, {"CLOUDFLARE_API_TOKEN": fake_secret}):
            js_file = self.project_root / "app.js"
            js_file.write_text(f"const token = '{fake_secret}';", encoding="utf-8")
            scrubbed = _scrub_emitted_secrets(self.project_root)
            self.assertGreaterEqual(scrubbed, 1)
            self.assertNotIn(fake_secret, js_file.read_text(encoding="utf-8"))




class TestV460WaveDStep3(unittest.TestCase):
    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self._tmp = tempfile.TemporaryDirectory()
        self.repo_root = Path(__file__).resolve().parents[1]
        tmp_root = Path(self._tmp.name)
        shutil.copytree(self.repo_root / 'resources', tmp_root / 'resources')
        self.paths = CMSPaths.from_root(tmp_root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()


    def test_sa01_sa02_html_error_negotiation_and_brand_orphan_cleanup(self) -> None:
        from src.web.app import create_app

        # SA-01: HTML error negotiation returns styled HTML (not JSON) for Accept: text/html
        app = create_app(self.paths)
        app.config["TESTING"] = True

        @app.route("/_test_sa01_valerr")
        def _test_sa01_valerr():
            raise ValueError("sa01 html probe")

        client = app.test_client()
        html_resp = client.get("/_test_sa01_valerr", headers={"Accept": "text/html"})
        self.assertEqual(html_resp.status_code, 400)
        self.assertIn("Error 400", html_resp.get_data(as_text=True))
        self.assertIn("sa01 html probe", html_resp.get_data(as_text=True))

        json_resp = client.get("/_test_sa01_valerr", headers={"Accept": "application/json"})
        self.assertEqual(json_resp.status_code, 400)
        self.assertEqual(json_resp.get_json().get("code"), "BAD_REQUEST")

        # SA-02: Live internal1 has no orphan flat brand files left on disk
        live_assets = self.repo_root / "storage/internal1/data/assets"
        for orphan in ("bejson_brand_3_icon.jpeg", "feed_img_dark.webp", "feed_img_light.webp"):
            self.assertFalse((live_assets / orphan).exists(), f"Orphan brand file still on disk: {orphan}")

    def test_n10_n11_l14_changelog_blueprint_and_requirements(self) -> None:
        import json
        from src.domain.dom_schema_105 import build_schema_blueprint_doc, get_canonical_entities
        from src.infra.inf_version import get_project_version

        cl_text = (self.repo_root / "dev/change-log.md").read_text(encoding="utf-8")
        self.assertNotIn("Post-Refactor Score: `100/100 PASS`", cl_text)

        bp_doc = build_schema_blueprint_doc(get_canonical_entities())
        self.assertEqual(bp_doc["Release_Version"], get_project_version())

        req_text = (self.repo_root / "requirements.txt").read_text(encoding="utf-8").lower()
        self.assertIn("flask", req_text)
        self.assertIn("markdown", req_text)
        self.assertIn("pillow", req_text)

        live_bp = json.loads((self.repo_root / "resources/schema_blueprint.105a.bejson").read_text(encoding="utf-8"))
        self.assertEqual(live_bp["Release_Version"], get_project_version())

    def test_json_feed_stable_id_and_omits_empty_date_and_rss_autodiscovery(self) -> None:
        import json
        from src.domain.dom_seo_generator import generate_json_feed

        raw_feed = generate_json_feed(
            "https://example.com",
            "IntegrityCMS",
            "Desc",
            [{"id": "urn:uuid:1234", "title": "No Date Post", "url": "blog/u/p/index.html", "date": ""}],
        )
        parsed = json.loads(raw_feed)
        item = parsed["items"][0]
        self.assertEqual(item["id"], "urn:uuid:1234")
        self.assertNotIn("date_published", item)

        home_tpl = (self.repo_root / "resources/themes/default/templates/scaffold_master_index.html").read_text(
            encoding="utf-8"
        )
        feed_tpl = (self.repo_root / "resources/themes/default/templates/skeletons/editorial/feed.html").read_text(
            encoding="utf-8"
        )
        self.assertIn('application/rss+xml', home_tpl)
        self.assertIn('application/rss+xml', feed_tpl)


if __name__ == "__main__":
    unittest.main()

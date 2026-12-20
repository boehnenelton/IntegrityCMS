"""
V457 / PKG122 Comprehensive Audit Remediation Verification Suite:
- TCQ-02: End-to-end HTTP coverage for all 15 previously zero-hit Admin routes
- TCQ-03: _AllowlistHTMLSanitizer handle_startendtag, handle_entityref, handle_charref
- TCQ-04: All 4 previously untested Home Page Widget renderers + sanitization
- TDM-03: Single-source-of-truth VERSION parity across cms_cli, cms_run, app, bejson_project.json
"""

from __future__ import annotations

import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import cms_cli
import cms_run
from src.domain.dom_home_widgets import render_home_widget
from src.domain.dom_security import sanitize_html
from src.domain.dom_strategy_renderers import BuildContext
from src.infra.inf_paths import CMSPaths
from src.infra.inf_version import get_project_version
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_media import MediaService, thumbnail_filename
from src.services.svc_site_builder import StaticSiteBuilder
from src.services.svc_site_registry import SiteRegistryService
from src.web.app import VERSION as APP_VERSION, create_app
from tests._test_env_guard import scrub_admin_token_env


def _png_bytes(color=(222, 38, 38)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color=color).save(buf, format="PNG")
    return buf.getvalue()


class TestV457AuditRemediation(unittest.TestCase):
    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self._tmp = tempfile.TemporaryDirectory(prefix="icms_v457_")
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)
        self.app = create_app(self.paths)
        self.client = self.app.test_client()
        self.csrf = self._acquire_csrf()
        self.headers = {"Origin": "http://localhost", "X-CSRF-Token": self.csrf}
        self.active_paths = SiteRegistryService(self.paths).resolve_active_paths()

    def tearDown(self) -> None:
        preview_mgr = self.app.config.get("PREVIEW_MANAGER")
        if preview_mgr is not None:
            preview_mgr.stop()
        self._tmp.cleanup()

    def _acquire_csrf(self) -> str:
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        with self.client.session_transaction() as sess:
            return sess["_cms_csrf_token"]

    def _post(self, route: str, data: dict | None = None, **kwargs):
        payload = dict(data or {})
        payload.setdefault("_csrf_token", self.csrf)
        return self.client.post(route, data=payload, headers=self.headers, **kwargs)

    # --- TDM-03: Version single source of truth ---
    def test_version_single_source_of_truth_parity(self) -> None:
        expected = get_project_version()
        self.assertEqual(cms_cli.VERSION, expected)
        self.assertEqual(cms_run.VERSION, expected)
        self.assertEqual(APP_VERSION, expected)

    # --- TCQ-03: _AllowlistHTMLSanitizer callbacks ---
    def test_html_sanitizer_startendtag_entityref_and_charref(self) -> None:
        raw_self_closing = '<p>Hello<br/><img src="javascript:alert(1)" alt="bad" /><svg onload="alert(1)"/></p>'
        cleaned = sanitize_html(raw_self_closing)
        self.assertIn("<br>", cleaned)
        self.assertNotIn("javascript:", cleaned)
        self.assertNotIn("<svg", cleaned)
        self.assertNotIn("onload", cleaned)

        raw_entities = "<p>&lt;script&gt;alert(1)&lt;/script&gt; &#x3c;img src=x&#x3e; &amp;</p>"
        cleaned_ent = sanitize_html(raw_entities)
        self.assertIn("&lt;script&gt;", cleaned_ent)
        self.assertIn("&#x3c;", cleaned_ent)
        self.assertIn("&amp;", cleaned_ent)
        self.assertNotIn("<script>", cleaned_ent)

    # --- TCQ-04: All 4 previously untested Home Page widgets ---
    def test_home_widgets_all_four_secondary_renderers_and_sanitization(self) -> None:
        crud = EntityCRUDService(self.active_paths)
        cat = crud.create_record(
            "Category",
            {"cat_slug": "guides", "cat_name": "Guides", "cat_archetype_id": "editorial", "cat_active": True},
        )
        page = crud.create_record(
            "PageRecord",
            {
                "page_title": "Widget Spotlight Post",
                "page_slug": "widget-spotlight-post",
                "page_status": "published",
                "page_type": "blog",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_excerpt": "Short summary.",
            },
            body_markdown="Body text.",
        )
        build_ctx = BuildContext(
            templates_dir=self.active_paths.theme_templates_dir("default"),
            theme_name="dark",
            site_title="IntegrityCMS",
            site_description="Test",
            nav_links_builder=lambda rel_prefix: "",
            social_links_html="",
            ad_builder=lambda zone, rel_prefix: "",
            categories_by_uuid={cat["record_uuid"]: cat},
            authors_by_uuid={},
            assets_by_uuid={},
            projects_by_uuid={},
            read_body=crud.db.read_content_body,
            slots={},
        )

        # 1. bulletin_banner
        banner_html, _ = render_home_widget(
            "home_top_8x3",
            "bulletin_banner",
            {"badge": "ALERT", "heading": "System Update", "body": "All green.", "button_text": "Read", "button_url": "javascript:alert(1)"},
            build_ctx,
            [page],
        )
        self.assertIn("System Update", banner_html)
        self.assertNotIn("javascript:", banner_html)

        # 2. category_spotlight
        spot_html, _ = render_home_widget(
            "home_mid_left_4x4",
            "category_spotlight",
            {"heading": "Top Guides", "category_uuid": cat["record_uuid"], "limit": "3"},
            build_ctx,
            [page],
        )
        self.assertIn("Widget Spotlight Post", spot_html)
        self.assertIn("Top Guides", spot_html)

        # 3. quick_links
        links_html, _ = render_home_widget(
            "home_mid_right_4x4",
            "quick_links",
            {"heading": "Shortcuts", "links_lines": "Docs | docs/index.html\nBad | javascript:alert(1)"},
            build_ctx,
            [page],
        )
        self.assertIn("docs/index.html", links_html)
        self.assertNotIn("javascript:", links_html)

        # 4. custom_html_card
        custom_html, _ = render_home_widget(
            "home_mid_left_4x4",
            "custom_html_card",
            {"heading": "Custom Block", "body_html": "<p>Safe</p><script>evil()</script>"},
            build_ctx,
            [page],
        )
        self.assertIn("<p>Safe</p>", custom_html)
        self.assertNotIn("<script>", custom_html)

    # --- TCQ-02: All 15 previously zero-hit Admin HTTP routes ---
    def test_zero_hit_editorial_system_sites_and_archetype_routes(self) -> None:
        crud = EntityCRUDService(self.active_paths)
        page = crud.create_record(
            "PageRecord",
            {"page_title": "Original Title", "page_slug": "orig-title", "page_status": "draft", "page_type": "blog"},
            body_markdown="# Hello",
        )
        page_uuid = page["record_uuid"]

        # 1-2. bp_editorial: GET & POST /editorial/edit/<uuid>
        get_edit = self.client.get(f"/editorial/edit/{page_uuid}")
        self.assertEqual(get_edit.status_code, 200)
        self.assertIn(b"Original Title", get_edit.data)
        post_edit = self._post(
            f"/editorial/edit/{page_uuid}",
            {"page_title": "Updated Title", "page_slug": "orig-title", "page_status": "published", "body_markdown": "Updated body"},
        )
        self.assertEqual(post_edit.status_code, 302)
        self.assertEqual(crud.get_record("PageRecord", page_uuid)["page_title"], "Updated Title")

        # 3. bp_editorial: POST /editorial/api/md2html
        md_resp = self.client.post(
            "/editorial/api/md2html",
            data=json.dumps({"markdown": "**bold** text"}),
            content_type="application/json",
            headers=self.headers,
        )
        self.assertEqual(md_resp.status_code, 200)
        self.assertIn("<strong>bold</strong>", md_resp.get_json()["html"])

        # 4. bp_editorial: POST /editorial/delete/<uuid>
        del_resp = self._post(f"/editorial/delete/{page_uuid}")
        self.assertEqual(del_resp.status_code, 302)
        self.assertIsNone(crud.get_record("PageRecord", page_uuid))


        # 6. bp_system: GET /system/reset redirects to /system
        rst_get = self.client.get("/system/reset")
        self.assertEqual(rst_get.status_code, 302)

        # 7. bp_sites: POST /sites/rename (exercises SiteRegistryService.rename_slot)
        ren_resp = self._post("/sites/rename", {"slot_key": "internal1", "slot_label": "Primary Prod"})
        self.assertEqual(ren_resp.status_code, 302)
        slots = {slot["slot_key"]: slot["slot_label"] for slot in SiteRegistryService(self.paths).list_slots()}
        self.assertEqual(slots["internal1"], "Primary Prod")

        # 8. bp_archetypes: GET & POST /blueprints/custom/new
        bp_get = self.client.get("/blueprints/custom/new")
        self.assertEqual(bp_get.status_code, 200)
        bp_post = self._post(
            "/blueprints/custom/new",
            {"arch_id": "notes_pack", "arch_name": "Notes Pack", "arch_route_prefix": "/notes"},
        )
        self.assertEqual(bp_post.status_code, 302)

    def test_zero_hit_media_portfolio_and_preview_routes(self) -> None:
        media_svc = MediaService(self.active_paths)
        uploaded = media_svc.upload_bytes("sample.png", _png_bytes((10, 20, 30)), caption="Sample")
        asset = uploaded["asset"]
        asset_uuid = asset["record_uuid"]
        thumb_name = thumbnail_filename(asset['asset_filename'])

        # 9. bp_media: GET /media/list.json
        list_resp = self.client.get("/media/list.json")
        self.assertEqual(list_resp.status_code, 200)
        self.assertGreaterEqual(len(list_resp.get_json()["assets"]), 1)

        # 10. bp_media: POST /media/toggle-keep/<uuid>
        keep_resp = self._post(f"/media/toggle-keep/{asset_uuid}")
        self.assertEqual(keep_resp.status_code, 302)
        refreshed = EntityCRUDService(self.active_paths).get_record("MediaAsset", asset_uuid)
        self.assertTrue(refreshed["asset_keep_unused"])

        # 11. bp_media: POST /media/replace/<theme_key>
        rep_resp = self.client.post(
            "/media/replace/light",
            data={"_csrf_token": self.csrf, "file": (io.BytesIO(_png_bytes((240, 240, 240))), "light.png")},
            content_type="multipart/form-data",
            headers=self.headers,
        )
        self.assertEqual(rep_resp.status_code, 302)

        # 12. bp_media: GET /media/thumb/<fname>
        thumb_resp = self.client.get(f"/media/thumb/{thumb_name}")
        self.assertEqual(thumb_resp.status_code, 200)
        self.assertGreater(len(thumb_resp.data), 0)
        thumb_resp.close()

        # 13-14. bp_portfolio: POST /projects/github/sync & /projects/github/import
        with patch(
            "src.web.blueprints.bp_portfolio.GitHubPortfolioService.sync_project_stats",
            return_value={"ok": True, "updated": 1},
        ), patch(
            "src.web.blueprints.bp_portfolio.GitHubPortfolioService.import_user_repos",
            return_value={"ok": True, "imported": 2},
        ):
            sync_resp = self._post("/projects/github/sync", {"project_uuid": "demo-proj"})
            self.assertEqual(sync_resp.status_code, 200)
            self.assertTrue(sync_resp.get_json()["ok"])
            imp_resp = self._post("/projects/github/import", {"username": "octocat"})
            self.assertEqual(imp_resp.status_code, 200)
            self.assertTrue(imp_resp.get_json()["ok"])

        # 15-16. bp_publisher: POST /publish/preview/start & /publish/preview/stop
        StaticSiteBuilder(self.active_paths).build(clean=True)
        self.app.config["PREVIEW_MANAGER"].port = 0
        json_headers = {**self.headers, "Accept": "application/json"}
        start_resp = self.client.post(
            "/publish/preview/start",
            data={"csrf_token": self.csrf},
            headers=json_headers,
        )
        self.assertEqual(start_resp.status_code, 200)
        self.assertTrue(start_resp.get_json()["running"])
        self.assertTrue(self.app.config["PREVIEW_MANAGER"].status()["running"])
        stop_resp = self.client.post(
            "/publish/preview/stop",
            data={"csrf_token": self.csrf},
            headers=json_headers,
        )
        self.assertEqual(stop_resp.status_code, 200)
        self.assertFalse(stop_resp.get_json()["running"])
        self.assertFalse(self.app.config["PREVIEW_MANAGER"].status()["running"])


if __name__ == "__main__":
    unittest.main()

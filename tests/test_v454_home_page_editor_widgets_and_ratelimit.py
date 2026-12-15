"""
V454 Verification Suite: Home Page Widget System (8x3 News/Bulletin Feed +
2-Col 4x4 Default Customizable CTA Cards + Featured Posts Feed), Schema-Driven
/home-editor Admin Workspace, and Per-IP Auth Rate Limiter (#4).
"""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.infra.inf_paths import CMSPaths
from src.infra.inf_web_shell import AUTH_RATE_LIMIT_MAX_FAILS, reset_auth_rate_limits
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from tests._test_env_guard import scrub_admin_token_env
from src.web.app import create_app


class TestV454HomePageEditorWidgetsAndRateLimit(unittest.TestCase):
    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self.temp_dir_handle = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.temp_root = Path(self.temp_dir_handle.name)
        shutil.copytree(self.project_root / "resources", self.temp_root / "resources")
        self.cms_paths = CMSPaths.from_root(self.temp_root)
        bootstrap_cms(self.cms_paths)
        self.flask_app = create_app(self.cms_paths)
        self.client = self.flask_app.test_client()
        self.client.get("/")
        with self.client.session_transaction() as sess:
            csrf_tok = sess.get("_cms_csrf_token", "")
        self.same_origin_headers = {"Origin": "http://localhost", "X-CSRF-Token": csrf_tok}

    def tearDown(self) -> None:
        self.temp_dir_handle.cleanup()

    def test_default_home_build_renders_8x3_news_feed_and_two_4x4_cta_cards(self) -> None:
        crud = EntityCRUDService(self.cms_paths)
        news_cat = crud.create_record(
            "Category",
            {"cat_slug": "news", "cat_name": "News", "cat_archetype_id": "editorial", "cat_active": True},
        )
        for idx in range(1, 6):
            crud.create_record(
                "PageRecord",
                {
                    "page_slug": f"bulletin-{idx}",
                    "page_title": f"Bulletin Dispatch {idx}",
                    "page_type": "blog",
                    "page_cat_uuid_fk": news_cat["record_uuid"],
                    "page_template_key": "scaffold_blog_post.html",
                    "page_excerpt": f"Excerpt for dispatch {idx}",
                    "page_status": "published",
                    "page_created_at": f"2026-12-0{idx}T12:00:00+00:00",
                    "page_updated_at": f"2026-12-0{idx}T12:00:00+00:00",
                },
                body_markdown=f"Content {idx}",
            )

        res = StaticSiteBuilder(self.cms_paths).build(clean=True, prune_unused_assets=True)
        self.assertTrue(res["ok"])
        index_html = (self.cms_paths.builds_dir / "index.html").read_text(encoding="utf-8")

        # Zone 1: Compact scrollable Bulletins component (independent of Editorial pages)
        self.assertIn("becss-home-zone--bulletin", index_html)
        self.assertIn("becss-bulletin-box", index_html)
        self.assertIn("bulletins/index.html", index_html)
        # Zone 3: Featured Posts compact direct-link table list
        self.assertIn("becss-compact-list", index_html)
        self.assertIn("Bulletin Dispatch 5", index_html)

        # Zone 2: 2-column 4x4 default CTA widgets
        self.assertIn("becss-home-zone--4x4-row", index_html)
        self.assertIn('data-home-slot="home_mid_left_4x4"', index_html)
        self.assertIn('data-home-slot="home_mid_right_4x4"', index_html)
        self.assertIn("Explore the Editorial Archive", index_html)

        # Zone 3: Featured Posts feed with sort combo below
        self.assertIn("Featured Posts", index_html)
        self.assertIn("data-becss-feed-sort", index_html)

    def test_home_editor_get_save_and_build_sanitizes_cta_and_hides_disabled_4x4_row(self) -> None:
        get_resp = self.client.get("/home-editor")
        self.assertEqual(get_resp.status_code, 200)
        page_text = get_resp.data.decode("utf-8")
        self.assertIn("Zone 1: Top 8x3 Widget Space", page_text)
        self.assertIn("Zone 2A: Left 4x4 Widget Space", page_text)
        self.assertIn("Zone 2B: Right 4x4 Widget Space", page_text)
        self.assertIn("Zone 3: Featured Posts Feed", page_text)

        # Customize Left CTA with XSS attempt + safe Right CTA, then save & build
        save_resp = self.client.post(
            "/home-editor/save",
            data={
                "home_top_enabled": "true",
                "home_top_widget_type": "news_latest_bulletin_feed",
                "home_top__heading": "Breaking Wire",
                "home_top__rail_count": "2",
                "home_mid_left_widget_type": "cta_card",
                "home_mid_left__badge": "START",
                "home_mid_left__heading": "Join <script>alert(1)</script> Now",
                "home_mid_left__body": "Clean static sites.",
                "home_mid_left__button_text": "Open Blog",
                "home_mid_left__button_url": "javascript:alert(1)",
                "home_mid_left__variant": "high-contrast",
                "home_mid_right_widget_type": "cta_card",
                "home_mid_right__badge": "DOCS",
                "home_mid_right__heading": "Read Docs",
                "home_mid_right__body": "All guides.",
                "home_mid_right__button_text": "Docs",
                "home_mid_right__button_url": "blog/index.html",
                "home_mid_right__variant": "accent-border",
                "home_featured_heading": "Editor Picks",
                "home_featured_mode": "latest_published",
                "home_featured_limit": "6",
                "submit_action": "save_and_build",
            },
            headers=self.same_origin_headers,
            follow_redirects=True,
        )
        self.assertEqual(save_resp.status_code, 200)
        index_html = (self.cms_paths.builds_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn("Editor Picks", index_html)
        self.assertIn("becss-home-cta--high-contrast", index_html)
        self.assertNotIn("<script>alert(1)</script>", index_html)
        self.assertNotIn("javascript:alert(1)", index_html)

        # Disable both 4x4 slots -> 4x4 row wrapper omitted completely
        self.client.post(
            "/home-editor/save",
            data={
                "home_top_enabled": "true",
                "home_top_widget_type": "news_latest_bulletin_feed",
                "home_mid_left_widget_type": "none",
                "home_mid_right_widget_type": "none",
                "home_featured_heading": "Featured Posts",
                "home_featured_mode": "latest_published",
                "home_featured_limit": "12",
                "submit_action": "save_and_build",
            },
            headers=self.same_origin_headers,
            follow_redirects=True,
        )
        index_html2 = (self.cms_paths.builds_dir / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("becss-home-zone--4x4-row", index_html2)

    def test_per_ip_auth_rate_limiter_returns_429_after_threshold(self) -> None:
        with patch.dict(os.environ, {"INTEGRITY_CMS_ADMIN_TOKEN": "super-secret-token"}):
            for _ in range(AUTH_RATE_LIMIT_MAX_FAILS):
                resp = self.client.get("/", headers={"X-Admin-Token": "wrong-token"})
                self.assertEqual(resp.status_code, 401)
            blocked = self.client.get("/", headers={"X-Admin-Token": "wrong-token"})
            self.assertEqual(blocked.status_code, 429)
            reset_auth_rate_limits(self.client.application)
            ok_resp = self.client.get("/", headers={"X-Admin-Token": "super-secret-token"})
            self.assertEqual(ok_resp.status_code, 200)


if __name__ == "__main__":
    unittest.main()

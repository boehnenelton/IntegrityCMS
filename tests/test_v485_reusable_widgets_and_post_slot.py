"""
V485 [F5] Wide Vertically Thin Widget Slot Below Posts + Reusable Widget Settings Suite:
1. Dedicated backend /widgets library, per-widget settings (/widgets/<key>), and slot assignment (/widgets/slots/save).
2. Configure-once, assign-to-slot workflow for social_strip, slim_cta_bar, slim_links_bar, and slim_custom_html.
3. Wide, vertically thin {{ POST_BELOW_WIDGET }} slot rendered directly below blog posts (and opt-in below static pages).
4. Strict security hardening: XSS script/event-handler stripping, javascript: URL rejection, unknown widget key rejection, CSRF enforcement.
5. Full static site build + zero unreplaced tokens + BECSS CSS class presence.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app


class TestV485ReusableWidgetsAndPostSlot(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="icms_v485_widgets_")
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)
        self.crud = EntityCRUDService(self.paths)
        self.app = create_app(self.paths)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()
        self.csrf = self._fetch_csrf()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _fetch_csrf(self) -> str:
        res = self.client.get("/widgets")
        self.assertEqual(res.status_code, 200)
        with self.client.session_transaction() as sess:
            return str(sess.get("_cms_csrf_token", ""))

    def _post(self, path: str, data: dict) -> object:
        payload = {"_csrf_token": self.csrf, **data}
        return self.client.post(path, data=payload, follow_redirects=False)

    def test_widgets_admin_routes_and_sidebar_active_state(self) -> None:
        idx = self.client.get("/widgets")
        self.assertEqual(idx.status_code, 200)
        body = idx.get_data(as_text=True)
        self.assertIn("Reusable Widget Library", body)
        self.assertIn("Page Widget Slot Assignments", body)
        self.assertIn('<a class="nav-link is-active" href="/widgets" aria-current="page">Widgets</a>', body)

        cfg = self.client.get("/widgets/social_strip")
        self.assertEqual(cfg.status_code, 200)
        cfg_body = cfg.get_data(as_text=True)
        self.assertIn("Social Media &amp; Share Strip Settings", cfg_body)
        self.assertIn('<a class="nav-link is-active" href="/widgets" aria-current="page">Widgets</a>', cfg_body)

        missing = self.client.get("/widgets/does_not_exist")
        self.assertEqual(missing.status_code, 404)

    def test_default_social_strip_renders_below_blog_post_with_socials_and_share_links(self) -> None:
        self.crud.set_site_config("base_url", "https://example.org", group="seo")
        self.crud.create_record(
            "SocialLink",
            {"social_platform_name": "GitHub", "social_target_url": "https://github.com/boehnenelton", "social_order": 1},
        )
        cats = self.crud.list_records("Category")
        cat_uuid = cats[0]["record_uuid"]
        self.crud.create_record(
            "PageRecord",
            {
                "page_title": "Launch Dispatch",
                "page_slug": "launch-dispatch",
                "page_type": "blog",
                "page_status": "published",
                "page_cat_uuid_fk": cat_uuid,
                "page_template_key": "scaffold_blog_post.html",
            },
            body_markdown="Hello world post.",
        )

        build_res = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(build_res["ok"], build_res)

        post_files = list((self.paths.builds_dir / "blog").rglob("launch-dispatch/index.html"))
        self.assertEqual(len(post_files), 1)
        post_html = post_files[0].read_text(encoding="utf-8")
        self.assertNotIn("{{ POST_BELOW_WIDGET }}", post_html)
        self.assertIn('class="becss-slim-widget becss-slim-widget--accent-border"', post_html)
        self.assertIn('data-widget-slot="post_below"', post_html)
        self.assertIn('data-widget-type="social_strip"', post_html)
        self.assertIn("https://github.com/boehnenelton", post_html)
        self.assertIn("Share on X", post_html)
        self.assertIn("Hacker News", post_html)

    def test_configure_once_assign_to_slots_and_xss_hardening(self) -> None:
        # Configure slim_cta_bar once via dedicated widget settings route
        save_cta = self._post(
            "/widgets/slim_cta_bar/save",
            {
                "badge": "NEWSLETTER",
                "text": "Get weekly BEJSON updates.",
                "button_text": "Subscribe",
                "button_url": "https://example.org/subscribe",
                "variant": "high-contrast",
                "submit_action": "save",
            },
        )
        self.assertEqual(save_cta.status_code, 302)

        # Configure slim_custom_html with hostile XSS payload and assign to page_below
        save_html = self._post(
            "/widgets/slim_custom_html/save",
            {
                "label": "Notice",
                "body_html": '<p>Safe <strong>bar</strong></p><script>alert(1)</script><a href="javascript:alert(2)" onclick="evil()">bad</a>',
                "variant": "surface",
                "submit_action": "save",
            },
        )
        self.assertEqual(save_html.status_code, 302)

        # Assign slim_cta_bar -> post_below and slim_custom_html -> page_below
        save_slots = self._post(
            "/widgets/slots/save",
            {
                "slot_post_below_enabled": "true",
                "slot_post_below_widget": "slim_cta_bar",
                "slot_page_below_enabled": "true",
                "slot_page_below_widget": "slim_custom_html",
                "submit_action": "save",
            },
        )
        self.assertEqual(save_slots.status_code, 302)

        cats = self.crud.list_records("Category")
        cat_uuid = cats[0]["record_uuid"]
        self.crud.create_record(
            "PageRecord",
            {
                "page_title": "Post One",
                "page_slug": "post-one",
                "page_type": "blog",
                "page_status": "published",
                "page_cat_uuid_fk": cat_uuid,
                "page_template_key": "scaffold_blog_post.html",
            },
            body_markdown="Blog body.",
        )
        self.crud.create_record(
            "PageRecord",
            {
                "page_title": "About Page",
                "page_slug": "about-page",
                "page_type": "page",
                "page_status": "published",
                "page_cat_uuid_fk": cat_uuid,
                "page_template_key": "scaffold_content_page.html",
            },
            body_markdown="Static page body.",
        )

        build_res = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(build_res["ok"], build_res)

        post_html = next((self.paths.builds_dir / "blog").rglob("post-one/index.html")).read_text(encoding="utf-8")
        self.assertIn('data-widget-type="slim_cta_bar"', post_html)
        self.assertIn("Get weekly BEJSON updates.", post_html)
        self.assertIn("https://example.org/subscribe", post_html)
        self.assertIn("becss-slim-widget--high-contrast", post_html)

        page_html = next((self.paths.builds_dir / "page").rglob("about-page/index.html")).read_text(encoding="utf-8")
        self.assertIn('data-widget-slot="page_below"', page_html)
        self.assertIn('data-widget-type="slim_custom_html"', page_html)
        self.assertIn("<strong>bar</strong>", page_html)
        self.assertNotIn("<script>", page_html)
        self.assertNotIn("javascript:alert", page_html)
        self.assertNotIn("onclick=", page_html)

    def test_invalid_slot_widget_and_csrf_rejected(self) -> None:
        # Invalid widget key rejected cleanly with error flash
        bad = self._post(
            "/widgets/slots/save",
            {
                "slot_post_below_enabled": "true",
                "slot_post_below_widget": "nonexistent_widget",
                "slot_page_below_enabled": "false",
                "slot_page_below_widget": "none",
            },
        )
        self.assertEqual(bad.status_code, 302)
        with self.client.session_transaction() as sess:
            self.assertEqual(sess.get("_cms_flash", {}).get("level"), "err")

        # Missing CSRF rejected with 403
        no_csrf = self.client.post("/widgets/slots/save", data={"slot_post_below_widget": "social_strip"})
        self.assertEqual(no_csrf.status_code, 403)

    def test_slim_widget_css_present_in_built_stylesheet(self) -> None:
        build_res = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(build_res["ok"], build_res)
        style_css = (self.paths.builds_dir / "style.css").read_text(encoding="utf-8")
        self.assertIn(".becss-slim-widget", style_css)
        self.assertIn(".becss-slim-widget__pill", style_css)


if __name__ == "__main__":
    unittest.main()

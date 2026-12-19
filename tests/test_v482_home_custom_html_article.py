"""
V482 / [F4] Tests: Custom Homepage HTML & Homepage Article Section.
Verifies Home Editor UI/save validation, strict XSS/token sanitization, published article
rendering, draft article isolation, and clean static build output.
"""

from __future__ import annotations

import re
import shutil
import tempfile
import unittest
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app


class TestV482HomeCustomHtmlAndArticle(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="icms_v482_home_custom_")
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)
        self.crud = EntityCRUDService(self.paths)
        self.app = create_app(self.paths)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

        self.cat = self.crud.create_record(
            "Category",
            {
                "cat_name": "Dispatches",
                "cat_slug": "dispatches",
                "cat_archetype_id": "editorial",
                "cat_active": True,
                "cat_order": 1,
            },
        )
        self.author = self.crud.create_record(
            "AuthorProfile",
            {
                "author_display_name": "Ada Lovelace",
                "author_bio": "Systems writer.",
            },
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _csrf(self) -> str:
        res = self.client.get("/home-editor")
        self.assertEqual(res.status_code, 200)
        match = re.search(r'name="_csrf_token" value="([^"]+)"', res.get_data(as_text=True))
        self.assertIsNotNone(match)
        return match.group(1)

    def _create_page(self, title: str, slug: str, status: str, body_html: str) -> dict:
        return self.crud.create_record(
            "PageRecord",
            {
                "page_title": title,
                "page_slug": slug,
                "page_type": "blog",
                "page_status": status,
                "page_cat_uuid_fk": self.cat["record_uuid"],
                "page_author_uuid_fk": self.author["record_uuid"],
                "page_excerpt": f"Excerpt for {title}",
            },
            body_markdown="",
            body_html=body_html,
        )

    def test_disabled_by_default_and_clean_build(self) -> None:
        res = self.client.get("/home-editor")
        self.assertEqual(res.status_code, 200)
        page_html = res.get_data(as_text=True)
        self.assertIn("Custom Homepage HTML", page_html)
        self.assertIn('name="home_custom_section_mode"', page_html)
        self.assertIn('name="home_article_page_uuid"', page_html)
        self.assertIn('name="home_custom_html"', page_html)

        build_res = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(build_res["ok"], build_res)
        index_html = (self.paths.builds_dir / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("becss-home-custom-section", index_html)
        self.assertNotIn("{{ HOME_CUSTOM_SECTION }}", index_html)

    def test_custom_html_mode_sanitizes_xss_and_tokens(self) -> None:
        csrf_token = self._csrf()
        dirty_html = (
            '<h3>Welcome Banner</h3>'
            '<p>Safe <strong>copy</strong> and <a href="https://example.com/about">link</a>.</p>'
            '<p>Injected token: {{ SITE_TITLE }}</p>'
            '<script>alert("xss")</script>'
            '<img src="x" onerror="alert(1)">'
            '<a href="javascript:alert(2)">bad link</a>'
        )
        res = self.client.post(
            "/home-editor/save",
            data={
                "_csrf_token": csrf_token,
                "home_custom_section_mode": "custom_html",
                "home_custom_section_heading": "Featured Intro",
                "home_custom_html": dirty_html,
                "home_article_page_uuid": "",
                "submit_action": "save_and_build",
            },
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)
        index_html = (self.paths.builds_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn("becss-home-custom-section", index_html)
        self.assertIn("Featured Intro", index_html)
        self.assertIn("Welcome Banner", index_html)
        self.assertIn("https://example.com/about", index_html)
        self.assertNotIn("<script>alert", index_html)
        self.assertNotIn("onerror=", index_html)
        self.assertNotIn("javascript:alert", index_html)
        self.assertNotIn("{{ SITE_TITLE }}", index_html)
        self.assertIn("&#123;&#123; SITE_TITLE &#125;&#125;", index_html)

    def test_article_mode_and_draft_isolation(self) -> None:
        csrf_token = self._csrf()
        pub_article = self._create_page(
            "Launch Manifesto",
            "launch-manifesto",
            "published",
            "<p>Manifesto body content.</p><script>evil()</script>",
        )
        res = self.client.post(
            "/home-editor/save",
            data={
                "_csrf_token": csrf_token,
                "home_custom_section_mode": "article",
                "home_custom_section_heading": "",
                "home_custom_html": "<p>Should not appear in article-only mode</p>",
                "home_article_page_uuid": pub_article["record_uuid"],
                "submit_action": "save_and_build",
            },
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)
        index_html = (self.paths.builds_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn("becss-home-article", index_html)
        self.assertIn("Launch Manifesto", index_html)
        self.assertIn("Manifesto body content.", index_html)
        self.assertIn("Ada Lovelace", index_html)
        self.assertIn("blog/dispatches/launch-manifesto/index.html", index_html)
        self.assertNotIn("Should not appear in article-only mode", index_html)
        self.assertNotIn("<script>evil", index_html)

        # Flipping the selected article to draft must prevent any leak on index.html
        self.crud.update_record("PageRecord", pub_article["record_uuid"], {"page_status": "draft"})
        build_res = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(build_res["ok"], build_res)
        index_after = (self.paths.builds_dir / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("becss-home-article", index_after)
        self.assertNotIn("Manifesto body content.", index_after)

    def test_both_mode_and_invalid_article_fk_rejected(self) -> None:
        csrf_token = self._csrf()
        pub_article = self._create_page(
            "Homepage Lead",
            "homepage-lead",
            "published",
            "<p>Lead article body.</p>",
        )
        # Invalid FK must be rejected and not persisted
        bad_res = self.client.post(
            "/home-editor/save",
            data={
                "_csrf_token": csrf_token,
                "home_custom_section_mode": "article",
                "home_article_page_uuid": "00000000-0000-4000-8000-00000000dead",
                "submit_action": "save",
            },
            follow_redirects=True,
        )
        self.assertEqual(bad_res.status_code, 200)
        self.assertIn("does not exist", bad_res.get_data(as_text=True))
        cfg_map = self.crud.get_site_config_map()
        self.assertNotEqual(cfg_map.get("home_article_page_uuid"), "00000000-0000-4000-8000-00000000dead")

        # Valid 'both' mode renders custom HTML and published article together
        ok_res = self.client.post(
            "/home-editor/save",
            data={
                "_csrf_token": csrf_token,
                "home_custom_section_mode": "both",
                "home_custom_section_heading": "Start Here",
                "home_custom_html": "<p>Custom intro paragraph.</p>",
                "home_article_page_uuid": pub_article["record_uuid"],
                "submit_action": "save_and_build",
            },
            follow_redirects=True,
        )
        self.assertEqual(ok_res.status_code, 200)
        index_html = (self.paths.builds_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn("Start Here", index_html)
        self.assertIn("Custom intro paragraph.", index_html)
        self.assertIn("Homepage Lead", index_html)
        self.assertIn("Lead article body.", index_html)


if __name__ == "__main__":
    unittest.main()

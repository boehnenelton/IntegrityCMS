"""
V453 Verification Suite: Pages & Categories Hardening, Sidebar Scroll Containers,
Same-Category Related Cards, and Build Digest / Lock-Synced Site ZIP Export (#3).
"""

from __future__ import annotations

import io
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from tests._test_env_guard import scrub_admin_token_env
from src.web.app import create_app


class TestV453PagesCategoriesSidebarAndZip(unittest.TestCase):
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

    def test_admin_and_public_sidebars_use_bounded_scroll_containers(self) -> None:
        admin_css = (self.project_root / "resources/scripts/admin-shell.css").read_text(encoding="utf-8")
        chrome_css = (self.project_root / "resources/themes/default/styles/skeletons/00_base_chrome.css").read_text(
            encoding="utf-8"
        )
        self.assertIn("height:calc(100vh - var(--header-h));", admin_css)
        self.assertIn("min-height:0;", admin_css)
        self.assertIn("overscroll-behavior:contain;", admin_css)
        self.assertIn("max-height:100dvh;", admin_css)

        self.assertIn("max-height: 100dvh;", chrome_css)
        self.assertIn("min-height: 0;", chrome_css)
        self.assertIn("overscroll-behavior: contain;", chrome_css)

    def test_editorial_pages_and_categories_are_strictly_scoped_and_slug_unique(self) -> None:
        crud = EntityCRUDService(self.cms_paths)
        crud.create_record(
            "Category",
            {
                "cat_slug": "api-specs",
                "cat_name": "API Specs",
                "cat_archetype_id": "documentation",
                "cat_active": True,
            },
        )
        crud.create_record(
            "Category",
            {
                "cat_slug": "news",
                "cat_name": "News",
                "cat_archetype_id": "editorial",
                "cat_active": True,
            },
        )
        # Non-editorial category must not leak into Pages form or Editorial filter
        new_page_html = self.client.get("/editorial/new").data.decode("utf-8")
        self.assertIn("News", new_page_html)
        self.assertNotIn("API Specs", new_page_html)

        index_html = self.client.get("/editorial").data.decode("utf-8")
        self.assertIn("News", index_html)
        self.assertNotIn("API Specs", index_html)

        # Duplicate slug under /editorial/categories auto-uniquifies
        dup_resp = self.client.post(
            "/editorial/categories",
            data={"cat_name": "News Extra", "cat_slug": "news"},
            headers=self.same_origin_headers,
            follow_redirects=True,
        )
        self.assertEqual(dup_resp.status_code, 200)
        slugs = [cat.get("cat_slug") for cat in crud.list_records("Category")]
        self.assertIn("news-2", slugs)

    def test_pages_breadcrumbs_related_cards_parent_crumbs_and_empty_state(self) -> None:
        crud = EntityCRUDService(self.cms_paths)
        parent_cat = crud.create_record(
            "Category",
            {
                "cat_slug": "engineering",
                "cat_name": "Engineering",
                "cat_archetype_id": "editorial",
                "cat_active": True,
            },
        )
        child_cat = crud.create_record(
            "Category",
            {
                "cat_slug": "systems",
                "cat_name": "Systems",
                "cat_parent_uuid_fk": parent_cat["record_uuid"],
                "cat_archetype_id": "editorial",
                "cat_active": True,
            },
        )
        empty_cat = crud.create_record(
            "Category",
            {
                "cat_slug": "empty-bucket",
                "cat_name": "Empty Bucket",
                "cat_archetype_id": "editorial",
                "cat_active": True,
            },
        )
        for idx in range(1, 5):
            crud.create_record(
                "PageRecord",
                {
                    "page_slug": f"sys-post-{idx}",
                    "page_title": f"Systems Post {idx}",
                    "page_type": "blog",
                    "page_cat_uuid_fk": child_cat["record_uuid"],
                    "page_template_key": "scaffold_blog_post.html",
                    "page_status": "published",
                },
                body_markdown=f"Body {idx}",
            )

        result = StaticSiteBuilder(self.cms_paths).build(clean=True, prune_unused_assets=True)
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["build_hash"]), 64)
        self.assertTrue((self.cms_paths.builds_dir / ".build_hash.sha256").exists())

        # Single page has clickable category breadcrumb and up to 3 sibling related cards (excluding self)
        post_html = (self.cms_paths.builds_dir / "blog/systems/sys-post-1/index.html").read_text(encoding="utf-8")
        self.assertIn('href="../../../category/systems/index.html">Systems</a>', post_html)
        self.assertEqual(post_html.count('<article class="becss-card"'), 3)
        related_section = post_html.split('<section class="becss-grid">', 1)[1]
        self.assertNotIn("sys-post-1/index.html", related_section)

        # Child category feed includes parent category link in breadcrumb
        cat_html = (self.cms_paths.builds_dir / "category/systems/index.html").read_text(encoding="utf-8")
        self.assertIn('href="../../category/engineering/index.html">Engineering</a> / Systems', cat_html)

        # Empty category renders styled empty state
        empty_html = (self.cms_paths.builds_dir / f"category/{empty_cat['cat_slug']}/index.html").read_text(
            encoding="utf-8"
        )
        self.assertIn("becss-empty-state", empty_html)

        # Lock-synced site ZIP download excludes dotfiles
        with self.client.get("/publish/download-zip") as zip_resp:
            self.assertEqual(zip_resp.status_code, 200)
            self.assertEqual(zip_resp.mimetype, "application/zip")
            with zipfile.ZipFile(io.BytesIO(zip_resp.data), "r") as zf:
                names = zf.namelist()
                self.assertIn("index.html", names)
                self.assertFalse(any(name.startswith(".") or "/." in name for name in names))


if __name__ == "__main__":
    unittest.main()

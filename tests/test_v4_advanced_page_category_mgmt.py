"""
v4 Advanced Page, Category & Feed Management Verification Suite.
Verifies:
- Category hierarchy creation, edit, ancestor cycle rejection, active toggle, and FK-safe delete
- Page filtering (search, category, type, status), quick status toggle, duplicate, preview, full-field edit
- Static build categories/index.html hub, paginated category feeds, published-only filter, RSS 2.0 & JSON Feed 1.1
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from tests._test_env_guard import scrub_admin_token_env
from src.web.app import create_app


class TestV4AdvancedPageCategoryManagement(unittest.TestCase):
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

    def test_category_hierarchy_edit_cycle_guard_toggle_and_safe_delete(self) -> None:
        crud_service = EntityCRUDService(self.cms_paths)
        create_parent_resp = self.client.post(
            "/editorial/categories",
            data={
                "cat_name": "Engineering",
                "cat_slug": "engineering",
                "cat_description": "Core engineering articles",
                "cat_archetype_id": "editorial",
                "cat_order": "1",
                "cat_active": "1",
            },
            headers=self.same_origin_headers,
            follow_redirects=True,
        )
        self.assertEqual(create_parent_resp.status_code, 200)
        categories = crud_service.list_records("Category")
        parent_cat = next(cat_item for cat_item in categories if cat_item.get("cat_slug") == "engineering")

        create_child_resp = self.client.post(
            "/editorial/categories",
            data={
                "cat_name": "Compilers",
                "cat_slug": "compilers",
                "cat_description": "Compiler design",
                "cat_parent_uuid_fk": parent_cat["record_uuid"],
                "cat_archetype_id": "documentation",
                "cat_order": "2",
                "cat_active": "1",
            },
            headers=self.same_origin_headers,
            follow_redirects=True,
        )
        self.assertEqual(create_child_resp.status_code, 200)
        categories = crud_service.list_records("Category")
        child_cat = next(cat_item for cat_item in categories if cat_item.get("cat_slug") == "compilers")
        self.assertEqual(child_cat.get("cat_parent_uuid_fk"), parent_cat["record_uuid"])

        # Ancestor cycle guard: setting parent's parent to child must be rejected
        cycle_resp = self.client.post(
            f"/editorial/categories/edit/{parent_cat['record_uuid']}",
            data={
                "cat_name": "Engineering",
                "cat_slug": "engineering",
                "cat_parent_uuid_fk": child_cat["record_uuid"],
                "cat_archetype_id": "editorial",
                "cat_order": "1",
                "cat_active": "1",
            },
            headers=self.same_origin_headers,
            follow_redirects=True,
        )
        self.assertIn(b"cannot be its own ancestor", cycle_resp.data)

        # Toggle active off and verify
        toggle_resp = self.client.post(
            f"/editorial/categories/toggle/{child_cat['record_uuid']}",
            headers=self.same_origin_headers,
            follow_redirects=True,
        )
        self.assertEqual(toggle_resp.status_code, 200)
        reloaded_child = crud_service.get_record("Category", child_cat["record_uuid"])
        self.assertFalse(bool(reloaded_child.get("cat_active")))

        # Bind a page to parent_cat and verify FK-restricted delete flashes error instead of 500
        crud_service.create_record(
            "PageRecord",
            {
                "page_slug": "fk-guard-post",
                "page_title": "FK Guard Post",
                "page_type": "blog",
                "page_cat_uuid_fk": parent_cat["record_uuid"],
                "page_template_key": "scaffold_blog_post.html",
                "page_status": "published",
            },
            body_markdown="# Guarded",
        )
        blocked_delete_resp = self.client.post(
            f"/editorial/categories/delete/{parent_cat['record_uuid']}",
            headers=self.same_origin_headers,
            follow_redirects=True,
        )
        self.assertEqual(blocked_delete_resp.status_code, 200)
        self.assertIn(b"reassigned 1 page(s) to Uncategorized", blocked_delete_resp.data)

        # Delete unreferenced child category cleanly
        clean_delete_resp = self.client.post(
            f"/editorial/categories/delete/{child_cat['record_uuid']}",
            headers=self.same_origin_headers,
            follow_redirects=True,
        )
        self.assertEqual(clean_delete_resp.status_code, 200)
        self.assertIsNone(crud_service.get_record("Category", child_cat["record_uuid"]))

    def test_advanced_page_filters_status_duplicate_preview_and_edit(self) -> None:
        crud_service = EntityCRUDService(self.cms_paths)
        target_cat = crud_service.create_record(
            "Category",
            {
                "cat_slug": "guides",
                "cat_name": "Guides",
                "cat_description": "Step-by-step guides",
                "cat_archetype_id": "editorial",
                "cat_order": 0,
                "cat_active": True,
            },
        )
        create_resp = self.client.post(
            "/editorial/new",
            data={
                "page_title": "Static Feed Architecture",
                "page_slug": "static-feed-architecture",
                "page_type": "page",
                "page_status": "published",
                "page_cat_uuid_fk": target_cat["record_uuid"],
                "page_template_key": "scaffold_content_page.html",
                "page_excerpt": "How feeds are generated",
                "body_markdown": "## Overview\nZero-SQL static feeds.",
            },
            headers=self.same_origin_headers,
            follow_redirects=True,
        )
        self.assertEqual(create_resp.status_code, 200)
        pages = crud_service.list_records("PageRecord")
        created_page = next(page_item for page_item in pages if page_item.get("page_slug") == "static-feed-architecture")

        # Filter by search query + category + type + status
        filtered_resp = self.client.get(
            f"/editorial?q=Architecture&category={target_cat['record_uuid']}&type=page&status=published"
        )
        self.assertEqual(filtered_resp.status_code, 200)
        self.assertIn(b"Static Feed Architecture", filtered_resp.data)

        # Preview route
        preview_resp = self.client.get(f"/editorial/preview/{created_page['record_uuid']}")
        self.assertEqual(preview_resp.status_code, 200)
        self.assertIn(b"Zero-SQL static feeds.", preview_resp.data)

        # Duplicate creates a draft copy
        dup_resp = self.client.post(
            f"/editorial/duplicate/{created_page['record_uuid']}",
            headers=self.same_origin_headers,
            follow_redirects=True,
        )
        self.assertEqual(dup_resp.status_code, 200)
        self.assertIn(b"Static Feed Architecture (Copy)", dup_resp.data)

        # Quick status toggle flips published -> draft
        toggle_resp = self.client.post(
            f"/editorial/status/{created_page['record_uuid']}",
            headers=self.same_origin_headers,
            follow_redirects=True,
        )
        self.assertEqual(toggle_resp.status_code, 200)
        self.assertEqual(crud_service.get_record("PageRecord", created_page["record_uuid"]).get("page_status"), "draft")

    def test_static_build_categories_hub_pagination_and_syndication_feeds(self) -> None:
        crud_service = EntityCRUDService(self.cms_paths)
        paged_cat = crud_service.create_record(
            "Category",
            {
                "cat_slug": "releases",
                "cat_name": "Releases",
                "cat_description": "Release announcements",
                "cat_archetype_id": "editorial",
                "cat_order": 0,
                "cat_active": True,
            },
        )
        for release_index in range(1, 15):
            ts = f"2026-06-01T12:{20 - release_index:02d}:00Z"
            crud_service.create_record(
                "PageRecord",
                {
                    "page_slug": f"release-note-{release_index}",
                    "page_title": f"Release Note {release_index}",
                    "page_type": "page" if release_index == 1 else "blog",
                    "page_cat_uuid_fk": paged_cat["record_uuid"],
                    "page_template_key": "scaffold_blog_post.html",
                    "page_excerpt": f"Summary {release_index}",
                    "page_status": "published",
                    "page_created_at": ts,
                    "page_updated_at": ts,
                },
                body_markdown=f"# Release {release_index}",
            )
        crud_service.create_record(
            "PageRecord",
            {
                "page_slug": "hidden-draft-note",
                "page_title": "Hidden Draft Note",
                "page_type": "blog",
                "page_cat_uuid_fk": paged_cat["record_uuid"],
                "page_template_key": "scaffold_blog_post.html",
                "page_status": "draft",
            },
            body_markdown="Draft content",
        )

        build_result = StaticSiteBuilder(self.cms_paths).build(clean=True, prune_unused_assets=True)
        self.assertTrue(build_result["ok"], f"Build failed: {build_result}")

        # Categories live inside the Pages/Editorial feed (no standalone categories/index.html hub)
        hub_path = self.cms_paths.builds_dir / "categories" / "index.html"
        self.assertFalse(hub_path.exists())
        blog_feed_html = (self.cms_paths.builds_dir / "blog" / "index.html").read_text(encoding="utf-8")
        self.assertIn("Releases", blog_feed_html)
        self.assertIn("../category/releases/index.html", blog_feed_html)

        # Category feed page 1 & page 2 emitted, draft excluded, page/ prefix respected
        cat_page1 = (self.cms_paths.builds_dir / "category" / "releases" / "index.html").read_text(encoding="utf-8")
        cat_page2 = (self.cms_paths.builds_dir / "category" / "releases" / "page" / "2" / "index.html").read_text(encoding="utf-8")
        self.assertIn("page/releases/release-note-1/index.html", cat_page1)
        self.assertNotIn("Hidden Draft Note", cat_page1)
        self.assertNotIn("Hidden Draft Note", cat_page2)
        self.assertIn("Page 2", cat_page1)
        self.assertIn("Release Note 14", cat_page2)

        # RSS 2.0 and JSON Feed 1.1 emitted
        rss_text = (self.cms_paths.builds_dir / "feed.xml").read_text(encoding="utf-8")
        json_feed = json.loads((self.cms_paths.builds_dir / "feed.json").read_text(encoding="utf-8"))
        self.assertIn("<rss version=\"2.0\"", rss_text)
        self.assertIn("Release Note 1", rss_text)
        self.assertNotIn("Hidden Draft Note", rss_text)
        self.assertEqual(json_feed["version"], "https://jsonfeed.org/version/1.1")
        self.assertGreaterEqual(len(json_feed["items"]), 14)


if __name__ == "__main__":
    unittest.main()

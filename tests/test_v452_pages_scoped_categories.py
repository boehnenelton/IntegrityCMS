"""Regression tests for v4.5.2 pages-scoped categories and removal of standalone Categories top-level nav."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder


class TestV452PagesScopedCategories(unittest.TestCase):
    """Verify categories belong inside the pages/editorial feed and never appear as a standalone nav item."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_agents_md_enforces_pages_only_scope_freeze_and_category_ownership(self) -> None:
        agents_text = (self.project_root / "AGENTS.md").read_text(encoding="utf-8").lower()
        self.assertIn("strict scope freeze", agents_text)
        self.assertIn("category ownership", agents_text)

    def test_categories_scoped_inside_pages_feed_and_absent_from_top_nav(self) -> None:
        crud = EntityCRUDService(self.paths)
        cat_a = crud.create_record(
            "Category",
            {
                "cat_name": "Engineering",
                "cat_slug": "engineering",
                "cat_parent_uuid_fk": None,
                "cat_description": "Engineering notes",
                "cat_order": 1,
                "cat_active": True,
                "cat_archetype_id": "editorial",
            },
        )
        crud.create_record(
            "Category",
            {
                "cat_name": "Changelogs",
                "cat_slug": "changelogs",
                "cat_parent_uuid_fk": None,
                "cat_description": "Release logs",
                "cat_order": 2,
                "cat_active": True,
                "cat_archetype_id": "editorial",
            },
        )
        crud.create_record(
            "Category",
            {
                "cat_name": "Spec Docs Only",
                "cat_slug": "spec-docs-only",
                "cat_parent_uuid_fk": None,
                "cat_description": "Docs category",
                "cat_order": 3,
                "cat_active": True,
                "cat_archetype_id": "documentation",
            },
        )
        crud.create_record(
            "PageRecord",
            {
                "page_title": "Scoped Category Post",
                "page_slug": "scoped-category-post",
                "page_type": "blog",
                "page_status": "published",
                "page_excerpt": "Lives under Engineering.",
                "page_cat_uuid_fk": cat_a["record_uuid"],
                "page_author_uuid_fk": None,
                "page_og_asset_fk": None,
                "page_created_at": "2026-12-12T20:00:00Z",
                "page_updated_at": "2026-12-12T20:00:00Z",
            },
        )

        result = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(result["ok"], msg=str(result.get("log")))

        build_dir = self.paths.builds_dir
        self.assertFalse((build_dir / "categories" / "index.html").exists())

        home_html = (build_dir / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("categories/index.html", home_html)
        self.assertIn('<a class="becss-pill is-active" href="index.html">All</a>', home_html)
        self.assertIn('href="category/engineering/index.html">Engineering</a>', home_html)
        self.assertIn('href="category/changelogs/index.html">Changelogs</a>', home_html)
        self.assertNotIn("Spec Docs Only", home_html)

        blog_html = (build_dir / "blog" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("categories/index.html", blog_html)
        self.assertIn('<a class="becss-pill is-active" href="index.html">All</a>', blog_html)
        self.assertIn('href="../category/engineering/index.html">Engineering</a>', blog_html)
        self.assertIn('href="../category/changelogs/index.html">Changelogs</a>', blog_html)
        self.assertNotIn("Spec Docs Only", blog_html)

        cat_html = (build_dir / "category" / "engineering" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("categories/index.html", cat_html)
        self.assertIn('<a href="../../blog/index.html">Blog</a> / Engineering', cat_html)
        self.assertIn('<a class="becss-pill" href="../../blog/index.html">All</a>', cat_html)
        self.assertIn('<a class="becss-pill is-active" href="../../category/engineering/index.html">Engineering</a>', cat_html)
        self.assertIn('<a class="becss-pill" href="../../category/changelogs/index.html">Changelogs</a>', cat_html)


if __name__ == "__main__":
    unittest.main()

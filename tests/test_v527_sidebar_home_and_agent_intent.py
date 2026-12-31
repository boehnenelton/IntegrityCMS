"""
V527 Verification Suite: Public Sidebar Home Link & Agent Mission/Workflow Governance.
Ensures:
1. Public sidebar drawer (becss-drawer__nav) and topbar nav (becss-topbar__nav) always
   include a depth-accurate Home link first (default nav and custom NavLink lists).
2. Custom NavLink lists that already include Home / index.html are not duplicated.
3. AGENTS.md and GEMINI.md codify the BEJSON viability mission, Home Page CTA landing
   blueprint, and zero direct-to-page staged publishing workflow.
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


class TestV527SidebarHomeAndAgentIntent(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_default_public_sidebar_and_topbar_include_home_link_at_all_depths(self) -> None:
        crud = EntityCRUDService(self.paths)
        crud.create_record(
            "PageRecord",
            {
                "page_slug": "home-nav-check",
                "page_title": "Home Nav Check",
                "page_excerpt": "Verifies relative Home link depth.",
                "page_status": "published",
                "page_type": "post",
            },
            body_markdown="Body content.",
        )

        res = StaticSiteBuilder(self.paths).build()
        self.assertTrue(res["ok"], res)

        expected_hrefs = {
            "index.html": 'href="index.html">Home</a>',
            "blog/index.html": 'href="../index.html">Home</a>',
            "docs/index.html": 'href="../index.html">Home</a>',
            "projects/index.html": 'href="../index.html">Home</a>',
            "blog/uncategorized/home-nav-check/index.html": 'href="../../../index.html">Home</a>',
        }
        for rel_page, expected_anchor in expected_hrefs.items():
            page_html = (self.paths.builds_dir / rel_page).read_text(encoding="utf-8")
            topbar_match = re.search(r'<nav class="becss-topbar__nav"[^>]*>(.*?)</nav>', page_html, re.S)
            drawer_match = re.search(r'<nav class="becss-drawer__nav"[^>]*>(.*?)</nav>', page_html, re.S)
            self.assertIsNotNone(topbar_match, rel_page)
            self.assertIsNotNone(drawer_match, rel_page)
            self.assertTrue(topbar_match.group(1).startswith(f"<a {expected_anchor}"), rel_page)
            self.assertTrue(drawer_match.group(1).startswith(f"<a {expected_anchor}"), rel_page)

    def test_custom_nav_links_prepend_home_without_duplicating_existing_home(self) -> None:
        without_home = StaticSiteBuilder._render_nav_html(
            [{"nav_display_label": "Docs", "nav_target_url": "docs/index.html"}],
            "../",
        )
        self.assertEqual(
            without_home,
            '<a href="../index.html">Home</a><a href="../docs/index.html">Docs</a>',
        )

        with_home = StaticSiteBuilder._render_nav_html(
            [
                {"nav_display_label": "Home", "nav_target_url": "index.html"},
                {"nav_display_label": "Docs", "nav_target_url": "docs/index.html"},
            ],
            "../",
        )
        self.assertEqual(with_home.count(">Home<"), 1)
        self.assertEqual(
            with_home,
            '<a href="../index.html">Home</a><a href="../docs/index.html">Docs</a>',
        )

    def test_agents_md_and_gemini_md_codify_bejson_mission_and_staged_workflow(self) -> None:
        for filename in ("AGENTS.md", "GEMINI.md"):
            doc_path = self.project_root / filename
            self.assertTrue(doc_path.is_file(), f"Missing {filename}")
            text = doc_path.read_text(encoding="utf-8")
            lowered = text.lower()
            self.assertIn("viability of **bejson**", lowered, filename)
            self.assertIn("showcase schemas", lowered, filename)
            self.assertIn("card carousel", lowered, filename)
            self.assertIn("bulletins", lowered, filename)
            self.assertIn("2nd samsung a16", lowered, filename)
            self.assertIn("map -> plan -> outline -> draft/write -> edit -> refine -> publish", lowered, filename)
            self.assertTrue("do not write" in lowered or "must not write" in lowered, filename)


if __name__ == "__main__":
    unittest.main()

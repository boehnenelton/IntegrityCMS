"""
V480 Verification & Hardening Suite: [F2] Bulletins Sidebar Removal (Widget-Only Entry).
Ensures Bulletins is omitted from default public topbar & mobile sidebar navigation,
while remaining accessible exclusively via the Bulletins widget ('View all bulletins')
and keeping /bulletins/index.html and /bulletins/<slug>/index.html generation intact.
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


class TestV480BulletinsWidgetOnlyNav(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_bulletins_absent_from_topbar_and_sidebar_drawer_but_linked_from_widget(self) -> None:
        crud = EntityCRUDService(self.paths)
        crud.create_record(
            "BulletinRecord",
            {
                "bulletin_slug": "site-update-1",
                "bulletin_title": "Site Update 1",
                "bulletin_body": "Widget-only bulletins feed verified.",
                "bulletin_status": "published",
            },
        )

        res = StaticSiteBuilder(self.paths).build()
        self.assertTrue(res["ok"], res)

        for rel_page in ("index.html", "blog/index.html", "docs/index.html", "projects/index.html"):
            page_html = (self.paths.builds_dir / rel_page).read_text(encoding="utf-8")
            topbar_match = re.search(r'<nav class="becss-topbar__nav"[^>]*>(.*?)</nav>', page_html, re.S)
            drawer_match = re.search(r'<nav class="becss-drawer__nav"[^>]*>(.*?)</nav>', page_html, re.S)
            self.assertIsNotNone(topbar_match, rel_page)
            self.assertIsNotNone(drawer_match, rel_page)
            self.assertNotIn("bulletins/index.html", topbar_match.group(1), rel_page)
            self.assertNotIn("bulletins/index.html", drawer_match.group(1), rel_page)

        # Bulletins widget on main page links directly to bulletins/index.html
        index_html = (self.paths.builds_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn("becss-bulletin-box", index_html)
        self.assertIn('href="bulletins/index.html">View all bulletins', index_html)

        # Bulletins feed and individual permalink still render cleanly
        feed_html = (self.paths.builds_dir / "bulletins" / "index.html").read_text(encoding="utf-8")
        self.assertIn("Site Update 1", feed_html)
        item_html = (self.paths.builds_dir / "bulletins" / "site-update-1" / "index.html").read_text(encoding="utf-8")
        self.assertIn("Widget-only bulletins feed verified.", item_html)


if __name__ == "__main__":
    unittest.main()

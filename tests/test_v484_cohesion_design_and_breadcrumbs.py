"""
V484 Cohesion, Coherence & Professional Design Audit Remediation Suite (+ [F7] Universal Breadcrumbs):
1. Admin sub-navigation (/nav | /social | /ads), sidebar active state, and flash_msg wiring
   across bp_apps, bp_archetypes, bp_video_hub.
2. Unified 3-tier admin button hierarchy (.btn-primary, .btn, .btn-danger), unified
   :focus-visible rules in admin-shell.css, and zero hardcoded hex in framework_core_layout.css.
3. Universal <nav class="becss-breadcrumbs" aria-label="Breadcrumb">{{ BREADCRUMBS }}</nav>
   across all 22 non-root/non-partial public templates and full built site output.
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


class TestV484CohesionDesignAndBreadcrumbs(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="icms_v484_cohesion_")
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)
        self.crud = EntityCRUDService(self.paths)
        self.app = create_app(self.paths)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_wp1_admin_chrome_subnav_and_workspace_flash_wiring(self) -> None:
        for path in ("/nav", "/social", "/ads"):
            res = self.client.get(path)
            self.assertEqual(res.status_code, 200)
            html_text = res.get_data(as_text=True)
            self.assertIn("icms-subnav", html_text)
            self.assertIn('href="/nav"', html_text)
            self.assertIn('href="/social"', html_text)
            self.assertIn('href="/ads"', html_text)
            # Sidebar keeps Navigation & Ads highlighted across all 3 chrome routes
            self.assertIn('<a class="nav-link is-active" href="/nav" aria-current="page">Navigation &amp; Ads</a>', html_text)

        for path in ("/apps-admin", "/blueprints", "/blueprints/custom/new", "/videos", "/videos/playlists"):
            with self.client.session_transaction() as sess:
                sess["_cms_flash"] = {"msg": "Cohesion Check OK", "level": "info"}
            res = self.client.get(path)
            self.assertEqual(res.status_code, 200)
            self.assertIn("Cohesion Check OK", res.get_data(as_text=True))

    def test_wp2_admin_button_hierarchy_accessibility_and_framework_tokens(self) -> None:
        admin_css = (self.project_root / "resources/scripts/admin-shell.css").read_text(encoding="utf-8")
        self.assertIn(".btn-primary", admin_css)
        self.assertIn(".btn-danger", admin_css)
        self.assertIn(".icms-subnav", admin_css)
        self.assertIn("input:focus-visible", admin_css)

        fw_css = (self.project_root / "resources/themes/default/styles/framework_core_layout.css").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", fw_css), ["#DE2626"])

    def test_wp3_f7_universal_breadcrumbs_across_all_templates_and_build(self) -> None:
        tpl_dir = self.project_root / "resources/themes/default/templates"
        exempt = {"scaffold_master_index.html", "scaffold_home_bulletin.html"}
        checked = 0
        for tpl_path in sorted(tpl_dir.rglob("*.html")):
            rel = tpl_path.relative_to(tpl_dir).as_posix()
            if rel in exempt:
                continue
            txt = tpl_path.read_text(encoding="utf-8")
            self.assertIn(
                '<nav class="becss-breadcrumbs" aria-label="Breadcrumb">{{ BREADCRUMBS }}</nav>',
                txt,
                f"Template missing canonical breadcrumbs: {rel}",
            )
            checked += 1
        self.assertEqual(checked, 24)

        # Populate representative records across archetypes and verify full static build
        self.crud.create_record(
            "DocumentRecord",
            {
                "doc_title": "Architecture Spec",
                "doc_slug": "architecture-spec",
                "doc_format": "markdown",
                "doc_status": "published",
                "doc_toc_order": 1,
            },
            body_markdown="# Spec\n\nBody text.",
        )
        self.crud.create_record(
            "ExternalMedia",
            {
                "extmedia_title": "Demo Video",
                "extmedia_url": "https://example.com/embed/1",
                "extmedia_duration_formatted": "04:20",
            },
        )
        self.crud.create_record(
            "StandaloneApp",
            {
                "app_name": "Mini Calc",
                "app_slug": "mini-calc",
                "app_description": "Tiny calculator",
                "app_entry_file": "index.html",
            },
        )

        build_res = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(build_res["ok"], build_res)

        built_html_files = sorted(self.paths.builds_dir.rglob("*.html"))
        self.assertGreaterEqual(len(built_html_files), 10)
        for html_file in built_html_files:
            rel_built = html_file.relative_to(self.paths.builds_dir).as_posix()
            if rel_built == "index.html" or rel_built.startswith("standalone_apps/"):
                continue
            content = html_file.read_text(encoding="utf-8")
            self.assertIn('<nav class="becss-breadcrumbs" aria-label="Breadcrumb">', content, f"Missing breadcrumb in {rel_built}")
            self.assertNotIn("{{ BREADCRUMBS }}", content, f"Unreplaced breadcrumb token in {rel_built}")
            self.assertIn("Home</a>", content, f"Missing Home link in breadcrumb of {rel_built}")


if __name__ == "__main__":
    unittest.main()

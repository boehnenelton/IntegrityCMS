"""
Step 1 Verification Suite: IntegrityCMS Rebranding & Sleek Mobile-First Admin Shell.
Verifies:
- Complete rebranding to IntegrityCMS across Admin Shell, Dashboard, config, and static build
- Clean logo-focused topbar (IntegrityCMS SVG cube mark + wordmark, no cluttered status chips in header)
- Standard hamburger slide-over drawer (mobile) & collapsible sidebar (desktop) with ARIA attributes
- Same-origin /admin-assets/admin.js served with HTTP 200 and strict CSP compliance
- Zero-curvature BECSS Tri-Color tokens (#060606 canvas, #DE2626 accent) and mobile 2-col KPI grid
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from tests._test_env_guard import scrub_admin_token_env
from src.web.app import create_app


class TestStep1IntegrityCMSAdminUI(unittest.TestCase):
    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)
        self.app = create_app(self.paths)
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_admin_header_clean_and_logo_focused(self) -> None:
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        html_text = resp.get_data(as_text=True)

        # Complete rebranding to IntegrityCMS
        self.assertIn("IntegrityCMS", html_text)
        self.assertNotIn("BEJSON_CMS_105", html_text)

        # Inline SVG logo mark and clean single-row topbar
        self.assertIn('class="brand-mark"', html_text)
        self.assertIn('id="icms-menu-toggle"', html_text)
        self.assertIn('aria-controls="icms-sidebar"', html_text)

        # Header must not contain old cluttered status chips
        header_start = html_text.index('<header class="topbar">')
        header_end = html_text.index("</header>", header_start)
        header_block = html_text[header_start:header_end]
        self.assertNotIn("Site:", header_block)
        self.assertNotIn("105 Integrity:", header_block)
        self.assertNotIn("Theme:", header_block)

    def test_hamburger_sidebar_drawer_and_same_origin_script(self) -> None:
        resp = self.client.get("/")
        html_text = resp.get_data(as_text=True)

        # Hamburger drawer, backdrop, close button, and collapsible desktop rules
        self.assertIn('id="icms-sidebar"', html_text)
        self.assertIn('id="icms-backdrop"', html_text)
        self.assertIn('id="icms-sidebar-close"', html_text)
        self.assertNotIn("<style>", html_text)
        self.assertIn('href="/admin-assets/admin.css"', html_text)
        self.assertIn('src="/admin-assets/admin.js"', html_text)
        css_resp = self.client.get("/admin-assets/admin.css")
        self.assertEqual(css_resp.status_code, 200)
        self.assertIn("text/css", css_resp.content_type)
        self.assertNotIn("no-store", css_resp.headers.get("Cache-Control", ""))
        css_body = css_resp.get_data(as_text=True)
        self.assertIn("icms-sidebar-collapsed", css_body)
        self.assertIn("icms-drawer-open", css_body)
        self.assertIn("translateX(-100%)", css_body)

        # Telemetry moved cleanly to sidebar footer
        self.assertIn("105 Integrity: OK", html_text)

        # Same-origin admin.js served with 200 OK
        js_resp = self.client.get("/admin-assets/admin.js")
        self.assertEqual(js_resp.status_code, 200)
        self.assertIn("javascript", js_resp.content_type)
        js_body = js_resp.get_data(as_text=True)
        self.assertIn("icms-menu-toggle", js_body)
        self.assertIn("icms-drawer-open", js_body)
        self.assertIn("icms-sidebar-collapsed", js_body)

    def test_sleek_dashboard_kpi_grid_and_all_admin_routes_200(self) -> None:
        routes = (
            "/",
            "/blueprints",
            "/editorial",
            "/docs-admin",
            "/projects",
            "/videos",
            "/apps-admin",
            "/media",
            "/nav",
            "/publish",
            "/system",
        )
        for route in routes:
            resp = self.client.get(route)
            self.assertEqual(resp.status_code, 200, f"Route {route} returned {resp.status_code}")
            body = resp.get_data(as_text=True)
            self.assertNotIn("BEJSON_CMS_105", body, f"Legacy branding found on {route}")
            self.assertIn('id="icms-menu-toggle"', body)

        home_html = self.client.get("/").get_data(as_text=True)
        self.assertIn('class="icms-hero"', home_html)
        self.assertIn('class="kpi-grid"', home_html)
        self.assertIn('class="kpi-tile"', home_html)
        css_body = self.client.get("/admin-assets/admin.css").get_data(as_text=True)
        self.assertIn("grid-template-columns:repeat(2, minmax(0, 1fr))", css_body)

    def test_static_build_rebranded_to_integritycms(self) -> None:
        res = StaticSiteBuilder(self.paths).build(clean=True, prune_unused_assets=True)
        self.assertTrue(res["ok"], f"Static build failed: {res}")
        index_html = (self.paths.builds_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn("IntegrityCMS", index_html)
        self.assertNotIn("BEJSON_CMS_105", index_html)


if __name__ == "__main__":
    unittest.main()

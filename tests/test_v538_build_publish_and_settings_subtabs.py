# Domains: [global, python, data_bejson, branding, libraries_105]
"""V538 regression tests: Site Settings rename, AGENTS.md update, and /build-config + /publish sub-tabs."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.services.svc_lifecycle import bootstrap_cms
from src.web.app import create_app


class TestV538BuildPublishAndSettingsSubtabs(unittest.TestCase):
    """Verify Site Settings naming, AGENTS.md rules, and isolated sub-tabs on /build-config and /publish."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.paths = CMSPaths(Path(self._tmp.name), site_key="internal1")
        bootstrap_cms(self.paths)
        app = create_app(self.paths)
        app.testing = True
        self.client = app.test_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_site_settings_label_and_agents_md_updated(self) -> None:
        sys_html = self.client.get("/system").get_data(as_text=True)
        self.assertIn('<a class="nav-link is-active" href="/system" aria-current="page">Site Settings</a>', sys_html)
        self.assertIn('<h1 class="page-heading">Site Settings</h1>', sys_html)
        self.assertNotIn("System &amp; Reset", sys_html)

        agents_md = (Path(__file__).resolve().parent.parent / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("### Extended Admin Sub-Tab Consistency Rules", agents_md)
        self.assertIn("Site Settings (`/system`) & Blueprints (`/blueprints`)", agents_md)

    def test_build_config_subtabs_isolate_each_card(self) -> None:
        mode_html = self.client.get("/build-config").get_data(as_text=True)
        self.assertIn('aria-label="Build Configuration Sections"', mode_html)
        self.assertIn("<h2>Build Target Mode (Internal vs External)</h2>", mode_html)
        self.assertNotIn("<h2>Theme Bundle (Skeletons + Stylesheets)</h2>", mode_html)
        self.assertNotIn("<h2>Taxonomy Build Gates (Include / Exclude in Static Build)</h2>", mode_html)

        theme_html = self.client.get("/build-config?tab=theme").get_data(as_text=True)
        self.assertIn("<h2>Theme Bundle (Skeletons + Stylesheets)</h2>", theme_html)
        self.assertNotIn("<h2>Build Target Mode (Internal vs External)</h2>", theme_html)

        tax_html = self.client.get("/build-config?tab=taxonomies").get_data(as_text=True)
        self.assertIn("<h2>Taxonomy Build Gates (Include / Exclude in Static Build)</h2>", tax_html)
        self.assertNotIn("<h2>Build Target Mode (Internal vs External)</h2>", tax_html)

        slots_html = self.client.get("/build-config?tab=slots").get_data(as_text=True)
        self.assertIn("Internal Slots (storage/internal1..5)", slots_html)
        self.assertNotIn("<h2>Build Target Mode (Internal vs External)</h2>", slots_html)

    def test_publish_subtabs_isolate_each_card(self) -> None:
        build_html = self.client.get("/publish").get_data(as_text=True)
        self.assertIn('aria-label="Publish Sections"', build_html)
        self.assertIn("<h2>1. Build &amp; Theme Controls</h2>", build_html)
        self.assertNotIn("<h2>2. Local Preview (:8000) &amp; Cloudflare</h2>", build_html)
        self.assertNotIn("<h2>3. Build Diff &amp; Internal Link Audit</h2>", build_html)
        self.assertNotIn("<h2>Live Build Log</h2>", build_html)

        deploy_html = self.client.get("/publish?tab=deploy").get_data(as_text=True)
        self.assertIn("<h2>2. Local Preview (:8000) &amp; Cloudflare</h2>", deploy_html)
        self.assertNotIn("<h2>1. Build &amp; Theme Controls</h2>", deploy_html)

        audit_html = self.client.get("/publish?tab=audit").get_data(as_text=True)
        self.assertIn("<h2>3. Build Diff &amp; Internal Link Audit</h2>", audit_html)
        self.assertNotIn("<h2>1. Build &amp; Theme Controls</h2>", audit_html)

        log_html = self.client.get("/publish?tab=log").get_data(as_text=True)
        self.assertIn("<h2>Live Build Log</h2>", log_html)
        self.assertNotIn("<h2>1. Build &amp; Theme Controls</h2>", log_html)


if __name__ == "__main__":
    unittest.main()

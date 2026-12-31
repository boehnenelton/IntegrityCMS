# Domains: [global, python, data_bejson, branding, libraries_105]
"""V536/V537 regression tests: Site Settings (/system) sub-tab isolation and Blueprints (MTV) integration."""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.services.svc_lifecycle import bootstrap_cms
from src.web.app import create_app


class TestV536BlueprintSettingsSubtab(unittest.TestCase):
    """Verify Site Settings splits all stacked cards into isolated sub-tabs alongside Blueprints."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.paths = CMSPaths(Path(self._tmp.name), site_key="internal1")
        bootstrap_cms(self.paths)
        app = create_app(self.paths)
        app.testing = True
        self.client = app.test_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_blueprints_removed_from_sidebar(self) -> None:
        html_text = self.client.get("/").get_data(as_text=True)
        aside_match = re.search(r"<aside\b.*?</aside>", html_text, flags=re.DOTALL)
        self.assertIsNotNone(aside_match)
        sidebar = aside_match.group(0)
        self.assertNotIn('href="/blueprints"', sidebar)
        self.assertIn('href="/system"', sidebar)

    def test_system_subtabs_isolate_each_card(self) -> None:
        cfg_html = self.client.get("/system").get_data(as_text=True)
        self.assertIn('aria-label="Settings Sections"', cfg_html)
        self.assertIn('<a class="icms-subnav__tab is-active" href="/system" aria-current="page">Site Config</a>', cfg_html)
        self.assertIn("<h2>Global SiteConfig</h2>", cfg_html)
        self.assertNotIn("<h2>Site Favicon</h2>", cfg_html)
        self.assertNotIn("<h2>Slot Snapshot Backup &amp; Restore</h2>", cfg_html)
        self.assertNotIn("<h2>Protected Factory Reset</h2>", cfg_html)

        fav_html = self.client.get("/system?tab=favicon").get_data(as_text=True)
        self.assertIn('<a class="icms-subnav__tab is-active" href="/system?tab=favicon" aria-current="page">Site Favicon</a>', fav_html)
        self.assertIn("<h2>Site Favicon</h2>", fav_html)
        self.assertNotIn("<h2>Global SiteConfig</h2>", fav_html)
        self.assertNotIn("<h2>Protected Factory Reset</h2>", fav_html)

        snap_html = self.client.get("/system?tab=snapshots").get_data(as_text=True)
        self.assertIn('<a class="icms-subnav__tab is-active" href="/system?tab=snapshots" aria-current="page">Slot Snapshots</a>', snap_html)
        self.assertIn("<h2>Slot Snapshot Backup &amp; Restore</h2>", snap_html)
        self.assertNotIn("<h2>Global SiteConfig</h2>", snap_html)
        self.assertNotIn("<h2>Site Favicon</h2>", snap_html)

        rst_html = self.client.get("/system?tab=reset").get_data(as_text=True)
        self.assertIn('<a class="icms-subnav__tab is-active" href="/system?tab=reset" aria-current="page">Factory Reset</a>', rst_html)
        self.assertIn("<h2>Protected Factory Reset</h2>", rst_html)
        self.assertNotIn("<h2>Global SiteConfig</h2>", rst_html)
        self.assertNotIn("<h2>Slot Snapshot Backup &amp; Restore</h2>", rst_html)

    def test_blueprints_share_settings_subnav_and_sidebar_active_state(self) -> None:
        bp_html = self.client.get("/blueprints").get_data(as_text=True)
        self.assertIn('<a class="icms-subnav__tab is-active" href="/blueprints" aria-current="page">Blueprints (MTV)</a>', bp_html)
        self.assertIn('<a class="nav-link is-active" href="/system" aria-current="page">Site Settings</a>', bp_html)

        new_bp_html = self.client.get("/blueprints/custom/new").get_data(as_text=True)
        self.assertIn(
            '<a class="icms-subnav__tab is-active" href="/blueprints/custom/new" aria-current="page">Custom Blueprint</a>',
            new_bp_html,
        )
        self.assertIn('<a class="nav-link is-active" href="/system" aria-current="page">Site Settings</a>', new_bp_html)

    def test_blueprint_toggle_stays_functional(self) -> None:
        bp_html = self.client.get("/blueprints").get_data(as_text=True)
        match = re.search(r'name="_csrf_token" value="([^"]+)"', bp_html)
        self.assertIsNotNone(match)
        csrf = match.group(1)
        resp = self.client.post("/blueprints/portfolio/toggle", data={"_csrf_token": csrf}, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertIn("Blueprint configuration updated.", body)
        self.assertIn('aria-label="Settings Sections"', body)


if __name__ == "__main__":
    unittest.main()

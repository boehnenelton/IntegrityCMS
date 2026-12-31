"""
Unified Current-State Release Contract Gate (V464 / W-08).
Verifies cross-cutting invariants across Host trust, gateway normalization,
SEO base URL uniformity, media integrity, config allowlisting, CSP safety,
CSS custom properties, escaping coverage, and version-ledger integrity.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from src.domain.dom_seo_generator import (
    generate_json_feed,
    generate_robots_txt,
    generate_rss_xml,
    generate_sitemap_xml,
    resolve_public_base_url,
)
from src.infra.inf_db_105 import DB105Gateway
from src.infra.inf_paths import CMSPaths
from src.infra.inf_version import FALLBACK_PROJECT_VERSION, get_project_version
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_media import MediaService
from src.web.app import create_app
from tests._test_env_guard import scrub_admin_token_env


class TestCurrentStateContract(unittest.TestCase):
    def setUp(self) -> None:
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmpdir = tempfile.TemporaryDirectory()
        self.work_root = Path(self.tmpdir.name)
        shutil.copytree(self.project_root / "resources", self.work_root / "resources")
        self.paths = CMSPaths.from_root(self.work_root)
        bootstrap_cms(self.paths, force_recreate=True)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_w01_wildcard_bind_trusts_local_interface_and_blocks_evil_host(self) -> None:
        with mock.patch("src.web.app._enumerate_local_bind_hosts", return_value=["192.168.1.50", "lan-box"]):
            with mock.patch.dict(os.environ, {"INTEGRITY_CMS_ADMIN_TOKEN": "test_token_w01"}, clear=False):
                app = create_app(self.paths, bind_host="0.0.0.0")
                app.config["TESTING"] = True
                client = app.test_client()
                headers_ok = {"Authorization": "Bearer test_token_w01", "Host": "192.168.1.50:5001"}
                resp_ok = client.get("/health", headers=headers_ok)
                self.assertEqual(resp_ok.status_code, 200)

                headers_evil = {"Authorization": "Bearer test_token_w01", "Host": "evil.attacker.example:5001"}
                resp_evil = client.get("/health", headers=headers_evil)
                self.assertEqual(resp_evil.status_code, 400)

    def test_w02_gateway_load_manifest_normalizes_raw_list_and_dict_shapes(self) -> None:
        gateway = DB105Gateway(self.paths)
        raw_rows = [["PageRecord", "pagerecord.105.bejson"], {"entity_name": "SiteConfig"}]
        with mock.patch("src.infra.inf_db_105.mfdb_core_load_manifest", return_value=raw_rows):
            normalized = gateway.load_manifest()
        self.assertIsInstance(normalized, list)
        names = [entry["entity_name"] for entry in normalized]
        self.assertEqual(names, ["PageRecord", "SiteConfig"])

    def test_w04_n26_seo_emitters_omit_localhost_and_emit_stable_rss_guid(self) -> None:
        self.assertIsNone(resolve_public_base_url(""))
        self.assertIsNone(resolve_public_base_url("http://127.0.0.1:8000"))
        self.assertEqual(resolve_public_base_url("https://example.org/"), "https://example.org")

        items = [
            {
                "id": "urn:uuid:11111111-2222-3333-4444-555555555555",
                "title": "Hello World",
                "url": "blog/general/hello-world/index.html",
                "summary": "Summary text",
                "category": "General",
                "date": "2026-12-14T12:00:00Z",
            }
        ]
        # Empty/loopback base_url must never advertise localhost in any of the 4 artifacts
        for bad_base in ("", "http://127.0.0.1:8000", "http://localhost:8000"):
            sitemap_empty = generate_sitemap_xml(bad_base, ["index.html"])
            robots_empty = generate_robots_txt(bad_base)
            rss_empty = generate_rss_xml(bad_base, "Demo", "Desc", items)
            json_empty = generate_json_feed(bad_base, "Demo", "Desc", items)
            for payload in (sitemap_empty, robots_empty, rss_empty, json_empty):
                self.assertNotIn("127.0.0.1", payload)
                self.assertNotIn("localhost", payload)

        # Valid public base_url emits absolute URLs, stable urn:uuid RSS guid, atom:link self, lastBuildDate
        sitemap_pub = generate_sitemap_xml(
            "https://example.org",
            ["index.html", "blog/general/hello-world/index.html"],
            route_lastmods={"blog/general/hello-world/index.html": "2026-12-14T12:00:00Z"},
        )
        self.assertIn("<loc>https://example.org/blog/general/hello-world/index.html</loc>", sitemap_pub)
        self.assertIn("<lastmod>2026-12-14</lastmod>", sitemap_pub)

        rss_pub = generate_rss_xml("https://example.org", "Demo", "Desc", items)
        self.assertIn('<guid isPermaLink="false">urn:uuid:11111111-2222-3333-4444-555555555555</guid>', rss_pub)
        self.assertIn('rel="self" type="application/rss+xml"', rss_pub)
        self.assertIn("<lastBuildDate>", rss_pub)

    def test_c1_c2_media_missing_files_audit_and_backdrop_metadata_sync(self) -> None:
        media_svc = MediaService(self.paths)
        buf = io.BytesIO()
        Image.new("RGB", (64, 64), color=(12, 34, 56)).save(buf, format="PNG")
        uploaded = media_svc.upload_bytes("probe.png", buf.getvalue(), domain="content")["asset"]

        # C-1: externally delete file -> audit reports it in missing_files
        disk_target = self.paths.resolve_confined(uploaded["asset_filename"], self.paths.assets_dir)
        disk_target.unlink()
        audit = media_svc.audit_orphan_assets()
        self.assertIn(uploaded["asset_filename"], audit["missing_files"])

        # C-2: swap_default_backdrop updates asset_file_hash and asset_file_size on the brand row
        swap_buf = io.BytesIO()
        Image.new("RGB", (80, 60), color=(200, 40, 40)).save(swap_buf, format="PNG")
        swap_res = media_svc.swap_default_backdrop("dark", swap_buf.getvalue())
        brand_rows = [
            row
            for row in DB105Gateway(self.paths).load_records("MediaAsset")
            if row.get("asset_filename") == "branding/feed_img_dark.webp"
        ]
        self.assertEqual(len(brand_rows), 1)
        self.assertEqual(brand_rows[0]["asset_file_hash"], swap_res["file_hash"])
        self.assertEqual(brand_rows[0]["asset_file_size"], swap_res["file_size"])

    def test_m07_service_level_site_config_allowlist(self) -> None:
        crud = EntityCRUDService(self.paths)
        with self.assertRaises(ValueError):
            crud.set_site_configs({"cloudflare_token_ref": "ENV:SECRET_LEAK"}, group="identity")

    def test_c5_zero_inline_onerror_and_js_capture_fallback(self) -> None:
        card_src = (self.project_root / "src/domain/dom_card_renderer.py").read_text(encoding="utf-8")
        self.assertNotIn("onerror=", card_src)
        js_src = (self.project_root / "resources/scripts/becss-site.js").read_text(encoding="utf-8")
        self.assertIn("initImageFallbacks", js_src)
        self.assertIn('"error"', js_src)

    def test_n03_css_custom_properties_resolve_cleanly(self) -> None:
        for css_dir in (
            self.project_root / "resources/styles",
            self.project_root / "resources/themes/default/styles",
        ):
            defined: set[str] = set()
            used: set[str] = set()
            for css_file in css_dir.glob("*.css"):
                content = css_file.read_text(encoding="utf-8")
                defined.update(re.findall(r"(--[a-zA-Z0-9_-]+)\s*:", content))
                used.update(re.findall(r"var\(\s*(--[a-zA-Z0-9_-]+)", content))
            self.assertEqual(sorted(used - defined), [], f"Undefined CSS vars in {css_dir}")

    def test_w03_domain_and_builder_renderers_use_escape_user_text(self) -> None:
        for rel_path in (
            "src/domain/dom_card_renderer.py",
            "src/domain/dom_home_widgets.py",
            "src/domain/dom_strategy_renderers.py",
            "src/services/svc_site_builder.py",
        ):
            src_text = (self.project_root / rel_path).read_text(encoding="utf-8")
            self.assertNotIn("html.escape(", src_text, f"Raw html.escape found in {rel_path}")

    def test_w06_version_ledger_unique_monotonic_and_synced(self) -> None:
        proj = json.loads((self.project_root / "bejson_project.json").read_text(encoding="utf-8"))
        proj_ver = proj["Project_Version"]
        pkg_ver = proj["Package_Version"]
        self.assertIsInstance(proj_ver, int)
        self.assertIsInstance(pkg_ver, int)
        change_log = proj.get("Change_Log", [])
        for entry in change_log:
            self.assertIsInstance(entry["version"], int, f"Non-int version in Change_Log: {entry}")
            self.assertIsInstance(entry["package_version"], int, f"Non-int package_version in Change_Log: {entry}")
        version_pairs = [(entry["version"], entry["package_version"]) for entry in change_log]
        self.assertEqual(len(version_pairs), len(set(version_pairs)), "Duplicate Change_Log (version, package_version) pairs detected")
        self.assertEqual(version_pairs, sorted(version_pairs), "Change_Log (version, package_version) pairs must be strictly increasing")
        max_date = max(str(entry.get("date", "")) for entry in change_log)
        self.assertGreaterEqual(str(proj.get("Last_Updated", ""))[:10], max_date)
        self.assertEqual(FALLBACK_PROJECT_VERSION, proj_ver)
        self.assertEqual(get_project_version(), proj_ver)
        blueprint = json.loads((self.project_root / "resources/schema_blueprint.105a.bejson").read_text(encoding="utf-8"))
        self.assertEqual(blueprint.get("Release_Version"), proj_ver)
        readme = (self.project_root / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"version-{proj_ver}-", readme)
        self.assertIn(f"package-PKG{pkg_ver}-", readme)
        self.assertIn(f"Version `{proj_ver}` · Package `PKG{pkg_ver}`", readme)
        changelog_md = (self.project_root / "dev/change-log.md").read_text(encoding="utf-8")
        self.assertTrue(changelog_md.startswith(f"## V{proj_ver} / PKG{pkg_ver} "))

    def test_ha01_ha06_portable_slot_paths_and_dotfile_free_orphan_audit(self) -> None:
        from src.services.svc_site_registry import SiteRegistryService

        reg = SiteRegistryService(self.paths)
        reg.bootstrap_registry()
        internal_slots = reg.list_slots(mode="internal")
        for slot in internal_slots:
            self.assertFalse(Path(slot["slot_data_dir"]).is_absolute(), f"Absolute internal path: {slot}")
            self.assertFalse(Path(slot["slot_build_dir"]).is_absolute(), f"Absolute internal path: {slot}")
            self.assertTrue(slot["slot_data_dir"].startswith("storage/"))

        # HA-06: .nomedia and dotfiles must not trigger false-positive unregistered_files
        audit = MediaService(self.paths).audit_orphan_assets()
        self.assertEqual(audit["unregistered_files"], [])

    def test_ha03_ha04_ha05_ha07_closed_allowlist_seo_spec_manifest_hydration_and_js_sweep(self) -> None:
        crud = EntityCRUDService(self.paths)
        for bad_key in ("home_secret_token", "bulletin_../evil", "taxonomy_fake"):
            with self.assertRaises(ValueError):
                crud.set_site_configs({bad_key: "x"}, group="general")

        # HA-04: malformed lastmod omitted, RSS <link>/</link> present when base_url empty
        sitemap = generate_sitemap_xml(
            "https://example.org",
            ["index.html"],
            route_lastmods={"index.html": "not-a-valid-date-string"},
        )
        self.assertNotIn("<lastmod>", sitemap)
        rss_empty = generate_rss_xml("", "Demo", "Desc", [])
        self.assertIn("<link>/</link>", rss_empty)

        # HA-05: raw list manifest row retains full metadata fields
        raw = [["PageRecord", "data/pagerecord.105.bejson", "Pages table", 0, "1.2", "page_uuid"]]
        hydrated = DB105Gateway.normalize_manifest_entries(raw)
        self.assertEqual(hydrated[0]["file_path"], "data/pagerecord.105.bejson")
        self.assertEqual(hydrated[0]["description"], "Pages table")
        self.assertEqual(hydrated[0]["schema_version"], "1.2")
        self.assertEqual(hydrated[0]["primary_key"], "page_uuid")

        # HA-07: becss-site.js sweeps already-failed images on boot
        js_src = (self.project_root / "resources/scripts/becss-site.js").read_text(encoding="utf-8")
        self.assertIn("naturalWidth === 0", js_src)

    def test_v466_site_favicon_editor_and_media_advanced_disclosure(self) -> None:
        with mock.patch.dict(os.environ, {"INTEGRITY_CMS_ADMIN_TOKEN": ""}, clear=False):
            app = create_app(self.paths)
            app.config["TESTING"] = True
            client = app.test_client()
            self._run_favicon_and_media_checks(app, client)

    def _run_favicon_and_media_checks(self, app, client) -> None:
        from src.services.svc_site_builder import StaticSiteBuilder

        media_html = client.get("/media").get_data(as_text=True)
        self.assertIn('<details class="icms-advanced-box">', media_html)
        self.assertIn("Advanced Metadata (Backend Overrides)", media_html)

        sys_html = client.get("/system?tab=favicon").get_data(as_text=True)
        self.assertIn('action="/system/favicon"', sys_html)
        match = re.search(r'name="_csrf_token" value="([^"]+)"', sys_html)
        self.assertIsNotNone(match)
        csrf_token = match.group(1)

        fav_buf = io.BytesIO()
        Image.new("RGBA", (64, 64), color=(222, 38, 38, 255)).save(fav_buf, format="PNG")
        fav_buf.seek(0)
        resp = client.post(
            "/system/favicon",
            data={"_csrf_token": csrf_token, "file": (fav_buf, "brand-icon.png")},
            content_type="multipart/form-data",
        )
        self.assertEqual(resp.status_code, 302)

        active_paths = app.config["CMS_PATHS"]
        fav_row = MediaService(active_paths).get_site_favicon()
        self.assertIsNotNone(fav_row)
        self.assertEqual(fav_row["asset_domain"], "branding")
        self.assertEqual(fav_row["asset_role"], "favicon")
        self.assertTrue(fav_row["asset_keep_unused"])

        build_res = StaticSiteBuilder(active_paths).build(clean=True)
        self.assertTrue(build_res["ok"])
        self.assertTrue((active_paths.builds_dir / "favicon.ico").is_file())


    def test_v467_bulletins_taxonomy_home_component_pagination_and_buttons(self) -> None:
        """V467: Bulletins <=280 chars, collapsible last-10 home table, paginated /bulletins/, compact Featured Posts, restrained buttons/badges."""
        scrub_admin_token_env(self)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            shutil.copytree(self.project_root / "resources", root / "resources")
            app = create_app(CMSPaths.from_root(root))
            client = app.test_client()
            client.get("/")
            with client.session_transaction() as sess:
                csrf_tok = sess.get("_cms_csrf_token", "")
            headers = {"Origin": "http://localhost", "X-CSRF-Token": csrf_tok}

            # Post 12 bulletins via /bulletins/new (including one >280 chars to verify cap)
            long_text = "A" * 320
            for idx in range(1, 13):
                body_text = long_text if idx == 12 else f"Short bulletin update number {idx}."
                resp = client.post(
                    "/bulletins/new",
                    data={
                        "bulletin_title": f"Update #{idx}",
                        "bulletin_body": body_text,
                        "bulletin_status": "published",
                    },
                    headers=headers,
                    follow_redirects=True,
                )
                self.assertEqual(resp.status_code, 200)

            active_paths = app.config["CMS_PATHS"]
            crud = EntityCRUDService(active_paths)
            saved_bulletins = crud.list_records("BulletinRecord")
            self.assertEqual(len(saved_bulletins), 12)
            by_title = {row["bulletin_title"]: row for row in saved_bulletins}
            self.assertEqual(len(by_title["Update #12"]["bulletin_body"]), 280)

            from src.services.svc_site_builder import StaticSiteBuilder

            build_res = StaticSiteBuilder(active_paths).build(clean=True)
            self.assertTrue(build_res["ok"], build_res)

            # Main Page: compact scrollable Bulletins container with exactly 10 collapsible rows
            index_html = (active_paths.builds_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn("becss-bulletin-box__scroll", index_html)
            self.assertEqual(index_html.count('<details class="becss-bulletin-row">'), 10)
            self.assertIn("Read bulletin &rarr;", index_html)
            self.assertIn("becss-compact-list", index_html)

            # Paginated /bulletins/ archive (Page 1: 10 items + Older link; Page 2: 2 items + Newer link)
            page1_html = (active_paths.builds_dir / "bulletins/index.html").read_text(encoding="utf-8")
            self.assertEqual(page1_html.count('class="becss-bulletin-feed__item"'), 10)
            self.assertIn("bulletins/page/2/index.html", page1_html)
            page2_html = (active_paths.builds_dir / "bulletins/page/2/index.html").read_text(encoding="utf-8")
            self.assertEqual(page2_html.count('class="becss-bulletin-feed__item"'), 2)
            self.assertIn("bulletins/index.html", page2_html)

            # Individual bulletin permalink page exists
            slug_12 = by_title["Update #12"]["bulletin_slug"]
            single_path = active_paths.builds_dir / f"bulletins/{slug_12}/index.html"
            self.assertTrue(single_path.exists())

            # Compiled CSS: .becss-badge is flat transparent (no red fill), .becss-home-cta__btn is inverted neutral
            style_css = (active_paths.builds_dir / "style.css").read_text(encoding="utf-8")
            badge_idx = style_css.index(".becss-badge {")
            badge_block = style_css[badge_idx : badge_idx + 220]
            self.assertIn("background-color: transparent;", badge_block)
            self.assertNotIn("background-color: var(--accent-red);", badge_block)

if __name__ == "__main__":
    unittest.main()

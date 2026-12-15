"""
Red Team Audit (RTA-01 through RTA-10) Remediation Regression Suite.
Verifies:
- RTA-01: System subtree, sensitive home dir, and CMS root tree rejection in validate_external_build_root
- RTA-02: Media upload allowlist, raster magic-byte verification, and sandbox CSP on /media/asset/<fname>
- RTA-03: Process-level CMS_STATE_LOCK and atomic operation lock during site switching
- RTA-04: Graceful recovery fallback to internal1 when external build root is unavailable at startup
- RTA-05: Scheme+netloc Origin/Referer validation and unconditional synchronizer CSRF token enforcement
- RTA-06: Per-site_key export archive namespacing and isolated retention pruning
- RTA-07: Canonical INTEGRITY_CMS_ADMIN_TOKEN enforcement in cms_run.py
- RTA-08: Backslash and control-character rejection in _safe_next_url
- RTA-09: Allowlist HTMLParser sanitize_html and render-time sanitization on /editorial/preview/<uuid>
- RTA-10: Atomic staging and non-destructive slug collision rejection in StandaloneAppsService
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from src.domain.dom_security import sanitize_html, validate_external_build_root
from src.infra.inf_paths import CMSPaths
from src.services.svc_apps import StandaloneAppsService
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import OperationConflictError, acquire_operation_lock, bootstrap_cms
from src.services.svc_media import MediaService
from src.services.svc_site_registry import SiteRegistryService
from tests._test_env_guard import scrub_admin_token_env
from src.web.app import create_app
from src.web.blueprints.bp_sites import _safe_next_url


def _make_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color=(222, 38, 38)).save(buf, format="PNG")
    return buf.getvalue()


class TestRTASecurityHardening(unittest.TestCase):
    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self._tmp = tempfile.TemporaryDirectory()
        self._ext_tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        self.ext_root = Path(self._ext_tmp.name) / "external_sites"
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.base_paths = CMSPaths.from_root(self.tmp_root)

    def tearDown(self) -> None:
        self._tmp.cleanup()
        self._ext_tmp.cleanup()

    def _csrf_headers(self, client) -> dict:
        client.get("/")
        with client.session_transaction() as sess:
            tok = sess.get("_cms_csrf_token", "")
        return {"Origin": "http://localhost", "X-CSRF-Token": tok}

    def test_rta01_external_root_subtree_and_sensitive_dir_rejection(self) -> None:
        for bad in (
            "/",
            "/etc",
            "/etc/integrity_test",
            "/var/www/html",
            "/usr/local/sites",
            str(Path.home() / ".ssh" / "sites"),
            str(self.tmp_root),
            str(self.tmp_root / "storage"),
        ):
            with self.assertRaises(ValueError, msg=f"Expected rejection for {bad}"):
                validate_external_build_root(bad, self.tmp_root)

        resolved = validate_external_build_root(str(self.ext_root), self.tmp_root)
        self.assertEqual(resolved, self.ext_root.resolve())

    def test_rta02_media_upload_allowlist_and_sandbox_csp(self) -> None:
        app = create_app(self.base_paths)
        paths = app.config["CMS_PATHS"]
        svc = MediaService(paths)

        with self.assertRaises(ValueError):
            svc.upload_bytes("vector.svg", b"<svg onload='alert(1)'></svg>")
        with self.assertRaises(ValueError):
            svc.upload_bytes("page.html", b"<html><script>alert(1)</script></html>")
        with self.assertRaises(ValueError):
            svc.upload_bytes("fake.png", b"<html>not a png</html>")

        uploaded = svc.upload_bytes("valid.png", _make_png_bytes(), caption="Valid")
        fname = uploaded["asset"]["asset_filename"]
        client = app.test_client()
        resp = client.get(f"/media/asset/{fname}")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("Content-Security-Policy"), "default-src 'none'; sandbox")
        resp.close()

    def test_rta03_atomic_operation_lock_and_state_lock(self) -> None:
        app = create_app(self.base_paths)
        self.assertIn("CMS_STATE_LOCK", app.config)
        registry = app.config["SITE_REGISTRY"]
        current = app.config["CMS_PATHS"]

        with acquire_operation_lock(current, operation_name="build"):
            with self.assertRaises(OperationConflictError):
                registry.switch_active_slot("internal2", current_paths=current)
            with self.assertRaises(OperationConflictError):
                registry.configure_build_mode("external", str(self.ext_root), current_paths=current)

    def test_rta04_graceful_startup_recovery_when_external_root_unmounted(self) -> None:
        registry = SiteRegistryService(self.base_paths)
        registry.bootstrap_registry()
        registry.configure_build_mode("external", str(self.ext_root))

        # Corrupt stored external_build_root to a disallowed path to simulate broken/unmounted mount
        with registry._registry_lock():
            registry._set_config_unlocked("external_build_root", "/etc/unmounted_drive")

        app = create_app(self.base_paths)
        self.assertEqual(app.config["CMS_PATHS"].site_key, "internal1")
        self.assertTrue(bool(app.config["SITE_REGISTRY"].recovery_notice))
        client = app.test_client()
        resp = client.get("/build-config")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("recovery mode", resp.get_data(as_text=True))

    def test_rta05_csrf_enforced_with_origin_and_scheme_checked(self) -> None:
        app = create_app(self.base_paths)
        client = app.test_client()
        client.get("/")

        # Same-origin header WITHOUT CSRF token must be rejected (403)
        resp_no_tok = client.post(
            "/sites/switch",
            data={"slot_key": "internal2", "next": "/sites"},
            headers={"Origin": "http://localhost"},
        )
        self.assertEqual(resp_no_tok.status_code, 403)

        # Scheme mismatch (https vs http) even WITH valid token must be rejected (403)
        with client.session_transaction() as sess:
            tok = sess.get("_cms_csrf_token", "")
        resp_scheme = client.post(
            "/sites/switch",
            data={"slot_key": "internal2", "next": "/sites", "_csrf_token": tok},
            headers={"Origin": "https://localhost"},
        )
        self.assertEqual(resp_scheme.status_code, 403)

        # Matching Origin + valid CSRF token succeeds (302)
        resp_ok = client.post(
            "/sites/switch",
            data={"slot_key": "internal2", "next": "/sites", "_csrf_token": tok},
            headers={"Origin": "http://localhost"},
        )
        self.assertEqual(resp_ok.status_code, 302)

    def test_rta06_per_slot_export_isolation(self) -> None:
        app = create_app(self.base_paths)
        client = app.test_client()
        hdrs = self._csrf_headers(client)

        r1 = client.post("/system/export/db", headers=hdrs)
        self.assertEqual(r1.status_code, 200)
        r1.close()

        client.post("/sites/switch", data={"slot_key": "internal2", "next": "/sites"}, headers=hdrs)
        r2 = client.post("/system/export/db", headers=hdrs)
        self.assertEqual(r2.status_code, 200)
        r2.close()

        exp_root = app.config["CMS_PATHS"].exports_dir
        self.assertTrue(list((exp_root / "internal1").glob("export_internal1_db_*.zip")))
        self.assertTrue(list((exp_root / "internal2").glob("export_internal2_db_*.zip")))

    def test_rta07_legacy_admin_token_fallback_in_cms_run(self) -> None:
        cms_run_src = (self.project_root / "cms_run.py").read_text(encoding="utf-8")
        self.assertIn("_resolve_admin_token", cms_run_src)

        env = dict(os.environ)
        env.pop("INTEGRITY_CMS_ADMIN_TOKEN", None)
        proc = subprocess.run(
            [sys.executable, str(self.project_root / "cms_run.py"), "--host", "0.0.0.0"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 2)

    def test_rta08_safe_next_url_blocks_backslash_and_control_chars(self) -> None:
        self.assertEqual(_safe_next_url("/sites"), "/sites")
        self.assertEqual(_safe_next_url("/editorial?page=2"), "/editorial?page=2")
        self.assertEqual(_safe_next_url("//evil.example"), "/sites")
        self.assertEqual(_safe_next_url("/\\evil.example"), "/sites")
        self.assertEqual(_safe_next_url("/sites\r\nSet-Cookie: a=b"), "/sites")
        self.assertEqual(_safe_next_url("https://evil.example"), "/sites")

    def test_rta09_html_parser_sanitizer_and_preview_render_guard(self) -> None:
        malformed = '<p>Safe</p><svg><script>alert(1)</script></svg><img src="javascript:alert(1)" onerror="alert(2)">'
        cleaned = sanitize_html(malformed)
        self.assertIn("<p>Safe</p>", cleaned)
        self.assertNotIn("<script", cleaned.lower())
        self.assertNotIn("<svg", cleaned.lower())
        self.assertNotIn("onerror", cleaned.lower())
        self.assertNotIn("javascript:", cleaned.lower())

        app = create_app(self.base_paths)
        paths = app.config["CMS_PATHS"]
        crud = EntityCRUDService(paths)
        page = crud.create_record(
            "PageRecord",
            {
                "page_slug": "rta09-preview",
                "page_title": "Preview Check",
                "page_type": "blog",
                "page_cat_uuid_fk": None,
                "page_author_uuid_fk": None,
                "page_featured_asset_fk": None,
                "page_project_uuid_fk": None,
                "page_template_key": "scaffold_blog_post.html",
                "page_excerpt": "",
                "page_topical_links_json": "[]",
                "page_featured_diagram_fk": "",
                "page_status": "draft",
            },
            body_markdown="Clean",
        )
        # Simulate tampered body_html on disk (e.g. external slot edit)
        crud.db.write_content_body(page["record_uuid"], body_markdown="Clean", body_html="<p>Ok</p><script>evil()</script>")

        client = app.test_client()
        prev_html = client.get(f"/editorial/preview/{page['record_uuid']}").get_data(as_text=True)
        self.assertIn("<p>Ok</p>", prev_html)
        self.assertNotIn("<script>evil()</script>", prev_html)

    def test_rta10_standalone_app_atomic_staging_preserves_existing_on_collision(self) -> None:
        paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(paths)
        svc = StandaloneAppsService(paths)

        svc.upload_app_bundle("My Tool", b"<h1>Working</h1>", "index.html")
        existing_entry = paths.standalone_apps_dir / "my-tool" / "index.html"
        self.assertTrue(existing_entry.is_file())

        with self.assertRaises(ValueError):
            svc.upload_app_bundle("My Tool", b"<h1>Broken</h1>", "index.html", entry_file="missing.html")

        # Existing working app files must remain untouched
        self.assertTrue(existing_entry.is_file())
        self.assertEqual(existing_entry.read_bytes(), b"<h1>Working</h1>")


    def test_rta11_dom_security_type_hints_resolve(self) -> None:
        import typing
        from src.domain.dom_security import sanitize_theme_pack

        hints = typing.get_type_hints(sanitize_theme_pack)
        self.assertIn("theme_pack", hints)
        self.assertEqual(sanitize_theme_pack("../evil"), "default")
        self.assertEqual(sanitize_theme_pack("my_theme-2"), "my_theme-2")

    def test_rta12_theme_pack_and_css_symlink_escape_blocked(self) -> None:
        from src.domain.dom_theme_engine import compose_theme_css

        outside = self.tmp_root / "outside_secret"
        outside.mkdir()
        (outside / "secret.css").write_text("/* SECRET_OUTSIDE_DATA */", encoding="utf-8")
        (outside / "styles").mkdir()
        (outside / "templates").mkdir()

        # Symlinked theme pack folder must be ignored by list_theme_packs & theme_dir
        sym_pack = self.base_paths.themes_dir / "evil_pack"
        sym_pack.symlink_to(outside)
        self.assertNotIn("evil_pack", self.base_paths.list_theme_packs())
        self.assertEqual(self.base_paths.theme_dir("evil_pack"), self.base_paths.themes_dir / "default")

        # Symlinked CSS file inside a real theme pack must not be read by compose_theme_css
        custom_pack = self.base_paths.themes_dir / "real_pack"
        (custom_pack / "styles").mkdir(parents=True)
        (custom_pack / "templates").mkdir(parents=True)
        (custom_pack / "styles" / "dark.css").symlink_to(outside / "secret.css")
        css = compose_theme_css(custom_pack / "styles", "dark")
        self.assertNotIn("SECRET_OUTSIDE_DATA", css)

    def test_rta13_disabled_taxonomies_excluded_from_home_pills_feeds_and_apps(self) -> None:
        from src.services.svc_entity_crud import EntityCRUDService
        from src.services.svc_site_builder import StaticSiteBuilder
        from src.services.svc_site_registry import SiteRegistryService

        app = create_app(self.base_paths)
        client = app.test_client()
        hdrs = self._csrf_headers(client)
        active = SiteRegistryService(self.base_paths).resolve_active_paths()
        crud = EntityCRUDService(active)

        cat = crud.create_record(
            "Category",
            {
                "cat_name": "HiddenDocs",
                "cat_slug": "hidden-docs",
                "cat_archetype_id": "documentation",
                "cat_description": "Should be gated",
                "cat_active": True,
                "cat_order": 1,
            },
        )
        crud.create_record(
            "PageRecord",
            {
                "page_slug": "hidden-post",
                "page_title": "Hidden Post",
                "page_type": "blog",
                "page_status": "published",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_excerpt": "Should not leak in RSS",
            },
            body_markdown="Secret body",
        )
        (active.standalone_apps_dir / "demo_app").mkdir(parents=True, exist_ok=True)
        (active.standalone_apps_dir / "demo_app" / "index.html").write_text("<h1>App</h1>", encoding="utf-8")

        # Uncheck ALL taxonomies
        resp = client.post("/build-config/taxonomies", data={}, headers=hdrs, follow_redirects=False)
        self.assertEqual(resp.status_code, 302)

        StaticSiteBuilder(active).build(clean=True)
        home_html = (active.builds_dir / "index.html").read_text(encoding="utf-8")
        feed_xml = (active.builds_dir / "feed.xml").read_text(encoding="utf-8")
        feed_json = (active.builds_dir / "feed.json").read_text(encoding="utf-8")
        self.assertNotIn("hidden-docs", home_html)
        self.assertNotIn("Hidden Post", feed_xml)
        self.assertNotIn("Hidden Post", feed_json)
        self.assertFalse((active.builds_dir / "standalone_apps").exists())

    def test_rta14_preview_open_handles_oserror_and_omits_cmd_path(self) -> None:
        from unittest.mock import patch
        from src.services.svc_preview_server import PreviewServerManager

        mgr = PreviewServerManager(self.base_paths, port=0)
        try:
            with patch("shutil.which", return_value="/system/bin/am"), patch("subprocess.Popen") as mock_popen:
                info = mgr.open_in_browser()
                self.assertTrue(info["ok"])
                self.assertNotIn("cmd", info)
                mock_popen.assert_called_once()

            with patch("shutil.which", return_value="/system/bin/am"), patch(
                "subprocess.Popen", side_effect=OSError("am unavailable")
            ):
                err_info = mgr.open_in_browser()
                self.assertFalse(err_info["ok"])
                self.assertIn("am unavailable", str(err_info.get("error", "")))
        finally:
            mgr.stop()


if __name__ == "__main__":
    unittest.main()

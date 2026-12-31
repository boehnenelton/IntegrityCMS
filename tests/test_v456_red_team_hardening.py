"""Red-team security & concurrency hardening regression tests (V456 / PKG121)."""

from __future__ import annotations

import io
import os
import shutil
import tempfile
import unittest
from tests._test_helpers import stage_bootstrapped_cms_slot, stage_resources
import zipfile
from pathlib import Path
from unittest import mock

from src.web import web_admin_shell_renderer as inf_web_shell
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from tests._test_env_guard import scrub_admin_token_env
from src.web.app import create_app


class TestV456RedTeamHardening(unittest.TestCase):
    """Verify V456 adversarial red-team remediations."""

    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        self.paths = stage_bootstrapped_cms_slot(self.project_root, self.tmp_root)
        inf_web_shell.reset_auth_rate_limits()

    def tearDown(self) -> None:
        inf_web_shell.reset_auth_rate_limits()
        self._tmp.cleanup()

    def test_zero_inline_styles_in_blueprints_and_strict_csp_header(self) -> None:
        blueprints_dir = self.project_root / "src" / "web" / "blueprints"
        for bp_file in sorted(blueprints_dir.glob("*.py")):
            text = bp_file.read_text(encoding="utf-8")
            self.assertNotIn("style='", text, msg=f"Inline single-quoted style found in {bp_file.name}")
            self.assertNotIn('style="', text, msg=f"Inline double-quoted style found in {bp_file.name}")

        app = create_app(paths=self.paths)
        client = app.test_client()
        resp = client.get("/")
        csp = resp.headers.get("Content-Security-Policy", "")
        self.assertIn("style-src 'self'", csp)
        self.assertNotIn("unsafe-inline", csp)

    def test_publish_download_zip_excludes_symlinks(self) -> None:
        result = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(result["ok"])
        secret_file = self.tmp_root / "outside_secret.txt"
        secret_file.write_text("TOP_SECRET_DATA", encoding="utf-8")
        symlink_path = self.paths.builds_dir / "leaked_link.txt"
        symlink_path.symlink_to(secret_file)

        app = create_app(paths=self.paths)
        client = app.test_client()
        with client.get("/publish/download-zip") as resp:
            self.assertEqual(resp.status_code, 200)
            with zipfile.ZipFile(io.BytesIO(resp.data), "r") as zf:
                names = set(zf.namelist())
        self.assertIn("index.html", names)
        self.assertNotIn("leaked_link.txt", names)

    def test_set_site_configs_atomic_batch_and_no_duplicate_keys(self) -> None:
        crud = EntityCRUDService(self.paths)
        crud.set_site_configs({"site_title": "Hardened CMS", "site_description": "on"}, group="general")
        crud.set_site_configs({"site_title": "Hardened CMS v2", "site_description": "off"}, group="general")
        rows = [row for row in crud.list_records("SiteConfig") if row.get("sys_key") == "site_description"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["sys_value"], "off")

    def test_session_cookie_secure_env_toggle(self) -> None:
        with mock.patch.dict(os.environ, {"INTEGRITY_CMS_SECURE_COOKIES": "true"}):
            app = create_app(paths=self.paths)
            self.assertTrue(app.config["SESSION_COOKIE_SECURE"])
        with mock.patch.dict(os.environ, {"INTEGRITY_CMS_SECURE_COOKIES": "false"}):
            app = create_app(paths=self.paths)
            self.assertFalse(app.config["SESSION_COOKIE_SECURE"])

    def test_auth_rate_limit_map_stays_bounded_and_isolated_per_app(self) -> None:
        limiter = inf_web_shell.AuthRateLimiter(max_tracked_ips=8)
        for idx in range(25):
            limiter.record_failure(f"10.0.0.{idx}")
        self.assertLessEqual(limiter.tracked_count(), 8)
        app_one = create_app(paths=self.paths)
        app_two = create_app(paths=self.paths)
        self.assertIsNot(
            app_one.extensions["cms_auth_rate_limiter"],
            app_two.extensions["cms_auth_rate_limiter"],
        )


if __name__ == "__main__":
    unittest.main()

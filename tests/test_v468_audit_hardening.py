"""
V468 / PKG135 Deep Audit, Hardening & Red-Team Regression Suite (AH-01..AH-16).
"""

from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest import mock

from src.domain.dom_security import normalize_base_url
from src.domain.dom_seo_generator import resolve_public_base_url
from src.infra.inf_paths import CMSPaths
from src.infra.inf_secrets import load_or_create_session_secret
from src.web.web_admin_shell_renderer import _log_safe, render_admin_shell
from src.services import svc_lifecycle
from src.services.svc_apps import StandaloneAppsService
from src.services.svc_cloudflare import _build_wrangler_env
from src.services.svc_github import GitHubPortfolioService, _GitHubOnlyRedirectHandler
from src.services.svc_lifecycle import (
    OperationConflictError,
    acquire_operation_lock,
    bootstrap_cms,
    factory_reset,
    is_operation_locked,
)
from src.services.svc_media import MediaService
from src.services.svc_site_builder import PUBLIC_SITE_HEADERS, StaticSiteBuilder
from src.web.app import create_app
from tests._test_env_guard import scrub_admin_token_env


class TestV468AuditHardening(unittest.TestCase):
    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        shutil.copytree(Path(__file__).resolve().parents[1] / "resources", self.root / "resources")
        self.paths = CMSPaths.from_root(self.root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # AH-01 base_url
    def test_base_url_rejects_breakout_payloads(self) -> None:
        for bad in ('https://x.com/"><script>1</script>', "https://x.com/a b", "https://u:p@x.com", "https://x.com/?q=1",
                    "javascript:alert(1)", "https://x.com/\\evil", "https://x.com:99999", "ftp://x.com"):
            with self.assertRaises(ValueError, msg=bad):
                normalize_base_url(bad)
            self.assertIsNone(resolve_public_base_url(bad), bad)
        self.assertEqual(normalize_base_url("https://example.com/"), "https://example.com")
        self.assertEqual(normalize_base_url(""), "")

    # AH-02 lock self-healing
    def test_empty_lock_recovers_and_live_foreign_pid_is_not_stolen(self) -> None:
        self.paths.tmp_dir.mkdir(parents=True, exist_ok=True)
        lock = self.paths.build_lock_path
        lock.write_text("")
        old = time.time() - 60
        os.utime(lock, (old, old))
        self.assertFalse(is_operation_locked(self.paths))
        lock.write_text(json.dumps({"pid": 4242}))
        with mock.patch.object(svc_lifecycle.os, "kill", side_effect=PermissionError):
            self.assertTrue(is_operation_locked(self.paths))
        self.assertTrue(lock.exists())

    def test_lock_release_never_removes_foreign_lock(self) -> None:
        with acquire_operation_lock(self.paths, "a"):
            self.paths.build_lock_path.write_text(json.dumps({"pid": os.getpid(), "token": "someone-else"}))
        self.assertTrue(self.paths.build_lock_path.exists())
        self.paths.build_lock_path.unlink()
        with self.assertRaises(OperationConflictError):
            with acquire_operation_lock(self.paths, "x"):
                with acquire_operation_lock(self.paths, "y"):
                    pass

    # AH-03 reset backup + rollback
    def test_factory_reset_backs_up_and_rolls_back_on_failure(self) -> None:
        marker = self.paths.assets_dir / "content" / "keep.txt"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("precious")
        result = factory_reset(self.paths)
        backup = Path(result["backup_dir"])
        self.assertTrue((backup / "assets" / "content" / "keep.txt").exists())
        self.assertFalse(marker.exists())
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("second")
        with mock.patch.object(svc_lifecycle, "bootstrap_cms", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                factory_reset(self.paths)
        self.assertEqual(marker.read_text(), "second")
        self.assertTrue(self.paths.manifest_path.exists())

    # AH-04 wrangler env
    def test_wrangler_env_excludes_unrelated_secrets(self) -> None:
        with mock.patch.dict(os.environ, {"INTEGRITY_CMS_ADMIN_TOKEN": "adm", "GITHUB_TOKEN": "gh", "OPENAI_KEY_1": "oa", "PATH": "/usr/bin"}):
            env = _build_wrangler_env("cf-token")
        self.assertEqual(env["CLOUDFLARE_API_TOKEN"], "cf-token")
        self.assertNotIn("INTEGRITY_CMS_ADMIN_TOKEN", env)
        self.assertNotIn("GITHUB_TOKEN", env)
        self.assertNotIn("OPENAI_KEY_1", env)
        self.assertIn("PATH", env)

    # AH-05 github
    def test_github_redirect_and_shape_hardening(self) -> None:
        handler = _GitHubOnlyRedirectHandler()
        req = urllib.request.Request("https://api.github.com/x", headers={"Authorization": "Bearer t"})
        with self.assertRaises(urllib.error.HTTPError) as err_ctx:
            handler.redirect_request(req, io.BytesIO(b""), 302, "Found", {}, "https://evil.example/steal")
        err_ctx.exception.close()
        svc = GitHubPortfolioService(self.paths)
        self.assertFalse(svc.import_user_repos("octocat", fetcher=lambda url: {"message": "rate limited"})["ok"])
        res = svc.import_user_repos("octocat", fetcher=lambda url: [
            "junk", {"name": "r1", "html_url": "javascript:alert(1)", "homepage": "https://ok.example", "description": "d" * 999}])
        self.assertEqual(res["imported_count"], 1)
        row = svc.crud.list_records("ProjectShowcase")[-1]
        self.assertEqual(row["project_github_url"], "")
        self.assertEqual(row["project_demo_url"], "https://ok.example")
        self.assertLessEqual(len(row["project_sub"]), 300)

    # AH-06 apps
    def test_app_zip_flatten_and_case_collision(self) -> None:
        svc = StandaloneAppsService(self.paths)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("myapp/index.html", "<html>hi</html>")
            zf.writestr("__MACOSX/._x", "junk")
        svc.upload_app_bundle("Flat App", buf.getvalue(), "a.zip")
        self.assertTrue((self.paths.standalone_apps_dir / "flat-app" / "index.html").is_file())
        buf2 = io.BytesIO()
        with zipfile.ZipFile(buf2, "w") as zf:
            zf.writestr("index.html", "a")
            zf.writestr("Index.HTML", "b")
        with self.assertRaises(ValueError):
            svc.upload_app_bundle("Dupe", buf2.getvalue(), "b.zip")
        with self.assertRaises(ValueError):
            svc.upload_app_bundle("Flat App", buf.getvalue(), "a.zip")

    # AH-07 media signatures
    def test_media_signature_checks(self) -> None:
        svc = MediaService(self.paths)
        with self.assertRaises(ValueError):
            svc.upload_bytes("evil.pdf", b"<html><script>alert(1)</script></html>")
        with self.assertRaises(ValueError):
            svc.upload_bytes("bad.json", b"{not json")
        with self.assertRaises(ValueError):
            svc.upload_bytes("fake.mp4", b"hello world, not a video")
        ok = svc.upload_bytes("doc.pdf", b"%PDF-1.7\n%%EOF")
        self.assertFalse(ok["deduplicated"])
        self.assertFalse(list(self.paths.assets_dir.rglob("*.part")))

    # AH-08 secret persistence
    def test_session_secret_persists_with_private_mode(self) -> None:
        first = load_or_create_session_secret(self.paths.storage_dir)
        self.assertEqual(first, load_or_create_session_secret(self.paths.storage_dir))
        self.assertEqual(len(first), 64)
        self.assertEqual((self.paths.storage_dir / ".session_secret").stat().st_mode & 0o077, 0)

    # AH-09 shell
    def test_flash_and_log_sanitization_and_csp(self) -> None:
        self.assertEqual(_log_safe("a\r\nINJECTED"), "a  INJECTED")
        app = create_app(self.paths)
        app.config["TESTING"] = True
        with app.test_request_context("/"):
            page = render_admin_shell("T", "", {}, flash_msg="x" * 900, flash_level='err" onmouseover="x')
        self.assertIn("flash-info", page)
        self.assertNotIn("onmouseover", page)
        self.assertLess(page.count("x"), 400)
        resp = app.test_client().get("/health")
        csp = resp.headers["Content-Security-Policy"]
        for token in ("base-uri 'none'", "form-action 'self'", "object-src 'none'"):
            self.assertIn(token, csp)
        self.assertEqual(resp.headers["Cross-Origin-Opener-Policy"], "same-origin")

    # AH-10 catch-all 500
    def test_unhandled_exception_returns_opaque_500(self) -> None:
        app = create_app(self.paths)
        app.testing = False

        @app.route("/_boom")
        def _boom():
            raise KeyError("/secret/path/leak")

        resp = app.test_client().get("/_boom", headers={"Accept": "application/json"})
        self.assertEqual(resp.status_code, 500)
        self.assertNotIn("leak", resp.get_data(as_text=True))
        self.assertIn("reference", resp.get_json()["error"])

    # AH-11 public _headers
    def test_build_emits_security_headers_file(self) -> None:
        res = StaticSiteBuilder(self.paths).build()
        self.assertTrue(res["ok"])
        headers = (self.paths.builds_dir / "_headers").read_text()
        self.assertEqual(headers, PUBLIC_SITE_HEADERS)
        self.assertIn("script-src 'self'", headers)
        self.assertIn("/standalone_apps/*", headers)

    # AH-12 base_url via admin route
    def test_system_config_rejects_payload_base_url(self) -> None:
        app = create_app(self.paths)
        app.config["TESTING"] = True
        client = app.test_client()
        client.get("/")
        with client.session_transaction() as sess:
            tok = sess["_cms_csrf_token"]
        resp = client.post("/system/config", data={"base_url": 'https://x.com/"><script>'},
                           headers={"Origin": "http://localhost", "X-CSRF-Token": tok})
        self.assertEqual(resp.status_code, 302)
        with client.session_transaction() as sess:
            self.assertEqual(sess.get("_cms_flash", {}).get("level"), "err")


if __name__ == "__main__":
    unittest.main()

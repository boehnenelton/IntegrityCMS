"""
V458 / PKG124 Regression Suite:
Covers Logging & Observability (LOG-01..LOG-06) and File System & Storage Hygiene (FS-01..FS-06).
"""

from __future__ import annotations

import io
import os
import shutil
import tempfile
import unittest
from tests._test_helpers import stage_resources
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image

from src.infra.inf_logging import configure_logging, redact_secret
from src.infra.inf_paths import CMSPaths
from src.services.svc_cloudflare import deploy_to_cloudflare_pages
from src.services.svc_lifecycle import OperationConflictError, acquire_operation_lock, bootstrap_cms
from src.services.svc_media import MediaService, thumbnail_filename
from src.services.svc_site_builder import StaticSiteBuilder
from src.services.svc_site_registry import SiteRegistryService
from src.web.app import create_app
from tests._test_env_guard import scrub_admin_token_env


def _png_bytes(color=(222, 38, 38)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color=color).save(buf, format="PNG")
    return buf.getvalue()


class TestV458LoggingAndStorageHygiene(unittest.TestCase):
    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self._tmp = tempfile.TemporaryDirectory(prefix="icms_v458_")
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        stage_resources(self.project_root, self.tmp_root)
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)
        self.app = create_app(self.paths)
        self.client = self.app.test_client()
        self.active_paths = SiteRegistryService(self.paths).resolve_active_paths()

    def tearDown(self) -> None:
        preview_mgr = self.app.config.get("PREVIEW_MANAGER")
        if preview_mgr is not None:
            preview_mgr.stop()
        self._tmp.cleanup()

    def _csrf_headers(self) -> dict[str, str]:
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        with self.client.session_transaction() as sess:
            tok = sess.get("_cms_csrf_token", "")
        return {"Origin": "http://localhost", "X-CSRF-Token": tok}

    def test_log01_log03_rotating_log_health_and_request_id(self) -> None:
        configure_logging(self.active_paths)
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["active_slot"], self.active_paths.site_key)
        self.assertTrue(resp.headers.get("X-Request-ID"))
        self.assertTrue((self.active_paths.tmp_dir / "integrity_cms.log").exists())

    def test_log02_log06_security_rejection_logging_and_cloudflare_redaction(self) -> None:
        self.assertEqual(redact_secret("token=sec123 failed", "sec123"), "token=[REDACTED] failed")
        with self.assertLogs("src.web.web_admin_shell_renderer", level="WARNING") as captured:
            resp = self.client.post("/publish/theme", data={"active_theme": "light"})
            self.assertEqual(resp.status_code, 403)
        self.assertTrue(any("CSRF rejected" in line for line in captured.output))

        StaticSiteBuilder(self.active_paths).build(clean=True)
        fake_proc = MagicMock(returncode=1, stdout="deploying with super_secret_cf_tok", stderr="err super_secret_cf_tok")
        with patch.dict(os.environ, {"CLOUDFLARE_API_TOKEN": "super_secret_cf_tok"}), patch(
            "src.services.svc_cloudflare.shutil.which", return_value="/usr/bin/wrangler"
        ), patch("src.services.svc_cloudflare.subprocess.run", return_value=fake_proc):
            res = deploy_to_cloudflare_pages(self.active_paths, project_name="demo-site")
        self.assertFalse(res["ok"])
        self.assertNotIn("super_secret_cf_tok", res["stdout"])
        self.assertNotIn("super_secret_cf_tok", res["stderr"])
        self.assertIn("[REDACTED]", res["stderr"])

    def test_log04_fs02_build_log_preserved_on_lock_and_stale_staging_swept(self) -> None:
        self.active_paths.tmp_dir.mkdir(parents=True, exist_ok=True)
        self.active_paths.build_log_path.write_text("ACTIVE_IN_FLIGHT_LOG\n", encoding="utf-8")
        with acquire_operation_lock(self.active_paths, "simulated_busy"):
            with self.assertRaises(OperationConflictError):
                StaticSiteBuilder(self.active_paths).build(clean=True)
        self.assertIn("ACTIVE_IN_FLIGHT_LOG", self.active_paths.build_log_path.read_text(encoding="utf-8"))

        stale_stage = self.active_paths.builds_dir.parent / ".build_staging_999999"
        stale_prev = self.active_paths.builds_dir.parent / ".build_prev_999999"
        stale_stage.mkdir(parents=True, exist_ok=True)
        stale_prev.mkdir(parents=True, exist_ok=True)
        res = StaticSiteBuilder(self.active_paths).build(clean=True)
        self.assertTrue(res["ok"])
        self.assertFalse(stale_stage.exists())
        self.assertFalse(stale_prev.exists())
        self.assertTrue(any(f"[slot={self.active_paths.site_key}]" in line for line in res["log"]))

    def test_fs01_fs05_domain_scoped_thumbs_and_immutable_resources_backdrop(self) -> None:
        svc = MediaService(self.active_paths)
        brand_res = svc.upload_bytes("hero.png", _png_bytes((222, 38, 38)), domain="branding")
        content_res = svc.upload_bytes("hero.png", _png_bytes((20, 120, 220)), domain="content")
        brand_thumb = self.active_paths.thumbs_dir / thumbnail_filename(brand_res["asset"]["asset_filename"])
        content_thumb = self.active_paths.thumbs_dir / thumbnail_filename(content_res["asset"]["asset_filename"])
        self.assertNotEqual(brand_thumb, content_thumb)
        self.assertTrue(brand_thumb.exists())
        self.assertTrue(content_thumb.exists())

        svc.delete_asset(content_res["asset"]["record_uuid"])
        self.assertFalse(content_thumb.exists())
        self.assertTrue(brand_thumb.exists())

        # FS-05: swap_default_backdrop must NOT mutate resources/themes/default/assets/
        res_backdrop = self.active_paths.default_brand_assets_dir / "feed_img_light.webp"
        before_bytes = res_backdrop.read_bytes() if res_backdrop.exists() else None
        svc.swap_default_backdrop("light", _png_bytes((10, 200, 10)))
        after_bytes = res_backdrop.read_bytes() if res_backdrop.exists() else None
        self.assertEqual(before_bytes, after_bytes)
        self.assertTrue((self.active_paths.assets_dir / "branding" / "feed_img_light.webp").exists())

    def test_fs03_fs04_fs06_nomedia_beignore_and_atomic_unique_exports(self) -> None:
        self.assertTrue((self.project_root / ".beignore").exists())
        self.assertTrue((self.active_paths.assets_dir / ".nomedia").exists())
        self.assertTrue((self.active_paths.builds_dir.parent / ".nomedia").exists())

        headers = self._csrf_headers()
        r1 = self.client.post("/system/export/db", headers=headers)
        r2 = self.client.post("/system/export/db", headers=headers)
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)
        r1.close()
        r2.close()
        slot_exports = self.active_paths.exports_dir / self.active_paths.site_key
        zips = list(slot_exports.glob(f"export_{self.active_paths.site_key}_db_*.zip"))
        tmps = list(slot_exports.glob("*.tmp"))
        self.assertGreaterEqual(len(zips), 2)
        self.assertEqual(tmps, [])


if __name__ == "__main__":
    unittest.main()

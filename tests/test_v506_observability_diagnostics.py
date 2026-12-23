"""
V506 / PKG174 Regression Suite:
Audit #13 (Logging, Observability & Diagnostics) Remediation (OBS-01..OBS-08).
"""

from __future__ import annotations

import errno
import logging
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import cms_cli
from src.infra.inf_db_105 import DB105Gateway
from src.infra.inf_logging import configure_logging, reset_log_context, set_log_context
from src.infra.inf_paths import CMSPaths
from src.infra.inf_version import FALLBACK_PROJECT_VERSION, get_project_version
from src.services.svc_file_picker import _scan_directory_entries, get_allowed_picker_roots
from src.services.svc_lifecycle import acquire_operation_lock, bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from src.services.svc_site_registry import SiteRegistryService
from src.web.app import create_app
from tests._test_env_guard import scrub_admin_token_env


class TestV506ObservabilityDiagnostics(unittest.TestCase):
    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self._tmp = tempfile.TemporaryDirectory(prefix="icms_v506_")
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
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

    def test_obs01_obs08_utc_formatter_contextvars_and_no_propagation(self) -> None:
        pkg_logger = configure_logging(self.active_paths)
        self.assertFalse(pkg_logger.propagate)
        file_handlers = [
            handler for handler in pkg_logger.handlers
            if getattr(handler, "_integrity_cms_handler", "") == "file"
        ]
        self.assertTrue(file_handlers)
        for handler in file_handlers:
            self.assertIs(handler.formatter.converter, time.gmtime)

        tokens = set_log_context(req_id="abc12345", slot="internal2")
        try:
            test_logger = logging.getLogger("src.tests.obs01")
            test_logger.info("structured-correlation-check")
        finally:
            reset_log_context(tokens)

        log_text = (self.active_paths.tmp_dir / "integrity_cms.log").read_text(encoding="utf-8")
        self.assertIn("req=abc12345 slot=internal2 structured-correlation-check", log_text)

    def test_obs02_ready_endpoint_healthy_locked_and_degraded_503(self) -> None:
        resp_ok = self.client.get("/ready")
        self.assertEqual(resp_ok.status_code, 200)
        data_ok = resp_ok.get_json()
        self.assertTrue(data_ok["ok"])
        self.assertTrue(data_ok["ready"])
        self.assertTrue(data_ok["checks"]["manifest_exists"])
        self.assertTrue(data_ok["checks"]["tmp_writable"])
        self.assertFalse(data_ok["checks"]["recovery_mode"])
        self.assertFalse(data_ok["checks"]["operation_locked"])

        with acquire_operation_lock(self.active_paths, "test_build"):
            resp_locked = self.client.get("/ready")
            self.assertEqual(resp_locked.status_code, 200)
            self.assertTrue(resp_locked.get_json()["checks"]["operation_locked"])

        # Degraded: recovery_mode True -> HTTP 503
        registry = self.app.config["SITE_REGISTRY"]
        registry.recovery_notice = "Simulated external mount offline"
        try:
            resp_deg = self.client.get("/ready")
            self.assertEqual(resp_deg.status_code, 503)
            data_deg = resp_deg.get_json()
            self.assertFalse(data_deg["ok"])
            self.assertFalse(data_deg["ready"])
            self.assertTrue(data_deg["checks"]["recovery_mode"])
        finally:
            registry.recovery_notice = ""

    def test_obs03_request_latency_header_and_error_access_logging(self) -> None:
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.headers.get("X-Request-ID"))
        latency_header = resp.headers.get("X-Response-Time-Ms", "")
        self.assertGreaterEqual(float(latency_header), 0.0)

        with self.assertLogs("src.web.app", level="WARNING") as captured:
            resp_404 = self.client.get("/nonexistent-obs03-probe")
            self.assertEqual(resp_404.status_code, 404)
        self.assertTrue(any("HTTP 404 GET /nonexistent-obs03-probe" in line for line in captured.output))

    def test_obs04_static_site_builder_emits_structured_build_telemetry(self) -> None:
        with self.assertLogs("src.services.svc_site_builder", level="INFO") as captured:
            res = StaticSiteBuilder(self.active_paths).build(clean=True)
        self.assertTrue(res["ok"])
        self.assertTrue(any("Static build started" in line for line in captured.output))
        self.assertTrue(any("Static build completed" in line and "duration_ms=" in line for line in captured.output))

    def test_obs05_aggregated_db_stat_warning_and_picker_root_debug(self) -> None:
        gateway = DB105Gateway(self.active_paths)
        orig_stat = Path.stat

        def _selective_stat(path_obj: Path, *args, **kwargs):
            if path_obj.parent == self.active_paths.site_master_data_dir and path_obj.suffix == ".bejson":
                raise PermissionError("denied")
            return orig_stat(path_obj, *args, **kwargs)

        with patch.object(Path, "stat", autospec=True, side_effect=_selective_stat):
            with self.assertLogs("src.infra.inf_db_105", level="WARNING") as captured:
                sig = gateway._site_master_mtime_sig()
        self.assertGreater(sum(1 for item in sig if item[1] == -1), 1)
        # Aggregated into exactly one warning record instead of N per-entity warnings
        self.assertEqual(len(captured.records), 1)
        self.assertIn("Failed to stat", captured.output[0])

        (self.active_paths.root / "imports").mkdir(parents=True, exist_ok=True)
        with patch("src.services.svc_file_picker._is_forbidden_root_path", return_value=True):
            with self.assertLogs("src.services.svc_file_picker", level="DEBUG") as captured_picker:
                roots = get_allowed_picker_roots(self.active_paths)
        self.assertEqual(roots, [])
        self.assertEqual(len(captured_picker.records), 1)
        self.assertEqual(captured_picker.records[0].levelno, logging.DEBUG)

    def test_obs06_cli_configures_file_logging_with_cli_context(self) -> None:
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            rc = cms_cli.main(["--root", str(self.tmp_root), "lint"])
        self.assertIn(rc, (0, 1))
        self.assertTrue((self.active_paths.tmp_dir / "integrity_cms.log").exists())

    def test_obs07_picker_directory_error_sanitizes_absolute_path(self) -> None:
        secret_path = "/data/data/com.termux/files/home/private_secret_dir"
        err = PermissionError(errno.EACCES, "Permission denied", secret_path)
        with patch("src.services.svc_file_picker.os.scandir", side_effect=err):
            with self.assertLogs("src.services.svc_file_picker", level="WARNING") as captured:
                with self.assertRaises(ValueError):
                    _scan_directory_entries(Path(secret_path), "imports", "", set(), "")
        joined = "\n".join(captured.output)
        self.assertNotIn("/data/data/com.termux", joined)
        self.assertIn("PermissionError", joined)
        self.assertIn(f"errno={errno.EACCES}", joined)

    def test_obs08_version_fallback_logs_warning(self) -> None:
        get_project_version.cache_clear()
        try:
            with patch.object(Path, "read_text", side_effect=OSError("disk error")):
                with self.assertLogs("src.infra.inf_version", level="WARNING") as captured:
                    ver = get_project_version()
            self.assertEqual(ver, FALLBACK_PROJECT_VERSION)
            self.assertTrue(any("Falling back to default project version" in line for line in captured.output))
        finally:
            get_project_version.cache_clear()


if __name__ == "__main__":
    unittest.main()

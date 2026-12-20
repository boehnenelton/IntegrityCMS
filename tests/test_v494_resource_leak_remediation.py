"""
V494 / PKG161 Regression Tests:
Audit #06 Memory & Resource Leak Remediations.
"""

from __future__ import annotations

import io
import tempfile
import unittest
import weakref
from collections import OrderedDict
from pathlib import Path
from unittest import mock

from PIL import Image

from src.infra import inf_db_105, inf_secrets
from src.infra.inf_db_105 import DB105Gateway, clear_db_caches
from src.infra.inf_paths import CMSPaths
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_media import MediaService
from src.services.svc_preview_server import PreviewServerManager, _shutdown_preview_weak


class TestV494ResourceLeakRemediation(unittest.TestCase):
    """Verify bounded caches, preview shutdown hooks, subprocess reaping, and fd/image cleanup."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.paths = CMSPaths(self.root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        clear_db_caches(self.paths.manifest_path)
        self._tmp.cleanup()

    def test_db_caches_are_bounded_lru_and_clearable(self) -> None:
        self.assertIsInstance(inf_db_105._ENTITY_READ_CACHE, OrderedDict)
        self.assertIsInstance(inf_db_105._VERIFY_CACHE, OrderedDict)

        db = DB105Gateway(self.paths)
        db.load_records("SiteConfig")
        db.deep_verify_cached()

        manifest_key = str(self.paths.manifest_path.resolve())
        self.assertIn((manifest_key, "SiteConfig"), inf_db_105._ENTITY_READ_CACHE)
        self.assertIn(manifest_key, inf_db_105._VERIFY_CACHE)

        clear_db_caches(self.paths.manifest_path)
        self.assertNotIn((manifest_key, "SiteConfig"), inf_db_105._ENTITY_READ_CACHE)
        self.assertNotIn(manifest_key, inf_db_105._VERIFY_CACHE)

    def test_bp_system_uses_preview_manager_config_key(self) -> None:
        bp_sys_src = (Path(__file__).resolve().parent.parent / "src/web/blueprints/bp_system.py").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("CMS_PREVIEW_MANAGER", bp_sys_src)
        self.assertIn('current_app.config.get("PREVIEW_MANAGER")', bp_sys_src)

    def test_preview_server_registers_weakref_atexit_and_stops_cleanly(self) -> None:
        mgr = PreviewServerManager(self.paths, host="127.0.0.1", port=0)
        try:
            started = mgr.start()
            self.assertTrue(started.get("ok"))
            self.assertTrue(mgr.is_running)
            self.assertTrue(mgr._atexit_registered)

            _shutdown_preview_weak(weakref.ref(mgr))
            self.assertFalse(mgr.is_running)
        finally:
            mgr.stop()

    def test_preview_open_in_browser_uses_reaped_subprocess_run(self) -> None:
        mgr = PreviewServerManager(self.paths, host="127.0.0.1", port=0)
        try:
            mgr.start()
            with mock.patch("src.services.svc_preview_server.shutil.which", return_value="/system/bin/am"):
                fake_proc = mock.MagicMock()
                with mock.patch("src.services.svc_preview_server.subprocess.Popen", return_value=fake_proc) as mock_popen:
                    result = mgr.open_in_browser()
                    self.assertTrue(result.get("ok"))
                    self.assertEqual(result.get("launcher"), "am_chrome")
                    mock_popen.assert_called_once()
                    fake_proc.wait.assert_called_once_with(timeout=5)
        finally:
            mgr.stop()

    def test_media_favicon_and_backdrop_close_derived_images_cleanly(self) -> None:
        buf = io.BytesIO()
        with Image.new("RGBA", (32, 32), (222, 38, 38, 255)) as sample:
            sample.save(buf, format="PNG")
        png_bytes = buf.getvalue()

        media_svc = MediaService(self.paths)
        fav_res = media_svc.set_site_favicon("icon.png", png_bytes)
        self.assertTrue(Path(fav_res["path"]).is_file())

        back_res = media_svc.swap_default_backdrop("dark", png_bytes)
        self.assertTrue(Path(back_res["path"]).is_file())

    def test_session_secret_closes_raw_fd_when_fdopen_fails(self) -> None:
        storage_dir = self.root / "fd_leak_test"
        storage_dir.mkdir(parents=True, exist_ok=True)
        closed_fds: list[int] = []
        real_close = inf_secrets.os.close

        def _spy_close(fd_num: int) -> None:
            closed_fds.append(fd_num)
            real_close(fd_num)

        with mock.patch("src.infra.inf_secrets.os.fdopen", side_effect=OSError("fdopen failed")):
            with mock.patch("src.infra.inf_secrets.os.close", side_effect=_spy_close):
                with self.assertRaises(OSError):
                    inf_secrets.load_or_create_session_secret(storage_dir)
        self.assertEqual(len(closed_fds), 1)


if __name__ == "__main__":
    unittest.main()

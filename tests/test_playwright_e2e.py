"""
Playwright E2E & Visual Verification Suite for IntegrityCMS.
Uses native Termux Chromium (termux_playwright) and live feed monitor (attach_live_feed).
Verifies:
- Flask Admin routes across Desktop (1280x800) and Mobile Portrait (360x780)
- Zero console errors, zero uncaught pageerrors, zero HTTP >= 400 responses
- Zero horizontal overflow (scrollWidth <= innerWidth)
- BECSS Tri-Color computed styles and interactive static site build -> preview server flow
"""

from __future__ import annotations

import shutil
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path

try:
    from termux_playwright import launch_sync, sync_playwright_termux
    _PLAYWRIGHT_BACKEND = "termux"
except ImportError:
    launch_sync = None  # type: ignore[assignment]
    sync_playwright_termux = None  # type: ignore[assignment]
    try:
        from playwright.sync_api import sync_playwright as sync_playwright_termux  # type: ignore[no-redef]

        def launch_sync(playwright_instance, headless: bool = True):  # type: ignore[no-redef]
            return playwright_instance.chromium.launch(headless=headless)

        _PLAYWRIGHT_BACKEND = "standard"
    except ImportError:
        _PLAYWRIGHT_BACKEND = ""
_HAS_TERMUX_PLAYWRIGHT = bool(_PLAYWRIGHT_BACKEND)
from werkzeug.serving import make_server

from src.infra.inf_paths import CMSPaths
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_preview_server import PreviewServerManager
from src.services.svc_site_builder import StaticSiteBuilder
from tests._test_env_guard import scrub_admin_token_env
from src.web.app import create_app


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _attach_monitor_if_available(browser_page) -> None:
    monitor_root = "/storage/emulated/0/Admin/System/playwright_monitor"
    if monitor_root not in sys.path:
        sys.path.insert(0, monitor_root)
    try:
        from feed_helper import attach_live_feed  # type: ignore

        attach_live_feed(browser_page)
    except ImportError:
        pass


@unittest.skipUnless(_HAS_TERMUX_PLAYWRIGHT, "Neither termux_playwright nor playwright.sync_api is installed in this environment")
class TestPlaywrightE2E(unittest.TestCase):
    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self.temp_dir_handle = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.temp_root = Path(self.temp_dir_handle.name)
        shutil.copytree(self.project_root / "resources", self.temp_root / "resources")
        self.cms_paths = CMSPaths.from_root(self.temp_root)
        bootstrap_cms(self.cms_paths)
        StaticSiteBuilder(self.cms_paths).build()

        self.flask_app = create_app(self.cms_paths)
        self.admin_port = _find_free_port()
        self.admin_server = make_server("127.0.0.1", self.admin_port, self.flask_app, threaded=True)
        self.admin_thread = threading.Thread(target=self.admin_server.serve_forever, daemon=True)
        self.admin_thread.start()

        self.preview_port = _find_free_port()
        self.preview_server = PreviewServerManager(self.cms_paths, host="127.0.0.1", port=self.preview_port)
        self.preview_server.start()

    def tearDown(self) -> None:
        self.preview_server.stop()
        self.admin_server.shutdown()
        self.temp_dir_handle.cleanup()

    def _audit_page_health(self, browser_page, url: str) -> None:
        console_errors = []
        page_errors = []
        failed_responses = []

        def _on_console(msg) -> None:
            if msg.type == "error":
                console_errors.append(msg.text)

        def _on_pageerror(err) -> None:
            page_errors.append(str(err))

        def _on_response(resp) -> None:
            if resp.status >= 400:
                failed_responses.append(f"{resp.status} {resp.url}")

        browser_page.on("console", _on_console)
        browser_page.on("pageerror", _on_pageerror)
        browser_page.on("response", _on_response)
        try:
            response = browser_page.goto(url, wait_until="domcontentloaded", timeout=30000)
            self.assertIsNotNone(response, f"No response for {url}")
            self.assertLess(response.status, 400, f"HTTP {response.status} on {url}")

            overflow_metrics = browser_page.evaluate(
                "() => ({ scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth })"
            )
            self.assertLessEqual(
                overflow_metrics["scrollWidth"],
                overflow_metrics["innerWidth"],
                f"Horizontal overflow on {url}: {overflow_metrics}",
            )
            self.assertEqual(console_errors, [], f"Console errors on {url}: {console_errors}")
            self.assertEqual(page_errors, [], f"Page errors on {url}: {page_errors}")
            self.assertEqual(failed_responses, [], f"HTTP >=400 subresources on {url}: {failed_responses}")
        finally:
            browser_page.remove_listener("console", _on_console)
            browser_page.remove_listener("pageerror", _on_pageerror)
            browser_page.remove_listener("response", _on_response)

    def test_admin_and_static_preview_playwright_e2e(self) -> None:
        admin_base = f"http://127.0.0.1:{self.admin_port}"
        preview_base = f"http://127.0.0.1:{self.preview_port}"

        admin_routes = (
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
        preview_routes = (
            "/index.html",
            "/blog/index.html",
            "/projects/index.html",
            "/videos/index.html",
            "/apps/index.html",
            "/gallery/index.html",
            "/media/index.html",
        )

        with sync_playwright_termux() as playwright_instance:
            browser = launch_sync(playwright_instance, headless=True)
            try:
                # 1. Desktop 1280x800 Admin + Interactive Build
                desktop_context = browser.new_context(viewport={"width": 1280, "height": 800})
                desktop_page = desktop_context.new_page()
                _attach_monitor_if_available(desktop_page)

                for route_path in admin_routes:
                    self._audit_page_health(desktop_page, f"{admin_base}{route_path}")

                # Verify BECSS dark canvas & red accent button in Admin
                desktop_page.goto(f"{admin_base}/", wait_until="domcontentloaded", timeout=30000)
                becss_colors = desktop_page.evaluate(
                    """() => {
                        const bodyBg = getComputedStyle(document.body).backgroundColor;
                        const buildBtn = document.querySelector('button.btn-red');
                        const btnBg = buildBtn ? getComputedStyle(buildBtn).backgroundColor : '';
                        return { bodyBg, btnBg };
                    }"""
                )
                self.assertEqual(becss_colors["bodyBg"], "rgb(6, 6, 6)")
                self.assertEqual(becss_colors["btnBg"], "rgb(222, 38, 38)")

                # Interactive click: trigger Build from topbar
                desktop_page.click("button.btn-red")
                desktop_page.wait_for_load_state("domcontentloaded", timeout=30000)
                self.assertIn("IntegrityCMS", desktop_page.content())
                desktop_context.close()

                # 2. Mobile Portrait 360x780 Admin + Static Preview
                mobile_context = browser.new_context(viewport={"width": 360, "height": 780})
                mobile_page = mobile_context.new_page()
                _attach_monitor_if_available(mobile_page)

                self._audit_page_health(mobile_page, f"{admin_base}/")
                self._audit_page_health(mobile_page, f"{admin_base}/editorial")
                self._audit_page_health(mobile_page, f"{admin_base}/system")

                for preview_path in preview_routes:
                    self._audit_page_health(mobile_page, f"{preview_base}{preview_path}")
                    broken_images = mobile_page.evaluate(
                        """() => Array.from(document.images)
                            .filter(img => !img.complete || img.naturalWidth === 0)
                            .map(img => img.getAttribute('src'))"""
                    )
                    self.assertEqual(broken_images, [], f"Broken images on {preview_path}: {broken_images}")

                mobile_context.close()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()

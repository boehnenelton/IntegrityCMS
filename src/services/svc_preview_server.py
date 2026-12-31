# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service: Local Static Preview Server Manager (default port 8000).
Serves the active site slot's build directory on a background daemon thread with
synchronized start/stop/status lifecycle and local Chrome browser launch (Android Termux `am start` + desktop fallback).
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import logging
import re

LOGGER = logging.getLogger(__name__)
import atexit
import functools
import weakref
import http.server
import shutil
import socketserver
import subprocess
import threading
import webbrowser
from pathlib import Path
from typing import Dict, Optional

from src.infra.inf_paths import CMSPaths


_PREVIEW_ALLOWED_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "[::1]"})


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    """Static preview handler: no directory listings, loopback Host only (DNS-rebinding guard), nosniff."""

    def log_message(self, log_format: str, *log_arguments: object) -> None:
        """Record log output for message."""
        return

    def list_directory(self, path: str) -> None:  # type: ignore[override]
        """List directory."""
        self.send_error(404, "Directory listing disabled")
        return None

    def end_headers(self) -> None:
        """Perform end headers on _QuietHandler."""
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _host_is_trusted(self) -> bool:
        """Perform host is trusted on _QuietHandler."""
        raw_host = (self.headers.get("Host") or "").strip().lower()
        hostname = raw_host.split("]", 1)[0] + "]" if raw_host.startswith("[") else raw_host.split(":", 1)[0]
        return hostname in _PREVIEW_ALLOWED_HOSTS

    def do_GET(self) -> None:
        """Perform do GET on _QuietHandler."""
        if not self._host_is_trusted():
            self.send_error(400, "Untrusted Host header")
            return
        if self.path == "/favicon.ico" and not (Path(self.directory) / "favicon.ico").exists():
            self.send_response(204)
            self.end_headers()
            return
        super().do_GET()


class _ReusableTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    """Threaded so a single stalled (slowloris) client cannot freeze the preview for everyone else."""

    allow_reuse_address = True
    daemon_threads = True


def _shutdown_preview_weak(mgr_ref: "weakref.ReferenceType[PreviewServerManager]") -> None:
    """Perform shutdown preview weak."""
    mgr = mgr_ref()
    if mgr is not None:
        mgr.stop()


class PreviewServerManager:
    """Manages a lightweight background HTTP server for the active build directory."""

    def __init__(self, paths: CMSPaths, host: str = "127.0.0.1", port: int = 8000) -> None:
        """Initialize PreviewServerManager."""
        self.paths = paths
        self.host = host
        self.port = port
        self._server: Optional[_ReusableTCPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.RLock()
        self._atexit_registered = False

    @property
    def is_running(self) -> bool:
        """Return the is running property value."""
        with self._lock:
            return self._server is not None and self._thread is not None and self._thread.is_alive()

    def start(self, port: Optional[int] = None) -> Dict[str, object]:
        """Perform start on PreviewServerManager."""
        with self._lock:
            if self.is_running:
                return self.status()
            try:
                target_port = self.port if port is None else int(port)
            except (TypeError, ValueError):
                return {
                    "ok": False,
                    "running": False,
                    "error": f"Invalid preview port: {port!r}",
                    "host": self.host,
                    "port": self.port
                }
            if target_port < 0 or target_port > 65535:
                return {
                    "ok": False,
                    "running": False,
                    "error": f"Port out of range (0-65535): {target_port}",
                    "host": self.host,
                    "port": target_port
                }
            self.paths.builds_dir.mkdir(parents=True, exist_ok=True)
            handler = functools.partial(_QuietHandler, directory=str(self.paths.builds_dir))
            try:
                self._server = _ReusableTCPServer((self.host, target_port), handler)
            except OSError as exc:
                self._server = None
                LOGGER.warning("Preview server failed to bind %s:%s: %s", self.host, target_port, exc)
                return {
                    "ok": False,
                    "running": False,
                    "error": f"Preview server could not bind to port {target_port}.",
                    "host": self.host,
                    "port": target_port,
                }
            self.port = self._server.server_address[1]
            self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
            self._thread.start()
            if not self._atexit_registered:
                atexit.register(_shutdown_preview_weak, weakref.ref(self))
                self._atexit_registered = True
            server_status = self.status()
            server_status["ok"] = True
            return server_status

    def stop(self) -> Dict[str, object]:
        """Perform stop on PreviewServerManager."""
        with self._lock:
            if self._server is not None:
                try:
                    self._server.shutdown()
                    self._server.server_close()
                finally:
                    self._server = None
            if self._thread is not None:
                self._thread.join(timeout=2)
                self._thread = None
            server_status = self.status()
            server_status["ok"] = True
            return server_status

    def rebind(self, new_paths: CMSPaths) -> Dict[str, object]:
        """Atomically stop the preview server and rebind its target CMSPaths under self._lock."""
        with self._lock:
            status = self.stop()
            self.paths = new_paths
            return status

    def open_in_browser(self) -> Dict[str, object]:
        """Launch Chrome via Android/Termux `am start` (or desktop webbrowser fallback) to the local preview URL."""
        with self._lock:
            if not self.is_running:
                started = self.start()
                if not started.get("ok", True):
                    return {
                        "ok": False,
                        "launcher": "none",
                        "url": "",
                        "error": str(started.get("error", "Start failed"))
                    }
            url = f"http://{self.host}:{self.port}/"
        am_bin = shutil.which("am")
        try:
            if am_bin:
                cmd = [
                    am_bin,
                    "start",
                    "-a",
                    "android.intent.action.VIEW",
                    "-d",
                    url,
                    "-n",
                    "com.android.chrome/com.google.android.apps.chrome.Main",
                ]
                proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                wait_fn = getattr(proc, "wait", None)
                if callable(wait_fn):
                    wait_fn(timeout=5)
                return {"ok": True, "launcher": "am_chrome", "url": url}
            webbrowser.open(url)
            return {"ok": True, "launcher": "webbrowser", "url": url}
        except (OSError, subprocess.SubprocessError) as exc:
            LOGGER.warning("Preview browser launch failed url=%s: %s", url, exc)
            raw_msg = getattr(exc, "strerror", None) or str(exc) or "Could not launch local preview browser."
            safe_msg = re.sub(r"(?:/[^\s:'\"]+)+", "<path>", raw_msg).strip()
            return {
                "ok": False,
                "launcher": "am_chrome" if am_bin else "webbrowser",
                "url": url,
                "error": safe_msg or "Could not launch local preview browser.",
            }

    def status(self) -> Dict[str, object]:
        """Perform status on PreviewServerManager."""
        with self._lock:
            running = self.is_running
            return {
                "running": running,
                "host": self.host,
                "port": self.port,
                "url": f"http://{self.host}:{self.port}/" if running else "",
                "directory": str(self.paths.builds_dir),
            }

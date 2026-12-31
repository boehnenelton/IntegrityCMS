# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5/6 Web Application Factory for IntegrityCMS (Hardened).
- Initializes SiteRegistryService (storage/site_registry MFDB v1.40) and routes CMS_PATHS to the active slot
- Falls back cleanly to internal1 recovery mode if an external build root is unmounted/unavailable at boot
- Synchronizes mutable multi-site runtime state with CMS_STATE_LOCK (RLock)
- Mounts Lib_PY/IntegrityCMS MTV routes under /mtv so / is never shadowed
- Raises MAX_CONTENT_LENGTH to 50 MiB for media and HTML5 app ZIP uploads
- Registers app-level error handlers for MFDBCoreError (409), OperationConflictError (409), and ValueError (400)
"""

from __future__ import annotations

# RELATIONAL_ID: b791ed69-95ba-433b-9cc3-47159f0c940f
from src.infra.inf_version import get_project_version

VERSION = get_project_version()

import hmac
import html
import logging
import re
import os
import secrets
import socket
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, List, Optional, Set, Tuple

from flask import Flask, Response, abort, g, jsonify, redirect, request, session
from werkzeug.exceptions import HTTPException

from src.lib import ensure_libraries_105

ensure_libraries_105()
from web.routes.blueprints import blueprints_bp as mtv_blueprints_bp
from web.routes.custom_builder import custom_builder_bp as mtv_custom_builder_bp
from web.routes.exporter import exporter_bp as mtv_exporter_bp

from src.infra.inf_db_105 import MFDBCoreError
from src.infra.inf_logging import (
    configure_logging,
    redact_sensitive_text,
    reset_log_context,
    set_log_context,
)
from src.infra.inf_paths import CMSPaths
from src.infra.inf_secrets import SecretVaultResolver, load_or_create_session_secret
from src.web.web_admin_shell_renderer import (
    clear_session_authentication,
    mark_session_authenticated,
    register_auth_guard,
    render_admin_shell,
    render_login_page,
    set_session_flash,
)
from src.services.svc_lifecycle import OperationConflictError, is_operation_locked
from src.services.svc_preview_server import PreviewServerManager
from src.services.svc_site_registry import SiteRegistryService
from src.web.blueprints.bp_apps import bp_apps
from src.web.blueprints.bp_archetypes import bp_archetypes
from src.web.blueprints.bp_bulletins import bp_bulletins
from src.web.blueprints.bp_dashboard import bp_dashboard
from src.web.blueprints.bp_docs import bp_docs
from src.web.blueprints.bp_editorial import bp_editorial
from src.web.blueprints.bp_editorial_categories import bp_editorial_categories
from src.web.blueprints.bp_home_editor import bp_home_editor
from src.web.blueprints.bp_media import bp_media
from src.web.blueprints.bp_portfolio import bp_portfolio
from src.web.blueprints.bp_publisher import bp_publisher
from src.web.blueprints.bp_sites import bp_sites
from src.web.blueprints.bp_system import bp_system
from src.web.blueprints.bp_video_hub import bp_video_hub
from src.web.blueprints.bp_gallery import bp_gallery
from src.web.blueprints.bp_widgets import bp_widgets
from src.web.ui_components import safe_local_redirect_target, redirect_with_flash, wants_html_response

LOGGER = logging.getLogger(__name__)
SLOW_REQUEST_THRESHOLD_MS = 500.0


def _probe_outbound_local_ip() -> str:
    """Perform probe outbound local ip."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 80))
            local_ip = str(probe.getsockname()[0]).strip().lower()
            return "" if local_ip == "0.0.0.0" else local_ip
    except OSError as exc:
        LOGGER.debug("Outbound local IP probe unavailable: %s", type(exc).__name__)
        return ""


def _add_ip_variants(target: Set[str], ip_addr: str) -> None:
    """Perform add ip variants."""
    clean_ip = ip_addr.strip().lower()
    if not clean_ip or clean_ip in ("0.0.0.0", "::"):
        return
    target.add(clean_ip)
    if ":" in clean_ip and not clean_ip.startswith("["):
        target.add(f"[{clean_ip}]")


def _enumerate_local_bind_hosts() -> List[str]:
    """Return local hostnames and non-wildcard interface IPs for wildcard-bind Host validation."""
    discovered: Set[str] = set()
    try:
        hostname = socket.gethostname().strip().lower()
        if hostname:
            discovered.add(hostname)
            for addr_info in socket.getaddrinfo(hostname, None):
                _add_ip_variants(discovered, str(addr_info[4][0]))
    except OSError as exc:
        LOGGER.debug("Local hostname resolution unavailable: %s", type(exc).__name__)
    _add_ip_variants(discovered, _probe_outbound_local_ip())
    return sorted(discovered)


def _probe_tmp_writable(tmp_dir: Path) -> bool:
    """Verify the active slot tmp/ directory exists and accepts atomic writes."""
    try:
        tmp_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=str(tmp_dir), prefix=".ready_probe_", delete=True) as probe:
            probe.write(b"ok")
            probe.flush()
        return True
    except OSError:
        return False


def _log_request_outcome(method: str, path: str, status_code: int, duration_ms: float) -> None:
    """Emit structured latency/error telemetry for non-static HTTP responses."""
    if path.startswith("/admin-assets/") or path == "/favicon.ico":
        return
    if duration_ms >= SLOW_REQUEST_THRESHOLD_MS:
        LOGGER.warning("Slow request %s %s status=%d duration_ms=%.2f", method, path, status_code, duration_ms)
        return
    if status_code >= 500:
        LOGGER.error("HTTP %d %s %s duration_ms=%.2f", status_code, method, path, duration_ms)
        return
    if status_code >= 400:
        LOGGER.warning("HTTP %d %s %s duration_ms=%.2f", status_code, method, path, duration_ms)


def _register_request_hooks(app: Flask) -> None:
    """Attach request correlation IDs, contextvars logging bindings, and latency telemetry."""

    @app.before_request
    def _assign_request_id() -> None:
        """Perform assign request id."""
        g.request_id = secrets.token_hex(8)
        g.req_start = time.perf_counter()
        with app.config["CMS_STATE_LOCK"]:
            active_paths = app.config["CMS_PATHS"]
            g.cms_paths = active_paths
            g.preview_manager = app.config.get("PREVIEW_MANAGER")
        g._log_ctx_tokens = set_log_context(req_id=g.request_id, slot=active_paths.site_key)

    @app.after_request
    def _attach_request_telemetry(response: Response) -> Response:
        """Perform attach request telemetry."""
        req_id = getattr(g, "request_id", "")
        if req_id:
            response.headers["X-Request-ID"] = req_id
        start_ts = getattr(g, "req_start", None)
        if start_ts is not None:
            duration_ms = round((time.perf_counter() - start_ts) * 1000.0, 2)
            response.headers["X-Response-Time-Ms"] = f"{duration_ms:.2f}"
            _log_request_outcome(request.method, request.path, response.status_code, duration_ms)
        return response

    @app.teardown_request
    def _clear_request_log_context(_exc: Optional[BaseException]) -> None:
        """Clear request log context."""
        reset_log_context(getattr(g, "_log_ctx_tokens", None))
        g._log_ctx_tokens = None


def _register_health_routes(app: Flask) -> None:
    """Register liveness (/health) and readiness (/ready) operational probes."""

    @app.route("/health")
    def _health_check() -> Any:
        """Handle GET /health (health check)."""
        active_paths = app.config["CMS_PATHS"]
        return jsonify({"ok": True, "version": VERSION, "active_slot": active_paths.site_key})

    @app.route("/ready")
    def _readiness_check() -> Any:
        """Handle GET /ready (readiness check)."""
        with app.config["CMS_STATE_LOCK"]:
            active_paths = app.config["CMS_PATHS"]
            registry = app.config.get("SITE_REGISTRY")
        manifest_exists = active_paths.manifest_path.is_file()
        tmp_writable = _probe_tmp_writable(active_paths.tmp_dir)
        recovery_mode = bool(getattr(registry, "recovery_notice", "")) if registry is not None else False
        operation_locked = is_operation_locked(active_paths)
        ready = manifest_exists and tmp_writable and not recovery_mode
        payload = {
            "ok": ready,
            "ready": ready,
            "version": VERSION,
            "active_slot": active_paths.site_key,
            "checks": {
                "manifest_exists": manifest_exists,
                "tmp_writable": tmp_writable,
                "recovery_mode": recovery_mode,
                "operation_locked": operation_locked,
            },
        }
        return jsonify(payload), (200 if ready else 503)


def _register_auth_routes(app: Flask) -> None:
    """Register browser /login and /logout session authentication routes."""

    @app.route("/login", methods=["GET", "POST"])
    def _admin_login() -> Any:
        """Handle GET/POST /login (admin login)."""
        expected_token = SecretVaultResolver().resolve_pointer("ENV:INTEGRITY_CMS_ADMIN_TOKEN") or ""
        next_target = safe_local_redirect_target(request.values.get("next", "/"))
        if request.method == "GET":
            return Response(
                render_login_page(next_path=next_target, token_configured=bool(expected_token)),
                mimetype="text/html"
            )
        if not expected_token:
            return redirect("/")
        limiter = app.extensions.get("cms_auth_rate_limiter")
        client_ip = str(request.remote_addr or "unknown")
        if limiter is not None and limiter.is_limited(client_ip):
            abort(429)
        supplied = str(request.form.get("admin_token", "") or "").strip()
        if supplied and hmac.compare_digest(supplied, expected_token):
            if limiter is not None:
                limiter.clear_failures(client_ip)
            mark_session_authenticated(session, expected_token)
            set_session_flash("Signed in to IntegrityCMS.")
            return redirect(next_target)
        if limiter is not None:
            limiter.record_failure(client_ip)
        return redirect_with_flash("/login", "Invalid admin token.", "err")

    @app.route("/logout", methods=["POST"])
    def _admin_logout() -> Any:
        """Handle POST /logout (admin logout)."""
        clear_session_authentication(session)
        return redirect_with_flash("/login", "Signed out.")


_CLIENT_ABS_PATH_RE = re.compile(r'''(?:[A-Za-z]:\\[^\s'"<>]+|/(?:[A-Za-z0-9._-]+/)+[A-Za-z0-9._-]*)''')


def _sanitize_client_error_message(raw_message: str, fallback: str) -> str:
    """Redact absolute filesystem paths and control characters before sending 4xx error text to clients."""
    cleaned = redact_sensitive_text(str(raw_message or "")).replace("\r", " ").replace("\n", " ").strip()
    if not cleaned:
        return fallback
    cleaned = _CLIENT_ABS_PATH_RE.sub("[path]", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > 240:
        cleaned = cleaned[:237].rstrip() + "..."
    return cleaned or fallback


def create_app(paths: Optional[CMSPaths] = None, bind_host: Optional[str] = None) -> Flask:
    """Create and configure the unified IntegrityCMS Flask Admin application."""
    base_paths = paths or CMSPaths.from_root()
    registry = SiteRegistryService(base_paths)
    registry.bootstrap_registry()
    resolved_paths = registry.resolve_startup_paths()

    app = Flask(__name__)
    app.config["SECRET_KEY"] = (
        os.environ.get("MTV_SCAFFOLD_SECRET_KEY")
        or load_or_create_session_secret(base_paths.storage_dir)
    )
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = os.environ.get(
        "INTEGRITY_CMS_SECURE_COOKIES",
        ""
    ).strip().lower() in ("1", "true", "yes")
    app.config["MTV_OUTPUT_ROOT"] = str((resolved_paths.exports_dir / resolved_paths.site_key).resolve())
    app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50 MiB upload cap
    app.config["CMS_STATE_LOCK"] = threading.RLock()
    app.config["SITE_REGISTRY"] = registry
    app.config["CMS_PATHS"] = resolved_paths
    app.config["PREVIEW_MANAGER"] = PreviewServerManager(resolved_paths, host="127.0.0.1", port=8000)
    if bind_host:
        clean_bind = bind_host.strip().lower()
        trusted = list(app.config.get("TRUSTED_HOSTS") or [])
        if clean_bind in ("0.0.0.0", "::", "[::]"):
            trusted.extend(_enumerate_local_bind_hosts())
        elif clean_bind:
            trusted.append(clean_bind)
        if trusted:
            app.config["TRUSTED_HOSTS"] = sorted(set(trusted))

    configure_logging(resolved_paths)
    register_auth_guard(app, resolved_paths)
    _register_request_hooks(app)
    _register_error_handlers(app)
    _register_auth_routes(app)
    _register_health_routes(app)

    @app.route("/favicon.ico")
    def _favicon_no_content() -> Tuple[str, int]:
        """Handle GET /favicon.ico (favicon no content)."""
        return ("", 204)

    @app.route("/admin-assets/admin.js")
    def _admin_shell_script() -> Response:
        """Handle GET /admin-assets/admin.js (admin shell script)."""
        script_path = resolved_paths.scripts_dir / "admin-shell.js"
        if not script_path.exists():
            return Response("", status=200, mimetype="application/javascript")
        resp = Response(script_path.read_text(encoding="utf-8"), status=200, mimetype="application/javascript")
        resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp

    @app.route("/admin-assets/admin.css")
    def _admin_shell_stylesheet() -> Response:
        """Handle GET /admin-assets/admin.css (admin shell stylesheet)."""
        css_path = resolved_paths.scripts_dir / "admin-shell.css"
        if not css_path.exists():
            return Response("", status=200, mimetype="text/css")
        resp = Response(css_path.read_text(encoding="utf-8"), status=200, mimetype="text/css")
        resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp

    _register_blueprints(app)
    return app


def _register_error_handlers(app: Flask) -> None:
    """Attach structured HTML/JSON error handlers to the Flask application."""

    def _negotiated_error(message: str, code: str, status_code: int) -> Any:
        """Perform negotiated error."""
        if wants_html_response():
            body = (
                f'<div class="card flash-err"><h2>Error {status_code}</h2>'
                f'<p>{html.escape(message)}</p>'
                '<p><a class="btn" href="/">Return to Dashboard</a></p></div>'
            )
            return render_admin_shell(
                f"Error {status_code}",
                body,
                {"active_slot": app.config["CMS_PATHS"].site_key}
            ), status_code
        return jsonify({"error": message, "code": code}), status_code

    def _log_error(label: str, exc: Exception) -> None:
        """Record log output for error."""
        LOGGER.warning(
            "%s %s %s: %s",
            label,
            request.method,
            request.path,
            exc,
        )

    @app.errorhandler(MFDBCoreError)
    def _handle_mfdb_error(exc: MFDBCoreError) -> Any:
        """Handle mfdb error."""
        _log_error("MFDBCoreError", exc)
        safe_msg = _sanitize_client_error_message(
            str(exc), "Database integrity conflict. Please retry or check server logs."
        )
        return _negotiated_error(safe_msg, "MFDB_INTEGRITY_CONFLICT", 409)

    @app.errorhandler(OperationConflictError)
    def _handle_conflict_error(exc: OperationConflictError) -> Any:
        """Handle conflict error."""
        _log_error("OperationConflictError", exc)
        safe_msg = _sanitize_client_error_message(
            str(exc), "Another operation is currently active for this slot."
        )
        return _negotiated_error(safe_msg, "OPERATION_LOCKED", 409)

    @app.errorhandler(ValueError)
    def _handle_value_error(exc: ValueError) -> Any:
        """Handle value error."""
        _log_error("ValueError", exc)
        safe_msg = _sanitize_client_error_message(str(exc), "Invalid request parameters.")
        return _negotiated_error(safe_msg, "BAD_REQUEST", 400)

    @app.errorhandler(Exception)
    def _handle_unexpected_error(exc: Exception) -> Any:
        """Catch-all: never leak tracebacks, paths, or internals; correlate via X-Request-ID."""
        if isinstance(exc, HTTPException):
            return exc
        if app.debug or app.testing:
            raise exc
        req_id = getattr(g, "request_id", "-")
        LOGGER.error(
            "Unhandled %s %s %s",
            type(exc).__name__,
            request.method,
            request.path,
            exc_info=exc,
        )
        return _negotiated_error(f"Internal server error (reference {req_id}).", "INTERNAL_ERROR", 500)


def _register_blueprints(app: Flask) -> None:
    """Register all CMS Admin and /mtv blueprints in deterministic order."""
    for blueprint in (
        bp_dashboard,
        bp_sites,
        bp_archetypes,
        bp_bulletins,
        bp_editorial,
        bp_editorial_categories,
        bp_home_editor,
        bp_widgets,
        bp_docs,
        bp_portfolio,
        bp_video_hub,
        bp_gallery,
        bp_media,
        bp_apps,
        bp_publisher,
        bp_system,
    ):
        app.register_blueprint(blueprint)

    app.register_blueprint(mtv_blueprints_bp, url_prefix="/mtv")
    app.register_blueprint(mtv_custom_builder_bp, url_prefix="/mtv")
    app.register_blueprint(mtv_exporter_bp, url_prefix="/mtv")

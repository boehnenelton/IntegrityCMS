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

# RELATIONAL_ID: ef2a21c6-c70d-4d3e-b4ed-f103746ac7c4
from src.infra.inf_version import get_project_version

VERSION = get_project_version()

import html
import logging
import os
import secrets
import socket
import threading
from typing import Optional

from flask import Flask, Response, g, jsonify, request
from werkzeug.exceptions import HTTPException

from src.lib import ensure_libraries_105

ensure_libraries_105()
from web.routes.blueprints import blueprints_bp as mtv_blueprints_bp
from web.routes.custom_builder import custom_builder_bp as mtv_custom_builder_bp
from web.routes.exporter import exporter_bp as mtv_exporter_bp

from src.infra.inf_db_105 import MFDBCoreError
from src.infra.inf_logging import configure_logging
from src.infra.inf_paths import CMSPaths
from src.infra.inf_secrets import load_or_create_session_secret

LOGGER = logging.getLogger(__name__)
from src.infra.inf_web_shell import register_auth_guard, render_admin_shell
from src.services.svc_lifecycle import OperationConflictError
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
from src.web.blueprints.bp_widgets import bp_widgets
from src.web.ui_components import wants_html_response



def _probe_outbound_local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 80))
            local_ip = str(probe.getsockname()[0]).strip().lower()
            return "" if local_ip == "0.0.0.0" else local_ip
    except OSError:
        return ""


def _add_ip_variants(target: set[str], ip_addr: str) -> None:
    clean_ip = ip_addr.strip().lower()
    if not clean_ip or clean_ip in ("0.0.0.0", "::"):
        return
    target.add(clean_ip)
    if ":" in clean_ip and not clean_ip.startswith("["):
        target.add(f"[{clean_ip}]")


def _enumerate_local_bind_hosts() -> list[str]:
    """Return local hostnames and non-wildcard interface IPs for wildcard-bind Host validation."""
    discovered: set[str] = set()
    try:
        hostname = socket.gethostname().strip().lower()
        if hostname:
            discovered.add(hostname)
            for addr_info in socket.getaddrinfo(hostname, None):
                _add_ip_variants(discovered, str(addr_info[4][0]))
    except OSError:
        pass
    _add_ip_variants(discovered, _probe_outbound_local_ip())
    return sorted(discovered)


def create_app(paths: Optional[CMSPaths] = None, bind_host: Optional[str] = None) -> Flask:
    """Create and configure the unified IntegrityCMS Flask Admin application."""
    base_paths = paths or CMSPaths.from_root()
    registry = SiteRegistryService(base_paths)
    registry.bootstrap_registry()
    resolved_paths = registry.resolve_startup_paths()

    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get("MTV_SCAFFOLD_SECRET_KEY") or load_or_create_session_secret(base_paths.storage_dir)
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = os.environ.get("INTEGRITY_CMS_SECURE_COOKIES", "").strip().lower() in ("1", "true", "yes")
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

    @app.before_request
    def _assign_request_id():
        g.request_id = secrets.token_hex(8)
        with app.config["CMS_STATE_LOCK"]:
            g.cms_paths = app.config["CMS_PATHS"]
            g.preview_manager = app.config.get("PREVIEW_MANAGER")

    @app.after_request
    def _attach_request_id(response: Response):
        req_id = getattr(g, "request_id", "")
        if req_id:
            response.headers["X-Request-ID"] = req_id
        return response

    _register_error_handlers(app)

    @app.route("/health")
    def _health_check():
        active_paths = app.config["CMS_PATHS"]
        return jsonify({"ok": True, "version": VERSION, "active_slot": active_paths.site_key})

    @app.route("/favicon.ico")
    def _favicon_no_content():
        return ("", 204)

    @app.route("/admin-assets/admin.js")
    def _admin_shell_script():
        script_path = resolved_paths.scripts_dir / "admin-shell.js"
        if not script_path.exists():
            return Response("", status=200, mimetype="application/javascript")
        resp = Response(script_path.read_text(encoding="utf-8"), status=200, mimetype="application/javascript")
        resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp

    @app.route("/admin-assets/admin.css")
    def _admin_shell_stylesheet():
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

    def _negotiated_error(message: str, code: str, status_code: int):
        if wants_html_response():
            body = (
                f'<div class="card flash-err"><h2>Error {status_code}</h2>'
                f'<p>{html.escape(message)}</p>'
                '<p><a class="btn" href="/">Return to Dashboard</a></p></div>'
            )
            return render_admin_shell(f"Error {status_code}", body, {"active_slot": app.config["CMS_PATHS"].site_key}), status_code
        return jsonify({"error": message, "code": code}), status_code

    def _log_error(label: str, exc: Exception) -> None:
        LOGGER.warning(
            "%s req_id=%s slot=%s %s %s: %s",
            label,
            getattr(g, "request_id", "-"),
            app.config["CMS_PATHS"].site_key,
            request.method,
            request.path,
            exc,
        )

    @app.errorhandler(MFDBCoreError)
    def _handle_mfdb_error(exc: MFDBCoreError):
        _log_error("MFDBCoreError", exc)
        return _negotiated_error(str(exc), "MFDB_INTEGRITY_CONFLICT", 409)

    @app.errorhandler(OperationConflictError)
    def _handle_conflict_error(exc: OperationConflictError):
        _log_error("OperationConflictError", exc)
        return _negotiated_error(str(exc), "OPERATION_LOCKED", 409)

    @app.errorhandler(ValueError)
    def _handle_value_error(exc: ValueError):
        _log_error("ValueError", exc)
        return _negotiated_error(str(exc), "BAD_REQUEST", 400)

    @app.errorhandler(Exception)
    def _handle_unexpected_error(exc: Exception):
        """Catch-all: never leak tracebacks, paths, or internals; correlate via X-Request-ID."""
        if isinstance(exc, HTTPException):
            return exc
        if app.debug or app.testing:
            raise exc
        req_id = getattr(g, "request_id", "-")
        LOGGER.error(
            "Unhandled %s req_id=%s slot=%s %s %s",
            type(exc).__name__,
            req_id,
            app.config["CMS_PATHS"].site_key,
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
        bp_media,
        bp_apps,
        bp_publisher,
        bp_system,
    ):
        app.register_blueprint(blueprint)

    app.register_blueprint(mtv_blueprints_bp, url_prefix="/mtv")
    app.register_blueprint(mtv_custom_builder_bp, url_prefix="/mtv")
    app.register_blueprint(mtv_exporter_bp, url_prefix="/mtv")

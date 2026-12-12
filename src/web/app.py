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

# RELATIONAL_ID: ff142c9e-0ee7-4e8b-a626-b54fb0c1b981
VERSION = 447

import os
import secrets
import threading
from typing import Optional

from flask import Flask, Response, jsonify

import src.lib  # noqa: F401
from web.routes.blueprints import blueprints_bp as mtv_blueprints_bp
from web.routes.custom_builder import custom_builder_bp as mtv_custom_builder_bp
from web.routes.exporter import exporter_bp as mtv_exporter_bp

from src.infra.inf_db_105 import MFDBCoreError
from src.infra.inf_paths import CMSPaths
from src.infra.inf_web_shell import register_auth_guard
from src.services.svc_lifecycle import OperationConflictError
from src.services.svc_preview_server import PreviewServerManager
from src.services.svc_site_registry import SiteRegistryService
from src.web.blueprints.bp_apps import bp_apps
from src.web.blueprints.bp_archetypes import bp_archetypes
from src.web.blueprints.bp_dashboard import bp_dashboard
from src.web.blueprints.bp_docs import bp_docs
from src.web.blueprints.bp_editorial import bp_editorial
from src.web.blueprints.bp_media import bp_media
from src.web.blueprints.bp_portfolio import bp_portfolio
from src.web.blueprints.bp_publisher import bp_publisher
from src.web.blueprints.bp_sites import bp_sites
from src.web.blueprints.bp_system import bp_system
from src.web.blueprints.bp_video_hub import bp_video_hub


def create_app(paths: Optional[CMSPaths] = None) -> Flask:
    """Create and configure the unified IntegrityCMS Flask Admin application."""
    base_paths = paths or CMSPaths.from_root()
    registry = SiteRegistryService(base_paths)
    registry.bootstrap_registry()
    resolved_paths = registry.resolve_startup_paths()

    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get("MTV_SCAFFOLD_SECRET_KEY") or secrets.token_hex(32)
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["MTV_OUTPUT_ROOT"] = str((resolved_paths.exports_dir / resolved_paths.site_key).resolve())
    app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50 MiB upload cap
    app.config["CMS_STATE_LOCK"] = threading.RLock()
    app.config["SITE_REGISTRY"] = registry
    app.config["CMS_PATHS"] = resolved_paths
    app.config["PREVIEW_MANAGER"] = PreviewServerManager(resolved_paths, host="127.0.0.1", port=8000)

    register_auth_guard(app, resolved_paths)

    @app.errorhandler(MFDBCoreError)
    def _handle_mfdb_error(exc: MFDBCoreError):
        return jsonify({"error": str(exc), "code": "MFDB_INTEGRITY_CONFLICT"}), 409

    @app.errorhandler(OperationConflictError)
    def _handle_conflict_error(exc: OperationConflictError):
        return jsonify({"error": str(exc), "code": "OPERATION_LOCKED"}), 409

    @app.errorhandler(ValueError)
    def _handle_value_error(exc: ValueError):
        return jsonify({"error": str(exc), "code": "BAD_REQUEST"}), 400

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

    # Register CMS Admin Blueprints first (owns /)
    for bp in (
        bp_dashboard,
        bp_sites,
        bp_archetypes,
        bp_editorial,
        bp_docs,
        bp_portfolio,
        bp_video_hub,
        bp_media,
        bp_apps,
        bp_publisher,
        bp_system,
    ):
        app.register_blueprint(bp)

    # Mount Lib_PY/IntegrityCMS MTV Admin routes under /mtv to prevent shadowing /
    app.register_blueprint(mtv_blueprints_bp, url_prefix="/mtv")
    app.register_blueprint(mtv_custom_builder_bp, url_prefix="/mtv")
    app.register_blueprint(mtv_exporter_bp, url_prefix="/mtv")

    return app

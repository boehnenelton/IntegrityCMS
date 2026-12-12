"""
Tier 5 Blueprint: System Configuration, 104->105 Importer, Export & Protected Factory Reset (Hardened).
- Enforces ALLOWED_SITE_CONFIG_KEYS allowlist on POST /system/config (blocks mass assignment)
- Confines POST /system/import-104 source_path strictly to storage/imports/
- Allowlists export targets ("db", "assets"), scopes archives/pruning per site_key, and requires POST
"""

from __future__ import annotations

import html
import zipfile
from datetime import datetime, timezone
from flask import Blueprint, current_app, jsonify, redirect, request, send_file

from src.domain.dom_security import ALLOWED_SITE_CONFIG_KEYS
from src.infra.inf_web_shell import csrf_input, render_admin_shell
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import OperationConflictError, factory_reset, get_dashboard_summary
from src.services.svc_migrate_104 import migrate_legacy_104_cms

bp_system = Blueprint("bp_system", __name__)
_ALLOWED_EXPORT_TARGETS = frozenset({"db", "assets"})
_MAX_RETAINED_EXPORTS = 5


@bp_system.route("/system")
def system_index():
    paths = current_app.config["CMS_PATHS"]
    cfg = EntityCRUDService(paths).get_site_config_map()
    body = (
        '<div class="card"><h2>Global SiteConfig</h2><form method="post" action="/system/config">' + csrf_input() + ''
        f'<label>Site Title</label><input type="text" name="site_title" value="{html.escape(cfg.get("site_title", ""))}">'
        f'<label>Site Description</label><input type="text" name="site_description" value="{html.escape(cfg.get("site_description", ""))}">'
        f'<label>Base URL</label><input type="text" name="base_url" value="{html.escape(cfg.get("base_url", ""))}">'
        '<button class="btn btn-red" type="submit">Save SiteConfig</button></form></div>'
        '<div class="card"><h2>Lossless 104 -> 105 Legacy Migration</h2>'
        '<form method="post" action="/system/import-104">' + csrf_input() + ''
        '<label>Staged Folder Name (inside storage/imports/)</label><input type="text" name="source_path" required>'
        '<button class="btn" type="submit">Run 104 -> 105 Import</button></form></div>'
        '<div class="card"><h2>Protected Factory Reset</h2>'
        '<form method="post" action="/system/reset/confirm">' + csrf_input() + ''
        '<button class="btn btn-red" type="submit">Execute Protected Factory Reset</button></form></div>'
    )
    return render_admin_shell("System & Reset", body, get_dashboard_summary(paths), breadcrumb="Dashboard / System")


@bp_system.route("/system/config", methods=["POST"])
def system_config_save():
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    for config_key, config_value in request.form.items():
        if config_key in ALLOWED_SITE_CONFIG_KEYS:
            crud.set_site_config(config_key, config_value, group="identity")
    return redirect("/system")


@bp_system.route("/system/import-104", methods=["POST"])
def system_import_104():
    paths = current_app.config["CMS_PATHS"]
    imports_root = paths.storage_dir / "imports"
    imports_root.mkdir(parents=True, exist_ok=True)
    raw_src = request.form.get("source_path", "").strip()
    try:
        confined_src = paths.resolve_confined(raw_src, imports_root)
    except ValueError as exc:
        return jsonify({"ok": False, "error": f"Import source must reside inside storage/imports/: {exc}"}), 400
    dry_run = request.form.get("dry_run", "false").lower() == "true"
    res = migrate_legacy_104_cms(paths, confined_src, dry_run=dry_run)
    return jsonify(res), (200 if res.get("ok") else 400)


@bp_system.route("/system/export/<target>", methods=["POST"])
def system_export(target: str):
    if target not in _ALLOWED_EXPORT_TARGETS:
        return jsonify({"ok": False, "error": f"Invalid export target: {target!r}"}), 400
    paths = current_app.config["CMS_PATHS"]
    slot_exports_dir = paths.resolve_confined(paths.site_key, paths.exports_dir)
    slot_exports_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    src_dir = paths.site_master_dir if target == "db" else paths.assets_dir
    zip_name = f"export_{paths.site_key}_{target}_{stamp}.zip"
    zip_path = paths.resolve_confined(zip_name, slot_exports_dir)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        if src_dir.exists():
            for source_file in src_dir.rglob("*"):
                if source_file.is_file() and not source_file.is_symlink():
                    archive.write(source_file, source_file.relative_to(src_dir))

    # Prune old exports strictly within the active site slot directory
    existing = sorted(
        slot_exports_dir.glob(f"export_{paths.site_key}_{target}_*.zip"),
        key=lambda export_path: export_path.stat().st_mtime,
        reverse=True,
    )
    for stale in existing[_MAX_RETAINED_EXPORTS:]:
        stale.unlink(missing_ok=True)

    return send_file(str(zip_path), as_attachment=True)


@bp_system.route("/system/reset")
def system_reset_page():
    return redirect("/system")


@bp_system.route("/system/reset/confirm", methods=["POST"])
def system_reset_confirm():
    paths = current_app.config["CMS_PATHS"]
    preview_mgr = current_app.config.get("PREVIEW_MANAGER")
    try:
        res = factory_reset(paths, preview_manager=preview_mgr)
        return jsonify(res), 200
    except OperationConflictError as exc:
        return jsonify({"error": str(exc), "status_code": 409}), 409

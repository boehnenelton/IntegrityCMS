# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Blueprint: System Configuration, Export & Protected Factory Reset (Hardened).
- Enforces ALLOWED_SITE_CONFIG_KEYS allowlist on POST /system/config (blocks mass assignment)
- Allowlists export targets ("db", "assets"), scopes archives/pruning per site_key, and requires POST
"""

from __future__ import annotations

from typing import Any, List, Tuple

from pathlib import Path

import html
import io
import json
import logging
import os
import secrets
import tempfile
import zipfile
from flask import Blueprint, current_app, jsonify, redirect, request, send_file

from src.domain.dom_security import ALLOWED_SITE_CONFIG_KEYS, normalize_base_url, normalize_video_embed_hosts
from src.infra.inf_paths import ZIP_SPOOL_MAX_BYTES, fsync_file
from src.infra.inf_time import utc_stamp_compact
from src.infra.inf_version import get_project_version
from src.web.web_admin_shell_renderer import csrf_input, render_admin_shell
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_media import MediaService, thumbnail_filename
from src.services.svc_lifecycle import (
    OperationConflictError,
    acquire_operation_lock,
    factory_reset,
    get_dashboard_summary,
)
from src.services.svc_snapshot import (
    create_slot_snapshot_chunked_105,
    populate_slot_snapshot_zip_stream,
    restore_slot_snapshot,
)
from src.web.ui_components import (
    extract_single_upload,
    redirect_with_flash,
    render_server_file_picker,
    render_system_subnav,
    wants_html_response,
)
from src.infra.inf_schema_fields import FIELDS

LOGGER = logging.getLogger(__name__)
bp_system = Blueprint("bp_system", __name__)
_ALLOWED_EXPORT_TARGETS = frozenset({"db", "assets"})
_MAX_RETAINED_EXPORTS = 5


def _render_factory_reset_card(site_key: str) -> str:
    """Render the Protected Factory Reset confirmation card."""
    safe_key = html.escape(site_key)
    return (
        '<div class="card"><h2>Protected Factory Reset</h2>'
        f'<p class="muted">Active slot: <code>{safe_key}</code>. Wiping resets the '
        "active slot database and builds.</p>"
        '<form method="post" action="/system/reset/confirm">' + csrf_input()
        + f'<label>Type active slot key (<code>{safe_key}</code>) to confirm</label>'
        f'<input type="text" name="confirm_slot_key" placeholder="{safe_key}" autocomplete="off" required>'
        '<label class="icms-check-chip"><input type="checkbox" name="confirm_reset" value="yes" required>'
        " Confirm permanent reset of active slot</label>"
        '<button class="btn btn-red" type="submit">Execute Protected Factory Reset</button></form></div>'
    )


def _build_default_author_options(crud: EntityCRUDService, default_author_uuid: str) -> str:
    """Build HTML option elements for the default author profile selector."""
    author_opts = ['<option value="">-- None (manual per post) --</option>']
    for author_row in crud.list_records("AuthorProfile"):
        author_uuid = author_row[FIELDS.RECORD_UUID]
        selected = " selected" if author_uuid == default_author_uuid else ""
        author_label = html.escape(str(author_row.get(FIELDS.AUTHOR_DISPLAY_NAME) or author_uuid))
        author_opts.append(f'<option value="{html.escape(author_uuid)}"{selected}>{author_label}</option>')
    return "".join(author_opts)


def _render_favicon_status(paths: Any) -> str:
    """Render HTML summary of the active site favicon."""
    favicon_row = MediaService(paths).get_site_favicon()
    if not (favicon_row and favicon_row.get(FIELDS.ASSET_FILENAME)):
        return '<p class="muted">No custom site favicon uploaded yet.</p>'
    fav_thumb = html.escape(thumbnail_filename(favicon_row[FIELDS.ASSET_FILENAME]))
    return (
        '<div class="icms-row--md icms-row--center icms-mb-8">'
        f'<img class="icms-thumb" src="/media/thumb/{fav_thumb}" alt="Active site favicon">'
        f'<span class="muted">Active: <code>{html.escape(favicon_row[FIELDS.ASSET_FILENAME])}</code></span></div>'
    )


_SYSTEM_TAB_LABELS = {
    "config": "Site Config",
    "favicon": "Site Favicon",
    "snapshots": "Slot Snapshots",
    "reset": "Factory Reset",
}


def _render_site_config_card(crud: EntityCRUDService) -> str:
    """Render the Global SiteConfig settings card."""
    cfg = crud.get_site_config_map()
    default_author_uuid = str(cfg.get("default_author_uuid") or "").strip()
    author_opts_html = _build_default_author_options(crud, default_author_uuid)
    strip_exif_on = str(cfg.get("strip_exif_on_upload", "false")).lower() in ("1", "true", "yes", "on")
    return (
        '<div class="card"><h2>Global SiteConfig</h2><form method="post" action="/system/config">' + csrf_input()
        + '<label>Site Title</label><input type="text" name="site_title" '
        f'value="{html.escape(cfg.get("site_title", ""))}">'
        '<label>Site Description</label><input type="text" name="site_description" '
        f'value="{html.escape(cfg.get("site_description", ""))}">'
        f'<label>Base URL</label><input type="text" name="base_url" value="{html.escape(cfg.get("base_url", ""))}">'
        '<label>Default Author Profile (posts without an explicit author inherit this profile)</label>'
        f'<select name="default_author_uuid">{author_opts_html}</select>'
        '<p class="muted">Create or edit profiles, bios, avatars, and links in '
        '<a href="/authors">Authors</a>.</p>'
        '<label>Photo Privacy (EXIF / GPS Stripping on Upload)</label>'
        '<select name="strip_exif_on_upload">'
        f'<option value="false"{"" if strip_exif_on else " selected"}>'
        "Disabled (Keep Original Metadata)</option>"
        f'<option value="true"{" selected" if strip_exif_on else ""}>'
        "Enabled (Strip EXIF &amp; GPS, Preserve Orientation)</option>"
        "</select>"
        '<label>Allowed Video Embed Hosts (Extra Domains, comma-separated)</label>'
        f'<input type="text" name="video_embed_hosts" value="{html.escape(cfg.get("video_embed_hosts", ""))}" '
        'placeholder="e.g. peertube.example.com, video.mydomain.org">'
        '<p class="muted">Built-in defaults already allow YouTube, youtube-nocookie, Vimeo, Rumble, Odysee, '
        "Twitch, and Dailymotion.</p>"
        '<button class="btn btn-red" type="submit">Save SiteConfig</button></form></div>'
    )


def _render_favicon_card(paths: Any) -> str:
    """Render the Site Favicon upload and preview card."""
    fav_status = _render_favicon_status(paths)
    return (
        '<div class="card"><h2>Site Favicon</h2>'
        f"{fav_status}"
        '<form method="post" action="/system/favicon" enctype="multipart/form-data">' + csrf_input()
        + render_server_file_picker(
            "file",
            label="Favicon Image (ICO, PNG, WebP, JPG, GIF)",
            accept=".ico,.png,.webp,.jpg,.jpeg,.gif",
            required=True,
            button_label="Browse Favicon Image",
        )
        + '<button class="btn btn-red" type="submit">Upload Site Favicon</button></form></div>'
    )


def _render_snapshots_card(paths: Any) -> str:
    """Render the Slot Snapshot Backup & Restore card."""
    safe_key = html.escape(paths.site_key)
    return (
        '<div class="card"><h2>Slot Snapshot Backup &amp; Restore</h2>'
        f'<p class="muted">Active slot: <code>{safe_key}</code>. '
        "Download a lock-synced CLI_Chunker_105-compatible BEJSON 105a snapshot or ZIP archive, or "
        "restore a validated snapshot.</p>"
        '<form method="post" action="/system/snapshot/download">' + csrf_input()
        + '<button class="btn" type="submit" name="format" value="bejson">Download BEJSON 105a '
        "Snapshot (CLI_Chunker)</button> "
        '<button class="btn" type="submit" name="format" value="zip">Download ZIP Snapshot</button></form>'
        '<form method="post" action="/system/snapshot/restore" enctype="multipart/form-data">' + csrf_input()
        + render_server_file_picker(
            "snapshot_file",
            label="Restore Snapshot (.105a.bejson, .105sf.bejson, .zip)",
            accept=".bejson,.txt,.zip",
            required=True,
            button_label="Browse Snapshot File",
        )
        + f'<label>Type active slot key (<code>{safe_key}</code>) to confirm restore</label>'
        f'<input type="text" name="confirm_slot_key" placeholder="{safe_key}" autocomplete="off" required>'
        '<label class="icms-check-chip"><input type="checkbox" name="confirm_restore" value="yes" required>'
        " Confirm replacing active slot content</label>"
        '<button class="btn btn-red" type="submit">Validate &amp; Restore Snapshot</button></form></div>'
    )


@bp_system.route("/system")
def system_index() -> Any:
    """Handle GET /system (Site Settings sub-tab workspace)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    active_tab = (request.args.get("tab") or "config").strip().lower()
    if active_tab not in _SYSTEM_TAB_LABELS:
        active_tab = "config"
    if active_tab == "favicon":
        section_html = _render_favicon_card(paths)
    elif active_tab == "snapshots":
        section_html = _render_snapshots_card(paths)
    elif active_tab == "reset":
        section_html = _render_factory_reset_card(paths.site_key)
    else:
        section_html = _render_site_config_card(crud)
    body = render_system_subnav(active_tab) + section_html
    return render_admin_shell(
        "Site Settings",
        body,
        get_dashboard_summary(paths),
        breadcrumb=f"Dashboard / Site Settings / {_SYSTEM_TAB_LABELS[active_tab]}",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_system.route("/system/favicon", methods=["POST"])
def system_favicon_upload() -> Any:
    """Handle POST /system/favicon (system favicon upload)."""
    paths = current_app.config["CMS_PATHS"]
    try:
        picked = extract_single_upload(paths, "file", max_bytes=10 * 1024 * 1024)
        if not picked:
            return redirect_with_flash("/system?tab=favicon", "Please select a favicon image file.", "err")
        picked_name, raw_bytes = picked
        MediaService(paths).set_site_favicon(picked_name, raw_bytes)
    except ValueError as exc:
        return redirect_with_flash("/system?tab=favicon", str(exc), "err")
    return redirect_with_flash("/system?tab=favicon", "Updated site favicon.")


@bp_system.route("/system/config", methods=["POST"])
def system_config_save() -> Any:
    """Handle POST /system/config (system config save)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    allowed_updates = {
        config_key: config_value
        for config_key, config_value in request.form.items()
        if config_key in ALLOWED_SITE_CONFIG_KEYS
    }
    if "base_url" in allowed_updates:
        try:
            allowed_updates["base_url"] = normalize_base_url(allowed_updates["base_url"])
        except ValueError as exc:
            return redirect_with_flash("/system", str(exc), "err")
    if "robots_policy" in allowed_updates:
        raw_policy = str(allowed_updates["robots_policy"] or "").replace("\r", "")
        allowed_updates["robots_policy"] = "".join(char for char in raw_policy if char == "\n" or ord(char) >= 32)
    if "strip_exif_on_upload" in allowed_updates:
        raw_strip = str(allowed_updates["strip_exif_on_upload"] or "").strip().lower()
        allowed_updates["strip_exif_on_upload"] = "true" if raw_strip in ("1", "true", "yes", "on") else "false"
    if "video_embed_hosts" in allowed_updates:
        allowed_updates["video_embed_hosts"] = normalize_video_embed_hosts(allowed_updates["video_embed_hosts"])
    if "default_author_uuid" in allowed_updates:
        chosen_author = str(allowed_updates["default_author_uuid"] or "").strip()
        if chosen_author and not crud.get_record("AuthorProfile", chosen_author):
            return redirect_with_flash("/system", "Selected default author profile does not exist.", "err")
        allowed_updates["default_author_uuid"] = chosen_author
    crud.set_site_configs(allowed_updates, group="identity")
    return redirect_with_flash("/system", "Saved SiteConfig.")


def _iter_packable_files(src_dir: Path) -> List[Tuple[Path, Path]]:
    """Perform iter packable files."""
    if not src_dir.exists():
        return []
    items: List[Tuple[Path, Path]] = []
    for source_file in sorted(src_dir.rglob("*")):
        if not source_file.is_file() or source_file.is_symlink():
            continue
        rel_path = source_file.relative_to(src_dir)
        if not any(part.startswith(".") for part in rel_path.parts):
            items.append((source_file, rel_path))
    return items


def _pack_dirs_to_zip(dir_pairs: List[Tuple[str, Path]], tmp_path: Path) -> None:
    """Package dirs to zip."""
    with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for arc_prefix, src_dir in dir_pairs:
            for source_file, rel_path in _iter_packable_files(src_dir):
                arcname = Path(arc_prefix) / rel_path if arc_prefix else rel_path
                archive.write(source_file, arcname)


def _write_locked_export_zip(paths, src_dir: Path, zip_path: Path, target: str) -> None:
    """Write locked export zip."""
    tmp_handle = tempfile.NamedTemporaryFile(
        dir=str(zip_path.parent),
        prefix=".export_",
        suffix=".tmp",
        delete=False,
    )
    tmp_path = Path(tmp_handle.name)
    tmp_handle.close()
    dir_pairs = (
        [("site_master", paths.site_master_dir), ("content_bodies", paths.content_bodies_dir)]
        if target == "db"
        else [("", src_dir)]
    )
    try:
        with acquire_operation_lock(paths, f"system_export_{target}"), EntityCRUDService(paths).db.write_lock():
            _pack_dirs_to_zip(dir_pairs, tmp_path)
        fsync_file(tmp_path)
        os.replace(tmp_path, zip_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


@bp_system.route("/system/export/<target>", methods=["POST"])
def system_export(target: str) -> Any:
    """Handle POST /system/export/<target> (system export)."""
    if target not in _ALLOWED_EXPORT_TARGETS:
        return jsonify({"ok": False, "error": f"Invalid export target: {target!r}"}), 400
    paths = current_app.config["CMS_PATHS"]
    slot_exports_dir = paths.resolve_confined(paths.site_key, paths.exports_dir)
    slot_exports_dir.mkdir(parents=True, exist_ok=True)
    stamp = utc_stamp_compact()
    src_dir = paths.site_master_dir if target == "db" else paths.assets_dir
    zip_name = f"export_{paths.site_key}_{target}_{stamp}_{secrets.token_hex(4)}.zip"
    zip_path = paths.resolve_confined(zip_name, slot_exports_dir)
    _write_locked_export_zip(paths, src_dir, zip_path, target)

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
def system_reset_page() -> Any:
    """Handle GET /system/reset (system reset page)."""
    return redirect("/system?tab=reset")


@bp_system.route("/system/reset/confirm", methods=["POST"])
def system_reset_confirm() -> Any:
    """Handle POST /system/reset/confirm (system reset confirm)."""
    paths = current_app.config["CMS_PATHS"]
    wants_html = wants_html_response()
    confirmed_flag = request.form.get("confirm_reset", "").strip().lower() in ("yes", "true", "1", "on")
    submitted_slot = request.form.get("confirm_slot_key")
    slot_mismatch = submitted_slot is not None and submitted_slot.strip() != paths.site_key
    if not confirmed_flag or slot_mismatch or (wants_html and submitted_slot is None):
        err_msg = (
            f"Confirmation failed: check the box and type active slot key '{paths.site_key}'."
            if slot_mismatch or wants_html
            else "Explicit confirm_reset=yes confirmation is required."
        )
        if wants_html:
            return redirect_with_flash("/system?tab=reset", err_msg, "err")
        return jsonify({"ok": False, "error": err_msg}), 400
    preview_mgr = current_app.config.get("PREVIEW_MANAGER")
    try:
        res = factory_reset(paths, preview_manager=preview_mgr)
        if wants_html:
            return redirect_with_flash("/system?tab=reset", f"Factory reset completed for slot '{paths.site_key}'.")
        return jsonify(res), 200
    except OperationConflictError as exc:
        if wants_html:
            return redirect_with_flash("/system?tab=reset", str(exc), "err")
        return jsonify({"error": str(exc), "status_code": 409}), 409
@bp_system.route("/system/snapshot/download", methods=["POST"])
def system_snapshot_download() -> Any:
    """Handle POST /system/snapshot/download (system snapshot download)."""
    paths = current_app.config["CMS_PATHS"]
    fmt = (request.form.get("format") or "bejson").strip().lower()
    stamp = utc_stamp_compact()
    try:
        if fmt == "zip":
            zip_name = f"snapshot_{paths.site_key}_{stamp}.zip"
            buffer = tempfile.SpooledTemporaryFile(max_size=ZIP_SPOOL_MAX_BYTES)
            try:
                populate_slot_snapshot_zip_stream(paths, buffer)
            except Exception:
                buffer.close()
                raise
            response = send_file(buffer, mimetype="application/zip", as_attachment=True, download_name=zip_name)
            response.call_on_close(buffer.close)
            return response
        doc = create_slot_snapshot_chunked_105(paths, include_binary=True)
        payload = json.dumps(doc, indent=2).encode("utf-8")
        fname = f"Chunked_{paths.site_key}_{stamp}.105a.bejson"
        return send_file(io.BytesIO(payload), mimetype="application/json", as_attachment=True, download_name=fname)
    except OperationConflictError as exc:
        return redirect_with_flash("/system?tab=snapshots", str(exc), "err")
    except ValueError as exc:
        return redirect_with_flash("/system?tab=snapshots", f"Snapshot export failed: {exc}", "err")
    except (OSError, RuntimeError) as exc:
        LOGGER.error("Snapshot export failed slot=%s: %s", paths.site_key, exc, exc_info=exc)
        return redirect_with_flash("/system?tab=snapshots", "Snapshot export failed due to a storage error.", "err")


@bp_system.route("/system/snapshot/restore", methods=["POST"])
def system_snapshot_restore() -> Any:
    """Handle POST /system/snapshot/restore (system snapshot restore)."""
    paths = current_app.config["CMS_PATHS"]
    typed_slot = (request.form.get("confirm_slot_key") or "").strip()
    if request.form.get("confirm_restore") != "yes" or typed_slot != paths.site_key:
        return redirect_with_flash(
            "/system?tab=snapshots",
            f"Restore requires typing active slot key ({paths.site_key}) and checking confirmation.",
            "err"
        )
    try:
        picked = extract_single_upload(paths, "snapshot_file")
        if not picked:
            return redirect_with_flash("/system?tab=snapshots", "Please select a snapshot file to restore.", "err")
        picked_name, raw_bytes = picked
        preview_mgr = current_app.config.get("PREVIEW_MANAGER")
        res = restore_slot_snapshot(paths, raw_bytes, picked_name, preview_manager=preview_mgr)
    except OperationConflictError as exc:
        return redirect_with_flash("/system?tab=snapshots", str(exc), "err")
    except ValueError as exc:
        return redirect_with_flash("/system?tab=snapshots", f"Snapshot restore rejected: {exc}", "err")
    except (OSError, RuntimeError) as exc:
        LOGGER.error("Snapshot restore failed slot=%s: %s", paths.site_key, exc, exc_info=exc)
        return redirect_with_flash("/system?tab=snapshots", "Snapshot restore failed due to a storage error.", "err")
    return redirect_with_flash(
        "/system?tab=snapshots",
        f"Restored {res['files_restored']} files ({res['format']}) into {paths.site_key}."
    )


@bp_system.route("/about")
def system_about() -> Any:
    """Handle GET /about (system about)."""
    paths = current_app.config["CMS_PATHS"]
    ver = get_project_version()
    body = (
        '<div class="card"><h2>About IntegrityCMS</h2>'
        f'<p><strong>Version:</strong> V{ver} (BEJSON 105 / MFDB v1.40)</p>'
        '<p><strong>Author:</strong> Elton Boehnen</p>'
        '<p><strong>Contact:</strong> <a href="mailto:boehnenelton2024@gmail.com">boehnenelton2024@gmail.com</a></p>'
        '<p><strong>Website:</strong> <a href="https://boehnenelton2024.pages.dev" target="_blank" rel="noopener '
        'noreferrer">boehnenelton2024.pages.dev</a></p>'
        '<p><strong>GitHub:</strong> <a href="https://github.com/boehnenelton" target="_blank" rel="noopener '
        'noreferrer">github.com/boehnenelton</a></p>'
        '<p><strong>License:</strong> PolyForm Noncommercial License 1.0.0 (<code>LICENSE</code>)</p>'
        '</div>'
    )
    return render_admin_shell("About IntegrityCMS", body, get_dashboard_summary(paths))

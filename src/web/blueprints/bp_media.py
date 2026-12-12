"""
Tier 5 Blueprint: Media Library (/media, /media/list.json, /media/upload, /media/delete/<uuid>,
/media/replace/<uuid>, /media/asset/<fname>, /media/thumb/<fname>).
"""

from __future__ import annotations

import html
from flask import Blueprint, current_app, jsonify, redirect, request, send_from_directory

from src.infra.inf_web_shell import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_lifecycle import get_dashboard_summary
from src.services.svc_media import ALLOWED_RASTER_EXTENSIONS, MediaService

bp_media = Blueprint("bp_media", __name__)


@bp_media.route("/media")
def media_index():
    paths = current_app.config["CMS_PATHS"]
    svc = MediaService(paths)
    assets = svc.list_assets()
    orphans = svc.audit_orphan_assets()
    rows_html = "".join(
        f"<tr><td><div class='row-actions'><form method='post' action='/media/delete/{html.escape(asset_record['record_uuid'])}' style='margin:0;'>{csrf_input()}"
        f"<button class='btn' type='submit'>Delete</button></form></div></td>"
        f"<td>{html.escape(asset_record.get('asset_filename') or '')}</td>"
        f"<td>{html.escape(asset_record.get('asset_mime_type') or '')}</td>"
        f"<td>{asset_record.get('asset_file_size', 0)}</td></tr>"
        for asset_record in assets
    )
    body = (
        '<div class="card"><h2>Upload Media Asset</h2>'
        '<form method="post" action="/media/upload" enctype="multipart/form-data">' + csrf_input() + ''
        '<label>Media File</label><input type="file" name="file" required>'
        '<label>Caption</label><input type="text" name="caption" placeholder="Caption">'
        '<button class="btn btn-red" type="submit">Upload (SHA-256 Dedup)</button></form></div>'
        f'<div class="card"><h2>Assets ({len(assets)})</h2>'
        f'{render_scroll_table(["Actions", "Filename", "MIME", "Bytes"], rows_html, empty_message="No media assets yet.")}'
        f'<p style="color:#999;font-size:12px;margin-top:10px;">Unregistered files: {len(orphans["unregistered_files"])} | Unused records: {len(orphans["unused_records"])}</p></div>'
    )
    return render_admin_shell("Media Library", body, get_dashboard_summary(paths), breadcrumb="Dashboard / Media")


@bp_media.route("/media/list.json")
def media_list_json():
    paths = current_app.config["CMS_PATHS"]
    return jsonify({"assets": MediaService(paths).list_assets()})


@bp_media.route("/media/upload", methods=["POST"])
def media_upload():
    paths = current_app.config["CMS_PATHS"]
    uploaded_file = request.files.get("file")
    if uploaded_file and uploaded_file.filename:
        MediaService(paths).upload_bytes(
            uploaded_file.filename, uploaded_file.read(), caption=request.form.get("caption", "")
        )
    return redirect("/media")


@bp_media.route("/media/delete/<asset_uuid>", methods=["POST"])
def media_delete(asset_uuid: str):
    paths = current_app.config["CMS_PATHS"]
    MediaService(paths).delete_asset(asset_uuid)
    return redirect("/media")


@bp_media.route("/media/replace/<theme_key>", methods=["POST"])
def media_replace_backdrop(theme_key: str):
    paths = current_app.config["CMS_PATHS"]
    uploaded_file = request.files.get("file")
    if uploaded_file:
        MediaService(paths).swap_default_backdrop(theme_key, uploaded_file.read())
    return redirect("/media")


@bp_media.route("/media/asset/<fname>")
def media_serve_asset(fname: str):
    paths = current_app.config["CMS_PATHS"]
    confined = paths.resolve_confined(fname, paths.assets_dir)
    is_raster = confined.suffix.lower() in ALLOWED_RASTER_EXTENSIONS
    resp = send_from_directory(str(confined.parent), confined.name, as_attachment=(not is_raster))
    resp.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@bp_media.route("/media/thumb/<fname>")
def media_serve_thumb(fname: str):
    paths = current_app.config["CMS_PATHS"]
    confined = paths.resolve_confined(fname, paths.thumbs_dir)
    resp = send_from_directory(str(confined.parent), confined.name)
    resp.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp

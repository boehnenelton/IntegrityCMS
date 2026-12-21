# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Blueprint: Media Library (/media, /media/list.json, /media/upload, /media/register-url,
/media/delete/<uuid>, /media/toggle-keep/<uuid>, /media/replace/<theme_key>,
/media/asset/<path:fname>, /media/thumb/<fname>).
"""

from __future__ import annotations

from typing import Any

import html
from flask import Blueprint, current_app, jsonify, redirect, request, send_from_directory

from src.domain.dom_security import safe_int, sanitize_url
from src.infra.inf_web_shell import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_lifecycle import get_dashboard_summary
from src.services.svc_media import (
    ALLOWED_RASTER_EXTENSIONS,
    MEDIA_DOMAINS,
    MEDIA_ROLES,
    MEDIA_TYPES,
    RETAINED_DOMAINS,
    MediaService,
    is_external_media_url,
    thumbnail_filename,
)
from src.web.ui_components import paginate_items, redirect_with_flash, render_pagination_bar

bp_media = Blueprint("bp_media", __name__)

EXTERNAL_TYPE_OPTIONS = (
    ("", "Auto-detect from URL"),
    ("youtube", "YouTube Embed"),
    ("image", "External Image"),
    ("gif", "External GIF"),
    ("video", "External Video"),
    ("audio", "External Audio"),
    ("document", "External Document (PDF)"),
    ("embed", "External Embed / Link"),
)


def _format_external_row_cells(asset_record: dict, fname: str, media_type: str) -> tuple[str, str, str]:
    safe_ext_url = sanitize_url(fname, allow_relative=False, default="")
    if media_type in ("image", "gif") and safe_ext_url:
        preview_html = f'<img class="icms-thumb" src="{html.escape(safe_ext_url, quote=True)}" alt="">'
    else:
        badge_text = "YouTube" if media_type == "youtube" else "External"
        preview_html = f'<span class="chip">{badge_text}</span>'
    display_label = asset_record.get("asset_original_name") or fname
    if safe_ext_url:
        name_cell = (
            f'<a href="{html.escape(safe_ext_url, quote=True)}" target="_blank" rel="noopener noreferrer">'
            f"{html.escape(display_label)}</a><br>"
            f'<span class="icms-help">{html.escape(safe_ext_url)}</span>'
        )
    else:
        name_cell = html.escape(display_label)
    return preview_html, name_cell, "External"


def _format_local_row_cells(asset_record: dict, fname: str, media_type: str) -> tuple[str, str, str]:
    preview_html = "-"
    if media_type in ("image", "gif"):
        thumb_name = html.escape(thumbnail_filename(fname))
        preview_html = f'<img class="icms-thumb" src="/media/thumb/{thumb_name}" alt="">'
    return preview_html, html.escape(fname), str(asset_record.get("asset_file_size", 0))


def _render_media_row(asset_record: dict) -> str:
    rec_uuid = html.escape(asset_record["record_uuid"])
    fname = asset_record.get("asset_filename") or ""
    domain = asset_record.get("asset_domain") or "content"
    media_type = asset_record.get("asset_media_type") or "image"
    role = asset_record.get("asset_role") or "unassigned"
    keep_unused = bool(asset_record.get("asset_keep_unused"))
    assoc_entity = asset_record.get("asset_assoc_entity") or ""
    assoc_uuid = asset_record.get("asset_assoc_uuid") or ""
    retained = keep_unused or domain in RETAINED_DOMAINS or bool(assoc_uuid)
    retain_label = "Pinned" if keep_unused else ("Domain" if domain in RETAINED_DOMAINS else ("Assoc" if assoc_uuid else "Prunable"))
    if assoc_entity and assoc_uuid:
        retain_label = f"{retain_label} ({assoc_entity}:{assoc_uuid[:8]})"
    pin_label = "Unpin" if keep_unused else "Pin"
    preview_html, name_cell, size_cell = (
        _format_external_row_cells(asset_record, fname, media_type)
        if is_external_media_url(fname)
        else _format_local_row_cells(asset_record, fname, media_type)
    )

    return (
        f"<tr><td><div class='row-actions'>"
        f"<form method='post' action='/media/toggle-keep/{rec_uuid}' class='icms-inline-form'>{csrf_input()}"
        f"<button class='btn' type='submit'>{pin_label}</button></form>"
        f"<form method='post' action='/media/delete/{rec_uuid}' class='icms-inline-form'>{csrf_input()}"
        f"<button class='btn btn-danger' type='submit'>Delete</button></form></div></td>"
        f"<td>{preview_html}</td>"
        f"<td>{name_cell}</td>"
        f"<td>{html.escape(domain)}</td>"
        f"<td>{html.escape(media_type)}</td>"
        f"<td>{html.escape(role)}</td>"
        f"<td>{html.escape(retain_label if retained else 'Prunable')}</td>"
        f"<td>{size_cell}</td></tr>"
    )


def _build_external_registration_card(domain_options_ext: str, role_options: str) -> str:
    type_opts = "".join(
        f'<option value="{html.escape(val)}">{html.escape(label)}</option>'
        for val, label in EXTERNAL_TYPE_OPTIONS
    )
    return (
        '<div class="card"><h2>Register External Media / YouTube URL</h2>'
        '<p class="muted">Register external images, videos, PDFs, or YouTube URLs (automatically normalized to privacy-enhanced embeds) alongside local assets.</p>'
        '<form method="post" action="/media/register-url">' + csrf_input() + ''
        '<label>Media or YouTube URL</label>'
        '<input type="url" name="external_url" placeholder="https://www.youtube.com/watch?v=... or https://cdn.example.org/image.webp" required>'
        '<div class="icms-row">'
        '<div class="icms-col"><label>Title / Display Name</label><input type="text" name="title" placeholder="Optional title"></div>'
        '<div class="icms-col"><label>Caption</label><input type="text" name="caption" placeholder="Optional caption"></div>'
        f'<div class="icms-col--sm"><label>Media Type</label><select name="media_type">{type_opts}</select></div>'
        "</div>"
        '<label class="icms-row--md icms-row--center icms-my-8">'
        '<input class="icms-check-input" type="checkbox" name="also_add_to_video_hub" value="1"> Also add YouTube / video embed to Video Hub</label>'
        '<details class="icms-advanced-box"><summary>Advanced Metadata (Backend Overrides)</summary>'
        '<div class="icms-row">'
        f'<div class="icms-col--sm"><label>Domain</label><select name="domain">{domain_options_ext}</select></div>'
        f'<div class="icms-col--sm"><label>Role</label><select name="role">{role_options}</select></div>'
        "</div>"
        '<div class="icms-row">'
        '<div class="icms-col--sm"><label>Assoc Entity (optional)</label><input type="text" name="assoc_entity" placeholder="PageRecord / ExternalMedia"></div>'
        '<div class="icms-col"><label>Assoc UUID (optional)</label><input type="text" name="assoc_uuid" placeholder="Record UUID"></div>'
        "</div></details>"
        '<button class="btn btn-red" type="submit">Register External URL</button></form></div>'
    )


@bp_media.route("/media")
def media_index() -> Any:
    paths = current_app.config["CMS_PATHS"]
    svc = MediaService(paths)
    active_domain = request.args.get("domain", "").strip().lower()
    active_type = request.args.get("type", "").strip().lower()
    assets = svc.list_assets(domain=active_domain, media_type=active_type)
    orphans = svc.audit_orphan_assets()

    domain_tabs = ['<a class="btn' + (' btn-red' if not active_domain else '') + '" href="/media">All</a>']
    for dom in MEDIA_DOMAINS:
        cls = "btn btn-red" if active_domain == dom else "btn"
        domain_tabs.append(f'<a class="{cls}" href="/media?domain={html.escape(dom)}">{html.escape(dom)}</a>')

    domain_options = "".join(
        f'<option value="{html.escape(dom)}"{" selected" if dom == "content" else ""}>{html.escape(dom)}</option>'
        for dom in MEDIA_DOMAINS
    )
    domain_options_ext = "".join(
        f'<option value="{html.escape(dom)}"{" selected" if dom == "external" else ""}>{html.escape(dom)}</option>'
        for dom in MEDIA_DOMAINS
    )
    role_options = "".join(
        f'<option value="{html.escape(role)}">{html.escape(role)}</option>' for role in MEDIA_ROLES
    )
    type_links = "".join(
        f'<a class="btn{" btn-red" if active_type == mtype else ""}" href="/media?domain={html.escape(active_domain)}&type={html.escape(mtype)}">{html.escape(mtype)}</a>'
        for mtype in MEDIA_TYPES
    )
    page_assets, page_num, total_pages, total_items = paginate_items(
        assets,
        page=safe_int(request.args.get("page"), 1),
        per_page=safe_int(request.args.get("per_page"), 50),
    )
    media_base = "/media"
    filter_parts = []
    if active_domain:
        filter_parts.append(f"domain={active_domain}")
    if active_type:
        filter_parts.append(f"type={active_type}")
    if filter_parts:
        media_base = "/media?" + "&".join(filter_parts)
    rows_html = "".join(_render_media_row(asset_record) for asset_record in page_assets)
    ext_card = _build_external_registration_card(domain_options_ext, role_options)
    body = (
        '<div class="card"><h2>Upload Media Asset</h2>'
        '<p class="muted">Domain and role are assigned automatically from editor context (default: content / unassigned). Manage site favicon in <a href="/system">Site Settings</a>.</p>'
        '<form method="post" action="/media/upload" enctype="multipart/form-data">' + csrf_input() + ''
        '<label>Media File</label><input type="file" name="file" required>'
        '<label>Caption</label><input type="text" name="caption" placeholder="Caption">'
        '<label class="icms-row--md icms-row--center icms-my-8">'
        '<input class="icms-check-input" type="checkbox" name="keep_unused" value="1"> Keep even if unused in HTML</label>'
        '<details class="icms-advanced-box"><summary>Advanced Metadata (Backend Overrides)</summary>'
        '<div class="icms-row">'
        f'<div class="icms-col--sm"><label>Domain</label><select name="domain">{domain_options}</select></div>'
        f'<div class="icms-col--sm"><label>Role</label><select name="role">{role_options}</select></div>'
        "</div>"
        '<div class="icms-row">'
        '<div class="icms-col--sm"><label>Assoc Entity (optional)</label><input type="text" name="assoc_entity" placeholder="PageRecord / SiteConfig"></div>'
        '<div class="icms-col"><label>Assoc UUID (optional)</label><input type="text" name="assoc_uuid" placeholder="Record UUID"></div>'
        "</div></details>"
        '<button class="btn btn-red" type="submit">Upload Media Asset</button></form></div>'
        f"{ext_card}"
        f'<div class="card"><h2>Assets ({len(assets)})</h2>'
        f'<div class="icms-row--sm icms-mb-8">{"".join(domain_tabs)}</div>'
        f'<div class="icms-row--sm icms-mb-10">{type_links}</div>'
        f'{render_scroll_table(["Actions", "Preview", "Filename / URL", "Domain", "Type", "Role", "Retention", "Bytes"], rows_html, empty_message="No media assets yet.")}'
        f'{render_pagination_bar(media_base, page_num, total_pages, total_items)}'
        f'<p class="icms-help--top">Unregistered files: {len(orphans["unregistered_files"])} | Missing files: {len(orphans["missing_files"])} | Prunable content records: {len(orphans["unused_records"])}</p></div>'
    )
    return render_admin_shell(
        "Media Library",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Media",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_media.route("/media/list.json")
def media_list_json() -> Any:
    paths = current_app.config["CMS_PATHS"]
    domain = request.args.get("domain", "").strip().lower()
    media_type = request.args.get("type", "").strip().lower()
    return jsonify({"assets": MediaService(paths).list_assets(domain=domain, media_type=media_type)})


@bp_media.route("/media/upload", methods=["POST"])
def media_upload() -> Any:
    paths = current_app.config["CMS_PATHS"]
    uploaded_file = request.files.get("file")
    if uploaded_file and uploaded_file.filename:
        domain = request.form.get("domain", "content")
        keep_raw = request.form.get("keep_unused")
        keep_unused = True if keep_raw == "1" else None
        try:
            MediaService(paths).upload_bytes(
                uploaded_file.filename,
                uploaded_file.read(),
                caption=request.form.get("caption", ""),
                domain=domain,
                role=request.form.get("role", "unassigned"),
                keep_unused=keep_unused,
                assoc_entity=request.form.get("assoc_entity", ""),
                assoc_uuid=request.form.get("assoc_uuid", ""),
            )
        except ValueError as exc:
            return redirect_with_flash("/media", str(exc), "err")
    return redirect("/media")


@bp_media.route("/media/register-url", methods=["POST"])
def media_register_url() -> Any:
    paths = current_app.config["CMS_PATHS"]
    raw_url = request.form.get("external_url", "").strip()
    try:
        result = MediaService(paths).register_external_url(
            raw_url=raw_url,
            title=request.form.get("title", ""),
            caption=request.form.get("caption", ""),
            domain=request.form.get("domain", "external"),
            role=request.form.get("role", "unassigned"),
            media_type=request.form.get("media_type", ""),
            keep_unused=True,
            assoc_entity=request.form.get("assoc_entity", ""),
            assoc_uuid=request.form.get("assoc_uuid", ""),
            also_add_to_video_hub=(request.form.get("also_add_to_video_hub") == "1"),
        )
    except ValueError as exc:
        return redirect_with_flash("/media", str(exc), "err")
    if result.get("deduplicated"):
        return redirect_with_flash("/media", "External media URL is already registered in this domain.")
    suffix = " and added to Video Hub" if result.get("video_hub_added") else ""
    return redirect_with_flash("/media", f"Registered external media URL{suffix}.")


@bp_media.route("/media/toggle-keep/<asset_uuid>", methods=["POST"])
def media_toggle_keep(asset_uuid: str) -> Any:
    paths = current_app.config["CMS_PATHS"]
    svc = MediaService(paths)
    existing = svc.db.get_record_by_uuid("MediaAsset", asset_uuid)
    if existing:
        svc.update_asset_metadata(asset_uuid, {"asset_keep_unused": not bool(existing.get("asset_keep_unused"))})
    return redirect("/media")


@bp_media.route("/media/delete/<asset_uuid>", methods=["POST"])
def media_delete(asset_uuid: str) -> Any:
    paths = current_app.config["CMS_PATHS"]
    try:
        MediaService(paths).delete_asset(asset_uuid)
    except ValueError as exc:
        return redirect_with_flash("/media", str(exc), "err")
    return redirect_with_flash("/media", "Deleted media asset.")


@bp_media.route("/media/replace/<theme_key>", methods=["POST"])
def media_replace_backdrop(theme_key: str) -> Any:
    paths = current_app.config["CMS_PATHS"]
    uploaded_file = request.files.get("file")
    if uploaded_file:
        try:
            MediaService(paths).swap_default_backdrop(theme_key, uploaded_file.read())
        except ValueError as exc:
            return redirect_with_flash("/media", str(exc), "err")
        return redirect_with_flash("/media", f"Updated {theme_key} default backdrop.")
    return redirect("/media")


@bp_media.route("/media/asset/<path:fname>")
def media_serve_asset(fname: str) -> Any:
    paths = current_app.config["CMS_PATHS"]
    confined = paths.resolve_confined(fname, paths.assets_dir)
    is_raster = confined.suffix.lower() in ALLOWED_RASTER_EXTENSIONS
    resp = send_from_directory(str(confined.parent), confined.name, as_attachment=(not is_raster))
    resp.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@bp_media.route("/media/thumb/<fname>")
def media_serve_thumb(fname: str) -> Any:
    paths = current_app.config["CMS_PATHS"]
    confined = paths.resolve_confined(fname, paths.thumbs_dir)
    resp = send_from_directory(str(confined.parent), confined.name)
    resp.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp

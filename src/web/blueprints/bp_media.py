# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Blueprint: Media Library (/media, /media/list.json, /media/upload, /media/register-url,
/media/delete/<uuid>, /media/toggle-keep/<uuid>, /media/replace/<theme_key>,
/media/asset/<path:fname>, /media/thumb/<fname>).
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

import html
from urllib.parse import quote, urlencode
from flask import Blueprint, Response, current_app, jsonify, redirect, request, send_from_directory

from src.domain.dom_security import safe_int, sanitize_url
from src.web.web_admin_shell_renderer import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_lifecycle import get_dashboard_summary
from src.services.svc_media import (
    ALLOWED_MEDIA_EXTENSIONS,
    ALLOWED_RASTER_EXTENSIONS,
    MEDIA_DOMAINS,
    MEDIA_ROLES,
    MEDIA_TYPES,
    RETAINED_DOMAINS,
    MediaService,
    is_external_media_url,
    thumbnail_filename,
)
from src.services.svc_file_picker import (
    MAX_ACCEPT_LEN,
    generate_picker_thumbnail,
    get_allowed_picker_roots,
    list_picker_entries,
)
from src.web.ui_components import (
    extract_single_upload,
    paginate_items,
    redirect_with_flash,
    render_pagination_bar,
    render_server_file_picker,
)
from src.infra.inf_schema_fields import FIELDS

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


def _format_external_row_cells(asset_record: dict, fname: str, media_type: str) -> Tuple[str, str, str]:
    """Format external row cells."""
    safe_ext_url = sanitize_url(fname, allow_relative=False, default="")
    if media_type in ("image", "gif") and safe_ext_url:
        preview_html = f'<img class="icms-thumb" src="{html.escape(safe_ext_url, quote=True)}" alt="">'
    else:
        badge_text = "YouTube" if media_type == "youtube" else "External"
        preview_html = f'<span class="chip">{badge_text}</span>'
    display_label = asset_record.get(FIELDS.ASSET_ORIGINAL_NAME) or fname
    if safe_ext_url:
        name_cell = (
            f'<a href="{html.escape(safe_ext_url, quote=True)}" target="_blank" rel="noopener noreferrer">'
            f"{html.escape(display_label)}</a><br>"
            f'<span class="icms-help">{html.escape(safe_ext_url)}</span>'
        )
    else:
        name_cell = html.escape(display_label)
    return preview_html, name_cell, "External"


def _format_local_row_cells(asset_record: dict, fname: str, media_type: str) -> Tuple[str, str, str]:
    """Format local row cells."""
    preview_html = "-"
    if media_type in ("image", "gif"):
        thumb_name = html.escape(thumbnail_filename(fname))
        preview_html = f'<img class="icms-thumb" src="/media/thumb/{thumb_name}" alt="">'
    return preview_html, html.escape(fname), str(asset_record.get(FIELDS.ASSET_FILE_SIZE, 0))


def _render_media_row(asset_record: dict) -> str:
    """Render media row."""
    rec_uuid = html.escape(asset_record[FIELDS.RECORD_UUID])
    fname = asset_record.get(FIELDS.ASSET_FILENAME) or ""
    domain = asset_record.get(FIELDS.ASSET_DOMAIN) or "content"
    media_type = asset_record.get(FIELDS.ASSET_MEDIA_TYPE) or "image"
    role = asset_record.get(FIELDS.ASSET_ROLE) or "unassigned"
    keep_unused = bool(asset_record.get(FIELDS.ASSET_KEEP_UNUSED))
    assoc_entity = asset_record.get(FIELDS.ASSET_ASSOC_ENTITY) or ""
    assoc_uuid = asset_record.get(FIELDS.ASSET_ASSOC_UUID) or ""
    retained = keep_unused or domain in RETAINED_DOMAINS or bool(assoc_uuid)
    retain_label = (
        "Pinned" if keep_unused
        else ("Domain" if domain in RETAINED_DOMAINS else ("Assoc" if assoc_uuid else "Prunable"))
    )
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
        f"<form method='post' action='/media/toggle-keep/{html.escape(str(rec_uuid), quote=True)}' "
        f"class='icms-inline-form'>{csrf_input()}"
        f"<button class='btn' type='submit'>{pin_label}</button></form>"
        f"<form method='post' action='/media/delete/{html.escape(str(rec_uuid), quote=True)}' "
        f"class='icms-inline-form'>{csrf_input()}"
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
    """Build external registration card."""
    type_opts = "".join(
        f'<option value="{html.escape(val)}">{html.escape(label)}</option>'
        for val, label in EXTERNAL_TYPE_OPTIONS
    )
    return (
        '<div class="card"><h2>Register External Media / YouTube URL</h2>'
        '<p class="muted">Register external images, videos, PDFs, or YouTube URLs (automatically '
        'normalized to privacy-enhanced embeds) alongside local assets.</p>'
        '<form method="post" action="/media/register-url">' + csrf_input() + ''
        '<label>Media or YouTube URL</label>'
        '<input type="url" name="external_url" placeholder="https://www.youtube.com/watch?v=... '
        'or https://cdn.example.org/image.webp" required>'
        '<div class="icms-row">'
        '<div class="icms-col"><label>Title / Display Name</label><input type="text" '
        'name="title" placeholder="Optional title"></div>'
        '<div class="icms-col"><label>Caption</label><input type="text" name="caption" placeholder="Optional '
        'caption"></div>'
        f'<div class="icms-col--sm"><label>Media Type</label><select name="media_type">{type_opts}</select></div>'
        "</div>"
        '<label class="icms-row--md icms-row--center icms-my-8">'
        '<input class="icms-check-input" type="checkbox" name="also_add_to_video_hub" value="1"> Also add YouTube '
        '/ video embed to Video Hub</label>'
        '<details class="icms-advanced-box"><summary>Advanced Metadata (Backend Overrides)</summary>'
        '<div class="icms-row">'
        f'<div class="icms-col--sm"><label>Domain</label><select name="domain">{domain_options_ext}</select></div>'
        f'<div class="icms-col--sm"><label>Role</label><select name="role">{role_options}</select></div>'
        "</div>"
        '<div class="icms-row">'
        '<div class="icms-col--sm"><label>Assoc Entity (optional)</label><input type="text" name="assoc_entity" '
        'placeholder="PageRecord / ExternalMedia"></div>'
        '<div class="icms-col"><label>Assoc UUID (optional)</label><input type="text" name="assoc_uuid" '
        'placeholder="Record UUID"></div>'
        "</div></details>"
        '<button class="btn btn-red" type="submit">Register External URL</button></form></div>'
    )


def _build_media_upload_card(domain_options: str, role_options: str) -> str:
    """Render the Media Library upload form card with advanced metadata overrides."""
    return (
        '<div class="card"><h2>Upload Media Asset</h2>'
        '<p class="muted">Domain and role are assigned automatically from editor context '
        '(default: content / unassigned). Manage site favicon in <a href="/system">Site Settings</a>.</p>'
        '<form method="post" action="/media/upload" enctype="multipart/form-data">'
        + csrf_input()
        + render_server_file_picker("file", label="Media File", required=True, button_label="Browse Media Files")
        + '<label>Caption</label><input type="text" name="caption" placeholder="Caption">'
        '<label class="icms-row--md icms-row--center icms-my-8">'
        '<input class="icms-check-input" type="checkbox" name="keep_unused" value="1"> '
        "Keep even if unused in HTML</label>"
        '<details class="icms-advanced-box"><summary>Advanced Metadata (Backend Overrides)</summary>'
        '<div class="icms-row">'
        f'<div class="icms-col--sm"><label>Domain</label><select name="domain">{domain_options}</select></div>'
        f'<div class="icms-col--sm"><label>Role</label><select name="role">{role_options}</select></div>'
        "</div>"
        '<div class="icms-row">'
        '<div class="icms-col--sm"><label>Assoc Entity (optional)</label>'
        '<input type="text" name="assoc_entity" placeholder="PageRecord / SiteConfig"></div>'
        '<div class="icms-col"><label>Assoc UUID (optional)</label>'
        '<input type="text" name="assoc_uuid" placeholder="Record UUID"></div>'
        "</div></details>"
        '<button class="btn btn-red" type="submit">Upload Media Asset</button></form></div>'
    )


@bp_media.route("/media")
def media_index() -> Any:
    """Handle GET /media (media index)."""
    paths = current_app.config["CMS_PATHS"]
    svc = MediaService(paths)
    active_domain = request.args.get("domain", "").strip().lower()
    active_type = request.args.get("type", "").strip().lower()
    assets = svc.list_assets(domain=active_domain, media_type=active_type)
    orphans = svc.audit_orphaned_storage()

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
        f'<a class="btn{" btn-red" if active_type == mtype else ""}" '
        f'href="/media?domain={html.escape(active_domain)}&type={html.escape(mtype)}">{html.escape(mtype)}</a>'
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
        _build_media_upload_card(domain_options, role_options) +
        f"{ext_card}"
        f'<div class="card"><h2>Assets ({len(assets)})</h2>'
        f'<div class="icms-row--sm icms-mb-8">{"".join(domain_tabs)}</div>'
        f'<div class="icms-row--sm icms-mb-10">{type_links}</div>'
        + render_scroll_table(
            ["Actions", "Preview", "Filename / URL", "Domain", "Type", "Role", "Retention", "Bytes"],
            rows_html,
            empty_message="No media assets yet.",
        )
        +
        f'{render_pagination_bar(media_base, page_num, total_pages, total_items)}'
        f'<p class="icms-help--top">Unregistered files: {len(orphans["unregistered_files"])} | Missing files: '
        f'{len(orphans["missing_files"])} | Prunable content records: {len(orphans["unused_records"])} '
        f'| Orphaned bodies: {len(orphans["orphaned_bodies"])} | Orphaned thumbs: {len(orphans["orphaned_thumbs"])} '
        f'| Reclaimable: {orphans["reclaimable_bytes"]} B</p>'
        '<form class="icms-row icms-row--center icms-mt-10" method="post" action="/media/gc">'
        + csrf_input()
        + '<label class="icms-row--sm icms-row--center">'
        '<input class="icms-check-input" type="checkbox" name="include_unused_records" value="1">'
        ' Also prune unreferenced MediaAsset records</label>'
        '<button class="btn" type="submit">Run Orphan Garbage Collector</button>'
        '</form></div>'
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
    """Handle GET /media/list.json (media list json)."""
    paths = current_app.config["CMS_PATHS"]
    domain = request.args.get("domain", "").strip().lower()
    media_type = request.args.get("type", "").strip().lower()
    return jsonify({"assets": MediaService(paths).list_assets(domain=domain, media_type=media_type)})


@bp_media.route("/media/upload", methods=["POST"])
def media_upload() -> Any:
    """Handle POST /media/upload (media upload)."""
    paths = current_app.config["CMS_PATHS"]
    try:
        picked = extract_single_upload(paths, "file")
        if picked:
            filename, raw_bytes = picked
            domain = request.form.get("domain", "content")
            keep_raw = request.form.get("keep_unused")
            keep_unused = True if keep_raw == "1" else None
            MediaService(paths).upload_bytes(
                filename,
                raw_bytes,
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
    """Handle POST /media/register-url (media register url)."""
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
    """Handle POST /media/toggle-keep/<asset_uuid> (media toggle keep)."""
    paths = current_app.config["CMS_PATHS"]
    svc = MediaService(paths)
    existing = svc.db.get_record_by_uuid("MediaAsset", asset_uuid)
    if existing:
        svc.update_asset_metadata(asset_uuid, {"asset_keep_unused": not bool(existing.get(FIELDS.ASSET_KEEP_UNUSED))})
    return redirect("/media")


@bp_media.route("/media/delete/<asset_uuid>", methods=["POST"])
def media_delete(asset_uuid: str) -> Any:
    """Handle POST /media/delete/<asset_uuid> (media delete)."""
    paths = current_app.config["CMS_PATHS"]
    try:
        MediaService(paths).delete_asset(asset_uuid)
    except ValueError as exc:
        return redirect_with_flash("/media", str(exc), "err")
    return redirect_with_flash("/media", "Deleted media asset.")


@bp_media.route("/media/replace/<theme_key>", methods=["POST"])
def media_replace_backdrop(theme_key: str) -> Any:
    """Handle POST /media/replace/<theme_key> (media replace backdrop)."""
    paths = current_app.config["CMS_PATHS"]
    try:
        picked = extract_single_upload(paths, "file")
        if picked:
            _, raw_bytes = picked
            MediaService(paths).swap_default_backdrop(theme_key, raw_bytes)
            return redirect_with_flash("/media", f"Updated {theme_key} default backdrop.")
    except ValueError as exc:
        return redirect_with_flash("/media", str(exc), "err")
    return redirect("/media")


@bp_media.route("/media/asset/<path:fname>")
def media_serve_asset(fname: str) -> Any:
    """Handle GET /media/asset/<path:fname> (media serve asset)."""
    paths = current_app.config["CMS_PATHS"]
    clean_fname = str(fname or "").lstrip("/")
    if clean_fname.startswith("images/"):
        confined = paths.resolve_confined(clean_fname[len("images/"):], paths.images_dir)
    elif clean_fname.startswith("projects/"):
        confined = paths.resolve_confined(clean_fname[len("projects/"):], paths.projects_media_dir)
    else:
        confined = paths.resolve_confined(clean_fname, paths.assets_dir)
    if not confined.is_file() or confined.is_symlink():
        abort(404)
    is_raster = confined.suffix.lower() in ALLOWED_RASTER_EXTENSIONS
    resp = send_from_directory(str(confined.parent), confined.name, as_attachment=(not is_raster))
    resp.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@bp_media.route("/media/thumb/<fname>")
def media_serve_thumb(fname: str) -> Any:
    """Handle GET /media/thumb/<fname> (media serve thumb)."""
    paths = current_app.config["CMS_PATHS"]
    confined = paths.resolve_confined(fname, paths.thumbs_dir)
    if not confined.is_file() or confined.is_symlink():
        abort(404)
    resp = send_from_directory(str(confined.parent), confined.name)
    resp.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@bp_media.route("/media/fs-picker/list")
def media_fs_picker_list() -> Any:
    """Return confined directory entries from whitelisted server roots for the inline file picker."""
    paths = current_app.config["CMS_PATHS"]
    root_id = request.args.get("root", "").strip()
    rel_path = request.args.get("path", "").strip()
    accept_raw = request.args.get("accept", "").strip()
    query_str = request.args.get("q", "").strip()
    if len(accept_raw) > MAX_ACCEPT_LEN:
        return jsonify({"ok": False, "error": "Accepted extension filter is too long."}), 400
    accept_exts = [part.strip() for part in accept_raw.split(",") if part.strip()] if accept_raw else None
    try:
        payload = list_picker_entries(
            paths,
            root_id=root_id,
            rel_path=rel_path,
            accept_exts=accept_exts,
            query=query_str
        )
        return jsonify(payload)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@bp_media.route("/media/fs-picker/thumb")
def media_fs_picker_thumb() -> Any:
    """Serve a sandboxed WebP thumbnail for a whitelisted raster image picker token."""
    paths = current_app.config["CMS_PATHS"]
    token = request.args.get("token", "").strip()
    if not token:
        return ("", 400)
    try:
        thumb_bytes = generate_picker_thumbnail(paths, token)
    except (ValueError, OSError):
        return ("", 404)
    resp = Response(thumb_bytes, status=200, mimetype="image/webp")
    resp.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _format_file_size(size_bytes: int) -> str:
    """Format byte size into a compact human-readable label."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1048576:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / 1048576:.1f} MB"


def _render_file_browser_cards(listing: Dict[str, Any]) -> str:
    """Render server-side folder navigation and file import cards for /media/files."""
    active_root = listing.get("active_root") or ""
    cards: List[str] = []
    for folder in listing.get("dirs") or []:
        folder_qs = urlencode({"root": active_root, "path": folder["rel_path"]})
        cards.append(
            f'<a class="icms-fs-item" href="/media/files?{folder_qs}">'
            '<div class="icms-fs-item__badge">DIR</div>'
            f'<span class="icms-fs-item__name">{html.escape(folder["name"])}</span>'
            '<span class="icms-fs-item__meta">Open Folder</span></a>'
        )
    for file_item in listing.get("files") or []:
        token = file_item["token"]
        if file_item.get("is_image"):
            preview = (
                f'<img class="icms-fs-item__thumb" loading="lazy" alt="{html.escape(file_item["name"], quote=True)}" '
                f'src="/media/fs-picker/thumb?token={quote(token, safe="")}">'
            )
        else:
            ext_label = (file_item.get("ext") or "FILE").lstrip(".") or "FILE"
            preview = f'<div class="icms-fs-item__badge">{html.escape(ext_label)}</div>'
        import_btn = ""
        if (file_item.get("ext") or "").lower() in ALLOWED_MEDIA_EXTENSIONS:
            import_btn = (
                '<form method="post" action="/media/upload" class="icms-inline-form">'
                f"{csrf_input()}"
                f'<input type="hidden" name="file_picked" value="{html.escape(token, quote=True)}">'
                '<button class="btn btn-red" type="submit">Import to Media</button></form>'
            )
        cards.append(
            '<div class="icms-fs-item">'
            f"{preview}"
            f'<span class="icms-fs-item__name">{html.escape(file_item["name"])}</span>'
            f'<span class="icms-fs-item__meta">{_format_file_size(int(file_item.get("size") or 0))}</span>'
            f"{import_btn}</div>"
        )
    if not cards:
        return '<p class="muted">No matching folders or files in this directory.</p>'
    return f'<div class="icms-fs-grid">{"".join(cards)}</div>'


@bp_media.route("/media/files")
def media_file_browser() -> Any:
    """Built-in server-rendered File Browser (zero browser File System API, zero native OS file picker)."""
    paths = current_app.config["CMS_PATHS"]
    root_id = request.args.get("root", "").strip()
    rel_path = request.args.get("path", "").strip()
    query_str = request.args.get("q", "").strip()
    flash_msg = request.args.get("msg", "")
    flash_level = request.args.get("level", "info")

    try:
        listing = list_picker_entries(paths, root_id=root_id, rel_path=rel_path, query=query_str)
    except ValueError as exc:
        if (root_id or rel_path) and get_allowed_picker_roots(paths):
            return redirect_with_flash("/media/files", str(exc), "err")
        error_body = (
            '<div class="card"><h2>Built-In Server File Browser</h2>'
            f'<p class="muted">{html.escape(str(exc))}</p>'
            '<p class="muted">Configure <code>INTEGRITY_CMS_PICKER_ROOTS</code> or create a whitelisted '
            'media folder (Downloads, DCIM, Pictures, Documents, or imports/).</p>'
            '<a class="btn" href="/media">Back to Media Library</a></div>'
        )
        return render_admin_shell(
            "File Browser",
            error_body,
            get_dashboard_summary(paths),
            breadcrumb="Dashboard / Media / File Browser",
            flash_msg=str(exc),
            flash_level="err",
        )

    active_root = listing["active_root"]
    root_links = "".join(
        f'<a class="icms-fs-root-btn{" is-active" if item["id"] == active_root else ""}" '
        f'href="/media/files?{urlencode({"root": item["id"]})}">{html.escape(item["label"])}</a>'
        for item in listing["roots"]
    )
    crumb_links = "".join(
        f'<a class="icms-fs-crumb" href="/media/files?{urlencode({"root": active_root, "path": crumb["path"]})}">'
        f'{html.escape(crumb["label"])} /</a>'
        for crumb in listing["breadcrumbs"]
    )
    up_html = (
        f'<a class="btn" href="/media/files?{urlencode({"root": active_root, "path": listing["parent_path"]})}">'
        'Up One Level</a>'
        if listing["rel_path"]
        else ""
    )
    body = (
        '<div class="card"><h2>Built-In Server File Browser</h2>'
        '<p class="muted">Browse whitelisted local folders directly on the Flask server with zero native '
        'OS file picker and zero browser File System API.</p>'
        f'<div class="icms-fs-modal__roots icms-my-8">{root_links}</div>'
        f'<div class="icms-fs-modal__crumbs icms-my-8">{crumb_links} {up_html}</div>'
        '<form method="get" action="/media/files" class="icms-row--sm icms-my-8">'
        f'<input type="hidden" name="root" value="{html.escape(active_root, quote=True)}">'
        f'<input type="hidden" name="path" value="{html.escape(listing["rel_path"], quote=True)}">'
        f'<input type="search" name="q" value="{html.escape(query_str, quote=True)}" placeholder="Filter '
        'filenames in this folder...">'
        '<button class="btn" type="submit">Filter</button>'
        '<a class="btn" href="/media">Back to Media Library</a></form>'
        + (
            '<p class="muted">Showing the first batch of matching items in this folder. Use the filter box to '
            'narrow results.</p>'
            if listing.get("truncated")
            else ""
        )
        + f'{_render_file_browser_cards(listing)}</div>'
    )
    return render_admin_shell(
        "File Browser",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Media / File Browser",
        flash_msg=flash_msg,
        flash_level=flash_level,
    )


@bp_media.route("/media/gc", methods=["POST"])
def media_gc() -> Any:
    """Handle POST /media/gc (media gc)."""
    paths = current_app.config["CMS_PATHS"]
    include_unused = request.form.get("include_unused_records") == "1"
    try:
        report = MediaService(paths).garbage_collect_orphans(
            remove_unregistered=True,
            remove_orphaned_bodies=True,
            remove_orphaned_thumbs=True,
            remove_unused_records=include_unused,
            dry_run=False,
        )
        msg = (
            f"GC complete: removed {report['total_removed']} item(s) "
            f"(files={len(report['removed_unregistered'])}, "
            f"bodies={len(report['removed_orphaned_bodies'])}, "
            f"thumbs={len(report['removed_orphaned_thumbs'])}, "
            f"records={len(report['removed_unused_records'])}, "
            f"freed={report['freed_bytes']} B)."
        )
        return redirect_with_flash("/media", msg)
    except (OSError, ValueError) as exc:
        return redirect_with_flash("/media", str(exc), "err")

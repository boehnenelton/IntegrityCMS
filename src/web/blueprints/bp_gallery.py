# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Web Blueprint: Image Gallery Taxonomy, ImgBB Upload API & Tracking,
Editorial/Project Asset Assignment, and Album Creation (External Links & File Imports).
"""

from __future__ import annotations

import html
from typing import Any, Dict, List

from flask import Blueprint, current_app, request

from src.domain.dom_gallery import GALLERY_HERO_MODES, GALLERY_SOURCE_LABELS, GALLERY_VISIBILITIES
from src.domain.dom_security import safe_int
from src.infra.inf_web_shell import csrf_input, render_admin_shell, render_scroll_table
from src.web.ui_components import redirect_with_flash, render_server_file_picker
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_gallery import ImageGalleryService
from src.services.svc_media import is_external_media_url, thumbnail_filename
from src.services.svc_lifecycle import get_dashboard_summary

bp_gallery = Blueprint("bp_gallery", __name__)


def _render_options(rows: List[Dict[str, Any]], val_key: str, label_key: str, selected: str = "") -> str:
    """Render HTML <option> elements with a leading blank None option."""
    parts = ['<option value="">-- None --</option>']
    for row in rows:
        val = str(row.get(val_key) or "")
        label = str(row.get(label_key) or val)
        sel = " selected" if val == selected else ""
        parts.append(f'<option value="{html.escape(val, quote=True)}"{sel}>{html.escape(label)}</option>')
    return "".join(parts)


def _render_visibility_options(selected: str = "public") -> str:
    """Render visibility select options."""
    labels = {
        "public": "Public (Feed + Embeds + Post Assets)",
        "unlisted": "Unlisted (Hidden from Feed, Embeds & Assets OK)",
        "private": "Private (Admin Only - Never Published)",
    }
    return "".join(
        f'<option value="{vis}"{" selected" if vis == selected else ""}>{html.escape(labels[vis])}</option>'
        for vis in GALLERY_VISIBILITIES
    )


def _render_settings_card(settings: Dict[str, Any], images: List[Dict[str, Any]]) -> str:
    """Render the Gallery Feed visibility, Hero mode, and ImgBB API key configuration card."""
    pub_chk = " checked" if settings.get("gallery_feed_public", True) else ""
    hero_mode = str(settings.get("gallery_feed_hero_mode") or "latest")
    hero_opts = "".join(
        f'<option value="{mode}"{" selected" if mode == hero_mode else ""}>{mode.title()}</option>'
        for mode in GALLERY_HERO_MODES
    )
    feat_opts = _render_options(images, "record_uuid", "asset_caption", str(settings.get("gallery_feed_featured_uuid") or ""))
    status_badge = "Configured" if settings.get("imgbb_configured") else "Not Set (set IMGBB_API_KEY env or key ref)"
    key_ref_val = html.escape(str(settings.get("imgbb_api_key_ref") or "ENV:IMGBB_API_KEY"), quote=True)
    exp_val = safe_int(settings.get("imgbb_default_expiration"), 0)

    return (
        '<div class="card"><h2>Gallery Feed &amp; ImgBB API Settings</h2>'
        f'<p class="muted">ImgBB API Status: <strong>{html.escape(status_badge)}</strong>. '
        'Disable the public feed to hide /gallery/ while still using tracked ImgBB images as post assets or [[image:slug]] / [[gallery:slug]] embeds.</p>'
        '<form method="post" action="/gallery-admin/settings">'
        + csrf_input()
        + '<div class="icms-row">'
        f'<div class="icms-col"><label><input type="checkbox" name="gallery_feed_public" value="1"{pub_chk}> '
        'Publish Public /gallery/ Feed</label></div>'
        f'<div class="icms-col"><label>Top Hero Mode</label><select name="gallery_feed_hero_mode">{hero_opts}</select></div>'
        f'<div class="icms-col"><label>Pinned Hero Image (optional)</label><select name="gallery_feed_featured_uuid">{feat_opts}</select></div>'
        "</div>"
        '<div class="icms-row">'
        f'<div class="icms-col"><label>ImgBB API Key Ref (ENV:IMGBB_API_KEY or vault key)</label>'
        f'<input type="text" name="imgbb_api_key_ref" value="{key_ref_val}" placeholder="ENV:IMGBB_API_KEY"></div>'
        f'<div class="icms-col--sm"><label>Default ImgBB Expiration (sec, 0=never)</label>'
        f'<input type="number" name="imgbb_default_expiration" min="0" value="{exp_val}"></div>'
        "</div>"
        '<button class="btn btn-red" type="submit">Save Gallery &amp; ImgBB Settings</button></form></div>'
    )


def _render_upload_import_card(albums: List[Dict[str, Any]], projects: List[Dict[str, Any]]) -> str:
    """Render the ImgBB upload + external/local image import form (zero native file inputs)."""
    album_opts = _render_options(albums, "record_uuid", "playlist_title")
    proj_opts = _render_options(projects, "record_uuid", "project_title")
    picker_html = render_server_file_picker("gallery_file_token", accept=".png,.jpg,.jpeg,.webp,.gif", button_label="Browse Server Image")
    return (
        '<div class="card"><h2>Upload to ImgBB or Import Image</h2>'
        '<p class="muted">Pick a server image or paste an external URL. Checked ImgBB uploads return a hosted URL and track full ImgBB metadata in MediaAsset for posts, projects, and albums.</p>'
        '<form method="post" action="/gallery-admin/imgbb-upload">'
        + csrf_input()
        + '<div class="icms-row">'
        f'<div class="icms-col"><label>Server File Import (optional)</label>{picker_html}</div>'
        '<div class="icms-col"><label>External Image URL (optional)</label>'
        '<input type="url" name="external_image_url" placeholder="https://i.ibb.co/... or https://example.org/photo.jpg"></div>'
        "</div>"
        '<div class="icms-row">'
        '<div class="icms-col"><label>Caption / Title</label><input type="text" name="asset_caption" placeholder="Optional caption"></div>'
        '<div class="icms-col"><label>Tags (comma-separated)</label><input type="text" name="gallery_tags" placeholder="screenshot, ui, release"></div>'
        f'<div class="icms-col"><label>Visibility</label><select name="gallery_visibility">{_render_visibility_options("public")}</select></div>'
        "</div>"
        '<div class="icms-row">'
        f'<div class="icms-col"><label>Add to Album (optional)</label><select name="album_uuid">{album_opts}</select></div>'
        f'<div class="icms-col"><label>Link to Project (optional)</label><select name="project_uuid">{proj_opts}</select></div>'
        '<div class="icms-col--sm"><label>ImgBB Expiration (sec, 0=never)</label><input type="number" name="imgbb_expiration" min="0" value="0"></div>'
        "</div>"
        '<div class="icms-row">'
        '<div class="icms-col"><label><input type="checkbox" name="upload_to_imgbb" value="1" checked> Upload via ImgBB API &amp; Track</label></div>'
        '<div class="icms-col"><label><input type="checkbox" name="is_featured" value="1"> Feature as Top Main Gallery Image</label></div>'
        "</div>"
        '<button class="btn btn-red" type="submit">Upload / Import &amp; Track Image</button></form></div>'
    )


def _image_thumb_html(img: Dict[str, Any]) -> str:
    """Return a safe thumbnail <img> for an ImgBB, external, or local tracked gallery asset."""
    meta = img.get("gallery_meta") or {}
    raw_fname = str(img.get("asset_filename") or "").strip()
    preview_src = str(meta.get("imgbb_thumb_url") or meta.get("imgbb_display_url") or "").strip()
    if not preview_src:
        if is_external_media_url(raw_fname):
            preview_src = raw_fname
        elif raw_fname:
            preview_src = f"/media/thumb/{html.escape(thumbnail_filename(raw_fname), quote=True)}"
    if not preview_src:
        return ""
    return f'<img class="icms-thumb" src="{html.escape(preview_src, quote=True)}" alt="" loading="lazy">'


def _render_image_rows(
    images: List[Dict[str, Any]],
    pages: List[Dict[str, Any]],
    projects: List[Dict[str, Any]],
) -> str:
    """Render tracked images ledger rows with Actions column FIRST on the left."""
    page_opts = _render_options(pages, "record_uuid", "page_title")
    proj_opts = _render_options(projects, "record_uuid", "project_title")
    rows: List[str] = []
    for img in images:
        uid = html.escape(str(img.get("record_uuid") or ""), quote=True)
        meta = img.get("gallery_meta") or {}
        src_mode = str(meta.get("source_mode") or "local")
        src_label = html.escape(GALLERY_SOURCE_LABELS.get(src_mode, src_mode))
        vis_label = html.escape(str(meta.get("visibility") or "public"))
        caption = html.escape(str(img.get("asset_caption") or img.get("asset_original_name") or "Image"))
        slug = html.escape(str(img.get("gallery_slug") or ""))
        imgbb_id = html.escape(str(meta.get("imgbb_id") or "-"))
        viewer_url = str(meta.get("imgbb_url_viewer") or "")
        viewer_cell = f'<a href="{html.escape(viewer_url, quote=True)}" target="_blank" rel="noopener">{imgbb_id}</a>' if viewer_url else imgbb_id
        tags_str = html.escape(", ".join(meta.get("tags") or []))
        assign_post_form = (
            f'<form method="post" action="/gallery-admin/assign-post" class="icms-inline-form">{csrf_input()}'
            f'<input type="hidden" name="asset_uuid" value="{uid}">'
            f'<select name="page_uuid">{page_opts}</select>'
            '<select name="slot"><option value="featured">Featured</option><option value="og">OG</option></select>'
            '<button class="btn" type="submit">Set Post Asset</button></form>'
        )
        assign_proj_form = (
            f'<form method="post" action="/gallery-admin/assign-project" class="icms-inline-form">{csrf_input()}'
            f'<input type="hidden" name="asset_uuid" value="{uid}">'
            f'<select name="project_uuid">{proj_opts}</select>'
            '<button class="btn" type="submit">Set Project Asset</button></form>'
        )
        delete_form = (
            f'<form method="post" action="/gallery-admin/image/delete/{html.escape(str(uid), quote=True)}" class="icms-inline-form">{csrf_input()}'
            '<button class="btn btn-danger" type="submit">Delete</button></form>'
        )
        actions = (
            f'<div class="row-actions">'
            f'<a class="btn" href="/gallery-admin/image/{html.escape(str(uid), quote=True)}">Edit</a>'
            f"{assign_post_form}{assign_proj_form}{delete_form}"
            "</div>"
        )
        rows.append(
            f"<tr><td>{actions}</td>"
            f"<td>{_image_thumb_html(img)}</td>"
            f"<td><strong>{caption}</strong><div class='muted'>[[image:{slug}]]</div></td>"
            f"<td>{src_label}</td><td>{vis_label}</td><td>{viewer_cell}</td><td>{tags_str}</td></tr>"
        )
    if not rows:
        return '<tr><td colspan="7" class="muted">No tracked gallery images yet. Upload via ImgBB or import above.</td></tr>'
    return "".join(rows)


def _render_album_rows(albums: List[Dict[str, Any]]) -> str:
    """Render Image Albums table rows with Actions column FIRST on the left."""
    rows: List[str] = []
    for album in albums:
        uid = html.escape(str(album.get("record_uuid") or ""), quote=True)
        meta = album.get("album_meta") or {}
        title = html.escape(str(album.get("playlist_title") or "Album"))
        slug = html.escape(str(album.get("playlist_slug") or ""))
        vis = html.escape(str(meta.get("visibility") or "public"))
        count = len(album.get("items") or [])
        actions = (
            '<div class="row-actions">'
            f'<a class="btn" href="/gallery-admin/albums/edit/{html.escape(str(uid), quote=True)}">Edit</a>'
            f'<form method="post" action="/gallery-admin/albums/delete/{html.escape(str(uid), quote=True)}" class="icms-inline-form">{csrf_input()}'
            '<button class="btn btn-danger" type="submit">Delete</button></form></div>'
        )
        rows.append(
            f"<tr><td>{actions}</td><td><strong>{title}</strong><div class='muted'>[[gallery:{slug}]]</div></td>"
            f"<td>{vis}</td><td>{count}</td></tr>"
        )
    if not rows:
        return '<tr><td colspan="4" class="muted">No image albums yet.</td></tr>'
    return "".join(rows)


@bp_gallery.route("/gallery-admin")
def gallery_index() -> Any:
    paths = current_app.config["CMS_PATHS"]
    svc = ImageGalleryService(paths)
    crud = EntityCRUDService(paths)
    source_filter = (request.args.get("source") or "").strip().lower() or None
    images = svc.list_images(source_filter=source_filter)
    albums = svc.list_albums()
    settings = svc.get_gallery_settings()
    pages = crud.list_records("PageRecord")
    projects = crud.list_records("ProjectShowcase")

    nav_bar = (
        '<div class="icms-row--sm icms-mb-12">'
        '<a class="btn btn-red" href="/gallery-admin">Images &amp; ImgBB</a>'
        '<a class="btn" href="/gallery-admin/albums">Albums Builder</a>'
        '<a class="btn" href="/gallery-admin?source=imgbb">Filter: ImgBB Only</a>'
        '<a class="btn" href="/gallery-admin?source=external">Filter: External</a>'
        '<a class="btn" href="/gallery-admin?source=local">Filter: Local</a>'
        "</div>"
    )
    img_table = render_scroll_table(
        ["Actions", "Preview", "Image / Shortcode", "Source", "Visibility", "ImgBB ID", "Tags"],
        _render_image_rows(images, pages, projects),
    )
    alb_table = render_scroll_table(
        ["Actions", "Album / Shortcode", "Visibility", "Images"],
        _render_album_rows(albums),
    )
    body = (
        nav_bar
        + _render_settings_card(settings, images)
        + _render_upload_import_card(albums, projects)
        + f'<div class="card"><h2>Tracked Images &amp; ImgBB Ledger ({len(images)})</h2>{img_table}</div>'
        + f'<div class="card"><h2>Image Albums ({len(albums)})</h2>{alb_table}</div>'
    )
    return render_admin_shell("Image Gallery & ImgBB", body, get_dashboard_summary(paths))


@bp_gallery.route("/gallery-admin/settings", methods=["POST"])
def gallery_settings_save() -> Any:
    paths = current_app.config["CMS_PATHS"]
    try:
        ImageGalleryService(paths).save_gallery_settings(dict(request.form))
    except ValueError as exc:
        return redirect_with_flash("/gallery-admin", str(exc), level="error")
    return redirect_with_flash("/gallery-admin", "Saved Image Gallery & ImgBB settings.")


@bp_gallery.route("/gallery-admin/imgbb-upload", methods=["POST"])
def gallery_imgbb_upload() -> Any:
    paths = current_app.config["CMS_PATHS"]
    svc = ImageGalleryService(paths)
    form = dict(request.form)
    picker_token = str(form.get("gallery_file_token") or "").strip()
    ext_url = str(form.get("external_image_url") or "").strip()
    use_imgbb = str(form.get("upload_to_imgbb") or "").strip().lower() in ("1", "true", "yes", "on")
    kwargs = {
        "caption": str(form.get("asset_caption") or "").strip(),
        "tags": str(form.get("gallery_tags") or "").strip(),
        "visibility": str(form.get("gallery_visibility") or "public"),
        "is_featured": str(form.get("is_featured") or "").strip().lower() in ("1", "true", "yes", "on"),
        "project_uuid": str(form.get("project_uuid") or "").strip(),
        "album_uuid": str(form.get("album_uuid") or "").strip(),
    }
    exp_sec = safe_int(form.get("imgbb_expiration"), 0)

    try:
        if picker_token and use_imgbb:
            svc.upload_file_to_imgbb_and_track(picker_token, expiration=exp_sec, **kwargs)
            return redirect_with_flash("/gallery-admin", "Uploaded server image to ImgBB and tracked in MediaAsset.")
        if picker_token:
            svc.import_local_file_and_track(picker_token, **kwargs)
            return redirect_with_flash("/gallery-admin", "Imported local image into Gallery.")
        if ext_url and use_imgbb:
            svc.upload_url_to_imgbb_and_track(ext_url, expiration=exp_sec, **kwargs)
            return redirect_with_flash("/gallery-admin", "Re-hosted external URL on ImgBB and tracked in MediaAsset.")
        if ext_url:
            svc.import_external_image_and_track(ext_url, **kwargs)
            return redirect_with_flash("/gallery-admin", "Tracked external image URL in Gallery.")
        return redirect_with_flash("/gallery-admin", "Select a server file or enter an external image URL.", level="error")
    except (ValueError, RuntimeError) as exc:
        return redirect_with_flash("/gallery-admin", str(exc), level="error")


@bp_gallery.route("/gallery-admin/assign-post", methods=["POST"])
def gallery_assign_post() -> Any:
    paths = current_app.config["CMS_PATHS"]
    asset_uuid = str(request.form.get("asset_uuid") or "").strip()
    page_uuid = str(request.form.get("page_uuid") or "").strip()
    slot = str(request.form.get("slot") or "featured").strip()
    if not asset_uuid or not page_uuid:
        return redirect_with_flash("/gallery-admin", "Choose a target Editorial post first.", level="error")
    try:
        ImageGalleryService(paths).assign_image_to_post(asset_uuid, page_uuid, slot=slot)
    except ValueError as exc:
        return redirect_with_flash("/gallery-admin", str(exc), level="error")
    return redirect_with_flash("/gallery-admin", f"Assigned image as post {slot} asset.")


@bp_gallery.route("/gallery-admin/assign-project", methods=["POST"])
def gallery_assign_project() -> Any:
    paths = current_app.config["CMS_PATHS"]
    asset_uuid = str(request.form.get("asset_uuid") or "").strip()
    project_uuid = str(request.form.get("project_uuid") or "").strip()
    slot = str(request.form.get("slot") or "featured").strip()
    if not asset_uuid or not project_uuid:
        return redirect_with_flash("/gallery-admin", "Choose a target Project first.", level="error")
    try:
        ImageGalleryService(paths).assign_image_to_project(asset_uuid, project_uuid, slot=slot)
    except ValueError as exc:
        return redirect_with_flash("/gallery-admin", str(exc), level="error")
    return redirect_with_flash("/gallery-admin", "Assigned image as project asset.")


@bp_gallery.route("/gallery-admin/image/delete/<asset_uuid>", methods=["POST"])
def gallery_image_delete(asset_uuid: str) -> Any:
    paths = current_app.config["CMS_PATHS"]
    deleted = ImageGalleryService(paths).delete_image(asset_uuid)
    if not deleted:
        return redirect_with_flash("/gallery-admin", "Image not found.", level="error")
    return redirect_with_flash("/gallery-admin", "Deleted tracked image and updated albums.")


@bp_gallery.route("/gallery-admin/image/<asset_uuid>", methods=["GET", "POST"])
def gallery_image_edit(asset_uuid: str) -> Any:
    paths = current_app.config["CMS_PATHS"]
    svc = ImageGalleryService(paths)
    crud = EntityCRUDService(paths)
    if request.method == "POST":
        try:
            svc.update_image_metadata(asset_uuid, dict(request.form))
        except ValueError as exc:
            return redirect_with_flash("/gallery-admin", str(exc), level="error")
        return redirect_with_flash("/gallery-admin", "Updated image metadata.")

    img = svc.get_image(asset_uuid)
    if not img:
        return redirect_with_flash("/gallery-admin", "Image not found.", level="error")
    meta = img.get("gallery_meta") or {}
    projects = crud.list_records("ProjectShowcase")
    proj_opts = _render_options(projects, "record_uuid", "project_title", str(meta.get("project_uuid") or ""))
    feat_chk = " checked" if meta.get("is_featured") else ""
    tags_csv = html.escape(", ".join(meta.get("tags") or []), quote=True)
    caption_val = html.escape(str(img.get("asset_caption") or ""), quote=True)
    slug_val = html.escape(str(img.get("gallery_slug") or ""), quote=True)
    imgbb_info = (
        f'<p class="muted">ImgBB ID: <code>{html.escape(str(meta.get("imgbb_id") or "-"))}</code> | '
        f'Display URL: <code>{html.escape(str(meta.get("imgbb_display_url") or img.get("asset_filename") or ""))}</code></p>'
    )
    body = (
        '<div class="card"><h2>Edit Tracked Image</h2>'
        + imgbb_info
        + f'<form method="post" action="/gallery-admin/image/{html.escape(asset_uuid, quote=True)}">'
        + csrf_input()
        + f'<label>Caption</label><input type="text" name="asset_caption" value="{caption_val}">'
        + f'<label>Shortcode Slug ([[image:slug]])</label><input type="text" name="gallery_slug" value="{slug_val}">'
        + f'<label>Visibility</label><select name="gallery_visibility">{_render_visibility_options(str(meta.get("visibility") or "public"))}</select>'
        + f'<label>Tags</label><input type="text" name="gallery_tags" value="{tags_csv}">'
        + f'<label>Linked Project</label><select name="project_uuid">{proj_opts}</select>'
        + f'<label><input type="checkbox" name="is_featured" value="1"{feat_chk}> Feature as Top Main Gallery Image</label>'
        + '<div class="icms-row--md"><button class="btn btn-red" type="submit">Save Changes</button>'
        + '<a class="btn" href="/gallery-admin">Back to Gallery</a></div></form></div>'
    )
    return render_admin_shell("Edit Gallery Image", body, get_dashboard_summary(paths))


@bp_gallery.route("/gallery-admin/albums", methods=["GET", "POST"])
def gallery_albums() -> Any:
    paths = current_app.config["CMS_PATHS"]
    svc = ImageGalleryService(paths)
    crud = EntityCRUDService(paths)
    if request.method == "POST":
        try:
            svc.create_album(
                dict(request.form),
                picker_tokens_raw=str(request.form.get("album_import_files") or ""),
                existing_asset_uuids=request.form.getlist("existing_asset_uuids"),
            )
        except (ValueError, RuntimeError) as exc:
            return redirect_with_flash("/gallery-admin/albums", str(exc), level="error")
        return redirect_with_flash("/gallery-admin/albums", "Created image album.")

    albums = svc.list_albums()
    images = svc.list_images()
    projects = crud.list_records("ProjectShowcase")
    proj_opts = _render_options(projects, "record_uuid", "project_title")
    multi_picker = render_server_file_picker(
        "album_import_files",
        accept=".png,.jpg,.jpeg,.webp,.gif",
        multiple=True,
        button_label="Import Multiple Server Images",
    )
    existing_checks = "".join(
        f'<label><input type="checkbox" name="existing_asset_uuids" value="{html.escape(img["record_uuid"], quote=True)}"> '
        f'{html.escape(str(img.get("asset_caption") or img.get("asset_original_name") or img["record_uuid"]))}</label>'
        for img in images[:30]
    )
    create_card = (
        '<div class="card"><h2>Create Image Album (External Links, File Imports, or Existing Assets)</h2>'
        '<form method="post" action="/gallery-admin/albums">'
        + csrf_input()
        + '<div class="icms-row">'
        '<div class="icms-col"><label>Album Title</label><input type="text" name="album_title" required placeholder="Release Screenshots"></div>'
        '<div class="icms-col"><label>Album Slug (optional)</label><input type="text" name="album_slug" placeholder="auto-from-title"></div>'
        f'<div class="icms-col"><label>Visibility</label><select name="album_visibility">{_render_visibility_options("public")}</select></div>'
        "</div>"
        '<label>Description</label><textarea name="album_desc" rows="2"></textarea>'
        '<label>External Image Links (one https:// URL per line)</label>'
        '<textarea name="album_external_urls" rows="4" placeholder="https://i.ibb.co/...\nhttps://example.org/photo.webp"></textarea>'
        f'<label>Import Server Image Files (multi-select)</label>{multi_picker}'
        '<div class="icms-row">'
        '<div class="icms-col"><label>Tags (comma-separated)</label><input type="text" name="album_tags" placeholder="gallery, photos"></div>'
        f'<div class="icms-col"><label>Linked Project (optional)</label><select name="album_project_uuid">{proj_opts}</select></div>'
        "</div>"
        '<div class="icms-row">'
        '<div class="icms-col"><label><input type="checkbox" name="upload_to_imgbb" value="1"> Upload Imported Files / Links to ImgBB</label></div>'
        '<div class="icms-col"><label><input type="checkbox" name="is_featured" value="1"> Feature Album</label></div>'
        "</div>"
        + (f'<fieldset class="icms-subbox"><legend>Or Include Existing Tracked Images</legend><div class="icms-row">{existing_checks}</div></fieldset>' if existing_checks else "")
        + '<button class="btn btn-red" type="submit">Create Album</button> '
        '<a class="btn" href="/gallery-admin">Back to Gallery</a></form></div>'
    )
    alb_table = render_scroll_table(
        ["Actions", "Album / Shortcode", "Visibility", "Images"],
        _render_album_rows(albums),
    )
    body = create_card + f'<div class="card"><h2>Existing Albums ({len(albums)})</h2>{alb_table}</div>'
    return render_admin_shell("Image Albums", body, get_dashboard_summary(paths))


@bp_gallery.route("/gallery-admin/albums/edit/<album_uuid>", methods=["GET", "POST"])
def gallery_album_edit(album_uuid: str) -> Any:
    paths = current_app.config["CMS_PATHS"]
    svc = ImageGalleryService(paths)
    crud = EntityCRUDService(paths)
    if request.method == "POST":
        try:
            svc.update_album(
                album_uuid,
                dict(request.form),
                picker_tokens_raw=str(request.form.get("album_import_files") or ""),
                selected_asset_uuids=request.form.getlist("existing_asset_uuids"),
            )
        except (ValueError, RuntimeError) as exc:
            return redirect_with_flash("/gallery-admin/albums", str(exc), level="error")
        return redirect_with_flash("/gallery-admin/albums", "Updated image album.")

    album = svc.get_album(album_uuid)
    if not album:
        return redirect_with_flash("/gallery-admin/albums", "Album not found.", level="error")
    meta = album.get("album_meta") or {}
    current_uids = set(album.get("asset_uuids") or [])
    images = svc.list_images()
    projects = crud.list_records("ProjectShowcase")
    proj_opts = _render_options(projects, "record_uuid", "project_title", str(meta.get("project_uuid") or ""))
    multi_picker = render_server_file_picker(
        "album_import_files",
        accept=".png,.jpg,.jpeg,.webp,.gif",
        multiple=True,
        button_label="Append Server Images",
    )
    existing_checks = "".join(
        f'<label><input type="checkbox" name="existing_asset_uuids" value="{html.escape(img["record_uuid"], quote=True)}"'
        f'{" checked" if img["record_uuid"] in current_uids else ""}> '
        f'{html.escape(str(img.get("asset_caption") or img.get("asset_original_name") or img["record_uuid"]))}</label>'
        for img in images[:40]
    )
    body = (
        '<div class="card"><h2>Edit Image Album</h2>'
        f'<form method="post" action="/gallery-admin/albums/edit/{html.escape(album_uuid, quote=True)}">'
        + csrf_input()
        + f'<label>Album Title</label><input type="text" name="album_title" required value="{html.escape(str(album.get("playlist_title") or ""), quote=True)}">'
        + f'<label>Album Slug</label><input type="text" name="album_slug" value="{html.escape(str(album.get("playlist_slug") or ""), quote=True)}">'
        + f'<label>Visibility</label><select name="album_visibility">{_render_visibility_options(str(meta.get("visibility") or "public"))}</select>'
        + f'<label>Description</label><textarea name="album_desc" rows="2">{html.escape(str(album.get("playlist_desc") or ""))}</textarea>'
        + f'<label>Append External Image Links (one URL per line)</label><textarea name="album_external_urls" rows="3"></textarea>'
        + f'<label>Append Server Image Files</label>{multi_picker}'
        + f'<label>Tags</label><input type="text" name="album_tags" value="{html.escape(", ".join(meta.get("tags") or []), quote=True)}">'
        + f'<label>Linked Project</label><select name="album_project_uuid">{proj_opts}</select>'
        + '<label><input type="checkbox" name="upload_to_imgbb" value="1"> Upload Newly Appended Files / Links to ImgBB</label>'
        + f'<fieldset class="icms-subbox"><legend>Included Images</legend><div class="icms-row">{existing_checks}</div></fieldset>'
        + '<div class="icms-row--md"><button class="btn btn-red" type="submit">Save Album</button>'
        + '<a class="btn" href="/gallery-admin/albums">Back to Albums</a></div></form></div>'
    )
    return render_admin_shell("Edit Image Album", body, get_dashboard_summary(paths))


@bp_gallery.route("/gallery-admin/albums/delete/<album_uuid>", methods=["POST"])
def gallery_album_delete(album_uuid: str) -> Any:
    paths = current_app.config["CMS_PATHS"]
    ImageGalleryService(paths).delete_album(album_uuid)
    return redirect_with_flash("/gallery-admin/albums", "Deleted image album.")

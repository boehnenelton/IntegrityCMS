# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Blueprint: Video Hub (/videos, /videos/new, /videos/edit/<uuid>,
/videos/delete/<uuid>, /videos/playlists, /videos/playlists/delete/<uuid>).
Supports YouTube, Direct Video (local MediaAsset or HTTPS URL), and X / Twitter
video imports with tagging and optional Description / Transcript / Details tabs.
"""

from __future__ import annotations

import html
from typing import Any, Dict, List, Optional

from flask import Blueprint, current_app, request

from src.domain.dom_security import safe_int
from src.domain.dom_videos import (
    VIDEO_HERO_MODES,
    VIDEO_HERO_MODE_LABELS,
    VIDEO_SOURCE_LABELS,
    VIDEO_SOURCE_TYPES,
    VIDEO_VISIBILITIES,
    VIDEO_VISIBILITY_LABELS,
    normalize_video_hero_mode,
    normalize_video_source_type,
    normalize_video_visibility,
)
from src.infra.inf_web_shell import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import get_dashboard_summary
from src.services.svc_videos import VideoHubService
from src.web.ui_components import paginate_items, redirect_with_flash, render_pagination_bar
from src.infra.inf_schema_fields import FIELDS

bp_video_hub = Blueprint("bp_video_hub", __name__)


def _render_select_options(items: List[Dict[str, Any]], value_key: str, label_key: str, selected: str) -> str:
    """Build escaped <option> HTML elements with an empty default choice."""
    opts = ['<option value="">-- None --</option>']
    for item in items:
        val = str(item.get(value_key) or "")
        lbl = str(item.get(label_key) or val)
        sel_attr = " selected" if val and val == selected else ""
        opts.append(f'<option value="{html.escape(val, quote=True)}"{sel_attr}>{html.escape(lbl)}</option>')
    return "".join(opts)


def _render_checkbox(name: str, label: str, checked: bool) -> str:
    """Render a clean labeled checkbox control without inline styles."""
    checked_attr = " checked" if checked else ""
    return (
        '<label class="video-check-item">'
        f'<input type="checkbox" name="{html.escape(name, quote=True)}" value="1"{checked_attr}>'
        f"<span>{html.escape(label)}</span>"
        "</label>"
    )


def _render_source_import_cards(media_assets: List[Dict[str, Any]]) -> str:
    """Render three dedicated source-type import cards (YouTube, Direct Video, X / Twitter)."""
    local_opts = _render_select_options(media_assets, "record_uuid", "asset_original_name", "")

    youtube_card = (
        '<section class="card video-source-card">'
        "<h3>YouTube Import</h3>"
        '<p class="muted">Paste any watch, youtu.be, shorts, or embed URL (stored as privacy-enhanced '
        'youtube-nocookie.com).</p>'
        f'<form method="post" action="/videos">{csrf_input()}'
        '<input type="hidden" name="extmedia_type" value="youtube">'
        '<label>Title</label><input type="text" name="extmedia_title" required placeholder="Video title">'
        '<label>YouTube URL</label><input type="url" name="extmedia_url" '
        'required placeholder="https://www.youtube.com/watch?v=...">'
        '<label>Tags (comma-separated)</label><input type="text" name="video_tags" placeholder="tutorial, '
        'demo, release">'
        '<div class="video-card-actions">'
        '<button class="btn btn-red" type="submit">Quick Import</button> '
        '<a class="btn" href="/videos/new?source=youtube">Full Composer</a>'
        "</div></form></section>"
    )

    direct_card = (
        '<section class="card video-source-card">'
        "<h3>Direct Video Import</h3>"
        '<p class="muted">Select a local uploaded MediaAsset or enter a direct HTTPS video URL (.mp4 / .webm).</p>'
        f'<form method="post" action="/videos">{csrf_input()}'
        '<input type="hidden" name="extmedia_type" value="direct">'
        '<label>Title</label><input type="text" name="extmedia_title" required placeholder="Direct video title">'
        f'<label>Local MediaAsset (optional)</label><select name="local_asset_fk">{local_opts}</select>'
        '<label>Or Direct Video URL</label><input type="url" name="extmedia_url" '
        'placeholder="https://cdn.example.com/video.mp4">'
        '<label>Tags (comma-separated)</label><input type="text" name="video_tags" placeholder="screencast, local">'
        '<div class="video-card-actions">'
        '<button class="btn btn-red" type="submit">Quick Import</button> '
        '<a class="btn" href="/videos/new?source=direct">Full Composer</a>'
        "</div></form></section>"
    )

    twitter_card = (
        '<section class="card video-source-card">'
        "<h3>X / Twitter Link Import</h3>"
        '<p class="muted">Import an x.com or twitter.com video status URL as a zero-tracking static video card.</p>'
        f'<form method="post" action="/videos">{csrf_input()}'
        '<input type="hidden" name="extmedia_type" value="twitter">'
        '<label>Title</label><input type="text" name="extmedia_title" required placeholder="Clip title">'
        '<label>X / Twitter Status URL</label><input type="url" name="extmedia_url" '
        'required placeholder="https://x.com/handle/status/1234567890">'
        '<label>Tags (comma-separated)</label><input type="text" name="video_tags" placeholder="clip, announcement">'
        '<div class="video-card-actions">'
        '<button class="btn btn-red" type="submit">Quick Import</button> '
        '<a class="btn" href="/videos/new?source=twitter">Full Composer</a>'
        "</div></form></section>"
    )

    return f'<div class="video-source-grid">{youtube_card}{direct_card}{twitter_card}</div>'


from src.web.ui_components import render_visibility_options


def _render_video_visibility_options(selected_vis: str) -> str:
    """Build <option> tags for video visibility choices."""
    return render_visibility_options(
        VIDEO_VISIBILITIES,
        VIDEO_VISIBILITY_LABELS,
        normalize_video_visibility(selected_vis)
    )


def _render_feed_settings_card(feed_settings: Dict[str, Any], all_videos: List[Dict[str, Any]]) -> str:
    """Render public feed visibility toggle, Latest/Featured hero selector, and pinned featured video dropdown."""
    feed_public = bool(feed_settings.get("video_feed_public", True))
    hero_mode = normalize_video_hero_mode(feed_settings.get("video_feed_hero_mode", "latest"))
    featured_uuid = str(feed_settings.get("video_feed_featured_uuid") or "")
    hero_opts = "".join(
        f'<option value="{mode_key}"{" selected" if mode_key == hero_mode else ""}>'
        f"{html.escape(VIDEO_HERO_MODE_LABELS[mode_key])}</option>"
        for mode_key in VIDEO_HERO_MODES
    )
    public_videos = [
        vid for vid in all_videos
        if normalize_video_visibility((vid.get("video_meta") or {}).get("visibility")) == "public"
    ]
    featured_opts = _render_select_options(public_videos, "record_uuid", "extmedia_title", featured_uuid)
    return (
        '<section class="card">'
        "<h3>Feed Layout &amp; Public Visibility</h3>"
        '<p class="muted">Top main video (Latest or Featured) with a 2x2 paginated grid below. Uncheck public '
        'feed to hide /videos/ while still sourcing videos on Editorial or other pages.</p>'
        '<form method="post" action="/videos/settings">'
        + csrf_input()
        + '<div class="video-check-grid">'
        + _render_checkbox("video_feed_public", "Publish Public /videos/ Feed", feed_public)
        + "</div>"
        + f'<label>Top Main Video Mode</label><select name="video_feed_hero_mode">{hero_opts}</select>'
        + '<label>Pinned Featured Video (used when Mode = Featured)</label><select name="video_feed_featured_uuid">'
        f'{featured_opts}</select>'
        + '<div class="video-card-actions"><button class="btn btn-red" type="submit">Save Feed Settings</button></div>'
        + "</form></section>"
    )


def _render_video_options_fieldset(meta: Dict[str, Any], is_new: bool) -> str:
    """Render the optional tabs, auto-description, featured, and MediaAsset checkboxes."""
    show_desc = bool(meta.get("show_description", True))
    auto_desc = bool(meta.get("auto_generate_description", True if is_new else False))
    show_transcript = bool(meta.get("show_transcript", False))
    show_details = bool(meta.get("show_details", True))
    return (
        '<fieldset class="video-options-fieldset">'
        "<legend>Video Page Tabs &amp; Optional Features</legend>"
        '<div class="video-check-grid">'
        + _render_checkbox("show_description", "Enable Description Tab", show_desc)
        + _render_checkbox("auto_generate_description", "Auto-Generate Description if Blank", auto_desc)
        + _render_checkbox("show_transcript", "Enable Transcript Tab", show_transcript)
        + _render_checkbox("show_details", "Enable Details & Source Tab", show_details)
        + _render_checkbox("is_featured", "Feature as Top Main Video", bool(meta.get("is_featured", False)))
        + _render_checkbox("register_as_media_asset", "Also Save as Project-Owned MediaAsset", False)
        + "</div></fieldset>"
    )


def _build_video_editor_selects(
    record: Dict[str, Any],
    meta: Dict[str, Any],
    default_source: str,
    categories: List[Dict[str, Any]],
    media_assets: List[Dict[str, Any]],
    projects: Optional[List[Dict[str, Any]]],
) -> Dict[str, str]:
    """Build rendered <option> strings for the Video Hub editor form."""
    active_source = normalize_video_source_type(record.get(FIELDS.EXTMEDIA_TYPE) or default_source)
    source_options = "".join(
        f'<option value="{src_key}"{" selected" if src_key == active_source else ""}>'
        f"{html.escape(VIDEO_SOURCE_LABELS[src_key])}</option>"
        for src_key in VIDEO_SOURCE_TYPES
    )
    return {
        "source": source_options,
        "visibility": _render_video_visibility_options(meta.get("visibility") or "public"),
        "category": _render_select_options(
            categories,
            "record_uuid",
            "cat_name",
            str(record.get(FIELDS.EXTMEDIA_CAT_UUID_FK) or "")
        ),
        "thumb": _render_select_options(
            media_assets,
            "record_uuid",
            "asset_original_name",
            str(record.get(FIELDS.EXTMEDIA_THUMB_ASSET_FK) or "")
        ),
        "local": _render_select_options(
            media_assets,
            "record_uuid",
            "asset_original_name",
            str(meta.get("local_asset_fk") or "")
        ),
        "project": _render_select_options(
            projects or [],
            "record_uuid",
            "project_title",
            str(meta.get(FIELDS.PROJECT_UUID) or "")
        ),
    }


def _render_video_editor_form(
    action_url: str,
    submit_label: str,
    categories: List[Dict[str, Any]],
    media_assets: List[Dict[str, Any]],
    projects: Optional[List[Dict[str, Any]]] = None,
    video_record: Optional[Dict[str, Any]] = None,
    default_source: str = "youtube",
) -> str:
    """Render the full video page composer/editor with optional Description/Transcript/Details checkboxes."""
    record = video_record or {}
    meta = record.get("video_meta") or {}
    select_opts = _build_video_editor_selects(record, meta, default_source, categories, media_assets, projects)

    tags_csv = ", ".join(meta.get("tags") or [])
    display_url = str(meta.get("source_url") or record.get(FIELDS.EXTMEDIA_URL) or "")
    if display_url.startswith("local:"):
        display_url = ""
    checkboxes_html = _render_video_options_fieldset(meta, is_new=not bool(video_record))
    title_val = html.escape(str(record.get(FIELDS.EXTMEDIA_TITLE) or ""), quote=True)
    slug_val = html.escape(str(record.get(FIELDS.EXTMEDIA_SLUG) or ""), quote=True)
    desc_val = html.escape(str(meta.get(FIELDS.DESCRIPTION) or ""))
    transcript_val = html.escape(str(meta.get("transcript") or ""))

    return (
        '<div class="card">'
        f'<form method="post" action="{html.escape(action_url, quote=True)}">'
        + csrf_input()
        + '<input type="hidden" name="video_form_full" value="1">'
        f'<label>Title</label><input type="text" name="extmedia_title" required value="{title_val}">'
        '<label>Slug (optional - embed anywhere with [[video:slug]])</label><input type="text" name="extmedia_slug" '
        f'value="{slug_val}" placeholder="auto-generated-from-title">'
        f'<label>Source Type</label><select name="extmedia_type">{select_opts["source"]}</select>'
        f'<label>Visibility</label><select name="video_visibility">{select_opts["visibility"]}</select>'
        '<label>Video URL (YouTube, Direct HTTPS, or X / Twitter Status)</label><input type="url" '
        f'name="extmedia_url" value="{html.escape(display_url, quote=True)}" '
        'placeholder="https://www.youtube.com/watch?v=...">'
        '<label>Local Direct Video Asset (for Direct Video source)</label><select name="local_asset_fk">'
        f'{select_opts["local"]}</select>'
        '<label>Tags (comma-separated)</label><input type="text" name="video_tags" '
        f'value="{html.escape(tags_csv, quote=True)}" placeholder="python, architecture, walkthrough">'
        '<label>Duration (seconds)</label><input type="number" name="extmedia_duration_sec" '
        f'min="0" value="{safe_int(record.get(FIELDS.EXTMEDIA_DURATION_SEC), 0)}">'
        f'<label>Category</label><select name="extmedia_cat_uuid_fk">{select_opts["category"]}</select>'
        '<label>Linked Project (optional)</label><select name="video_project_uuid_fk">'
        f'{select_opts["project"]}</select>'
        f'<label>Poster / Thumbnail Asset</label><select name="extmedia_thumb_asset_fk">{select_opts["thumb"]}</select>'
        + checkboxes_html
        + '<label>Description (leave blank with Auto-Generate checked to generate automatically)</label>'
        f'<textarea name="video_description" rows="5">{desc_val}</textarea>'
        + '<label>Transcript (displayed in Transcript tab when enabled)</label><textarea name="video_transcript" '
        f'rows="7">{transcript_val}</textarea>'
        + '<div class="video-card-actions">'
        f'<button class="btn btn-red" type="submit">{html.escape(submit_label)}</button> '
        '<a class="btn" href="/videos">Back to Video Hub</a>'
        "</div></form></div>"
    )


def _render_video_filter_bar() -> str:
    """Render the Video Hub source filter toolbar."""
    return (
        '<div class="card">'
        '<a class="btn" href="/videos">All Sources</a> '
        '<a class="btn" href="/videos?source=youtube">YouTube</a> '
        '<a class="btn" href="/videos?source=direct">Direct Video</a> '
        '<a class="btn" href="/videos?source=twitter">X / Twitter</a> '
        '<a class="btn btn-red" href="/videos/new">New Video Page</a> '
        '<a class="btn" href="/videos/playlists">Manage Playlists</a>'
        "</div>"
    )


def _render_video_table_rows(page_videos: List[Dict[str, Any]]) -> str:
    """Render HTML table rows for the paginated Video Hub entries."""
    rows_html = ""
    for video_record in page_videos:
        rec_uuid = str(video_record[FIELDS.RECORD_UUID])
        meta = video_record.get("video_meta") or {}
        src_key = normalize_video_source_type(video_record.get(FIELDS.EXTMEDIA_TYPE))
        src_label = VIDEO_SOURCE_LABELS.get(src_key, src_key)
        tags_str = ", ".join(meta.get("tags") or []) or "-"
        enabled_tabs = [
            lbl
            for flag, lbl in (
                (meta.get("show_description", True), "Desc"),
                (meta.get("show_transcript", False), "Transcript"),
                (meta.get("show_details", True), "Details"),
            )
            if flag
        ]
        tabs_str = ", ".join(enabled_tabs) or "None"
        rows_html += (
            f'<tr><td><a class="btn" href="/videos/edit/{html.escape(rec_uuid, quote=True)}">Edit</a> '
            f'<form method="post" action="/videos/delete/{html.escape(rec_uuid, quote=True)}" class="inline-form">'
            + csrf_input()
            + '<button class="btn" type="submit">Delete</button></form></td>'
            f"<td>{html.escape(str(video_record.get(FIELDS.EXTMEDIA_TITLE) or ''))}</td>"
            f"<td>{html.escape(src_label)}</td>"
            + "<td>"
            + html.escape(
                normalize_video_visibility(meta.get("visibility")).title()
                + (" (Featured)" if meta.get("is_featured") else "")
            )
            + "</td>"
            +
            f"<td>{html.escape(tags_str)}</td>"
            f"<td>{html.escape(tabs_str)}</td>"
            f"<td>{html.escape(str(video_record.get(FIELDS.EXTMEDIA_DURATION_FORMATTED) or '00:00'))}</td></tr>"
        )

    return rows_html


@bp_video_hub.route("/videos", methods=["GET", "POST"])
def videos_index() -> Any:
    """Handle GET/POST /videos (videos index)."""
    paths = current_app.config["CMS_PATHS"]
    video_svc = VideoHubService(paths)
    crud = EntityCRUDService(paths)

    if request.method == "POST":
        saved = video_svc.create_video(dict(request.form))
        if saved.get("media_asset_warning"):
            return redirect_with_flash("/videos", saved["media_asset_warning"], level="error")
        return redirect_with_flash("/videos", "Saved video entry.")

    source_filter = (request.args.get("source") or "").strip().lower() or None
    tag_filter = (request.args.get("tag") or "").strip() or None
    all_videos = video_svc.list_videos()
    videos = video_svc.list_videos(source_filter=source_filter, tag_filter=tag_filter)
    feed_settings = video_svc.get_feed_settings()
    media_assets = crud.list_records("MediaAsset")

    page_videos, page_num, total_pages, total_items = paginate_items(
        videos,
        page=safe_int(request.args.get("page"), 1),
        per_page=safe_int(request.args.get("per_page"), 50),
    )

    rows_html = _render_video_table_rows(page_videos)
    filter_bar = (
        '<div class="card video-filter-bar">'
        '<a class="btn" href="/videos">All Sources</a> '
        '<a class="btn" href="/videos?source=youtube">YouTube</a> '
        '<a class="btn" href="/videos?source=direct">Direct Video</a> '
        '<a class="btn" href="/videos?source=twitter">X / Twitter</a> '
        '<a class="btn btn-red" href="/videos/new">New Video Page</a> '
        '<a class="btn" href="/videos/playlists">Manage Playlists</a>'
        "</div>"
    )

    body = (
        filter_bar
        + _render_feed_settings_card(feed_settings, all_videos)
        + _render_source_import_cards(media_assets)
        + '<div class="card">'
        + render_scroll_table(
            ["Actions", "Title", "Source", "Visibility", "Tags", "Tabs", "Duration"],
            rows_html,
            empty_message="No videos yet.",
        )
        + f'{render_pagination_bar("/videos", page_num, total_pages, total_items)}</div>'
    )
    return render_admin_shell(
        "Video Hub", body, get_dashboard_summary(paths), breadcrumb="Dashboard / Video Hub",
        flash_msg=request.args.get("msg", ""), flash_level=request.args.get("level", "info"),
    )


@bp_video_hub.route("/videos/new", methods=["GET", "POST"])
def videos_new() -> Any:
    """Handle GET/POST /videos/new (videos new)."""
    paths = current_app.config["CMS_PATHS"]
    video_svc = VideoHubService(paths)
    crud = EntityCRUDService(paths)

    if request.method == "POST":
        saved = video_svc.create_video(dict(request.form))
        if saved.get("media_asset_warning"):
            return redirect_with_flash("/videos", saved["media_asset_warning"], level="error")
        return redirect_with_flash("/videos", "Created video page.")

    default_source = normalize_video_source_type(request.args.get("source") or "youtube")
    body = _render_video_editor_form(
        action_url="/videos/new",
        submit_label="Create Video Page",
        categories=crud.list_records("Category"),
        media_assets=crud.list_records("MediaAsset"),
        projects=crud.list_records("ProjectShowcase"),
        default_source=default_source,
    )
    return render_admin_shell(
        "New Video Page",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Video Hub / New",
    )


@bp_video_hub.route("/videos/edit/<record_uuid>", methods=["GET", "POST"])
def videos_edit(record_uuid: str) -> Any:
    """Handle GET/POST /videos/edit/<record_uuid> (videos edit)."""
    paths = current_app.config["CMS_PATHS"]
    video_svc = VideoHubService(paths)
    crud = EntityCRUDService(paths)

    if request.method == "POST":
        saved = video_svc.update_video(record_uuid, dict(request.form))
        if saved.get("media_asset_warning"):
            return redirect_with_flash("/videos", saved["media_asset_warning"], level="error")
        return redirect_with_flash("/videos", "Updated video page.")

    video_record = video_svc.get_video(record_uuid)
    if not video_record:
        return redirect_with_flash("/videos", "Video record not found.", level="error")

    body = _render_video_editor_form(
        action_url=f"/videos/edit/{record_uuid}",
        submit_label="Save Video Changes",
        categories=crud.list_records("Category"),
        media_assets=crud.list_records("MediaAsset"),
        projects=crud.list_records("ProjectShowcase"),
        video_record=video_record,
    )
    return render_admin_shell(
        "Edit Video Page",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Video Hub / Edit",
    )


@bp_video_hub.route("/videos/delete/<record_uuid>", methods=["POST"])
def videos_delete(record_uuid: str) -> Any:
    """Handle POST /videos/delete/<record_uuid> (videos delete)."""
    paths = current_app.config["CMS_PATHS"]
    VideoHubService(paths).delete_video(record_uuid)
    return redirect_with_flash("/videos", "Deleted video entry.")


@bp_video_hub.route("/videos/playlists", methods=["GET", "POST"])
def videos_playlists() -> Any:
    """Handle GET/POST /videos/playlists (videos playlists)."""
    paths = current_app.config["CMS_PATHS"]
    video_svc = VideoHubService(paths)
    if request.method == "POST":
        video_svc.create_playlist(dict(request.form))
        return redirect_with_flash("/videos/playlists", "Saved video playlist.")

    playlists = video_svc.list_playlists()
    rows_html = "".join(
        '<tr><td><form method="post" '
        f'action="/videos/playlists/delete/{html.escape(str(playlist_record[FIELDS.RECORD_UUID]), quote=True)}" '
        'class="inline-form">'
        + csrf_input()
        + '<button class="btn" type="submit">Delete</button></form></td>'
        f"<td>{html.escape(str(playlist_record.get(FIELDS.PLAYLIST_TITLE) or ''))}</td>"
        f"<td>{html.escape(str(playlist_record.get(FIELDS.PLAYLIST_DESC) or ''))}</td></tr>"
        for playlist_record in playlists
    )
    body = (
        '<div class="card"><h2>Playlists</h2><form method="post">'
        + csrf_input()
        + '<label>Title</label><input type="text" name="playlist_title" required>'
        '<label>Description</label><input type="text" name="playlist_desc">'
        '<label>Video UUIDs (CSV)</label><input type="text" name="playlist_extmedia_uuids">'
        '<button class="btn btn-red" type="submit">Create Playlist</button> '
        '<a class="btn" href="/videos">Back to Video Hub</a></form></div>'
        + '<div class="card">'
        + render_scroll_table(
            ["Actions", "Playlist", "Description"], rows_html, empty_message="No playlists yet."
        )
        + "</div>"
    )
    return render_admin_shell(
        "Video Playlists",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Video Hub / Playlists",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_video_hub.route("/videos/playlists/delete/<record_uuid>", methods=["POST"])
def videos_playlists_delete(record_uuid: str) -> Any:
    """Handle POST /videos/playlists/delete/<record_uuid> (videos playlists delete)."""
    paths = current_app.config["CMS_PATHS"]
    VideoHubService(paths).delete_playlist(record_uuid)
    return redirect_with_flash("/videos/playlists", "Deleted video playlist.")


@bp_video_hub.route("/videos/settings", methods=["POST"])
def videos_settings() -> Any:
    """Handle POST /videos/settings (videos settings)."""
    paths = current_app.config["CMS_PATHS"]
    VideoHubService(paths).save_feed_settings(dict(request.form))
    return redirect_with_flash("/videos", "Saved Video Hub feed settings.")

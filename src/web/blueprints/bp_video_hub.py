# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Blueprint: Video Hub (/videos, /videos/playlists).
"""

from __future__ import annotations

from typing import Any

import html
import json
from flask import Blueprint, current_app, request

from src.domain.dom_security import safe_int
from src.infra.inf_web_shell import csrf_input, render_admin_shell, render_scroll_table
from src.domain.dom_security import sanitize_slug
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import get_dashboard_summary
from src.web.ui_components import paginate_items, redirect_with_flash, render_pagination_bar

bp_video_hub = Blueprint("bp_video_hub", __name__)


@bp_video_hub.route("/videos", methods=["GET", "POST"])
def videos_index() -> Any:
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    if request.method == "POST":
        title = request.form.get("extmedia_title", "").strip()
        dur_sec = safe_int(request.form.get("extmedia_duration_sec"), 0)
        mins, secs = divmod(dur_sec, 60)
        crud.create_record(
            "ExternalMedia",
            {
                "extmedia_slug": request.form.get("extmedia_slug", "").strip() or sanitize_slug(title),
                "extmedia_title": title,
                "extmedia_type": request.form.get("extmedia_type", "youtube"),
                "extmedia_url": request.form.get("extmedia_url", "").strip(),
                "extmedia_duration_sec": dur_sec,
                "extmedia_duration_formatted": f"{mins:02d}:{secs:02d}",
                "extmedia_cat_uuid_fk": request.form.get("extmedia_cat_uuid_fk") or None,
                "extmedia_thumb_asset_fk": request.form.get("extmedia_thumb_asset_fk") or None,
            },
        )
        return redirect_with_flash("/videos", "Saved video entry.")

    videos = crud.list_records("ExternalMedia")
    page_videos, page_num, total_pages, total_items = paginate_items(
        videos,
        page=safe_int(request.args.get("page"), 1),
        per_page=safe_int(request.args.get("per_page"), 50),
    )
    rows_html = "".join(
        f"<tr><td>{html.escape(video_record.get('extmedia_title') or '')}</td>"
        f"<td>{html.escape(video_record.get('extmedia_type') or '')}</td>"
        f"<td>{html.escape(video_record.get('extmedia_duration_formatted') or '')}</td></tr>"
        for video_record in page_videos
    )
    body = (
        '<div class="card"><h2>Add Video</h2><form method="post">' + csrf_input() + ''
        '<label>Title</label><input type="text" name="extmedia_title" required>'
        '<label>Embed URL</label><input type="url" name="extmedia_url" required>'
        '<label>Duration (seconds)</label><input type="number" name="extmedia_duration_sec" value="0">'
        '<button class="btn btn-red" type="submit">Add Video</button> '
        '<a class="btn" href="/videos/playlists">Manage Playlists</a></form></div>'
        f'<div class="card">{render_scroll_table(["Title", "Type", "Duration"], rows_html, empty_message="No videos yet.")}{render_pagination_bar("/videos", page_num, total_pages, total_items)}</div>'
    )
    return render_admin_shell("Video Hub", body, get_dashboard_summary(paths), breadcrumb="Dashboard / Video Hub", flash_msg=request.args.get("msg", ""), flash_level=request.args.get("level", "info"))


@bp_video_hub.route("/videos/playlists", methods=["GET", "POST"])
def videos_playlists() -> Any:
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    if request.method == "POST":
        title = request.form.get("playlist_title", "").strip()
        uuids_raw = request.form.get("playlist_extmedia_uuids", "")
        uuids = [raw_uuid.strip() for raw_uuid in uuids_raw.split(",") if raw_uuid.strip()]
        crud.create_record(
            "MediaPlaylist",
            {
                "playlist_slug": sanitize_slug(title),
                "playlist_title": title,
                "playlist_desc": request.form.get("playlist_desc", ""),
                "playlist_extmedia_uuids_json": json.dumps(uuids),
            },
        )
        return redirect_with_flash("/videos/playlists", "Saved video playlist.")

    playlists = crud.list_records("MediaPlaylist")
    rows_html = "".join(
        f"<tr><td>{html.escape(playlist_record.get('playlist_title') or '')}</td>"
        f"<td>{html.escape(playlist_record.get('playlist_desc') or '')}</td></tr>"
        for playlist_record in playlists
    )
    body = (
        '<div class="card"><h2>Playlists</h2><form method="post">' + csrf_input() + ''
        '<label>Title</label><input type="text" name="playlist_title" required>'
        '<label>Description</label><input type="text" name="playlist_desc">'
        '<label>Video UUIDs (CSV)</label><input type="text" name="playlist_extmedia_uuids">'
        '<button class="btn btn-red" type="submit">Create Playlist</button></form></div>'
        f'<div class="card">{render_scroll_table(["Playlist", "Description"], rows_html, empty_message="No playlists yet.")}</div>'
    )
    return render_admin_shell("Video Playlists", body, get_dashboard_summary(paths), breadcrumb="Dashboard / Video Hub / Playlists", flash_msg=request.args.get("msg", ""), flash_level=request.args.get("level", "info"))

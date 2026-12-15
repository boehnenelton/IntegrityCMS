"""
Tier 5 Blueprint: Dashboard, Navigation, Social Links & Ad Units (/, /nav, /social, /ads).
"""

from __future__ import annotations

import html
from flask import Blueprint, current_app, redirect, request

from src.domain.dom_security import safe_int
from src.infra.inf_web_shell import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import get_dashboard_summary

bp_dashboard = Blueprint("bp_dashboard", __name__)

_ENTITY_META = {
    "PageRecord": ("Pages & Posts", "/editorial"),
    "DocumentRecord": ("Documentation", "/docs-admin"),
    "ProjectShowcase": ("Projects", "/projects"),
    "ExternalMedia": ("External Media", "/videos"),
    "MediaPlaylist": ("Playlists", "/videos/playlists"),
    "StandaloneApp": ("Web Apps", "/apps-admin"),
    "MediaAsset": ("Media Assets", "/media"),
    "Category": ("Categories", "/editorial/categories"),
    "AuthorProfile": ("Authors", "/editorial/authors"),
}


@bp_dashboard.route("/")
def dashboard_index():
    paths = current_app.config["CMS_PATHS"]
    summary = get_dashboard_summary(paths)
    counts = summary["counts"]
    site_title = html.escape(str(summary.get("site_title", "IntegrityCMS")))
    theme_label = html.escape(str(summary.get("active_theme", "dark")).title())
    integrity_ok = bool(summary.get("integrity_ok", True))
    integrity_label = "105 INTEGRITY: OK" if integrity_ok else f"105 INTEGRITY: {summary.get('integrity_error_count', 1)} ERR"

    tiles = []
    for entity_key, count_val in counts.items():
        display_label, target_href = _ENTITY_META.get(entity_key, (entity_key, "/"))
        tiles.append(
            f'<a class="kpi-tile" href="{target_href}">'
            f'<div class="kpi-top">'
            f'<span class="kpi-label">{html.escape(display_label)}</span>'
            f'<span class="kpi-entity">{html.escape(entity_key)}</span>'
            f"</div>"
            f'<div class="kpi-value">{count_val}</div>'
            f"</a>"
        )

    body = (
        '<section class="icms-hero">'
        "<div>"
        f'<h2 class="icms-hero-title">{site_title}</h2>'
        f'<p class="icms-hero-sub">{integrity_label} &middot; THEME: {theme_label.upper()}</p>'
        "</div>"
        '<div class="icms-quick-actions">'
        '<a class="btn btn-red" href="/editorial/new">New Post</a>'
        '<a class="btn" href="/media">Media</a>'
        '<a class="btn" href="/system">Settings</a>'
        "</div>"
        "</section>"
        f'<section class="kpi-grid" aria-label="Content metrics">{"".join(tiles)}</section>'
    )
    return render_admin_shell("Dashboard", body, summary, breadcrumb="IntegrityCMS / Dashboard")


def _handle_delete_post(crud: EntityCRUDService, entity_name: str) -> bool:
    if request.form.get("action") != "delete":
        return False
    rec_id = request.form.get("record_uuid", "").strip()
    if rec_id:
        crud.delete_record(entity_name, rec_id)
    return True


def _render_delete_action_cell(record_uuid: str) -> str:
    return (
        f"<td><div class='row-actions'><form method='post' class='icms-inline-form'>{csrf_input()}"
        f"<input type='hidden' name='action' value='delete'>"
        f"<input type='hidden' name='record_uuid' value='{html.escape(record_uuid)}'>"
        "<button class='btn' type='submit'>Delete</button></form></div></td>"
    )


@bp_dashboard.route("/nav", methods=["GET", "POST"])
def nav_manager():
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    if request.method == "POST":
        if not _handle_delete_post(crud, "NavLink"):
            crud.create_record(
                "NavLink",
                {
                    "nav_display_label": request.form.get("nav_display_label", ""),
                    "nav_target_url": request.form.get("nav_target_url", "#"),
                    "nav_order": safe_int(request.form.get("nav_order"), 0),
                    "nav_zone": request.form.get("nav_zone", "header"),
                },
            )
        return redirect("/nav")

    rows = crud.list_records("NavLink")
    rows_html = "".join(
        f"<tr>{_render_delete_action_cell(nav_row['record_uuid'])}"
        f"<td>{html.escape(nav_row.get('nav_display_label') or '')}</td>"
        f"<td>{html.escape(nav_row.get('nav_target_url') or '')}</td>"
        f"<td>{nav_row.get('nav_order', 0)}</td>"
        f"<td>{html.escape(nav_row.get('nav_zone') or 'header')}</td></tr>"
        for nav_row in rows
    )
    body = (
        '<div class="card"><h2>Add Navigation Link</h2>'
        '<form method="post">' + csrf_input() + ""
        '<label>Label</label><input type="text" name="nav_display_label" required>'
        '<label>Target URL</label><input type="text" name="nav_target_url" required>'
        '<label>Order</label><input type="number" name="nav_order" value="0">'
        '<label>Zone</label><select name="nav_zone"><option value="header">header</option><option value="footer">footer</option></select>'
        '<button class="btn btn-red" type="submit">Add Nav Link</button></form></div>'
        f'<div class="card"><h2>Navigation Links</h2>{render_scroll_table(["Actions", "Label", "URL", "Order", "Zone"], rows_html, empty_message="No navigation links.")}</div>'
    )
    return render_admin_shell("Navigation", body, get_dashboard_summary(paths), breadcrumb="Dashboard / Navigation")


@bp_dashboard.route("/social", methods=["GET", "POST"])
def social_manager():
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    if request.method == "POST":
        if not _handle_delete_post(crud, "SocialLink"):
            crud.create_record(
                "SocialLink",
                {
                    "social_platform_name": request.form.get("social_platform_name", ""),
                    "social_target_url": request.form.get("social_target_url", "#"),
                    "social_order": safe_int(request.form.get("social_order"), 0),
                },
            )
        return redirect("/social")
    rows = crud.list_records("SocialLink")
    rows_html = "".join(
        f"<tr>{_render_delete_action_cell(social_row['record_uuid'])}"
        f"<td>{html.escape(social_row.get('social_platform_name') or '')}</td>"
        f"<td>{html.escape(social_row.get('social_target_url') or '')}</td></tr>"
        for social_row in rows
    )
    body = (
        '<div class="card"><h2>Social Links</h2><form method="post">' + csrf_input() + ""
        '<label>Platform</label><input type="text" name="social_platform_name" required>'
        '<label>URL</label><input type="url" name="social_target_url" required>'
        '<label>Order</label><input type="number" name="social_order" value="0">'
        '<button class="btn btn-red" type="submit">Add Social Link</button></form></div>'
        f'<div class="card">{render_scroll_table(["Actions", "Platform", "URL"], rows_html, empty_message="No social links yet.")}</div>'
    )
    return render_admin_shell("Social Links", body, get_dashboard_summary(paths), breadcrumb="Dashboard / Social")


@bp_dashboard.route("/ads", methods=["GET", "POST"])
def ads_manager():
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    if request.method == "POST":
        if not _handle_delete_post(crud, "AdUnit"):
            crud.create_record(
                "AdUnit",
                {
                    "ad_name": request.form.get("ad_name", ""),
                    "ad_banner_asset_fk": request.form.get("ad_banner_asset_fk") or None,
                    "ad_target_url": request.form.get("ad_target_url", "#"),
                    "ad_zone": request.form.get("ad_zone", "header"),
                    "ad_active": request.form.get("ad_active", "true") == "true",
                },
            )
        return redirect("/ads")
    rows = crud.list_records("AdUnit")
    rows_html = "".join(
        f"<tr>{_render_delete_action_cell(ad_row['record_uuid'])}"
        f"<td>{html.escape(ad_row.get('ad_name') or '')}</td>"
        f"<td>{html.escape(ad_row.get('ad_zone') or '')}</td>"
        f"<td>{'ACTIVE' if ad_row.get('ad_active', True) else 'INACTIVE'}</td></tr>"
        for ad_row in rows
    )
    body = (
        '<div class="card"><h2>Ad Units</h2><form method="post">' + csrf_input() + ""
        '<label>Name</label><input type="text" name="ad_name" required>'
        '<label>Target URL</label><input type="url" name="ad_target_url" required>'
        '<label>Zone</label><select name="ad_zone"><option value="header">header</option><option value="sidebar">sidebar</option><option value="footer">footer</option></select>'
        '<button class="btn btn-red" type="submit">Add Ad Unit</button></form></div>'
        f'<div class="card">{render_scroll_table(["Actions", "Name", "Zone", "Status"], rows_html, empty_message="No ad units yet.")}</div>'
    )
    return render_admin_shell("Ad Units", body, get_dashboard_summary(paths), breadcrumb="Dashboard / Ads")

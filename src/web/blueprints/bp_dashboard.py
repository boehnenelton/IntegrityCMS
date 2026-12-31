# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Blueprint: Dashboard, Navigation, Social Links & Ad Units (/, /nav, /social, /ads).
"""

from __future__ import annotations

from typing import Any

import html
from flask import Blueprint, current_app, redirect, request

from src.domain.dom_security import safe_int, sanitize_url
from src.web.ui_components import redirect_with_flash
from src.web.web_admin_shell_renderer import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import get_dashboard_summary
from src.infra.inf_schema_fields import FIELDS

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
def dashboard_index() -> Any:
    """Handle GET / (dashboard index)."""
    paths = current_app.config["CMS_PATHS"]
    summary = get_dashboard_summary(paths)
    counts = summary["counts"]
    site_title = html.escape(str(summary.get("site_title", "IntegrityCMS")))
    theme_label = html.escape(str(summary.get("active_theme", "dark")).title())
    integrity_ok = bool(summary.get("integrity_ok", True))
    integrity_label = (
        "105 INTEGRITY: OK"
        if integrity_ok else f"105 INTEGRITY: {summary.get('integrity_error_count', 1)} ERR"
    )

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
    """Handle delete post."""
    if request.form.get("action") != "delete":
        return False
    rec_id = request.form.get(FIELDS.RECORD_UUID, "").strip()
    if rec_id:
        crud.delete_record(entity_name, rec_id)
    return True


def _render_delete_action_cell(record_uuid: str) -> str:
    """Render delete action cell."""
    return (
        f"<td><div class='row-actions'><form method='post' class='icms-inline-form'>{csrf_input()}"
        f"<input type='hidden' name='action' value='delete'>"
        f"<input type='hidden' name='record_uuid' value='{html.escape(record_uuid)}'>"
        "<button class='btn btn-danger' type='submit'>Delete</button></form></div></td>"
    )

def _render_chrome_subnav(active_path: str) -> str:
    """Render chrome subnav."""
    tabs = (
        ("/nav", "Navigation Links"),
        ("/social", "Social Links"),
        ("/ads", "Ad Units"),
    )
    items = []
    for href, label in tabs:
        cls = "icms-subnav__tab is-active" if active_path == href else "icms-subnav__tab"
        aria = ' aria-current="page"' if active_path == href else ""
        items.append(f'<a class="{cls}" href="{href}"{aria}>{html.escape(label)}</a>')
    return f'<nav class="icms-subnav" aria-label="Site Chrome Sections">{"".join(items)}</nav>'



@bp_dashboard.route("/nav", methods=["GET", "POST"])
def nav_manager() -> Any:
    """Handle GET/POST /nav (nav manager)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    if request.method == "POST":
        if not _handle_delete_post(crud, "NavLink"):
            clean_url = sanitize_url(request.form.get(FIELDS.NAV_TARGET_URL, ""), allow_relative=True, default="")
            if not clean_url:
                return redirect_with_flash("/nav", "Navigation URL must be http(s):// or a safe relative path.", "err")
            clean_zone = request.form.get(FIELDS.NAV_ZONE, "header").strip().lower()
            if clean_zone not in ("header", "footer"):
                clean_zone = "header"
            crud.create_record(
                "NavLink",
                {
                    "nav_display_label": request.form.get(FIELDS.NAV_DISPLAY_LABEL, "").strip(),
                    "nav_target_url": clean_url,
                    "nav_order": safe_int(request.form.get(FIELDS.NAV_ORDER), 0),
                    "nav_zone": clean_zone,
                },
            )
        return redirect("/nav")

    rows = crud.list_records("NavLink")
    rows_html = "".join(
        f"<tr>{_render_delete_action_cell(nav_row[FIELDS.RECORD_UUID])}"
        f"<td>{html.escape(nav_row.get(FIELDS.NAV_DISPLAY_LABEL) or '')}</td>"
        f"<td>{html.escape(nav_row.get(FIELDS.NAV_TARGET_URL) or '')}</td>"
        f"<td>{nav_row.get(FIELDS.NAV_ORDER, 0)}</td>"
        f"<td>{html.escape(nav_row.get(FIELDS.NAV_ZONE) or 'header')}</td></tr>"
        for nav_row in rows
    )
    body = (
        _render_chrome_subnav("/nav")
        + '<div class="card"><h2>Add Navigation Link</h2>'
        '<form method="post">' + csrf_input() + ""
        '<label>Label</label><input type="text" name="nav_display_label" required>'
        '<label>Target URL</label><input type="text" name="nav_target_url" required>'
        '<label>Order</label><input type="number" name="nav_order" value="0">'
        '<label>Zone</label><select name="nav_zone"><option value="header">header</option><option value="footer">'
        'footer</option></select>'
        '<button class="btn btn-red" type="submit">Add Nav Link</button></form></div>'
        + '<div class="card"><h2>Navigation Links</h2>'
        + render_scroll_table(
            ["Actions", "Label", "URL", "Order", "Zone"], rows_html, empty_message="No navigation links."
        )
        + "</div>"
    )
    return render_admin_shell(
        "Navigation",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Navigation",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info")
    )


@bp_dashboard.route("/social", methods=["GET", "POST"])
def social_manager() -> Any:
    """Handle GET/POST /social (social manager)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    if request.method == "POST":
        if not _handle_delete_post(crud, "SocialLink"):
            clean_url = sanitize_url(request.form.get(FIELDS.SOCIAL_TARGET_URL, ""), allow_relative=False, default="")
            if not clean_url:
                return redirect_with_flash("/social", "Social link URL must be a valid http:// or https:// URL.", "err")
            crud.create_record(
                "SocialLink",
                {
                    "social_platform_name": request.form.get(FIELDS.SOCIAL_PLATFORM_NAME, "").strip(),
                    "social_target_url": clean_url,
                    "social_order": safe_int(request.form.get(FIELDS.SOCIAL_ORDER), 0),
                },
            )
        return redirect("/social")
    rows = crud.list_records("SocialLink")
    rows_html = "".join(
        f"<tr>{_render_delete_action_cell(social_row[FIELDS.RECORD_UUID])}"
        f"<td>{html.escape(social_row.get(FIELDS.SOCIAL_PLATFORM_NAME) or '')}</td>"
        f"<td>{html.escape(social_row.get(FIELDS.SOCIAL_TARGET_URL) or '')}</td></tr>"
        for social_row in rows
    )
    body = (
        _render_chrome_subnav("/social")
        + '<div class="card"><h2>Social Links</h2><form method="post">' + csrf_input() + ""
        '<label>Platform</label><input type="text" name="social_platform_name" required>'
        '<label>URL</label><input type="url" name="social_target_url" required>'
        '<label>Order</label><input type="number" name="social_order" value="0">'
        '<button class="btn btn-red" type="submit">Add Social Link</button></form></div>'
        + '<div class="card">'
        + render_scroll_table(
            ["Actions", "Platform", "URL"], rows_html, empty_message="No social links yet."
        )
        + "</div>"
    )
    return render_admin_shell(
        "Social Links",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Social",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info")
    )


@bp_dashboard.route("/ads", methods=["GET", "POST"])
def ads_manager() -> Any:
    """Handle GET/POST /ads (ads manager)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    if request.method == "POST":
        if not _handle_delete_post(crud, "AdUnit"):
            clean_url = sanitize_url(request.form.get(FIELDS.AD_TARGET_URL, ""), allow_relative=False, default="")
            if not clean_url:
                return redirect_with_flash("/ads", "Ad target URL must be a valid http:// or https:// URL.", "err")
            banner_fk = (request.form.get(FIELDS.AD_BANNER_ASSET_FK) or "").strip() or None
            if banner_fk and not crud.get_record("MediaAsset", banner_fk):
                return redirect_with_flash("/ads", "Selected ad banner asset does not exist.", "err")
            clean_zone = request.form.get(FIELDS.AD_ZONE, "header").strip().lower()
            if clean_zone not in ("header", "sidebar", "footer"):
                clean_zone = "header"
            crud.create_record(
                "AdUnit",
                {
                    "ad_name": request.form.get(FIELDS.AD_NAME, "").strip(),
                    "ad_banner_asset_fk": banner_fk,
                    "ad_target_url": clean_url,
                    "ad_zone": clean_zone,
                    "ad_active": request.form.get(FIELDS.AD_ACTIVE, "true") == "true",
                },
            )
        return redirect("/ads")
    rows = crud.list_records("AdUnit")
    rows_html = "".join(
        f"<tr>{_render_delete_action_cell(ad_row[FIELDS.RECORD_UUID])}"
        f"<td>{html.escape(ad_row.get(FIELDS.AD_NAME) or '')}</td>"
        f"<td>{html.escape(ad_row.get(FIELDS.AD_ZONE) or '')}</td>"
        f"<td>{'ACTIVE' if ad_row.get(FIELDS.AD_ACTIVE, True) else 'INACTIVE'}</td></tr>"
        for ad_row in rows
    )
    body = (
        _render_chrome_subnav("/ads")
        + '<div class="card"><h2>Ad Units</h2><form method="post">' + csrf_input() + ""
        '<label>Name</label><input type="text" name="ad_name" required>'
        '<label>Target URL</label><input type="url" name="ad_target_url" required>'
        '<label>Zone</label><select name="ad_zone"><option value="header">header</option><option value="sidebar">'
        'sidebar</option><option value="footer">footer</option></select>'
        '<button class="btn btn-red" type="submit">Add Ad Unit</button></form></div>'
        + '<div class="card">'
        + render_scroll_table(
            ["Actions", "Name", "Zone", "Status"], rows_html, empty_message="No ad units yet."
        )
        + "</div>"
    )
    return render_admin_shell(
        "Ad Units",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Ads",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info")
    )

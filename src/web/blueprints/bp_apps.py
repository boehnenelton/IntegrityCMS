# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Blueprint: Standalone HTML5 Applications
(/apps-admin, /apps-admin/upload, /apps-admin/delete/<uuid>).
"""

from __future__ import annotations

from typing import Any

import html
from flask import Blueprint, current_app, request

from src.web.web_admin_shell_renderer import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_apps import StandaloneAppsService
from src.services.svc_lifecycle import get_dashboard_summary
from src.web.ui_components import extract_single_upload, redirect_with_flash, render_server_file_picker
from src.infra.inf_schema_fields import FIELDS

bp_apps = Blueprint("bp_apps", __name__)


@bp_apps.route("/apps-admin")
def apps_index() -> Any:
    """Handle GET /apps-admin (apps index)."""
    paths = current_app.config["CMS_PATHS"]
    apps = StandaloneAppsService(paths).list_apps()
    rows_html = "".join(
        "<tr><td><div class='row-actions'><form method='post' "
        f"action='/apps-admin/delete/{html.escape(app_record[FIELDS.RECORD_UUID])}' class='icms-inline-form'>"
        f"{csrf_input()}"
        f"<button class='btn btn-danger' type='submit'>Delete</button></form></div></td>"
        f"<td>{html.escape(app_record.get(FIELDS.APP_NAME) or '')}</td>"
        f"<td>{html.escape(app_record.get(FIELDS.APP_SLUG) or '')}</td></tr>"
        for app_record in apps
    )
    body = (
        '<div class="card"><h2>Upload Standalone HTML5 App</h2>'
        '<form method="post" action="/apps-admin/upload" enctype="multipart/form-data">' + csrf_input() + ''
        '<label>App Name</label><input type="text" name="app_name" required>'
        '<label>Description</label><input type="text" name="app_description">'
        + render_server_file_picker("file", label="HTML or ZIP Bundle", accept=".html,.htm,.zip", required=True) +
        '<button class="btn btn-red" type="submit">Upload App</button></form></div>'
        + '<div class="card">'
        + render_scroll_table(
            ["Actions", "Name", "Slug"], rows_html, empty_message="No standalone apps uploaded."
        )
        + "</div>"
    )
    return render_admin_shell(
        "Standalone Apps",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Standalone Apps",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info")
    )


@bp_apps.route("/apps-admin/upload", methods=["POST"])
def apps_upload() -> Any:
    """Handle POST /apps-admin/upload (apps upload)."""
    paths = current_app.config["CMS_PATHS"]
    name = request.form.get(FIELDS.APP_NAME, "").strip()
    try:
        picked = extract_single_upload(paths, "file", allowed_exts=[".html", ".htm", ".zip"])
        if picked and name:
            filename, raw_bytes = picked
            StandaloneAppsService(paths).upload_app_bundle(
                app_name=name,
                raw_bytes=raw_bytes,
                filename=filename,
                description=request.form.get(FIELDS.APP_DESCRIPTION, ""),
                entry_file=request.form.get(FIELDS.APP_ENTRY_FILE, "index.html"),
            )
    except ValueError as exc:
        return redirect_with_flash("/apps-admin", str(exc), "err")
    return redirect_with_flash("/apps-admin", "Standalone apps updated.")


@bp_apps.route("/apps-admin/delete/<app_uuid>", methods=["POST"])
def apps_delete(app_uuid: str) -> Any:
    """Handle POST /apps-admin/delete/<app_uuid> (apps delete)."""
    paths = current_app.config["CMS_PATHS"]
    StandaloneAppsService(paths).delete_app(app_uuid)
    return redirect_with_flash("/apps-admin", "Standalone apps updated.")

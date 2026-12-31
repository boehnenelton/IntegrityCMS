# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Blueprint: Simplified Bulletins (News & Updates) Admin Workspace (/bulletins).
Bulletins are tweet-length (<= 280 chars) updates stored in BulletinRecord, completely
separate from Editorial PageRecord posts.
"""

from __future__ import annotations

import html
from typing import Any, Dict, List, Optional

from flask import Blueprint, current_app, request

from src.domain.dom_bulletins import BULLETIN_MAX_LEN, normalize_bulletin_body
from src.domain.dom_card_renderer import format_pacific_date
from src.domain.dom_security import safe_int, sanitize_slug
from src.web.web_admin_shell_renderer import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import get_dashboard_summary
from src.web.ui_components import paginate_items, redirect_with_flash, render_pagination_bar, render_select_options
from src.infra.inf_schema_fields import FIELDS

bp_bulletins = Blueprint("bp_bulletins", __name__)

BULLETIN_STATUS_OPTIONS = ("published", "draft")


def _ensure_unique_bulletin_slug(
    crud_service: EntityCRUDService,
    raw_slug: str,
    exclude_uuid: Optional[str] = None,
) -> str:
    """Ensure unique bulletin slug."""
    base_slug = sanitize_slug(raw_slug, fallback="bulletin")
    taken = {
        (row.get(FIELDS.BULLETIN_SLUG) or "").strip().lower()
        for row in crud_service.list_records("BulletinRecord")
        if row[FIELDS.RECORD_UUID] != exclude_uuid
    }
    if base_slug.lower() not in taken:
        return base_slug
    counter = 2
    while f"{base_slug}-{counter}".lower() in taken:
        counter += 1
    return f"{base_slug}-{counter}"


def _validate_bulletin_project(crud_service: EntityCRUDService, raw_project_uuid: str) -> Optional[str]:
    """Validate bulletin project."""
    cleaned_proj = (raw_project_uuid or "").strip()
    if not cleaned_proj:
        return None
    if crud_service.get_record("ProjectShowcase", cleaned_proj) is None:
        raise ValueError("Selected project does not exist.")
    return cleaned_proj


def _render_bulletin_form(
    action_url: str,
    submit_label: str,
    record: Optional[Dict[str, Any]] = None,
    projects: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Render bulletin form."""
    current = record or {}
    title_val = html.escape(current.get(FIELDS.BULLETIN_TITLE) or "", quote=True)
    slug_val = html.escape(current.get(FIELDS.BULLETIN_SLUG) or "", quote=True)
    body_val = html.escape(current.get(FIELDS.BULLETIN_BODY) or "")
    status_val = (current.get(FIELDS.BULLETIN_STATUS) or "published").strip().lower()
    status_opts = render_select_options(
        [(opt, opt.title()) for opt in BULLETIN_STATUS_OPTIONS],
        status_val,
    )
    sorted_projects = sorted(
        projects or [],
        key=lambda item: (item.get(FIELDS.PROJECT_TITLE) or item.get(FIELDS.PROJECT_SLUG) or "").lower(),
    )
    proj_opts = render_select_options(
        [(
            proj[FIELDS.RECORD_UUID],
            proj.get(FIELDS.PROJECT_TITLE) or proj[FIELDS.RECORD_UUID]
        ) for proj in sorted_projects],
        str(current.get(FIELDS.BULLETIN_PROJECT_UUID_FK) or ""),
    )
    return (
        f'<form method="post" action="{html.escape(action_url, quote=True)}">'
        + csrf_input()
        + '<div class="row">'
        '<div class="icms-col"><label>Bulletin Title</label><input type="text" name="bulletin_title" '
        f'maxlength="120" value="{title_val}" required></div>'
        f'<div class="icms-col--sm"><label>Status</label><select name="bulletin_status">{status_opts}</select></div>'
        '<div class="icms-col--sm"><label>Slug (optional)</label><input type="text" name="bulletin_slug" '
        f'value="{slug_val}" placeholder="auto-from-title"></div>'
        '<div class="icms-col--sm"><label>Linked Project (optional)</label><select name="bulletin_project_uuid_fk">'
        f'<option value="">None</option>{proj_opts}</select></div>'
        "</div>"
        '<div class="icms-mt-12">'
        f'<label>Bulletin Text (max {BULLETIN_MAX_LEN} characters)</label>'
        f'<textarea name="bulletin_body" rows="3" maxlength="{BULLETIN_MAX_LEN}" required>{body_val}</textarea>'
        "</div>"
        '<div class="row-actions icms-mt-12">'
        f'<button class="btn" type="submit">{html.escape(submit_label)}</button>'
        "</div></form>"
    )


@bp_bulletins.route("/bulletins")
def bulletins_index() -> Any:
    """Handle GET /bulletins (bulletins index)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    records = crud.list_records("BulletinRecord")
    records.sort(
        key=lambda item: format_pacific_date(
            item.get(FIELDS.BULLETIN_UPDATED_AT) or item.get(FIELDS.BULLETIN_CREATED_AT)
        )[1],
        reverse=True,
    )
    create_card = (
        '<div class="card"><h2>Post New Bulletin</h2>'
        f'<p class="muted icms-mb-12">Short news updates (up to {BULLETIN_MAX_LEN} characters). '
        "Latest 10 appear in the Main Page collapsible component; all bulletins appear on /bulletins/.</p>"
        + _render_bulletin_form("/bulletins/new", "Publish Bulletin", projects=crud.list_records("ProjectShowcase"))
        + "</div>"
    )
    page_records, page_num, total_pages, total_items = paginate_items(
        records,
        page=safe_int(request.args.get("page"), 1),
        per_page=safe_int(request.args.get("per_page"), 50),
    )
    table_rows: List[str] = []
    for item in page_records:
        rec_uuid = html.escape(item[FIELDS.RECORD_UUID], quote=True)
        title = html.escape(item.get(FIELDS.BULLETIN_TITLE) or "")
        body = html.escape(item.get(FIELDS.BULLETIN_BODY) or "")
        status = html.escape(item.get(FIELDS.BULLETIN_STATUS) or "published")
        date_iso = (
            format_pacific_date(item.get(FIELDS.BULLETIN_UPDATED_AT)
            or item.get(FIELDS.BULLETIN_CREATED_AT) or "")[0]
        )
        table_rows.append(
            "<tr>"
            f"<td><strong>{title}</strong><br><span class=\"muted\">{body}</span></td>"
            f"<td>{status}</td>"
            f"<td>{html.escape(date_iso)}</td>"
            '<td class="row-actions">'
            f'<a class="btn" href="/bulletins/edit/{html.escape(str(rec_uuid), quote=True)}">Edit</a>'
            f'<form method="post" action="/bulletins/delete/{html.escape(str(rec_uuid), quote=True)}" '
            'class="icms-inline">'
            + csrf_input()
            + '<button class="btn btn-danger" type="submit">Delete</button></form>'
            "</td></tr>"
        )
    list_card = (
        '<div class="card"><h2>Published &amp; Draft Bulletins</h2>'
        + render_scroll_table(
            ["Bulletin", "Status", "Date (PT)", "Actions"],
            "".join(table_rows),
            empty_message="No bulletins yet.",
        )
        + render_pagination_bar("/bulletins", page_num, total_pages, total_items)
        + "</div>"
    )
    return render_admin_shell(
        "Bulletins",
        create_card + list_card,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Bulletins",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_bulletins.route("/bulletins/new", methods=["POST"])
def bulletins_new() -> Any:
    """Handle POST /bulletins/new (bulletins new)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    title = (request.form.get(FIELDS.BULLETIN_TITLE) or "").strip()[:120]
    body = normalize_bulletin_body(request.form.get(FIELDS.BULLETIN_BODY) or "")
    status = (request.form.get(FIELDS.BULLETIN_STATUS) or "published").strip().lower()
    if status not in BULLETIN_STATUS_OPTIONS:
        return redirect_with_flash("/bulletins", f"Invalid bulletin status: {status!r}.", level="err")
    if not title or not body:
        return redirect_with_flash("/bulletins", "Bulletin title and text are required.", level="err")
    try:
        proj_uuid = _validate_bulletin_project(crud, request.form.get(FIELDS.BULLETIN_PROJECT_UUID_FK, ""))
    except ValueError as exc:
        return redirect_with_flash("/bulletins", str(exc), level="err")
    slug = _ensure_unique_bulletin_slug(crud, request.form.get(FIELDS.BULLETIN_SLUG) or title)
    crud.create_record(
        "BulletinRecord",
        {
            "bulletin_slug": slug,
            "bulletin_title": title,
            "bulletin_body": body,
            "bulletin_status": status,
            "bulletin_project_uuid_fk": proj_uuid,
        },
    )
    return redirect_with_flash("/bulletins", f"Published bulletin '{title}'.")


@bp_bulletins.route("/bulletins/edit/<record_uuid>", methods=["GET", "POST"])
def bulletins_edit(record_uuid: str) -> Any:
    """Handle GET/POST /bulletins/edit/<record_uuid> (bulletins edit)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    record = crud.get_record("BulletinRecord", record_uuid)
    if not record:
        return redirect_with_flash("/bulletins", "Bulletin not found.", level="err")

    if request.method == "POST":
        title = (request.form.get(FIELDS.BULLETIN_TITLE) or "").strip()[:120]
        body = normalize_bulletin_body(request.form.get(FIELDS.BULLETIN_BODY) or "")
        status = (request.form.get(FIELDS.BULLETIN_STATUS) or "published").strip().lower()
        if status not in BULLETIN_STATUS_OPTIONS:
            return redirect_with_flash(
                f"/bulletins/edit/{record_uuid}",
                f"Invalid bulletin status: {status!r}.",
                level="err"
            )
        if not title or not body:
            return redirect_with_flash(f"/bulletins/edit/{record_uuid}", "Title and text are required.", level="err")
        try:
            proj_uuid = _validate_bulletin_project(crud, request.form.get(FIELDS.BULLETIN_PROJECT_UUID_FK, ""))
        except ValueError as exc:
            return redirect_with_flash(f"/bulletins/edit/{record_uuid}", str(exc), level="err")
        slug = _ensure_unique_bulletin_slug(
            crud,
            request.form.get(FIELDS.BULLETIN_SLUG) or title,
            exclude_uuid=record_uuid
        )
        crud.update_record(
            "BulletinRecord",
            record_uuid,
            {
                "bulletin_slug": slug,
                "bulletin_title": title,
                "bulletin_body": body,
                "bulletin_status": status,
                "bulletin_project_uuid_fk": proj_uuid,
            },
        )
        return redirect_with_flash("/bulletins", f"Updated bulletin '{title}'.")

    body_html = (
        '<div class="card"><h2>Edit Bulletin</h2>'
        + _render_bulletin_form(
            f"/bulletins/edit/{record_uuid}",
            "Save Bulletin",
            record=record,
            projects=crud.list_records("ProjectShowcase")
        )
        + '<p class="icms-mt-12"><a class="btn" href="/bulletins">&larr; Back to Bulletins</a></p>'
        + "</div>"
    )
    return render_admin_shell(
        "Edit Bulletin",
        body_html,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Bulletins / Edit",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_bulletins.route("/bulletins/delete/<record_uuid>", methods=["POST"])
def bulletins_delete(record_uuid: str) -> Any:
    """Handle POST /bulletins/delete/<record_uuid> (bulletins delete)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    crud.delete_record("BulletinRecord", record_uuid)
    return redirect_with_flash("/bulletins", "Deleted bulletin.")

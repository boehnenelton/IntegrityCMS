"""
Tier 5 Blueprint: Projects Taxonomy Hub, Sub-Pages, Labeled External Links & GitHub Sync
(/projects, /projects/new, /projects/edit/<uuid>, /projects/delete/<uuid>,
 /projects/<uuid>/pages/new, /projects/<uuid>/pages/<sub_slug>/edit,
 /projects/<uuid>/pages/<sub_slug>/delete, /projects/github/sync, /projects/github/import).
"""

from __future__ import annotations

import html
from typing import Any, Dict, List
from flask import Blueprint, current_app, jsonify, request

from src.domain.dom_projects import (
    format_external_links_text,
    parse_external_links_text,
    parse_project_meta,
)
from src.infra.inf_web_shell import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_github import GitHubPortfolioService
from src.services.svc_lifecycle import get_dashboard_summary
from src.services.svc_projects import ProjectService
from src.web.ui_components import redirect_with_flash, wants_html_response

bp_portfolio = Blueprint("bp_portfolio", __name__)


def _select_options(items: List[Dict[str, Any]], label_key: str, selected_uuid: str, empty_label: str) -> str:
    opts = [f'<option value="">{html.escape(empty_label)}</option>']
    for item in items:
        rec_uuid = item["record_uuid"]
        sel = " selected" if rec_uuid == selected_uuid else ""
        opts.append(f'<option value="{html.escape(rec_uuid)}"{sel}>{html.escape(str(item.get(label_key) or rec_uuid))}</option>')
    return "".join(opts)


def _render_project_form(
    rec: Dict[str, Any],
    categories: List[Dict[str, Any]],
    assets: List[Dict[str, Any]],
    submit_label: str,
) -> str:
    meta = parse_project_meta(rec.get("project_spec_meta_json") or "")
    cat_opts = _select_options(categories, "cat_name", rec.get("project_cat_uuid_fk") or "", "-- None --")
    image_assets = [asset for asset in assets if str(asset.get("asset_media_type") or "").lower() in {"", "image", "gif"}]
    asset_opts = _select_options(image_assets, "asset_filename", rec.get("project_featured_asset_fk") or "", "-- None --")
    links_text = format_external_links_text(meta["external_links"])
    return (
        '<form method="post">' + csrf_input()
        + f'<label>Title</label><input type="text" name="project_title" value="{html.escape(rec.get("project_title") or "")}" required>'
        + f'<label>Slug</label><input type="text" name="project_slug" value="{html.escape(rec.get("project_slug") or "")}">'
        + f'<label>Subtitle / Summary</label><input type="text" name="project_sub" value="{html.escape(rec.get("project_sub") or "")}">'
        + f'<label>Era</label><input type="text" name="project_era" value="{html.escape(rec.get("project_era") or "105")}">'
        + f'<label>Tech Stack (CSV)</label><input type="text" name="project_tech_stack" value="{html.escape(rec.get("project_tech_stack") or "")}">'
        + f'<label>Category</label><select name="project_cat_uuid_fk">{cat_opts}</select>'
        + f'<label>Featured Image</label><select name="project_featured_asset_fk">{asset_opts}</select>'
        + f'<label>GitHub URL</label><input type="url" name="project_github_url" value="{html.escape(rec.get("project_github_url") or "")}">'
        + f'<label>Demo URL</label><input type="url" name="project_demo_url" value="{html.escape(rec.get("project_demo_url") or "")}">'
        + f'<label>Overview Content (Markdown)</label><textarea name="overview_md" rows="6">{html.escape(meta["overview_md"])}</textarea>'
        + '<label>Labeled External Resource Links (one per line: Label | https://example.com)</label>'
        + f'<textarea name="external_links_text" rows="5" placeholder="Documentation | https://example.com/docs">{html.escape(links_text)}</textarea>'
        + f'<button class="btn btn-red" type="submit">{html.escape(submit_label)}</button></form>'
    )


def _render_subpages_card(record_uuid: str, sub_pages: List[Dict[str, Any]]) -> str:
    safe_uuid = html.escape(record_uuid)
    rows: List[str] = []
    for sub_item in sub_pages:
        safe_slug = html.escape(sub_item["slug"])
        rows.append(
            "<tr>"
            f"<td><div class='row-actions'>"
            f"<a class='btn' href='/projects/{safe_uuid}/pages/{safe_slug}/edit'>Edit</a>"
            f"<form method='post' action='/projects/{safe_uuid}/pages/{safe_slug}/delete'>{csrf_input()}"
            f"<button class='btn btn-danger' type='submit'>Delete</button></form>"
            f"</div></td>"
            f"<td>{sub_item['order']}</td>"
            f"<td>{html.escape(sub_item['title'])}</td>"
            f"<td>{safe_slug}</td>"
            "</tr>"
        )
    table_html = render_scroll_table(
        ["Actions", "Order", "Title", "Slug"],
        "".join(rows),
        empty_message="No sub-pages yet. Add sub-pages to populate the top project tab switcher.",
    )
    return (
        '<div class="card"><h2>Project Sub-Pages (Top Tab Switcher)</h2>'
        f'<p><a class="btn btn-red" href="/projects/{safe_uuid}/pages/new">Add Sub-Page</a></p>'
        f'{table_html}</div>'
    )


def _render_linked_posts_card(linked_posts: List[Dict[str, Any]]) -> str:
    rows: List[str] = []
    for post in linked_posts:
        post_uuid = html.escape(post["record_uuid"])
        rows.append(
            "<tr>"
            f"<td><div class='row-actions'><a class='btn' href='/editorial/edit/{post_uuid}'>Edit Post</a></div></td>"
            f"<td>{html.escape(post.get('page_title') or '')}</td>"
            f"<td>{html.escape(post.get('page_status') or 'draft')}</td>"
            "</tr>"
        )
    table_html = render_scroll_table(
        ["Actions", "Title", "Status"],
        "".join(rows),
        empty_message="No editorial posts linked to this project yet. Select this project in the Editorial editor.",
    )
    return (
        '<div class="card"><h2>Linked Editorial Posts</h2>'
        '<p><a class="btn" href="/editorial/new">Create Editorial Post</a></p>'
        f'{table_html}</div>'
    )


@bp_portfolio.route("/projects")
def projects_index():
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    projects = crud.list_records("ProjectShowcase")
    cats_by_uuid = {cat["record_uuid"]: cat.get("cat_name") or "" for cat in crud.list_records("Category")}
    posts_count_by_proj: Dict[str, int] = {}
    for page_row in crud.list_records("PageRecord"):
        proj_fk = page_row.get("page_project_uuid_fk")
        if proj_fk:
            posts_count_by_proj[proj_fk] = posts_count_by_proj.get(proj_fk, 0) + 1

    rows_html_parts: List[str] = []
    for project_record in projects:
        rec_uuid = project_record["record_uuid"]
        safe_uuid = html.escape(rec_uuid)
        meta = parse_project_meta(project_record.get("project_spec_meta_json") or "")
        cat_label = cats_by_uuid.get(project_record.get("project_cat_uuid_fk") or "", "")
        rows_html_parts.append(
            f"<tr><td><div class='row-actions'>"
            f"<a class='btn' href='/projects/edit/{safe_uuid}'>Edit</a>"
            f"<form method='post' action='/projects/delete/{safe_uuid}'>{csrf_input()}"
            f"<button class='btn btn-danger' type='submit'>Delete</button></form>"
            f"</div></td>"
            f"<td>{html.escape(project_record.get('project_title') or '')}</td>"
            f"<td>{html.escape(cat_label)}</td>"
            f"<td>{len(meta['sub_pages'])}</td>"
            f"<td>{len(meta['external_links'])}</td>"
            f"<td>{posts_count_by_proj.get(rec_uuid, 0)}</td>"
            f"<td>{html.escape(project_record.get('project_tech_stack') or '')}</td></tr>"
        )
    body = (
        '<div class="card"><a class="btn btn-red" href="/projects/new">New Project</a>'
        '<form class="icms-inline-form--spaced" method="post" action="/projects/github/import">' + csrf_input() + ''
        '<input class="icms-input-inline" type="text" name="username" placeholder="GitHub username">'
        '<button class="btn" type="submit">Import GitHub Repos</button></form></div>'
        f'<div class="card">{render_scroll_table(["Actions", "Title", "Category", "Sub-Pages", "Links", "Posts", "Stack"], "".join(rows_html_parts), empty_message="No projects yet.")}</div>'
    )
    return render_admin_shell(
        "Projects",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Projects",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_portfolio.route("/projects/new", methods=["GET", "POST"])
def projects_new():
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    svc = ProjectService(paths)
    if request.method == "POST":
        try:
            created = svc.create_project(
                title=request.form.get("project_title", ""),
                slug=request.form.get("project_slug", ""),
                subtitle=request.form.get("project_sub", ""),
                era=request.form.get("project_era", "105"),
                tech_stack=request.form.get("project_tech_stack", ""),
                cat_uuid_fk=request.form.get("project_cat_uuid_fk") or None,
                featured_asset_fk=request.form.get("project_featured_asset_fk") or None,
                github_url=request.form.get("project_github_url", ""),
                demo_url=request.form.get("project_demo_url", ""),
                overview_md=request.form.get("overview_md", ""),
                external_links=parse_external_links_text(request.form.get("external_links_text", "")),
            )
            return redirect_with_flash(f"/projects/edit/{created['record_uuid']}", "Project created.")
        except ValueError as exc:
            return redirect_with_flash("/projects/new", str(exc), "err")

    form_html = _render_project_form({}, crud.list_records("Category"), crud.list_records("MediaAsset"), "Create Project")
    body = f'<div class="card"><h2>New Project Hub</h2>{form_html}</div>'
    return render_admin_shell(
        "New Project",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Projects / New",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_portfolio.route("/projects/edit/<record_uuid>", methods=["GET", "POST"])
def projects_edit(record_uuid: str):
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    svc = ProjectService(paths)
    rec = crud.get_record("ProjectShowcase", record_uuid)
    if not rec:
        return redirect_with_flash("/projects", "Project not found.", "err")

    if request.method == "POST":
        try:
            svc.update_project(
                project_uuid=record_uuid,
                title=request.form.get("project_title", ""),
                slug=request.form.get("project_slug", ""),
                subtitle=request.form.get("project_sub", ""),
                era=request.form.get("project_era", "105"),
                tech_stack=request.form.get("project_tech_stack", ""),
                cat_uuid_fk=request.form.get("project_cat_uuid_fk") or None,
                featured_asset_fk=request.form.get("project_featured_asset_fk") or None,
                github_url=request.form.get("project_github_url", ""),
                demo_url=request.form.get("project_demo_url", ""),
                overview_md=request.form.get("overview_md", ""),
                external_links=parse_external_links_text(request.form.get("external_links_text", "")),
            )
            return redirect_with_flash(f"/projects/edit/{record_uuid}", "Project updated.")
        except ValueError as exc:
            return redirect_with_flash(f"/projects/edit/{record_uuid}", str(exc), "err")

    meta = parse_project_meta(rec.get("project_spec_meta_json") or "")
    form_html = _render_project_form(rec, crud.list_records("Category"), crud.list_records("MediaAsset"), "Update Project")
    gh_sync_html = (
        f'<form class="icms-inline-form--spaced" method="post" action="/projects/github/sync">{csrf_input()}'
        f'<input type="hidden" name="project_uuid" value="{html.escape(record_uuid)}">'
        '<button class="btn" type="submit">Sync GitHub Stats</button></form>'
        if rec.get("project_github_url")
        else ""
    )
    body = (
        f'<div class="card"><h2>Edit Project Hub</h2>{form_html}{gh_sync_html}</div>'
        + _render_subpages_card(record_uuid, meta["sub_pages"])
        + _render_linked_posts_card(svc.list_linked_posts(record_uuid))
    )
    return render_admin_shell(
        "Edit Project",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Projects / Edit",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_portfolio.route("/projects/delete/<record_uuid>", methods=["POST"])
def projects_delete(record_uuid: str):
    paths = current_app.config["CMS_PATHS"]
    deleted = ProjectService(paths).delete_project(record_uuid)
    if not deleted:
        return redirect_with_flash("/projects", "Project not found.", "err")
    return redirect_with_flash("/projects", "Project deleted.")


@bp_portfolio.route("/projects/<record_uuid>/pages/new", methods=["GET", "POST"])
def projects_subpage_new(record_uuid: str):
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    svc = ProjectService(paths)
    proj = crud.get_record("ProjectShowcase", record_uuid)
    if not proj:
        return redirect_with_flash("/projects", "Project not found.", "err")

    if request.method == "POST":
        try:
            svc.upsert_sub_page(
                project_uuid=record_uuid,
                title=request.form.get("sub_title", ""),
                sub_slug=request.form.get("sub_slug", ""),
                order=request.form.get("sub_order"),
                body_md=request.form.get("sub_body_md", ""),
            )
            return redirect_with_flash(f"/projects/edit/{record_uuid}", "Sub-page added.")
        except ValueError as exc:
            return redirect_with_flash(f"/projects/{record_uuid}/pages/new", str(exc), "err")

    body = (
        f'<div class="card"><h2>Add Sub-Page to {html.escape(proj.get("project_title") or "")}</h2>'
        '<form method="post">' + csrf_input()
        + '<label>Sub-Page Title</label><input type="text" name="sub_title" required>'
        + '<label>Slug (optional)</label><input type="text" name="sub_slug">'
        + '<label>Tab Order</label><input type="number" name="sub_order" value="1" min="0" max="9999">'
        + '<label>Content (Markdown)</label><textarea name="sub_body_md" rows="10"></textarea>'
        + '<button class="btn btn-red" type="submit">Add Sub-Page</button>'
        + f' <a class="btn" href="/projects/edit/{html.escape(record_uuid)}">Back to Project</a></form></div>'
    )
    return render_admin_shell(
        "Add Project Sub-Page",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Projects / Sub-Page / New",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_portfolio.route("/projects/<record_uuid>/pages/<sub_slug>/edit", methods=["GET", "POST"])
def projects_subpage_edit(record_uuid: str, sub_slug: str):
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    svc = ProjectService(paths)
    proj = crud.get_record("ProjectShowcase", record_uuid)
    if not proj:
        return redirect_with_flash("/projects", "Project not found.", "err")
    sub_page = svc.get_sub_page(record_uuid, sub_slug)
    if not sub_page:
        return redirect_with_flash(f"/projects/edit/{record_uuid}", "Sub-page not found.", "err")

    if request.method == "POST":
        try:
            svc.upsert_sub_page(
                project_uuid=record_uuid,
                title=request.form.get("sub_title", ""),
                sub_slug=request.form.get("sub_slug", ""),
                order=request.form.get("sub_order"),
                body_md=request.form.get("sub_body_md", ""),
                original_slug=sub_page["slug"],
            )
            return redirect_with_flash(f"/projects/edit/{record_uuid}", "Sub-page updated.")
        except ValueError as exc:
            return redirect_with_flash(f"/projects/{record_uuid}/pages/{sub_page['slug']}/edit", str(exc), "err")

    body = (
        f'<div class="card"><h2>Edit Sub-Page ({html.escape(proj.get("project_title") or "")})</h2>'
        '<form method="post">' + csrf_input()
        + f'<label>Sub-Page Title</label><input type="text" name="sub_title" value="{html.escape(sub_page["title"])}" required>'
        + f'<label>Slug</label><input type="text" name="sub_slug" value="{html.escape(sub_page["slug"])}">'
        + f'<label>Tab Order</label><input type="number" name="sub_order" value="{sub_page["order"]}" min="0" max="9999">'
        + f'<label>Content (Markdown)</label><textarea name="sub_body_md" rows="10">{html.escape(sub_page["body_md"])}</textarea>'
        + '<button class="btn btn-red" type="submit">Save Sub-Page</button>'
        + f' <a class="btn" href="/projects/edit/{html.escape(record_uuid)}">Back to Project</a></form></div>'
    )
    return render_admin_shell(
        "Edit Project Sub-Page",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Projects / Sub-Page / Edit",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_portfolio.route("/projects/<record_uuid>/pages/<sub_slug>/delete", methods=["POST"])
def projects_subpage_delete(record_uuid: str, sub_slug: str):
    paths = current_app.config["CMS_PATHS"]
    deleted = ProjectService(paths).delete_sub_page(record_uuid, sub_slug)
    if not deleted:
        return redirect_with_flash(f"/projects/edit/{record_uuid}", "Sub-page not found.", "err")
    return redirect_with_flash(f"/projects/edit/{record_uuid}", "Sub-page deleted.")


@bp_portfolio.route("/projects/github/sync", methods=["POST"])
def projects_github_sync():
    paths = current_app.config["CMS_PATHS"]
    proj_uuid = request.form.get("project_uuid", "").strip()
    res = GitHubPortfolioService(paths).sync_project_stats(proj_uuid)
    if wants_html_response():
        target = f"/projects/edit/{proj_uuid}" if proj_uuid else "/projects"
        if res.get("ok"):
            return redirect_with_flash(target, "GitHub stats synced.")
        return redirect_with_flash(target, str(res.get("error") or "GitHub sync failed."), "err")
    return jsonify(res), (200 if res.get("ok") else 400)


@bp_portfolio.route("/projects/github/import", methods=["POST"])
def projects_github_import():
    paths = current_app.config["CMS_PATHS"]
    username = request.form.get("username", "").strip()
    if not username:
        if wants_html_response():
            return redirect_with_flash("/projects", "GitHub username is required.", "err")
        return jsonify({"ok": False, "error": "username required"}), 400
    res = GitHubPortfolioService(paths).import_user_repos(username)
    if wants_html_response():
        if res.get("ok"):
            return redirect_with_flash("/projects", f"Imported GitHub repos for {username}.")
        return redirect_with_flash("/projects", str(res.get("error") or "GitHub import failed."), "err")
    return jsonify(res)

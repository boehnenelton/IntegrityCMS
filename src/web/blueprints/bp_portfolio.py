"""
Tier 5 Blueprint: Portfolio & GitHub Projects
(/projects, /projects/new, /projects/edit/<uuid>, /projects/github/sync, /projects/github/import).
"""

from __future__ import annotations

import html
from flask import Blueprint, current_app, jsonify, redirect, request

from src.infra.inf_web_shell import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_entity_crud import EntityCRUDService, slugify
from src.services.svc_github import GitHubPortfolioService
from src.services.svc_lifecycle import get_dashboard_summary

bp_portfolio = Blueprint("bp_portfolio", __name__)


@bp_portfolio.route("/projects")
def projects_index():
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    projects = crud.list_records("ProjectShowcase")
    rows_html = "".join(
        f"<tr><td><div class='row-actions'><a class='btn' href='/projects/edit/{html.escape(project_record['record_uuid'])}'>Edit</a></div></td>"
        f"<td>{html.escape(project_record.get('project_title') or '')}</td>"
        f"<td>{html.escape(project_record.get('project_tech_stack') or '')}</td></tr>"
        for project_record in projects
    )
    body = (
        '<div class="card"><a class="btn btn-red" href="/projects/new">New Project</a>'
        '<form method="post" action="/projects/github/import" style="display:inline;margin-left:12px;">' + csrf_input() + ''
        '<input type="text" name="username" placeholder="GitHub username" style="width:180px;display:inline;">'
        '<button class="btn" type="submit">Import GitHub Repos</button></form></div>'
        f'<div class="card">{render_scroll_table(["Actions", "Title", "Stack"], rows_html, empty_message="No projects yet.")}</div>'
    )
    return render_admin_shell("Projects", body, get_dashboard_summary(paths), breadcrumb="Dashboard / Projects")


@bp_portfolio.route("/projects/new", methods=["GET", "POST"])
def projects_new():
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    if request.method == "POST":
        title = request.form.get("project_title", "").strip()
        crud.create_record(
            "ProjectShowcase",
            {
                "project_slug": request.form.get("project_slug", "").strip() or slugify(title),
                "project_title": title,
                "project_sub": request.form.get("project_sub", ""),
                "project_era": request.form.get("project_era", "105"),
                "project_tech_stack": request.form.get("project_tech_stack", ""),
                "project_cat_uuid_fk": request.form.get("project_cat_uuid_fk") or None,
                "project_featured_asset_fk": request.form.get("project_featured_asset_fk") or None,
                "project_github_url": request.form.get("project_github_url", ""),
                "project_demo_url": request.form.get("project_demo_url", ""),
                "project_spec_meta_json": "{}",
            },
        )
        return redirect("/projects")

    body = (
        '<div class="card"><h2>New Project Showcase</h2><form method="post">' + csrf_input() + ''
        '<label>Title</label><input type="text" name="project_title" required>'
        '<label>Slug</label><input type="text" name="project_slug">'
        '<label>Subtitle</label><input type="text" name="project_sub">'
        '<label>Tech Stack (CSV)</label><input type="text" name="project_tech_stack">'
        '<label>GitHub URL</label><input type="url" name="project_github_url">'
        '<button class="btn btn-red" type="submit">Create Project</button></form></div>'
    )
    return render_admin_shell("New Project", body, get_dashboard_summary(paths), breadcrumb="Dashboard / Projects / New")


@bp_portfolio.route("/projects/edit/<record_uuid>", methods=["GET", "POST"])
def projects_edit(record_uuid: str):
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    if request.method == "POST":
        crud.update_record(
            "ProjectShowcase",
            record_uuid,
            {
                "project_title": request.form.get("project_title", "").strip(),
                "project_sub": request.form.get("project_sub", ""),
                "project_tech_stack": request.form.get("project_tech_stack", ""),
                "project_github_url": request.form.get("project_github_url", ""),
                "project_demo_url": request.form.get("project_demo_url", ""),
            },
        )
        return redirect("/projects")

    rec = crud.get_record("ProjectShowcase", record_uuid) or {}
    body = (
        '<div class="card"><h2>Edit Project</h2><form method="post">' + csrf_input() + ''
        f'<label>Title</label><input type="text" name="project_title" value="{html.escape(rec.get("project_title") or "")}" required>'
        f'<label>Subtitle</label><input type="text" name="project_sub" value="{html.escape(rec.get("project_sub") or "")}">'
        f'<label>Tech Stack</label><input type="text" name="project_tech_stack" value="{html.escape(rec.get("project_tech_stack") or "")}">'
        f'<label>GitHub URL</label><input type="url" name="project_github_url" value="{html.escape(rec.get("project_github_url") or "")}">'
        '<button class="btn btn-red" type="submit">Update</button></form></div>'
    )
    return render_admin_shell("Edit Project", body, get_dashboard_summary(paths), breadcrumb="Dashboard / Projects / Edit")


@bp_portfolio.route("/projects/github/sync", methods=["POST"])
def projects_github_sync():
    paths = current_app.config["CMS_PATHS"]
    proj_uuid = request.form.get("project_uuid", "").strip()
    res = GitHubPortfolioService(paths).sync_project_stats(proj_uuid)
    return jsonify(res), (200 if res.get("ok") else 400)


@bp_portfolio.route("/projects/github/import", methods=["POST"])
def projects_github_import():
    paths = current_app.config["CMS_PATHS"]
    username = request.form.get("username", "").strip()
    if not username:
        return jsonify({"ok": False, "error": "username required"}), 400
    res = GitHubPortfolioService(paths).import_user_repos(username)
    return jsonify(res)

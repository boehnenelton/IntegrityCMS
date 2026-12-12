"""
Tier 5 Blueprint: Unified Publisher & Deploy Control Center
(/publish, /publish/build, /publish/log, /publish/theme, /publish/skeletons,
/publish/preview/start, /publish/preview/stop, /publish/preview/open, /publish/cloudflare).
"""

from __future__ import annotations

import html
from urllib.parse import quote
from flask import Blueprint, current_app, jsonify, redirect, request

from src.domain.dom_security import ALLOWED_SKELETON_SLOT_KEYS, validate_template_name
from src.domain.dom_theme_engine import normalize_theme
from src.infra.inf_web_shell import csrf_input, render_admin_shell
from src.services.svc_cloudflare import deploy_to_cloudflare_pages
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import get_dashboard_summary
from src.services.svc_site_builder import StaticSiteBuilder

bp_publisher = Blueprint("bp_publisher", __name__)


@bp_publisher.route("/publish")
def publish_index():
    paths = current_app.config["CMS_PATHS"]
    preview_manager = current_app.config["PREVIEW_MANAGER"]
    crud = EntityCRUDService(paths)
    site_config = crud.get_site_config_map()
    preview_status = preview_manager.status()
    log_text = paths.build_log_path.read_text(encoding="utf-8") if paths.build_log_path.exists() else ""

    open_btn_html = (
        '<form method="post" action="/publish/preview/open" style="display:inline;margin:0;">'
        + csrf_input()
        + '<button class="btn btn-red" type="submit">Open Browser (Chrome)</button></form>'
        if preview_status["running"]
        else '<form method="post" action="/publish/preview/open" style="display:inline;margin:0;">'
        + csrf_input()
        + '<button class="btn" type="submit">Start &amp; Open Browser</button></form>'
    )

    body = (
        '<div class="card-grid">'
        '<div class="card"><h2>1. Build &amp; Theme Controls</h2>'
        '<form method="post" action="/publish/theme">' + csrf_input() + ''
        f'<label>Active Theme (current: {html.escape(site_config.get("active_theme", "dark"))})</label>'
        '<select name="active_theme"><option value="dark">dark.css</option><option value="light">light.css</option></select>'
        '<button class="btn" type="submit">Save Theme</button></form>'
        '<form method="post" action="/publish/build" style="margin-top:12px;">' + csrf_input() + ''
        '<button class="btn btn-red" type="submit">RUN STATIC BUILD</button></form></div>'
        f'<div class="card"><h2>2. Local Preview (:8000) &amp; Cloudflare</h2>'
        f'<p>Status: {"RUNNING (" + html.escape(str(preview_status["url"])) + ")" if preview_status["running"] else "STOPPED"}</p>'
        '<div class="row-actions" style="margin-bottom:12px;">'
        '<form method="post" action="/publish/preview/start" style="display:inline;margin:0;">' + csrf_input() + '<button class="btn" type="submit">Start</button></form>'
        '<form method="post" action="/publish/preview/stop" style="display:inline;margin:0;">' + csrf_input() + '<button class="btn" type="submit">Stop</button></form>'
        + open_btn_html
        + '</div>'
        '<form method="post" action="/publish/cloudflare" style="margin-top:12px;">' + csrf_input() + ''
        f'<label>Cloudflare Project</label><input type="text" name="cloudflare_project" value="{html.escape(site_config.get("cloudflare_project", ""))}">'
        '<button class="btn btn-red" type="submit">DEPLOY TO CLOUDFLARE PAGES</button></form></div>'
        '</div>'
        f'<div class="card"><h2>Live Build Log</h2><pre style="white-space:pre-wrap;overflow-x:auto;">{html.escape(log_text)}</pre></div>'
    )
    return render_admin_shell(
        "Publish & Deploy",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Publish",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_publisher.route("/publish/build", methods=["POST"])
def publish_build():
    paths = current_app.config["CMS_PATHS"]
    clean = request.form.get("mode", "clean") != "incremental"
    prune = request.form.get("prune", "true") != "false"
    build_result = StaticSiteBuilder(paths).build(clean=clean, prune_unused_assets=prune)
    if request.accept_mimetypes.best == "application/json":
        return jsonify(build_result)
    return redirect("/publish")


@bp_publisher.route("/publish/log")
def publish_log():
    paths = current_app.config["CMS_PATHS"]
    text = paths.build_log_path.read_text(encoding="utf-8") if paths.build_log_path.exists() else ""
    return jsonify({"log": text.splitlines()})


@bp_publisher.route("/publish/theme", methods=["POST"])
def publish_theme():
    paths = current_app.config["CMS_PATHS"]
    theme = normalize_theme(request.form.get("active_theme", "dark"))
    EntityCRUDService(paths).set_site_config("active_theme", theme, group="theme")
    return redirect("/publish")


@bp_publisher.route("/publish/skeletons", methods=["POST"])
def publish_skeletons():
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    for key in ("home_slot", "article_slot", "category_slot", "projects_slot", "bulletin_enabled", "bulletin_mode", "bulletin_title", "bulletin_body"):
        if key in request.form:
            config_value = request.form.get(key, "")
            if key in ALLOWED_SKELETON_SLOT_KEYS:
                config_value = validate_template_name(config_value)
            crud.set_site_config(key, config_value, group="skeletons")
    return redirect("/publish")


@bp_publisher.route("/publish/preview/start", methods=["POST"])
def publish_preview_start():
    preview_manager = current_app.config["PREVIEW_MANAGER"]
    info = preview_manager.start()
    ok = bool(info.get("ok", True))
    if request.accept_mimetypes.best == "application/json":
        return jsonify(info), (200 if ok else 500)
    if not ok:
        msg = quote(f"Preview server failed to start: {info.get('error', 'unknown error')}")
        return redirect(f"/publish?msg={msg}&level=error")
    return redirect("/publish")


@bp_publisher.route("/publish/preview/stop", methods=["POST"])
def publish_preview_stop():
    preview_manager = current_app.config["PREVIEW_MANAGER"]
    info = preview_manager.stop()
    if request.accept_mimetypes.best == "application/json":
        return jsonify(info)
    return redirect("/publish")


@bp_publisher.route("/publish/preview/open", methods=["POST"])
def publish_preview_open():
    preview_manager = current_app.config["PREVIEW_MANAGER"]
    info = preview_manager.open_in_browser()
    ok = bool(info.get("ok", True))
    if request.accept_mimetypes.best == "application/json":
        return jsonify(info), (200 if ok else 500)
    if not ok:
        msg = quote(f"Browser launch failed: {info.get('error', 'unknown error')}")
        return redirect(f"/publish?msg={msg}&level=error")
    msg = quote(f"Launched browser ({info.get('launcher')}) at {info.get('url')}")
    return redirect(f"/publish?msg={msg}")


@bp_publisher.route("/publish/cloudflare", methods=["POST"])
def publish_cloudflare():
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    site_config = crud.get_site_config_map()
    project = request.form.get("cloudflare_project", "").strip() or site_config.get("cloudflare_project", "")
    token_ref = site_config.get("cloudflare_token_ref", "ENV:CLOUDFLARE_API_TOKEN")
    deploy_result = deploy_to_cloudflare_pages(paths, project_name=project, token_pointer_ref=token_ref)
    return jsonify(deploy_result), (200 if deploy_result.get("ok") else 400)

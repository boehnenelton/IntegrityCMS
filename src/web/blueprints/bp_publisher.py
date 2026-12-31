# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Blueprint: Unified Publisher & Deploy Control Center
(/publish, /publish/build, /publish/log, /publish/theme, /publish/skeletons,
/publish/preview/start, /publish/preview/stop, /publish/preview/open, /publish/cloudflare).
"""

from __future__ import annotations

from typing import Any, List

import html
import tempfile
import zipfile
from flask import Blueprint, current_app, jsonify, redirect, request, send_file

from src.domain.dom_link_checker import check_build_internal_links
from src.domain.dom_security import ALLOWED_SKELETON_SLOT_KEYS, validate_template_name
from src.domain.dom_theme_engine import normalize_theme
from src.infra.inf_paths import ZIP_SPOOL_MAX_BYTES
from src.web.web_admin_shell_renderer import csrf_input, render_admin_shell, render_scroll_table
from src.web.ui_components import redirect_with_flash, render_section_subnav
from src.services.svc_build_assets import read_build_manifest
from src.services.svc_cloudflare import deploy_to_cloudflare_pages
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import acquire_operation_lock, get_dashboard_summary
from src.services.svc_site_builder import StaticSiteBuilder

bp_publisher = Blueprint("bp_publisher", __name__)


_MAX_BUILD_LOG_BYTES = 262144
_MAX_BUILD_LOG_LINES = 500


def _read_bounded_build_log(log_path) -> str:
    """Read bounded build log."""
    if not log_path.exists():
        return ""
    file_size = log_path.stat().st_size
    with log_path.open("rb") as log_handle:
        if file_size > _MAX_BUILD_LOG_BYTES:
            log_handle.seek(file_size - _MAX_BUILD_LOG_BYTES)
        raw_text = log_handle.read().decode("utf-8", errors="replace")
    lines = raw_text.splitlines()
    return "\n".join(lines[-_MAX_BUILD_LOG_LINES:])

def _render_build_diff_and_links_card(builds_dir) -> str:
    """Render build diff and links card."""
    manifest = read_build_manifest(builds_dir)
    diff = manifest.get("diff") if isinstance(manifest.get("diff"), dict) else {}
    link_check = manifest.get("link_check") if isinstance(manifest.get("link_check"), dict) else {}
    build_hash = str(manifest.get("build_hash") or "")
    added_list = list(diff.get("added") or [])
    modified_list = list(diff.get("modified") or [])
    removed_list = list(diff.get("removed") or [])
    unchanged_count = int(diff.get("unchanged_count", 0) or 0)
    broken_links = list(link_check.get("broken_links") or [])
    links_checked = int(link_check.get("links_checked", 0) or 0)

    summary_html = (
        f'<p>Manifest hash: <code>{html.escape(build_hash[:12] or "none")}</code> | '
        f'Added: <strong>{len(added_list)}</strong> | '
        f'Modified: <strong>{len(modified_list)}</strong> | '
        f'Removed: <strong>{len(removed_list)}</strong> | '
        f'Unchanged: <strong>{unchanged_count}</strong></p>'
        f'<p>Internal links checked: <strong>{links_checked}</strong> | '
        f'Broken references: <strong>{len(broken_links)}</strong></p>'
    )
    changed_rows: List[str] = []
    for change_type, path_list in (("ADDED", added_list), ("MODIFIED", modified_list), ("REMOVED", removed_list)):
        for rel_path in path_list[:20]:
            changed_rows.append(f"<tr><td>{change_type}</td><td><code>{html.escape(str(rel_path))}</code></td></tr>")
    diff_table_html = (
        render_scroll_table(["Change", "File"], "".join(changed_rows))
        if changed_rows
        else '<p class="icms-help">No changed files recorded in the latest manifest.</p>'
    )
    broken_rows = "".join(
        f"<tr><td><code>{html.escape(str(item.get('source', '')))}</code></td>"
        f"<td><code>{html.escape(str(item.get('target', '')))}</code></td>"
        f"<td>{html.escape(str(item.get('reason', '')))}</td></tr>"
        for item in broken_links[:25]
    )
    broken_html = (
        '<h3 class="icms-mt-12">Broken Internal References</h3>'
        + render_scroll_table(["Source Page", "Broken Target", "Reason"], broken_rows)
        if broken_rows
        else ""
    )
    return (
        '<div class="card"><h2>3. Build Diff &amp; Internal Link Audit</h2>'
        + summary_html
        + '<div class="row-actions icms-mb-12">'
        + '<form class="icms-inline-form" method="post" action="/publish/check-links">'
        + csrf_input()
        + '<button class="btn" type="submit">Run Internal Link Check</button></form>'
        + "</div>"
        + diff_table_html
        + broken_html
        + "</div>"
    )



_PUBLISH_TABS = (
    ("build", "/publish", "Build & Theme"),
    ("deploy", "/publish?tab=deploy", "Preview & Deploy"),
    ("audit", "/publish?tab=audit", "Diff & Link Audit"),
    ("log", "/publish?tab=log", "Build Log"),
)
_PUBLISH_TAB_LABELS = {key: label for key, _, label in _PUBLISH_TABS}


def _render_publish_build_card(site_config: dict) -> str:
    """Render the Build & Theme Controls card."""
    return (
        '<div class="card"><h2>1. Build &amp; Theme Controls</h2>'
        '<form method="post" action="/publish/theme">' + csrf_input()
        + f'<label>Active Theme (current: {html.escape(site_config.get("active_theme", "dark"))})</label>'
        '<select name="active_theme"><option value="dark">dark.css</option><option value="light">light.css</option>'
        "</select>"
        '<button class="btn" type="submit">Save Theme</button></form>'
        '<div class="row-actions icms-mt-12">'
        '<form class="icms-inline-form" method="post" action="/publish/build">' + csrf_input()
        + '<button class="btn btn-red" type="submit">RUN STATIC BUILD</button></form>'
        '<a class="btn" href="/publish/download-zip">Download Site ZIP</a>'
        "</div></div>"
    )


def _render_publish_deploy_card(site_config: dict, preview_status: dict) -> str:
    """Render the Local Preview & Cloudflare Pages deployment card."""
    open_btn_html = (
        '<form class="icms-inline-form" method="post" action="/publish/preview/open">'
        + csrf_input()
        + '<button class="btn btn-red" type="submit">Open Browser (Chrome)</button></form>'
        if preview_status["running"]
        else '<form class="icms-inline-form" method="post" action="/publish/preview/open">'
        + csrf_input()
        + '<button class="btn" type="submit">Start &amp; Open Browser</button></form>'
    )
    status_text = (
        f'RUNNING ({html.escape(str(preview_status["url"]))})'
        if preview_status["running"]
        else "STOPPED"
    )
    return (
        '<div class="card"><h2>2. Local Preview (:8000) &amp; Cloudflare</h2>'
        f"<p>Status: {status_text}</p>"
        '<div class="row-actions icms-mb-12">'
        '<form class="icms-inline-form" method="post" action="/publish/preview/start">'
        + csrf_input()
        + '<button class="btn" type="submit">Start</button></form>'
        '<form class="icms-inline-form" method="post" action="/publish/preview/stop">'
        + csrf_input()
        + '<button class="btn" type="submit">Stop</button></form>'
        + open_btn_html
        + "</div>"
        '<form class="icms-mt-12" method="post" action="/publish/cloudflare">' + csrf_input()
        + '<label>Cloudflare Project</label><input type="text" name="cloudflare_project" '
        f'value="{html.escape(site_config.get("cloudflare_project", ""))}">'
        '<button class="btn btn-red" type="submit">DEPLOY TO CLOUDFLARE PAGES</button></form></div>'
    )


@bp_publisher.route("/publish")
def publish_index() -> Any:
    """Handle GET /publish (Publish & Deploy sub-tab workspace)."""
    paths = current_app.config["CMS_PATHS"]
    preview_manager = current_app.config["PREVIEW_MANAGER"]
    crud = EntityCRUDService(paths)
    site_config = crud.get_site_config_map()
    active_tab = (request.args.get("tab") or "build").strip().lower()
    if active_tab not in _PUBLISH_TAB_LABELS:
        active_tab = "build"

    if active_tab == "deploy":
        section_html = _render_publish_deploy_card(site_config, preview_manager.status())
    elif active_tab == "audit":
        section_html = _render_build_diff_and_links_card(paths.builds_dir)
    elif active_tab == "log":
        log_text = _read_bounded_build_log(paths.build_log_path)
        section_html = (
            '<div class="card"><h2>Live Build Log</h2>'
            f'<pre class="icms-pre">{html.escape(log_text)}</pre></div>'
        )
    else:
        section_html = _render_publish_build_card(site_config)

    body = render_section_subnav(list(_PUBLISH_TABS), active_tab, aria_label="Publish Sections") + section_html
    return render_admin_shell(
        "Publish & Deploy",
        body,
        get_dashboard_summary(paths),
        breadcrumb=f"Dashboard / Publish / {_PUBLISH_TAB_LABELS[active_tab]}",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_publisher.route("/publish/build", methods=["POST"])
def publish_build() -> Any:
    """Handle POST /publish/build (publish build)."""
    paths = current_app.config["CMS_PATHS"]
    clean = request.form.get("mode", "clean") != "incremental"
    prune = request.form.get("prune", "true") != "false"
    build_result = StaticSiteBuilder(paths).build(clean=clean, prune_unused_assets=prune)
    if request.accept_mimetypes.best == "application/json":
        return jsonify(build_result)
    return redirect("/publish")


@bp_publisher.route("/publish/log")
def publish_log() -> Any:
    """Handle GET /publish/log (publish log)."""
    paths = current_app.config["CMS_PATHS"]
    text = _read_bounded_build_log(paths.build_log_path)
    return jsonify({"log": text.splitlines()})


@bp_publisher.route("/publish/theme", methods=["POST"])
def publish_theme() -> Any:
    """Handle POST /publish/theme (publish theme)."""
    paths = current_app.config["CMS_PATHS"]
    theme = normalize_theme(request.form.get("active_theme", "dark"))
    EntityCRUDService(paths).set_site_config("active_theme", theme, group="theme")
    return redirect("/publish")


@bp_publisher.route("/publish/skeletons", methods=["POST"])
def publish_skeletons() -> Any:
    """Handle POST /publish/skeletons (publish skeletons)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    for key in (
        "home_slot",
        "article_slot",
        "category_slot",
        "projects_slot",
        "bulletin_enabled",
        "bulletin_mode",
        "bulletin_title",
        "bulletin_body"
    ):
        if key in request.form:
            config_value = request.form.get(key, "")
            if key in ALLOWED_SKELETON_SLOT_KEYS:
                config_value = validate_template_name(config_value)
            crud.set_site_config(key, config_value, group="skeletons")
    return redirect("/publish")


@bp_publisher.route("/publish/preview/start", methods=["POST"])
def publish_preview_start() -> Any:
    """Handle POST /publish/preview/start (publish preview start)."""
    preview_manager = current_app.config["PREVIEW_MANAGER"]
    info = preview_manager.start()
    ok = bool(info.get("ok", True))
    if request.accept_mimetypes.best == "application/json":
        return jsonify(info), (200 if ok else 500)
    if not ok:
        return redirect_with_flash(
            "/publish?tab=deploy",
            f"Preview server failed to start: {info.get('error', 'unknown error')}",
            "err"
        )
    return redirect("/publish?tab=deploy")


@bp_publisher.route("/publish/preview/stop", methods=["POST"])
def publish_preview_stop() -> Any:
    """Handle POST /publish/preview/stop (publish preview stop)."""
    preview_manager = current_app.config["PREVIEW_MANAGER"]
    info = preview_manager.stop()
    if request.accept_mimetypes.best == "application/json":
        return jsonify(info)
    return redirect("/publish?tab=deploy")


@bp_publisher.route("/publish/preview/open", methods=["POST"])
def publish_preview_open() -> Any:
    """Handle POST /publish/preview/open (publish preview open)."""
    preview_manager = current_app.config["PREVIEW_MANAGER"]
    info = preview_manager.open_in_browser()
    ok = bool(info.get("ok", True))
    if request.accept_mimetypes.best == "application/json":
        return jsonify(info), (200 if ok else 500)
    if not ok:
        err_detail = info.get("error", "unknown error")
        return redirect_with_flash("/publish?tab=deploy", f"Browser launch failed: {err_detail}", "err")
    return redirect_with_flash("/publish?tab=deploy", f"Launched browser ({info.get('launcher')}) at {info.get('url')}")


@bp_publisher.route("/publish/cloudflare", methods=["POST"])
def publish_cloudflare() -> Any:
    """Handle POST /publish/cloudflare (publish cloudflare)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    site_config = crud.get_site_config_map()
    project = request.form.get("cloudflare_project", "").strip() or site_config.get("cloudflare_project", "")
    token_ref = site_config.get("cloudflare_token_ref", "ENV:CLOUDFLARE_API_TOKEN")
    deploy_result = deploy_to_cloudflare_pages(paths, project_name=project, token_pointer_ref=token_ref)
    return jsonify(deploy_result), (200 if deploy_result.get("ok") else 400)

def _populate_site_zip(builds_dir, buffer) -> None:
    """Populate site zip."""
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for file_path in sorted(builds_dir.rglob("*")):
            if file_path.is_symlink() or not file_path.is_file():
                continue
            rel_parts = file_path.relative_to(builds_dir).parts
            if any(part.startswith(".") for part in rel_parts):
                continue
            archive.write(file_path, arcname="/".join(rel_parts))
    buffer.seek(0)


@bp_publisher.route("/publish/download-zip")
def publish_download_zip() -> Any:
    """Handle GET /publish/download-zip (publish download zip)."""
    paths = current_app.config["CMS_PATHS"]
    with acquire_operation_lock(paths, "site_zip_export"):
        if not paths.builds_dir.exists():
            return redirect_with_flash("/publish", "No static build available yet.", "err")
        buffer = tempfile.SpooledTemporaryFile(max_size=ZIP_SPOOL_MAX_BYTES)
        try:
            _populate_site_zip(paths.builds_dir, buffer)
        except Exception:
            buffer.close()
            raise
    response = send_file(
        buffer,
        mimetype="application/zip",
        as_attachment=True,
        download_name=f"{paths.site_key}_site.zip"
    )
    response.call_on_close(buffer.close)
    return response


@bp_publisher.route("/publish/check-links", methods=["POST"])
def publish_check_links() -> Any:
    """Handle POST /publish/check-links (publish check links)."""
    paths = current_app.config["CMS_PATHS"]
    report = check_build_internal_links(paths.builds_dir)
    safe_error = "Internal link audit failed: build output directory is missing or unreadable."
    if request.accept_mimetypes.best == "application/json":
        safe_report = dict(report)
        if safe_report.get("error"):
            safe_report["error"] = safe_error
        return jsonify(safe_report), (200 if safe_report.get("ok") else 400)
    if report.get("error"):
        return redirect_with_flash("/publish?tab=audit", safe_error, "err")
    broken_count = int(report.get("broken_count", 0))
    files_scanned = int(report.get("files_scanned", 0))
    links_checked = int(report.get("links_checked", 0))
    if broken_count:
        return redirect_with_flash(
            "/publish?tab=audit",
            f"Internal link audit found {broken_count} broken reference(s) across {files_scanned} page(s).",
            "err",
        )
    return redirect_with_flash(
        "/publish?tab=audit",
        f"Internal link audit clean: 0 broken references ({links_checked} "
        f"checked across {files_scanned} pages).",
    )

# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Blueprint: Project Manager Combo-Box Workspace, Isolated Per-Project Media Subdirs,
Optional Bindings, Sub-Pages, Labeled External Links & GitHub Sync.
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

from flask import Blueprint, abort, current_app, jsonify, request, send_file

from src.domain.dom_projects import (
    MAX_BODY_CHARS,
    PROJECT_MEDIA_SLOTS,
    format_external_links_text,
    normalize_project_status,
    parse_external_links_text,
    parse_project_meta,
)
from src.domain.dom_security import sanitize_slug
from src.web.web_admin_shell_renderer import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_github import GitHubPortfolioService
from src.services.svc_lifecycle import get_dashboard_summary
from src.services.svc_media import ALLOWED_RASTER_EXTENSIONS
from src.services.svc_projects import ProjectService
from src.web.ui_components import (
    extract_single_upload,
    redirect_with_flash,
    render_section_subnav,
    render_server_file_picker,
    wants_html_response,
)
from src.infra.inf_schema_fields import FIELDS

bp_portfolio = Blueprint("bp_portfolio", __name__)


def _select_options(items: List[Dict[str, Any]], label_key: str, selected_uuid: str, empty_label: str) -> str:
    """Select options."""
    opts = [f'<option value="">{html.escape(empty_label)}</option>']
    for item in items:
        rec_uuid = item[FIELDS.RECORD_UUID]
        sel = " selected" if rec_uuid == selected_uuid else ""
        opts.append(
            f'<option value="{html.escape(rec_uuid)}"{sel}>{html.escape(str(item.get(label_key) or rec_uuid))}</'
            'option>'
        )
    return "".join(opts)


def _extract_bindings_from_form(form_data: Any) -> Dict[str, str]:
    """Extract bindings from form."""
    return {
        "project_link": form_data.get("project_link", ""),
        "project_page_link": form_data.get("project_page_link", ""),
        "project_repo": form_data.get("project_repo", "") or form_data.get(FIELDS.PROJECT_GITHUB_URL, ""),
        "project_path": form_data.get("project_path", ""),
        "project_version": form_data.get("project_version", ""),
        "project_video_url": form_data.get("project_video_url", ""),
        "project_documentation_url": form_data.get("project_documentation_url", ""),
        "project_doc_uuid_fk": form_data.get("project_doc_uuid_fk", ""),
        "project_readme_md": form_data.get("project_readme_md", ""),
    }


def _manager_url(project_uuid: str = "", sub_slug: str = "", tab: str = "") -> str:
    """Build /projects URL preserving project_uuid, sub_slug, and active sub-tab."""
    params: Dict[str, str] = {}
    if project_uuid:
        params[FIELDS.PROJECT_UUID] = project_uuid
    effective_tab = tab or ("subpages" if sub_slug else "")
    if effective_tab:
        params["tab"] = effective_tab
    if sub_slug:
        params["sub_slug"] = sub_slug
    return f"/projects?{urlencode(params)}" if params else "/projects"


PROJECT_SCOPED_TABS = ("edit", "subpages", "media", "posts")


def _render_projects_subnav(active_tab: str, selected_uuid: str = "") -> str:
    """Render top sub-tab switcher for Projects; disable project-scoped tabs when none is active."""
    tabs = [
        ("manage", _manager_url(tab="manage"), "Manage"),
        ("edit", _manager_url(selected_uuid, tab="edit"), "Project Settings"),
        ("subpages", _manager_url(selected_uuid, tab="subpages"), "Sub-Pages"),
        ("media", _manager_url(selected_uuid, tab="media"), "Media"),
        ("posts", _manager_url(selected_uuid, tab="posts"), "Linked Posts"),
        ("new", _manager_url(tab="new"), "New Project"),
    ]
    disabled_keys = () if selected_uuid else PROJECT_SCOPED_TABS
    return render_section_subnav(
        tabs,
        active_key=active_tab,
        aria_label="Projects Sections",
        disabled_keys=disabled_keys,
    )


def _render_manage_active_project_card(
    projects: List[Dict[str, Any]],
    active_project_uuid: str,
) -> str:
    """Render Manage & Active Project summary card with Clear Active, New Project, and GitHub Import."""
    active_name = "None"
    for proj in projects:
        if proj[FIELDS.RECORD_UUID] == active_project_uuid:
            active_name = str(proj.get(FIELDS.PROJECT_TITLE) or active_project_uuid)
            break
    clear_active_btn = (
        f'<form class="icms-inline-form--spaced" method="post" action="/projects/active">{csrf_input()}'
        '<input type="hidden" name="active_project_uuid" value="">'
        '<button class="btn" type="submit">Clear Active Project</button></form>'
        if active_project_uuid
        else ""
    )
    return (
        '<div class="card"><h2>Manage &amp; Active Project</h2>'
        f'<p class="muted">Active Project: <strong>{html.escape(active_name)}</strong>. '
        'Set a project active below to unlock Project Settings, Sub-Pages, Media, and Linked Posts tabs.'
        f'{clear_active_btn}</p>'
        '<div class="icms-row icms-mt-12">'
        '<a class="btn btn-red" href="/projects?tab=new">New Project</a>'
        '<form class="icms-inline-form" method="post" action="/projects/github/import">'
        + csrf_input()
        + '<input class="icms-input-inline" type="text" name="username" placeholder="GitHub username">'
        '<button class="btn" type="submit">Import GitHub Repos</button></form></div></div>'
    )


def _render_optional_bindings_fields(
    rec: Dict[str, Any],
    bindings: Dict[str, str],
    documents: List[Dict[str, Any]],
) -> str:
    """Render optional bindings fields."""
    doc_opts = _select_options(documents, "doc_title", bindings.get("project_doc_uuid_fk") or "", "-- None --")
    repo_val = bindings.get("project_repo") or rec.get(FIELDS.PROJECT_GITHUB_URL) or ""
    return (
        "<fieldset><legend>Optional Project Bindings</legend>"
        '<label>Project Link</label><input type="url" name="project_link" '
        f'value="{html.escape(bindings.get("project_link") or "")}" placeholder="https://example.com">'
        '<label>Project Page Link</label><input type="text" name="project_page_link" '
        f'value="{html.escape(bindings.get("project_page_link") or "")}" placeholder="https://... or /projects/...">'
        f'<label>Project Repo</label><input type="url" name="project_repo" value="{html.escape(repo_val)}" '
        'placeholder="https://github.com/owner/repo">'
        '<label>Project Path</label><input type="text" name="project_path" '
        f'value="{html.escape(bindings.get("project_path") or "")}" placeholder="/path/to/project or repo/subdir">'
        '<label>Project Version</label><input type="text" name="project_version" '
        f'value="{html.escape(bindings.get("project_version") or "")}" placeholder="v1.0.0">'
        '<label>Project Video URL (YouTube or Embed)</label><input type="url" name="project_video_url" '
        f'value="{html.escape(bindings.get("project_video_url") or "")}" '
        'placeholder="https://www.youtube.com/watch?v=...">'
        '<label>Project Documentation URL</label><input type="url" name="project_documentation_url" '
        f'value="{html.escape(bindings.get("project_documentation_url") or "")}" '
        'placeholder="https://docs.example.com">'
        f'<label>Project CMS Documentation</label><select name="project_doc_uuid_fk">{doc_opts}</select>'
        '<label>Project README (Markdown)</label><textarea name="project_readme_md" rows="5" placeholder="# '
        f'Project README...">{html.escape(bindings.get("project_readme_md") or "")}</textarea>'
        "</fieldset>"
    )


def _render_project_form(
    rec: Dict[str, Any],
    categories: List[Dict[str, Any]],
    documents: List[Dict[str, Any]],
    submit_label: str,
    action_url: str = "",
) -> str:
    """Render project form."""
    meta = parse_project_meta(rec.get(FIELDS.PROJECT_SPEC_META_JSON) or "")
    bindings = meta.get("bindings") or {}
    cat_opts = _select_options(categories, "cat_name", rec.get(FIELDS.PROJECT_CAT_UUID_FK) or "", "-- None --")
    current_status = normalize_project_status(rec.get(FIELDS.PROJECT_STATUS) or "published")
    status_opts = "".join(
        f'<option value="{opt}"{" selected" if opt == current_status else ""}>{opt.title()}</option>'
        for opt in ("published", "draft", "archived")
    )
    links_text = format_external_links_text(meta["external_links"])
    action_attr = f' action="{html.escape(action_url)}"' if action_url else ""
    bindings_html = _render_optional_bindings_fields(rec, bindings, documents)
    return (
        f'<form method="post"{action_attr}>' + csrf_input()
        + '<label>Title</label><input type="text" name="project_title" '
        f'value="{html.escape(rec.get(FIELDS.PROJECT_TITLE) or "")}" required>'
        + '<label>Slug</label><input type="text" name="project_slug" '
        f'value="{html.escape(rec.get(FIELDS.PROJECT_SLUG) or "")}">'
        + '<label>Subtitle / Summary</label><input type="text" name="project_sub" '
        f'value="{html.escape(rec.get(FIELDS.PROJECT_SUB) or "")}">'
        + '<label>Era</label><input type="text" name="project_era" '
        f'value="{html.escape(rec.get(FIELDS.PROJECT_ERA) or "105")}">'
        + f'<label>Status</label><select name="project_status">{status_opts}</select>'
        + '<label>Tech Stack (CSV)</label><input type="text" name="project_tech_stack" '
        f'value="{html.escape(rec.get(FIELDS.PROJECT_TECH_STACK) or "")}">'
        + f'<label>Category</label><select name="project_cat_uuid_fk">{cat_opts}</select>'
        + '<label>GitHub URL (Legacy / Sync)</label><input type="url" name="project_github_url" '
        f'value="{html.escape(rec.get(FIELDS.PROJECT_GITHUB_URL) or "")}">'
        + '<label>Demo URL</label><input type="url" name="project_demo_url" '
        f'value="{html.escape(rec.get(FIELDS.PROJECT_DEMO_URL) or "")}">'
        + bindings_html
        + '<label>Overview Content (Markdown)</label><textarea name="overview_md" rows="6">'
        f'{html.escape(meta["overview_md"])}</textarea>'
        + '<label>Labeled External Resource Links (one per line: Label | https://example.com)</label>'
        + '<textarea name="external_links_text" rows="4" placeholder="Documentation | https://example.com/docs">'
        f'{html.escape(links_text)}</textarea>'
        + f'<button class="btn btn-red" type="submit">{html.escape(submit_label)}</button></form>'
    )


def _render_project_media_card(
    rec: Dict[str, Any],
    media_items: List[Dict[str, Any]],
) -> str:
    """Render project media card."""
    record_uuid = rec[FIELDS.RECORD_UUID]
    safe_uuid = html.escape(record_uuid)
    proj_slug = sanitize_slug(rec.get(FIELDS.PROJECT_SLUG), fallback=sanitize_slug(record_uuid))
    slot_opts = "".join(
        f'<option value="{html.escape(slot_key)}">{html.escape(slot_label)}</option>'
        for slot_key, slot_label in PROJECT_MEDIA_SLOTS
    )
    rows: List[str] = []
    for item in media_items:
        fname = item["filename"]
        safe_fname = html.escape(fname)
        slots_label = ", ".join(item.get("slots") or []) or "unbound"
        preview_href = f"/projects/media/{html.escape(proj_slug)}/{safe_fname}"
        rows.append(
            "<tr>"
            f"<td><div class='row-actions'>"
            f"<a class='btn' href='{preview_href}' target='_blank' rel='noopener noreferrer'>View</a>"
            f"<form method='post' action='/projects/{safe_uuid}/media/delete/{safe_fname}'>{csrf_input()}"
            f"<button class='btn btn-danger' type='submit'>Delete</button></form>"
            f"</div></td>"
            f"<td>{safe_fname}</td>"
            f"<td>{html.escape(slots_label)}</td>"
            f"<td>{html.escape(str(item.get('kind') or 'file'))}</td>"
            f"<td>{item.get('size', 0)} B</td>"
            "</tr>"
        )
    table_html = render_scroll_table(
        ["Actions", "Filename", "Bound Slot(s)", "Kind", "Size"],
        "".join(rows),
        empty_message="No project media uploaded yet. Files are stored in this project's isolated media subdirectory.",
    )
    return (
        f'<div class="card"><h2>Project Media Subdirectory (<code>projects/{html.escape(proj_slug)}/media/</code>)</h2>'
        '<p>Stored per project outside the shared Media Library. Bind optional banner, icon, logo, header, '
        'separator, or README file.</p>'
        f'<form method="post" action="/projects/{safe_uuid}/media/upload" enctype="multipart/form-data">{csrf_input()}'
        f'<label>Media Slot</label><select name="slot_key">{slot_opts}</select>'
        + render_server_file_picker(
            "file",
            label="File",
            accept=".png,.jpg,.jpeg,.webp,.gif,.ico,.avif,.md,.txt,.markdown",
            required=True
        ) +
        '<button class="btn btn-red" type="submit">Upload Project Media</button></form>'
        f"{table_html}</div>"
    )


def _render_subpages_card(
    record_uuid: str,
    project_slug: str,
    sub_pages: List[Dict[str, Any]],
    selected_sub_slug: str = "",
) -> str:
    """Render subpages card."""
    safe_uuid = html.escape(record_uuid)
    sub_opts = ['<option value="">-- New Sub-Page --</option>']
    active_sub: Optional[Dict[str, Any]] = None
    rows: List[str] = []
    for sub_item in sub_pages:
        raw_slug = sub_item["slug"]
        safe_slug = html.escape(raw_slug)
        sel = " selected" if raw_slug == selected_sub_slug else ""
        if raw_slug == selected_sub_slug:
            active_sub = sub_item
        sub_opts.append(f'<option value="{safe_slug}"{sel}>{html.escape(sub_item["title"])} ({safe_slug})</option>')
        rows.append(
            "<tr>"
            f"<td><div class='row-actions'>"
            f"<a class='btn' href='{html.escape(_manager_url(record_uuid, raw_slug))}'>Load</a>"
            f"<a class='btn' href='/projects/{safe_uuid}/pages/{safe_slug}/edit'>Edit</a>"
            f"<form method='post' action='/projects/{safe_uuid}/pages/{safe_slug}/delete'>{csrf_input()}"
            f"<button class='btn btn-danger' type='submit'>Delete</button></form>"
            f"</div></td>"
            f"<td>{sub_item['order']}</td>"
            f"<td>{html.escape(sub_item['title'])}</td>"
            f"<td><code>/projects/{html.escape(project_slug)}/{safe_slug}.html</code></td>"
            "</tr>"
        )
    table_html = render_scroll_table(
        ["Actions", "Order", "Title", "Page URL"],
        "".join(rows),
        empty_message="No sub-pages yet. Use the selector below to add a sub-page.",
    )
    form_action = (
        f"/projects/{safe_uuid}/pages/{html.escape(active_sub['slug'])}/edit"
        if active_sub
        else f"/projects/{safe_uuid}/pages/new"
    )
    btn_label = "Save Sub-Page" if active_sub else "Add Sub-Page"
    sub_title_val = active_sub["title"] if active_sub else ""
    sub_slug_val = active_sub["slug"] if active_sub else ""
    sub_order_val = active_sub["order"] if active_sub else len(sub_pages) + 1
    sub_body_val = active_sub["body_md"] if active_sub else ""
    selector_html = (
        '<form class="icms-inline-form" method="get" action="/projects">'
        f'<input type="hidden" name="project_uuid" value="{safe_uuid}">'
        '<label for="subpage_manager_select">Load Sub-Page</label>'
        f'<select id="subpage_manager_select" name="sub_slug">{"".join(sub_opts)}</select>'
        '<button class="btn" type="submit">Load Sub-Page</button></form>'
    )
    editor_html = (
        f'<form method="post" action="{form_action}">{csrf_input()}'
        f'<label>Sub-Page Title</label><input type="text" name="sub_title" value="{html.escape(sub_title_val)}" '
        'required>'
        f'<label>Slug (optional)</label><input type="text" name="sub_slug" value="{html.escape(sub_slug_val)}">'
        f'<label>Tab Order</label><input type="number" name="sub_order" value="{sub_order_val}" min="0" max="9999">'
        f'<label>Content (Markdown)</label><textarea name="sub_body_md" rows="6">{html.escape(sub_body_val)}</textarea>'
        f'<button class="btn btn-red" type="submit">{btn_label}</button></form>'
    )
    return (
        '<div class="card"><h2>Project Sub-Pages (Combo-Box Editor)</h2>'
        f"{selector_html}{editor_html}{table_html}</div>"
    )


def _render_linked_posts_card(linked_posts: List[Dict[str, Any]]) -> str:
    """Render linked posts card."""
    rows: List[str] = []
    for post in linked_posts:
        post_uuid = html.escape(post[FIELDS.RECORD_UUID])
        rows.append(
            "<tr>"
            "<td><div class='row-actions'>"
            f"<a class='btn' href='/editorial/edit/{html.escape(str(post_uuid), quote=True)}'>Edit Post</a></div>"
            "</td>"
            f"<td>{html.escape(post.get(FIELDS.PAGE_TITLE) or '')}</td>"
            f"<td>{html.escape(post.get(FIELDS.PAGE_STATUS) or 'draft')}</td>"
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


def _render_projects_overview_table(
    projects: List[Dict[str, Any]],
    cats_by_uuid: Dict[str, str],
    posts_count_by_proj: Dict[str, int],
    active_project_uuid: str = "",
) -> str:
    """Render Manage tab projects table with Set Active, Edit, and Delete actions."""
    rows_html_parts: List[str] = []
    for project_record in projects:
        rec_uuid = project_record[FIELDS.RECORD_UUID]
        safe_uuid = html.escape(rec_uuid)
        is_active = rec_uuid == active_project_uuid
        active_badge = " <span class='badge'>Active</span>" if is_active else ""
        set_active_form = (
            ""
            if is_active
            else (
                f"<form method='post' action='/projects/active'>{csrf_input()}"
                f"<input type='hidden' name='active_project_uuid' value='{safe_uuid}'>"
                "<button class='btn btn-red' type='submit'>Set Active</button></form>"
            )
        )
        meta = parse_project_meta(project_record.get(FIELDS.PROJECT_SPEC_META_JSON) or "")
        cat_label = cats_by_uuid.get(project_record.get(FIELDS.PROJECT_CAT_UUID_FK) or "", "")
        version_label = (meta.get("bindings") or {}).get("project_version") or ""
        rows_html_parts.append(
            f"<tr><td><div class='row-actions'>"
            f"{set_active_form}"
            f"<a class='btn' href='/projects/edit/{safe_uuid}'>Edit</a>"
            f"<form method='post' action='/projects/delete/{safe_uuid}'>{csrf_input()}"
            f"<button class='btn btn-danger' type='submit'>Delete</button></form>"
            f"</div></td>"
            f"<td>{html.escape(project_record.get(FIELDS.PROJECT_TITLE) or '')}{active_badge}</td>"
            "<td>"
            f"{html.escape(normalize_project_status(project_record.get(FIELDS.PROJECT_STATUS) or 'published'))}"
            "</td>"
            f"<td>{html.escape(version_label)}</td>"
            f"<td>{html.escape(cat_label)}</td>"
            f"<td>{len(meta['sub_pages'])}</td>"
            f"<td>{len(meta['external_links'])}</td>"
            f"<td>{posts_count_by_proj.get(rec_uuid, 0)}</td></tr>"
        )
    return (
        '<div class="card"><h2>Projects</h2>'
        + render_scroll_table(
            ["Actions", "Title", "Status", "Version", "Category", "Sub-Pages", "Links", "Posts"],
            "".join(rows_html_parts),
            empty_message="No projects yet.",
        )
        + "</div>"
    )


def _render_project_album_card(rec: Dict[str, Any], album_images: List[Dict[str, Any]]) -> str:
    """Render the owning project's dedicated album uploader and image list."""
    record_uuid = rec[FIELDS.RECORD_UUID]
    proj_slug = sanitize_slug(rec.get(FIELDS.PROJECT_SLUG), fallback=sanitize_slug(record_uuid))
    rows: List[str] = []
    for img in album_images:
        img_uid = html.escape(str(img.get(FIELDS.RECORD_UUID) or ""), quote=True)
        fname = html.escape(str(img.get(FIELDS.ASSET_FILENAME) or ""))
        cap = html.escape(str(img.get(FIELDS.ASSET_CAPTION) or img.get(FIELDS.ASSET_ORIGINAL_NAME) or fname))
        actions = (
            f'<form class="icms-inline-form" method="post" '
            f'action="/projects/{html.escape(record_uuid, quote=True)}/album/delete/{img_uid}">'
            f'{csrf_input()}<button class="btn btn-danger" type="submit">Delete</button></form>'
        )
        rows.append(f"<tr><td>{actions}</td><td>{cap}</td><td><code>{fname}</code></td></tr>")
    picker = render_server_file_picker(
        field_name="album_image",
        accept=".png,.jpg,.jpeg,.webp,.gif",
        button_label="Choose Album Image",
    )
    upload_form = (
        f'<form method="post" action="/projects/{html.escape(record_uuid, quote=True)}/album/upload">'
        + csrf_input()
        + '<label>Image Caption (optional)</label><input type="text" name="caption" maxlength="200">'
        + f"<label>Select Project Album Image (stored in <code>projects/{html.escape(proj_slug)}/album/</code>)</label>"
        + picker
        + '<button class="btn btn-red icms-mt-12" type="submit">Add to Project Album</button></form>'
    )
    table_html = render_scroll_table(
        ["Actions", "Caption", "Album Path"],
        "".join(rows),
        empty_message="No project album images yet.",
    )
    return (
        f'<div class="card"><h2>Project Album Images</h2>{upload_form}'
        f'<div class="icms-mt-12">{table_html}</div></div>'
    )


def _render_loaded_project_tab(
    crud: EntityCRUDService,
    svc: ProjectService,
    rec: Dict[str, Any],
    active_tab: str,
    selected_sub_slug: str = "",
) -> str:
    """Render a single sub-tab view for the currently loaded project."""
    record_uuid = rec[FIELDS.RECORD_UUID]
    if active_tab == "media":
        return (
            _render_project_media_card(rec, svc.list_project_media(record_uuid))
            + _render_project_album_card(rec, svc.list_project_album_images(record_uuid))
        )
    if active_tab == "subpages":
        meta = parse_project_meta(rec.get(FIELDS.PROJECT_SPEC_META_JSON) or "")
        return _render_subpages_card(
            record_uuid,
            sanitize_slug(rec.get(FIELDS.PROJECT_SLUG), fallback=sanitize_slug(record_uuid)),
            meta["sub_pages"],
            selected_sub_slug=selected_sub_slug,
        )
    if active_tab == "posts":
        return _render_linked_posts_card(svc.list_linked_posts(record_uuid))
    form_html = _render_project_form(
        rec,
        crud.list_records("Category"),
        crud.list_records("DocumentRecord"),
        "Update Project",
        action_url=f"/projects/edit/{record_uuid}",
    )
    gh_sync_html = (
        f'<form class="icms-inline-form--spaced" method="post" action="/projects/github/sync">{csrf_input()}'
        f'<input type="hidden" name="project_uuid" value="{html.escape(record_uuid)}">'
        '<button class="btn" type="submit">Sync GitHub Stats</button></form>'
        if rec.get(FIELDS.PROJECT_GITHUB_URL)
        else ""
    )
    delete_html = (
        f'<form class="icms-inline-form--spaced" method="post" action="/projects/delete/{html.escape(record_uuid)}">'
        f"{csrf_input()}"
        '<button class="btn btn-danger" type="submit">Delete Project</button></form>'
    )
    return (
        f'<div class="card"><h2>Edit Project: {html.escape(rec.get(FIELDS.PROJECT_TITLE) or "")}</h2>'
        f"{form_html}{gh_sync_html}{delete_html}</div>"
    )


def _resolve_projects_tab(raw_tab: str, has_active: bool, has_sub_slug: bool, explicit_uuid: bool = False) -> str:
    """Resolve and validate the active Projects sub-tab key."""
    normalized = "manage" if raw_tab == "all" else raw_tab
    if has_active:
        allowed = {"manage", "edit", "subpages", "media", "posts", "new"}
        if normalized in allowed:
            return normalized
        if has_sub_slug:
            return "subpages"
        return "edit" if explicit_uuid else "manage"
    return "new" if normalized == "new" else "manage"


@bp_portfolio.route("/projects")
def projects_index() -> Any:
    """Handle GET /projects with Manage first tab and active-project scoped tabs."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    svc = ProjectService(paths)
    projects = crud.list_records("ProjectShowcase")
    query_uuid = request.args.get(FIELDS.PROJECT_UUID, "").strip()
    stored_active_uuid = str(crud.get_site_config_map().get("active_project_uuid") or "").strip()
    effective_uuid = query_uuid or stored_active_uuid
    selected_sub_slug = request.args.get("sub_slug", "").strip()
    selected_rec = crud.get_record("ProjectShowcase", effective_uuid) if effective_uuid else None
    raw_tab = request.args.get("tab", "").strip().lower()
    active_tab = _resolve_projects_tab(
        raw_tab,
        selected_rec is not None,
        bool(selected_sub_slug),
        explicit_uuid=bool(query_uuid),
    )

    all_categories = crud.list_records("Category")
    cats_by_uuid = {cat[FIELDS.RECORD_UUID]: cat.get(FIELDS.CAT_NAME) or "" for cat in all_categories}
    posts_count_by_proj: Dict[str, int] = {}
    for page_row in crud.list_records("PageRecord"):
        proj_fk = page_row.get(FIELDS.PAGE_PROJECT_UUID_FK)
        if proj_fk:
            posts_count_by_proj[proj_fk] = posts_count_by_proj.get(proj_fk, 0) + 1

    loaded_id = selected_rec[FIELDS.RECORD_UUID] if selected_rec else ""
    body_parts = [_render_projects_subnav(active_tab, loaded_id)]
    if active_tab == "new":
        create_form = _render_project_form(
            {},
            all_categories,
            crud.list_records("DocumentRecord"),
            "Create Project",
            action_url="/projects/new",
        )
        body_parts.append(f'<div class="card"><h2>New Project</h2>{create_form}</div>')
    elif active_tab == "manage" or not selected_rec:
        body_parts.append(_render_manage_active_project_card(projects, loaded_id))
        body_parts.append(
            _render_projects_overview_table(projects, cats_by_uuid, posts_count_by_proj, active_project_uuid=loaded_id)
        )
    else:
        body_parts.append(
            _render_loaded_project_tab(crud, svc, selected_rec, active_tab, selected_sub_slug=selected_sub_slug)
        )

    flash_msg = request.args.get("msg", "")
    flash_level = request.args.get("level", "info")
    if query_uuid and selected_rec is None and not flash_msg:
        flash_msg = "Selected project was not found."
        flash_level = "err"
    return render_admin_shell(
        "Project Manager",
        "".join(body_parts),
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Projects",
        flash_msg=flash_msg,
        flash_level=flash_level,
    )


@bp_portfolio.route("/projects/active", methods=["POST"])
def projects_set_active() -> Any:
    """Set or clear the active project in SiteConfig (mirrors Authors active pattern)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    chosen_uuid = request.form.get("active_project_uuid", "").strip()
    if chosen_uuid:
        proj_rec = crud.get_record("ProjectShowcase", chosen_uuid)
        if not proj_rec:
            return redirect_with_flash("/projects?tab=manage", "Selected project not found.", "err")
        crud.set_site_configs({"active_project_uuid": chosen_uuid}, group="portfolio")
        label = str(proj_rec.get(FIELDS.PROJECT_TITLE) or chosen_uuid)
        return redirect_with_flash("/projects?tab=manage", f"Set active project to '{label}'.")
    crud.set_site_configs({"active_project_uuid": ""}, group="portfolio")
    return redirect_with_flash("/projects?tab=manage", "Cleared active project.")


@bp_portfolio.route("/projects/new", methods=["GET", "POST"])
def projects_new() -> Any:
    """Handle GET/POST /projects/new (projects new)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    svc = ProjectService(paths)
    if request.method == "POST":
        try:
            created = svc.create_project(
                title=request.form.get(FIELDS.PROJECT_TITLE, ""),
                slug=request.form.get(FIELDS.PROJECT_SLUG, ""),
                subtitle=request.form.get(FIELDS.PROJECT_SUB, ""),
                era=request.form.get(FIELDS.PROJECT_ERA, "105"),
                tech_stack=request.form.get(FIELDS.PROJECT_TECH_STACK, ""),
                cat_uuid_fk=request.form.get(FIELDS.PROJECT_CAT_UUID_FK) or None,
                featured_asset_fk=request.form.get(FIELDS.PROJECT_FEATURED_ASSET_FK) or None,
                github_url=request.form.get(FIELDS.PROJECT_GITHUB_URL, ""),
                demo_url=request.form.get(FIELDS.PROJECT_DEMO_URL, ""),
                overview_md=request.form.get("overview_md", ""),
                external_links=parse_external_links_text(request.form.get("external_links_text", "")),
                bindings=_extract_bindings_from_form(request.form),
                project_status=request.form.get(FIELDS.PROJECT_STATUS, "published"),
            )
            crud.set_site_configs({"active_project_uuid": created[FIELDS.RECORD_UUID]}, group="portfolio")
            return redirect_with_flash(_manager_url(created[FIELDS.RECORD_UUID], tab="edit"), "Project created.")
        except ValueError as exc:
            return redirect_with_flash("/projects/new", str(exc), "err")

    active_uuid = str(crud.get_site_config_map().get("active_project_uuid") or "").strip()
    if active_uuid and not crud.get_record("ProjectShowcase", active_uuid):
        active_uuid = ""
    form_html = _render_project_form(
        {},
        crud.list_records("Category"),
        crud.list_records("DocumentRecord"),
        "Create Project",
    )
    body = _render_projects_subnav("new", active_uuid) + f'<div class="card"><h2>New Project Hub</h2>{form_html}</div>'
    return render_admin_shell(
        "New Project",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Projects / New",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_portfolio.route("/projects/edit/<record_uuid>", methods=["GET", "POST"])
def projects_edit(record_uuid: str) -> Any:
    """Handle GET/POST /projects/edit/<record_uuid> (projects edit)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    svc = ProjectService(paths)
    rec = crud.get_record("ProjectShowcase", record_uuid)
    if not rec:
        return redirect_with_flash("/projects?tab=manage", "Project not found.", "err")

    if request.method == "POST":
        try:
            svc.update_project(
                project_uuid=record_uuid,
                title=request.form.get(FIELDS.PROJECT_TITLE, ""),
                slug=request.form.get(FIELDS.PROJECT_SLUG, ""),
                subtitle=request.form.get(FIELDS.PROJECT_SUB, ""),
                era=request.form.get(FIELDS.PROJECT_ERA, "105"),
                tech_stack=request.form.get(FIELDS.PROJECT_TECH_STACK, ""),
                cat_uuid_fk=request.form.get(FIELDS.PROJECT_CAT_UUID_FK) or None,
                featured_asset_fk=request.form.get(FIELDS.PROJECT_FEATURED_ASSET_FK) or None,
                github_url=request.form.get(FIELDS.PROJECT_GITHUB_URL, ""),
                demo_url=request.form.get(FIELDS.PROJECT_DEMO_URL, ""),
                overview_md=request.form.get("overview_md", ""),
                external_links=parse_external_links_text(request.form.get("external_links_text", "")),
                bindings=_extract_bindings_from_form(request.form),
                project_status=request.form.get(FIELDS.PROJECT_STATUS),
            )
            return redirect_with_flash(_manager_url(record_uuid, tab="edit"), "Project updated.")
        except ValueError as exc:
            return redirect_with_flash(_manager_url(record_uuid, tab="edit"), str(exc), "err")

    crud.set_site_configs({"active_project_uuid": record_uuid}, group="portfolio")
    body = _render_projects_subnav("edit", record_uuid) + _render_loaded_project_tab(crud, svc, rec, "edit")
    return render_admin_shell(
        "Edit Project",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Projects / Edit",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_portfolio.route("/projects/delete/<record_uuid>", methods=["POST"])
def projects_delete(record_uuid: str) -> Any:
    """Handle POST /projects/delete/<record_uuid> (projects delete)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    deleted = ProjectService(paths).delete_project(record_uuid)
    if not deleted:
        return redirect_with_flash("/projects?tab=manage", "Project not found.", "err")
    if str(crud.get_site_config_map().get("active_project_uuid") or "").strip() == record_uuid:
        crud.set_site_configs({"active_project_uuid": ""}, group="portfolio")
    return redirect_with_flash("/projects", "Project deleted.")


_MAX_PROJECT_IMAGE_UPLOAD_BYTES = 10 * 1024 * 1024
_INLINE_PROJECT_MEDIA_EXTENSIONS = ALLOWED_RASTER_EXTENSIONS | {".md", ".txt", ".markdown"}


@bp_portfolio.route("/projects/<record_uuid>/media/upload", methods=["POST"])
def projects_media_upload(record_uuid: str) -> Any:
    """Handle POST /projects/<record_uuid>/media/upload (projects media upload)."""
    paths = current_app.config["CMS_PATHS"]
    svc = ProjectService(paths)
    slot_key = request.form.get(FIELDS.SLOT_KEY, "").strip()
    read_limit = MAX_BODY_CHARS if slot_key.lower() == "project_readme_file" else _MAX_PROJECT_IMAGE_UPLOAD_BYTES
    try:
        picked = extract_single_upload(paths, "file", max_bytes=read_limit)
        if not picked:
            return redirect_with_flash(_manager_url(record_uuid, tab="media"), "Please select a file to upload.", "err")
        picked_name, raw_bytes = picked
        res = svc.upload_project_media(
            project_uuid=record_uuid,
            slot_key=slot_key,
            original_name=picked_name,
            raw_bytes=raw_bytes,
        )
        return redirect_with_flash(
            _manager_url(record_uuid, tab="media"),
            f"Uploaded {res['filename']} to {res['slot']}.",
        )
    except ValueError as exc:
        return redirect_with_flash(_manager_url(record_uuid), str(exc), "err")


@bp_portfolio.route("/projects/<record_uuid>/media/delete/<filename>", methods=["POST"])
def projects_media_delete(record_uuid: str, filename: str) -> Any:
    """Handle POST /projects/<record_uuid>/media/delete/<filename> (projects media delete)."""
    paths = current_app.config["CMS_PATHS"]
    deleted = ProjectService(paths).delete_project_media(record_uuid, filename)
    if not deleted:
        return redirect_with_flash(_manager_url(record_uuid, tab="media"), "Project media file not found.", "err")
    return redirect_with_flash(_manager_url(record_uuid, tab="media"), "Project media deleted.")


@bp_portfolio.route("/projects/media/<project_slug>/<filename>")
def projects_media_serve(project_slug: str, filename: str) -> Any:
    """Handle GET /projects/media/<project_slug>/<filename> (projects media serve)."""
    paths = current_app.config["CMS_PATHS"]
    clean_slug = sanitize_slug(project_slug, fallback="")
    clean_name = Path(str(filename or "")).name
    if not clean_slug or not clean_name or clean_name != filename:
        abort(404)
    try:
        media_dir = paths.project_media_dir(clean_slug)
        target = paths.resolve_confined(clean_name, media_dir)
    except ValueError:
        abort(404)
    if not target.is_file() or target.is_symlink():
        abort(404)
    ext = target.suffix.lower()
    mime_override = "text/plain; charset=utf-8" if ext in {".md", ".txt", ".markdown"} else None
    force_download = ext not in _INLINE_PROJECT_MEDIA_EXTENSIONS
    resp = send_file(target, mimetype=mime_override, as_attachment=force_download)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Content-Security-Policy"] = "sandbox"
    resp.headers["Cache-Control"] = "no-store"
    return resp


@bp_portfolio.route("/projects/<record_uuid>/pages/new", methods=["GET", "POST"])
def projects_subpage_new(record_uuid: str) -> Any:
    """Handle GET/POST /projects/<record_uuid>/pages/new (projects subpage new)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    svc = ProjectService(paths)
    proj = crud.get_record("ProjectShowcase", record_uuid)
    if not proj:
        return redirect_with_flash("/projects", "Project not found.", "err")

    if request.method == "POST":
        try:
            saved = svc.upsert_sub_page(
                project_uuid=record_uuid,
                title=request.form.get("sub_title", ""),
                sub_slug=request.form.get("sub_slug", ""),
                order=request.form.get("sub_order"),
                body_md=request.form.get("sub_body_md", ""),
            )
            return redirect_with_flash(_manager_url(record_uuid, saved["slug"]), "Sub-page added.")
        except ValueError as exc:
            return redirect_with_flash(f"/projects/{record_uuid}/pages/new", str(exc), "err")

    body = (
        f'<div class="card"><h2>Add Sub-Page to {html.escape(proj.get(FIELDS.PROJECT_TITLE) or "")}</h2>'
        '<form method="post">' + csrf_input()
        + '<label>Sub-Page Title</label><input type="text" name="sub_title" required>'
        + '<label>Slug (optional)</label><input type="text" name="sub_slug">'
        + '<label>Tab Order</label><input type="number" name="sub_order" value="1" min="0" max="9999">'
        + '<label>Content (Markdown)</label><textarea name="sub_body_md" rows="10"></textarea>'
        + '<button class="btn btn-red" type="submit">Add Sub-Page</button>'
        + f' <a class="btn" href="{html.escape(_manager_url(record_uuid))}">Back to Project</a></form></div>'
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
def projects_subpage_edit(record_uuid: str, sub_slug: str) -> Any:
    """Handle GET/POST /projects/<record_uuid>/pages/<sub_slug>/edit (projects subpage edit)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    svc = ProjectService(paths)
    proj = crud.get_record("ProjectShowcase", record_uuid)
    if not proj:
        return redirect_with_flash("/projects", "Project not found.", "err")
    sub_page = svc.get_sub_page(record_uuid, sub_slug)
    if not sub_page:
        return redirect_with_flash(_manager_url(record_uuid), "Sub-page not found.", "err")

    if request.method == "POST":
        try:
            saved = svc.upsert_sub_page(
                project_uuid=record_uuid,
                title=request.form.get("sub_title", ""),
                sub_slug=request.form.get("sub_slug", ""),
                order=request.form.get("sub_order"),
                body_md=request.form.get("sub_body_md", ""),
                original_slug=sub_page["slug"],
            )
            return redirect_with_flash(_manager_url(record_uuid, saved["slug"]), "Sub-page updated.")
        except ValueError as exc:
            return redirect_with_flash(f"/projects/{record_uuid}/pages/{sub_page['slug']}/edit", str(exc), "err")

    body = (
        f'<div class="card"><h2>Edit Sub-Page ({html.escape(proj.get(FIELDS.PROJECT_TITLE) or "")})</h2>'
        '<form method="post">' + csrf_input()
        + f'<label>Sub-Page Title</label><input type="text" name="sub_title" value="{html.escape(sub_page["title"])}" '
        'required>'
        + f'<label>Slug</label><input type="text" name="sub_slug" value="{html.escape(sub_page["slug"])}">'
        + f'<label>Tab Order</label><input type="number" name="sub_order" value="{sub_page["order"]}" '
        'min="0" max="9999">'
        + '<label>Content (Markdown)</label><textarea name="sub_body_md" rows="10">'
        f'{html.escape(sub_page["body_md"])}</textarea>'
        + '<button class="btn btn-red" type="submit">Save Sub-Page</button>'
        + f' <a class="btn" href="{html.escape(_manager_url(record_uuid))}">Back to Project</a></form></div>'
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
def projects_subpage_delete(record_uuid: str, sub_slug: str) -> Any:
    """Handle POST /projects/<record_uuid>/pages/<sub_slug>/delete (projects subpage delete)."""
    paths = current_app.config["CMS_PATHS"]
    deleted = ProjectService(paths).delete_sub_page(record_uuid, sub_slug)
    if not deleted:
        return redirect_with_flash(_manager_url(record_uuid), "Sub-page not found.", "err")
    return redirect_with_flash(_manager_url(record_uuid, tab="subpages"), "Sub-page deleted.")


@bp_portfolio.route("/projects/github/sync", methods=["POST"])
def projects_github_sync() -> Any:
    """Handle POST /projects/github/sync (projects github sync)."""
    paths = current_app.config["CMS_PATHS"]
    proj_uuid = request.form.get(FIELDS.PROJECT_UUID, "").strip()
    res = GitHubPortfolioService(paths).sync_project_stats(proj_uuid)
    if wants_html_response():
        target = _manager_url(proj_uuid) if proj_uuid else "/projects"
        if res.get("ok"):
            return redirect_with_flash(target, "GitHub stats synced.")
        return redirect_with_flash(target, str(res.get("error") or "GitHub sync failed."), "err")
    return jsonify(res), (200 if res.get("ok") else 400)


@bp_portfolio.route("/projects/github/import", methods=["POST"])
def projects_github_import() -> Any:
    """Handle POST /projects/github/import (projects github import)."""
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


@bp_portfolio.route("/projects/<record_uuid>/album/upload", methods=["POST"])
def projects_album_upload(record_uuid: str) -> Any:
    """Handle POST /projects/<record_uuid>/album/upload for the owning project's album."""
    paths = current_app.config["CMS_PATHS"]
    svc = ProjectService(paths)
    try:
        picked = extract_single_upload(paths, "album_image", max_bytes=_MAX_PROJECT_IMAGE_UPLOAD_BYTES)
        if not picked:
            return redirect_with_flash(_manager_url(record_uuid, tab="media"), "Please select an image file.", "err")
        picked_name, raw_bytes = picked
        caption = request.form.get("caption", "").strip()[:200]
        added = svc.upload_project_album_image(
            project_uuid=record_uuid,
            original_name=picked_name,
            raw_bytes=raw_bytes,
            caption=caption or picked_name,
        )
        return redirect_with_flash(
            _manager_url(record_uuid, tab="media"),
            f"Added {added.get(FIELDS.ASSET_FILENAME, picked_name)} to project album.",
        )
    except ValueError as exc:
        return redirect_with_flash(_manager_url(record_uuid, tab="media"), str(exc), "err")


@bp_portfolio.route("/projects/<record_uuid>/album/delete/<asset_uuid>", methods=["POST"])
def projects_album_delete(record_uuid: str, asset_uuid: str) -> Any:
    """Handle POST /projects/<record_uuid>/album/delete/<asset_uuid>."""
    paths = current_app.config["CMS_PATHS"]
    deleted = ProjectService(paths).delete_project_album_image(record_uuid, asset_uuid)
    if not deleted:
        return redirect_with_flash(_manager_url(record_uuid, tab="media"), "Album image not found.", "err")
    return redirect_with_flash(_manager_url(record_uuid, tab="media"), "Removed image from project album.")

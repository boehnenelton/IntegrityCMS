"""
Tier 5 Blueprint: Advanced Editorial, Page & Category Management Workspace.
Routes:
- /editorial (search, status/type/category filters, quick status toggle, duplicate, preview, delete)
- /editorial/new, /editorial/edit/<uuid>, /editorial/delete/<uuid>
- /editorial/status/<uuid>, /editorial/duplicate/<uuid>, /editorial/preview/<uuid>
- /editorial/api/md2html
- /editorial/categories (hierarchical tree, full metadata, active toggle, edit with cycle guard, safe delete)
- /editorial/categories/edit/<uuid>, /editorial/categories/toggle/<uuid>, /editorial/categories/delete/<uuid>
- /editorial/authors
"""

from __future__ import annotations

import html
import logging
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

from flask import Blueprint, current_app, jsonify, redirect, request

from src.domain.dom_security import safe_int, sanitize_html, sanitize_slug
from src.infra.inf_web_shell import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_entity_crud import EntityCRUDService, markdown_to_html, slugify
from src.services.svc_lifecycle import get_dashboard_summary

LOGGER = logging.getLogger(__name__)
bp_editorial = Blueprint("bp_editorial", __name__)

PAGE_STATUS_OPTIONS = ("published", "draft", "review", "archived")
PAGE_TYPE_OPTIONS = ("blog", "page", "article")
PAGE_TEMPLATE_OPTIONS = (
    ("scaffold_blog_post.html", "Blog Post / Article"),
    ("scaffold_content_page.html", "Standalone Content Page"),
    ("scaffold_document.html", "Technical Document"),
)
CATEGORY_ARCHETYPE_OPTIONS = ("editorial", "documentation", "portfolio", "video_hub")


def _redirect_with_flash(target_url: str, message_text: str, flash_level: str = "info"):
    query_string = urlencode({"msg": message_text, "level": flash_level})
    return redirect(f"{target_url}?{query_string}")


def _build_category_tree_rows(category_records: List[Dict[str, Any]]) -> List[Tuple[Dict[str, Any], int]]:
    """Return categories sorted by cat_order and parent hierarchy with nesting depth."""
    sorted_categories = sorted(
        category_records,
        key=lambda category_item: (safe_int(category_item.get("cat_order"), 0), (category_item.get("cat_name") or "").lower()),
    )
    children_by_parent: Dict[Optional[str], List[Dict[str, Any]]] = {}
    known_uuids = {category_item["record_uuid"] for category_item in sorted_categories}
    for category_item in sorted_categories:
        parent_uuid = category_item.get("cat_parent_uuid_fk")
        normalized_parent = parent_uuid if parent_uuid in known_uuids else None
        children_by_parent.setdefault(normalized_parent, []).append(category_item)

    ordered_rows: List[Tuple[Dict[str, Any], int]] = []
    visited_uuids: set[str] = set()

    def _walk_branch(parent_key: Optional[str], current_depth: int) -> None:
        for branch_item in children_by_parent.get(parent_key, []):
            item_uuid = branch_item["record_uuid"]
            if item_uuid in visited_uuids:
                continue
            visited_uuids.add(item_uuid)
            ordered_rows.append((branch_item, current_depth))
            _walk_branch(item_uuid, current_depth + 1)

    _walk_branch(None, 0)
    for orphan_item in sorted_categories:
        if orphan_item["record_uuid"] not in visited_uuids:
            ordered_rows.append((orphan_item, 0))
    return ordered_rows


def _category_would_cycle(
    category_records: List[Dict[str, Any]],
    target_uuid: str,
    proposed_parent_uuid: Optional[str],
) -> bool:
    """Detect whether setting proposed_parent_uuid on target_uuid introduces a parent cycle."""
    if not proposed_parent_uuid:
        return False
    if proposed_parent_uuid == target_uuid:
        return True
    parent_lookup = {
        category_item["record_uuid"]: category_item.get("cat_parent_uuid_fk")
        for category_item in category_records
    }
    cursor_uuid: Optional[str] = proposed_parent_uuid
    seen_uuids: set[str] = set()
    while cursor_uuid and cursor_uuid not in seen_uuids:
        if cursor_uuid == target_uuid:
            return True
        seen_uuids.add(cursor_uuid)
        cursor_uuid = parent_lookup.get(cursor_uuid)
    return False


def _render_category_options(
    category_records: List[Dict[str, Any]],
    selected_uuid: Optional[str] = None,
    exclude_uuid: Optional[str] = None,
) -> str:
    option_parts: List[str] = []
    for category_item, branch_depth in _build_category_tree_rows(category_records):
        item_uuid = category_item["record_uuid"]
        if exclude_uuid and item_uuid == exclude_uuid:
            continue
        indent_prefix = "-- " * branch_depth
        selected_attr = " selected" if selected_uuid and item_uuid == selected_uuid else ""
        label_text = html.escape(f"{indent_prefix}{category_item.get('cat_name') or ''}")
        option_parts.append(f'<option value="{html.escape(item_uuid)}"{selected_attr}>{label_text}</option>')
    return "".join(option_parts)


def _render_select_options(
    option_pairs: List[Tuple[str, str]],
    selected_value: Optional[str] = None,
) -> str:
    rendered_parts: List[str] = []
    for option_value, option_label in option_pairs:
        selected_attr = " selected" if selected_value and option_value == selected_value else ""
        rendered_parts.append(
            f'<option value="{html.escape(option_value)}"{selected_attr}>{html.escape(option_label)}</option>'
        )
    return "".join(rendered_parts)


def _render_page_form(
    crud_service: EntityCRUDService,
    heading_text: str,
    submit_label: str,
    page_record: Optional[Dict[str, Any]] = None,
    body_markdown_text: str = "",
) -> str:
    current_page = page_record or {}
    category_options = _render_category_options(
        crud_service.list_records("Category"),
        selected_uuid=current_page.get("page_cat_uuid_fk"),
    )
    author_options = _render_select_options(
        [
            (author_item["record_uuid"], author_item.get("author_display_name") or author_item["record_uuid"])
            for author_item in crud_service.list_records("AuthorProfile")
        ],
        selected_value=current_page.get("page_author_uuid_fk"),
    )
    asset_options = _render_select_options(
        [
            (asset_item["record_uuid"], asset_item.get("asset_filename") or asset_item["record_uuid"])
            for asset_item in crud_service.list_records("MediaAsset")
        ],
        selected_value=current_page.get("page_featured_asset_fk"),
    )
    project_options = _render_select_options(
        [
            (project_item["record_uuid"], project_item.get("project_title") or project_item["record_uuid"])
            for project_item in crud_service.list_records("ProjectShowcase")
        ],
        selected_value=current_page.get("page_project_uuid_fk"),
    )
    type_options = _render_select_options(
        [(type_value, type_value) for type_value in PAGE_TYPE_OPTIONS],
        selected_value=current_page.get("page_type") or "blog",
    )
    status_options = _render_select_options(
        [(status_value, status_value) for status_value in PAGE_STATUS_OPTIONS],
        selected_value=current_page.get("page_status") or "published",
    )
    template_options = _render_select_options(
        list(PAGE_TEMPLATE_OPTIONS),
        selected_value=current_page.get("page_template_key") or "scaffold_blog_post.html",
    )
    return (
        f'<div class="card"><h2>{html.escape(heading_text)}</h2><form method="post">{csrf_input()}'
        f'<label>Title</label><input type="text" name="page_title" value="{html.escape(current_page.get("page_title") or "")}" required>'
        f'<label>Slug</label><input type="text" name="page_slug" value="{html.escape(current_page.get("page_slug") or "")}">'
        '<div style="display:flex;flex-wrap:wrap;gap:10px;">'
        f'<div style="flex:1 1 150px;min-width:0;max-width:100%;"><label>Type</label><select name="page_type">{type_options}</select></div>'
        f'<div style="flex:1 1 150px;min-width:0;max-width:100%;"><label>Status</label><select name="page_status">{status_options}</select></div>'
        f'<div style="flex:1 1 180px;min-width:0;max-width:100%;"><label>Template</label><select name="page_template_key">{template_options}</select></div>'
        "</div>"
        '<div style="display:flex;flex-wrap:wrap;gap:10px;">'
        f'<div style="flex:1 1 180px;min-width:0;max-width:100%;"><label>Category</label><select name="page_cat_uuid_fk"><option value="">None</option>{category_options}</select></div>'
        f'<div style="flex:1 1 180px;min-width:0;max-width:100%;"><label>Author</label><select name="page_author_uuid_fk"><option value="">None</option>{author_options}</select></div>'
        "</div>"
        '<div style="display:flex;flex-wrap:wrap;gap:10px;">'
        f'<div style="flex:1 1 180px;min-width:0;max-width:100%;"><label>Featured Asset</label><select name="page_featured_asset_fk"><option value="">None</option>{asset_options}</select></div>'
        f'<div style="flex:1 1 180px;min-width:0;max-width:100%;"><label>Linked Project</label><select name="page_project_uuid_fk"><option value="">None</option>{project_options}</select></div>'
        "</div>"
        f'<label>Excerpt</label><input type="text" name="page_excerpt" value="{html.escape(current_page.get("page_excerpt") or "")}">'
        f'<label>Markdown Body</label><textarea name="body_markdown">{html.escape(body_markdown_text)}</textarea>'
        '<div style="display:flex;flex-wrap:wrap;gap:8px;">'
        f'<button class="btn btn-red" type="submit">{html.escape(submit_label)}</button>'
        '<a class="btn" href="/editorial">Cancel</a></div></form></div>'
    )


def _filter_page_records(
    page_records: List[Dict[str, Any]],
    search_query: str,
    category_filter: str,
    type_filter: str,
    status_filter: str,
) -> List[Dict[str, Any]]:
    normalized_query = search_query.strip().lower()
    matched_pages: List[Dict[str, Any]] = []
    for page_record in page_records:
        if status_filter and (page_record.get("page_status") or "draft") != status_filter:
            continue
        if type_filter and (page_record.get("page_type") or "blog") != type_filter:
            continue
        if category_filter and (page_record.get("page_cat_uuid_fk") or "") != category_filter:
            continue
        if normalized_query:
            searchable_blob = " ".join(
                [
                    str(page_record.get("page_title") or ""),
                    str(page_record.get("page_slug") or ""),
                    str(page_record.get("page_excerpt") or ""),
                ]
            ).lower()
            if normalized_query not in searchable_blob:
                continue
        matched_pages.append(page_record)
    return matched_pages


def _build_editorial_status_tabs(all_pages: List[Dict[str, Any]], status_filter: str) -> str:
    tabs = [f'<a class="btn{" btn-red" if not status_filter else ""}" href="/editorial">All ({len(all_pages)})</a>']
    for status_name in PAGE_STATUS_OPTIONS:
        status_count = sum(1 for page_entry in all_pages if (page_entry.get("page_status") or "draft") == status_name)
        active_cls = " btn-red" if status_filter == status_name else ""
        tabs.append(
            f'<a class="btn{active_cls}" href="/editorial?status={html.escape(status_name)}">'
            f"{html.escape(status_name.title())} ({status_count})</a>"
        )
    return "".join(tabs)


def _build_editorial_table_rows(filtered_pages: List[Dict[str, Any]], category_name_map: Dict[str, str]) -> str:
    table_rows: List[str] = []
    for page_record in filtered_pages:
        record_uuid = html.escape(page_record["record_uuid"])
        current_status = page_record.get("page_status") or "draft"
        toggle_label = "Set Draft" if current_status == "published" else "Publish"
        category_label = html.escape(category_name_map.get(page_record.get("page_cat_uuid_fk") or "", "None"))
        updated_label = html.escape(str(page_record.get("page_updated_at") or page_record.get("page_created_at") or "")[:10])
        table_rows.append(
            f"<tr><td><div class='row-actions'>"
            f"<a class='btn' href='/editorial/edit/{record_uuid}'>Edit</a>"
            f"<a class='btn' href='/editorial/preview/{record_uuid}'>Preview</a>"
            f"<form method='post' action='/editorial/status/{record_uuid}' style='display:inline;margin:0;'>{csrf_input()}"
            f"<button class='btn' type='submit'>{toggle_label}</button></form>"
            f"<form method='post' action='/editorial/duplicate/{record_uuid}' style='display:inline;margin:0;'>{csrf_input()}"
            f"<button class='btn' type='submit'>Duplicate</button></form>"
            f"<form method='post' action='/editorial/delete/{record_uuid}' style='display:inline;margin:0;'>{csrf_input()}"
            f"<button class='btn' type='submit'>Delete</button></form></div></td>"
            f"<td><strong>{html.escape(page_record.get('page_title') or '')}</strong><br>"
            f"<span style='color:var(--muted);font-size:11px;'>/{html.escape(page_record.get('page_slug') or '')}</span></td>"
            f"<td>{category_label}</td>"
            f"<td>{html.escape(page_record.get('page_type') or 'blog')}</td>"
            f"<td><span class='chip'>{html.escape(current_status)}</span></td>"
            f"<td>{updated_label}</td></tr>"
        )
    return "".join(table_rows)


@bp_editorial.route("/editorial")
def editorial_index():
    cms_paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(cms_paths)
    all_pages = crud_service.list_records("PageRecord")
    all_categories = crud_service.list_records("Category")
    category_name_map = {
        category_item["record_uuid"]: (category_item.get("cat_name") or "Uncategorized")
        for category_item in all_categories
    }

    search_query = request.args.get("q", "").strip()
    category_filter = request.args.get("category", "").strip()
    type_filter = request.args.get("type", "").strip()
    status_filter = request.args.get("status", "").strip()
    filtered_pages = _filter_page_records(all_pages, search_query, category_filter, type_filter, status_filter)

    status_tabs_html = _build_editorial_status_tabs(all_pages, status_filter)
    rows_html = _build_editorial_table_rows(filtered_pages, category_name_map)
    table_html = render_scroll_table(
        ["Actions", "Title", "Category", "Type", "Status", "Updated"], rows_html, empty_message="No matching pages."
    )

    category_options = _render_category_options(all_categories, selected_uuid=category_filter)
    type_options = _render_select_options(
        [(type_option, type_option) for type_option in PAGE_TYPE_OPTIONS], selected_value=type_filter
    )
    status_options = _render_select_options(
        [(status_option, status_option) for status_option in PAGE_STATUS_OPTIONS], selected_value=status_filter
    )

    body_html = (
        '<div class="card"><div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:12px;">'
        '<a class="btn btn-red" href="/editorial/new">New Post / Page</a>'
        '<a class="btn" href="/editorial/categories">Categories</a>'
        '<a class="btn" href="/editorial/authors">Authors</a></div>'
        f'<div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:12px;">{status_tabs_html}</div>'
        '<form method="get" action="/editorial" style="display:flex;flex-wrap:wrap;gap:8px;align-items:flex-end;margin-bottom:12px;">'
        f'<div style="flex:1 1 160px;min-width:0;max-width:100%;"><label>Search</label><input type="text" name="q" value="{html.escape(search_query)}" placeholder="Title or slug..."></div>'
        f'<div style="flex:1 1 140px;min-width:0;max-width:100%;"><label>Category</label><select name="category"><option value="">All Categories</option>{category_options}</select></div>'
        f'<div style="flex:1 1 110px;min-width:0;max-width:100%;"><label>Type</label><select name="type"><option value="">All Types</option>{type_options}</select></div>'
        f'<div style="flex:1 1 110px;min-width:0;max-width:100%;"><label>Status</label><select name="status"><option value="">All Status</option>{status_options}</select></div>'
        '<div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px;"><button class="btn btn-red" type="submit">Filter</button>'
        '<a class="btn" href="/editorial">Reset</a></div></form>'
        f"{table_html}</div>"
    )
    return render_admin_shell(
        "Editorial",
        body_html,
        get_dashboard_summary(cms_paths),
        breadcrumb="Dashboard / Editorial",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_editorial.route("/editorial/new", methods=["GET", "POST"])
def editorial_new():
    cms_paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(cms_paths)
    if request.method == "POST":
        page_title = request.form.get("page_title", "").strip()
        page_slug = request.form.get("page_slug", "").strip() or slugify(page_title)
        crud_service.create_record(
            "PageRecord",
            {
                "page_slug": page_slug,
                "page_title": page_title,
                "page_type": request.form.get("page_type", "blog"),
                "page_cat_uuid_fk": request.form.get("page_cat_uuid_fk") or None,
                "page_author_uuid_fk": request.form.get("page_author_uuid_fk") or None,
                "page_featured_asset_fk": request.form.get("page_featured_asset_fk") or None,
                "page_project_uuid_fk": request.form.get("page_project_uuid_fk") or None,
                "page_template_key": request.form.get("page_template_key", "scaffold_blog_post.html"),
                "page_excerpt": request.form.get("page_excerpt", ""),
                "page_topical_links_json": "[]",
                "page_featured_diagram_fk": request.form.get("page_featured_diagram_fk", ""),
                "page_status": request.form.get("page_status", "published"),
            },
            body_markdown=request.form.get("body_markdown", ""),
        )
        return _redirect_with_flash("/editorial", f"Created page: {page_title}")

    body_html = _render_page_form(crud_service, "New Editorial Entry", "Save Page")
    return render_admin_shell("New Editorial Entry", body_html, get_dashboard_summary(cms_paths), breadcrumb="Dashboard / Editorial / New")


@bp_editorial.route("/editorial/edit/<record_uuid>", methods=["GET", "POST"])
def editorial_edit(record_uuid: str):
    cms_paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(cms_paths)
    if request.method == "POST":
        page_title = request.form.get("page_title", "").strip()
        page_slug = request.form.get("page_slug", "").strip() or slugify(page_title)
        crud_service.update_record(
            "PageRecord",
            record_uuid,
            {
                "page_title": page_title,
                "page_slug": page_slug,
                "page_type": request.form.get("page_type", "blog"),
                "page_cat_uuid_fk": request.form.get("page_cat_uuid_fk") or None,
                "page_author_uuid_fk": request.form.get("page_author_uuid_fk") or None,
                "page_featured_asset_fk": request.form.get("page_featured_asset_fk") or None,
                "page_project_uuid_fk": request.form.get("page_project_uuid_fk") or None,
                "page_template_key": request.form.get("page_template_key", "scaffold_blog_post.html"),
                "page_status": request.form.get("page_status", "published"),
                "page_excerpt": request.form.get("page_excerpt", ""),
            },
            body_markdown=request.form.get("body_markdown", ""),
        )
        return _redirect_with_flash("/editorial", f"Updated page: {page_title}")

    existing_page = crud_service.get_record("PageRecord", record_uuid) or {}
    body_document = crud_service.read_body(record_uuid)
    body_html = _render_page_form(
        crud_service,
        "Edit Editorial Entry",
        "Update Page",
        page_record=existing_page,
        body_markdown_text=body_document.get("body_markdown") or "",
    )
    return render_admin_shell("Edit Entry", body_html, get_dashboard_summary(cms_paths), breadcrumb="Dashboard / Editorial / Edit")


@bp_editorial.route("/editorial/status/<record_uuid>", methods=["POST"])
def editorial_toggle_status(record_uuid: str):
    cms_paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(cms_paths)
    existing_page = crud_service.get_record("PageRecord", record_uuid)
    if existing_page:
        next_status = "draft" if (existing_page.get("page_status") or "draft") == "published" else "published"
        crud_service.update_record("PageRecord", record_uuid, {"page_status": next_status})
        return _redirect_with_flash("/editorial", f"Page status set to {next_status}.")
    return _redirect_with_flash("/editorial", "Page record not found.", "err")


@bp_editorial.route("/editorial/duplicate/<record_uuid>", methods=["POST"])
def editorial_duplicate(record_uuid: str):
    cms_paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(cms_paths)
    source_page = crud_service.get_record("PageRecord", record_uuid)
    if not source_page:
        return _redirect_with_flash("/editorial", "Source page not found.", "err")

    source_body = crud_service.read_body(record_uuid)
    copy_title = f"{source_page.get('page_title') or 'Untitled'} (Copy)"
    copy_slug = sanitize_slug(f"{source_page.get('page_slug') or 'page'}-copy")
    crud_service.create_record(
        "PageRecord",
        {
            "page_slug": copy_slug,
            "page_title": copy_title,
            "page_type": source_page.get("page_type") or "blog",
            "page_cat_uuid_fk": source_page.get("page_cat_uuid_fk"),
            "page_author_uuid_fk": source_page.get("page_author_uuid_fk"),
            "page_featured_asset_fk": source_page.get("page_featured_asset_fk"),
            "page_project_uuid_fk": source_page.get("page_project_uuid_fk"),
            "page_template_key": source_page.get("page_template_key") or "scaffold_blog_post.html",
            "page_excerpt": source_page.get("page_excerpt") or "",
            "page_topical_links_json": source_page.get("page_topical_links_json") or "[]",
            "page_featured_diagram_fk": source_page.get("page_featured_diagram_fk") or "",
            "page_status": "draft",
        },
        body_markdown=source_body.get("body_markdown") or "",
    )
    return _redirect_with_flash("/editorial", f"Duplicated as draft: {copy_title}")


@bp_editorial.route("/editorial/preview/<record_uuid>")
def editorial_preview(record_uuid: str):
    cms_paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(cms_paths)
    page_record = crud_service.get_record("PageRecord", record_uuid)
    if not page_record:
        return _redirect_with_flash("/editorial", "Page record not found.", "err")

    body_document = crud_service.read_body(record_uuid)
    rendered_html = sanitize_html(body_document.get("body_html") or markdown_to_html(body_document.get("body_markdown") or ""))
    preview_card = (
        '<div class="card"><div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:12px;">'
        f'<a class="btn btn-red" href="/editorial/edit/{html.escape(record_uuid)}">Edit Page</a>'
        '<a class="btn" href="/editorial">Back to Editorial</a></div>'
        f"<h2>{html.escape(page_record.get('page_title') or '')}</h2>"
        f"<p style='color:var(--muted);'>Slug: /{html.escape(page_record.get('page_slug') or '')} | "
        f"Type: {html.escape(page_record.get('page_type') or 'blog')} | "
        f"Status: {html.escape(page_record.get('page_status') or 'draft')}</p>"
        f'<div class="card">{rendered_html or "<p>No body content yet.</p>"}</div></div>'
    )
    return render_admin_shell("Page Preview", preview_card, get_dashboard_summary(cms_paths), breadcrumb="Dashboard / Editorial / Preview")


@bp_editorial.route("/editorial/delete/<record_uuid>", methods=["POST"])
def editorial_delete(record_uuid: str):
    cms_paths = current_app.config["CMS_PATHS"]
    EntityCRUDService(cms_paths).delete_record("PageRecord", record_uuid)
    return _redirect_with_flash("/editorial", "Deleted page record.")


@bp_editorial.route("/editorial/api/md2html", methods=["POST"])
def editorial_md2html():
    request_payload = request.get_json(silent=True) or {}
    markdown_text = request_payload.get("markdown") if isinstance(request_payload, dict) else request.form.get("markdown", "")
    return jsonify({"html": markdown_to_html(markdown_text or "")})


def _render_category_form(
    category_records: List[Dict[str, Any]],
    heading_text: str,
    submit_label: str,
    category_record: Optional[Dict[str, Any]] = None,
) -> str:
    current_category = category_record or {}
    current_uuid = current_category.get("record_uuid")
    parent_options = _render_category_options(
        category_records,
        selected_uuid=current_category.get("cat_parent_uuid_fk"),
        exclude_uuid=current_uuid,
    )
    archetype_options = _render_select_options(
        [(arch_name, arch_name) for arch_name in CATEGORY_ARCHETYPE_OPTIONS],
        selected_value=current_category.get("cat_archetype_id") or "editorial",
    )
    active_checked = " checked" if current_category.get("cat_active", True) else ""
    cancel_link = '<a class="btn" href="/editorial/categories">Cancel</a>' if current_uuid else ""
    return (
        f'<div class="card"><h2>{html.escape(heading_text)}</h2><form method="post">{csrf_input()}'
        '<div style="display:flex;flex-wrap:wrap;gap:10px;">'
        f'<div style="flex:1 1 180px;min-width:0;max-width:100%;"><label>Name</label><input type="text" name="cat_name" value="{html.escape(current_category.get("cat_name") or "")}" required></div>'
        f'<div style="flex:1 1 160px;min-width:0;max-width:100%;"><label>Slug</label><input type="text" name="cat_slug" value="{html.escape(current_category.get("cat_slug") or "")}"></div>'
        "</div>"
        f'<label>Description</label><input type="text" name="cat_description" value="{html.escape(current_category.get("cat_description") or "")}">'
        '<div style="display:flex;flex-wrap:wrap;gap:10px;">'
        f'<div style="flex:1 1 180px;min-width:0;max-width:100%;"><label>Parent Category</label><select name="cat_parent_uuid_fk"><option value="">None (Top Level)</option>{parent_options}</select></div>'
        f'<div style="flex:1 1 140px;min-width:0;max-width:100%;"><label>Archetype</label><select name="cat_archetype_id">{archetype_options}</select></div>'
        f'<div style="flex:1 1 100px;min-width:0;max-width:100%;"><label>Order</label><input type="number" name="cat_order" value="{safe_int(current_category.get("cat_order"), 0)}"></div>'
        "</div>"
        f'<label style="display:flex;align-items:center;gap:8px;margin-bottom:12px;"><input type="checkbox" name="cat_active" value="1"{active_checked}> Active in Static Category Feeds</label>'
        '<div style="display:flex;flex-wrap:wrap;gap:8px;">'
        f'<button class="btn btn-red" type="submit">{html.escape(submit_label)}</button>{cancel_link}</div></form></div>'
    )


def _build_category_table_rows(
    all_categories: List[Dict[str, Any]], all_pages: List[Dict[str, Any]]
) -> str:
    category_name_map = {
        category_entry["record_uuid"]: (category_entry.get("cat_name") or "")
        for category_entry in all_categories
    }
    page_count_by_category: Dict[str, int] = {}
    for page_item in all_pages:
        linked_category = page_item.get("page_cat_uuid_fk")
        if linked_category:
            page_count_by_category[linked_category] = page_count_by_category.get(linked_category, 0) + 1

    table_rows: List[str] = []
    for category_item, branch_depth in _build_category_tree_rows(all_categories):
        record_uuid = html.escape(category_item["record_uuid"])
        indent_prefix = "&mdash; " * branch_depth
        parent_label = html.escape(category_name_map.get(category_item.get("cat_parent_uuid_fk") or "", "-"))
        category_slug = html.escape(category_item.get("cat_slug") or "")
        is_active = bool(category_item.get("cat_active", True))
        status_label = "ACTIVE" if is_active else "HIDDEN"
        toggle_label = "Hide" if is_active else "Activate"
        item_count = page_count_by_category.get(category_item["record_uuid"], 0)
        table_rows.append(
            f"<tr><td><div class='row-actions'>"
            f"<a class='btn' href='/editorial/categories/edit/{record_uuid}'>Edit</a>"
            f"<form method='post' action='/editorial/categories/toggle/{record_uuid}' style='display:inline;margin:0;'>{csrf_input()}"
            f"<button class='btn' type='submit'>{toggle_label}</button></form>"
            f"<form method='post' action='/editorial/categories/delete/{record_uuid}' style='display:inline;margin:0;'>{csrf_input()}"
            f"<button class='btn' type='submit'>Delete</button></form></div></td>"
            f"<td>{indent_prefix}<strong>{html.escape(category_item.get('cat_name') or '')}</strong></td>"
            f"<td>/{category_slug}</td>"
            f"<td>{parent_label}</td>"
            f"<td>{html.escape(category_item.get('cat_archetype_id') or 'editorial')}</td>"
            f"<td>{safe_int(category_item.get('cat_order'), 0)}</td>"
            f"<td><span class='chip'>{status_label}</span></td>"
            f"<td>{item_count}</td></tr>"
        )
    return "".join(table_rows)


@bp_editorial.route("/editorial/categories", methods=["GET", "POST"])
def editorial_categories():
    cms_paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(cms_paths)
    if request.method == "POST":
        category_name = request.form.get("cat_name", "").strip()
        parent_uuid_value = request.form.get("cat_parent_uuid_fk", "").strip() or None
        crud_service.create_record(
            "Category",
            {
                "cat_slug": request.form.get("cat_slug", "").strip() or slugify(category_name),
                "cat_name": category_name,
                "cat_description": request.form.get("cat_description", "").strip(),
                "cat_parent_uuid_fk": parent_uuid_value,
                "cat_archetype_id": request.form.get("cat_archetype_id", "editorial"),
                "cat_order": safe_int(request.form.get("cat_order"), 0),
                "cat_active": request.form.get("cat_active") in ("1", "true", "on", "yes") or "cat_active" not in request.form,
            },
        )
        return _redirect_with_flash("/editorial/categories", f"Created category: {category_name}")

    all_categories = crud_service.list_records("Category")
    all_pages = crud_service.list_records("PageRecord")
    rows_html = _build_category_table_rows(all_categories, all_pages)
    table_html = render_scroll_table(
        ["Actions", "Name", "Slug", "Parent", "Archetype", "Order", "Status", "Pages"],
        rows_html,
        empty_message="No categories yet.",
    )
    create_form_html = _render_category_form(all_categories, "Create Category", "Create Category")
    list_card_html = (
        '<div class="card"><div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:12px;">'
        '<a class="btn" href="/editorial">Back to Editorial</a></div>'
        f"<h2>Category Hierarchy &amp; Feeds</h2>{table_html}</div>"
    )
    return render_admin_shell(
        "Categories",
        create_form_html + list_card_html,
        get_dashboard_summary(cms_paths),
        breadcrumb="Dashboard / Editorial / Categories",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_editorial.route("/editorial/categories/edit/<record_uuid>", methods=["GET", "POST"])
def editorial_categories_edit(record_uuid: str):
    cms_paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(cms_paths)
    all_categories = crud_service.list_records("Category")
    existing_category = crud_service.get_record("Category", record_uuid)
    if not existing_category:
        return _redirect_with_flash("/editorial/categories", "Category not found.", "err")

    if request.method == "POST":
        category_name = request.form.get("cat_name", "").strip()
        proposed_parent_uuid = request.form.get("cat_parent_uuid_fk", "").strip() or None
        if _category_would_cycle(all_categories, record_uuid, proposed_parent_uuid):
            return _redirect_with_flash(
                f"/editorial/categories/edit/{record_uuid}",
                "Invalid parent: category cannot be its own ancestor.",
                "err",
            )
        crud_service.update_record(
            "Category",
            record_uuid,
            {
                "cat_slug": request.form.get("cat_slug", "").strip() or slugify(category_name),
                "cat_name": category_name,
                "cat_description": request.form.get("cat_description", "").strip(),
                "cat_parent_uuid_fk": proposed_parent_uuid,
                "cat_archetype_id": request.form.get("cat_archetype_id", "editorial"),
                "cat_order": safe_int(request.form.get("cat_order"), 0),
                "cat_active": request.form.get("cat_active") in ("1", "true", "on", "yes"),
            },
        )
        return _redirect_with_flash("/editorial/categories", f"Updated category: {category_name}")

    form_html = _render_category_form(all_categories, "Edit Category", "Update Category", category_record=existing_category)
    return render_admin_shell(
        "Edit Category",
        form_html,
        get_dashboard_summary(cms_paths),
        breadcrumb="Dashboard / Editorial / Categories / Edit",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_editorial.route("/editorial/categories/toggle/<record_uuid>", methods=["POST"])
def editorial_categories_toggle(record_uuid: str):
    cms_paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(cms_paths)
    existing_category = crud_service.get_record("Category", record_uuid)
    if not existing_category:
        return _redirect_with_flash("/editorial/categories", "Category not found.", "err")
    next_active = not bool(existing_category.get("cat_active", True))
    crud_service.update_record("Category", record_uuid, {"cat_active": next_active})
    state_label = "activated" if next_active else "hidden"
    return _redirect_with_flash("/editorial/categories", f"Category {state_label}.")


@bp_editorial.route("/editorial/categories/delete/<record_uuid>", methods=["POST"])
def editorial_categories_delete(record_uuid: str):
    cms_paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(cms_paths)
    for child_category in crud_service.list_records("Category"):
        if child_category.get("cat_parent_uuid_fk") == record_uuid:
            crud_service.update_record("Category", child_category["record_uuid"], {"cat_parent_uuid_fk": None})
    try:
        crud_service.delete_record("Category", record_uuid)
    except Exception as delete_error:
        LOGGER.warning("Category delete blocked for %s: %s", record_uuid, delete_error)
        return _redirect_with_flash(
            "/editorial/categories",
            f"Cannot delete category while referenced by existing content: {delete_error}",
            "err",
        )
    return _redirect_with_flash("/editorial/categories", "Deleted category.")


@bp_editorial.route("/editorial/authors", methods=["GET", "POST"])
def editorial_authors():
    cms_paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(cms_paths)
    if request.method == "POST":
        crud_service.create_record(
            "AuthorProfile",
            {
                "author_display_name": request.form.get("author_display_name", "").strip(),
                "author_bio": request.form.get("author_bio", ""),
                "author_avatar_asset_fk": None,
                "author_links_json": "[]",
            },
        )
        return redirect("/editorial/authors")
    author_rows = "".join(
        f"<tr><td>{html.escape(author_item.get('author_display_name') or '')}</td>"
        f"<td>{html.escape(author_item.get('author_bio') or '')}</td></tr>"
        for author_item in crud_service.list_records("AuthorProfile")
    )
    body_html = (
        '<div class="card"><h2>Authors</h2><form method="post">' + csrf_input() + ""
        '<label>Display Name</label><input type="text" name="author_display_name" required>'
        '<label>Bio</label><textarea name="author_bio"></textarea>'
        '<button class="btn btn-red" type="submit">Create Author</button></form></div>'
        f'<div class="card">{render_scroll_table(["Display Name", "Bio"], author_rows, empty_message="No authors yet.")}</div>'
    )
    return render_admin_shell("Authors", body_html, get_dashboard_summary(cms_paths), breadcrumb="Dashboard / Editorial / Authors")

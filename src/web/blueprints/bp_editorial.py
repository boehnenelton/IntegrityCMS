"""
Tier 5 Blueprint: Editorial Pages & Authors Management Workspace.
Category hierarchy routes live in bp_editorial_categories.py (TDM-02).
Routes:
- /editorial (search, status/type/category filters, quick status toggle, duplicate, preview, delete)
- /editorial/new, /editorial/edit/<uuid>, /editorial/delete/<uuid>
- /editorial/status/<uuid>, /editorial/duplicate/<uuid>, /editorial/preview/<uuid>
- /editorial/api/md2html
- /editorial/authors
"""

from __future__ import annotations

import html
from typing import Any, Dict, List, Optional, Tuple

from flask import Blueprint, current_app, jsonify, redirect, request

from src.domain.dom_security import sanitize_html, sanitize_slug
from src.infra.inf_web_shell import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_entity_crud import EntityCRUDService, markdown_to_html
from src.services.svc_lifecycle import get_dashboard_summary
from src.services.svc_media import MediaService
from src.web.blueprints.bp_editorial_categories import (
    get_editorial_categories,
    render_category_options,
)
from src.web.ui_components import redirect_with_flash, render_select_options

bp_editorial = Blueprint("bp_editorial", __name__)

PAGE_STATUS_OPTIONS = ("published", "draft", "review", "archived")
PAGE_TYPE_OPTIONS = ("blog", "page", "article")
PAGE_TEMPLATE_OPTIONS = (
    ("scaffold_blog_post.html", "Blog Post / Article"),
    ("scaffold_content_page.html", "Standalone Content Page"),
    ("scaffold_document.html", "Technical Document"),
)


def _format_asset_option_pairs(
    asset_records: List[Dict[str, Any]],
    preferred_domains: Tuple[str, ...],
) -> List[Tuple[str, str]]:
    def _sort_key(asset_item: Dict[str, Any]) -> Tuple[int, str]:
        dom = (asset_item.get("asset_domain") or "content").lower()
        rank = preferred_domains.index(dom) if dom in preferred_domains else len(preferred_domains)
        return (rank, (asset_item.get("asset_filename") or "").lower())

    pairs: List[Tuple[str, str]] = []
    for asset_item in sorted(asset_records, key=_sort_key):
        dom = asset_item.get("asset_domain") or "content"
        mtype = asset_item.get("asset_media_type") or "image"
        fname = asset_item.get("asset_filename") or asset_item["record_uuid"]
        pairs.append((asset_item["record_uuid"], f"[{dom} | {mtype}] {fname}"))
    return pairs


def _ensure_unique_page_slug(
    crud_service: EntityCRUDService,
    page_type: str,
    raw_slug: str,
    exclude_uuid: Optional[str] = None,
) -> str:
    base_slug = sanitize_slug(raw_slug, fallback="untitled")
    normalized_type = (page_type or "blog").strip().lower()
    taken_slugs = {
        (row.get("page_slug") or "").strip().lower()
        for row in crud_service.list_records("PageRecord")
        if row["record_uuid"] != exclude_uuid
        and (row.get("page_type") or "blog").strip().lower() == normalized_type
    }
    if base_slug.lower() not in taken_slugs:
        return base_slug
    counter = 2
    while f"{base_slug}-{counter}".lower() in taken_slugs:
        counter += 1
    return f"{base_slug}-{counter}"


def _handle_inline_page_upload(
    paths,
    page_uuid: str,
    featured_fk: Optional[str],
    og_fk: Optional[str],
) -> Tuple[Optional[str], Optional[str]]:
    uploaded_file = request.files.get("inline_media_file")
    if not uploaded_file or not uploaded_file.filename:
        return featured_fk, og_fk
    target = (request.form.get("inline_media_target") or "featured").strip().lower()
    domain = "seo" if target == "og" else "content"
    role = "og_default" if target == "og" else ("attachment" if target == "companion" else "featured")
    keep_unused = True if target in ("og", "companion") else None
    result = MediaService(paths).upload_bytes(
        uploaded_file.filename,
        uploaded_file.read(),
        caption=request.form.get("inline_media_caption", ""),
        domain=domain,
        role=role,
        keep_unused=keep_unused,
        assoc_entity="PageRecord",
        assoc_uuid=page_uuid,
    )
    asset_uuid = result["asset"]["record_uuid"]
    if target == "og":
        return featured_fk, asset_uuid
    if target == "featured":
        return asset_uuid, og_fk
    return featured_fk, og_fk


def _render_page_form(
    crud_service: EntityCRUDService,
    heading_text: str,
    submit_label: str,
    page_record: Optional[Dict[str, Any]] = None,
    body_markdown_text: str = "",
) -> str:
    current_page = page_record or {}
    default_category = crud_service.ensure_default_editorial_category()
    selected_cat_uuid = current_page.get("page_cat_uuid_fk") or default_category["record_uuid"]
    category_options = render_category_options(
        get_editorial_categories(crud_service),
        selected_uuid=selected_cat_uuid,
    )
    author_options = render_select_options(
        [
            (author_item["record_uuid"], author_item.get("author_display_name") or author_item["record_uuid"])
            for author_item in crud_service.list_records("AuthorProfile")
        ],
        selected_value=current_page.get("page_author_uuid_fk"),
    )
    all_assets = crud_service.list_records("MediaAsset")
    image_assets = [
        asset_item
        for asset_item in all_assets
        if (asset_item.get("asset_media_type") or "image").strip().lower() in ("image", "gif")
    ]
    asset_options = render_select_options(
        _format_asset_option_pairs(image_assets, ("content", "site", "branding", "seo", "theme")),
        selected_value=current_page.get("page_featured_asset_fk"),
    )
    og_asset_options = render_select_options(
        _format_asset_option_pairs(image_assets, ("seo", "branding", "content", "site")),
        selected_value=current_page.get("page_og_asset_fk"),
    )
    project_options = render_select_options(
        [
            (project_item["record_uuid"], project_item.get("project_title") or project_item["record_uuid"])
            for project_item in crud_service.list_records("ProjectShowcase")
        ],
        selected_value=current_page.get("page_project_uuid_fk"),
    )
    type_options = render_select_options(
        [(type_value, type_value) for type_value in PAGE_TYPE_OPTIONS],
        selected_value=current_page.get("page_type") or "blog",
    )
    status_options = render_select_options(
        [(status_value, status_value) for status_value in PAGE_STATUS_OPTIONS],
        selected_value=current_page.get("page_status") or "published",
    )
    template_options = render_select_options(
        list(PAGE_TEMPLATE_OPTIONS),
        selected_value=current_page.get("page_template_key") or "scaffold_blog_post.html",
    )
    return (
        f'<div class="card"><h2>{html.escape(heading_text)}</h2><form method="post" enctype="multipart/form-data">{csrf_input()}'
        f'<label>Title</label><input type="text" name="page_title" value="{html.escape(current_page.get("page_title") or "")}" required>'
        f'<label>Slug</label><input type="text" name="page_slug" value="{html.escape(current_page.get("page_slug") or "")}">'
        '<div class="icms-row">'
        f'<div class="icms-col--sm"><label>Type</label><select name="page_type">{type_options}</select></div>'
        f'<div class="icms-col--sm"><label>Status</label><select name="page_status">{status_options}</select></div>'
        f'<div class="icms-col"><label>Template</label><select name="page_template_key">{template_options}</select></div>'
        "</div>"
        '<div class="icms-row">'
        f'<div class="icms-col"><label>Category</label><select name="page_cat_uuid_fk">{category_options}</select></div>'
        f'<div class="icms-col"><label>Author</label><select name="page_author_uuid_fk"><option value="">None</option>{author_options}</select></div>'
        "</div>"
        '<div class="icms-row">'
        f'<div class="icms-col"><label>Featured Asset</label><select name="page_featured_asset_fk"><option value="">None</option>{asset_options}</select></div>'
        f'<div class="icms-col"><label>SEO / OG Image</label><select name="page_og_asset_fk"><option value="">None</option>{og_asset_options}</select></div>'
        f'<div class="icms-col"><label>Linked Project</label><select name="page_project_uuid_fk"><option value="">None</option>{project_options}</select></div>'
        "</div>"
        '<div class="icms-subbox">'
        '<label>Inline Upload &amp; Attach Media (optional)</label>'
        '<div class="icms-row">'
        '<div class="icms-col"><input type="file" name="inline_media_file"></div>'
        '<div class="icms-col"><select name="inline_media_target">'
        '<option value="featured">Attach as Featured (content)</option>'
        '<option value="og">Attach as SEO / OG Image (seo)</option>'
        '<option value="companion">Attach as Companion File (keep unused)</option>'
        '</select></div>'
        '<div class="icms-col"><input type="text" name="inline_media_caption" placeholder="Optional media caption"></div>'
        "</div></div>"
        f'<label>Excerpt</label><input type="text" name="page_excerpt" value="{html.escape(current_page.get("page_excerpt") or "")}">'
        f'<label>Markdown Body</label><textarea name="body_markdown">{html.escape(body_markdown_text)}</textarea>'
        '<div class="icms-row--md">'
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
        category_label = html.escape(category_name_map.get(page_record.get("page_cat_uuid_fk") or "", "Uncategorized"))
        updated_label = html.escape(str(page_record.get("page_updated_at") or page_record.get("page_created_at") or "")[:10])
        table_rows.append(
            f"<tr><td><div class='row-actions'>"
            f"<a class='btn' href='/editorial/edit/{record_uuid}'>Edit</a>"
            f"<a class='btn' href='/editorial/preview/{record_uuid}'>Preview</a>"
            f"<form method='post' action='/editorial/status/{record_uuid}' class='icms-inline-form'>{csrf_input()}"
            f"<button class='btn' type='submit'>{toggle_label}</button></form>"
            f"<form method='post' action='/editorial/duplicate/{record_uuid}' class='icms-inline-form'>{csrf_input()}"
            f"<button class='btn' type='submit'>Duplicate</button></form>"
            f"<form method='post' action='/editorial/delete/{record_uuid}' class='icms-inline-form'>{csrf_input()}"
            f"<button class='btn' type='submit'>Delete</button></form></div></td>"
            f"<td><strong>{html.escape(page_record.get('page_title') or '')}</strong><br>"
            f"<span class='icms-help'>/{html.escape(page_record.get('page_slug') or '')}</span></td>"
            f"<td>{category_label}</td>"
            f"<td>{html.escape(page_record.get('page_type') or 'blog')}</td>"
            f"<td><span class='chip'>{html.escape(current_status)}</span></td>"
            f"<td>{updated_label}</td></tr>"
        )
    return "".join(table_rows)


@bp_editorial.route("/editorial")
def editorial_index():
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    all_pages = crud_service.list_records("PageRecord")
    all_categories = get_editorial_categories(crud_service)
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

    category_options = render_category_options(all_categories, selected_uuid=category_filter)
    type_options = render_select_options(
        [(type_option, type_option) for type_option in PAGE_TYPE_OPTIONS], selected_value=type_filter
    )
    status_options = render_select_options(
        [(status_option, status_option) for status_option in PAGE_STATUS_OPTIONS], selected_value=status_filter
    )

    body_html = (
        '<div class="card"><div class="icms-row--md icms-mb-12">'
        '<a class="btn btn-red" href="/editorial/new">New Post / Page</a>'
        '<a class="btn" href="/editorial/categories">Categories</a>'
        '<a class="btn" href="/editorial/authors">Authors</a></div>'
        f'<div class="icms-row--sm icms-mb-12">{status_tabs_html}</div>'
        '<form class="icms-row--md icms-row--end icms-mb-12" method="get" action="/editorial">'
        f'<div class="icms-col--sm"><label>Search</label><input type="text" name="q" value="{html.escape(search_query)}" placeholder="Title or slug..."></div>'
        f'<div class="icms-col--sm"><label>Category</label><select name="category"><option value="">All Categories</option>{category_options}</select></div>'
        f'<div class="icms-col--xs"><label>Type</label><select name="type"><option value="">All Types</option>{type_options}</select></div>'
        f'<div class="icms-col--xs"><label>Status</label><select name="status"><option value="">All Status</option>{status_options}</select></div>'
        '<div class="icms-row--sm icms-mb-10"><button class="btn btn-red" type="submit">Filter</button>'
        '<a class="btn" href="/editorial">Reset</a></div></form>'
        f"{table_html}</div>"
    )
    return render_admin_shell(
        "Editorial",
        body_html,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Editorial",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_editorial.route("/editorial/new", methods=["GET", "POST"])
def editorial_new():
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    if request.method == "POST":
        page_title = request.form.get("page_title", "").strip()
        page_type = request.form.get("page_type", "blog")
        raw_slug = request.form.get("page_slug", "").strip() or sanitize_slug(page_title)
        featured_fk = request.form.get("page_featured_asset_fk") or None
        og_fk = request.form.get("page_og_asset_fk") or None
        with crud_service.db.write_lock():
            page_slug = _ensure_unique_page_slug(crud_service, page_type, raw_slug)
            created_page = crud_service.create_record(
                "PageRecord",
                {
                    "page_slug": page_slug,
                    "page_title": page_title,
                    "page_type": page_type,
                    "page_cat_uuid_fk": request.form.get("page_cat_uuid_fk") or None,
                    "page_author_uuid_fk": request.form.get("page_author_uuid_fk") or None,
                    "page_featured_asset_fk": featured_fk,
                    "page_og_asset_fk": og_fk,
                    "page_project_uuid_fk": request.form.get("page_project_uuid_fk") or None,
                    "page_template_key": request.form.get("page_template_key", "scaffold_blog_post.html"),
                    "page_excerpt": request.form.get("page_excerpt", ""),
                    "page_topical_links_json": "[]",
                    "page_featured_diagram_fk": request.form.get("page_featured_diagram_fk", ""),
                    "page_status": request.form.get("page_status", "published"),
                },
                body_markdown=request.form.get("body_markdown", ""),
            )
        new_featured_fk, new_og_fk = _handle_inline_page_upload(
            paths, created_page["record_uuid"], featured_fk, og_fk
        )
        if new_featured_fk != featured_fk or new_og_fk != og_fk:
            crud_service.update_record(
                "PageRecord",
                created_page["record_uuid"],
                {"page_featured_asset_fk": new_featured_fk, "page_og_asset_fk": new_og_fk},
            )
        return redirect_with_flash("/editorial", f"Created page: {page_title}")

    body_html = _render_page_form(crud_service, "New Editorial Entry", "Save Page")
    return render_admin_shell("New Editorial Entry", body_html, get_dashboard_summary(paths), breadcrumb="Dashboard / Editorial / New")


@bp_editorial.route("/editorial/edit/<record_uuid>", methods=["GET", "POST"])
def editorial_edit(record_uuid: str):
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    if request.method == "POST":
        page_title = request.form.get("page_title", "").strip()
        page_type = request.form.get("page_type", "blog")
        raw_slug = request.form.get("page_slug", "").strip() or sanitize_slug(page_title)
        page_slug = _ensure_unique_page_slug(crud_service, page_type, raw_slug, exclude_uuid=record_uuid)
        featured_fk = request.form.get("page_featured_asset_fk") or None
        og_fk = request.form.get("page_og_asset_fk") or None
        featured_fk, og_fk = _handle_inline_page_upload(paths, record_uuid, featured_fk, og_fk)
        crud_service.update_record(
            "PageRecord",
            record_uuid,
            {
                "page_title": page_title,
                "page_slug": page_slug,
                "page_type": page_type,
                "page_cat_uuid_fk": request.form.get("page_cat_uuid_fk") or None,
                "page_author_uuid_fk": request.form.get("page_author_uuid_fk") or None,
                "page_featured_asset_fk": featured_fk,
                "page_og_asset_fk": og_fk,
                "page_project_uuid_fk": request.form.get("page_project_uuid_fk") or None,
                "page_template_key": request.form.get("page_template_key", "scaffold_blog_post.html"),
                "page_status": request.form.get("page_status", "published"),
                "page_excerpt": request.form.get("page_excerpt", ""),
            },
            body_markdown=request.form.get("body_markdown", ""),
        )
        return redirect_with_flash("/editorial", f"Updated page: {page_title}")

    existing_page = crud_service.get_record("PageRecord", record_uuid) or {}
    body_document = crud_service.read_body(record_uuid)
    body_html = _render_page_form(
        crud_service,
        "Edit Editorial Entry",
        "Update Page",
        page_record=existing_page,
        body_markdown_text=body_document.get("body_markdown") or "",
    )
    return render_admin_shell("Edit Entry", body_html, get_dashboard_summary(paths), breadcrumb="Dashboard / Editorial / Edit")


@bp_editorial.route("/editorial/status/<record_uuid>", methods=["POST"])
def editorial_toggle_status(record_uuid: str):
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    existing_page = crud_service.get_record("PageRecord", record_uuid)
    if existing_page:
        next_status = "draft" if (existing_page.get("page_status") or "draft") == "published" else "published"
        crud_service.update_record("PageRecord", record_uuid, {"page_status": next_status})
        return redirect_with_flash("/editorial", f"Page status set to {next_status}.")
    return redirect_with_flash("/editorial", "Page record not found.", "err")


@bp_editorial.route("/editorial/duplicate/<record_uuid>", methods=["POST"])
def editorial_duplicate(record_uuid: str):
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    source_page = crud_service.get_record("PageRecord", record_uuid)
    if not source_page:
        return redirect_with_flash("/editorial", "Source page not found.", "err")

    source_body = crud_service.read_body(record_uuid)
    copy_title = f"{source_page.get('page_title') or 'Untitled'} (Copy)"
    page_type = source_page.get("page_type") or "blog"
    with crud_service.db.write_lock():
        copy_slug = _ensure_unique_page_slug(
            crud_service,
            page_type,
            f"{source_page.get('page_slug') or 'page'}-copy",
        )
        crud_service.create_record(
            "PageRecord",
            {
                "page_slug": copy_slug,
                "page_title": copy_title,
                "page_type": page_type,
                "page_cat_uuid_fk": source_page.get("page_cat_uuid_fk"),
                "page_author_uuid_fk": source_page.get("page_author_uuid_fk"),
                "page_featured_asset_fk": source_page.get("page_featured_asset_fk"),
                "page_og_asset_fk": source_page.get("page_og_asset_fk"),
                "page_project_uuid_fk": source_page.get("page_project_uuid_fk"),
                "page_template_key": source_page.get("page_template_key") or "scaffold_blog_post.html",
                "page_excerpt": source_page.get("page_excerpt") or "",
                "page_topical_links_json": source_page.get("page_topical_links_json") or "[]",
                "page_featured_diagram_fk": source_page.get("page_featured_diagram_fk") or "",
                "page_status": "draft",
            },
            body_markdown=source_body.get("body_markdown") or "",
        )
    return redirect_with_flash("/editorial", f"Duplicated as draft: {copy_title}")


@bp_editorial.route("/editorial/preview/<record_uuid>")
def editorial_preview(record_uuid: str):
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    page_record = crud_service.get_record("PageRecord", record_uuid)
    if not page_record:
        return redirect_with_flash("/editorial", "Page record not found.", "err")

    body_document = crud_service.read_body(record_uuid)
    rendered_html = sanitize_html(body_document.get("body_html") or markdown_to_html(body_document.get("body_markdown") or ""))
    preview_card = (
        '<div class="card"><div class="icms-row--md icms-mb-12">'
        f'<a class="btn btn-red" href="/editorial/edit/{html.escape(record_uuid)}">Edit Page</a>'
        '<a class="btn" href="/editorial">Back to Editorial</a></div>'
        f"<h2>{html.escape(page_record.get('page_title') or '')}</h2>"
        f"<p class='icms-help'>Slug: /{html.escape(page_record.get('page_slug') or '')} | "
        f"Type: {html.escape(page_record.get('page_type') or 'blog')} | "
        f"Status: {html.escape(page_record.get('page_status') or 'draft')}</p>"
        f'<div class="card">{rendered_html or "<p>No body content yet.</p>"}</div></div>'
    )
    return render_admin_shell("Page Preview", preview_card, get_dashboard_summary(paths), breadcrumb="Dashboard / Editorial / Preview")


@bp_editorial.route("/editorial/delete/<record_uuid>", methods=["POST"])
def editorial_delete(record_uuid: str):
    paths = current_app.config["CMS_PATHS"]
    EntityCRUDService(paths).delete_record("PageRecord", record_uuid)
    return redirect_with_flash("/editorial", "Deleted page record.")


@bp_editorial.route("/editorial/api/md2html", methods=["POST"])
def editorial_md2html():
    request_payload = request.get_json(silent=True) or {}
    markdown_text = request_payload.get("markdown") if isinstance(request_payload, dict) else request.form.get("markdown", "")
    return jsonify({"html": markdown_to_html(markdown_text or "")})



@bp_editorial.route("/editorial/authors", methods=["GET", "POST"])
def editorial_authors():
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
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
    return render_admin_shell("Authors", body_html, get_dashboard_summary(paths), breadcrumb="Dashboard / Editorial / Authors")

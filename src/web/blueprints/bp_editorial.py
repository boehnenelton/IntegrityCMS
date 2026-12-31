# Domains: [global, python, data_bejson, branding, libraries_105]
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
import logging

import html
import json
from typing import Any, Dict, List, Optional, Tuple

from flask import Blueprint, current_app, jsonify, request

from src.domain.dom_projects import format_external_links_text, parse_external_links_text
from src.domain.dom_home_widgets import HOME_LAYOUT_GROUP
from src.domain.dom_security import sanitize_html, sanitize_slug, validate_template_name
from src.infra.inf_time import (
    effective_page_timestamp,
    format_pacific_display_timestamp,
    normalize_pacific_timestamp,
    pacific_now_str,
    pacific_sort_key,
    validate_pacific_timestamp_input,
)
from src.infra.inf_web_shell import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_entity_crud import EntityCRUDService, markdown_to_html
from src.services.svc_import import batch_import_html_pages
from src.services.svc_lifecycle import get_dashboard_summary
from src.services.svc_media import MediaService
from src.services.svc_videos import VideoHubService
from src.web.blueprints.bp_editorial_categories import (
    get_editorial_categories,
    render_category_options,
)
from src.web.ui_components import (
    extract_multi_uploads,
    extract_single_upload,
    redirect_with_flash,
    render_section_subnav,
    render_select_options,
    render_server_file_picker,
)
from src.infra.inf_schema_fields import FIELDS

bp_editorial = Blueprint("bp_editorial", __name__)

PAGE_STATUS_OPTIONS = ("published", "draft", "review", "archived")
PAGE_TYPE_OPTIONS = ("blog", "page", "article")
PAGE_TEMPLATE_OPTIONS = (
    ("scaffold_blog_post.html", "Blog Post / Article"),
    ("scaffold_content_page.html", "Standalone Content Page"),
    ("scaffold_document.html", "Technical Document"),
)

LOGGER = logging.getLogger(__name__)

def _validate_editorial_form(
    crud_service: EntityCRUDService,
    page_type: str,
    page_status: str,
    template_key: str,
    cat_fk: Optional[str],
    author_fk: Optional[str],
    project_fk: Optional[str],
    featured_fk: Optional[str],
    og_fk: Optional[str],
) -> Tuple[str, str, str]:
    """Validate editorial form."""
    clean_type = (page_type or "blog").strip().lower()
    if clean_type not in PAGE_TYPE_OPTIONS:
        raise ValueError(f"Invalid page type: {page_type!r}")
    clean_status = (page_status or "published").strip().lower()
    if clean_status not in PAGE_STATUS_OPTIONS:
        raise ValueError(f"Invalid page status: {page_status!r}")
    clean_tpl = validate_template_name(template_key or "scaffold_blog_post.html")
    fk_checks = (
        ("Category", cat_fk, "Selected category does not exist."),
        ("AuthorProfile", author_fk, "Selected author does not exist."),
        ("ProjectShowcase", project_fk, "Selected project does not exist."),
        ("MediaAsset", featured_fk, "Selected featured image asset does not exist."),
        ("MediaAsset", og_fk, "Selected OpenGraph image asset does not exist."),
    )
    for entity_name, fk_val, err_msg in fk_checks:
        if fk_val and not crud_service.get_record(entity_name, fk_val):
            raise ValueError(err_msg)
    return clean_type, clean_status, clean_tpl



def _format_asset_option_pairs(
    asset_records: List[Dict[str, Any]],
    preferred_domains: Tuple[str, ...],
) -> List[Tuple[str, str]]:
    """Format asset option pairs."""
    def _sort_key(asset_item: Dict[str, Any]) -> Tuple[int, str]:
        """Perform sort key."""
        dom = (asset_item.get(FIELDS.ASSET_DOMAIN) or "content").lower()
        rank = preferred_domains.index(dom) if dom in preferred_domains else len(preferred_domains)
        return (rank, (asset_item.get(FIELDS.ASSET_FILENAME) or "").lower())

    pairs: List[Tuple[str, str]] = []
    for asset_item in sorted(asset_records, key=_sort_key):
        dom = asset_item.get(FIELDS.ASSET_DOMAIN) or "content"
        mtype = asset_item.get(FIELDS.ASSET_MEDIA_TYPE) or "image"
        fname = asset_item.get(FIELDS.ASSET_FILENAME) or asset_item[FIELDS.RECORD_UUID]
        pairs.append((asset_item[FIELDS.RECORD_UUID], f"[{dom} | {mtype}] {fname}"))
    return pairs


def _ensure_unique_page_slug(
    crud_service: EntityCRUDService,
    page_type: str,
    raw_slug: str,
    exclude_uuid: Optional[str] = None,
) -> str:
    """Ensure unique page slug."""
    base_slug = sanitize_slug(raw_slug, fallback="untitled")
    normalized_type = (page_type or "blog").strip().lower()
    taken_slugs = {
        (row.get(FIELDS.PAGE_SLUG) or "").strip().lower()
        for row in crud_service.list_records("PageRecord")
        if row[FIELDS.RECORD_UUID] != exclude_uuid
        and (row.get(FIELDS.PAGE_TYPE) or "blog").strip().lower() == normalized_type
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
    """Handle inline page upload."""
    picked = extract_single_upload(paths, "inline_media_file")
    if not picked:
        return featured_fk, og_fk
    picked_name, picked_bytes = picked
    target = (request.form.get("inline_media_target") or "featured").strip().lower()
    domain = "seo" if target == "og" else "content"
    role = "og_default" if target == "og" else ("attachment" if target == "companion" else "featured")
    keep_unused = True if target in ("og", "companion") else None
    result = MediaService(paths).upload_bytes(
        picked_name,
        picked_bytes,
        caption=request.form.get("inline_media_caption", ""),
        domain=domain,
        role=role,
        keep_unused=keep_unused,
        assoc_entity="PageRecord",
        assoc_uuid=page_uuid,
    )
    asset_uuid = result["asset"][FIELDS.RECORD_UUID]
    if target == "og":
        return featured_fk, asset_uuid
    if target == "featured":
        return asset_uuid, og_fk
    return featured_fk, og_fk


def _render_featured_video_col(crud_service: EntityCRUDService, page_uuid: str) -> str:
    """Build the optional Featured Video selector (Media Library YouTube/video + Video Hub)
        and quick YouTube URL field."""
    video_svc = VideoHubService(crud_service.paths)
    videos = video_svc.list_videos()
    media_assets = crud_service.list_records("MediaAsset")
    selected_vid = video_svc.get_editorial_featured_video(page_uuid) if page_uuid else ""
    pairs = []
    for asset_item in media_assets:
        mtype = str(asset_item.get(FIELDS.ASSET_MEDIA_TYPE) or "").strip().lower()
        if mtype in ("youtube", "video", "embed"):
            pairs.append((
                f"asset:{asset_item[FIELDS.RECORD_UUID]}",
                f"[Media] {asset_item.get(FIELDS.ASSET_ORIGINAL_NAME) or asset_item.get(FIELDS.ASSET_FILENAME)} "
                f"({mtype})",
            ))
    for vid in videos:
        pairs.append((
            str(vid[FIELDS.RECORD_UUID]),
            f"[Video Hub] {vid.get(FIELDS.EXTMEDIA_TITLE) or 'Video'} "
            f"[{(vid.get('video_meta') or {}).get('visibility', 'public')}]",
        ))
    vid_options = render_select_options(pairs, selected_value=selected_vid)
    return (
        '<div class="icms-col">'
        '<label>Featured Video (compact player on post)</label>'
        f'<select name="page_featured_video_fk"><option value="">None</option>{vid_options}</select>'
        '<label>Or Save YouTube Link as Media &amp; Attach</label>'
        '<input type="url" name="page_featured_youtube_url" placeholder="https://www.youtube.com/watch?v=...">'
        '</div>'
    )


def _persist_editorial_featured_video(paths: Any, page_uuid: str, page_title: str, form_data: Any) -> None:
    """Attach selected Featured Video or register a pasted YouTube URL in Media Library and attach it."""
    yt_url = str(form_data.get("page_featured_youtube_url") or "").strip()
    if yt_url:
        proj_fk = str(form_data.get(FIELDS.PAGE_PROJECT_UUID_FK) or "").strip()
        reg = MediaService(paths).register_external_url(
            yt_url,
            title=page_title or "Featured Video",
            domain="content",
            role="featured",
            media_type="youtube",
            assoc_entity="ProjectShowcase" if proj_fk else "PageRecord",
            assoc_uuid=proj_fk or page_uuid,
        )
        asset_uuid = str((reg.get("asset") or {}).get(FIELDS.RECORD_UUID) or "")
        if asset_uuid:
            VideoHubService(paths).set_editorial_featured_video(page_uuid, f"asset:{asset_uuid}")
            return
    VideoHubService(paths).set_editorial_featured_video(page_uuid, form_data.get("page_featured_video_fk"))


def _build_page_form_options(
    crud_service: EntityCRUDService,
    current_page: Dict[str, Any],
) -> Dict[str, str]:
    """Assemble rendered <option> markup for editorial page composer selects."""
    default_category = crud_service.ensure_default_editorial_category()
    selected_cat_uuid = current_page.get(FIELDS.PAGE_CAT_UUID_FK) or default_category[FIELDS.RECORD_UUID]
    image_assets = [
        asset_item
        for asset_item in crud_service.list_records("MediaAsset")
        if (asset_item.get(FIELDS.ASSET_MEDIA_TYPE) or "image").strip().lower() in ("image", "gif")
    ]
    author_pairs = [
        (
            author_item[FIELDS.RECORD_UUID],
            author_item.get(FIELDS.AUTHOR_DISPLAY_NAME) or author_item[FIELDS.RECORD_UUID]
        )
        for author_item in crud_service.list_records("AuthorProfile")
    ]
    project_pairs = [
        (project_item[FIELDS.RECORD_UUID], project_item.get(FIELDS.PROJECT_TITLE) or project_item[FIELDS.RECORD_UUID])
        for project_item in crud_service.list_records("ProjectShowcase")
    ]
    return {
        "category": render_category_options(get_editorial_categories(crud_service), selected_uuid=selected_cat_uuid),
        "author": render_select_options(
            author_pairs,
            selected_value=(
                current_page.get(FIELDS.PAGE_AUTHOR_UUID_FK)
                if current_page
                else (crud_service.get_site_config_map().get("default_author_uuid") or None)
            ),
        ),
        "asset": render_select_options(
            _format_asset_option_pairs(image_assets, ("content", "site", "branding", "seo", "theme")),
            selected_value=current_page.get(FIELDS.PAGE_FEATURED_ASSET_FK),
        ),
        "og_asset": render_select_options(
            _format_asset_option_pairs(image_assets, ("seo", "branding", "content", "site")),
            selected_value=current_page.get(FIELDS.PAGE_OG_ASSET_FK),
        ),
        "project": render_select_options(project_pairs, selected_value=current_page.get(FIELDS.PAGE_PROJECT_UUID_FK)),
        "type": render_select_options(
            [(type_value, type_value) for type_value in PAGE_TYPE_OPTIONS],
            selected_value=current_page.get(FIELDS.PAGE_TYPE) or "blog",
        ),
        "status": render_select_options(
            [(status_value, status_value) for status_value in PAGE_STATUS_OPTIONS],
            selected_value=current_page.get(FIELDS.PAGE_STATUS) or "published",
        ),
        "template": render_select_options(
            list(PAGE_TEMPLATE_OPTIONS),
            selected_value=current_page.get(FIELDS.PAGE_TEMPLATE_KEY) or "scaffold_blog_post.html",
        ),
    }


def _render_page_form(
    crud_service: EntityCRUDService,
    heading_text: str,
    submit_label: str,
    page_record: Optional[Dict[str, Any]] = None,
    body_markdown_text: str = "",
) -> str:
    """Render page form."""
    current_page = page_record or {}
    select_opts = _build_page_form_options(crud_service, current_page)
    publish_ts_val = (
        normalize_pacific_timestamp(effective_page_timestamp(current_page), fallback_now=False)
        if page_record is not None
        else pacific_now_str()
    )
    page_title_val = html.escape(str(current_page.get(FIELDS.PAGE_TITLE) or ""))
    page_slug_val = html.escape(str(current_page.get(FIELDS.PAGE_SLUG) or ""))
    page_excerpt_val = html.escape(str(current_page.get(FIELDS.PAGE_EXCERPT) or ""))
    page_uuid_val = str(current_page.get(FIELDS.RECORD_UUID) or "")
    return (
        f'<div class="card"><h2>{html.escape(heading_text)}</h2><form method="post" enctype="multipart/form-data">'
        f'{csrf_input()}'
        f'<label>Title</label><input type="text" name="page_title" value="{page_title_val}" required>'
        f'<label>Slug</label><input type="text" name="page_slug" value="{page_slug_val}">'
        '<div class="icms-row">'
        f'<div class="icms-col--sm"><label>Type</label><select name="page_type">{select_opts["type"]}</select></div>'
        f'<div class="icms-col--sm"><label>Status</label><select name="page_status">{select_opts["status"]}</select>'
        '</div>'
        '<div class="icms-col"><label>Template</label><select name="page_template_key">'
        f'{select_opts["template"]}</select></div>'
        "</div>"
        '<div class="icms-row">'
        '<div class="icms-col"><div class="icms-label-row"><label>Category</label><button type="button" '
        'class="btn icms-btn-xs" data-icms-quick-modal="category" data-target-select="page_cat_uuid_fk">'
        f'+ / Edit</button></div><select name="page_cat_uuid_fk">{select_opts["category"]}</select></div>'
        '<div class="icms-col"><div class="icms-label-row"><label>Author</label><button type="button" '
        'class="btn icms-btn-xs" data-icms-quick-modal="author" data-target-select="page_author_uuid_fk">'
        '+ / Edit</button></div><select name="page_author_uuid_fk"><option value="">None</option>'
        f'{select_opts["author"]}</select></div>'
        f'<div class="icms-col"><label>Publish Timestamp (Pacific Time, YYYY-MM-DD HH:MM)</label>'
        f'<input type="text" name="page_created_at" value="{html.escape(publish_ts_val)}" placeholder="YYYY-MM-DD '
        'HH:MM"></div>'
        "</div>"
        '<div class="icms-row">'
        '<div class="icms-col"><label>Featured Asset</label><select name="page_featured_asset_fk"><option value="">'
        f'None</option>{select_opts["asset"]}</select></div>'
        '<div class="icms-col"><label>SEO / OG Image</label><select name="page_og_asset_fk"><option value="">'
        f'None</option>{select_opts["og_asset"]}</select></div>'
        '<div class="icms-col"><label>Linked Project</label><select name="page_project_uuid_fk"><option value="">'
        f'None</option>{select_opts["project"]}</select></div>'
        + _render_featured_video_col(crud_service, page_uuid_val)
        + "</div>"
        '<div class="icms-subbox">'
        '<label>Inline Upload &amp; Attach Media (optional)</label>'
        '<div class="icms-row">'
        '<div class="icms-col">' + render_server_file_picker(
            "inline_media_file",
            button_label="Browse Media Files"
        ) + '</div>'
        '<div class="icms-col"><select name="inline_media_target">'
        '<option value="featured">Attach as Featured (content)</option>'
        '<option value="og">Attach as SEO / OG Image (seo)</option>'
        '<option value="companion">Attach as Companion File (keep unused)</option>'
        '</select></div>'
        '<div class="icms-col"><input type="text" name="inline_media_caption" placeholder="Optional media caption">'
        '</div>'
        "</div></div>"
        f'<label>Excerpt</label><input type="text" name="page_excerpt" value="{page_excerpt_val}">'
        f'<label>Markdown Body</label><textarea name="body_markdown">{html.escape(body_markdown_text)}</textarea>'
        '<div class="icms-row--md">'
        f'<button class="btn btn-red" type="submit">{html.escape(submit_label)}</button>'
        '<a class="btn" href="/editorial">Cancel</a></div></form></div>'
    )


def _page_matches_query(page_record: Dict[str, Any], normalized_query: str) -> bool:
    """Perform page matches query."""
    if not normalized_query:
        return True
    blob = " ".join(
        str(page_record.get(key) or "")
        for key in ("page_title", "page_slug", "page_excerpt")
    ).lower()
    return normalized_query in blob


def _filter_page_records(
    page_records: List[Dict[str, Any]],
    search_query: str,
    category_filter: str,
    type_filter: str,
    status_filter: str,
    project_filter: str = "",
) -> List[Dict[str, Any]]:
    """Filter page records."""
    normalized_query = search_query.strip().lower()
    exact_checks = (
        ("page_status", "draft", status_filter),
        ("page_type", "blog", type_filter),
        ("page_cat_uuid_fk", "", category_filter),
        ("page_project_uuid_fk", "", project_filter),
    )
    return [
        rec
        for rec in page_records
        if all((rec.get(field) or default) == expected for field, default, expected in exact_checks if expected)
        and _page_matches_query(rec, normalized_query)
    ]


def _build_editorial_status_tabs(all_pages: List[Dict[str, Any]], status_filter: str) -> str:
    """Build editorial status tabs."""
    tabs = [f'<a class="btn{" btn-red" if not status_filter else ""}" href="/editorial">All ({len(all_pages)})</a>']
    for status_name in PAGE_STATUS_OPTIONS:
        status_count = (
            sum(1 for page_entry in all_pages
            if (page_entry.get(FIELDS.PAGE_STATUS) or "draft") == status_name)
        )
        active_cls = " btn-red" if status_filter == status_name else ""
        tabs.append(
            f'<a class="btn{active_cls}" href="/editorial?status={html.escape(status_name)}">'
            f"{html.escape(status_name.title())} ({status_count})</a>"
        )
    return "".join(tabs)


def _build_editorial_table_rows(
    filtered_pages: List[Dict[str, Any]],
    category_name_map: Dict[str, str],
    project_name_map: Dict[str, str] | None = None
) -> str:
    """Build editorial table rows."""
    table_rows: List[str] = []
    for page_record in filtered_pages:
        record_uuid = html.escape(page_record[FIELDS.RECORD_UUID])
        current_status = page_record.get(FIELDS.PAGE_STATUS) or "draft"
        toggle_label = "Set Draft" if current_status == "published" else "Publish"
        category_label = html.escape(category_name_map.get(
            page_record.get(FIELDS.PAGE_CAT_UUID_FK) or "",
            "Uncategorized"
        ))
        project_label = html.escape((project_name_map or {}).get(
            page_record.get(FIELDS.PAGE_PROJECT_UUID_FK) or "",
            "-"
        ))
        updated_label = html.escape(format_pacific_display_timestamp(effective_page_timestamp(page_record)) or "-")
        safe_uuid = html.escape(str(record_uuid), quote=True)
        table_rows.append(
            f"<tr><td><div class='row-actions'>"
            f"<a class='btn' href='/editorial/edit/{safe_uuid}'>Edit</a>"
            f"<a class='btn' href='/editorial/preview/{safe_uuid}'>Preview</a>"
            f"<form method='post' action='/editorial/status/{safe_uuid}' class='icms-inline-form'>{csrf_input()}"
            f"<button class='btn' type='submit'>{toggle_label}</button></form>"
            f"<form method='post' action='/editorial/duplicate/{safe_uuid}' class='icms-inline-form'>{csrf_input()}"
            f"<button class='btn' type='submit'>Duplicate</button></form>"
            f"<form method='post' action='/editorial/delete/{safe_uuid}' class='icms-inline-form'>{csrf_input()}"
            f"<button class='btn btn-danger' type='submit'>Delete</button></form></div></td>"
            f"<td><strong>{html.escape(page_record.get(FIELDS.PAGE_TITLE) or '')}</strong><br>"
            f"<span class='icms-help'>/{html.escape(page_record.get(FIELDS.PAGE_SLUG) or '')}</span></td>"
            f"<td>{category_label}</td>"
            f"<td>{project_label}</td>"
            f"<td>{html.escape(page_record.get(FIELDS.PAGE_TYPE) or 'blog')}</td>"
            f"<td><span class='chip'>{html.escape(current_status)}</span></td>"
            f"<td>{updated_label}</td></tr>"
        )
    return "".join(table_rows)



def _render_editorial_subnav(active_key: str) -> str:
    """Render top sub-tab switcher for Editorial views."""
    return render_section_subnav(
        [
            ("posts", "/editorial", "Posts & Pages"),
            ("new", "/editorial/new", "New Post"),
            ("categories", "/editorial/categories", "Categories"),
            ("import", "/editorial/import-html", "Batch HTML Import"),
        ],
        active_key=active_key,
        aria_label="Editorial Sections",
    )


def _render_authors_subnav(active_tab: str) -> str:
    """Render top 2-tab switcher for the standalone Authors section."""
    return render_section_subnav(
        [
            ("manage", "/authors?tab=manage", "Manage & Active Author"),
            ("profiles", "/authors?tab=profiles", "Edit Profiles"),
        ],
        active_key=active_tab,
        aria_label="Authors Sections",
    )


@bp_editorial.route("/editorial")
def editorial_index() -> Any:
    """Handle GET /editorial (editorial index)."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    all_pages = crud_service.list_records("PageRecord")
    all_categories = get_editorial_categories(crud_service)
    category_name_map = {
        category_item[FIELDS.RECORD_UUID]: (category_item.get(FIELDS.CAT_NAME) or "Uncategorized")
        for category_item in all_categories
    }

    all_projects = crud_service.list_records("ProjectShowcase")
    project_name_map = {
        proj_item[FIELDS.RECORD_UUID]: (proj_item.get(FIELDS.PROJECT_TITLE) or proj_item[FIELDS.RECORD_UUID])
        for proj_item in all_projects
    }

    search_query = request.args.get("q", "").strip()
    category_filter = request.args.get("category", "").strip()
    project_filter = request.args.get("project", "").strip()
    type_filter = request.args.get("type", "").strip()
    status_filter = request.args.get("status", "").strip()
    filtered_pages = sorted(
        _filter_page_records(all_pages, search_query, category_filter, type_filter, status_filter, project_filter),
        key=lambda page_item: pacific_sort_key(effective_page_timestamp(page_item)),
        reverse=True,
    )

    status_tabs_html = _build_editorial_status_tabs(all_pages, status_filter)
    rows_html = _build_editorial_table_rows(filtered_pages, category_name_map, project_name_map)
    table_html = render_scroll_table(
        [
            "Actions",
            "Title",
            "Category",
            "Project",
            "Type",
            "Status",
            "Published (PT)"
        ], rows_html, empty_message="No matching pages."
    )

    category_options = render_category_options(all_categories, selected_uuid=category_filter)
    project_filter_options = render_select_options(
        [(
            proj_item[FIELDS.RECORD_UUID],
            proj_item.get(FIELDS.PROJECT_TITLE) or proj_item[FIELDS.RECORD_UUID]
        ) for proj_item in all_projects],
        selected_value=project_filter,
    )
    type_options = render_select_options(
        [(type_option, type_option) for type_option in PAGE_TYPE_OPTIONS], selected_value=type_filter
    )
    status_options = render_select_options(
        [(status_option, status_option) for status_option in PAGE_STATUS_OPTIONS], selected_value=status_filter
    )

    body_html = _render_editorial_subnav("posts") + (
        '<div class="card"><div class="icms-toolbar-scroll icms-mb-12">'
        '<a class="btn btn-red" href="/editorial/new">New Post / Page</a>'
        '<a class="btn" href="/editorial/import-html">Import HTML</a></div>'
        f'<div class="icms-toolbar-scroll icms-mb-12">{status_tabs_html}</div>'
        '<form class="icms-row--md icms-row--end icms-mb-12" method="get" action="/editorial">'
        '<div class="icms-col--sm"><label>Search</label><input type="text" '
        f'name="q" value="{html.escape(search_query)}" placeholder="Title or slug..."></div>'
        '<div class="icms-col--sm"><label>Category</label><select name="category"><option value="">'
        f'All Categories</option>{category_options}</select></div>'
        '<div class="icms-col--sm"><label>Project</label><select name="project"><option value="">'
        f'All Projects</option>{project_filter_options}</select></div>'
        '<div class="icms-col--xs"><label>Type</label><select name="type"><option value="">All Types</option>'
        f'{type_options}</select></div>'
        '<div class="icms-col--xs"><label>Status</label><select name="status"><option value="">All Status</option>'
        f'{status_options}</select></div>'
        '<div class="icms-row--sm icms-mb-10"><button class="btn btn-red" type="submit">Filter</button>'
        f'<a class="btn" href="/editorial">Reset</a></div></form>{table_html}</div>'
    )
    return render_admin_shell(
        "Editorial", body_html, get_dashboard_summary(paths), breadcrumb="Dashboard / Editorial",
        flash_msg=request.args.get("msg", ""), flash_level=request.args.get("level", "info"))


@bp_editorial.route("/editorial/new", methods=["GET", "POST"])
def editorial_new() -> Any:
    """Handle GET/POST /editorial/new (editorial new)."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    if request.method == "POST":
        page_title = request.form.get(FIELDS.PAGE_TITLE, "").strip()
        cat_fk = request.form.get(FIELDS.PAGE_CAT_UUID_FK) or None
        author_fk = request.form.get(FIELDS.PAGE_AUTHOR_UUID_FK) or None
        if not author_fk:
            active_author = str(crud_service.get_site_config_map().get("default_author_uuid") or "").strip()
            if active_author and crud_service.get_record("AuthorProfile", active_author):
                author_fk = active_author
        project_fk = request.form.get(FIELDS.PAGE_PROJECT_UUID_FK) or None
        featured_fk = request.form.get(FIELDS.PAGE_FEATURED_ASSET_FK) or None
        og_fk = request.form.get(FIELDS.PAGE_OG_ASSET_FK) or None
        try:
            page_type, page_status, template_key = _validate_editorial_form(
                crud_service,
                request.form.get(FIELDS.PAGE_TYPE, "blog"),
                request.form.get(FIELDS.PAGE_STATUS, "published"),
                request.form.get(FIELDS.PAGE_TEMPLATE_KEY, "scaffold_blog_post.html"),
                cat_fk,
                author_fk,
                project_fk,
                featured_fk,
                og_fk,
            )
            publish_timestamp = validate_pacific_timestamp_input(request.form.get(FIELDS.PAGE_CREATED_AT, ""))
        except ValueError as exc:
            return redirect_with_flash("/editorial/new", str(exc), "err")
        raw_slug = request.form.get(FIELDS.PAGE_SLUG, "").strip() or sanitize_slug(page_title)
        with crud_service.db.write_lock():
            page_slug = _ensure_unique_page_slug(crud_service, page_type, raw_slug)
            created_page = crud_service.create_record(
                "PageRecord",
                {
                    "page_slug": page_slug,
                    "page_title": page_title,
                    "page_type": page_type,
                    "page_cat_uuid_fk": cat_fk,
                    "page_author_uuid_fk": author_fk,
                    "page_featured_asset_fk": featured_fk,
                    "page_og_asset_fk": og_fk,
                    "page_project_uuid_fk": project_fk,
                    "page_template_key": template_key,
                    "page_excerpt": request.form.get(FIELDS.PAGE_EXCERPT, ""),
                    "page_topical_links_json": "[]",
                    "page_featured_diagram_fk": request.form.get(FIELDS.PAGE_FEATURED_DIAGRAM_FK, ""),
                    "page_status": page_status,
                    "page_created_at": publish_timestamp,
                },
                body_markdown=request.form.get("body_markdown", ""),
            )
        new_featured_fk, new_og_fk = _handle_inline_page_upload(
            paths, created_page[FIELDS.RECORD_UUID], featured_fk, og_fk
        )
        if new_featured_fk != featured_fk or new_og_fk != og_fk:
            crud_service.update_record(
                "PageRecord",
                created_page[FIELDS.RECORD_UUID],
                {"page_featured_asset_fk": new_featured_fk, "page_og_asset_fk": new_og_fk},
            )
        _persist_editorial_featured_video(paths, created_page[FIELDS.RECORD_UUID], page_title, request.form)
        return redirect_with_flash("/editorial", f"Created page: {page_title}")

    body_html = _render_editorial_subnav("new") + _render_page_form(crud_service, "New Editorial Entry", "Save Page")
    return render_admin_shell(
        "New Editorial Entry",
        body_html,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Editorial / New",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info")
    )


@bp_editorial.route("/editorial/edit/<record_uuid>", methods=["GET", "POST"])
def editorial_edit(record_uuid: str) -> Any:
    """Handle GET/POST /editorial/edit/<record_uuid> (editorial edit)."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    if request.method == "POST":
        page_title = request.form.get(FIELDS.PAGE_TITLE, "").strip()
        cat_fk = request.form.get(FIELDS.PAGE_CAT_UUID_FK) or None
        author_fk = request.form.get(FIELDS.PAGE_AUTHOR_UUID_FK) or None
        project_fk = request.form.get(FIELDS.PAGE_PROJECT_UUID_FK) or None
        featured_fk = request.form.get(FIELDS.PAGE_FEATURED_ASSET_FK) or None
        og_fk = request.form.get(FIELDS.PAGE_OG_ASSET_FK) or None
        try:
            page_type, page_status, template_key = _validate_editorial_form(
                crud_service,
                request.form.get(FIELDS.PAGE_TYPE, "blog"),
                request.form.get(FIELDS.PAGE_STATUS, "published"),
                request.form.get(FIELDS.PAGE_TEMPLATE_KEY, "scaffold_blog_post.html"),
                cat_fk,
                author_fk,
                project_fk,
                featured_fk,
                og_fk,
            )
            publish_timestamp = validate_pacific_timestamp_input(request.form.get(FIELDS.PAGE_CREATED_AT, ""))
        except ValueError as exc:
            return redirect_with_flash(f"/editorial/edit/{record_uuid}", str(exc), "err")
        raw_slug = request.form.get(FIELDS.PAGE_SLUG, "").strip() or sanitize_slug(page_title)
        featured_fk, og_fk = _handle_inline_page_upload(paths, record_uuid, featured_fk, og_fk)
        with crud_service.db.write_lock():
            page_slug = _ensure_unique_page_slug(crud_service, page_type, raw_slug, exclude_uuid=record_uuid)
            update_fields: Dict[str, Any] = {
                "page_title": page_title,
                "page_slug": page_slug,
                "page_type": page_type,
                "page_cat_uuid_fk": cat_fk,
                "page_author_uuid_fk": author_fk,
                "page_featured_asset_fk": featured_fk,
                "page_og_asset_fk": og_fk,
                "page_project_uuid_fk": project_fk,
                "page_template_key": template_key,
                "page_status": page_status,
                "page_excerpt": request.form.get(FIELDS.PAGE_EXCERPT, ""),
            }
            if publish_timestamp:
                update_fields[FIELDS.PAGE_CREATED_AT] = publish_timestamp
            crud_service.update_record(
                "PageRecord",
                record_uuid,
                update_fields,
                body_markdown=request.form.get("body_markdown", ""),
            )
        _persist_editorial_featured_video(paths, record_uuid, page_title, request.form)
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
    return render_admin_shell(
        "Edit Entry",
        _render_editorial_subnav("posts") + body_html,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Editorial / Edit",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info")
    )


@bp_editorial.route("/editorial/status/<record_uuid>", methods=["POST"])
def editorial_toggle_status(record_uuid: str) -> Any:
    """Handle POST /editorial/status/<record_uuid> (editorial toggle status)."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    existing_page = crud_service.get_record("PageRecord", record_uuid)
    if existing_page:
        current_status = (existing_page.get(FIELDS.PAGE_STATUS) or "draft").strip().lower()
        transition_map = {
            "published": "draft",
            "archived": "draft",
            "draft": "published",
            "review": "published",
        }
        next_status = transition_map.get(current_status, "draft")
        crud_service.update_record("PageRecord", record_uuid, {"page_status": next_status})
        action_note = (
            "Unarchived page to draft (publish explicitly after review)."
            if current_status == "archived"
            else f"Page status set to {next_status}."
        )
        return redirect_with_flash("/editorial", action_note)
    return redirect_with_flash("/editorial", "Page record not found.", "err")


@bp_editorial.route("/editorial/duplicate/<record_uuid>", methods=["POST"])
def editorial_duplicate(record_uuid: str) -> Any:
    """Handle POST /editorial/duplicate/<record_uuid> (editorial duplicate)."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    source_page = crud_service.get_record("PageRecord", record_uuid)
    if not source_page:
        return redirect_with_flash("/editorial", "Source page not found.", "err")

    source_body = crud_service.read_body(record_uuid)
    copy_title = f"{source_page.get(FIELDS.PAGE_TITLE) or 'Untitled'} (Copy)"
    page_type = source_page.get(FIELDS.PAGE_TYPE) or "blog"
    with crud_service.db.write_lock():
        copy_slug = _ensure_unique_page_slug(
            crud_service,
            page_type,
            f"{source_page.get(FIELDS.PAGE_SLUG) or 'page'}-copy",
        )
        crud_service.create_record(
            "PageRecord",
            {
                "page_slug": copy_slug,
                "page_title": copy_title,
                "page_type": page_type,
                "page_cat_uuid_fk": source_page.get(FIELDS.PAGE_CAT_UUID_FK),
                "page_author_uuid_fk": source_page.get(FIELDS.PAGE_AUTHOR_UUID_FK),
                "page_featured_asset_fk": source_page.get(FIELDS.PAGE_FEATURED_ASSET_FK),
                "page_og_asset_fk": source_page.get(FIELDS.PAGE_OG_ASSET_FK),
                "page_project_uuid_fk": source_page.get(FIELDS.PAGE_PROJECT_UUID_FK),
                "page_template_key": source_page.get(FIELDS.PAGE_TEMPLATE_KEY) or "scaffold_blog_post.html",
                "page_excerpt": source_page.get(FIELDS.PAGE_EXCERPT) or "",
                "page_topical_links_json": source_page.get(FIELDS.PAGE_TOPICAL_LINKS_JSON) or "[]",
                "page_featured_diagram_fk": source_page.get(FIELDS.PAGE_FEATURED_DIAGRAM_FK) or "",
                "page_status": "draft",
            },
            body_markdown=source_body.get("body_markdown") or "",
        )
    return redirect_with_flash("/editorial", f"Duplicated as draft: {copy_title}")


@bp_editorial.route("/editorial/preview/<record_uuid>")
def editorial_preview(record_uuid: str) -> Any:
    """Handle GET /editorial/preview/<record_uuid> (editorial preview)."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    page_record = crud_service.get_record("PageRecord", record_uuid)
    if not page_record:
        return redirect_with_flash("/editorial", "Page record not found.", "err")

    body_document = crud_service.read_body(record_uuid)
    rendered_html = (
        sanitize_html(body_document.get("body_html")
        or markdown_to_html(body_document.get("body_markdown") or ""))
    )
    preview_card = (
        '<div class="card"><div class="icms-row--md icms-mb-12">'
        f'<a class="btn btn-red" href="/editorial/edit/{html.escape(record_uuid)}">Edit Page</a>'
        '<a class="btn" href="/editorial">Back to Editorial</a></div>'
        f"<h2>{html.escape(page_record.get(FIELDS.PAGE_TITLE) or '')}</h2>"
        f"<p class='icms-help'>Slug: /{html.escape(page_record.get(FIELDS.PAGE_SLUG) or '')} | "
        f"Type: {html.escape(page_record.get(FIELDS.PAGE_TYPE) or 'blog')} | "
        f"Status: {html.escape(page_record.get(FIELDS.PAGE_STATUS) or 'draft')}</p>"
        f'<div class="card">{rendered_html or "<p>No body content yet.</p>"}</div></div>'
    )
    return render_admin_shell(
        "Page Preview",
        preview_card,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Editorial / Preview"
    )


@bp_editorial.route("/editorial/delete/<record_uuid>", methods=["POST"])
def editorial_delete(record_uuid: str) -> Any:
    """Handle POST /editorial/delete/<record_uuid> (editorial delete)."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    with crud_service.db.write_lock():
        cfg_map = crud_service.get_site_config_map()
        if cfg_map.get("home_article_page_uuid") == record_uuid:
            cfg_updates: Dict[str, str] = {"home_article_page_uuid": ""}
            if cfg_map.get("home_custom_section_mode") == "article":
                cfg_updates["home_custom_section_mode"] = "disabled"
            crud_service.set_site_configs(cfg_updates, group=HOME_LAYOUT_GROUP)
        crud_service.delete_record("PageRecord", record_uuid)
    return redirect_with_flash("/editorial", "Deleted page record.")


_MAX_MD2HTML_CHARS = 512_000


@bp_editorial.route("/editorial/api/md2html", methods=["POST"])
def editorial_md2html() -> Any:
    """Handle POST /editorial/api/md2html (editorial md2html)."""
    request_payload = request.get_json(silent=True)
    if request_payload is not None and not isinstance(request_payload, dict):
        return jsonify({"ok": False, "error": "Invalid JSON payload."}), 400
    raw_markdown = (
        request_payload.get("markdown", "")
        if isinstance(request_payload, dict) else request.form.get("markdown", "")
    )
    if raw_markdown is None:
        raw_markdown = ""
    if not isinstance(raw_markdown, str):
        return jsonify({"ok": False, "error": "Field 'markdown' must be a string."}), 400
    if len(raw_markdown) > _MAX_MD2HTML_CHARS:
        return jsonify({"ok": False, "error": "Markdown payload exceeds maximum allowed size."}), 413
    return jsonify({"html": sanitize_html(markdown_to_html(raw_markdown))})



def _validate_author_avatar_fk(crud_service: EntityCRUDService, avatar_uuid: Optional[str]) -> Optional[str]:
    """Validate author avatar fk."""
    clean_uuid = (avatar_uuid or "").strip()
    if not clean_uuid:
        return None
    asset = crud_service.get_record("MediaAsset", clean_uuid)
    if not asset:
        raise ValueError("Selected author avatar asset does not exist.")
    media_type = str(asset.get(FIELDS.ASSET_MEDIA_TYPE) or "").lower()
    if media_type and media_type not in {"image", "gif"}:
        raise ValueError("Author avatar must be an image or GIF asset.")
    return clean_uuid


def _render_author_form(
    action_url: str,
    submit_label: str,
    assets: List[Dict[str, Any]],
    record: Optional[Dict[str, Any]] = None,
) -> str:
    """Render author form."""
    rec = record or {}
    image_assets = [
        asset for asset in assets if str(asset.get(FIELDS.ASSET_MEDIA_TYPE) or "").lower() in {"", "image", "gif"}
    ]
    selected_avatar = rec.get(FIELDS.AUTHOR_AVATAR_ASSET_FK) or ""
    avatar_opts = ['<option value="">-- No Avatar --</option>']
    for asset in image_assets:
        rec_uuid = asset[FIELDS.RECORD_UUID]
        sel = " selected" if rec_uuid == selected_avatar else ""
        label = asset.get(FIELDS.ASSET_FILENAME) or rec_uuid
        avatar_opts.append(f'<option value="{html.escape(rec_uuid)}"{sel}>{html.escape(str(label))}</option>')

    raw_links = []
    try:
        loaded_links = json.loads(rec.get(FIELDS.AUTHOR_LINKS_JSON) or "[]")
        if isinstance(loaded_links, list):
            raw_links = loaded_links
    except (json.JSONDecodeError, TypeError) as exc:
        LOGGER.warning("Malformed author_links_json in editor form (%s); defaulting to empty list.", exc)
        raw_links = []
    links_text = format_external_links_text(raw_links)
    return (
        f'<form method="post" action="{html.escape(action_url, quote=True)}">' + csrf_input()
        + '<label>Display Name</label><input type="text" name="author_display_name" '
        f'maxlength="120" value="{html.escape(rec.get(FIELDS.AUTHOR_DISPLAY_NAME) or "")}" required>'
        + '<label>Bio</label><textarea name="author_bio" rows="4">'
        f'{html.escape(rec.get(FIELDS.AUTHOR_BIO) or "")}</textarea>'
        + f'<label>Avatar Image</label><select name="author_avatar_asset_fk">{"".join(avatar_opts)}</select>'
        + '<label>Profile Links (one per line: Label | https://example.com)</label>'
        + '<textarea name="author_links_text" rows="4" placeholder="Website | https://example.com">'
        f'{html.escape(links_text)}</textarea>'
        + f'<button class="btn btn-red" type="submit">{html.escape(submit_label)}</button></form>'
    )


def _render_authors_manage_tab(
    crud_service: EntityCRUDService,
    authors: List[Dict[str, Any]],
    active_author_uuid: str,
) -> str:
    """Render Sub-Tab 1: create, delete, and set/clear the active author."""
    post_counts: Dict[str, int] = {}
    for page_row in crud_service.list_records("PageRecord"):
        author_fk = str(page_row.get(FIELDS.PAGE_AUTHOR_UUID_FK) or "").strip() or active_author_uuid
        if author_fk:
            post_counts[author_fk] = post_counts.get(author_fk, 0) + 1

    active_name = "None"
    for item in authors:
        if item[FIELDS.RECORD_UUID] == active_author_uuid:
            active_name = item.get(FIELDS.AUTHOR_DISPLAY_NAME) or active_author_uuid
            break

    clear_active_btn = (
        f'<form class="icms-inline-form--spaced" method="post" action="/authors/active">{csrf_input()}'
        '<input type="hidden" name="active_author_uuid" value="">'
        '<button class="btn" type="submit">Clear Active Author</button></form>'
        if active_author_uuid
        else ""
    )

    rows_parts: List[str] = []
    for author_item in authors:
        rec_uuid = author_item[FIELDS.RECORD_UUID]
        safe_uuid = html.escape(rec_uuid)
        is_active = rec_uuid == active_author_uuid
        active_badge = " <span class='badge'>Active</span>" if is_active else ""
        set_active_form = (
            ""
            if is_active
            else (
                f"<form method='post' action='/authors/active'>{csrf_input()}"
                f"<input type='hidden' name='active_author_uuid' value='{safe_uuid}'>"
                "<button class='btn btn-red' type='submit'>Set Active</button></form>"
            )
        )
        rows_parts.append(
            f"<tr><td><div class='row-actions'>"
            f"{set_active_form}"
            f"<a class='btn' href='/authors?tab=profiles&amp;author_uuid={safe_uuid}'>Edit Profile</a>"
            f"<form method='post' action='/editorial/authors/delete/{safe_uuid}'>{csrf_input()}"
            f"<button class='btn btn-danger' type='submit'>Delete</button></form>"
            f"</div></td>"
            f"<td>{html.escape(author_item.get(FIELDS.AUTHOR_DISPLAY_NAME) or '')}{active_badge}</td>"
            f"<td>{post_counts.get(rec_uuid, 0)}</td>"
            f"<td>{html.escape((author_item.get(FIELDS.AUTHOR_BIO) or '')[:140])}</td></tr>"
        )

    create_form = (
        '<form method="post" action="/authors">' + csrf_input()
        + '<label>Display Name</label><input type="text" name="author_display_name" maxlength="120" required>'
        + '<label>Short Bio (optional)</label><textarea name="author_bio" rows="2"></textarea>'
        + '<button class="btn btn-red" type="submit">Create Author</button></form>'
    )
    return (
        '<div class="card"><h2>Manage &amp; Active Author</h2>'
        f'<p class="muted">Active Author: <strong>{html.escape(active_name)}</strong>. '
        'When an active author is set, new posts link to their profile feed and display their byline on '
        f'post feeds and post headers.{clear_active_btn}</p>{create_form}</div>'
        + '<div class="card">'
        + render_scroll_table(
            ["Actions", "Display Name", "Posts", "Bio"],
            "".join(rows_parts),
            empty_message="No authors yet.",
        )
        + "</div>"
    )


def _render_authors_profiles_tab(
    crud_service: EntityCRUDService,
    authors: List[Dict[str, Any]],
    selected_uuid: str,
) -> str:
    """Render Sub-Tab 2: select and edit an author profile (bio, avatar, links)."""
    if not authors:
        return (
            '<div class="card"><h2>Edit Author Profiles</h2>'
            '<p class="muted">No authors yet. Create one in '
            '<a href="/authors?tab=manage">Manage &amp; Active Author</a> first.</p></div>'
        )
    chosen = next((row for row in authors if row[FIELDS.RECORD_UUID] == selected_uuid), authors[0])
    chosen_uuid = chosen[FIELDS.RECORD_UUID]
    opts: List[str] = []
    for item in authors:
        uid = item[FIELDS.RECORD_UUID]
        sel = " selected" if uid == chosen_uuid else ""
        label = html.escape(item.get(FIELDS.AUTHOR_DISPLAY_NAME) or uid)
        opts.append(f'<option value="{html.escape(uid)}"{sel}>{label}</option>')
    picker = (
        '<form method="get" action="/authors" class="icms-row--sm">'
        '<input type="hidden" name="tab" value="profiles">'
        f'<label>Select Author Profile</label><select name="author_uuid">{"".join(opts)}</select>'
        '<button class="btn" type="submit">Load Profile</button></form>'
    )
    form_html = _render_author_form(
        f"/editorial/authors/edit/{chosen_uuid}",
        "Save Profile",
        crud_service.list_records("MediaAsset"),
        record=chosen,
    )
    return f'<div class="card"><h2>Edit Author Profile</h2>{picker}{form_html}</div>'


@bp_editorial.route("/authors", methods=["GET", "POST"])
@bp_editorial.route("/editorial/authors", methods=["GET", "POST"])
def editorial_authors() -> Any:
    """Handle GET/POST /authors (1 main section with Manage & Edit Profiles sub-tabs)."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    if request.method == "POST":
        display_name = request.form.get(FIELDS.AUTHOR_DISPLAY_NAME, "").strip()[:120]
        if not display_name:
            return redirect_with_flash("/authors?tab=manage", "Author display name is required.", "err")
        try:
            avatar_fk = _validate_author_avatar_fk(crud_service, request.form.get(FIELDS.AUTHOR_AVATAR_ASSET_FK))
        except ValueError as exc:
            return redirect_with_flash("/authors?tab=manage", str(exc), "err")
        links = parse_external_links_text(request.form.get("author_links_text", "")[:4000])
        crud_service.create_record(
            "AuthorProfile",
            {
                "author_display_name": display_name,
                "author_bio": request.form.get(FIELDS.AUTHOR_BIO, "").strip()[:2000],
                "author_avatar_asset_fk": avatar_fk,
                "author_links_json": json.dumps(links),
            },
        )
        return redirect_with_flash("/authors?tab=manage", f"Created author '{display_name}'.")

    active_tab = "profiles" if request.args.get("tab", "").strip().lower() == "profiles" else "manage"
    authors = crud_service.list_records("AuthorProfile")
    active_author_uuid = str(crud_service.get_site_config_map().get("default_author_uuid") or "").strip()
    if active_tab == "profiles":
        selected_uuid = request.args.get("author_uuid", "").strip()
        content_html = _render_authors_profiles_tab(crud_service, authors, selected_uuid)
    else:
        content_html = _render_authors_manage_tab(crud_service, authors, active_author_uuid)

    return render_admin_shell(
        "Authors",
        _render_authors_subnav(active_tab) + content_html,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Authors",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_editorial.route("/authors/active", methods=["POST"])
@bp_editorial.route("/editorial/authors/active", methods=["POST"])
def editorial_authors_set_active() -> Any:
    """Set or clear the active author profile in SiteConfig."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    chosen_uuid = request.form.get("active_author_uuid", "").strip()
    if chosen_uuid:
        author_rec = crud_service.get_record("AuthorProfile", chosen_uuid)
        if not author_rec:
            return redirect_with_flash("/authors?tab=manage", "Selected author not found.", "err")
        crud_service.set_site_configs({"default_author_uuid": chosen_uuid}, group="identity")
        label = author_rec.get(FIELDS.AUTHOR_DISPLAY_NAME) or chosen_uuid
        return redirect_with_flash("/authors?tab=manage", f"Set active author to '{label}'.")
    crud_service.set_site_configs({"default_author_uuid": ""}, group="identity")
    return redirect_with_flash("/authors?tab=manage", "Cleared active author.")


@bp_editorial.route("/authors/edit/<record_uuid>", methods=["GET", "POST"])
@bp_editorial.route("/editorial/authors/edit/<record_uuid>", methods=["GET", "POST"])
def editorial_authors_edit(record_uuid: str) -> Any:
    """Handle GET/POST /editorial/authors/edit/<record_uuid> inside the Edit Profiles sub-tab."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    rec = crud_service.get_record("AuthorProfile", record_uuid)
    if not rec:
        return redirect_with_flash("/authors?tab=profiles", "Author not found.", "err")

    if request.method == "POST":
        display_name = request.form.get(FIELDS.AUTHOR_DISPLAY_NAME, "").strip()[:120]
        if not display_name:
            return redirect_with_flash(
                f"/authors?tab=profiles&author_uuid={record_uuid}",
                "Author display name is required.",
                "err",
            )
        try:
            avatar_fk = _validate_author_avatar_fk(crud_service, request.form.get(FIELDS.AUTHOR_AVATAR_ASSET_FK))
        except ValueError as exc:
            return redirect_with_flash(f"/authors?tab=profiles&author_uuid={record_uuid}", str(exc), "err")
        links = parse_external_links_text(request.form.get("author_links_text", "")[:4000])
        crud_service.update_record(
            "AuthorProfile",
            record_uuid,
            {
                "author_display_name": display_name,
                "author_bio": request.form.get(FIELDS.AUTHOR_BIO, "").strip()[:2000],
                "author_avatar_asset_fk": avatar_fk,
                "author_links_json": json.dumps(links),
            },
        )
        return redirect_with_flash(
            f"/authors?tab=profiles&author_uuid={record_uuid}",
            f"Updated author '{display_name}'.",
        )

    form_html = _render_author_form(
        f"/editorial/authors/edit/{record_uuid}",
        "Save Profile",
        crud_service.list_records("MediaAsset"),
        record=rec,
    )
    body_html = (
        _render_authors_subnav("profiles")
        + f'<div class="card"><h2>Edit Author</h2>{form_html}'
        + ' <a class="btn" href="/authors?tab=manage">Back to Authors</a></div>'
    )
    return render_admin_shell(
        "Edit Author",
        body_html,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Authors / Edit",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_editorial.route("/authors/delete/<record_uuid>", methods=["POST"])
@bp_editorial.route("/editorial/authors/delete/<record_uuid>", methods=["POST"])
def editorial_authors_delete(record_uuid: str) -> Any:
    """Handle POST /editorial/authors/delete/<record_uuid> (editorial authors delete)."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    with crud_service.db.write_lock():
        if not crud_service.get_record("AuthorProfile", record_uuid):
            return redirect_with_flash("/authors?tab=manage", "Author not found.", "err")
        detach_pages = {
            page_row[FIELDS.RECORD_UUID]: {"page_author_uuid_fk": None}
            for page_row in crud_service.list_records("PageRecord")
            if page_row.get(FIELDS.PAGE_AUTHOR_UUID_FK) == record_uuid
        }
        if detach_pages:
            crud_service.db.batch_update_records("PageRecord", detach_pages)
        crud_service.delete_record("AuthorProfile", record_uuid)
        if str(crud_service.get_site_config_map().get("default_author_uuid") or "").strip() == record_uuid:
            crud_service.set_site_configs({"default_author_uuid": ""}, group="identity")
    return redirect_with_flash("/authors?tab=manage", "Author deleted.")


def _render_import_results_table(report: Optional[Dict[str, Any]]) -> str:
    """Render import results table."""
    if not report:
        return ""
    rows: List[str] = []
    for item in report.get("results", []):
        fname = html.escape(str(item.get("filename", "")))
        status = html.escape(str(item.get("status", "")))
        if item.get("status") == "imported":
            rec_id = html.escape(str(item.get(FIELDS.RECORD_UUID, "")))
            title = html.escape(str(item.get("title", "")))
            slug = html.escape(str(item.get("slug", "")))
            detail = (
                f'<a class="becss-inline-link" href="/editorial/edit/{html.escape(str(rec_id), quote=True)}">'
                f'{title}</a> (<code>{slug}</code>)'
            )
        else:
            detail = html.escape(str(item.get("error", "Skipped")))
        rows.append(f"<tr><td><code>{fname}</code></td><td>{status}</td><td>{detail}</td></tr>")
    summary = (
        f'<p class="muted">Imported: <strong>{report.get("imported_count", 0)}</strong> | '
        f'Skipped: <strong>{report.get("failed_count", 0)}</strong></p>'
    )
    table = render_scroll_table(["File", "Status", "Details"], "".join(rows), empty_message="No files processed.")
    return f'<div class="card"><h2>Import Results</h2>{summary}{table}</div>'


@bp_editorial.route("/editorial/import-html", methods=["GET", "POST"])
def editorial_import_html() -> Any:
    """Handle GET/POST /editorial/import-html (editorial import html)."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    report: Optional[Dict[str, Any]] = None
    flash_msg = ""
    flash_level = "info"

    if request.method == "POST":
        try:
            file_pairs = extract_multi_uploads(paths, "html_files", allowed_exts=[".html", ".htm"])
            report = batch_import_html_pages(
                paths,
                file_pairs,
                category_uuid=request.form.get(FIELDS.PAGE_CAT_UUID_FK) or None,
                author_uuid=request.form.get(FIELDS.PAGE_AUTHOR_UUID_FK) or None,
                page_type=request.form.get(FIELDS.PAGE_TYPE, "page"),
                page_status=request.form.get(FIELDS.PAGE_STATUS, "draft"),
                template_key=request.form.get(FIELDS.PAGE_TEMPLATE_KEY, "scaffold_content_page.html"),
            )
            flash_msg = f"Imported {report['imported_count']} HTML page(s), skipped {report['failed_count']}."
            flash_level = "info" if report["imported_count"] > 0 else "err"
        except ValueError as exc:
            flash_msg = str(exc)
            flash_level = "err"

    all_categories = get_editorial_categories(crud_service)
    all_authors = crud_service.list_records("AuthorProfile")
    cat_opts = render_category_options(all_categories)
    default_author_uuid = str(crud_service.get_site_config_map().get("default_author_uuid") or "").strip()
    author_opts = render_select_options(
        [(
            item[FIELDS.RECORD_UUID],
            item.get(FIELDS.AUTHOR_DISPLAY_NAME) or item[FIELDS.RECORD_UUID]
        ) for item in all_authors],
        selected_value=default_author_uuid or None,
    )
    type_opts = render_select_options([(opt, opt) for opt in PAGE_TYPE_OPTIONS], selected_value="page")
    status_opts = render_select_options([(opt, opt) for opt in PAGE_STATUS_OPTIONS], selected_value="draft")
    tpl_opts = render_select_options(list(PAGE_TEMPLATE_OPTIONS), selected_value="scaffold_content_page.html")

    form_html = (
        _render_editorial_subnav("import")
        + '<div class="card"><h2>Batch Import HTML into Pages</h2>'
        '<p class="muted">Upload one or more <code>.html</code> / <code>.htm</code> files. '
        'Titles derive from <code>&lt;title&gt;</code>, first <code>&lt;h1&gt;</code>, or filename; bodies '
        'are sanitized automatically.</p>'
        '<form method="post" action="/editorial/import-html" enctype="multipart/form-data">' + csrf_input() + ''
        + render_server_file_picker(
            "html_files",
            label="HTML Files (.html, .htm)",
            accept=".html,.htm",
            multiple=True,
            required=True,
            button_label="Browse HTML Files",
        ) +
        '<label>Category</label><select name="page_cat_uuid_fk"><option value="">Default (Uncategorized)</option>'
        f'{cat_opts}</select>'
        f'<label>Author</label><select name="page_author_uuid_fk"><option value="">None</option>{author_opts}</select>'
        f'<label>Page Type</label><select name="page_type">{type_opts}</select>'
        f'<label>Status</label><select name="page_status">{status_opts}</select>'
        f'<label>Template</label><select name="page_template_key">{tpl_opts}</select>'
        '<div class="icms-row--sm"><button class="btn btn-red" type="submit">Import HTML Files</button>'
        '<a class="btn" href="/editorial">Back to Editorial</a></div></form></div>'
        + _render_import_results_table(report)
    )
    return render_admin_shell(
        "Import HTML Pages",
        form_html,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Editorial / Import HTML",
        flash_msg=flash_msg,
        flash_level=flash_level,
    )


def _serialize_editorial_authors(crud_service: EntityCRUDService) -> List[Dict[str, Any]]:
    """Return AuthorProfile rows formatted for the in-editor overlay modal."""
    authors: List[Dict[str, Any]] = []
    for author_item in crud_service.list_records("AuthorProfile"):
        authors.append(
            {
                "record_uuid": author_item[FIELDS.RECORD_UUID],
                "author_display_name": author_item.get(FIELDS.AUTHOR_DISPLAY_NAME) or "",
                "author_bio": author_item.get(FIELDS.AUTHOR_BIO) or "",
                "author_links_text": format_external_links_text(author_item.get(FIELDS.AUTHOR_LINKS_JSON)),
            }
        )
    authors.sort(key=lambda item: item[FIELDS.AUTHOR_DISPLAY_NAME].lower())
    return authors


@bp_editorial.route("/editorial/api/authors", methods=["GET", "POST"])
def editorial_api_authors() -> Any:
    """List or create AuthorProfile records via JSON for the in-editor overlay modal."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    if request.method == "GET":
        return jsonify({"ok": True, "authors": _serialize_editorial_authors(crud_service)})

    display_name = request.form.get(FIELDS.AUTHOR_DISPLAY_NAME, "").strip()[:120]
    if not display_name:
        return jsonify({"ok": False, "error": "Author display name is required."}), 400
    links = parse_external_links_text(request.form.get("author_links_text", "")[:4000])
    with crud_service.db.write_lock():
        created = crud_service.create_record(
            "AuthorProfile",
            {
                "author_display_name": display_name,
                "author_bio": request.form.get(FIELDS.AUTHOR_BIO, "").strip()[:2000],
                "author_avatar_asset_fk": None,
                "author_links_json": json.dumps(links),
            },
        )
    return (
        jsonify(
            {
                "ok": True,
                "author": {
                    "record_uuid": created[FIELDS.RECORD_UUID],
                    "author_display_name": display_name,
                },
                "authors": _serialize_editorial_authors(crud_service),
            }
        ),
        201,
    )


@bp_editorial.route("/editorial/api/authors/<record_uuid>", methods=["POST"])
def editorial_api_author_update(record_uuid: str) -> Any:
    """Update an existing AuthorProfile via JSON for the in-editor overlay modal."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    display_name = request.form.get(FIELDS.AUTHOR_DISPLAY_NAME, "").strip()[:120]
    if not display_name:
        return jsonify({"ok": False, "error": "Author display name is required."}), 400
    links = parse_external_links_text(request.form.get("author_links_text", "")[:4000])
    with crud_service.db.write_lock():
        existing = crud_service.get_record("AuthorProfile", record_uuid)
        if not existing:
            return jsonify({"ok": False, "error": "Author not found."}), 404
        crud_service.update_record(
            "AuthorProfile",
            record_uuid,
            {
                "author_display_name": display_name,
                "author_bio": request.form.get(FIELDS.AUTHOR_BIO, "").strip()[:2000],
                "author_links_json": json.dumps(links),
            },
        )
    return jsonify(
        {
            "ok": True,
            "author": {"record_uuid": record_uuid, "author_display_name": display_name},
            "authors": _serialize_editorial_authors(crud_service),
        }
    )

# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Web View Renderer: Editorial Admin Workspace HTML Builders.
Extracted from bp_editorial.py (V538 / TD-04b) to separate pure HTML view
rendering from Flask route controllers while preserving all blueprint routes.
"""

from __future__ import annotations

import html
import json
import logging
from typing import Any, Dict, List, Optional, Tuple

from src.domain.dom_projects import format_external_links_text
from src.infra.inf_schema_fields import FIELDS
from src.infra.inf_time import (
    effective_page_timestamp,
    format_pacific_display_timestamp,
    normalize_pacific_timestamp,
    pacific_now_str,
)
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_videos import VideoHubService
from src.web.blueprints.bp_editorial_categories import (
    get_editorial_categories,
    render_category_options,
)
from src.web.ui_components import render_section_subnav, render_select_options, render_server_file_picker
from src.web.web_admin_shell_renderer import csrf_input, render_scroll_table

LOGGER = logging.getLogger(__name__)

CMS_EDITORIAL_PAGE_STATUS_OPTIONS = ("published", "draft", "review", "archived")
CMS_EDITORIAL_PAGE_TYPE_OPTIONS = ("blog", "page", "article")
CMS_EDITORIAL_PAGE_TEMPLATE_OPTIONS = (
    ("scaffold_blog_post.html", "Blog Post / Article"),
    ("scaffold_content_page.html", "Standalone Content Page"),
    ("scaffold_document.html", "Technical Document"),
)


def format_cms_editorial_asset_option_pairs(
    asset_records: List[Dict[str, Any]],
    preferred_domains: Tuple[str, ...],
) -> List[Tuple[str, str]]:
    """Sort and format MediaAsset records into (uuid, label) pairs prioritized by domain."""
    def _sort_key(asset_item: Dict[str, Any]) -> Tuple[int, str]:
        """Compute deterministic domain-priority and filename sort key."""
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


def render_cms_editorial_featured_video_selector_column(
    crud_service: EntityCRUDService,
    page_uuid: str,
) -> str:
    """Render the Featured Video selector (Media Library + Video Hub) and quick YouTube field."""
    video_svc = VideoHubService(crud_service.paths)
    videos = video_svc.list_videos()
    media_assets = crud_service.list_records("MediaAsset")
    selected_vid = video_svc.get_editorial_featured_video(page_uuid) if page_uuid else ""
    pairs: List[Tuple[str, str]] = []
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


def build_cms_editorial_page_form_select_options(
    crud_service: EntityCRUDService,
    current_page: Dict[str, Any],
) -> Dict[str, str]:
    """Assemble rendered <option> markup for editorial page composer select controls."""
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
            author_item.get(FIELDS.AUTHOR_DISPLAY_NAME) or author_item[FIELDS.RECORD_UUID],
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
            format_cms_editorial_asset_option_pairs(image_assets, ("content", "site", "branding", "seo", "theme")),
            selected_value=current_page.get(FIELDS.PAGE_FEATURED_ASSET_FK),
        ),
        "og_asset": render_select_options(
            format_cms_editorial_asset_option_pairs(image_assets, ("seo", "branding", "content", "site")),
            selected_value=current_page.get(FIELDS.PAGE_OG_ASSET_FK),
        ),
        "project": render_select_options(project_pairs, selected_value=current_page.get(FIELDS.PAGE_PROJECT_UUID_FK)),
        "type": render_select_options(
            [(type_value, type_value) for type_value in CMS_EDITORIAL_PAGE_TYPE_OPTIONS],
            selected_value=current_page.get(FIELDS.PAGE_TYPE) or "blog",
        ),
        "status": render_select_options(
            [(status_value, status_value) for status_value in CMS_EDITORIAL_PAGE_STATUS_OPTIONS],
            selected_value=current_page.get(FIELDS.PAGE_STATUS) or "published",
        ),
        "template": render_select_options(
            list(CMS_EDITORIAL_PAGE_TEMPLATE_OPTIONS),
            selected_value=current_page.get(FIELDS.PAGE_TEMPLATE_KEY) or "scaffold_blog_post.html",
        ),
    }


def render_cms_editorial_page_composer_form(
    crud_service: EntityCRUDService,
    heading_text: str,
    submit_label: str,
    page_record: Optional[Dict[str, Any]] = None,
    body_markdown_text: str = "",
) -> str:
    """Render the editorial page creation/edit form card."""
    current_page = page_record or {}
    select_opts = build_cms_editorial_page_form_select_options(crud_service, current_page)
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
        + render_cms_editorial_featured_video_selector_column(crud_service, page_uuid_val)
        + "</div>"
        '<div class="icms-subbox">'
        '<label>Inline Upload &amp; Attach Media (optional)</label>'
        '<div class="icms-row">'
        '<div class="icms-col">' + render_server_file_picker(
            "inline_media_file",
            button_label="Browse Media Files",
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


def render_cms_editorial_status_filter_tabs(all_pages: List[Dict[str, Any]], status_filter: str) -> str:
    """Render status filter tab buttons with live record counts for the editorial index."""
    tabs = [f'<a class="btn{" btn-red" if not status_filter else ""}" href="/editorial">All ({len(all_pages)})</a>']
    for status_name in CMS_EDITORIAL_PAGE_STATUS_OPTIONS:
        status_count = sum(
            1 for page_entry in all_pages
            if (page_entry.get(FIELDS.PAGE_STATUS) or "draft") == status_name
        )
        active_cls = " btn-red" if status_filter == status_name else ""
        tabs.append(
            f'<a class="btn{active_cls}" href="/editorial?status={html.escape(status_name)}">'
            f"{html.escape(status_name.title())} ({status_count})</a>"
        )
    return "".join(tabs)


def render_cms_editorial_index_table_rows(
    filtered_pages: List[Dict[str, Any]],
    category_name_map: Dict[str, str],
    project_name_map: Dict[str, str] | None = None,
) -> str:
    """Render HTML table rows for the editorial pages index listing."""
    table_rows: List[str] = []
    for page_record in filtered_pages:
        record_uuid = html.escape(page_record[FIELDS.RECORD_UUID])
        current_status = page_record.get(FIELDS.PAGE_STATUS) or "draft"
        toggle_label = "Set Draft" if current_status == "published" else "Publish"
        category_label = html.escape(category_name_map.get(
            page_record.get(FIELDS.PAGE_CAT_UUID_FK) or "",
            "Uncategorized",
        ))
        project_label = html.escape((project_name_map or {}).get(
            page_record.get(FIELDS.PAGE_PROJECT_UUID_FK) or "",
            "-",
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


def render_cms_editorial_author_profile_form(
    action_url: str,
    submit_label: str,
    assets: List[Dict[str, Any]],
    record: Optional[Dict[str, Any]] = None,
) -> str:
    """Render the author profile create/edit HTML form."""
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


def render_cms_editorial_html_import_results_table(report: Optional[Dict[str, Any]]) -> str:
    """Render the batch HTML import summary and results table card."""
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



def render_cms_editorial_subnav(active_key: str) -> str:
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


def render_cms_authors_subnav(active_tab: str) -> str:
    """Render top 2-tab switcher for the standalone Authors section."""
    return render_section_subnav(
        [
            ("manage", "/authors?tab=manage", "Manage & Active Author"),
            ("profiles", "/authors?tab=profiles", "Edit Profiles"),
        ],
        active_key=active_tab,
        aria_label="Authors Sections",
    )


def render_cms_authors_manage_tab(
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


def render_cms_authors_profiles_tab(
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
    form_html = render_cms_editorial_author_profile_form(
        f"/editorial/authors/edit/{chosen_uuid}",
        "Save Profile",
        crud_service.list_records("MediaAsset"),
        record=chosen,
    )
    return f'<div class="card"><h2>Edit Author Profile</h2>{picker}{form_html}</div>'


__all__ = [
    "CMS_EDITORIAL_PAGE_STATUS_OPTIONS",
    "CMS_EDITORIAL_PAGE_TEMPLATE_OPTIONS",
    "CMS_EDITORIAL_PAGE_TYPE_OPTIONS",
    "build_cms_editorial_page_form_select_options",
    "format_cms_editorial_asset_option_pairs",
    "render_cms_editorial_author_profile_form",
    "render_cms_editorial_featured_video_selector_column",
    "render_cms_editorial_html_import_results_table",
    "render_cms_editorial_index_table_rows",
    "render_cms_editorial_page_composer_form",
    "render_cms_editorial_status_filter_tabs",
    "render_cms_editorial_subnav",
    "render_cms_authors_subnav",
    "render_cms_authors_manage_tab",
    "render_cms_authors_profiles_tab",
]

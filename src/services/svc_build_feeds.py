# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service Collaborator: Category Feeds, Pagination, Author Profiles & Gallery Rendering.
Extracted from svc_site_builder.py (TDM-01). Zero Flask imports permitted in this module.
"""

from __future__ import annotations
import logging

import json
from typing import Any, Dict, List, Optional, Tuple

from src.domain.dom_card_renderer import render_feed_card
from src.infra.inf_time import effective_page_timestamp, format_pacific_date, pacific_sort_key
from src.domain.dom_security import escape_user_text, is_published_status, safe_int, sanitize_slug, sanitize_url
from src.domain.dom_gallery import (
    GALLERY_GRID_PAGE_SIZE,
    GALLERY_SOURCE_LABELS,
    image_slug_for_asset,
    normalize_gallery_hero_mode,
    normalize_gallery_source_mode,
    normalize_gallery_visibility,
    render_gallery_hero_html,
    render_gallery_pagination_html,
    resolve_asset_public_src,
)
from src.domain.dom_strategy_renderers import BuildContext, TAXONOMY_SKELETONS
from src.domain.dom_token_engine import render_template
from src.infra.inf_schema_fields import FIELDS

CATEGORY_FEED_PAGE_SIZE = 12


LOGGER = logging.getLogger(__name__)

def build_category_page_cards(
    category_record: Dict[str, Any],
    category_slug_value: str,
    page_records: List[Dict[str, Any]],
    build_ctx: BuildContext,
    active_theme: str,
    rel_prefix: str,
) -> List[str]:
    """Render sorted published feed cards belonging to a single category."""
    category_cards: List[str] = []
    category_uuid_value = category_record[FIELDS.RECORD_UUID]
    category_name_value = category_record.get(FIELDS.CAT_NAME) or ""
    sorted_cat_pages = sorted(
        [
            page_item
            for page_item in page_records
            if page_item.get(FIELDS.PAGE_CAT_UUID_FK) == category_uuid_value
            and is_published_status(page_item.get(FIELDS.PAGE_STATUS))
        ],
        key=lambda page_item: pacific_sort_key(effective_page_timestamp(page_item)),
        reverse=True,
    )
    for page_record in sorted_cat_pages:
        prefix_dir = "page" if (page_record.get(FIELDS.PAGE_TYPE) or "blog").strip().lower() == "page" else "blog"
        page_slug_value = sanitize_slug(
            page_record.get(FIELDS.PAGE_SLUG),
            fallback=sanitize_slug(page_record[FIELDS.RECORD_UUID])
        )
        category_cards.append(
            render_feed_card(
                title=page_record.get(FIELDS.PAGE_TITLE) or "",
                href=f"{rel_prefix}{prefix_dir}/{category_slug_value}/{page_slug_value}/index.html",
                category_label=category_name_value,
                excerpt=page_record.get(FIELDS.PAGE_EXCERPT) or "",
                featured_asset_filename=build_ctx.asset_filename(page_record.get(FIELDS.PAGE_FEATURED_ASSET_FK)),
                theme_name=active_theme,
                rel_prefix=rel_prefix,
                author_name=build_ctx.author_name(build_ctx.effective_author_uuid(page_record)),
                timestamp_iso=effective_page_timestamp(page_record),
            )
        )
    return category_cards


def build_pagination_pills(
    current_page_index: int,
    total_page_count: int,
    category_slug_value: str,
    rel_to_root: str,
) -> str:
    """Render BECSS pagination pills for multi-page category feeds."""
    if total_page_count <= 1:
        return ""
    pagination_pills: List[str] = []
    for feed_page_number in range(1, total_page_count + 1):
        page_href = (
            f"{rel_to_root}category/{category_slug_value}/index.html"
            if feed_page_number == 1
            else f"{rel_to_root}category/{category_slug_value}/page/{feed_page_number}/index.html"
        )
        active_class = " is-active" if feed_page_number == current_page_index else ""
        pagination_pills.append(f'<a class="becss-pill{active_class}" href="{page_href}">Page {feed_page_number}</a>')
    return "".join(pagination_pills)


def _render_doc_category_row(
    doc_rec: Dict[str, Any],
    category_slug_value: str,
    specs_by_doc: Dict[str, Any],
) -> Tuple[str, str]:
    """Render doc category row."""
    doc_slug = sanitize_slug(doc_rec.get(FIELDS.DOC_SLUG), fallback=sanitize_slug(doc_rec[FIELDS.RECORD_UUID]))
    href = f"../../docs/{category_slug_value}/{doc_slug}/index.html"
    spec = specs_by_doc.get(doc_rec[FIELDS.RECORD_UUID]) or {}
    source_mode = (doc_rec.get(FIELDS.DOC_SOURCE_MODE) or "import").strip().lower()
    fmt_label = (doc_rec.get(FIELDS.DOC_FORMAT) or "markdown").upper()
    if source_mode == "external":
        fmt_label = f"{fmt_label} · EXT"
    meta_parts = [
        part for part in (
            f"v{spec[FIELDS.SPEC_VERSION]}" if spec.get(FIELDS.SPEC_VERSION) else "",
            f"R{spec[FIELDS.SPEC_RELEASE_VER]}" if spec.get(FIELDS.SPEC_RELEASE_VER) else "",
            str(spec[FIELDS.SPEC_AUTHOR]) if spec.get(FIELDS.SPEC_AUTHOR) else "",
        ) if part
    ]
    meta_badge = " / ".join(meta_parts) if meta_parts else (doc_rec.get(FIELDS.DOC_STATUS) or "published").upper()
    title_esc = escape_user_text(doc_rec.get(FIELDS.DOC_TITLE) or "")
    fmt_key = escape_user_text(str(doc_rec.get(FIELDS.DOC_FORMAT) or "markdown").lower())
    search_blob = escape_user_text(f"{doc_rec.get(FIELDS.DOC_TITLE) or ''} {fmt_label} {meta_badge}".lower())
    row_html = (
        f'<tr data-doc-format="{fmt_key}" data-doc-search="{search_blob}">'
        f'<td>{safe_int(doc_rec.get(FIELDS.DOC_TOC_ORDER), 0)}</td>'
        f'<td><a href="{href}">{title_esc}</a></td>'
        f'<td><span class="becss-pill">{escape_user_text(fmt_label)}</span></td>'
        f'<td><span class="becss-pill">{escape_user_text(meta_badge)}</span></td></tr>'
    )
    return f'<div><a href="{href}">{title_esc}</a></div>', row_html


def render_doc_category_feed(
    category_record: Dict[str, Any],
    category_slug_value: str,
    snapshot: Dict[str, Any],
) -> Tuple[str, int]:
    """Render a documentation category TOC and table feed."""
    build_ctx: BuildContext = snapshot["build_ctx"]
    cat_uuid = category_record[FIELDS.RECORD_UUID]
    cat_name = category_record.get(FIELDS.CAT_NAME) or ""
    matching_docs = sorted(
        [
            doc_row for doc_row in snapshot["documents"]
            if doc_row.get(FIELDS.DOC_CAT_UUID_FK) == cat_uuid
                and (doc_row.get(FIELDS.DOC_STATUS) or "published") == "published"
        ],
        key=lambda row: (safe_int(row.get(FIELDS.DOC_TOC_ORDER), 0), row.get(FIELDS.DOC_TITLE) or ""),
    )
    specs_by_doc = snapshot["specs_by_doc"]
    toc_links: List[str] = []
    index_rows: List[str] = []
    for doc_rec in matching_docs:
        toc_link, row_html = _render_doc_category_row(doc_rec, category_slug_value, specs_by_doc)
        toc_links.append(toc_link)
        index_rows.append(row_html)
    tokens = build_ctx.base_tokens("../../", category_record.get(FIELDS.CAT_DESCRIPTION) or "")
    tokens.update(
        {
            "FEED_TITLE": escape_user_text(cat_name),
            "BREADCRUMBS": (
                '<a href="../../index.html">Home</a> / '
                '<a href="../../categories/index.html">Categories</a> / '
                f"{escape_user_text(cat_name)}"
            ),
            "DOC_ACTIONS": '<a class="becss-pill" href="../../docs/index.html">All Docs</a>',
            "DOC_SIDEBAR_TOC": "\n".join(toc_links) or "<div>No documents in this category.</div>",
            "DOC_INDEX_ROWS": "\n".join(index_rows) or '<tr><td colspan="4">No documents in this category.</td></tr>',
        }
    )
    rendered = render_template(
        build_ctx.load_template(TAXONOMY_SKELETONS["documentation"]["feed"]), tokens, strict=True
    )
    return rendered, len(matching_docs)


def _build_editorial_sibling_pills(
    active_categories: List[Dict[str, Any]],
    current_cat_uuid: str,
    rel_prefix: str,
) -> str:
    """Build editorial sibling pills."""
    editorial_cats = [
        cat_item
        for cat_item in active_categories
        if (cat_item.get(FIELDS.CAT_ARCHETYPE_ID) or "editorial").strip().lower() == "editorial"
    ]
    sibling_pills = [f'<a class="becss-pill" href="{rel_prefix}blog/index.html">All</a>']
    for cat_item in editorial_cats:
        item_slug = sanitize_slug(cat_item.get(FIELDS.CAT_SLUG), fallback=sanitize_slug(cat_item[FIELDS.RECORD_UUID]))
        active_cls = " is-active" if cat_item[FIELDS.RECORD_UUID] == current_cat_uuid else ""
        sibling_pills.append(
            f'<a class="becss-pill{active_cls}" href="{rel_prefix}category/{item_slug}/index.html">'
            f'{escape_user_text(cat_item.get(FIELDS.CAT_NAME) or "")}</a>'
        )
    return "".join(sibling_pills)


def _build_parent_category_crumb(
    category_record: Dict[str, Any],
    build_ctx: BuildContext,
    rel_prefix: str,
) -> str:
    """Build parent category crumb."""
    parent_uuid = category_record.get(FIELDS.CAT_PARENT_UUID_FK)
    parent_cat = build_ctx.categories_by_uuid.get(parent_uuid) if parent_uuid else None
    if not parent_cat or not parent_cat.get(FIELDS.CAT_ACTIVE, True):
        return ""
    if (parent_cat.get(FIELDS.CAT_ARCHETYPE_ID) or "editorial").strip().lower() != "editorial":
        return ""
    parent_slug = sanitize_slug(parent_cat.get(FIELDS.CAT_SLUG), fallback=sanitize_slug(parent_cat[FIELDS.RECORD_UUID]))
    return (
        f'<a href="{rel_prefix}category/{parent_slug}/index.html">'
        f'{escape_user_text(parent_cat.get(FIELDS.CAT_NAME) or "")}</a> / '
    )


def render_paginated_category_pages(
    category_record: Dict[str, Any],
    category_slug_value: str,
    category_name_value: str,
    all_category_cards: List[str],
    active_categories: List[Dict[str, Any]],
    page_records: List[Dict[str, Any]],
    build_ctx: BuildContext,
    active_theme: str,
) -> Dict[str, str]:
    """Render page 1..N HTML outputs for an editorial category feed."""
    outputs: Dict[str, str] = {}
    total_page_count = max(1, (len(all_category_cards) + CATEGORY_FEED_PAGE_SIZE - 1) // CATEGORY_FEED_PAGE_SIZE)
    category_template_html = build_ctx.load_template(
        build_ctx.slots.get("category_slot", "scaffold_category_feed.html")
    )
    for current_page_index in range(1, total_page_count + 1):
        rel_prefix = "../../" if current_page_index == 1 else "../../../../"
        start_offset = (current_page_index - 1) * CATEGORY_FEED_PAGE_SIZE
        end_offset = current_page_index * CATEGORY_FEED_PAGE_SIZE
        sliced_cards = (
            all_category_cards[:CATEGORY_FEED_PAGE_SIZE]
            if current_page_index == 1
            else build_category_page_cards(
                category_record, category_slug_value, page_records, build_ctx, active_theme, rel_prefix
            )[start_offset:end_offset]
        )
        subcategory_pills = _build_editorial_sibling_pills(
            active_categories, category_record[FIELDS.RECORD_UUID], rel_prefix
        )
        pager_pills = build_pagination_pills(
            current_page_index, total_page_count, category_slug_value, rel_prefix
        )
        parent_crumb = _build_parent_category_crumb(category_record, build_ctx, rel_prefix)
        feed_cards_html = (
            "\n".join(sliced_cards)
            if sliced_cards
            else '<p class="becss-empty-state">No published pages in this category yet.</p>'
        )
        page_tokens = build_ctx.base_tokens(rel_prefix, category_record.get(FIELDS.CAT_DESCRIPTION) or "")
        page_tokens.update(
            {
                "BREADCRUMBS": (
                    f'<a href="{rel_prefix}index.html">Home</a> / '
                    f'<a href="{rel_prefix}blog/index.html">Blog</a> / '
                    f"{parent_crumb}{escape_user_text(category_name_value)}"
                ),
                "CAT_NAME": escape_user_text(
                    category_name_value
                    if current_page_index == 1
                    else f"{category_name_value} - Page {current_page_index}"
                ),
                "SUBCAT_PILLS": subcategory_pills + pager_pills,
                "FEED_CARDS": feed_cards_html,
            }
        )
        output_rel_path = (
            f"category/{category_slug_value}/index.html"
            if current_page_index == 1
            else f"category/{category_slug_value}/page/{current_page_index}/index.html"
        )
        outputs[output_rel_path] = render_template(category_template_html, page_tokens, strict=True)
    return outputs


def render_category_feeds(snapshot: Dict[str, Any]) -> Dict[str, str]:
    """Render all active category feeds across editorial and documentation archetypes."""
    build_ctx: BuildContext = snapshot["build_ctx"]
    active_theme = snapshot["active_theme"]
    archetypes: Dict[str, bool] = snapshot["archetypes"]
    active_categories = sorted(
        [
            category_item
            for category_item in snapshot["categories"]
            if category_item.get(FIELDS.CAT_ACTIVE, True)
            and archetypes.get((category_item.get(FIELDS.CAT_ARCHETYPE_ID) or "editorial"), True)
        ],
        key=lambda category_item: (
            safe_int(category_item.get(FIELDS.CAT_ORDER), 0),
            (category_item.get(FIELDS.CAT_NAME) or "").lower()
        ),
    )
    page_records = snapshot["pages"]
    emitted_outputs: Dict[str, str] = {}

    for category_record in active_categories:
        category_slug_value = sanitize_slug(
            category_record.get(FIELDS.CAT_SLUG), fallback=sanitize_slug(category_record[FIELDS.RECORD_UUID])
        )
        category_name_value = category_record.get(FIELDS.CAT_NAME) or ""
        cat_arch = (category_record.get(FIELDS.CAT_ARCHETYPE_ID) or "editorial").strip().lower()
        if cat_arch == "documentation":
            doc_html, _ = render_doc_category_feed(category_record, category_slug_value, snapshot)
            emitted_outputs[f"category/{category_slug_value}/index.html"] = doc_html
            continue
        all_category_cards = build_category_page_cards(
            category_record, category_slug_value, page_records, build_ctx, active_theme, "../../"
        )
        emitted_outputs.update(
            render_paginated_category_pages(
                category_record,
                category_slug_value,
                category_name_value,
                all_category_cards,
                active_categories,
                page_records,
                build_ctx,
                active_theme,
            )
        )

    return emitted_outputs


def render_author_links(links_json: str) -> str:
    """Render sanitized author link pills (http/https only, skipping unsafe URLs)."""
    try:
        links = json.loads(links_json or "[]")
    except (json.JSONDecodeError, TypeError) as exc:
        LOGGER.warning("Malformed author_links_json (%s); skipping author link pills.", exc)
        return ""
    if not isinstance(links, list):
        return ""
    pills: List[str] = []
    for entry in links:
        raw_url = entry.get("url") if isinstance(entry, dict) else entry
        safe_raw = sanitize_url(str(raw_url or "").strip(), allow_relative=False, default="")
        if not safe_raw:
            continue
        label = (entry.get("label") if isinstance(entry, dict) else "") or safe_raw
        safe_url = escape_user_text(safe_raw, quote=True)
        pills.append(
            f'<a class="becss-pill" href="{safe_url}" target="_blank" rel="noopener noreferrer">'
            f'{escape_user_text(str(label))}</a>'
        )
    return "".join(pills)


def _render_author_bulletin_entry(
    page_record: Dict[str, Any],
    build_ctx: BuildContext,
) -> str:
    """Render one linked post row for an author profile bulletin feed."""
    page_type = (page_record.get(FIELDS.PAGE_TYPE) or "blog").strip().lower()
    prefix_dir = "page" if page_type == "page" else "blog"
    cat_slug = build_ctx.category_slug(page_record.get(FIELDS.PAGE_CAT_UUID_FK))
    cat_name = build_ctx.category_name(page_record.get(FIELDS.PAGE_CAT_UUID_FK))
    post_slug = sanitize_slug(
        page_record.get(FIELDS.PAGE_SLUG),
        fallback=sanitize_slug(page_record[FIELDS.RECORD_UUID]),
    )
    href = f"../../{prefix_dir}/{cat_slug}/{post_slug}/index.html"
    title_text = escape_user_text(page_record.get(FIELDS.PAGE_TITLE) or "Untitled Post")
    excerpt_raw = str(page_record.get(FIELDS.PAGE_EXCERPT) or "").strip()
    excerpt_html = (
        f'<p class="becss-author-entry__excerpt">{escape_user_text(excerpt_raw)}</p>'
        if excerpt_raw
        else ""
    )
    ts_raw = effective_page_timestamp(page_record)
    display_date = format_pacific_date(ts_raw)[0] if ts_raw else ""
    date_attr = escape_user_text(display_date, quote=True)
    date_html = (
        f'<time class="becss-author-entry__date" datetime="{date_attr}">{date_attr}</time>'
        if display_date
        else ""
    )
    badge_label = "Page" if page_type == "page" else "Editorial"
    return (
        f'<article class="becss-author-entry" data-timestamp="{escape_user_text(str(ts_raw or ""), quote=True)}" '
        f'data-title="{escape_user_text(str(page_record.get(FIELDS.PAGE_TITLE) or "").lower(), quote=True)}">'
        '<div class="becss-author-entry__meta">'
        f'{date_html}'
        f'<span class="becss-pill">{escape_user_text(badge_label)}</span>'
        f'<span class="becss-pill">{escape_user_text(cat_name)}</span>'
        '</div>'
        f'<h2 class="becss-author-entry__title"><a href="{escape_user_text(href, quote=True)}">{title_text}</a></h2>'
        f'{excerpt_html}'
        '</article>'
    )


def _render_single_author_profile(
    author: Dict[str, Any],
    published_pages: List[Dict[str, Any]],
    build_ctx: BuildContext,
) -> Tuple[str, str, int]:
    """Render single author profile page with a bulletin-style linked post feed."""
    author_uuid = author[FIELDS.RECORD_UUID]
    author_name = author.get(FIELDS.AUTHOR_DISPLAY_NAME) or "Author"
    author_slug = build_ctx.author_slug(author_uuid)
    avatar_fname = build_ctx.asset_filename(author.get(FIELDS.AUTHOR_AVATAR_ASSET_FK))
    avatar_src = resolve_asset_public_src(avatar_fname, "../../") if avatar_fname else ""
    avatar_html = (
        f'<img class="becss-author-avatar" src="{escape_user_text(avatar_src, quote=True)}" '
        f'alt="{escape_user_text(author_name, quote=True)}">'
        if avatar_src
        else ""
    )
    authored_pages = [
        page_record
        for page_record in published_pages
        if build_ctx.effective_author_uuid(page_record) == author_uuid
    ]
    authored_pages.sort(
        key=lambda row: pacific_sort_key(effective_page_timestamp(row)),
        reverse=True,
    )
    entry_rows = [_render_author_bulletin_entry(page_record, build_ctx) for page_record in authored_pages]
    cards_html = (
        "\n".join(entry_rows)
        if entry_rows
        else '<p class="becss-empty-state">No published posts by this author yet.</p>'
    )
    tokens = build_ctx.base_tokens("../../", author.get(FIELDS.AUTHOR_BIO) or author_name)
    tokens.update(
        {
            "BREADCRUMBS": '<a href="../../index.html">Home</a> / '
            '<a href="../index.html">Authors</a> / '
            f'<span>{escape_user_text(author_name)}</span>',
            "AUTHOR_NAME": escape_user_text(author_name),
            "AUTHOR_AVATAR": avatar_html,
            "AUTHOR_BIO": f'<p>{escape_user_text(author.get(FIELDS.AUTHOR_BIO) or "")}</p>',
            "AUTHOR_LINKS": render_author_links(author.get(FIELDS.AUTHOR_LINKS_JSON) or "[]"),
            "AUTHOR_CARDS": cards_html,
        }
    )
    rendered = render_template(build_ctx.load_template("scaffold_author_profile.html"), tokens, strict=True)
    return f"author/{author_slug}/index.html", rendered, len(authored_pages)


def _render_author_directory(
    authors_with_counts: List[Tuple[Dict[str, Any], int]],
    build_ctx: BuildContext,
) -> str:
    """Render static /author/index.html directory linking to each author profile feed."""
    cards: List[str] = []
    for author, post_count in authors_with_counts:
        author_uuid = author[FIELDS.RECORD_UUID]
        author_name = author.get(FIELDS.AUTHOR_DISPLAY_NAME) or "Author"
        author_slug = build_ctx.author_slug(author_uuid)
        avatar_fname = build_ctx.asset_filename(author.get(FIELDS.AUTHOR_AVATAR_ASSET_FK))
        avatar_src = resolve_asset_public_src(avatar_fname, "../") if avatar_fname else ""
        avatar_html = (
            f'<img class="becss-author-avatar" src="{escape_user_text(avatar_src, quote=True)}" '
            f'alt="{escape_user_text(author_name, quote=True)}">'
            if avatar_src
            else ""
        )
        bio_text = str(author.get(FIELDS.AUTHOR_BIO) or "").strip()
        bio_snippet = bio_text[:180] + ("..." if len(bio_text) > 180 else "")
        count_label = "1 linked post" if post_count == 1 else f"{post_count} linked posts"
        cards.append(
            '<article class="becss-author-entry">'
            '<div class="becss-author-head">'
            f'{avatar_html}'
            '<div>'
            f'<h2 class="becss-author-entry__title"><a href="{escape_user_text(author_slug, quote=True)}/'
            f'index.html">{escape_user_text(author_name)}</a></h2>'
            f'<span class="becss-pill">{escape_user_text(count_label)}</span>'
            '</div></div>'
            + (f'<p class="becss-author-entry__excerpt">{escape_user_text(bio_snippet)}</p>' if bio_snippet else "")
            + '</article>'
        )
    directory_html = (
        "\n".join(cards)
        if cards
        else '<p class="becss-empty-state">No author profiles created yet.</p>'
    )
    tokens = build_ctx.base_tokens("../", "Author profiles and linked post feeds.")
    tokens.update(
        {
            "BREADCRUMBS": '<a href="../index.html">Home</a> / <span>Authors</span>',
            "AUTHOR_NAME": "Authors",
            "AUTHOR_AVATAR": "",
            "AUTHOR_BIO": "<p>Browse author profiles and their linked bulletin-style post feeds.</p>",
            "AUTHOR_LINKS": "",
            "AUTHOR_CARDS": directory_html,
        }
    )
    return render_template(build_ctx.load_template("scaffold_author_profile.html"), tokens, strict=True)


def render_author_profiles(snapshot: Dict[str, Any]) -> Dict[str, str]:
    """Render static author profile pages, directory, and bulletin-style linked post feeds."""
    if not snapshot.get("archetypes", {}).get("editorial", True):
        return {}
    build_ctx: BuildContext = snapshot["build_ctx"]
    published_pages = [
        page_record
        for page_record in snapshot["pages"]
        if is_published_status(page_record.get(FIELDS.PAGE_STATUS))
    ]
    outputs: Dict[str, str] = {}
    authors_with_counts: List[Tuple[Dict[str, Any], int]] = []
    for author in snapshot["authors"]:
        rel_path, rendered, post_count = _render_single_author_profile(author, published_pages, build_ctx)
        outputs[rel_path] = rendered
        authors_with_counts.append((author, post_count))
    if authors_with_counts:
        outputs["author/index.html"] = _render_author_directory(authors_with_counts, build_ctx)
    return outputs

def _select_gallery_hero(
    public_images: List[Dict[str, Any]],
    site_config: Dict[str, str],
) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """Pick top main hero image (latest or featured) and return (hero, remaining_grid_items)."""
    if not public_images:
        return None, []
    hero_mode = normalize_gallery_hero_mode(site_config.get("gallery_feed_hero_mode"))
    pinned_uuid = str(site_config.get("gallery_feed_featured_uuid") or "").strip()
    hero_item = None
    if pinned_uuid:
        hero_item = next((img for img in public_images if img.get(FIELDS.RECORD_UUID) == pinned_uuid), None)
    if hero_item is None and hero_mode == "featured":
        hero_item = next((img for img in public_images if (img.get("gallery_meta") or {}).get("is_featured")), None)
    if hero_item is None:
        hero_item = public_images[0]
    remaining = [img for img in public_images if img.get(FIELDS.RECORD_UUID) != hero_item.get(FIELDS.RECORD_UUID)]
    return hero_item, remaining


def _gallery_asset_title(asset: Dict[str, Any]) -> str:
    """Perform gallery asset title."""
    return str(asset.get(FIELDS.ASSET_CAPTION) or asset.get(FIELDS.ASSET_ORIGINAL_NAME) or "Image")


def _gallery_source_label(asset: Dict[str, Any]) -> str:
    """Perform gallery source label."""
    meta = asset.get("gallery_meta") or {}
    mode = normalize_gallery_source_mode(meta.get("source_mode"))
    return GALLERY_SOURCE_LABELS.get(mode, "Image")


def _render_single_gallery_image_page(build_ctx: BuildContext, page_tpl: str, img: Dict[str, Any]) -> Tuple[str, str]:
    """Render single gallery image page."""
    slug = image_slug_for_asset(img, img.get("gallery_meta"))
    meta = img.get("gallery_meta") or {}
    src_url = resolve_asset_public_src(str(img.get(FIELDS.ASSET_FILENAME) or ""), "../../")
    title = _gallery_asset_title(img)
    badge = escape_user_text(_gallery_source_label(img))
    tags_html = (
        "".join(f'<span class="becss-tag-pill">{escape_user_text(tag)}</span>' for tag in (meta.get("tags")
        or []))
    )
    viewer_url = str(meta.get("imgbb_url_viewer") or "")
    viewer_link = (
        f' <a class="becss-tag-pill" href="{escape_user_text(viewer_url, quote=True)}" '
        'target="_blank" rel="noopener">ImgBB Viewer</a>'
        if viewer_url
        else ""
    )
    tokens = build_ctx.base_tokens("../../", title)
    tokens.update(
        {
            "BREADCRUMBS": '<a href="../../index.html">Home</a> / <a href="../index.html">Gallery</a> / <span>'
            f'{escape_user_text(title)}</span>',
            "PAGE_TITLE": escape_user_text(title),
            "GALLERY_META_BAR": (
                f'<div class="becss-video-meta-bar"><span class="becss-video-source-badge">{badge}</span>'
                f'{viewer_link}<div class="becss-video-tags">{tags_html}</div></div>'
            ),
            "GALLERY_STAGE_HTML": (
                f'<img src="{escape_user_text(src_url, quote=True)}" '
                f'alt="{escape_user_text(title)}">'
            ),
            "RELATED_ITEMS_HTML": "",
        }
    )
    return f"gallery/{slug}/index.html", render_template(page_tpl, tokens, strict=True)


def _visible_album_items(album: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return non-private image items for a public gallery album."""
    return [
        item
        for item in (album.get("items") or [])
        if _item_visibility(item, "gallery_meta") != "private"
    ]


def _render_gallery_album_card(
    album: Dict[str, Any],
    album_prefix: str,
    rel_prefix: str,
    active_theme: str,
) -> str:
    """Render a single album card for the albums-first public Gallery feed."""
    raw_slug = str(album.get(FIELDS.PLAYLIST_SLUG) or album.get(FIELDS.PLAYLIST_TITLE) or album[FIELDS.RECORD_UUID])
    album_slug = sanitize_slug(raw_slug)
    album_title = str(album.get(FIELDS.PLAYLIST_TITLE) or "Album")
    meta = album.get("album_meta") or {}
    visible_items = _visible_album_items(album)
    item_count = len(visible_items)
    kind_label = "Project Album" if str(meta.get("owner_scope") or "standard") == "project" else "Album"
    count_label = f"{item_count} {'Image' if item_count == 1 else 'Images'}"
    cover_filename = visible_items[0].get(FIELDS.ASSET_FILENAME) if visible_items else None
    return render_feed_card(
        title=album_title,
        href=f"{album_prefix}albums/{album_slug}/index.html",
        category_label=f"{kind_label} - {count_label}",
        featured_asset_filename=cover_filename,
        theme_name=active_theme,
        rel_prefix=rel_prefix,
    )


def _render_gallery_album_page_slice(
    build_ctx: BuildContext,
    feed_tpl: str,
    album_title: str,
    album_desc: str,
    proj_slug: str,
    is_project_album: bool,
    portfolio_enabled: bool,
    hero_item: Optional[Dict[str, Any]],
    slice_items: List[Dict[str, Any]],
    page_num: int,
    total_pages: int,
    active_theme: str,
) -> str:
    """Render one paginated image-feed page for a selected gallery album."""
    rel_prefix = "../../../" if page_num == 1 else "../../../../../"
    gallery_root_href = "../../index.html" if page_num == 1 else "../../../../index.html"
    img_prefix = "../../" if page_num == 1 else "../../../../"
    pill_parts = [f'<a class="becss-pill" href="{gallery_root_href}">All Albums</a>']
    if is_project_album and proj_slug and portfolio_enabled:
        pill_parts.append(
            f'<a class="becss-pill" href="{rel_prefix}projects/{escape_user_text(proj_slug, quote=True)}/index.html">'
            "View Owning Project</a>"
        )
    album_cards = [
        render_feed_card(
            title=_gallery_asset_title(item),
            href=f"{img_prefix}{image_slug_for_asset(item, item.get('gallery_meta'))}/index.html",
            category_label=_gallery_source_label(item),
            featured_asset_filename=item.get(FIELDS.ASSET_FILENAME),
            theme_name=active_theme,
            rel_prefix=rel_prefix,
        )
        for item in slice_items
    ]
    hero_parts: List[str] = []
    if page_num == 1 and album_desc:
        hero_parts.append(f'<p class="muted">{album_desc}</p>')
    if page_num == 1 and hero_item:
        hero_parts.append(render_gallery_hero_html(hero_item, rel_prefix))
    tokens = build_ctx.base_tokens(rel_prefix, album_title)
    tokens.update(
        {
            "BREADCRUMBS": (
                f'<a href="{rel_prefix}index.html">Home</a> / '
                f'<a href="{gallery_root_href}">Gallery</a> / '
                f"<span>{escape_user_text(album_title)}</span>"
            ),
            "GALLERY_TITLE": escape_user_text(album_title),
            "ALBUM_PILLS": "".join(pill_parts),
            "GALLERY_HERO_HTML": "\n".join(hero_parts),
            "IMAGE_CARDS": "\n".join(album_cards),
            "GALLERY_PAGINATION_HTML": render_gallery_pagination_html(page_num, total_pages),
        }
    )
    return render_template(feed_tpl, tokens, strict=True)


def _render_single_gallery_album_pages(
    build_ctx: BuildContext,
    feed_tpl: str,
    album: Dict[str, Any],
    site_config: Dict[str, str],
    active_theme: str,
    portfolio_enabled: bool = True,
) -> Dict[str, str]:
    """Render paginated image feed pages for a single selected gallery album."""
    raw_slug = str(album.get(FIELDS.PLAYLIST_SLUG) or album.get(FIELDS.PLAYLIST_TITLE) or album[FIELDS.RECORD_UUID])
    album_slug = sanitize_slug(raw_slug)
    album_title = str(album.get(FIELDS.PLAYLIST_TITLE) or "Album")
    album_desc = escape_user_text(str(album.get(FIELDS.PLAYLIST_DESC) or ""))
    meta = album.get("album_meta") or {}
    visible_items = _visible_album_items(album)
    if len(visible_items) > 1:
        hero_item, grid_items = _select_gallery_hero(visible_items, site_config)
    else:
        hero_item, grid_items = None, list(visible_items)
    total_pages = max(1, (len(grid_items) + GALLERY_GRID_PAGE_SIZE - 1) // GALLERY_GRID_PAGE_SIZE)
    proj_slug = sanitize_slug(str(meta.get("project_slug") or ""), fallback="")
    is_project_album = str(meta.get("owner_scope") or "standard") == "project"

    outputs: Dict[str, str] = {}
    for page_num in range(1, total_pages + 1):
        start = (page_num - 1) * GALLERY_GRID_PAGE_SIZE
        slice_items = grid_items[start : start + GALLERY_GRID_PAGE_SIZE]
        out_path = (
            f"gallery/albums/{album_slug}/index.html"
            if page_num == 1
            else f"gallery/albums/{album_slug}/page/{page_num}/index.html"
        )
        outputs[out_path] = _render_gallery_album_page_slice(
            build_ctx,
            feed_tpl,
            album_title,
            album_desc,
            proj_slug,
            is_project_album,
            portfolio_enabled,
            hero_item,
            slice_items,
            page_num,
            total_pages,
            active_theme,
        )
    return outputs


def _render_gallery_detail_pages(
    build_ctx: BuildContext,
    visible_images: List[Dict[str, Any]],
    public_albums: List[Dict[str, Any]],
    site_config: Dict[str, str],
    active_theme: str,
    portfolio_enabled: bool = True,
) -> Dict[str, str]:
    """Render individual image detail pages and paginated public album image feeds."""
    outputs: Dict[str, str] = {}
    page_tpl = build_ctx.load_template("skeletons/image_gallery/page.html")
    feed_tpl = build_ctx.load_template("skeletons/image_gallery/feed.html")
    for img in visible_images:
        out_path, html_doc = _render_single_gallery_image_page(build_ctx, page_tpl, img)
        outputs[out_path] = html_doc
    for album in public_albums:
        outputs.update(
            _render_single_gallery_album_pages(
                build_ctx, feed_tpl, album, site_config, active_theme, portfolio_enabled=portfolio_enabled
            )
        )
    return outputs


def _render_gallery_feed_pages(
    build_ctx: BuildContext,
    public_images: List[Dict[str, Any]],
    public_albums: List[Dict[str, Any]],
    active_theme: str,
) -> Dict[str, str]:
    """Render albums-first gallery/index.html + gallery/page/<n>/index.html + lightbox."""
    outputs: Dict[str, str] = {}
    total_pages = max(1, (len(public_albums) + GALLERY_GRID_PAGE_SIZE - 1) // GALLERY_GRID_PAGE_SIZE)
    feed_tpl = build_ctx.load_template("skeletons/image_gallery/feed.html")
    for page_num in range(1, total_pages + 1):
        rel_prefix = "../" if page_num == 1 else "../../../"
        album_prefix = "" if page_num == 1 else "../../"
        album_pills = "".join(
            f'<a class="becss-pill" href="{album_prefix}albums/'
            f'{sanitize_slug(str(alb.get(FIELDS.PLAYLIST_SLUG) or alb[FIELDS.RECORD_UUID]))}/index.html">'
            f'{escape_user_text(str(alb.get(FIELDS.PLAYLIST_TITLE) or "Album"))} '
            f'({len(_visible_album_items(alb))})</a>'
            for alb in public_albums
        )
        start = (page_num - 1) * GALLERY_GRID_PAGE_SIZE
        slice_albums = public_albums[start : start + GALLERY_GRID_PAGE_SIZE]
        album_cards = [
            _render_gallery_album_card(alb, album_prefix, rel_prefix, active_theme)
            for alb in slice_albums
        ]
        gal_tokens = build_ctx.base_tokens(rel_prefix, "Image Gallery")
        gal_tokens.update(
            {
                "BREADCRUMBS": f'<a href="{rel_prefix}index.html">Home</a> / <span>Gallery</span>',
                "GALLERY_TITLE": "Gallery Albums",
                "ALBUM_PILLS": album_pills,
                "GALLERY_HERO_HTML": "",
                "IMAGE_CARDS": "\n".join(album_cards),
                "GALLERY_PAGINATION_HTML": render_gallery_pagination_html(page_num, total_pages),
            }
        )
        out_path = "gallery/index.html" if page_num == 1 else f"gallery/page/{page_num}/index.html"
        outputs[out_path] = render_template(feed_tpl, gal_tokens, strict=True)

    lb_items = []
    for asset in public_images:
        lb_src = resolve_asset_public_src(str(asset.get(FIELDS.ASSET_FILENAME) or ""), "../../")
        cap_text = (
            escape_user_text(str(asset.get(FIELDS.ASSET_CAPTION)
            or asset.get(FIELDS.ASSET_ORIGINAL_NAME) or "Image"))
        )
        lb_items.append(
            f'<figure class="becss-card"><img src="{escape_user_text(lb_src, quote=True)}" '
            f'alt="{cap_text}"><figcaption class="becss-card__body">{cap_text}</figcaption></figure>'
        )
    lb_tokens = build_ctx.base_tokens("../../", "Image Lightbox")
    lb_tokens.update(
        {
            "BREADCRUMBS": (
                '<a href="../../index.html">Home</a> / '
                '<a href="../index.html">Gallery</a> / <span>Lightbox</span>'
            ),
            "GALLERY_TITLE": "Lightbox",
            "LIGHTBOX_ITEMS": "\n".join(lb_items),
        }
    )
    outputs["gallery/lightbox/index.html"] = render_template(
        build_ctx.load_template("scaffold_image_lightbox.html"), lb_tokens, strict=True
    )
    return outputs


def _item_visibility(record: Dict[str, Any], meta_key: str) -> str:
    """Perform item visibility."""
    meta = record.get(meta_key) or {}
    return normalize_gallery_visibility(meta.get("visibility"))


def _render_media_archive_page(
    build_ctx: BuildContext,
    public_images: List[Dict[str, Any]],
    active_theme: str,
    show_gallery_link: bool,
) -> str:
    """Render media archive page."""
    href_target = "../gallery/lightbox/index.html" if show_gallery_link else "#"
    media_cards = [
        render_feed_card(
            title=_gallery_asset_title(asset),
            href=href_target,
            category_label=asset.get(FIELDS.ASSET_ASPECT_RATIO) or "Image",
            featured_asset_filename=asset.get(FIELDS.ASSET_FILENAME),
            theme_name=active_theme,
            rel_prefix="../",
        )
        for asset in public_images
    ]
    media_tokens = build_ctx.base_tokens("../", "Media Archive")
    media_tokens.update(
        {
            "BREADCRUMBS": '<a href="../index.html">Home</a> / <span>Media</span>',
            "FEED_TITLE": "Media",
            "MIXED_MEDIA_CARDS": "\n".join(media_cards),
        }
    )
    return render_template(build_ctx.load_template("scaffold_media_grid.html"), media_tokens, strict=True)


def render_gallery_and_media(snapshot: Dict[str, Any]) -> Dict[str, str]:
    """Render Image Gallery (hero + 2x2 paginated grid + albums + lightbox) and mixed-media archive."""
    build_ctx: BuildContext = snapshot["build_ctx"]
    active_theme = snapshot["active_theme"]
    site_config = snapshot.get("site_config") or {}
    archetypes = snapshot.get("archetypes") or {}
    gallery_enabled = bool(archetypes.get("image_gallery", True))
    feed_public = str(site_config.get("gallery_feed_public", "true")).strip().lower() not in ("0", "false", "no", "off")

    all_gallery_images = snapshot.get("gallery_images") or []
    visible_images = [img for img in all_gallery_images if _item_visibility(img, "gallery_meta") != "private"]
    public_images = [img for img in visible_images if _item_visibility(img, "gallery_meta") == "public"]
    public_albums = (
        [alb for alb in (snapshot.get("image_albums") or [])
        if _item_visibility(alb, "album_meta") == "public"]
    )

    outputs: Dict[str, str] = {}
    show_public_gallery = gallery_enabled and feed_public
    if show_public_gallery:
        outputs.update(_render_gallery_feed_pages(build_ctx, public_images, public_albums, active_theme))
        outputs.update(
            _render_gallery_detail_pages(
                build_ctx, visible_images, public_albums, site_config, active_theme,
                portfolio_enabled=bool(archetypes.get("portfolio", True)),
            )
        )

    outputs["media/index.html"] = _render_media_archive_page(
        build_ctx,
        public_images,
        active_theme,
        show_public_gallery
    )
    return outputs

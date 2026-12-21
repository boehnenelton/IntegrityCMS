# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service Collaborator: Category Feeds, Pagination, Author Profiles & Gallery Rendering.
Extracted from svc_site_builder.py (TDM-01). Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Tuple

from src.domain.dom_card_renderer import render_feed_card
from src.infra.inf_time import effective_page_timestamp, pacific_sort_key
from src.domain.dom_security import escape_user_text, is_published_status, safe_int, sanitize_slug, sanitize_url
from src.domain.dom_strategy_renderers import BuildContext, TAXONOMY_SKELETONS
from src.domain.dom_token_engine import render_template

CATEGORY_FEED_PAGE_SIZE = 12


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
    category_uuid_value = category_record["record_uuid"]
    category_name_value = category_record.get("cat_name") or ""
    sorted_cat_pages = sorted(
        [
            page_item
            for page_item in page_records
            if page_item.get("page_cat_uuid_fk") == category_uuid_value
            and is_published_status(page_item.get("page_status"))
        ],
        key=lambda page_item: pacific_sort_key(effective_page_timestamp(page_item)),
        reverse=True,
    )
    for page_record in sorted_cat_pages:
        prefix_dir = "page" if (page_record.get("page_type") or "blog").strip().lower() == "page" else "blog"
        page_slug_value = sanitize_slug(page_record.get("page_slug"), fallback=sanitize_slug(page_record["record_uuid"]))
        category_cards.append(
            render_feed_card(
                title=page_record.get("page_title") or "",
                href=f"{rel_prefix}{prefix_dir}/{category_slug_value}/{page_slug_value}/index.html",
                category_label=category_name_value,
                excerpt=page_record.get("page_excerpt") or "",
                featured_asset_filename=build_ctx.asset_filename(page_record.get("page_featured_asset_fk")),
                theme_name=active_theme,
                rel_prefix=rel_prefix,
                author_name=build_ctx.author_name(page_record.get("page_author_uuid_fk")),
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
    doc_slug = sanitize_slug(doc_rec.get("doc_slug"), fallback=sanitize_slug(doc_rec["record_uuid"]))
    href = f"../../docs/{category_slug_value}/{doc_slug}/index.html"
    spec = specs_by_doc.get(doc_rec["record_uuid"]) or {}
    source_mode = (doc_rec.get("doc_source_mode") or "import").strip().lower()
    fmt_label = (doc_rec.get("doc_format") or "markdown").upper()
    if source_mode == "external":
        fmt_label = f"{fmt_label} · EXT"
    meta_parts = [
        part for part in (
            f"v{spec['spec_version']}" if spec.get("spec_version") else "",
            f"R{spec['spec_release_ver']}" if spec.get("spec_release_ver") else "",
            str(spec["spec_author"]) if spec.get("spec_author") else "",
        ) if part
    ]
    meta_badge = " / ".join(meta_parts) if meta_parts else (doc_rec.get("doc_status") or "published").upper()
    title_esc = escape_user_text(doc_rec.get("doc_title") or "")
    fmt_key = escape_user_text(str(doc_rec.get("doc_format") or "markdown").lower())
    search_blob = escape_user_text(f"{doc_rec.get('doc_title') or ''} {fmt_label} {meta_badge}".lower())
    row_html = (
        f'<tr data-doc-format="{fmt_key}" data-doc-search="{search_blob}">'
        f'<td>{safe_int(doc_rec.get("doc_toc_order"), 0)}</td>'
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
    cat_uuid = category_record["record_uuid"]
    cat_name = category_record.get("cat_name") or ""
    matching_docs = sorted(
        [
            doc_row for doc_row in snapshot["documents"]
            if doc_row.get("doc_cat_uuid_fk") == cat_uuid and (doc_row.get("doc_status") or "published") == "published"
        ],
        key=lambda row: (safe_int(row.get("doc_toc_order"), 0), row.get("doc_title") or ""),
    )
    specs_by_doc = snapshot["specs_by_doc"]
    toc_links: List[str] = []
    index_rows: List[str] = []
    for doc_rec in matching_docs:
        toc_link, row_html = _render_doc_category_row(doc_rec, category_slug_value, specs_by_doc)
        toc_links.append(toc_link)
        index_rows.append(row_html)
    tokens = build_ctx.base_tokens("../../", category_record.get("cat_description") or "")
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
    editorial_cats = [
        cat_item
        for cat_item in active_categories
        if (cat_item.get("cat_archetype_id") or "editorial").strip().lower() == "editorial"
    ]
    sibling_pills = [f'<a class="becss-pill" href="{rel_prefix}blog/index.html">All</a>']
    for cat_item in editorial_cats:
        item_slug = sanitize_slug(cat_item.get("cat_slug"), fallback=sanitize_slug(cat_item["record_uuid"]))
        active_cls = " is-active" if cat_item["record_uuid"] == current_cat_uuid else ""
        sibling_pills.append(
            f'<a class="becss-pill{active_cls}" href="{rel_prefix}category/{item_slug}/index.html">'
            f'{escape_user_text(cat_item.get("cat_name") or "")}</a>'
        )
    return "".join(sibling_pills)


def _build_parent_category_crumb(
    category_record: Dict[str, Any],
    build_ctx: BuildContext,
    rel_prefix: str,
) -> str:
    parent_uuid = category_record.get("cat_parent_uuid_fk")
    parent_cat = build_ctx.categories_by_uuid.get(parent_uuid) if parent_uuid else None
    if not parent_cat or not parent_cat.get("cat_active", True):
        return ""
    if (parent_cat.get("cat_archetype_id") or "editorial").strip().lower() != "editorial":
        return ""
    parent_slug = sanitize_slug(parent_cat.get("cat_slug"), fallback=sanitize_slug(parent_cat["record_uuid"]))
    return f'<a href="{rel_prefix}category/{parent_slug}/index.html">{escape_user_text(parent_cat.get("cat_name") or "")}</a> / '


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
            active_categories, category_record["record_uuid"], rel_prefix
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
        page_tokens = build_ctx.base_tokens(rel_prefix, category_record.get("cat_description") or "")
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
            if category_item.get("cat_active", True)
            and archetypes.get((category_item.get("cat_archetype_id") or "editorial"), True)
        ],
        key=lambda category_item: (safe_int(category_item.get("cat_order"), 0), (category_item.get("cat_name") or "").lower()),
    )
    page_records = snapshot["pages"]
    emitted_outputs: Dict[str, str] = {}

    for category_record in active_categories:
        category_slug_value = sanitize_slug(
            category_record.get("cat_slug"), fallback=sanitize_slug(category_record["record_uuid"])
        )
        category_name_value = category_record.get("cat_name") or ""
        cat_arch = (category_record.get("cat_archetype_id") or "editorial").strip().lower()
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
    except (json.JSONDecodeError, TypeError):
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


def _render_single_author_profile(
    author: Dict[str, Any],
    published_pages: List[Dict[str, Any]],
    build_ctx: BuildContext,
    active_theme: str,
) -> tuple[str, str]:
    author_name = author.get("author_display_name") or "Author"
    author_slug = build_ctx.author_slug(author["record_uuid"])
    avatar_fname = build_ctx.asset_filename(author.get("author_avatar_asset_fk"))
    avatar_html = (
        f'<img class="becss-author-avatar" src="../../assets/{escape_user_text(avatar_fname, quote=True)}" '
        f'alt="{escape_user_text(author_name, quote=True)}">'
        if avatar_fname
        else ""
    )
    authored_pages = [
        page_record
        for page_record in published_pages
        if page_record.get("page_author_uuid_fk") == author["record_uuid"]
    ]
    authored_pages.sort(
        key=lambda row: pacific_sort_key(effective_page_timestamp(row)),
        reverse=True,
    )
    author_cards = []
    for page_record in authored_pages:
        prefix_dir = "page" if (page_record.get("page_type") or "blog") == "page" else "blog"
        author_cards.append(
            render_feed_card(
                title=page_record.get("page_title") or "",
                href=f"../../{prefix_dir}/{build_ctx.category_slug(page_record.get('page_cat_uuid_fk'))}/{sanitize_slug(page_record.get('page_slug'), fallback=sanitize_slug(page_record['record_uuid']))}/index.html",
                category_label=build_ctx.category_name(page_record.get("page_cat_uuid_fk")),
                excerpt=page_record.get("page_excerpt") or "",
                featured_asset_filename=build_ctx.asset_filename(page_record.get("page_featured_asset_fk")),
                theme_name=active_theme,
                rel_prefix="../../",
                author_name=author_name,
                timestamp_iso=effective_page_timestamp(page_record),
            )
        )
    cards_html = (
        "\n".join(author_cards)
        if author_cards
        else '<p class="becss-empty-state">No published posts by this author yet.</p>'
    )
    tokens = build_ctx.base_tokens("../../", author.get("author_bio") or author_name)
    tokens.update(
        {
            "BREADCRUMBS": f'<a href="../../index.html">Home</a> / <span>Author</span> / <span>{escape_user_text(author_name)}</span>',
            "AUTHOR_NAME": escape_user_text(author_name),
            "AUTHOR_AVATAR": avatar_html,
            "AUTHOR_BIO": f'<p>{escape_user_text(author.get("author_bio") or "")}</p>',
            "AUTHOR_LINKS": render_author_links(author.get("author_links_json") or "[]"),
            "AUTHOR_CARDS": cards_html,
        }
    )
    rendered = render_template(build_ctx.load_template("scaffold_author_profile.html"), tokens, strict=True)
    return f"author/{author_slug}/index.html", rendered


def render_author_profiles(snapshot: Dict[str, Any]) -> Dict[str, str]:
    """Render static author profile pages and their published authored post feeds (H-02 / M-02)."""
    if not snapshot.get("archetypes", {}).get("editorial", True):
        return {}
    build_ctx: BuildContext = snapshot["build_ctx"]
    active_theme = snapshot["active_theme"]
    published_pages = [
        page_record
        for page_record in snapshot["pages"]
        if is_published_status(page_record.get("page_status"))
    ]
    outputs: Dict[str, str] = {}
    for author in snapshot["authors"]:
        rel_path, rendered = _render_single_author_profile(author, published_pages, build_ctx, active_theme)
        outputs[rel_path] = rendered
    return outputs

def render_gallery_and_media(snapshot: Dict[str, Any]) -> Dict[str, str]:
    """Render gallery, lightbox, and mixed-media archive pages."""
    build_ctx: BuildContext = snapshot["build_ctx"]
    active_theme = snapshot["active_theme"]
    gallery_assets = [
        asset
        for asset in snapshot["assets"]
        if not asset.get("asset_is_brand_default")
        and (asset.get("asset_domain") or "content") == "content"
        and (asset.get("asset_media_type") or "") in ("image", "gif")
    ]
    img_cards = [
        render_feed_card(
            title=asset.get("asset_caption") or asset.get("asset_original_name") or asset.get("asset_filename") or "Image",
            href="lightbox/index.html",
            category_label=asset.get("asset_aspect_ratio") or "Image",
            featured_asset_filename=asset.get("asset_filename"),
            theme_name=active_theme,
            rel_prefix="../",
        )
        for asset in gallery_assets
    ]
    lb_items = []
    for asset in gallery_assets:
        raw_fname = str(asset["asset_filename"])
        lb_src = (
            sanitize_url(raw_fname, allow_relative=False, default="")
            if raw_fname.lower().startswith(("https://", "http://"))
            else f"../../assets/{raw_fname}"
        )
        cap_text = escape_user_text(asset.get("asset_caption") or raw_fname)
        lb_items.append(
            f'<figure class="becss-card"><img src="{escape_user_text(lb_src, quote=True)}" '
            f'alt="{cap_text}"><figcaption class="becss-card__body">{cap_text}</figcaption></figure>'
        )

    outputs: Dict[str, str] = {}
    gal_tokens = build_ctx.base_tokens("../", "Image Gallery")
    gal_tokens.update({"BREADCRUMBS": '<a href="../index.html">Home</a> / <span>Gallery</span>', "GALLERY_TITLE": "Gallery", "IMAGE_CARDS": "\n".join(img_cards)})
    outputs["gallery/index.html"] = render_template(build_ctx.load_template("scaffold_image_feed.html"), gal_tokens, strict=True)

    lb_tokens = build_ctx.base_tokens("../../", "Image Lightbox")
    lb_tokens.update({"BREADCRUMBS": '<a href="../../index.html">Home</a> / <a href="../index.html">Gallery</a> / <span>Lightbox</span>', "GALLERY_TITLE": "Lightbox", "LIGHTBOX_ITEMS": "\n".join(lb_items)})
    outputs["gallery/lightbox/index.html"] = render_template(
        build_ctx.load_template("scaffold_image_lightbox.html"), lb_tokens, strict=True
    )

    media_tokens = build_ctx.base_tokens("../", "Media Archive")
    media_tokens.update({"BREADCRUMBS": '<a href="../index.html">Home</a> / <span>Media</span>', "FEED_TITLE": "Media", "MIXED_MEDIA_CARDS": "\n".join(img_cards)})
    outputs["media/index.html"] = render_template(build_ctx.load_template("scaffold_media_grid.html"), media_tokens, strict=True)
    return outputs

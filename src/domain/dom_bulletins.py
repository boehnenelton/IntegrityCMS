# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 3 Domain: Bulletins Simplified News Taxonomy & Compact Main Page List Renderers.
- Bulletins are short, tweet-length (<= 280 chars) news/update posts independent of Editorial pages.
- Home page Bulletins component renders the latest 10 inside a bounded scrollable CSS container
  as 2-column collapsible <details>/<summary> rows (Title | Date), expanding to show full text
  and a direct 'Read' permalink to bulletins/<slug>/index.html.
- Dedicated /bulletins/ archive renders all bulletins expanded straight down the page,
  paginated 10 per page (bulletins/index.html, bulletins/page/<n>/index.html), plus
  individual permalink pages (bulletins/<slug>/index.html).
- Featured Posts on the main page share the same compact 2-column table-list container design
  with direct post links instead of expandable headers.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Tuple

from src.domain.dom_card_renderer import format_pacific_date, format_pacific_display_date
from src.domain.dom_routes import editorial_page_route
from src.domain.dom_security import escape_user_text, sanitize_slug, sanitize_url
from src.domain.dom_token_engine import render_template
from src.infra.inf_schema_fields import FIELDS

BULLETIN_MAX_LEN = 280
BULLETIN_PAGE_SIZE = 10
_BULLETIN_LINK_TOKEN_RE = re.compile(r"(https?://[^\s<>\"']+|(?<![A-Za-z0-9_:/])/[A-Za-z0-9][A-Za-z0-9._~/-]*)")


def normalize_bulletin_body(raw_body: str) -> str:
    """Trim and enforce the tweet-length (280 char) cap on bulletin body text."""
    cleaned = " ".join((raw_body or "").strip().split())
    return cleaned[:BULLETIN_MAX_LEN]


def _render_bulletin_link_token(raw_token: str, rel_prefix: str) -> str:
    """Convert a matched external URL or root-relative site path into a safe anchor tag."""
    trimmed = raw_token.rstrip(".,;:!?)")
    trailing = raw_token[len(trimmed) :]
    if trimmed.startswith(("http://", "https://")):
        safe_href = sanitize_url(trimmed)
        if not safe_href:
            return escape_user_text(raw_token)
        return (
            f'<a class="becss-inline-link" href="{escape_user_text(safe_href, quote=True)}" '
            f'target="_blank" rel="noopener noreferrer">{escape_user_text(trimmed)}</a>'
            f"{escape_user_text(trailing)}"
        )
    if trimmed.startswith("/") and ".." not in trimmed:
        rel_target = trimmed.lstrip("/")
        if rel_target.endswith("/"):
            rel_target = f"{rel_target}index.html"
        href = f"{rel_prefix}{rel_target}"
        return (
            f'<a class="becss-inline-link" href="{escape_user_text(href, quote=True)}">'
            f"{escape_user_text(trimmed)}</a>{escape_user_text(trailing)}"
        )
    return escape_user_text(raw_token)


def render_bulletin_body_html(raw_body: str, rel_prefix: str = "") -> str:
    """Escape bulletin body text and safely auto-link https:// URLs and root-relative /paths."""
    normalized = normalize_bulletin_body(raw_body)
    if not normalized:
        return ""
    parts: List[str] = []
    cursor = 0
    for match in _BULLETIN_LINK_TOKEN_RE.finditer(normalized):
        start_idx, end_idx = match.span()
        if start_idx > cursor:
            parts.append(escape_user_text(normalized[cursor:start_idx]))
        parts.append(_render_bulletin_link_token(match.group(0), rel_prefix))
        cursor = end_idx
    if cursor < len(normalized):
        parts.append(escape_user_text(normalized[cursor:]))
    return "".join(parts)


def sort_published_bulletins(bulletins: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Return published bulletins sorted newest-first by Pacific timestamp."""
    published = [
        item
        for item in bulletins
        if (item.get(FIELDS.BULLETIN_STATUS) or "published").strip().lower() == "published"
    ]
    published.sort(
        key=lambda item: format_pacific_date(
            item.get(FIELDS.BULLETIN_UPDATED_AT) or item.get(FIELDS.BULLETIN_CREATED_AT)
        )[1],
        reverse=True,
    )
    return published


def bulletin_slug_for(bulletin: Dict[str, Any]) -> str:
    """Resolve a safe URL slug for a bulletin record."""
    return sanitize_slug(
        bulletin.get(FIELDS.BULLETIN_SLUG) or bulletin.get(FIELDS.BULLETIN_TITLE),
        fallback=sanitize_slug(bulletin.get(FIELDS.RECORD_UUID) or "bulletin"),
    )


def render_bulletin_home_component(
    bulletins: List[Dict[str, Any]],
    *,
    slot_id: str = "home_top_8x3",
    heading: str = "Bulletins",
    limit: int = BULLETIN_PAGE_SIZE,
    rel_prefix: str = "",
) -> str:
    """Render the compact, scrollable main-page Bulletins table component (max 10 items)."""
    safe_heading = escape_user_text((heading or "Bulletins").strip())
    safe_slot = escape_user_text(slot_id, quote=True)
    capped_limit = max(1, min(BULLETIN_PAGE_SIZE, int(limit or BULLETIN_PAGE_SIZE)))
    latest = sort_published_bulletins(bulletins)[:capped_limit]
    archive_href = f"{rel_prefix}bulletins/index.html"

    rows: List[str] = []
    for item in latest:
        slug = bulletin_slug_for(item)
        item_href = escape_user_text(f"{rel_prefix}bulletins/{slug}/index.html", quote=True)
        title = escape_user_text(item.get(FIELDS.BULLETIN_TITLE) or "Untitled Bulletin")
        body = render_bulletin_body_html(item.get(FIELDS.BULLETIN_BODY) or "", rel_prefix=rel_prefix)
        raw_ts = item.get(FIELDS.BULLETIN_UPDATED_AT) or item.get(FIELDS.BULLETIN_CREATED_AT) or ""
        date_iso = format_pacific_date(raw_ts)[0]
        date_disp = format_pacific_display_date(raw_ts)
        date_html = (
            f'<time class="becss-compact-list__date" datetime="{date_iso}" title="{date_iso} PT">'
            f"{escape_user_text(date_disp)}</time>"
            if date_disp
            else '<span class="becss-compact-list__date"></span>'
        )
        rows.append(
            '<details class="becss-bulletin-row">'
            '<summary class="becss-bulletin-row__head">'
            f'<span class="becss-bulletin-row__title">{title}</span>'
            f"{date_html}"
            "</summary>"
            '<div class="becss-bulletin-row__body">'
            f'<p class="becss-bulletin-row__text">{body}</p>'
            f'<a class="becss-inline-link" href="{item_href}">Read bulletin &rarr;</a>'
            "</div>"
            "</details>"
        )

    if rows:
        list_body = (
            f'<div class="becss-bulletin-box__scroll" role="region" aria-label="{safe_heading}">'
            f'{"".join(rows)}</div>'
        )
    else:
        list_body = (
            '<div class="becss-bulletin-box__empty">'
            "No bulletins published yet. Post short updates in Admin &rarr; Bulletins."
            "</div>"
        )

    return (
        f'<section class="becss-home-zone--bulletin" data-home-slot="{safe_slot}" aria-label="{safe_heading}">'
        '<div class="becss-bulletin-box">'
        '<div class="becss-bulletin-box__bar">'
        f'<h2 class="becss-bulletin-box__title">{safe_heading}</h2>'
        f'<a class="becss-inline-link" href="{escape_user_text(archive_href, quote=True)}">View all bulletins '
        '&rarr;</a>'
        "</div>"
        f"{list_body}"
        "</div>"
        "</section>"
    )


def render_featured_posts_list(
    featured_pages: List[Dict[str, Any]],
    build_ctx: Any,
    rel_prefix: str = "",
) -> str:
    """Render Featured Posts using the same compact 2-column table-list design with direct links."""
    if not featured_pages:
        return (
            '<div class="becss-compact-list__empty">'
            "No published posts yet. Create and publish pages in Admin, then run Build."
            "</div>"
        )

    rows: List[str] = []
    for page_record in featured_pages:
        cat_slug = build_ctx.category_slug(page_record.get(FIELDS.PAGE_CAT_UUID_FK))
        page_slug = sanitize_slug(
            page_record.get(FIELDS.PAGE_SLUG),
            fallback=sanitize_slug(page_record[FIELDS.RECORD_UUID])
        )
        href = escape_user_text(
            editorial_page_route(
                page_record.get(FIELDS.PAGE_TYPE) or "blog",
                cat_slug,
                page_slug,
                rel_prefix=rel_prefix
            ),
            quote=True,
        )
        title = escape_user_text(page_record.get(FIELDS.PAGE_TITLE) or "Untitled")
        author_name = build_ctx.author_name(page_record.get(FIELDS.PAGE_AUTHOR_UUID_FK))
        raw_ts = page_record.get(FIELDS.PAGE_UPDATED_AT) or page_record.get(FIELDS.PAGE_CREATED_AT) or ""
        date_iso, sort_epoch = format_pacific_date(raw_ts)
        date_disp = format_pacific_display_date(raw_ts)
        date_html = (
            f'<time class="becss-compact-list__date" datetime="{date_iso}" title="{date_iso} PT">'
            f"{escape_user_text(date_disp)}</time>"
            if date_disp
            else '<span class="becss-compact-list__date"></span>'
        )
        rows.append(
            f'<article class="becss-compact-list__row" '
            f'data-sort-timestamp="{sort_epoch}" '
            f'data-sort-title="{escape_user_text((page_record.get(FIELDS.PAGE_TITLE) or "").lower(), quote=True)}" '
            f'data-sort-author="{escape_user_text(author_name.lower(), quote=True)}">'
            f'<a class="becss-compact-list__link" href="{href}">{title}</a>'
            f"{date_html}"
            "</article>"
        )
    return "\n".join(rows)


def _bulletin_page_href(page_num: int, rel_prefix: str) -> str:
    """Perform bulletin page href."""
    if page_num <= 1:
        return f"{rel_prefix}bulletins/index.html"
    return f"{rel_prefix}bulletins/page/{page_num}/index.html"


def _render_pagination_nav(page_num: int, total_pages: int, rel_prefix: str) -> str:
    """Render pagination nav."""
    if total_pages <= 1:
        return ""
    parts: List[str] = ['<nav class="becss-pagination" aria-label="Bulletin pages">']
    if page_num > 1:
        prev_href = escape_user_text(_bulletin_page_href(page_num - 1, rel_prefix), quote=True)
        parts.append(f'<a class="becss-inline-link" href="{prev_href}">&larr; Newer</a>')
    else:
        parts.append('<span class="becss-pagination__disabled">&larr; Newer</span>')
    parts.append(f'<span class="becss-pagination__status">Page {page_num} of {total_pages}</span>')
    if page_num < total_pages:
        next_href = escape_user_text(_bulletin_page_href(page_num + 1, rel_prefix), quote=True)
        parts.append(f'<a class="becss-inline-link" href="{next_href}">Older &rarr;</a>')
    else:
        parts.append('<span class="becss-pagination__disabled">Older &rarr;</span>')
    parts.append("</nav>")
    return "".join(parts)


def _render_single_bulletin_page(build_ctx: Any, item: Dict[str, Any]) -> Tuple[str, str]:
    """Render single bulletin page."""
    slug = bulletin_slug_for(item)
    rel_path = f"bulletins/{slug}/index.html"
    rel_prefix = "../../"
    title = escape_user_text(item.get(FIELDS.BULLETIN_TITLE) or "Untitled Bulletin")
    body_plain = escape_user_text(normalize_bulletin_body(item.get(FIELDS.BULLETIN_BODY) or ""))
    body = render_bulletin_body_html(item.get(FIELDS.BULLETIN_BODY) or "", rel_prefix=rel_prefix)
    raw_ts = item.get(FIELDS.BULLETIN_UPDATED_AT) or item.get(FIELDS.BULLETIN_CREATED_AT) or ""
    date_iso = format_pacific_date(raw_ts)[0]
    date_disp = format_pacific_display_date(raw_ts)
    meta_html = (
        f'<time datetime="{date_iso}" title="{date_iso} PT">{escape_user_text(date_disp)}</time>'
        if date_disp
        else ""
    )
    breadcrumbs = (
        f'<a href="{rel_prefix}index.html">Home</a> / '
        f'<a href="{rel_prefix}bulletins/index.html">Bulletins</a> / {title}'
    )
    body_html = (
        '<article class="becss-bulletin-single">'
        f'<p class="becss-bulletin-single__text">{body}</p>'
        '<p class="becss-bulletin-single__back"><a class="becss-inline-link" '
        f'href="{rel_prefix}bulletins/index.html">&larr; Back to all bulletins</a></p>'
        "</article>"
    )
    tokens = build_ctx.base_tokens(rel_prefix, body_plain or title)
    tokens.update(
        {
            "PAGE_TITLE": title,
            "BREADCRUMBS": breadcrumbs,
            "PAGE_META": meta_html,
            "HERO_MEDIA": "",
            "PAGE_BODY": body_html,
        }
    )
    html_out = render_template(build_ctx.load_template("scaffold_content_page.html"), tokens, strict=True)
    return rel_path, html_out


def render_bulletins_archive_pages(build_ctx: Any, bulletins: List[Dict[str, Any]]) -> Dict[str, str]:
    """Emit paginated full-text bulletin feed pages (10/page) and individual bulletin pages."""
    outputs: Dict[str, str] = {}
    published = sort_published_bulletins(bulletins)

    for item in published:
        single_path, single_html = _render_single_bulletin_page(build_ctx, item)
        outputs[single_path] = single_html

    total_pages = max(1, math.ceil(len(published) / BULLETIN_PAGE_SIZE))
    for page_num in range(1, total_pages + 1):
        start_idx = (page_num - 1) * BULLETIN_PAGE_SIZE
        chunk = published[start_idx : start_idx + BULLETIN_PAGE_SIZE]
        if page_num == 1:
            rel_path = "bulletins/index.html"
            rel_prefix = "../"
        else:
            rel_path = f"bulletins/page/{page_num}/index.html"
            rel_prefix = "../../../"

        entries: List[str] = []
        for item in chunk:
            slug = bulletin_slug_for(item)
            item_href = escape_user_text(f"{rel_prefix}bulletins/{slug}/index.html", quote=True)
            title = escape_user_text(item.get(FIELDS.BULLETIN_TITLE) or "Untitled Bulletin")
            body = escape_user_text(normalize_bulletin_body(item.get(FIELDS.BULLETIN_BODY) or ""))
            raw_ts = item.get(FIELDS.BULLETIN_UPDATED_AT) or item.get(FIELDS.BULLETIN_CREATED_AT) or ""
            date_iso = format_pacific_date(raw_ts)[0]
            date_disp = format_pacific_display_date(raw_ts)
            date_html = (
                f'<time class="becss-compact-list__date" datetime="{date_iso}" title="{date_iso} PT">'
                f"{escape_user_text(date_disp)}</time>"
                if date_disp
                else ""
            )
            entries.append(
                '<article class="becss-bulletin-feed__item">'
                '<div class="becss-bulletin-feed__head">'
                f'<h2 class="becss-bulletin-feed__title"><a href="{item_href}">{title}</a></h2>'
                f"{date_html}"
                "</div>"
                f'<p class="becss-bulletin-feed__text">{body}</p>'
                f'<a class="becss-inline-link" href="{item_href}">Permalink &rarr;</a>'
                "</article>"
            )

        feed_body = (
            f'<div class="becss-bulletin-feed">{"".join(entries)}</div>'
            if entries
            else '<p class="becss-empty-state">No bulletins published yet.</p>'
        )
        pagination_html = _render_pagination_nav(page_num, total_pages, rel_prefix)
        page_label = "Bulletins" if page_num == 1 else f"Bulletins - Page {page_num}"
        breadcrumbs = f'<a href="{rel_prefix}index.html">Home</a> / {page_label}'

        tokens = build_ctx.base_tokens(rel_prefix, f"{build_ctx.site_title} Bulletins")
        tokens.update(
            {
                "PAGE_TITLE": page_label,
                "BREADCRUMBS": breadcrumbs,
                "PAGE_META": f"{len(published)} bulletin(s) total",
                "HERO_MEDIA": "",
                "PAGE_BODY": feed_body + pagination_html,
            }
        )
        outputs[rel_path] = render_template(build_ctx.load_template("scaffold_content_page.html"), tokens, strict=True)

    return outputs

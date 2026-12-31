# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 3 Domain: Declarative Home Page Widget System (8x3 Top + 2-Col 4x4 Mid Slots).
Schema-driven widget registry with zero-CDN pure-CSS BECSS output, strict HTML/URL
sanitization, Pacific Time YYYY-MM-DD PT dates, and Author placeholder fallbacks.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations
import logging

import json
from typing import Any, Callable, Dict, List, Optional, Tuple

from src.domain.dom_bulletins import BULLETIN_PAGE_SIZE, render_bulletin_home_component
from src.domain.dom_projects import (
    is_project_published,
    parse_project_meta,
    render_github_repo_widget,
    render_project_bulletin_feed,
)
from src.domain.dom_routes import editorial_page_route
from src.infra.inf_time import (
    effective_page_timestamp,
    format_pacific_date,
    format_pacific_display_date,
    format_pacific_display_timestamp,
)
from src.domain.dom_security import (
    escape_user_text,
    is_published_status,
    safe_int,
    sanitize_html,
    sanitize_slug,
    sanitize_url,
)
from src.infra.inf_schema_fields import FIELDS

HOME_LAYOUT_GROUP = "home_layout"

DEFAULT_LEFT_CTA_CONFIG: Dict[str, str] = {
    "badge": "GET STARTED",
    "heading": "Explore the Editorial Archive",
    "body": "Browse guides and dispatches by category.",
    "button_text": "Browse Editorial Feed",
    "button_url": "blog/index.html",
    "secondary_text": "",
    "secondary_url": "",
    "variant": "accent-border",
}

DEFAULT_RIGHT_CTA_CONFIG: Dict[str, str] = {
    "badge": "HIGHLIGHT",
    "heading": "Built with BEJSON 105",
    "body": "Static publishing backed by BEJSON 105.",
    "button_text": "Read Latest Posts",
    "button_url": "blog/index.html",
    "secondary_text": "",
    "secondary_url": "",
    "variant": "surface",
}

DEFAULT_NEWS_8X3_CONFIG: Dict[str, str] = {
    "heading": "Bulletins",
    "limit": "10",
}

DEFAULT_HOME_LAYOUT_CONFIG: Dict[str, str] = {
    "home_top_enabled": "true",
    "home_top_widget_type": "news_latest_bulletin_feed",
    "home_top_widget_config": json.dumps(DEFAULT_NEWS_8X3_CONFIG),
    "home_mid_left_widget_type": "cta_card",
    "home_mid_left_widget_config": json.dumps(DEFAULT_LEFT_CTA_CONFIG),
    "home_mid_right_widget_type": "cta_card",
    "home_mid_right_widget_config": json.dumps(DEFAULT_RIGHT_CTA_CONFIG),
    "home_featured_heading": "Featured Posts",
    "home_featured_mode": "latest_published",
    "home_featured_category_uuid": "",
    "home_featured_limit": "12",
    "home_exclude_top_ids": "true",
    "home_custom_section_mode": "disabled",
    "home_custom_section_heading": "",
    "home_custom_html": "",
    "home_article_page_uuid": "",
}

HOME_CUSTOM_SECTION_MODES = frozenset({"disabled", "custom_html", "article", "both"})
MAX_HOME_CUSTOM_HTML_LEN = 65536

CTA_VARIANT_CLASSES: Dict[str, str] = {
    "surface": "becss-home-cta--surface",
    "accent-border": "becss-home-cta--accent-border",
    "high-contrast": "becss-home-cta--high-contrast",
}


LOGGER = logging.getLogger(__name__)

def _page_href(build_ctx: Any, page_record: Dict[str, Any]) -> str:
    """Perform page href."""
    cat_slug = build_ctx.category_slug(page_record.get(FIELDS.PAGE_CAT_UUID_FK))
    page_slug = sanitize_slug(
        page_record.get(FIELDS.PAGE_SLUG),
        fallback=sanitize_slug(page_record[FIELDS.RECORD_UUID])
    )
    return editorial_page_route(page_record.get(FIELDS.PAGE_TYPE) or "blog", cat_slug, page_slug)


def _render_news_latest_bulletin_feed(
    slot_id: str,
    params: Dict[str, str],
    build_ctx: Any,
    _published_pages: List[Dict[str, Any]],
) -> Tuple[str, List[str]]:
    """Render news latest bulletin feed."""
    heading = (params.get("heading") or "Bulletins").strip()
    limit = max(1, min(BULLETIN_PAGE_SIZE, safe_int(params.get("limit"), BULLETIN_PAGE_SIZE)))
    bulletins = list(getattr(build_ctx, "bulletins", []) or [])
    markup = render_bulletin_home_component(
        bulletins,
        slot_id=slot_id,
        heading=heading,
        limit=limit,
    )
    return markup, []


def _render_bulletin_banner(
    slot_id: str,
    params: Dict[str, str],
    _build_ctx: Any,
    _published_pages: List[Dict[str, Any]],
) -> Tuple[str, List[str]]:
    """Render bulletin banner."""
    badge = escape_user_text((params.get("badge") or "BULLETIN").strip())
    heading = escape_user_text((params.get("heading") or "").strip())
    body = escape_user_text((params.get("body") or "").strip())
    btn_text = escape_user_text((params.get("button_text") or "").strip())
    btn_url = escape_user_text(
        sanitize_url(params.get("button_url") or "", allow_relative=True, default=""),
        quote=True
    )
    if not heading and not body:
        return "", []
    btn_html = (
        f'<div class="becss-home-news-lead__foot"><a class="becss-home-cta__btn" href="{btn_url}">{btn_text}</a></div>'
        if btn_text and btn_url
        else ""
    )
    markup = (
        f'<section class="becss-home-zone--8x3" data-home-slot="{escape_user_text(slot_id, quote=True)}">'
        '<div class="becss-home-bulletin-fallback">'
        f'<span class="becss-badge">{badge}</span>'
        f'<h2 class="becss-home-news-lead__title">{heading}</h2>'
        f'<p class="becss-home-news-lead__excerpt">{body}</p>'
        f"{btn_html}"
        "</div></section>"
    )
    return markup, []


def _render_cta_card(
    slot_id: str,
    params: Dict[str, str],
    _build_ctx: Any,
    _published_pages: List[Dict[str, Any]],
) -> Tuple[str, List[str]]:
    """Render cta card."""
    heading = escape_user_text((params.get("heading") or "").strip())
    body = escape_user_text((params.get("body") or "").strip())
    if not heading and not body:
        return "", []
    badge = escape_user_text((params.get("badge") or "").strip())
    btn_text = escape_user_text((params.get("button_text") or "").strip())
    btn_url = escape_user_text(
        sanitize_url(params.get("button_url") or "", allow_relative=True, default=""),
        quote=True
    )
    sec_text = escape_user_text((params.get("secondary_text") or "").strip())
    sec_url = escape_user_text(
        sanitize_url(params.get("secondary_url") or "", allow_relative=True, default=""),
        quote=True
    )
    variant = CTA_VARIANT_CLASSES.get((params.get("variant") or "surface").strip().lower(), "becss-home-cta--surface")

    badge_html = f'<span class="becss-badge">{badge}</span>' if badge else ""
    body_html = f'<p class="becss-home-cta__body">{body}</p>' if body else ""
    actions: List[str] = []
    if btn_text and btn_url:
        actions.append(f'<a class="becss-inline-link" href="{btn_url}">{btn_text} &rarr;</a>')
    if sec_text and sec_url:
        actions.append(f'<a class="becss-inline-link" href="{sec_url}">{sec_text}</a>')
    actions_html = f'<div class="becss-home-cta__actions">{"".join(actions)}</div>' if actions else ""

    markup = (
        f'<article class="becss-home-widget--4x4 becss-home-cta {variant}" '
        f'data-home-slot="{escape_user_text(slot_id, quote=True)}">'
        f"{badge_html}"
        f'<h2 class="becss-home-cta__title">{heading}</h2>'
        f"{body_html}"
        f"{actions_html}"
        "</article>"
    )
    return markup, []


def _render_category_spotlight(
    slot_id: str,
    params: Dict[str, str],
    build_ctx: Any,
    published_pages: List[Dict[str, Any]],
) -> Tuple[str, List[str]]:
    """Render category spotlight."""
    cat_uuid = (params.get("category_uuid") or "").strip()
    limit = max(1, min(6, safe_int(params.get("limit"), 4)))
    matched = (
        [page for page in published_pages
        if page.get(FIELDS.PAGE_CAT_UUID_FK) == cat_uuid] if cat_uuid else list(published_pages)
    )
    heading = escape_user_text((params.get("heading") or build_ctx.category_name(cat_uuid) or "Spotlight").strip())
    items_html: List[str] = []
    for item in matched[:limit]:
        item_href = escape_user_text(_page_href(build_ctx, item), quote=True)
        item_title = escape_user_text(item.get(FIELDS.PAGE_TITLE) or "Untitled")
        item_raw_ts = effective_page_timestamp(item)
        item_iso = format_pacific_date(item_raw_ts)[0]
        item_disp = format_pacific_display_date(item_raw_ts)
        date_el = (
            f'<time class="becss-home-news-rail__date" datetime="{item_iso}" title="{item_iso} PT">'
            f'{escape_user_text(item_disp)}</time>'
            if item_disp
            else ""
        )
        items_html.append(
            f'<li class="becss-home-news-rail__item">'
            f'<a class="becss-home-news-rail__link" href="{item_href}">{item_title}</a>'
            f"{date_el}"
            "</li>"
        )
    list_block = (
        f'<ul class="becss-home-news-rail__list">{"".join(items_html)}</ul>'
        if items_html
        else '<p class="becss-home-cta__body">No published pages in this spotlight yet.</p>'
    )
    footer_href = f"category/{build_ctx.category_slug(cat_uuid)}/index.html" if cat_uuid else "blog/index.html"
    markup = (
        '<article class="becss-home-widget--4x4 becss-home-cta becss-home-cta--surface" '
        f'data-home-slot="{escape_user_text(slot_id, quote=True)}">'
        '<span class="becss-badge">SPOTLIGHT</span>'
        f'<h2 class="becss-home-cta__title">{heading}</h2>'
        f"{list_block}"
        '<div class="becss-home-cta__actions"><a class="becss-home-cta__link" '
        f'href="{escape_user_text(footer_href, quote=True)}">View All &rarr;</a></div>'
        "</article>"
    )
    return markup, []


def _render_quick_links(
    slot_id: str,
    params: Dict[str, str],
    _build_ctx: Any,
    _published_pages: List[Dict[str, Any]],
) -> Tuple[str, List[str]]:
    """Render quick links."""
    badge = escape_user_text((params.get("badge") or "QUICK LINKS").strip())
    heading = escape_user_text((params.get("heading") or "Resources").strip())
    rows: List[str] = []
    for raw_line in (params.get("links_lines") or "").splitlines():
        if "|" not in raw_line:
            continue
        label_part, url_part = raw_line.split("|", 1)
        safe_label = escape_user_text(label_part.strip())
        safe_url = escape_user_text(sanitize_url(url_part.strip(), allow_relative=True, default=""), quote=True)
        if safe_label and safe_url:
            rows.append(
                f'<li class="becss-home-news-rail__item">'
                f'<a class="becss-home-news-rail__link" href="{safe_url}">{safe_label}</a></li>'
            )
    if not rows:
        return "", []
    markup = (
        '<article class="becss-home-widget--4x4 becss-home-cta becss-home-cta--surface" '
        f'data-home-slot="{escape_user_text(slot_id, quote=True)}">'
        f'<span class="becss-badge">{badge}</span>'
        f'<h2 class="becss-home-cta__title">{heading}</h2>'
        f'<ul class="becss-home-news-rail__list">{"".join(rows)}</ul>'
        "</article>"
    )
    return markup, []


def _render_custom_html_card(
    slot_id: str,
    params: Dict[str, str],
    _build_ctx: Any,
    _published_pages: List[Dict[str, Any]],
) -> Tuple[str, List[str]]:
    """Render custom html card."""
    badge = escape_user_text((params.get("badge") or "NOTE").strip())
    heading = escape_user_text((params.get("heading") or "").strip())
    safe_body = sanitize_html(params.get("body_html") or "")
    if not heading and not safe_body.strip():
        return "", []
    markup = (
        '<article class="becss-home-widget--4x4 becss-home-cta becss-home-cta--surface" '
        f'data-home-slot="{escape_user_text(slot_id, quote=True)}">'
        f'<span class="becss-badge">{badge}</span>'
        f'<h2 class="becss-home-cta__title">{heading}</h2>'
        f'<div class="becss-home-cta__body">{safe_body}</div>'
        "</article>"
    )
    return markup, []



def _find_project_by_slug(build_ctx: Any, project_slug: str) -> Optional[Dict[str, Any]]:
    """Find project by slug."""
    wanted = sanitize_slug(project_slug, fallback="")
    if not wanted:
        return None
    for proj in (getattr(build_ctx, "projects_by_uuid", {}) or {}).values():
        if not is_project_published(proj):
            continue
        if build_ctx.project_slug(proj[FIELDS.RECORD_UUID]) == wanted:
            return proj
    return None


def _render_project_bulletin_feed(
    slot_id: str,
    params: Dict[str, str],
    build_ctx: Any,
    published_pages: List[Dict[str, Any]],
) -> Tuple[str, List[str]]:
    """Render project bulletin feed."""
    project_slug = (params.get(FIELDS.PROJECT_SLUG) or "").strip()
    limit = max(1, min(20, safe_int(params.get("limit"), 10)))
    target_proj = _find_project_by_slug(build_ctx, project_slug) if project_slug else None
    if project_slug:
        if target_proj:
            matched = (
                [row for row in published_pages
                if row.get(FIELDS.PAGE_PROJECT_UUID_FK) == target_proj[FIELDS.RECORD_UUID]]
            )
            default_heading = f"{target_proj.get(FIELDS.PROJECT_TITLE) or 'Project'} Updates"
            archive_href = f"projects/{build_ctx.project_slug(target_proj[FIELDS.RECORD_UUID])}/index.html"
            archive_label = "Project Hub"
        else:
            matched = []
            default_heading = "Project Updates"
            archive_href = "projects/index.html"
            archive_label = "All Projects"
    else:
        published_proj_uuids = {
            uuid_key
            for uuid_key, proj_rec in (getattr(build_ctx, "projects_by_uuid", {}) or {}).items()
            if is_project_published(proj_rec)
        }
        matched = [row for row in published_pages if row.get(FIELDS.PAGE_PROJECT_UUID_FK) in published_proj_uuids]
        default_heading = "Project Updates"
        archive_href = "projects/index.html"
        archive_label = "All Projects"
    heading = (params.get("heading") or default_heading).strip()
    markup = render_project_bulletin_feed(
        matched,
        build_ctx,
        rel_prefix="",
        heading=heading,
        limit=limit,
        slot_id=slot_id,
        archive_href=archive_href,
        archive_label=archive_label,
    )
    return markup, [row[FIELDS.RECORD_UUID] for row in matched[:limit]]


def _render_github_repo_widget(
    slot_id: str,
    params: Dict[str, str],
    build_ctx: Any,
    _published_pages: List[Dict[str, Any]],
) -> Tuple[str, List[str]]:
    """Render github repo widget."""
    project_slug = (params.get(FIELDS.PROJECT_SLUG) or "").strip()
    repo_url = (params.get("repo_url") or "").strip()
    heading = (params.get("heading") or "").strip()
    stats: Dict[str, Any] = {}
    target_proj = _find_project_by_slug(build_ctx, project_slug) if project_slug else None
    if target_proj:
        meta = parse_project_meta(target_proj.get(FIELDS.PROJECT_SPEC_META_JSON) or "")
        bindings = meta.get("bindings") or {}
        repo_url = repo_url or bindings.get("project_repo") or target_proj.get(FIELDS.PROJECT_GITHUB_URL) or ""
        stats = meta.get("stats") or {}
        heading = heading or target_proj.get(FIELDS.PROJECT_TITLE) or ""
    widget_html = render_github_repo_widget(repo_url, stats, heading=heading)
    if not widget_html:
        return "", []
    return f'<div data-home-slot="{escape_user_text(slot_id, quote=True)}">{widget_html}</div>', []


def _render_featured_projects(
    slot_id: str,
    params: Dict[str, str],
    build_ctx: Any,
    _published_pages: List[Dict[str, Any]],
) -> Tuple[str, List[str]]:
    """Render featured projects."""
    heading = escape_user_text((params.get("heading") or "Featured Projects").strip())
    max_items = max(1, min(12, safe_int(params.get("max_items"), 4)))
    published_projects = [
        proj
        for proj in (getattr(build_ctx, "projects_by_uuid", {}) or {}).values()
        if is_project_published(proj)
    ]
    published_projects.sort(
        key=lambda item: (
            str(item.get(FIELDS.PROJECT_CREATED_AT) or ""),
            (item.get(FIELDS.PROJECT_TITLE) or "").lower(),
        ),
        reverse=True,
    )
    cards: List[str] = []
    for proj in published_projects[:max_items]:
        proj_slug = build_ctx.project_slug(proj[FIELDS.RECORD_UUID])
        proj_href = escape_user_text(f"projects/{proj_slug}/index.html", quote=True)
        proj_title = escape_user_text(proj.get(FIELDS.PROJECT_TITLE) or "Untitled Project")
        proj_sub = escape_user_text(proj.get(FIELDS.PROJECT_SUB) or "")
        era = escape_user_text(proj.get(FIELDS.PROJECT_ERA) or "")
        era_html = f'<span class="becss-badge">Era {era}</span> ' if era else ""
        sub_html = f'<p class="becss-home-cta__body">{proj_sub}</p>' if proj_sub else ""
        cards.append(
            '<li class="becss-home-news-rail__item">'
            f'{era_html}<a class="becss-home-news-rail__link" href="{proj_href}">{proj_title}</a>'
            f"{sub_html}"
            "</li>"
        )
    list_block = (
        f'<ul class="becss-home-news-rail__list">{"".join(cards)}</ul>'
        if cards
        else '<p class="becss-home-cta__body">No published projects yet.</p>'
    )
    markup = (
        '<article class="becss-home-widget--4x4 becss-home-cta becss-home-cta--surface" '
        f'data-home-slot="{escape_user_text(slot_id, quote=True)}">'
        '<span class="becss-badge">PROJECTS</span>'
        f'<h2 class="becss-home-cta__title">{heading}</h2>'
        f"{list_block}"
        '<div class="becss-home-cta__actions"><a class="becss-home-cta__link" href="projects/index.html">'
        'All Projects &rarr;</a></div>'
        "</article>"
    )
    return markup, []


def _render_none(
    _slot_id: str,
    _params: Dict[str, str],
    _build_ctx: Any,
    _published_pages: List[Dict[str, Any]],
) -> Tuple[str, List[str]]:
    """Render none."""
    return "", []


HOME_WIDGET_REGISTRY: Dict[str, Dict[str, Any]] = {
    "news_latest_bulletin_feed": {
        "label": "Bulletins Compact Collapsible Feed",
        "description": (
            "Scrollable 2-column table of the latest 10 short bulletins "
            "with click-to-expand cards and Read links."
        ),
        "compatible_slots": ("8x3",),
        "params": [
            {"name": "heading", "label": "Widget Heading", "type": "text", "default": "Bulletins"},
            {"name": "limit", "label": "Max Bulletins (1-10)", "type": "number", "default": "10"},
        ],
        "renderer": _render_news_latest_bulletin_feed,
    },
    "bulletin_banner": {
        "label": "Manual Bulletin Banner (8x3)",
        "description": "Full-width announcement banner with optional CTA button.",
        "compatible_slots": ("8x3",),
        "params": [
            {"name": "badge", "label": "Badge", "type": "text", "default": "BULLETIN"},
            {"name": "heading", "label": "Headline", "type": "text", "default": ""},
            {"name": "body", "label": "Announcement Body", "type": "textarea", "default": ""},
            {"name": "button_text", "label": "Button Text (Optional)", "type": "text", "default": ""},
            {"name": "button_url", "label": "Button URL (Optional)", "type": "text", "default": ""},
        ],
        "renderer": _render_bulletin_banner,
    },
    "cta_card": {
        "label": "Customizable Call-to-Action (4x4)",
        "description": (
            "High-contrast CTA card with badge, headline, body, "
            "primary button, and optional secondary link."
        ),
        "compatible_slots": ("4x4",),
        "params": [
            {"name": "badge", "label": "Badge / Eyebrow", "type": "text", "default": "FEATURED"},
            {"name": "heading", "label": "Heading", "type": "text", "default": ""},
            {"name": "body", "label": "Body Copy", "type": "textarea", "default": ""},
            {"name": "button_text", "label": "Primary Button Label", "type": "text", "default": ""},
            {"name": "button_url", "label": "Primary Button URL", "type": "text", "default": "blog/index.html"},
            {"name": "secondary_text", "label": "Secondary Link Label (Optional)", "type": "text", "default": ""},
            {"name": "secondary_url", "label": "Secondary Link URL (Optional)", "type": "text", "default": ""},
            {
                "name": "variant",
                "label": "Style Variant",
                "type": "select",
                "default": "surface",
                "options": [
                    ("surface", "Surface (Neutral)"),
                    ("accent-border", "Accent Border (#DE2626)"),
                    ("high-contrast", "High Contrast"),
                ],
            },
        ],
        "renderer": _render_cta_card,
    },
    "category_spotlight": {
        "label": "Category Spotlight List (4x4)",
        "description": "Compact list of newest posts from one editorial category.",
        "compatible_slots": ("4x4",),
        "params": [
            {"name": "heading", "label": "Heading", "type": "text", "default": "Category Spotlight"},
            {"name": "category_uuid", "label": "Editorial Category", "type": "editorial_category", "default": ""},
            {"name": "limit", "label": "Items (1-6)", "type": "number", "default": "4"},
        ],
        "renderer": _render_category_spotlight,
    },
    "quick_links": {
        "label": "Quick Links Panel (4x4)",
        "description": "Curated vertical link list (one 'Label | URL' per line).",
        "compatible_slots": ("4x4",),
        "params": [
            {"name": "badge", "label": "Badge", "type": "text", "default": "QUICK LINKS"},
            {"name": "heading", "label": "Heading", "type": "text", "default": "Key Resources"},
            {
                "name": "links_lines",
                "label": "Links (Label | URL per line)",
                "type": "textarea",
                "default": "Editorial Feed | blog/index.html"
            },
        ],
        "renderer": _render_quick_links,
    },
    "custom_html_card": {
        "label": "Custom Sanitized Block (4x4)",
        "description": "Custom sanitized HTML/text card for notices or short copy.",
        "compatible_slots": ("4x4",),
        "params": [
            {"name": "badge", "label": "Badge", "type": "text", "default": "INFO"},
            {"name": "heading", "label": "Heading", "type": "text", "default": ""},
            {"name": "body_html", "label": "Body (Sanitized HTML)", "type": "textarea", "default": ""},
        ],
        "renderer": _render_custom_html_card,
    },
    "featured_projects": {
        "label": "Featured Projects Grid (8x3 / 4x4)",
        "description": "Showcase list of published projects with direct links to each project hub.",
        "compatible_slots": ("8x3", "4x4"),
        "params": [
            {"name": "heading", "label": "Widget Heading", "type": "text", "default": "Featured Projects"},
            {"name": "max_items", "label": "Max Projects (1-12)", "type": "number", "default": "4"},
        ],
        "renderer": _render_featured_projects,
    },
    "project_bulletin_feed": {
        "label": "Project-Scoped Bulletin Feed (8x3 / 4x4)",
        "description": (
            "Compact scrollable bulletin feed of editorial posts bound to a project "
            "(or all project-bound posts)."
        ),
        "compatible_slots": ("8x3", "4x4"),
        "params": [
            {"name": "heading", "label": "Widget Heading", "type": "text", "default": "Project Updates"},
            {
                "name": "project_slug",
                "label": "Project (blank = all projects)",
                "type": "project_select",
                "default": ""
            },
            {"name": "limit", "label": "Max Posts (1-20)", "type": "number", "default": "10"},
        ],
        "renderer": _render_project_bulletin_feed,
    },
    "github_repo_widget": {
        "label": "GitHub Repository Widget (4x4 / 8x3)",
        "description": (
            "Compact GitHub repo card bound to a project slug or GitHub URL with synced stats, topics, and quick "
            "links."
        ),
        "compatible_slots": ("4x4", "8x3"),
        "params": [
            {"name": "heading", "label": "Heading (Optional)", "type": "text", "default": ""},
            {"name": "project_slug", "label": "Project (Optional)", "type": "project_select", "default": ""},
            {"name": "repo_url", "label": "GitHub Repo URL (Optional override)", "type": "text", "default": ""},
        ],
        "renderer": _render_github_repo_widget,
    },
    "none": {
        "label": "Hidden / Disabled",
        "description": "Do not render this widget slot.",
        "compatible_slots": ("8x3", "4x4"),
        "params": [],
        "renderer": _render_none,
    },
}


def widgets_for_slot_size(slot_size: str) -> List[Tuple[str, Dict[str, Any]]]:
    """Perform widgets for slot size."""
    return [
        (widget_key, spec)
        for widget_key, spec in HOME_WIDGET_REGISTRY.items()
        if slot_size in spec.get("compatible_slots", ())
    ]


def parse_widget_json(raw_json: Optional[str], fallback: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Parse widget json."""
    base = dict(fallback or {})
    if not raw_json:
        return base
    try:
        parsed = json.loads(raw_json)
        if isinstance(parsed, dict):
            for key, value in parsed.items():
                base[str(key)] = "" if value is None else str(value)
    except (TypeError, ValueError) as exc:
        LOGGER.warning("Malformed home widget JSON (%s); using fallback values.", exc)
    return base


def parse_home_layout_config(site_config: Dict[str, str]) -> Dict[str, Any]:
    """Resolve full home page layout config from SiteConfig with safe defaults."""
    resolved = dict(DEFAULT_HOME_LAYOUT_CONFIG)
    for key in DEFAULT_HOME_LAYOUT_CONFIG:
        if key in site_config and site_config[key] is not None:
            resolved[key] = str(site_config[key])

    top_type = resolved["home_top_widget_type"]
    if top_type not in HOME_WIDGET_REGISTRY or "8x3" not in HOME_WIDGET_REGISTRY[top_type]["compatible_slots"]:
        top_type = "news_latest_bulletin_feed"

    left_type = resolved["home_mid_left_widget_type"]
    if left_type not in HOME_WIDGET_REGISTRY or "4x4" not in HOME_WIDGET_REGISTRY[left_type]["compatible_slots"]:
        left_type = "cta_card"

    right_type = resolved["home_mid_right_widget_type"]
    if right_type not in HOME_WIDGET_REGISTRY or "4x4" not in HOME_WIDGET_REGISTRY[right_type]["compatible_slots"]:
        right_type = "cta_card"

    return {
        "top_enabled": resolved["home_top_enabled"].strip().lower() == "true",
        "top_type": top_type,
        "top_config": parse_widget_json(
            resolved["home_top_widget_config"],
            DEFAULT_NEWS_8X3_CONFIG if top_type == "news_latest_bulletin_feed" else {}
        ),
        "mid_left_type": left_type,
        "mid_left_config": parse_widget_json(
            resolved["home_mid_left_widget_config"],
            DEFAULT_LEFT_CTA_CONFIG if left_type == "cta_card" else {}
        ),
        "mid_right_type": right_type,
        "mid_right_config": parse_widget_json(
            resolved["home_mid_right_widget_config"],
            DEFAULT_RIGHT_CTA_CONFIG if right_type == "cta_card" else {}
        ),
        "featured_heading": resolved["home_featured_heading"].strip() or "Featured Posts",
        "featured_mode": resolved["home_featured_mode"] if resolved["home_featured_mode"] in (
            "latest_published",
            "category_filtered"
        ) else "latest_published",
        "featured_category_uuid": resolved["home_featured_category_uuid"].strip(),
        "featured_limit": max(1, min(48, safe_int(resolved["home_featured_limit"], 12))),
        "exclude_top_ids": resolved["home_exclude_top_ids"].strip().lower() == "true",
        "custom_section_mode": (
            resolved["home_custom_section_mode"].strip().lower()
            if resolved["home_custom_section_mode"].strip().lower() in HOME_CUSTOM_SECTION_MODES
            else "disabled"
        ),
        "custom_section_heading": resolved["home_custom_section_heading"].strip(),
        "custom_html": resolved["home_custom_html"][:MAX_HOME_CUSTOM_HTML_LEN],
        "article_page_uuid": resolved["home_article_page_uuid"].strip(),
    }


def render_home_widget(
    slot_id: str,
    widget_type: str,
    params: Dict[str, str],
    build_ctx: Any,
    published_pages: List[Dict[str, Any]],
) -> Tuple[str, List[str]]:
    """Dispatch a registered home widget renderer safely."""
    spec = HOME_WIDGET_REGISTRY.get(widget_type)
    if not spec:
        return "", []
    renderer: Callable[..., Tuple[str, List[str]]] = spec["renderer"]
    return renderer(slot_id, params, build_ctx, published_pages)


def _render_home_article_block(
    article_record: Dict[str, Any],
    build_ctx: Any,
) -> str:
    """Render home article block."""
    article_uuid = article_record[FIELDS.RECORD_UUID]
    article_href = _page_href(build_ctx, article_record)
    title_html = escape_user_text(article_record.get(FIELDS.PAGE_TITLE) or "Untitled Article")

    meta_parts: List[str] = []
    author_uuid = build_ctx.effective_author_uuid(article_record) or ""
    author_rec = getattr(build_ctx, "authors_by_uuid", {}).get(author_uuid)
    if author_rec and author_rec.get(FIELDS.AUTHOR_DISPLAY_NAME):
        author_slug = build_ctx.author_slug(author_rec[FIELDS.RECORD_UUID])
        meta_parts.append(
            f'<a href="author/{author_slug}/index.html">{escape_user_text(author_rec[FIELDS.AUTHOR_DISPLAY_NAME])}</a>'
        )
    ts_raw = effective_page_timestamp(article_record)
    display_ts = format_pacific_display_timestamp(ts_raw)
    if display_ts:
        iso_date = format_pacific_date(ts_raw)[0]
        meta_parts.append(
            f'<time datetime="{escape_user_text(iso_date, quote=True)}" '
            f'title="{escape_user_text(display_ts, quote=True)}">{escape_user_text(display_ts)}</time>'
        )
    meta_html = (
        f'<p class="becss-home-article__meta">{" &middot; ".join(meta_parts)}</p>'
        if meta_parts
        else ""
    )

    body_data = build_ctx.read_body(article_uuid)
    raw_body = body_data.get("body_html") or f"<p>{escape_user_text(body_data.get('body_markdown', ''))}</p>"
    sanitized_body = sanitize_html(raw_body)
    return (
        '<article class="becss-home-article">'
        f'<header class="becss-home-article__head">'
        f'<h2 class="becss-home-article__title"><a href="{article_href}">{title_html}</a></h2>'
        f"{meta_html}"
        "</header>"
        f'<div class="becss-home-article__body becss-prose">{sanitized_body}</div>'
        f'<div class="becss-home-article__foot">'
        f'<a class="becss-home-cta__link" href="{article_href}">Read full article &rarr;</a>'
        "</div>"
        "</article>"
    )


def render_home_custom_section(
    home_cfg: Dict[str, Any],
    build_ctx: Any,
    published_pages: List[Dict[str, Any]],
) -> str:
    """Render the custom homepage HTML and/or selected published homepage article safely."""
    mode = (home_cfg.get("custom_section_mode") or "disabled").strip().lower()
    if mode not in HOME_CUSTOM_SECTION_MODES or mode == "disabled":
        return ""

    blocks: List[str] = []
    if mode in ("custom_html", "both"):
        raw_html = str(home_cfg.get("custom_html") or "")[:MAX_HOME_CUSTOM_HTML_LEN]
        clean_html = sanitize_html(raw_html).strip()
        if clean_html:
            blocks.append(f'<div class="becss-home-custom-html becss-prose">{clean_html}</div>')

    if mode in ("article", "both"):
        target_uuid = str(home_cfg.get("article_page_uuid") or "").strip()
        if target_uuid:
            matched_article = next(
                (
                    page_item
                    for page_item in published_pages
                    if page_item.get(FIELDS.RECORD_UUID) == target_uuid
                    and is_published_status(page_item.get(FIELDS.PAGE_STATUS))
                ),
                None,
            )
            if matched_article is not None:
                blocks.append(_render_home_article_block(matched_article, build_ctx))

    if not blocks:
        return ""

    heading_text = str(home_cfg.get("custom_section_heading") or "").strip()
    heading_html = (
        f'<h2 class="becss-home-section-head">{escape_user_text(heading_text)}</h2>'
        if heading_text
        else ""
    )
    return (
        '<section class="becss-home-custom-section" data-home-slot="home_custom_section" aria-label="Homepage Content">'
        f"{heading_html}{''.join(blocks)}"
        "</section>"
    )

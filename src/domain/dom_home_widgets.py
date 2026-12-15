"""
Tier 3 Domain: Declarative Home Page Widget System (8x3 Top + 2-Col 4x4 Mid Slots).
Schema-driven widget registry with zero-CDN pure-CSS BECSS output, strict HTML/URL
sanitization, Pacific Time YYYY-MM-DD PT dates, and Author placeholder fallbacks.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, Optional, Tuple

from src.domain.dom_bulletins import BULLETIN_PAGE_SIZE, render_bulletin_home_component
from src.domain.dom_card_renderer import format_pacific_date, format_pacific_display_date
from src.domain.dom_security import escape_user_text, safe_int, sanitize_html, sanitize_slug, sanitize_url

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
}

CTA_VARIANT_CLASSES: Dict[str, str] = {
    "surface": "becss-home-cta--surface",
    "accent-border": "becss-home-cta--accent-border",
    "high-contrast": "becss-home-cta--high-contrast",
}


def _page_href(build_ctx: Any, page_record: Dict[str, Any]) -> str:
    cat_slug = build_ctx.category_slug(page_record.get("page_cat_uuid_fk"))
    prefix_dir = "page" if (page_record.get("page_type") or "blog").strip().lower() == "page" else "blog"
    page_slug = sanitize_slug(page_record.get("page_slug"), fallback=sanitize_slug(page_record["record_uuid"]))
    return f"{prefix_dir}/{cat_slug}/{page_slug}/index.html"


def _render_news_latest_bulletin_feed(
    slot_id: str,
    params: Dict[str, str],
    build_ctx: Any,
    _published_pages: List[Dict[str, Any]],
) -> Tuple[str, List[str]]:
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
    badge = escape_user_text((params.get("badge") or "BULLETIN").strip())
    heading = escape_user_text((params.get("heading") or "").strip())
    body = escape_user_text((params.get("body") or "").strip())
    btn_text = escape_user_text((params.get("button_text") or "").strip())
    btn_url = escape_user_text(sanitize_url(params.get("button_url") or "", allow_relative=True, default=""), quote=True)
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
    heading = escape_user_text((params.get("heading") or "").strip())
    body = escape_user_text((params.get("body") or "").strip())
    if not heading and not body:
        return "", []
    badge = escape_user_text((params.get("badge") or "").strip())
    btn_text = escape_user_text((params.get("button_text") or "").strip())
    btn_url = escape_user_text(sanitize_url(params.get("button_url") or "", allow_relative=True, default=""), quote=True)
    sec_text = escape_user_text((params.get("secondary_text") or "").strip())
    sec_url = escape_user_text(sanitize_url(params.get("secondary_url") or "", allow_relative=True, default=""), quote=True)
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
        f'<article class="becss-home-widget--4x4 becss-home-cta {variant}" data-home-slot="{escape_user_text(slot_id, quote=True)}">'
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
    cat_uuid = (params.get("category_uuid") or "").strip()
    limit = max(1, min(6, safe_int(params.get("limit"), 4)))
    matched = [page for page in published_pages if page.get("page_cat_uuid_fk") == cat_uuid] if cat_uuid else list(published_pages)
    heading = escape_user_text((params.get("heading") or build_ctx.category_name(cat_uuid) or "Spotlight").strip())
    items_html: List[str] = []
    for item in matched[:limit]:
        item_href = escape_user_text(_page_href(build_ctx, item), quote=True)
        item_title = escape_user_text(item.get("page_title") or "Untitled")
        item_raw_ts = item.get("page_updated_at") or item.get("page_created_at") or ""
        item_iso = format_pacific_date(item_raw_ts)[0]
        item_disp = format_pacific_display_date(item_raw_ts)
        date_el = (
            f'<time class="becss-home-news-rail__date" datetime="{item_iso}" title="{item_iso} PT">{escape_user_text(item_disp)}</time>'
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
        f'<article class="becss-home-widget--4x4 becss-home-cta becss-home-cta--surface" data-home-slot="{escape_user_text(slot_id, quote=True)}">'
        '<span class="becss-badge">SPOTLIGHT</span>'
        f'<h2 class="becss-home-cta__title">{heading}</h2>'
        f"{list_block}"
        f'<div class="becss-home-cta__actions"><a class="becss-home-cta__link" href="{escape_user_text(footer_href, quote=True)}">View All &rarr;</a></div>'
        "</article>"
    )
    return markup, []


def _render_quick_links(
    slot_id: str,
    params: Dict[str, str],
    _build_ctx: Any,
    _published_pages: List[Dict[str, Any]],
) -> Tuple[str, List[str]]:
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
        f'<article class="becss-home-widget--4x4 becss-home-cta becss-home-cta--surface" data-home-slot="{escape_user_text(slot_id, quote=True)}">'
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
    badge = escape_user_text((params.get("badge") or "NOTE").strip())
    heading = escape_user_text((params.get("heading") or "").strip())
    safe_body = sanitize_html(params.get("body_html") or "")
    if not heading and not safe_body.strip():
        return "", []
    markup = (
        f'<article class="becss-home-widget--4x4 becss-home-cta becss-home-cta--surface" data-home-slot="{escape_user_text(slot_id, quote=True)}">'
        f'<span class="becss-badge">{badge}</span>'
        f'<h2 class="becss-home-cta__title">{heading}</h2>'
        f'<div class="becss-home-cta__body">{safe_body}</div>'
        "</article>"
    )
    return markup, []


def _render_none(
    _slot_id: str,
    _params: Dict[str, str],
    _build_ctx: Any,
    _published_pages: List[Dict[str, Any]],
) -> Tuple[str, List[str]]:
    return "", []


HOME_WIDGET_REGISTRY: Dict[str, Dict[str, Any]] = {
    "news_latest_bulletin_feed": {
        "label": "Bulletins Compact Collapsible Feed",
        "description": "Scrollable 2-column table of the latest 10 short bulletins with click-to-expand cards and Read links.",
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
        "description": "High-contrast CTA card with badge, headline, body, primary button, and optional secondary link.",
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
            {"name": "links_lines", "label": "Links (Label | URL per line)", "type": "textarea", "default": "Editorial Feed | blog/index.html"},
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
    "none": {
        "label": "Hidden / Disabled",
        "description": "Do not render this widget slot.",
        "compatible_slots": ("8x3", "4x4"),
        "params": [],
        "renderer": _render_none,
    },
}


def widgets_for_slot_size(slot_size: str) -> List[Tuple[str, Dict[str, Any]]]:
    return [
        (widget_key, spec)
        for widget_key, spec in HOME_WIDGET_REGISTRY.items()
        if slot_size in spec.get("compatible_slots", ())
    ]


def parse_widget_json(raw_json: Optional[str], fallback: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    base = dict(fallback or {})
    if not raw_json:
        return base
    try:
        parsed = json.loads(raw_json)
        if isinstance(parsed, dict):
            for key, value in parsed.items():
                base[str(key)] = "" if value is None else str(value)
    except (TypeError, ValueError):
        pass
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
        "top_config": parse_widget_json(resolved["home_top_widget_config"], DEFAULT_NEWS_8X3_CONFIG if top_type == "news_latest_bulletin_feed" else {}),
        "mid_left_type": left_type,
        "mid_left_config": parse_widget_json(resolved["home_mid_left_widget_config"], DEFAULT_LEFT_CTA_CONFIG if left_type == "cta_card" else {}),
        "mid_right_type": right_type,
        "mid_right_config": parse_widget_json(resolved["home_mid_right_widget_config"], DEFAULT_RIGHT_CTA_CONFIG if right_type == "cta_card" else {}),
        "featured_heading": resolved["home_featured_heading"].strip() or "Featured Posts",
        "featured_mode": resolved["home_featured_mode"] if resolved["home_featured_mode"] in ("latest_published", "category_filtered") else "latest_published",
        "featured_category_uuid": resolved["home_featured_category_uuid"].strip(),
        "featured_limit": max(1, min(48, safe_int(resolved["home_featured_limit"], 12))),
        "exclude_top_ids": resolved["home_exclude_top_ids"].strip().lower() == "true",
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

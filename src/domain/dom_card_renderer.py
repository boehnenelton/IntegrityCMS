# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 3 Domain: Modern Editorial Feed Card Renderer (v4 BECSS).
Renders balanced, equal-height BECSS editorial cards with:
- Clean 16:9 media frame (automatic light/dark backdrop fallback, zero duplicated title wall)
- Category kicker at the top of the body
- Bold 2-line clamped headline
- Comfortable 3-line clamped excerpt
- Quiet pinned bottom footer with monogram author chip and human-readable Pacific Time date
  (preserving ISO datetime, full Pacific YYYY-MM-DD HH:MM timestamp, and Unix epoch data-* attributes).
Zero per-post _feed.webp disk files are ever generated.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

from typing import Optional

from src.domain.dom_security import escape_user_text, sanitize_url
from src.domain.dom_theme_engine import normalize_theme
from src.infra.inf_time import (
    format_pacific_date,
    format_pacific_display_date,
    format_pacific_timestamp,
    parse_pacific_datetime,
)

_parse_pacific_datetime = parse_pacific_datetime

__all__ = [
    "_parse_pacific_datetime",
    "default_backdrop_filename",
    "format_pacific_date",
    "format_pacific_display_date",
    "render_feed_card",
]


def default_backdrop_filename(theme_name: str) -> str:
    """Perform default backdrop filename."""
    active = normalize_theme(theme_name)
    return "branding/feed_img_light.webp" if active == "light" else "branding/feed_img_dark.webp"


def _author_initial(author_name: str) -> str:
    """Perform author initial."""
    cleaned = (author_name or "").strip()
    for char in cleaned:
        if char.isalnum():
            return char.upper()
    return "A"


def _render_card_media_block(
    featured_asset_filename: Optional[str],
    safe_prefix: str,
    safe_title: str,
    safe_cat: str,
    theme_cls: str,
    backdrop_src: str,
    light_backdrop_src: str,
    dark_backdrop_src: str,
) -> str:
    """Render the card thumbnail or default theme backdrop media block."""
    overlay_badge = f'<span class="becss-card__overlay-badge">{safe_cat}</span>' if safe_cat else ""
    if featured_asset_filename and featured_asset_filename.strip():
        raw_asset_ref = featured_asset_filename.strip()
        if raw_asset_ref.lower().startswith(("https://", "http://")):
            img_src = escape_user_text(
                sanitize_url(raw_asset_ref, allow_relative=False, default=backdrop_src), quote=True
            )
        elif raw_asset_ref.startswith(("projects/", "images/")):
            img_src = escape_user_text(f"{safe_prefix}{raw_asset_ref}", quote=True)
        else:
            img_src = escape_user_text(f"{safe_prefix}assets/{raw_asset_ref}", quote=True)
        return (
            f'<div class="becss-card__media {theme_cls}">'
            f'<img src="{img_src}" alt="{safe_title}" decoding="async" '
            f'data-fallback="{backdrop_src}">'
            f'<div class="becss-card__overlay card-text-overlay-fallback">'
            f'<span class="becss-card__overlay-rule" aria-hidden="true"></span>'
            f"{overlay_badge}"
            f"</div></div>"
        )
    return (
        f'<div class="becss-card__media {theme_cls} is-default-backdrop">'
        f'<img src="{backdrop_src}" alt="{safe_title}" decoding="async" '
        f'data-light-backdrop="{light_backdrop_src}" data-dark-backdrop="{dark_backdrop_src}">'
        f'<div class="becss-card__overlay">'
        f'<span class="becss-card__overlay-rule" aria-hidden="true"></span>'
        f"{overlay_badge}"
        f"</div></div>"
    )


def render_feed_card(
    title: str,
    href: str,
    category_label: str = "",
    excerpt: str = "",
    featured_asset_filename: Optional[str] = None,
    theme_name: str = "dark",
    rel_prefix: str = "",
    author_name: str = "",
    timestamp_iso: str = "",
) -> str:
    """Render a modern BECSS editorial feed card with clean hierarchy, author chip, and Pacific date."""
    active = normalize_theme(theme_name)
    theme_cls = (
        "becss-card__media--light card-theme-light"
        if active == "light"
        else "becss-card__media--dark card-theme-dark"
    )
    backdrop = default_backdrop_filename(active)
    safe_prefix = rel_prefix if all(char in "./" for char in (rel_prefix or "")) else ""
    backdrop_src = escape_user_text(f"{safe_prefix}assets/{backdrop}", quote=True)
    light_backdrop_src = escape_user_text(f"{safe_prefix}assets/branding/feed_img_light.webp", quote=True)
    dark_backdrop_src = escape_user_text(f"{safe_prefix}assets/branding/feed_img_dark.webp", quote=True)

    safe_title = escape_user_text(title or "")
    safe_href = escape_user_text(sanitize_url(href, allow_relative=True, default="#"), quote=True)
    safe_cat = escape_user_text((category_label or "").strip())
    safe_excerpt = escape_user_text((excerpt or "").strip())
    display_author = (author_name or "").strip() or "Author"
    safe_author = escape_user_text(display_author)
    safe_initial = escape_user_text(_author_initial(display_author))

    pacific_iso, epoch_ts = format_pacific_date(timestamp_iso)
    pacific_full, _ = format_pacific_timestamp(timestamp_iso)
    display_date = format_pacific_display_date(timestamp_iso)
    safe_iso = escape_user_text(pacific_iso, quote=True)
    safe_full = escape_user_text(pacific_full, quote=True)
    safe_display_date = escape_user_text(display_date)

    media_block = _render_card_media_block(
        featured_asset_filename,
        safe_prefix,
        safe_title,
        safe_cat,
        theme_cls,
        backdrop_src,
        light_backdrop_src,
        dark_backdrop_src,
    )

    kicker_html = f'<span class="becss-card__kicker">{safe_cat}</span>' if safe_cat else ""
    excerpt_html = f'<p class="becss-card__excerpt">{safe_excerpt}</p>' if safe_excerpt else ""
    date_html = (
        f'<time class="becss-card__date" datetime="{safe_iso}" title="{safe_iso} PT">{safe_display_date}</time>'
        if safe_display_date
        else ""
    )
    byline_html = (
        '<footer class="becss-card__byline">'
        '<span class="becss-card__author-wrap">'
        f'<span class="becss-card__avatar" aria-hidden="true">{safe_initial}</span>'
        f'<span class="becss-card__author">{safe_author}</span>'
        "</span>"
        f"{date_html}"
        "</footer>"
    )

    return (
        f'<article class="becss-card" data-timestamp="{epoch_ts}" data-date="{safe_iso}" '
        f'data-pacific-timestamp="{safe_full}" '
        f'data-title="{escape_user_text((title or "").lower(), quote=True)}" '
        f'data-author="{escape_user_text(display_author.lower(), quote=True)}">'
        f'<a class="becss-card__link" href="{safe_href}" tabindex="-1" aria-hidden="true">{media_block}</a>'
        '<div class="becss-card__body">'
        f"{kicker_html}"
        f'<h3 class="becss-card__title"><a class="becss-card__title-link" href="{safe_href}">{safe_title}</a></h3>'
        f"{excerpt_html}"
        f"{byline_html}"
        "</div></article>"
    )

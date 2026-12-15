"""
Tier 3 Domain: Modern Editorial Feed Card Renderer (v4 BECSS).
Renders balanced, equal-height BECSS editorial cards with:
- Clean 16:9 media frame (automatic light/dark backdrop fallback, zero duplicated title wall)
- Category kicker at the top of the body
- Bold 2-line clamped headline
- Comfortable 3-line clamped excerpt
- Quiet pinned bottom footer with monogram author chip and human-readable Pacific Time date
  (preserving ISO datetime and Unix epoch data-* attributes for client-side sorting).
Zero per-post _feed.webp disk files are ever generated.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

from src.domain.dom_security import escape_user_text
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.domain.dom_security import sanitize_url
from src.domain.dom_theme_engine import normalize_theme

try:
    PACIFIC_TZ = ZoneInfo("America/Los_Angeles")
except ZoneInfoNotFoundError:
    PACIFIC_TZ = timezone(timedelta(hours=-8))


def _parse_pacific_datetime(raw_timestamp: Optional[str]) -> Optional[datetime]:
    raw = str(raw_timestamp or "").strip()
    if not raw:
        return None
    normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(PACIFIC_TZ)


def format_pacific_date(raw_timestamp: Optional[str]) -> Tuple[str, int]:
    """Convert an ISO-8601 timestamp to Pacific Time standard YYYY-MM-DD and Unix epoch seconds."""
    pacific_dt = _parse_pacific_datetime(raw_timestamp)
    if pacific_dt is None:
        return ("0000-00-00", 0)
    return (pacific_dt.strftime("%Y-%m-%d"), int(pacific_dt.timestamp()))


def format_pacific_display_date(raw_timestamp: Optional[str]) -> str:
    """Convert an ISO-8601 timestamp to a clean human-readable Pacific date (e.g. 'Jul 1, 2026').
    Returns an empty string when no valid timestamp is available so '0000-00-00' is never shown.
    """
    pacific_dt = _parse_pacific_datetime(raw_timestamp)
    if pacific_dt is None:
        return ""
    return f"{pacific_dt.strftime('%b')} {pacific_dt.day}, {pacific_dt.year}"


def default_backdrop_filename(theme_name: str) -> str:
    active = normalize_theme(theme_name)
    return "branding/feed_img_light.webp" if active == "light" else "branding/feed_img_dark.webp"


def _author_initial(author_name: str) -> str:
    cleaned = (author_name or "").strip()
    for char in cleaned:
        if char.isalnum():
            return char.upper()
    return "A"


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
    display_date = format_pacific_display_date(timestamp_iso)
    safe_iso = escape_user_text(pacific_iso, quote=True)
    safe_display_date = escape_user_text(display_date)

    overlay_badge = f'<span class="becss-card__overlay-badge">{safe_cat}</span>' if safe_cat else ""
    has_custom = bool(featured_asset_filename and featured_asset_filename.strip())
    if has_custom:
        img_src = escape_user_text(f"{safe_prefix}assets/{featured_asset_filename.strip()}", quote=True)
        media_block = (
            f'<div class="becss-card__media {theme_cls}">'
            f'<img src="{img_src}" alt="{safe_title}" loading="lazy" '
            f'data-fallback="{backdrop_src}">'
            f'<div class="becss-card__overlay card-text-overlay-fallback">'
            f'<span class="becss-card__overlay-rule" aria-hidden="true"></span>'
            f"{overlay_badge}"
            f"</div></div>"
        )
    else:
        media_block = (
            f'<div class="becss-card__media {theme_cls} is-default-backdrop">'
            f'<img src="{backdrop_src}" alt="{safe_title}" loading="lazy" '
            f'data-light-backdrop="{light_backdrop_src}" data-dark-backdrop="{dark_backdrop_src}">'
            f'<div class="becss-card__overlay">'
            f'<span class="becss-card__overlay-rule" aria-hidden="true"></span>'
            f"{overlay_badge}"
            f"</div></div>"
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

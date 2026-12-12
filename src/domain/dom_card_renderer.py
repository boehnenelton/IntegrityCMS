"""
Tier 3 Domain: Native Light/Dark Default Feed Card Renderer (v4 BECSS).
Renders BECSS feed cards with automatic theme backdrop fallback (feed_img_light.webp or
feed_img_dark.webp), runtime palette swap attributes, and dynamic uppercase title overlays.
Zero per-post _feed.webp disk files are ever generated.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import html
from typing import Optional

from src.domain.dom_security import sanitize_url
from src.domain.dom_theme_engine import normalize_theme


def default_backdrop_filename(theme_name: str) -> str:
    active = normalize_theme(theme_name)
    return "feed_img_light.webp" if active == "light" else "feed_img_dark.webp"


def render_feed_card(
    title: str,
    href: str,
    category_label: str = "",
    excerpt: str = "",
    featured_asset_filename: Optional[str] = None,
    theme_name: str = "dark",
    rel_prefix: str = "",
) -> str:
    """Render a BECSS HTML feed card with light/dark backdrop and onerror overlay fallback."""
    active = normalize_theme(theme_name)
    theme_cls = "becss-card__media--light card-theme-light" if active == "light" else "becss-card__media--dark card-theme-dark"
    backdrop = default_backdrop_filename(active)
    safe_prefix = rel_prefix if all(char in "./" for char in (rel_prefix or "")) else ""
    backdrop_src = html.escape(f"{safe_prefix}assets/{backdrop}", quote=True)
    light_backdrop_src = html.escape(f"{safe_prefix}assets/feed_img_light.webp", quote=True)
    dark_backdrop_src = html.escape(f"{safe_prefix}assets/feed_img_dark.webp", quote=True)

    safe_title = html.escape(title or "")
    safe_href = html.escape(sanitize_url(href, allow_relative=True, default="#"), quote=True)
    safe_cat = html.escape(category_label or "")
    safe_excerpt = html.escape(excerpt or "")

    has_custom = bool(featured_asset_filename and featured_asset_filename.strip())
    if has_custom:
        img_src = html.escape(f"{safe_prefix}assets/{featured_asset_filename.strip()}", quote=True)
        media_block = (
            f'<div class="becss-card__media {theme_cls}">'
            f'<img src="{img_src}" alt="{safe_title}" loading="lazy" '
            f'data-fallback="{backdrop_src}" '
            f'onerror="this.onerror=null;this.src=this.dataset.fallback;this.parentElement.classList.add(\'is-fallback\');">'
            f'<div class="becss-card__overlay card-text-overlay-fallback">'
            f'<div class="becss-card__overlay-title">{safe_title}</div>'
            f'<div class="becss-card__overlay-rule"></div>'
            f'<div class="becss-card__overlay-meta">{safe_cat}</div>'
            f"</div></div>"
        )
    else:
        media_block = (
            f'<div class="becss-card__media {theme_cls} is-default-backdrop">'
            f'<img src="{backdrop_src}" alt="{safe_title}" loading="lazy" '
            f'data-light-backdrop="{light_backdrop_src}" data-dark-backdrop="{dark_backdrop_src}">'
            f'<div class="becss-card__overlay">'
            f'<div class="becss-card__overlay-title">{safe_title}</div>'
            f'<div class="becss-card__overlay-rule"></div>'
            f'<div class="becss-card__overlay-meta">{safe_cat}</div>'
            f"</div></div>"
        )

    excerpt_html = f'<div class="becss-card__excerpt">{safe_excerpt}</div>' if safe_excerpt else ""
    meta_html = f'<div class="becss-card__meta">{safe_cat}</div>' if safe_cat else ""

    return (
        f'<article class="becss-card">'
        f'<a class="becss-card__link" href="{safe_href}">{media_block}</a>'
        f'<div class="becss-card__body">'
        f'<a class="becss-card__title" href="{safe_href}">{safe_title}</a>'
        f"{meta_html}"
        f"{excerpt_html}"
        f"</div></article>"
    )

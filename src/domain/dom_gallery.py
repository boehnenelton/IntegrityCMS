# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 3 Domain: Image Gallery, ImgBB Tracking Metadata, Albums & Shortcodes.
Mirrors dom_videos.py design: top main hero (latest/featured), 2x2 paginated grid,
public/unlisted/private visibility, [[gallery:slug]] & [[image:slug]] embeds.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from src.domain.dom_security import escape_user_text, safe_int, sanitize_slug, sanitize_url
from src.infra.inf_schema_fields import FIELDS

LOGGER = logging.getLogger(__name__)

GALLERY_VISIBILITIES: Tuple[str, ...] = ("public", "unlisted", "private")
GALLERY_HERO_MODES: Tuple[str, ...] = ("latest", "featured")
GALLERY_SOURCE_MODES: Tuple[str, ...] = ("imgbb", "external", "local")
GALLERY_SOURCE_LABELS: Dict[str, str] = {
    "imgbb": "ImgBB",
    "external": "External URL",
    "local": "Local File",
}
GALLERY_GRID_PAGE_SIZE = 4
ALBUM_KIND_MARKER = "image_album"
DEFAULT_UNSORTED_ALBUM_SLUG = "unsorted"
DEFAULT_UNSORTED_ALBUM_TITLE = "Unsorted"
ALBUM_STORAGE_PREFIX = "images/"
PROJECT_ALBUM_STORAGE_PREFIX = "projects/"

_BLOCKED_HOSTS = frozenset({"localhost", "localhost.localdomain", "0.0.0.0", "127.0.0.1", "::1"})
_GALLERY_SHORTCODE_RE = re.compile(r"\[\[gallery:([a-zA-Z0-9_-]{1,120})\]\]")
_IMAGE_SHORTCODE_RE = re.compile(r"\[\[image:([a-zA-Z0-9_-]{1,120})\]\]")
_ICON_BRAND_DOMAINS = frozenset({"branding", "theme", "icon", "icons", "favicon"})
_ICON_BRAND_PREFIXES = ("branding/", "assets/branding/", "theme/", "assets/theme/")
_ICON_BRAND_NAME_RE = re.compile(r"(?:^|[_/-])(icon|favicon|apple-touch-icon|logo)(?:[_.-]|$)", re.IGNORECASE)


def is_icon_or_brand_imagery(asset_rec: Dict[str, Any]) -> bool:
    """Return True when a MediaAsset represents icon, favicon, logo, or site branding/theme imagery."""
    if asset_rec.get(FIELDS.ASSET_IS_BRAND_DEFAULT):
        return True
    domain = str(asset_rec.get(FIELDS.ASSET_DOMAIN) or "").strip().lower()
    if domain in _ICON_BRAND_DOMAINS:
        return True
    raw_fname = str(asset_rec.get(FIELDS.ASSET_FILENAME) or "").strip().replace("\\", "/").lstrip("/")
    fname_lower = raw_fname.lower()
    if fname_lower.startswith(_ICON_BRAND_PREFIXES):
        return True
    base_name = fname_lower.rsplit("/", 1)[-1] if fname_lower else ""
    orig_name = str(asset_rec.get(FIELDS.ASSET_ORIGINAL_NAME) or "").strip().lower()
    if (base_name and _ICON_BRAND_NAME_RE.search(base_name)) or (orig_name and _ICON_BRAND_NAME_RE.search(orig_name)):
        return True
    return False


from src.domain.dom_security import has_unsafe_url_chars as _has_unsafe_url_chars


def _is_disallowed_host(hostname: str) -> bool:
    """Block localhost, loopback, and private/reserved IP targets."""
    host = (hostname or "").strip().lower().strip("[]")
    if not host or host in _BLOCKED_HOSTS or host.endswith(".local"):
        return True
    try:
        ip_obj = ipaddress.ip_address(host)
        return bool(
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        )
    except ValueError:
        return False


def normalize_gallery_visibility(raw_vis: Any) -> str:
    """Return canonical visibility ('public', 'unlisted', or 'private')."""
    candidate = str(raw_vis or "public").strip().lower()
    return candidate if candidate in GALLERY_VISIBILITIES else "public"


def normalize_gallery_hero_mode(raw_mode: Any) -> str:
    """Return canonical feed hero selection mode ('latest' or 'featured')."""
    candidate = str(raw_mode or "latest").strip().lower()
    return candidate if candidate in GALLERY_HERO_MODES else "latest"


def normalize_gallery_source_mode(raw_mode: Any) -> str:
    """Return canonical source mode ('imgbb', 'external', or 'local')."""
    candidate = str(raw_mode or "local").strip().lower()
    return candidate if candidate in GALLERY_SOURCE_MODES else "local"


def normalize_gallery_tags(raw_tags: Any) -> List[str]:
    """Parse comma-separated or list tags into unique, cleaned lowercase-trimmed labels."""
    if isinstance(raw_tags, list):
        pieces = [str(item).strip() for item in raw_tags]
    else:
        pieces = [seg.strip() for seg in str(raw_tags or "").split(",")]
    seen: Set[str] = set()
    cleaned: List[str] = []
    for piece in pieces:
        token = re.sub(r"\s+", " ", piece).strip()
        low = token.lower()
        if token and low not in seen:
            seen.add(low)
            cleaned.append(token[:40])
    return cleaned[:16]


def validate_external_image_url(raw_url: str) -> str:
    """Validate and return a safe external http(s) image URL, raising ValueError on invalid targets."""
    stripped = str(raw_url or "").strip()
    if not stripped or _has_unsafe_url_chars(stripped):
        raise ValueError("External image URL is empty or contains disallowed characters.")
    cleaned = sanitize_url(stripped, allow_relative=False, default="")
    if not cleaned:
        raise ValueError("External image URL must start with http:// or https://.")
    parsed = urlparse(cleaned)
    if parsed.username or parsed.password:
        raise ValueError("External image URL must not contain embedded credentials.")
    if _is_disallowed_host(parsed.hostname or ""):
        raise ValueError("External image URL cannot target localhost or private network addresses.")
    return cleaned


def parse_bulk_image_urls(raw_text: str) -> List[str]:
    """Parse newline-delimited external image URLs, validating and deduplicating each entry."""
    urls: List[str] = []
    seen: Set[str] = set()
    for line in str(raw_text or "").splitlines():
        candidate = line.strip()
        if not candidate:
            continue
        valid_url = validate_external_image_url(candidate)
        if valid_url not in seen:
            seen.add(valid_url)
            urls.append(valid_url)
    return urls


def default_image_metadata() -> Dict[str, Any]:
    """Return canonical default gallery/ImgBB metadata dictionary for a MediaAsset."""
    return {
        "slug": "",
        "source_mode": "local",
        "visibility": "public",
        "is_featured": False,
        "tags": [],
        "project_uuid": "",
        "imgbb_id": "",
        "imgbb_display_url": "",
        "imgbb_url_viewer": "",
        "imgbb_thumb_url": "",
        "imgbb_delete_url": "",
        "imgbb_expiration": 0,
        "width": 0,
        "height": 0,
        "uploaded_at": "",
    }


def decode_image_metadata(body_dict: Optional[Dict[str, str]]) -> Dict[str, Any]:
    """Decode MediaAsset sidecar body JSON into normalized gallery/ImgBB metadata."""
    meta = default_image_metadata()
    raw_json = str((body_dict or {}).get("body_markdown") or (body_dict or {}).get("markdown") or "").strip()
    if not raw_json:
        return meta
    try:
        parsed = json.loads(raw_json)
    except (ValueError, TypeError) as exc:
        LOGGER.warning("Failed to decode gallery image metadata JSON; using defaults: %s", type(exc).__name__)
        return meta
    if not isinstance(parsed, dict):
        return meta
    meta["slug"] = sanitize_slug(str(parsed.get("slug") or "")) if parsed.get("slug") else ""
    meta["source_mode"] = normalize_gallery_source_mode(parsed.get("source_mode"))
    meta["visibility"] = normalize_gallery_visibility(parsed.get("visibility"))
    meta["is_featured"] = bool(parsed.get("is_featured", False))
    meta["tags"] = normalize_gallery_tags(parsed.get("tags"))
    meta[FIELDS.PROJECT_UUID] = str(parsed.get(FIELDS.PROJECT_UUID) or "").strip()
    meta["imgbb_id"] = str(parsed.get("imgbb_id") or "").strip()
    meta["imgbb_display_url"] = sanitize_url(
        str(parsed.get("imgbb_display_url") or ""),
        allow_relative=False,
        default=""
    )
    meta["imgbb_url_viewer"] = sanitize_url(str(parsed.get("imgbb_url_viewer") or ""), allow_relative=False, default="")
    meta["imgbb_thumb_url"] = sanitize_url(str(parsed.get("imgbb_thumb_url") or ""), allow_relative=False, default="")
    meta["imgbb_delete_url"] = sanitize_url(str(parsed.get("imgbb_delete_url") or ""), allow_relative=False, default="")
    meta["imgbb_expiration"] = max(0, safe_int(parsed.get("imgbb_expiration"), 0))
    meta["width"] = max(0, safe_int(parsed.get("width"), 0))
    meta["height"] = max(0, safe_int(parsed.get("height"), 0))
    meta["uploaded_at"] = str(parsed.get("uploaded_at") or "").strip()
    return meta


def encode_image_metadata(meta: Dict[str, Any]) -> str:
    """Serialize normalized gallery/ImgBB metadata into compact deterministic JSON."""
    merged = default_image_metadata()
    merged.update(meta or {})
    merged["source_mode"] = normalize_gallery_source_mode(merged.get("source_mode"))
    merged["visibility"] = normalize_gallery_visibility(merged.get("visibility"))
    merged["tags"] = normalize_gallery_tags(merged.get("tags"))
    merged["is_featured"] = bool(merged.get("is_featured", False))
    return json.dumps(merged, ensure_ascii=False, sort_keys=True)


def default_album_metadata() -> Dict[str, Any]:
    """Return canonical default metadata for an Image Album stored in MediaPlaylist."""
    return {
        "kind": ALBUM_KIND_MARKER,
        "visibility": "public",
        "is_featured": False,
        "cover_asset_uuid": "",
        "project_uuid": "",
        "project_slug": "",
        "owner_scope": "standard",
        "album_dir": "",
        "is_default_unsorted": False,
        "tags": [],
    }


def is_image_album_body(body_dict: Optional[Dict[str, str]]) -> bool:
    """Return True when a MediaPlaylist sidecar body marks it as an Image Album."""
    raw_json = str((body_dict or {}).get("body_markdown") or (body_dict or {}).get("markdown") or "").strip()
    if not raw_json:
        return False
    try:
        parsed = json.loads(raw_json)
    except (ValueError, TypeError):
        return False
    return isinstance(parsed, dict) and parsed.get("kind") == ALBUM_KIND_MARKER


def decode_album_metadata(body_dict: Optional[Dict[str, str]]) -> Dict[str, Any]:
    """Decode MediaPlaylist sidecar body JSON into normalized Image Album metadata."""
    meta = default_album_metadata()
    raw_json = str((body_dict or {}).get("body_markdown") or (body_dict or {}).get("markdown") or "").strip()
    if not raw_json:
        return meta
    try:
        parsed = json.loads(raw_json)
    except (ValueError, TypeError) as exc:
        LOGGER.warning("Failed to decode image album metadata JSON; using defaults: %s", type(exc).__name__)
        return meta
    if not isinstance(parsed, dict):
        return meta
    meta["kind"] = ALBUM_KIND_MARKER
    meta["visibility"] = normalize_gallery_visibility(parsed.get("visibility"))
    meta["is_featured"] = bool(parsed.get("is_featured", False))
    meta["cover_asset_uuid"] = str(parsed.get("cover_asset_uuid") or "").strip()
    meta[FIELDS.PROJECT_UUID] = str(parsed.get(FIELDS.PROJECT_UUID) or "").strip()
    meta["project_slug"] = str(parsed.get("project_slug") or "").strip()
    raw_scope = str(parsed.get("owner_scope") or "").strip().lower()
    meta["owner_scope"] = "project" if raw_scope == "project" else "standard"
    meta["album_dir"] = str(parsed.get("album_dir") or "").strip()
    meta["is_default_unsorted"] = bool(parsed.get("is_default_unsorted", False))
    meta["tags"] = normalize_gallery_tags(parsed.get("tags"))
    return meta


def encode_album_metadata(meta: Dict[str, Any]) -> str:
    """Serialize normalized Image Album metadata into deterministic JSON."""
    merged = default_album_metadata()
    merged.update(meta or {})
    merged["kind"] = ALBUM_KIND_MARKER
    merged["visibility"] = normalize_gallery_visibility(merged.get("visibility"))
    merged["is_featured"] = bool(merged.get("is_featured", False))
    raw_scope = str(merged.get("owner_scope") or "").strip().lower()
    merged["owner_scope"] = "project" if raw_scope == "project" else "standard"
    merged["project_slug"] = str(merged.get("project_slug") or "").strip()
    merged["album_dir"] = str(merged.get("album_dir") or "").strip()
    merged["is_default_unsorted"] = bool(merged.get("is_default_unsorted", False))
    merged["tags"] = normalize_gallery_tags(merged.get("tags"))
    return json.dumps(merged, ensure_ascii=False, sort_keys=True)


def resolve_asset_public_src(asset_filename: str, rel_prefix: str) -> str:
    """Resolve an external URL, album path (images/...), project path (projects/...), or asset path."""
    raw_val = str(asset_filename or "").strip()
    if not raw_val:
        return ""
    if raw_val.lower().startswith(("https://", "http://")):
        return sanitize_url(raw_val, allow_relative=False, default="")
    clean_rel = raw_val.lstrip("/")
    if clean_rel.startswith((ALBUM_STORAGE_PREFIX, PROJECT_ALBUM_STORAGE_PREFIX)):
        return f"{rel_prefix}{clean_rel}"
    return f"{rel_prefix}assets/{clean_rel}"


def image_slug_for_asset(asset: Dict[str, Any], meta: Optional[Dict[str, Any]] = None) -> str:
    """Return a stable URL slug for a tracked gallery image."""
    meta_slug = str((meta or {}).get("slug") or "").strip()
    if meta_slug:
        return sanitize_slug(meta_slug)
    base_name = (
        str(asset.get(FIELDS.ASSET_CAPTION)
        or asset.get(FIELDS.ASSET_ORIGINAL_NAME) or asset.get(FIELDS.RECORD_UUID) or "image")
    )
    stem = base_name.rsplit(".", 1)[0] if "." in base_name and len(base_name.rsplit(".", 1)[1]) <= 5 else base_name
    suffix = str(asset.get(FIELDS.RECORD_UUID) or "")[:6]
    slug_core = sanitize_slug(stem) or "image"
    return f"{slug_core}-{suffix}" if suffix else slug_core


def render_inline_image_embed(image_item: Dict[str, Any], rel_prefix: str) -> str:
    """Render a compact inline figure embed for [[image:slug]] shortcodes."""
    meta = image_item.get("gallery_meta") or {}
    if normalize_gallery_visibility(meta.get("visibility")) == "private":
        return ""
    src_url = resolve_asset_public_src(str(image_item.get(FIELDS.ASSET_FILENAME) or ""), rel_prefix)
    if not src_url:
        return ""
    caption = (
        escape_user_text(str(image_item.get(FIELDS.ASSET_CAPTION)
        or image_item.get(FIELDS.ASSET_ORIGINAL_NAME) or "Image"))
    )
    source_mode = normalize_gallery_source_mode(meta.get("source_mode"))
    source_badge = escape_user_text(GALLERY_SOURCE_LABELS.get(source_mode, "Image"))
    return (
        '<figure class="becss-gallery-inline-embed">'
        f'<img class="becss-gallery-inline-embed__img" src="{escape_user_text(src_url, quote=True)}" '
        f'alt="{caption}" loading="lazy">'
        f'<figcaption class="becss-gallery-inline-embed__caption">'
        f'<span class="becss-video-source-badge">{source_badge}</span> {caption}</figcaption>'
        "</figure>"
    )


def render_inline_album_embed(album_item: Dict[str, Any], rel_prefix: str) -> str:
    """Render a compact responsive grid embed for [[gallery:album-slug]] shortcodes."""
    meta = album_item.get("album_meta") or {}
    if normalize_gallery_visibility(meta.get("visibility")) == "private":
        return ""
    title = escape_user_text(str(album_item.get(FIELDS.PLAYLIST_TITLE) or "Album"))
    slug = escape_user_text(sanitize_slug(str(album_item.get(FIELDS.PLAYLIST_SLUG) or "")), quote=True)
    items = album_item.get("items") or []
    thumbs: List[str] = []
    for asset in items[:6]:
        src_url = resolve_asset_public_src(str(asset.get(FIELDS.ASSET_FILENAME) or ""), rel_prefix)
        if not src_url:
            continue
        alt_text = (
            escape_user_text(str(asset.get(FIELDS.ASSET_CAPTION)
            or asset.get(FIELDS.ASSET_ORIGINAL_NAME) or title))
        )
        thumbs.append(
            f'<figure class="becss-gallery-embed-tile">'
            f'<img src="{escape_user_text(src_url, quote=True)}" alt="{alt_text}" loading="lazy">'
            f"</figure>"
        )
    if not thumbs:
        return ""
    return (
        '<section class="becss-gallery-album-embed">'
        f'<div class="becss-gallery-album-embed__head"><strong>{title}</strong> '
        f'<a href="{rel_prefix}gallery/albums/{slug}/index.html">View Album ({len(items)})</a></div>'
        f'<div class="becss-gallery-album-embed__grid">{"".join(thumbs)}</div>'
        "</section>"
    )


def expand_gallery_shortcodes(
    html_text: str,
    albums_by_slug: Dict[str, Dict[str, Any]],
    images_by_slug: Dict[str, Dict[str, Any]],
    rel_prefix: str,
    unresolved_sink: Optional[List[str]] = None,
) -> str:
    """Expand [[gallery:slug]] and [[image:slug]] shortcodes into static BECSS embeds."""
    if not html_text or ("[[gallery:" not in html_text and "[[image:" not in html_text):
        return html_text

    def _replace_album(match: re.Match[str]) -> str:
        """Perform replace album."""
        slug_key = sanitize_slug(match.group(1))
        album = albums_by_slug.get(slug_key)
        rendered = render_inline_album_embed(album, rel_prefix) if album else ""
        if not rendered:
            LOGGER.warning("Unresolved or private [[gallery:%s]] shortcode skipped.", slug_key)
            if unresolved_sink is not None:
                unresolved_sink.append(f"gallery:{slug_key}")
            return ""
        return rendered

    def _replace_image(match: re.Match[str]) -> str:
        """Perform replace image."""
        slug_key = sanitize_slug(match.group(1))
        img_item = images_by_slug.get(slug_key)
        rendered = render_inline_image_embed(img_item, rel_prefix) if img_item else ""
        if not rendered:
            LOGGER.warning("Unresolved or private [[image:%s]] shortcode skipped.", slug_key)
            if unresolved_sink is not None:
                unresolved_sink.append(f"image:{slug_key}")
            return ""
        return rendered

    expanded = _GALLERY_SHORTCODE_RE.sub(_replace_album, html_text)
    return _IMAGE_SHORTCODE_RE.sub(_replace_image, expanded)


def render_gallery_hero_html(hero_item: Optional[Dict[str, Any]], rel_prefix: str) -> str:
    """Render the top main hero image card above the 2x2 paginated gallery grid."""
    if not hero_item:
        return ""
    meta = hero_item.get("gallery_meta") or {}
    src_url = resolve_asset_public_src(str(hero_item.get(FIELDS.ASSET_FILENAME) or ""), rel_prefix)
    if not src_url:
        return ""
    title = (
        escape_user_text(str(hero_item.get(FIELDS.ASSET_CAPTION)
        or hero_item.get(FIELDS.ASSET_ORIGINAL_NAME) or "Featured Image"))
    )
    slug = escape_user_text(image_slug_for_asset(hero_item, meta), quote=True)
    source_mode = normalize_gallery_source_mode(meta.get("source_mode"))
    badge = escape_user_text(GALLERY_SOURCE_LABELS.get(source_mode, "Image"))
    tags_html = (
        "".join(f'<span class="becss-tag-pill">{escape_user_text(tag)}</span>' for tag in (meta.get("tags")
        or [])[:6])
    )
    return (
        '<section class="becss-video-hero becss-gallery-hero">'
        f'<div class="becss-gallery-hero__media"><a href="{rel_prefix}gallery/{slug}/index.html">'
        f'<img src="{escape_user_text(src_url, quote=True)}" alt="{title}"></a></div>'
        '<div class="becss-video-hero__body">'
        f'<div class="becss-video-meta-bar"><span class="becss-video-source-badge">{badge}</span>'
        f'<div class="becss-video-tags">{tags_html}</div></div>'
        f'<h2 class="becss-video-hero__title"><a href="{rel_prefix}gallery/{slug}/index.html">{title}</a></h2>'
        f'<div class="becss-video-hero__actions"><a class="becss-btn" href="{rel_prefix}gallery/{slug}/index.html">'
        'Open Image</a></div>'
        "</div></section>"
    )


def render_gallery_pagination_html(page_num: int, total_pages: int) -> str:
    """Render clean static pagination controls for the 2x2 gallery grid."""
    if total_pages <= 1:
        return ""
    links: List[str] = []
    for idx in range(1, total_pages + 1):
        href = "index.html" if idx == 1 else f"page/{idx}/index.html"
        if page_num > 1:
            href = "../../index.html" if idx == 1 else f"../../page/{idx}/index.html"
        active_cls = " is-active" if idx == page_num else ""
        links.append(f'<a class="becss-tab-btn{active_cls}" href="{href}">{idx}</a>')
    return f'<nav class="becss-video-pagination" aria-label="Gallery Pagination">{"".join(links)}</nav>'


def render_project_album_carousel_html(
    images: List[Dict[str, str]],
    heading: str = "Project Album",
) -> str:
    """Render a custom BECSS slideshow carousel with prev/next arrows and clickable thumbnail filmstrip."""
    if not images:
        return ""
    first_item = images[0]
    first_src = escape_user_text(first_item.get("src", ""), quote=True)
    first_alt = escape_user_text(first_item.get("alt", "Project image"), quote=True)
    first_caption = escape_user_text(first_item.get("caption", first_item.get("alt", "Project image")))
    total = len(images)

    thumbs: List[str] = []
    for idx, item in enumerate(images):
        item_src = escape_user_text(item.get("src", ""), quote=True)
        item_alt = escape_user_text(item.get("alt", f"Image {idx + 1}"), quote=True)
        item_caption = escape_user_text(item.get("caption", item.get("alt", f"Image {idx + 1}")), quote=True)
        active_cls = " is-active" if idx == 0 else ""
        aria_sel = "true" if idx == 0 else "false"
        thumbs.append(
            f'<button type="button" class="becss-project-carousel__thumb{active_cls}" '
            f'data-carousel-thumb data-index="{idx}" data-src="{item_src}" '
            f'data-alt="{item_alt}" data-caption="{item_caption}" '
            f'role="tab" aria-selected="{aria_sel}" aria-label="View slide {idx + 1} of {total}">'
            f'<img src="{item_src}" alt="{item_alt}" loading="lazy">'
            "</button>"
        )

    return (
        f'<section class="becss-project-gallery becss-project-carousel" data-becss-carousel '
        f'aria-label="{escape_user_text(heading, quote=True)}">'
        '<div class="becss-project-carousel__header">'
        f'<h3 class="becss-project-carousel__title">{escape_user_text(heading)}</h3>'
        f'<span class="becss-project-carousel__counter" data-carousel-counter>1 / {total}</span>'
        "</div>"
        '<div class="becss-project-carousel__stage">'
        '<button type="button" class="becss-project-carousel__arrow becss-project-carousel__arrow--prev" '
        'data-carousel-prev aria-label="Previous image">&#8249;</button>'
        '<figure class="becss-project-carousel__viewport">'
        f'<img class="becss-project-carousel__main-img" data-carousel-main src="{first_src}" alt="{first_alt}">'
        f'<figcaption class="becss-project-carousel__caption" data-carousel-caption>{first_caption}</figcaption>'
        "</figure>"
        '<button type="button" class="becss-project-carousel__arrow becss-project-carousel__arrow--next" '
        'data-carousel-next aria-label="Next image">&#8250;</button>'
        "</div>"
        '<div class="becss-project-carousel__filmstrip" role="tablist" aria-label="Album thumbnails">'
        + "".join(thumbs)
        + "</div>"
        "</section>"
    )

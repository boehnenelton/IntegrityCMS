# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 3 Domain Engine: Video Hub source normalization, tagging, auto-description,
tabbed metadata encoding, and BECSS player/tab HTML rendering.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations
import logging

import json
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from src.domain.dom_security import (
    escape_user_text,
    sanitize_embed_url,
)
from src.infra.inf_schema_fields import FIELDS

VIDEO_SOURCE_TYPES = ("youtube", "direct", "twitter")

VIDEO_SOURCE_LABELS: Dict[str, str] = {
    "youtube": "YouTube",
    "direct": "Direct Video",
    "twitter": "X / Twitter",
}

VIDEO_VISIBILITIES = ("public", "unlisted", "private")

VIDEO_VISIBILITY_LABELS: Dict[str, str] = {
    "public": "Public (Feed + Page + Embed)",
    "unlisted": "Unlisted (Hidden from Feed; Page & Embed Allowed)",
    "private": "Private (Admin Only - Not Published)",
}

VIDEO_HERO_MODES = ("latest", "featured")

VIDEO_HERO_MODE_LABELS: Dict[str, str] = {
    "latest": "Latest Public Video",
    "featured": "Featured Video",
}

VIDEO_GRID_PAGE_SIZE = 4
_VIDEO_SHORTCODE_RE = re.compile(r"\[\[video:([a-z0-9-]+)\]\]")

_YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_TWITTER_STATUS_RE = re.compile(r"^/([A-Za-z0-9_]{1,32})/status/(\d{5,25})(?:/.*)?$")
_TAG_CLEAN_RE = re.compile(r"[^a-zA-Z0-9 _-]+")


LOGGER = logging.getLogger(__name__)

from src.domain.dom_security import has_unsafe_url_chars as _has_unsafe_url_chars


def _is_safe_https_url(raw_url: str) -> bool:
    """Return True only for credential-free public https:// URLs without unsafe characters."""
    cleaned = str(raw_url or "").strip()
    if not cleaned or _has_unsafe_url_chars(cleaned):
        return False
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not host or parsed.username or parsed.password:
        return False
    if host in ("localhost", "127.0.0.1", "0.0.0.0", "::1") or host.endswith(".local"):
        return False
    return True


def normalize_video_source_type(raw_source: Any) -> str:
    """Return a canonical video source type ('youtube', 'direct', or 'twitter')."""
    candidate = str(raw_source or "youtube").strip().lower()
    if candidate in ("x", "x.com", "twitter.com"):
        return "twitter"
    if candidate in ("local", "file", "mp4", "upload"):
        return "direct"
    if candidate in VIDEO_SOURCE_TYPES:
        return candidate
    return "youtube"


def normalize_video_visibility(raw_visibility: Any) -> str:
    """Return a canonical video visibility ('public', 'unlisted', or 'private')."""
    candidate = str(raw_visibility or "public").strip().lower()
    if candidate in VIDEO_VISIBILITIES:
        return candidate
    return "public"


def normalize_video_hero_mode(raw_mode: Any) -> str:
    """Return a canonical feed hero selection mode ('latest' or 'featured')."""
    candidate = str(raw_mode or "latest").strip().lower()
    if candidate in VIDEO_HERO_MODES:
        return candidate
    return "latest"


def extract_youtube_video_id(raw_url: str) -> Optional[str]:
    """Extract a validated 11-character YouTube video ID from standard YouTube URL formats."""
    cleaned = str(raw_url or "").strip()
    if not cleaned or _has_unsafe_url_chars(cleaned):
        return None
    if _YOUTUBE_ID_RE.match(cleaned):
        return cleaned
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or parsed.username or parsed.password:
        return None
    video_id = ""
    if host in ("youtu.be", "www.youtu.be"):
        video_id = parsed.path.strip("/").split("/")[0]
    elif host in (
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "youtube-nocookie.com",
        "www.youtube-nocookie.com"
    ):
        parts = [seg for seg in parsed.path.split("/") if seg]
        if parsed.path == "/watch":
            video_id = (parse_qs(parsed.query).get("v") or [""])[0]
        elif len(parts) >= 2 and parts[0] in ("embed", "shorts", "live", "v"):
            video_id = parts[1]
    if _YOUTUBE_ID_RE.match(video_id):
        return video_id
    return None


def parse_twitter_video_url(raw_url: str) -> Tuple[str, str, str]:
    """Validate an X/Twitter video status URL and return (canonical_url, author_handle, status_id)."""
    cleaned = str(raw_url or "").strip()
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or parsed.username or parsed.password:
        raise ValueError("X / Twitter video URL must be a credential-free https:// link.")
    if host not in ("x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com", "mobile.x.com"):
        raise ValueError("URL must belong to x.com or twitter.com.")
    match = _TWITTER_STATUS_RE.match(parsed.path or "")
    if not match:
        raise ValueError("X / Twitter URL must match https://x.com/<handle>/status/<id>.")
    handle = match.group(1)
    status_id = match.group(2)
    canonical = f"https://x.com/{handle}/status/{status_id}"
    return canonical, handle, status_id


def resolve_video_source_payload(
    source_type: str,
    raw_url: str,
    local_asset_filename: str = "",
) -> Dict[str, str]:
    """Validate and normalize a video source into canonical URL and parsed metadata."""
    normalized_type = normalize_video_source_type(source_type)
    cleaned_url = str(raw_url or "").strip()
    local_name = str(local_asset_filename or "").strip()

    if normalized_type == "youtube":
        video_id = extract_youtube_video_id(cleaned_url)
        if not video_id:
            raise ValueError("Provide a valid YouTube watch, shorts, youtu.be, or embed URL.")
        return {
            "extmedia_type": "youtube",
            "extmedia_url": f"https://www.youtube-nocookie.com/embed/{video_id}",
            "source_url": f"https://www.youtube.com/watch?v={video_id}",
            "author_handle": "",
            "status_id": video_id,
        }

    if normalized_type == "twitter":
        canonical, handle, status_id = parse_twitter_video_url(cleaned_url)
        return {
            "extmedia_type": "twitter",
            "extmedia_url": canonical,
            "source_url": canonical,
            "author_handle": handle,
            "status_id": status_id,
        }

    if local_name:
        return {
            "extmedia_type": "direct",
            "extmedia_url": f"local:{local_name}",
            "source_url": f"local:{local_name}",
            "author_handle": "",
            "status_id": "",
        }
    if not cleaned_url or not _is_safe_https_url(cleaned_url):
        raise ValueError("Direct video requires either a selected local media asset or a valid https:// video URL.")
    return {
        "extmedia_type": "direct",
        "extmedia_url": cleaned_url,
        "source_url": cleaned_url,
        "author_handle": "",
        "status_id": "",
    }


def normalize_video_tags(raw_tags: Any) -> List[str]:
    """Normalize comma-separated or list video tags into up to 20 deduplicated display tags."""
    if isinstance(raw_tags, list):
        candidates = [str(item) for item in raw_tags]
    else:
        candidates = str(raw_tags or "").split(",")
    tags: List[str] = []
    seen = set()
    for candidate in candidates:
        cleaned = _TAG_CLEAN_RE.sub("", candidate.strip()).strip()
        if not cleaned:
            continue
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            tags.append(cleaned[:40])
        if len(tags) >= 20:
            break
    return tags


def generate_auto_video_description(
    title: str,
    source_type: str,
    tags: List[str],
    duration_formatted: str = "",
    author_handle: str = "",
) -> str:
    """Build a concise, deterministic description when auto-generation is requested."""
    clean_title = str(title or "Untitled Video").strip()
    source_label = VIDEO_SOURCE_LABELS.get(normalize_video_source_type(source_type), "Video")
    parts = [f"{clean_title} ({source_label} video)."]
    if author_handle:
        parts.append(f"Shared from @{author_handle}.")
    if duration_formatted and duration_formatted != "00:00":
        parts.append(f"Duration: {duration_formatted}.")
    if tags:
        parts.append(f"Topics: {', '.join(tags)}.")
    return " ".join(parts)


def encode_video_metadata(meta: Dict[str, Any]) -> str:
    """Serialize structured video description, transcript, tags, and toggle flags to JSON."""
    payload = {
        "description": str(meta.get(FIELDS.DESCRIPTION) or "").strip(),
        "transcript": str(meta.get("transcript") or "").strip(),
        "tags": normalize_video_tags(meta.get("tags")),
        "show_description": bool(meta.get("show_description", True)),
        "auto_generate_description": bool(meta.get("auto_generate_description", False)),
        "show_transcript": bool(meta.get("show_transcript", False)),
        "show_details": bool(meta.get("show_details", True)),
        "source_url": str(meta.get("source_url") or "").strip(),
        "author_handle": str(meta.get("author_handle") or "").strip(),
        "status_id": str(meta.get("status_id") or "").strip(),
        "local_asset_fk": str(meta.get("local_asset_fk") or "").strip(),
        "visibility": normalize_video_visibility(meta.get("visibility")),
        "is_featured": bool(meta.get("is_featured", False)),
        "project_uuid": str(meta.get(FIELDS.PROJECT_UUID) or "").strip(),
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def decode_video_metadata(body_doc: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Decode structured video metadata from a ContentBody record with safe defaults."""
    defaults: Dict[str, Any] = {
        "description": "",
        "transcript": "",
        "tags": [],
        "show_description": True,
        "auto_generate_description": False,
        "show_transcript": False,
        "show_details": True,
        "source_url": "",
        "author_handle": "",
        "status_id": "",
        "local_asset_fk": "",
        "visibility": "public",
        "is_featured": False,
        "project_uuid": "",
    }
    raw_text = str((body_doc or {}).get("body_markdown") or "").strip()
    if not raw_text:
        return defaults
    try:
        parsed = json.loads(raw_text)
        if isinstance(parsed, dict):
            merged = dict(defaults)
            merged.update(parsed)
            merged["tags"] = normalize_video_tags(merged.get("tags"))
            merged["visibility"] = normalize_video_visibility(merged.get("visibility"))
            merged["is_featured"] = bool(merged.get("is_featured", False))
            merged[FIELDS.PROJECT_UUID] = str(merged.get(FIELDS.PROJECT_UUID) or "").strip()
            return merged
    except (ValueError, TypeError) as exc:
        LOGGER.warning("Malformed video metadata JSON (%s); preserving raw text as description.", exc)
        defaults[FIELDS.DESCRIPTION] = raw_text
    return defaults


def render_video_tags_html(tags: List[str]) -> str:
    """Render video tags as flat BECSS pill badges."""
    if not tags:
        return ""
    pills = "".join(
        f'<span class="becss-tag-pill">#{escape_user_text(tag_item)}</span>'
        for tag_item in tags
    )
    return f'<div class="becss-video-tags" aria-label="Video Tags">{pills}</div>'


def render_video_player_html(
    video_record: Dict[str, Any],
    video_meta: Dict[str, Any],
    rel_prefix: str,
    local_media_filename: str = "",
    poster_filename: str = "",
    extra_embed_hosts: str = "",
) -> str:
    """Render the safe BECSS video player markup for YouTube, Direct, or X/Twitter videos."""
    source_type = normalize_video_source_type(video_record.get(FIELDS.EXTMEDIA_TYPE))
    raw_url = str(video_record.get(FIELDS.EXTMEDIA_URL) or "").strip()
    safe_title = escape_user_text(video_record.get(FIELDS.EXTMEDIA_TITLE) or "Video", quote=True)
    poster_attr = (
        f' poster="{escape_user_text(rel_prefix + "media/" + poster_filename, quote=True)}"'
        if poster_filename
        else ""
    )

    if source_type == "direct":
        if local_media_filename:
            src_url = escape_user_text(f"{rel_prefix}media/{local_media_filename}", quote=True)
        elif raw_url.startswith("local:"):
            src_url = escape_user_text(f"{rel_prefix}media/{raw_url[6:]}", quote=True)
        elif _is_safe_https_url(raw_url):
            src_url = escape_user_text(raw_url, quote=True)
        else:
            src_url = ""
        if not src_url:
            return '<div class="becss-video-fallback"><p>Direct video source unavailable.</p></div>'
        return (
            '<div class="becss-video-frame">'
            f'<video class="becss-video-player" controls preload="metadata"{poster_attr}>'
            f'<source src="{src_url}">'
            "Your browser does not support HTML5 video playback."
            "</video></div>"
        )

    if source_type == "twitter":
        safe_link = escape_user_text(raw_url if _is_safe_https_url(raw_url) else "", quote=True)
        handle = escape_user_text(video_meta.get("author_handle") or "X / Twitter")
        poster_html = (
            '<img class="becss-video-poster" '
            f'src="{escape_user_text(rel_prefix + "media/" + poster_filename, quote=True)}" alt="{safe_title}">'
            if poster_filename
            else ""
        )
        link_btn = (
            f'<a class="becss-btn becss-btn--primary" href="{safe_link}" target="_blank" rel="noopener noreferrer">'
            'Watch Video on X / Twitter</a>'
            if safe_link
            else ""
        )
        return (
            '<div class="becss-video-social-card">'
            f"{poster_html}"
            '<div class="becss-video-social-card__body">'
            f'<span class="becss-video-source-badge">X / TWITTER</span>'
            f'<p class="becss-video-social-card__meta">Posted by @{handle}</p>'
            f"{link_btn}"
            "</div></div>"
        )

    safe_embed = escape_user_text(
        sanitize_embed_url(raw_url, extra_hosts=extra_embed_hosts),
        quote=True,
    )
    if not safe_embed:
        return '<div class="becss-video-fallback"><p>Video embed host is not allowlisted.</p></div>'
    return (
        '<div class="becss-video-frame">'
        f'<iframe class="becss-video-embed" src="{safe_embed}" '
        f'title="{safe_title}" loading="lazy" '
        'sandbox="allow-scripts allow-same-origin allow-presentation" allowfullscreen></iframe>'
        "</div>"
    )


def _format_multiline_html(raw_text: str) -> str:
    """Convert plain multiline text into escaped paragraph markup."""
    blocks = [part.strip() for part in str(raw_text or "").split("\n\n") if part.strip()]
    if not blocks:
        return ""
    return "".join(
        "<p>" + escape_user_text(block).replace("\n", "<br>") + "</p>"
        for block in blocks
    )


def _build_description_tab(
    video_record: Dict[str, Any],
    video_meta: Dict[str, Any],
    source_type: str,
) -> Optional[Tuple[str, str, str]]:
    """Build the optional Description tab tuple."""
    if not video_meta.get("show_description", True):
        return None
    desc_text = str(video_meta.get(FIELDS.DESCRIPTION) or "").strip()
    if not desc_text and video_meta.get("auto_generate_description"):
        desc_text = generate_auto_video_description(
            title=str(video_record.get(FIELDS.EXTMEDIA_TITLE) or ""),
            source_type=source_type,
            tags=video_meta.get("tags") or [],
            duration_formatted=str(video_record.get(FIELDS.EXTMEDIA_DURATION_FORMATTED) or ""),
            author_handle=str(video_meta.get("author_handle") or ""),
        )
    desc_body = _format_multiline_html(desc_text) or "<p>No description provided.</p>"
    return ("description", "Description", f'<div class="becss-video-panel-text">{desc_body}</div>')


def _build_transcript_tab(video_meta: Dict[str, Any]) -> Optional[Tuple[str, str, str]]:
    """Build the optional Transcript tab tuple."""
    if not video_meta.get("show_transcript", False):
        return None
    transcript_text = str(video_meta.get("transcript") or "").strip()
    if transcript_text:
        transcript_body = f'<div class="becss-video-transcript">{_format_multiline_html(transcript_text)}</div>'
    else:
        transcript_body = '<p class="becss-muted">No transcript provided yet.</p>'
    return ("transcript", "Transcript", transcript_body)


def _build_details_tab(
    video_record: Dict[str, Any],
    video_meta: Dict[str, Any],
    source_label: str,
    category_name: str,
) -> Optional[Tuple[str, str, str]]:
    """Build the optional Details and Source tab tuple."""
    if not video_meta.get("show_details", True):
        return None
    duration_label = escape_user_text(video_record.get(FIELDS.EXTMEDIA_DURATION_FORMATTED) or "00:00")
    created_label = escape_user_text(str(video_record.get(FIELDS.EXTMEDIA_CREATED_AT) or "")[:10] or "-")
    source_url = str(video_meta.get("source_url") or video_record.get(FIELDS.EXTMEDIA_URL) or "").strip()
    if _is_safe_https_url(source_url):
        source_link_html = (
            f'<a href="{escape_user_text(source_url, quote=True)}" '
            f'target="_blank" rel="noopener noreferrer">{escape_user_text(source_url)}</a>'
        )
    else:
        source_link_html = escape_user_text(source_url or "-")
    details_html = (
        '<dl class="becss-video-details">'
        f"<dt>Source</dt><dd>{escape_user_text(source_label)}</dd>"
        f"<dt>Category</dt><dd>{escape_user_text(category_name or 'Uncategorized')}</dd>"
        f"<dt>Duration</dt><dd>{duration_label}</dd>"
        f"<dt>Published</dt><dd>{created_label}</dd>"
        f"<dt>Origin</dt><dd>{source_link_html}</dd>"
        "</dl>"
    )
    return ("details", "Details", details_html)


def render_video_tabs_html(
    video_record: Dict[str, Any],
    video_meta: Dict[str, Any],
    category_name: str = "",
) -> str:
    """Render optional Description / Transcript / Details tab switcher below the video player."""
    source_type = normalize_video_source_type(video_record.get(FIELDS.EXTMEDIA_TYPE))
    source_label = VIDEO_SOURCE_LABELS.get(source_type, "Video")
    candidates = (
        _build_description_tab(video_record, video_meta, source_type),
        _build_transcript_tab(video_meta),
        _build_details_tab(video_record, video_meta, source_label, category_name),
    )
    tabs = [tab_item for tab_item in candidates if tab_item is not None]
    if not tabs:
        return ""

    tab_buttons = "".join(
        f'<button type="button" class="becss-tab-btn{" is-active" if idx == 0 else ""}" '
        f'role="tab" aria-selected="{"true" if idx == 0 else "false"}" '
        f'data-becss-tab-target="{tab_id}">{escape_user_text(tab_label)}</button>'
        for idx, (tab_id, tab_label, _) in enumerate(tabs)
    )
    tab_panels = "".join(
        f'<div class="becss-video-tab-panel" role="tabpanel" '
        f'data-becss-tab-panel="{tab_id}"{"" if idx == 0 else " hidden"}>{panel_html}</div>'
        for idx, (tab_id, _, panel_html) in enumerate(tabs)
    )
    return (
        '<section class="becss-video-tabs" data-becss-project-hub>'
        f'<div class="becss-tab-bar" role="tablist" data-becss-project-tabs>{tab_buttons}</div>'
        f"{tab_panels}"
        "</section>"
    )


def resolve_main_feed_video(
    entries: List[Dict[str, Any]],
    hero_mode: str = "latest",
    featured_uuid: str = "",
) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """Select the top main hero video (latest or featured) and return (hero_entry, remaining_entries)."""
    if not entries:
        return None, []
    ordered = sorted(
        reversed(entries),
        key=lambda item: str((item.get("record") or {}).get(FIELDS.EXTMEDIA_CREATED_AT) or ""),
        reverse=True,
    )
    mode = normalize_video_hero_mode(hero_mode)
    chosen_idx = 0
    if mode == "featured":
        clean_uuid = str(featured_uuid or "").strip()
        pinned_idx = next(
            (
                idx for idx,
                item in enumerate(ordered)
                if str((item.get("record") or {}).get(FIELDS.RECORD_UUID) or "") == clean_uuid
            ),
            None,
        ) if clean_uuid else None
        if pinned_idx is not None:
            chosen_idx = pinned_idx
        else:
            flagged_idx = next(
                (idx for idx, item in enumerate(ordered) if bool((item.get("meta") or {}).get("is_featured", False))),
                None,
            )
            if flagged_idx is not None:
                chosen_idx = flagged_idx

    hero_entry = ordered[chosen_idx]
    remaining = [item for idx, item in enumerate(ordered) if idx != chosen_idx]
    return hero_entry, remaining


def render_video_hero_html(
    entry: Dict[str, Any],
    rel_prefix: str,
    hero_mode: str = "latest",
    extra_embed_hosts: str = "",
) -> str:
    """Render the top main video hero block for the Video Hub feed."""
    video_record = entry["record"]
    video_meta = entry["meta"]
    video_slug = entry["slug"]
    source_key = normalize_video_source_type(video_record.get(FIELDS.EXTMEDIA_TYPE))
    source_label = VIDEO_SOURCE_LABELS.get(source_key, "Video")
    badge_label = "FEATURED" if normalize_video_hero_mode(hero_mode) == "featured" else "LATEST"
    safe_title = escape_user_text(video_record.get(FIELDS.EXTMEDIA_TITLE) or "Video")
    detail_href = f"{rel_prefix}videos/{video_slug}/index.html"
    player_html = render_video_player_html(
        video_record=video_record,
        video_meta=video_meta,
        rel_prefix=rel_prefix,
        local_media_filename=str(entry.get("local_filename") or ""),
        poster_filename=str(entry.get("poster_filename") or ""),
        extra_embed_hosts=extra_embed_hosts,
    )
    tags_html = render_video_tags_html(video_meta.get("tags") or [])
    excerpt_text = str(video_meta.get(FIELDS.DESCRIPTION) or "").strip()[:240]
    excerpt_html = f'<p class="becss-video-hero__excerpt">{escape_user_text(excerpt_text)}</p>' if excerpt_text else ""
    return (
        '<section class="becss-video-hero" aria-label="Featured Main Video">'
        f'<div class="becss-video-hero__player">{player_html}</div>'
        '<div class="becss-video-hero__body">'
        '<div class="becss-video-meta-bar">'
        f'<span class="becss-video-source-badge">{badge_label}</span>'
        f'<span class="becss-pill">{escape_user_text(source_label)}</span>'
        f"{tags_html}"
        "</div>"
        f'<h2 class="becss-video-hero__title"><a href="{escape_user_text(detail_href, quote=True)}">{safe_title}</a>'
        '</h2>'
        f"{excerpt_html}"
        '<div class="becss-video-hero__actions"><a class="becss-btn becss-btn--primary" '
        f'href="{escape_user_text(detail_href, quote=True)}">Open Video Page</a></div>'
        "</div></section>"
    )


def _video_feed_page_href(target_page: int, current_page: int) -> str:
    """Compute a clean relative href between /videos/index.html and /videos/page/<n>/index.html."""
    if current_page == 1:
        return "index.html" if target_page == 1 else f"page/{target_page}/index.html"
    return "../../index.html" if target_page == 1 else f"../{target_page}/index.html"


def render_video_feed_pagination_html(current_page: int, total_pages: int) -> str:
    """Render static pagination navigation for the 2x2 Video Hub grid."""
    if total_pages <= 1:
        return ""
    links: List[str] = []
    if current_page > 1:
        prev_href = _video_feed_page_href(current_page - 1, current_page)
        links.append(f'<a class="becss-btn" href="{prev_href}">Previous</a>')
    for page_num in range(1, total_pages + 1):
        href = _video_feed_page_href(page_num, current_page)
        active_cls = " becss-btn--primary" if page_num == current_page else ""
        aria_curr = ' aria-current="page"' if page_num == current_page else ""
        links.append(f'<a class="becss-btn{active_cls}" href="{href}"{aria_curr}>{page_num}</a>')
    if current_page < total_pages:
        next_href = _video_feed_page_href(current_page + 1, current_page)
        links.append(f'<a class="becss-btn" href="{next_href}">Next</a>')
    return f'<nav class="becss-video-pagination" aria-label="Video Feed Pagination">{"".join(links)}</nav>'


def expand_video_shortcodes(
    html_content: str,
    videos_by_slug: Dict[str, Dict[str, Any]],
    rel_prefix: str = "",
    extra_embed_hosts: str = "",
    unresolved_sink: Optional[List[str]] = None,
) -> str:
    """Replace [[video:<slug>]] shortcodes with safe BECSS video players for non-private videos."""
    if "[[video:" not in html_content or (not videos_by_slug and unresolved_sink is None):
        return html_content

    def _replace_match(match: re.Match[str]) -> str:
        """Perform replace match."""
        slug_key = match.group(1)
        entry = videos_by_slug.get(slug_key)
        if not entry:
            if unresolved_sink is not None and slug_key not in unresolved_sink:
                unresolved_sink.append(slug_key)
            LOGGER.warning("Unresolved or private [[video:%s]] shortcode skipped during render.", slug_key)
            return ""
        video_meta = entry.get("meta") or {}
        if normalize_video_visibility(video_meta.get("visibility")) == "private":
            return ""
        video_record = entry["record"]
        player_html = render_video_player_html(
            video_record=video_record,
            video_meta=video_meta,
            rel_prefix=rel_prefix,
            local_media_filename=str(entry.get("local_filename") or ""),
            poster_filename=str(entry.get("poster_filename") or ""),
            extra_embed_hosts=extra_embed_hosts,
        )
        safe_title = escape_user_text(video_record.get(FIELDS.EXTMEDIA_TITLE) or slug_key)
        return (
            '<figure class="becss-video-inline-embed">'
            f"{player_html}"
            f'<figcaption class="becss-video-inline-embed__caption">{safe_title}</figcaption>'
            "</figure>"
        )

    return _VIDEO_SHORTCODE_RE.sub(_replace_match, html_content)


def parse_editorial_featured_videos(raw_json: Any) -> Dict[str, str]:
    """Decode SiteConfig editorial_featured_videos_json into a {page_uuid: video_uuid} mapping."""
    cleaned = str(raw_json or "").strip()
    if not cleaned:
        return {}
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return {
                str(page_key).strip(): str(vid_val).strip()
                for page_key, vid_val in parsed.items()
                if str(page_key).strip() and str(vid_val).strip()
            }
    except (ValueError, TypeError) as exc:
        LOGGER.warning("Malformed editorial_featured_videos_json (%s); returning empty map.", exc)
        return {}
    return {}


def render_editorial_featured_video_html(
    entry: Dict[str, Any],
    rel_prefix: str,
    extra_embed_hosts: str = "",
) -> str:
    """Render a compact featured video player block for an editorial post or page."""
    video_record = entry["record"]
    video_meta = entry["meta"]
    if normalize_video_visibility(video_meta.get("visibility")) == "private":
        return ""
    player_html = render_video_player_html(
        video_record=video_record,
        video_meta=video_meta,
        rel_prefix=rel_prefix,
        local_media_filename=str(entry.get("local_filename") or ""),
        poster_filename=str(entry.get("poster_filename") or ""),
        extra_embed_hosts=extra_embed_hosts,
    )
    safe_title = escape_user_text(video_record.get(FIELDS.EXTMEDIA_TITLE) or "Featured Video")
    detail_href = escape_user_text(f"{rel_prefix}videos/{entry['slug']}/index.html", quote=True)
    return (
        '<figure class="becss-editorial-featured-video">'
        f"{player_html}"
        f'<figcaption class="becss-editorial-featured-video__caption">'
        f'<a href="{detail_href}">{safe_title}</a>'
        "</figcaption></figure>"
    )


def render_media_asset_featured_video_html(
    asset_record: Dict[str, Any],
    rel_prefix: str,
    extra_embed_hosts: str = "",
) -> str:
    """Render a compact featured video player from a MediaAsset (YouTube link or video file)."""
    raw_fname = str(asset_record.get(FIELDS.ASSET_FILENAME) or "").strip()
    media_type = str(asset_record.get(FIELDS.ASSET_MEDIA_TYPE) or "").strip().lower()
    title = (
        str(asset_record.get(FIELDS.ASSET_CAPTION)
        or asset_record.get(FIELDS.ASSET_ORIGINAL_NAME) or "Featured Video").strip()
    )
    if not raw_fname:
        return ""
    if media_type in ("youtube", "embed") or "youtube" in raw_fname.lower() or "youtu.be" in raw_fname.lower():
        vid_id = extract_youtube_video_id(raw_fname)
        embed_url = f"https://www.youtube-nocookie.com/embed/{vid_id}" if vid_id else raw_fname
        synthetic_record = {"extmedia_type": "youtube", "extmedia_url": embed_url, "extmedia_title": title}
        local_name = ""
    else:
        is_http = raw_fname.lower().startswith(("https://", "http://"))
        synthetic_record = {
            "extmedia_type": "direct",
            "extmedia_url": raw_fname if is_http else f"local:{raw_fname}",
            "extmedia_title": title,
        }
        local_name = "" if is_http else raw_fname

    player_html = render_video_player_html(
        video_record=synthetic_record,
        video_meta={},
        rel_prefix=rel_prefix,
        local_media_filename=local_name,
        poster_filename="",
        extra_embed_hosts=extra_embed_hosts,
    )
    return (
        '<figure class="becss-editorial-featured-video">'
        f"{player_html}"
        f'<figcaption class="becss-editorial-featured-video__caption">{escape_user_text(title)}</figcaption>'
        "</figure>"
    )

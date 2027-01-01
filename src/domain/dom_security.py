# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 3 Domain: Security Validation, Sanitization & Allowlists.
Centralizes template allowlisting, strict slug sanitization, URL scheme validation,
parser-based HTML sanitization (XSS defense), safe integer parsing, and external build root validation.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import html
import os
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, List, Optional, Set, Tuple
from urllib.parse import urlparse

ALLOWED_TEMPLATES = frozenset(
    {
        "scaffold_master_index.html",
        "scaffold_feed.html",
        "scaffold_category_feed.html",
        "scaffold_blog_post.html",
        "scaffold_content_page.html",
        "scaffold_document.html",
        "scaffold_consolidated_ebook.html",
        "scaffold_project_showcase.html",
        "scaffold_image_feed.html",
        "scaffold_image_lightbox.html",
        "scaffold_media_grid.html",
        "scaffold_author_profile.html",
        "scaffold_home_bulletin.html",
        "scaffold_404.html",
        "skeletons/editorial/feed.html",
        "skeletons/editorial/page.html",
        "skeletons/documentation/feed.html",
        "skeletons/documentation/page.html",
        "skeletons/portfolio/feed.html",
        "skeletons/portfolio/page.html",
        "skeletons/video_hub/feed.html",
        "skeletons/video_hub/page.html",
        "skeletons/image_gallery/feed.html",
        "skeletons/image_gallery/page.html",
        "skeletons/apps/feed.html",
        "skeletons/apps/page.html",
    }
)

ALLOWED_SITE_CONFIG_KEYS = frozenset(
    {
        "site_title",
        "site_description",
        "site_creator",
        "default_author_uuid",
        "active_project_uuid",
        "base_url",
        "robots_policy",
        "theme_pack",
        "typography_preset",
        "font_heading",
        "font_body",
        "font_mono",
        "strip_exif_on_upload",
        "video_embed_hosts",
        "cloudflare_project",
    }
)

ALLOWED_SKELETON_SLOT_KEYS = frozenset(
    {
        "home_slot",
        "article_slot",
        "category_slot",
        "projects_slot",
    }
)


ALLOWED_SERVICE_SITE_CONFIG_KEYS = (
    ALLOWED_SITE_CONFIG_KEYS
    | ALLOWED_SKELETON_SLOT_KEYS
    | frozenset(
        {
            "active_theme",
            "bulletin_banner",
            "bulletin_body",
            "bulletin_enabled",
            "bulletin_mode",
            "bulletin_title",
            "bulletin_url",
            "home_article_page_uuid",
            "home_custom_html",
            "home_custom_section_heading",
            "home_custom_section_mode",
            "home_exclude_top_ids",
            "home_featured_category_uuid",
            "home_featured_heading",
            "home_featured_limit",
            "home_featured_mode",
            "home_mid_left_widget_config",
            "home_mid_left_widget_type",
            "home_mid_right_widget_config",
            "home_mid_right_widget_type",
            "home_top_enabled",
            "home_top_widget_config",
            "home_top_widget_type",
            "taxonomy_apps_enabled",
            "taxonomy_documentation_enabled",
            "taxonomy_editorial_enabled",
            "taxonomy_portfolio_enabled",
            "taxonomy_video_hub_enabled",
            "taxonomy_image_gallery_enabled",
            "gallery_feed_public",
            "gallery_feed_hero_mode",
            "gallery_feed_featured_uuid",
            "imgbb_api_key_ref",
            "imgbb_default_expiration",
            "video_feed_public",
            "video_feed_hero_mode",
            "video_feed_featured_uuid",
            "editorial_featured_videos_json",
            "widget_cfg_slim_cta_bar",
            "widget_cfg_slim_custom_html",
            "widget_cfg_slim_links_bar",
            "widget_cfg_social_strip",
            "widget_slot_page_below_enabled",
            "widget_slot_page_below_widget",
            "widget_slot_post_below_enabled",
            "widget_slot_post_below_widget",
        }
    )
)


def is_allowed_site_config_key(config_key: str) -> bool:
    """Return True only when a SiteConfig key belongs to the exact closed service-level allowlist."""
    clean_key = str(config_key or "").strip()
    return clean_key in ALLOWED_SERVICE_SITE_CONFIG_KEYS

_FORBIDDEN_EXTERNAL_SUBTREES = tuple(
    Path(forbidden_path)
    for forbidden_path in (
        "/apex",
        "/bin",
        "/boot",
        "/dev",
        "/etc",
        "/lib",
        "/lib64",
        "/odm",
        "/proc",
        "/root",
        "/run",
        "/sbin",
        "/sys",
        "/system",
        "/usr",
        "/var",
        "/vendor",
    )
)

_SENSITIVE_DIR_NAMES = frozenset({".ssh", ".gnupg", ".aws", ".kube", ".docker", ".config"})

_ALLOWED_HTML_TAGS = frozenset(
    {
        "p",
        "br",
        "hr",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "ul",
        "ol",
        "li",
        "blockquote",
        "pre",
        "code",
        "em",
        "strong",
        "b",
        "i",
        "u",
        "s",
        "sub",
        "sup",
        "a",
        "img",
        "table",
        "thead",
        "tbody",
        "tr",
        "th",
        "td",
        "div",
        "span",
        "figure",
        "figcaption",
        "dl",
        "dt",
        "dd",
    }
)

_VOID_HTML_TAGS = frozenset({"br", "hr", "img"})
_DROP_CONTENT_TAGS = frozenset({"script", "style", "iframe", "object", "svg", "math"})
_ALLOWED_HTML_ATTRS = frozenset({"href", "src", "alt", "title", "class", "id", "colspan", "rowspan"})

_SLUG_CLEAN_RE = re.compile(r"[^a-z0-9]+")


_RESERVED_ID_PREFIXES = ("becss-", "icms-")


class _AllowlistHTMLSanitizer(HTMLParser):
    """Stdlib HTMLParser allowlist sanitizer with tag balancing, attribute deduplication, and DOM-clobbering guard."""

    def __init__(self) -> None:
        """Initialize _AllowlistHTMLSanitizer."""
        super().__init__(convert_charrefs=False)
        self._chunks: List[str] = []
        self._open_tags: List[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Any]]) -> None:
        """Handle starttag."""
        tag_l = tag.lower()
        if tag_l in _DROP_CONTENT_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0 or tag_l not in _ALLOWED_HTML_TAGS:
            return
        attr_str = self._format_attrs(attrs)
        self._chunks.append(f"<{tag_l}{attr_str}>")
        if tag_l not in _VOID_HTML_TAGS:
            self._open_tags.append(tag_l)

    def handle_startendtag(self, tag: str, attrs: List[Tuple[str, Any]]) -> None:
        """Handle startendtag."""
        tag_l = tag.lower()
        if self._skip_depth > 0 or tag_l not in _ALLOWED_HTML_TAGS:
            return
        attr_str = self._format_attrs(attrs)
        self._chunks.append(f"<{tag_l}{attr_str}>")
        if tag_l not in _VOID_HTML_TAGS:
            self._chunks.append(f"</{tag_l}>")

    def handle_endtag(self, tag: str) -> None:
        """Handle endtag."""
        tag_l = tag.lower()
        if tag_l in _DROP_CONTENT_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth > 0 or tag_l not in _ALLOWED_HTML_TAGS or tag_l in _VOID_HTML_TAGS:
            return
        if tag_l not in self._open_tags:
            return
        while self._open_tags:
            popped = self._open_tags.pop()
            self._chunks.append(f"</{popped}>")
            if popped == tag_l:
                break

    def handle_data(self, data: str) -> None:
        """Handle data."""
        if self._skip_depth == 0:
            self._chunks.append(html.escape(data, quote=False))

    def handle_entityref(self, name: str) -> None:
        """Handle entityref."""
        if self._skip_depth == 0:
            self._chunks.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        """Handle charref."""
        if self._skip_depth == 0:
            self._chunks.append(f"&#{name};")

    def _format_attrs(self, attrs: List[Tuple[str, Any]]) -> str:
        """Format attrs."""
        parts: List[str] = []
        seen_keys: Set[str] = set()
        for raw_key, raw_val in attrs:
            key = (raw_key or "").lower()
            if key not in _ALLOWED_HTML_ATTRS or key in seen_keys:
                continue
            val = "" if raw_val is None else str(raw_val)
            if key == "id" and val.strip().lower().startswith(_RESERVED_ID_PREFIXES):
                continue
            if key in ("href", "src"):
                val = sanitize_url(val, allow_relative=True, default="#")
            seen_keys.add(key)
            parts.append(f' {key}="{html.escape(val, quote=True)}"')
        return "".join(parts)

    def get_html(self) -> str:
        """Return html."""
        while self._open_tags:
            self._chunks.append(f"</{self._open_tags.pop()}>")
        return "".join(self._chunks)


def sanitize_slug(raw: Any, fallback: str = "item") -> str:
    """Strictly normalize any identifier into a path-safe ASCII slug [a-z0-9-]+."""
    cleaned = _SLUG_CLEAN_RE.sub("-", str(raw or "").strip().lower()).strip("-")
    return cleaned or fallback


def validate_template_name(template_name: str) -> str:
    """Ensure template_name is in the canonical 19-template allowlist."""
    cleaned = (template_name or "").strip()
    if cleaned not in ALLOWED_TEMPLATES:
        raise ValueError(f"Disallowed or unknown template: {template_name!r}")
    return cleaned


def _is_within(candidate: Path, ancestor: Path) -> bool:
    """Return whether within."""
    return candidate == ancestor or ancestor in candidate.parents


def validate_external_build_root(raw_path: str, cms_root: Path) -> Path:
    """Validate and resolve a user-supplied EXTERNAL_BUILD_ROOT path safely."""
    cleaned = str(raw_path or "").strip()
    if not cleaned or "\x00" in cleaned:
        raise ValueError("External build root path is required.")

    candidate = Path(cleaned).expanduser()
    if not candidate.is_absolute():
        raise ValueError("External build root must be an absolute path.")

    resolved = candidate.resolve()
    forbidden_roots = {sys_dir for sys_dir in _FORBIDDEN_EXTERNAL_SUBTREES} | {
        sys_dir.resolve() for sys_dir in _FORBIDDEN_EXTERNAL_SUBTREES
    }
    if (
        candidate == Path("/")
        or resolved == Path("/")
        or any(_is_within(candidate, sys_dir) or _is_within(resolved, sys_dir) for sys_dir in forbidden_roots)
    ):
        raise ValueError(f"Refusing system directory as external build root: {resolved}")

    if any(part in _SENSITIVE_DIR_NAMES for part in resolved.parts):
        raise ValueError(f"Refusing sensitive user directory as external build root: {resolved}")

    cms_resolved = cms_root.resolve()
    if _is_within(resolved, cms_resolved):
        raise ValueError(f"External build root cannot point inside CMS application directory: {cms_resolved}")

    return resolved


_URL_ATTR_FORBIDDEN_RE = re.compile(r"[\s\"'<>`\\]")


def sanitize_url(url: Any, allow_relative: bool = True, default: str = "#") -> str:
    """Allow only http://, https://, or safe relative URLs. Blocks javascript:/data:/vbscript:/credentials/quotes."""
    raw = str(url or "").strip()
    if not raw or any(ord(char) < 32 or ord(char) == 127 for char in raw) or _URL_ATTR_FORBIDDEN_RE.search(raw):
        return default
    parsed = urlparse(raw)
    scheme = parsed.scheme.lower()
    if scheme in ("http", "https") and parsed.hostname and "@" not in parsed.netloc and "\\" not in parsed.netloc:
        return raw
    if (
        scheme == ""
        and allow_relative
        and not raw.startswith(("//", "\\", "/\\"))
        and "\\" not in raw
    ):
        return raw
    return default


_BASE_URL_FORBIDDEN_RE = re.compile(r"[\s\"'<>`\\^{}|]")


def normalize_base_url(raw_url: Any) -> str:
    """Return a canonical public site origin (+ optional path) or '' for empty input.

    Fail-closed validator for the SiteConfig ``base_url`` value: strict http(s) scheme, a real
    hostname, an optional numeric port, no userinfo, no query/fragment, and none of the
    whitespace / quote / angle-bracket / backslash characters that could break out of the
    attribute, XML, JSON or robots.txt contexts it is later interpolated into.
    Raises ValueError for any rejected value.
    """
    cleaned = str(raw_url or "").strip()
    if not cleaned:
        return ""
    if any(ord(char) < 32 or ord(char) == 127 for char in cleaned) or _BASE_URL_FORBIDDEN_RE.search(cleaned):
        raise ValueError("Base URL contains forbidden characters.")
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise ValueError("Base URL must be a valid http:// or https:// URL.")
    if "@" in parsed.netloc or parsed.query or parsed.fragment or parsed.params:
        raise ValueError("Base URL must not contain credentials, query strings, or fragments.")
    try:
        _ = parsed.port
    except ValueError as exc:
        raise ValueError("Base URL has an invalid port.") from exc
    return cleaned.rstrip("/")


ALLOWED_VIDEO_EMBED_HOSTS = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "youtube-nocookie.com",
        "www.youtube-nocookie.com",
        "player.vimeo.com",
        "vimeo.com",
        "www.vimeo.com",
        "rumble.com",
        "www.rumble.com",
        "odysee.com",
        "www.odysee.com",
        "player.twitch.tv",
        "dailymotion.com",
        "www.dailymotion.com",
        "geo.dailymotion.com",
    }
)
_EMBED_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")


def normalize_video_embed_hosts(raw_hosts: Any) -> str:
    """Normalize a comma-separated list of extra video embed hostnames into clean lowercase hostnames."""
    cleaned: List[str] = []
    seen: Set[str] = set()
    for part in str(raw_hosts or "").replace("\n", ",").split(","):
        candidate = (
            part.strip().lower().removeprefix("https://").removeprefix("http://")
            .split("/", 1)[0].split(":", 1)[0]
        )
        if candidate and candidate not in seen and _EMBED_HOST_RE.match(candidate):
            seen.add(candidate)
            cleaned.append(candidate)
    return ", ".join(cleaned)


def get_allowed_video_embed_hosts(extra_hosts: Optional[str] = None) -> frozenset[str]:
    """Return built-in video iframe hosts plus INTEGRITY_CMS_EMBED_HOSTS and optional SiteConfig hosts."""
    combined_raw = ",".join(
        item for item in (os.environ.get("INTEGRITY_CMS_EMBED_HOSTS", ""), str(extra_hosts or "")) if item.strip()
    )
    extra = {part.strip() for part in normalize_video_embed_hosts(combined_raw).split(",") if part.strip()}
    return ALLOWED_VIDEO_EMBED_HOSTS | extra


def sanitize_embed_url(url: Any, default: str = "about:blank", extra_hosts: Optional[str] = None) -> str:
    """Allow only credential-free https:// URLs on allowlisted video embed hosts."""
    raw = str(url or "").strip()
    if not raw or any(ord(char) < 32 or ord(char) == 127 for char in raw) or _URL_ATTR_FORBIDDEN_RE.search(raw):
        return default
    parsed = urlparse(raw)
    hostname = (parsed.hostname or "").strip().lower()
    if (
        parsed.scheme.lower() == "https"
        and hostname in get_allowed_video_embed_hosts(extra_hosts=extra_hosts)
        and "@" not in parsed.netloc
        and "\\" not in parsed.netloc
    ):
        return raw
    return default


_TABLE_BLOCK_RE = re.compile(r"(<table\b[^>]*>.*?</table>)", re.IGNORECASE | re.DOTALL)
_TABLE_WRAP_OPEN_RE = re.compile(
    r"""<div\b[^>]*\bclass=["'][^"']*\b(?:becss-table-wrap|table-scroll|table-container)\b[^"']*["'][^>]*>\s*$""",
    re.IGNORECASE,
)


def wrap_html_tables_for_scroll(html_text: str) -> str:
    """Wrap any unwrapped <table> block in <div class="becss-table-wrap"> for horizontal containment."""
    if not html_text or "<table" not in html_text.lower():
        return html_text

    def _wrap_match(match: re.Match[str]) -> str:
        """Wrap a single table match unless immediately preceded by an open scroll-wrapper div."""
        start_idx = match.start()
        preceding = html_text[max(0, start_idx - 180) : start_idx]
        if _TABLE_WRAP_OPEN_RE.search(preceding):
            return match.group(1)
        return f'<div class="becss-table-wrap">{match.group(1)}</div>'

    return _TABLE_BLOCK_RE.sub(_wrap_match, html_text)


def sanitize_html(raw_html: str) -> str:
    """Sanitize HTML using an allowlist HTMLParser that strips executable tags and unsafe URIs."""
    if not raw_html:
        return ""
    parser = _AllowlistHTMLSanitizer()
    parser.feed(raw_html)
    parser.close()
    safe_html = parser.get_html().replace("{{", "&#123;&#123;").replace("}}", "&#125;&#125;")
    return wrap_html_tables_for_scroll(safe_html)


def safe_int(val: Any, default: int = 0) -> int:
    """Parse integer form inputs safely without raising ValueError."""
    try:
        if val is None or str(val).strip() == "":
            return default
        return int(str(val).strip())
    except (ValueError, TypeError):
        return default

_THEME_PACK_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")


def sanitize_theme_pack(theme_pack: Optional[str]) -> str:
    """Validate a theme bundle directory name under resources/themes/<name>."""
    cleaned = (theme_pack or "default").strip().lower()
    return cleaned if _THEME_PACK_RE.match(cleaned) else "default"


_VALID_TYPOGRAPHY_PRESETS = frozenset({"default", "modern_blog"})


def sanitize_typography_preset(typography_preset: Optional[str]) -> str:
    """Validate a per-site typography preset selection."""
    cleaned = (typography_preset or "default").strip().lower()
    return cleaned if cleaned in _VALID_TYPOGRAPHY_PRESETS else "default"


def escape_user_text(raw: Any, quote: bool = True) -> str:
    """HTML-escape user-origin text and neutralize template double-brace delimiters."""
    return html.escape(
        "" if raw is None else str(raw),
        quote=quote
    ).replace("{{", "&#123;&#123;").replace("}}", "&#125;&#125;")


def sanitize_filename_stem(raw: Any, fallback: str = "asset", max_len: int = 80) -> str:
    """Sanitize a filename stem to portable ASCII [A-Za-z0-9._-] without leading/trailing dots."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", str(raw or "").strip()).strip("._-")
    if not cleaned:
        return fallback
    return cleaned[:max_len]


VALID_PAGE_STATUSES = frozenset({"published", "draft", "review", "archived"})
VALID_DOC_STATUSES = frozenset({"published", "draft", "review", "archived"})
VALID_BULLETIN_STATUSES = frozenset({"published", "draft"})


def is_published_status(value: Any, default: str = "draft") -> bool:
    """Return True only when a record status resolves to 'published' (defaults unset values to 'draft')."""
    normalized = str(value or "").strip().lower() or default
    return normalized == "published"


def format_byte_size(size_bytes: int) -> str:
    """Format a non-negative byte count into human-readable B / KB / MB text."""
    size = max(0, safe_int(size_bytes, 0))
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def is_form_checked(form_data: Dict[str, Any], key: str, default: bool = False) -> bool:
    """Interpret HTML checkbox form values cleanly."""
    if key not in form_data:
        return default
    raw_val = form_data.get(key)
    if isinstance(raw_val, bool):
        return raw_val
    return str(raw_val or "").strip().lower() in ("1", "true", "yes", "on")


def has_unsafe_url_chars(raw_url: str) -> bool:
    """Return True when a URL contains whitespace, quotes, angle brackets, backticks, backslashes, or control chars."""
    return any(char.isspace() or char in "\"'<>`\\" or ord(char) < 32 for char in raw_url)

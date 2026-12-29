# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 3 Domain: ProjectShowcase Structured Metadata, Optional Bindings, Sub-Pages & External Links.
Pure domain normalization and sanitized Markdown rendering (zero Flask, zero filesystem I/O).
"""

from __future__ import annotations
import logging

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
from urllib.parse import urlparse

import markdown

from src.domain.dom_routes import editorial_page_route
from src.domain.dom_security import escape_user_text, safe_int, sanitize_html, sanitize_slug, sanitize_url
from src.infra.inf_time import (
    effective_page_timestamp,
    format_pacific_date,
    format_pacific_display_date,
    pacific_sort_key,
)
from src.infra.inf_schema_fields import FIELDS

MAX_EXTERNAL_LINKS = 40
MAX_SUB_PAGES = 30
VALID_PROJECT_STATUSES = ("published", "draft", "archived")


LOGGER = logging.getLogger(__name__)

def normalize_project_status(raw_status: Any, default: str = "published") -> str:
    """Normalize project lifecycle status to published, draft, or archived."""
    cleaned = str(raw_status or "").strip().lower()
    return cleaned if cleaned in VALID_PROJECT_STATUSES else default


def is_project_published(project_record: Optional[Dict[str, Any]]) -> bool:
    """Return True when a ProjectShowcase record should be publicly emitted (legacy blank = published)."""
    if not isinstance(project_record, dict):
        return False
    raw = str(project_record.get(FIELDS.PROJECT_STATUS) or "").strip().lower()
    return raw in ("", "published")


_SAFE_REPO_HOST_RE = re.compile(
    r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$"
)
_SAFE_REPO_PATH_RE = re.compile(r"^/[A-Za-z0-9._/~-]+$")


def build_git_clone_command(repo_url: str) -> str:
    """Build a shell-safe `git clone <url>` command for an http(s) repository link, or empty string."""
    safe_url = sanitize_url(str(repo_url or "").strip(), allow_relative=False, default="")
    if not safe_url:
        return ""
    owner_repo = parse_github_owner_repo(safe_url)
    if owner_repo:
        return f"git clone https://github.com/{owner_repo}.git"
    parsed = urlparse(safe_url)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if scheme not in ("http", "https") or not host or "@" in parsed.netloc:
        return ""
    if parsed.query or parsed.fragment or parsed.params or not _SAFE_REPO_HOST_RE.match(host):
        return ""
    try:
        port_num = parsed.port
    except ValueError:
        return ""
    clean_path = parsed.path.rstrip("/")
    if not _SAFE_REPO_PATH_RE.match(clean_path) or ".." in clean_path.split("/"):
        return ""
    port_suffix = f":{port_num}" if port_num else ""
    canonical = f"{scheme}://{host}{port_suffix}{clean_path}"
    if not canonical.endswith(".git"):
        canonical = f"{canonical}.git"
    return f"git clone {canonical}"


def render_clone_repo_bar(repo_url: str) -> str:
    """Render a CSP-safe clone command bar with a Copy button when a repo link is configured."""
    clone_cmd = build_git_clone_command(repo_url)
    if not clone_cmd:
        return ""
    esc_cmd = escape_user_text(clone_cmd)
    esc_attr = escape_user_text(clone_cmd, quote=True)
    return (
        '<div class="becss-clone-bar" role="group" aria-label="Clone repository">'
        f'<code class="becss-clone-bar__cmd">{esc_cmd}</code>'
        f'<button type="button" class="becss-copy-clone-btn" data-copy-text="{esc_attr}" '
        'aria-label="Copy git clone command">Copy Clone</button>'
        "</div>"
    )
MAX_LABEL_LEN = 120
MAX_TITLE_LEN = 160
MAX_PATH_LEN = 300
MAX_VERSION_LEN = 64
MAX_BODY_CHARS = 524_288  # 512 KB text ceiling per overview / sub-page / README
RESERVED_PROJECT_SLUGS = frozenset({"index", "media", "new", "edit", "delete", "github"})
RESERVED_SUB_SLUGS = frozenset({"index", "overview", "posts", "resources", "readme", "media"})
RESERVED_META_KEYS = frozenset({"overview_md", "external_links", "sub_pages", "bindings"})

PROJECT_IMAGE_MEDIA_SLOTS = (
    ("project_banner", "Project Banner"),
    ("project_icon", "Project Icon"),
    ("project_logo", "Project Logo"),
    ("project_page_header", "Project Page Header"),
    ("project_sep_image", "Project Separator Image"),
)
PROJECT_TEXT_MEDIA_SLOTS = (
    ("project_readme_file", "Project README File (.md / .txt)"),
)
PROJECT_MEDIA_SLOTS = PROJECT_IMAGE_MEDIA_SLOTS + PROJECT_TEXT_MEDIA_SLOTS
PROJECT_MEDIA_SLOT_KEYS = frozenset(slot_key for slot_key, _ in PROJECT_MEDIA_SLOTS)
PROJECT_IMAGE_SLOT_KEYS = frozenset(slot_key for slot_key, _ in PROJECT_IMAGE_MEDIA_SLOTS)

PROJECT_URL_BINDING_KEYS = frozenset(
    {
        "project_link",
        "project_page_link",
        "project_repo",
        "project_video_url",
        "project_documentation_url",
    }
)
PROJECT_TEXT_BINDING_KEYS = frozenset(
    {
        "project_path",
        "project_version",
        "project_doc_uuid_fk",
        "project_readme_md",
    }
)
ALL_PROJECT_BINDING_KEYS = PROJECT_MEDIA_SLOT_KEYS | PROJECT_URL_BINDING_KEYS | PROJECT_TEXT_BINDING_KEYS

_SAFE_MEDIA_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def _github_heading_slugify(value: str, separator: str = "-") -> str:
    """Emit GitHub-compatible heading anchor IDs so Markdown TOC #anchor links resolve cleanly."""
    cleaned = re.sub(r"[^a-z0-9 _-]", "", str(value or "").lower()).strip()
    return re.sub(r"\s", separator, cleaned)


def render_project_markdown(md_text: str) -> str:
    """Convert bounded Markdown to strictly sanitized HTML with GitHub-compatible heading IDs."""
    clipped = str(md_text or "")[:MAX_BODY_CHARS]
    if not clipped.strip():
        return ""
    raw_html = markdown.markdown(
        clipped,
        extensions=["fenced_code", "tables", "toc"],
        extension_configs={"toc": {"slugify": _github_heading_slugify}},
    )
    return sanitize_html(raw_html)


def _sanitize_project_media_filename(raw_name: Any) -> str:
    """Sanitize project media filename."""
    candidate = Path(str(raw_name or "").strip()).name
    if not candidate or "/" in candidate or "\\" in candidate or ".." in candidate:
        return ""
    return candidate if _SAFE_MEDIA_NAME_RE.match(candidate) else ""


def normalize_project_bindings(raw_bindings: Any) -> Dict[str, str]:
    """Normalize all optional per-project media, link, version, path, video, README, and doc bindings."""
    if not isinstance(raw_bindings, dict):
        return {}
    cleaned: Dict[str, str] = {}
    for slot_key in PROJECT_MEDIA_SLOT_KEYS:
        val = _sanitize_project_media_filename(raw_bindings.get(slot_key))
        if val:
            cleaned[slot_key] = val

    for url_key in PROJECT_URL_BINDING_KEYS:
        raw_val = str(raw_bindings.get(url_key) or "").strip()
        if not raw_val:
            continue
        allow_rel = url_key == "project_page_link"
        safe_val = sanitize_url(raw_val, allow_relative=allow_rel, default="")
        if safe_val:
            cleaned[url_key] = safe_val

    raw_path = _CONTROL_CHARS_RE.sub("", str(raw_bindings.get("project_path") or "")).strip()[:MAX_PATH_LEN]
    if raw_path:
        cleaned["project_path"] = raw_path

    raw_version = _CONTROL_CHARS_RE.sub("", str(raw_bindings.get("project_version") or "")).strip()[:MAX_VERSION_LEN]
    if raw_version:
        cleaned["project_version"] = raw_version

    raw_doc_fk = _CONTROL_CHARS_RE.sub("", str(raw_bindings.get("project_doc_uuid_fk") or "")).strip()[:80]
    if raw_doc_fk:
        cleaned["project_doc_uuid_fk"] = raw_doc_fk

    raw_readme = str(raw_bindings.get("project_readme_md") or "")[:MAX_BODY_CHARS]
    if raw_readme.strip():
        cleaned["project_readme_md"] = raw_readme

    return cleaned


def normalize_external_links(raw_links: Any) -> List[Dict[str, str]]:
    """Validate and normalize labeled external resource links (http/https only)."""
    if not isinstance(raw_links, list):
        return []
    cleaned: List[Dict[str, str]] = []
    seen_urls: Set[str] = set()
    for item in raw_links:
        if len(cleaned) >= MAX_EXTERNAL_LINKS:
            break
        if not isinstance(item, dict):
            continue
        safe_href = sanitize_url(str(item.get("url") or "").strip(), allow_relative=False, default="")
        if not safe_href or safe_href in seen_urls:
            continue
        raw_label = str(item.get("label") or "").strip()[:MAX_LABEL_LEN]
        label = raw_label or safe_href[:MAX_LABEL_LEN]
        cleaned.append({"label": label, "url": safe_href})
        seen_urls.add(safe_href)
    return cleaned


def parse_external_links_text(raw_text: str) -> List[Dict[str, str]]:
    """Parse multiline 'Label | https://example.com' (or bare URL) text into normalized links."""
    parsed: List[Dict[str, str]] = []
    for raw_line in str(raw_text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if "|" in line:
            label_part, url_part = line.split("|", 1)
            parsed.append({"label": label_part.strip(), "url": url_part.strip()})
        else:
            parsed.append({"label": "", "url": line})
    return normalize_external_links(parsed)


def format_external_links_text(links: List[Dict[str, str]]) -> str:
    """Format normalized external links as 'Label | URL' lines for admin forms."""
    lines: List[str] = []
    for item in normalize_external_links(links):
        lines.append(f"{item['label']} | {item['url']}")
    return "\n".join(lines)


def _dedupe_sub_slug(candidate: str, used_slugs: Set[str]) -> str:
    """Perform dedupe sub slug."""
    base = sanitize_slug(candidate, fallback="page")
    if base in RESERVED_SUB_SLUGS:
        base = f"page-{base}"
    if base not in used_slugs:
        return base
    suffix = 2
    while f"{base}-{suffix}" in used_slugs:
        suffix += 1
    return f"{base}-{suffix}"


def normalize_sub_pages(raw_pages: Any) -> List[Dict[str, Any]]:
    """Validate, deduplicate, and order project sub-pages."""
    if not isinstance(raw_pages, list):
        return []
    cleaned: List[Dict[str, Any]] = []
    used_slugs: Set[str] = set()
    for idx, item in enumerate(raw_pages):
        if len(cleaned) >= MAX_SUB_PAGES:
            break
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()[:MAX_TITLE_LEN]
        if not title:
            continue
        slug = _dedupe_sub_slug(str(item.get("slug") or title), used_slugs)
        used_slugs.add(slug)
        order_val = max(0, min(9999, safe_int(item.get("order"), default=idx + 1)))
        body_md = str(item.get("body_md") or "")[:MAX_BODY_CHARS]
        cleaned.append(
            {
                "slug": slug,
                "title": title,
                "order": order_val,
                "body_md": body_md,
            }
        )
    cleaned.sort(key=lambda page_item: (page_item["order"], page_item["slug"]))
    return cleaned


def parse_project_meta(meta_json: str) -> Dict[str, Any]:
    """Safely parse project_spec_meta_json into structured project hub components."""
    raw: Dict[str, Any] = {}
    if meta_json:
        try:
            loaded = json.loads(meta_json)
            if isinstance(loaded, dict):
                raw = loaded
        except (json.JSONDecodeError, TypeError) as exc:
            LOGGER.warning("Malformed project_spec_meta_json (%s); falling back to empty dict.", exc)
            raw = {}

    stats: Dict[str, Any] = {}
    for key, val in raw.items():
        if key in RESERVED_META_KEYS:
            continue
        if isinstance(val, (str, int, float, bool)):
            stats[str(key)] = val

    return {
        "overview_md": str(raw.get("overview_md") or "")[:MAX_BODY_CHARS],
        "external_links": normalize_external_links(raw.get("external_links")),
        "sub_pages": normalize_sub_pages(raw.get("sub_pages")),
        "bindings": normalize_project_bindings(raw.get("bindings")),
        "stats": stats,
    }


def serialize_project_meta(meta: Dict[str, Any]) -> str:
    """Serialize structured project hub metadata back to canonical JSON."""
    payload: Dict[str, Any] = {}
    stats = meta.get("stats") or {}
    if isinstance(stats, dict):
        for key, val in stats.items():
            if str(key) in RESERVED_META_KEYS:
                continue
            if isinstance(val, (str, int, float, bool)):
                payload[str(key)] = val

    overview_md = str(meta.get("overview_md") or "")[:MAX_BODY_CHARS]
    if overview_md:
        payload["overview_md"] = overview_md

    external_links = normalize_external_links(meta.get("external_links"))
    if external_links:
        payload["external_links"] = external_links

    sub_pages = normalize_sub_pages(meta.get("sub_pages"))
    if sub_pages:
        payload["sub_pages"] = sub_pages

    bindings = normalize_project_bindings(meta.get("bindings"))
    if bindings:
        payload["bindings"] = bindings

    return json.dumps(payload)


def merge_github_stats_into_meta(existing_meta_json: str, github_stats: Dict[str, Any]) -> str:
    """Merge refreshed GitHub stats into project_spec_meta_json without clobbering hub content."""
    parsed = parse_project_meta(existing_meta_json)
    merged_stats = dict(parsed["stats"])
    for key, val in (github_stats or {}).items():
        if str(key) in RESERVED_META_KEYS:
            continue
        if isinstance(val, (str, int, float, bool)):
            merged_stats[str(key)] = val
    parsed["stats"] = merged_stats
    return serialize_project_meta(parsed)

_GH_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_GH_REPO_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")


def parse_github_owner_repo(gh_url: str) -> str:
    """Extract validated 'owner/repo' from an https://github.com/owner/repo URL, or ''."""
    parsed = urlparse(str(gh_url or "").strip())
    if parsed.scheme.lower() != "https" or parsed.netloc.lower() not in ("github.com", "www.github.com"):
        return ""
    parts = [segment for segment in parsed.path.strip("/").split("/") if segment]
    if len(parts) < 2:
        return ""
    owner, repo = parts[0], parts[1].removesuffix(".git")
    if owner in (".", "..") or repo in (".", ".."):
        return ""
    if not _GH_OWNER_RE.match(owner) or not _GH_REPO_NAME_RE.match(repo):
        return ""
    return f"{owner}/{repo}"


def render_project_bulletin_feed(
    linked_pages: List[Dict[str, Any]],
    build_ctx: Any,
    *,
    rel_prefix: str = "",
    heading: str = "Project Bulletins",
    limit: int = 10,
    slot_id: str = "project_bulletins",
    archive_href: str = "",
    archive_label: str = "All Posts",
) -> str:
    """Render project-bound editorial posts in a compact scrollable bulletin feed."""
    safe_heading = escape_user_text((heading or "Project Bulletins").strip())
    safe_slot = escape_user_text(slot_id, quote=True)
    capped = max(1, min(20, safe_int(limit, 10)))
    ordered = sorted(
        linked_pages,
        key=lambda item: pacific_sort_key(effective_page_timestamp(item)),
        reverse=True,
    )[:capped]

    rows: List[str] = []
    for page_item in ordered:
        cat_slug = build_ctx.category_slug(page_item.get(FIELDS.PAGE_CAT_UUID_FK))
        cat_name = build_ctx.category_name(page_item.get(FIELDS.PAGE_CAT_UUID_FK))
        page_slug = sanitize_slug(
            page_item.get(FIELDS.PAGE_SLUG),
            fallback=sanitize_slug(page_item[FIELDS.RECORD_UUID])
        )
        item_href = escape_user_text(
            editorial_page_route(page_item.get(FIELDS.PAGE_TYPE) or "blog", cat_slug, page_slug, rel_prefix=rel_prefix),
            quote=True,
        )
        title = escape_user_text(page_item.get(FIELDS.PAGE_TITLE) or "Untitled Post")
        excerpt = escape_user_text((page_item.get(FIELDS.PAGE_EXCERPT) or "").strip())
        raw_ts = effective_page_timestamp(page_item)
        date_iso = format_pacific_date(raw_ts)[0]
        date_disp = format_pacific_display_date(raw_ts)
        date_html = (
            f'<time class="becss-compact-list__date" datetime="{date_iso}" title="{date_iso} PT">'
            f'{escape_user_text(date_disp)}</time>'
            if date_disp
            else '<span class="becss-compact-list__date"></span>'
        )
        cat_tag = f'<span class="becss-badge">{escape_user_text(cat_name)}</span> ' if cat_name else ""
        excerpt_html = f'<p class="becss-bulletin-row__text">{excerpt}</p>' if excerpt else ""
        rows.append(
            '<details class="becss-bulletin-row">'
            '<summary class="becss-bulletin-row__head">'
            f'<span class="becss-bulletin-row__title">{cat_tag}{title}</span>'
            f'{date_html}'
            '</summary>'
            '<div class="becss-bulletin-row__body">'
            f'{excerpt_html}'
            f'<a class="becss-inline-link" href="{item_href}">Read post &rarr;</a>'
            '</div>'
            '</details>'
        )

    if rows:
        list_body = (
            f'<div class="becss-bulletin-box__scroll" role="region" aria-label="{safe_heading}">'
            f'{"".join(rows)}</div>'
        )
    else:
        list_body = '<div class="becss-bulletin-box__empty">No project-bound posts published yet.</div>'

    archive_html = (
        f'<a class="becss-bulletin-box__archive" href="{escape_user_text(archive_href, quote=True)}">'
        f'{escape_user_text(archive_label)} &rarr;</a>'
        if archive_href
        else ""
    )
    return (
        f'<section class="becss-home-zone--bulletin becss-project-bulletins" data-home-slot="{safe_slot}" '
        f'aria-label="{safe_heading}"><div class="becss-bulletin-box">'
        f'<div class="becss-bulletin-box__bar"><h2 class="becss-bulletin-box__heading">{safe_heading}</h2>'
        f"{archive_html}</div>{list_body}</div></section>"
    )


def render_github_repo_widget(
    repo_url: str,
    stats: Dict[str, Any] | None = None,
    *,
    heading: str = "",
) -> str:
    """Render a compact GitHub repository widget from a bound GitHub URL and optional synced stats."""
    owner_repo = parse_github_owner_repo(repo_url)
    if not owner_repo:
        return ""
    meta = stats if isinstance(stats, dict) else {}
    base_url = f"https://github.com/{owner_repo}"
    esc_base = escape_user_text(base_url, quote=True)
    esc_repo = escape_user_text(owner_repo)
    title_text = escape_user_text(heading.strip() or owner_repo)

    badges: List[str] = []
    if str(meta.get("language") or "").strip():
        badges.append(f'<span class="becss-pill">{escape_user_text(str(meta["language"]).strip())}</span>')
    if str(meta.get("license") or "").strip():
        badges.append(f'<span class="becss-pill">{escape_user_text(str(meta["license"]).strip())}</span>')

    desc_text = str(meta.get(FIELDS.DESCRIPTION) or "").strip()
    desc_html = f'<p class="becss-gh-widget__desc">{escape_user_text(desc_text)}</p>' if desc_text else ""

    stat_items: List[str] = []
    for label, key in (
        ("Stars", "stars"),
        ("Forks", "forks"),
        ("Issues", "open_issues"),
        ("Branch", "default_branch"),
        ("Updated", "pushed_at"),
    ):
        val = meta.get(key)
        if val is not None and str(val).strip() != "":
            stat_items.append(
                f'<span class="becss-gh-widget__stat"><strong>{label}:</strong>'
                f' {escape_user_text(str(val).strip())}</span>'
            )
    stats_html = f'<div class="becss-gh-widget__stats">{"".join(stat_items)}</div>' if stat_items else ""

    raw_topics = str(meta.get("topics") or "").strip()
    topic_pills = "".join(
        f'<span class="becss-badge">{escape_user_text(tok.strip())}</span>'
        for tok in raw_topics.split(",")
        if tok.strip()
    )
    topics_html = f'<div class="becss-gh-widget__topics">{topic_pills}</div>' if topic_pills else ""

    return (
        '<section class="becss-gh-widget" aria-label="GitHub Repository">'
        '<div class="becss-gh-widget__head">'
        '<span class="becss-badge">GitHub</span>'
        f'<a class="becss-gh-widget__repo" href="{esc_base}" target="_blank" rel="noopener noreferrer">{title_text}</a>'
        f'<div class="becss-gh-widget__badges">{"".join(badges)}</div>'
        '</div>'
        f'{desc_html}{stats_html}{topics_html}'
        f'{render_clone_repo_bar(base_url)}'
        '<div class="becss-gh-widget__links">'
        f'<a class="becss-project-link-pill" href="{esc_base}" target="_blank" rel="noopener noreferrer">'
        f'Repo ({esc_repo})</a>'
        f'<a class="becss-project-link-pill" href="{esc_base}/issues" target="_blank" rel="noopener noreferrer">'
        'Issues</a>'
        f'<a class="becss-project-link-pill" href="{esc_base}/releases" target="_blank" rel="noopener noreferrer">'
        'Releases</a>'
        '</div>'
        '</section>'
    )

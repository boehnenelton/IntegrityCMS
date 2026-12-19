"""
Tier 2 Domain: ProjectShowcase Structured Metadata, Sub-Pages & External Links.
Pure domain normalization and sanitized Markdown rendering (zero Flask, zero filesystem I/O).
"""

from __future__ import annotations

import json
from typing import Any, Dict, List

import markdown

from src.domain.dom_security import safe_int, sanitize_html, sanitize_slug, sanitize_url

MAX_EXTERNAL_LINKS = 40
MAX_SUB_PAGES = 30
MAX_LABEL_LEN = 120
MAX_TITLE_LEN = 160
MAX_BODY_CHARS = 524_288  # 512 KB text ceiling per overview / sub-page
RESERVED_SUB_SLUGS = frozenset({"index", "overview", "posts", "resources"})
RESERVED_META_KEYS = frozenset({"overview_md", "external_links", "sub_pages"})


def render_project_markdown(md_text: str) -> str:
    """Convert bounded Markdown to strictly sanitized HTML."""
    clipped = str(md_text or "")[:MAX_BODY_CHARS]
    if not clipped.strip():
        return ""
    raw_html = markdown.markdown(clipped, extensions=["fenced_code", "tables"])
    return sanitize_html(raw_html)


def normalize_external_links(raw_links: Any) -> List[Dict[str, str]]:
    """Validate and normalize labeled external resource links (http/https only)."""
    if not isinstance(raw_links, list):
        return []
    cleaned: List[Dict[str, str]] = []
    seen_urls: set[str] = set()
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


def _dedupe_sub_slug(candidate: str, used_slugs: set[str]) -> str:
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
    used_slugs: set[str] = set()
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
        except (json.JSONDecodeError, TypeError):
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

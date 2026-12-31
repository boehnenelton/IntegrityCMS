# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 3 Domain: SEO Artifact Generator (sitemap.xml, robots.txt, feed.xml, feed.json).
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import html
import json
import re
from datetime import datetime
from email.utils import format_datetime
from typing import Any, Dict, Iterable, List, Optional, Set
from urllib.parse import urlparse

from src.domain.dom_security import normalize_base_url
from src.infra.inf_time import parse_pacific_datetime

_ALLOWED_ROBOTS_PREFIXES = ("user-agent:", "allow:", "disallow:", "crawl-delay:", "sitemap:")
_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "[::1]", "0.0.0.0"})


def resolve_public_base_url(base_url: str) -> Optional[str]:
    """Return a validated public http(s) base URL, or None for empty/loopback/invalid values."""
    try:
        cleaned = normalize_base_url(base_url)
    except ValueError:
        return None
    if not cleaned:
        return None
    parsed = urlparse(cleaned)
    hostname = (parsed.hostname or "").strip().lower()
    if not hostname or hostname in _LOOPBACK_HOSTS:
        return None
    return cleaned


def _safe_robots_policy(policy: str) -> str:
    """Perform safe robots policy."""
    raw_lines = [line.strip() for line in str(policy or "").replace("\r", "\n").splitlines() if line.strip()]
    safe_lines = [
        line for line in raw_lines
        if not any(ord(char) < 32 for char in line)
        and (line.startswith("#") or line.lower().startswith(_ALLOWED_ROBOTS_PREFIXES))
    ]
    return "\n".join(safe_lines) if safe_lines else "User-agent: *\nAllow: /"


def _parse_iso_datetime(raw_date: str) -> Optional[datetime]:
    """Parse iso datetime."""
    return parse_pacific_datetime(raw_date)


def generate_sitemap_xml(
    base_url: str,
    relative_routes: Iterable[str],
    route_lastmods: Optional[Dict[str, str]] = None,
) -> str:
    """Build a valid XML sitemap for all emitted static HTML routes when a public base URL is configured."""
    public_root = resolve_public_base_url(base_url)
    if not public_root:
        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            "</urlset>\n"
        )

    lastmod_map = route_lastmods or {}
    entries = []
    for route in sorted(set(relative_routes)):
        clean = route.lstrip("/")
        loc = f"{public_root}/{clean}" if clean else f"{public_root}/"
        parsed_lastmod = _parse_iso_datetime(str(lastmod_map.get(clean) or ""))
        lastmod_date = parsed_lastmod.strftime("%Y-%m-%d") if parsed_lastmod is not None else ""
        lastmod_tag = f"\n    <lastmod>{html.escape(lastmod_date)}</lastmod>" if lastmod_date else ""
        entries.append(f"  <url>\n    <loc>{html.escape(loc)}</loc>{lastmod_tag}\n  </url>")

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(entries)
        + "\n</urlset>\n"
    )


def generate_robots_txt(base_url: str, policy: str = "User-agent: *\nAllow: /") -> str:
    """Build robots.txt; emits Sitemap directive only when a public base URL is configured."""
    public_root = resolve_public_base_url(base_url)
    body = _safe_robots_policy(policy)
    if public_root:
        return f"{body}\nSitemap: {public_root}/sitemap.xml\n"
    return f"{body}\n"


def generate_rss_xml(
    base_url: str,
    site_title: str,
    site_description: str,
    feed_items: List[Dict[str, Any]],
) -> str:
    """Build an RSS 2.0 XML syndication feed with stable urn:uuid GUIDs and atom:link self."""
    public_root = resolve_public_base_url(base_url)
    item_blocks: List[str] = []
    latest_dt: Optional[datetime] = None

    for entry in feed_items:
        rel_route = str(entry.get("url", "")).lstrip("/")
        item_url = f"{public_root}/{rel_route}" if public_root else ""
        item_title = html.escape(str(entry.get("title") or "Untitled"))
        item_summary = html.escape(str(entry.get("summary") or ""))
        item_cat = html.escape(str(entry.get("category") or "Uncategorized"))
        stable_id = str(entry.get("id") or "").strip()

        parsed_dt = _parse_iso_datetime(str(entry.get("date") or ""))
        pub_date_tag = ""
        if parsed_dt is not None:
            if latest_dt is None or parsed_dt > latest_dt:
                latest_dt = parsed_dt
            pub_date_tag = f"      <pubDate>{html.escape(format_datetime(parsed_dt))}</pubDate>\n"

        link_tag = f"      <link>{html.escape(item_url)}</link>\n" if item_url else ""
        if stable_id:
            guid_tag = f'      <guid isPermaLink="false">{html.escape(stable_id)}</guid>\n'
        elif item_url:
            guid_tag = f"      <guid>{html.escape(item_url)}</guid>\n"
        else:
            guid_tag = f'      <guid isPermaLink="false">{html.escape(rel_route)}</guid>\n'

        item_blocks.append(
            "    <item>\n"
            f"      <title>{item_title}</title>\n"
            f"{link_tag}"
            f"{guid_tag}"
            f"      <category>{item_cat}</category>\n"
            f"      <description>{item_summary}</description>\n"
            f"{pub_date_tag}"
            "    </item>"
        )

    channel_meta = [f"    <title>{html.escape(site_title or 'IntegrityCMS')}</title>"]
    if public_root:
        channel_meta.append(f"    <link>{html.escape(public_root)}/</link>")
        channel_meta.append(
            f'    <atom:link href="{html.escape(public_root)}/feed.xml" rel="self" type="application/rss+xml"/>'
        )
    else:
        channel_meta.append("    <link>/</link>")
    channel_meta.append(f"    <description>{html.escape(site_description or '')}</description>")
    if latest_dt is not None:
        channel_meta.append(f"    <lastBuildDate>{html.escape(format_datetime(latest_dt))}</lastBuildDate>")

    body_parts = channel_meta + item_blocks
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n"
        + "\n".join(body_parts)
        + "\n  </channel>\n</rss>\n"
    )


def generate_json_feed(
    base_url: str,
    site_title: str,
    site_description: str,
    feed_items: List[Dict[str, Any]],
) -> str:
    """Build a JSON Feed 1.1 payload using stable urn:uuid ids and omitting localhost URLs."""
    public_root = resolve_public_base_url(base_url)
    items_payload: List[Dict[str, Any]] = []
    for entry in feed_items:
        rel_route = str(entry.get("url", "")).lstrip("/")
        item_url = f"{public_root}/{rel_route}" if public_root else ""
        stable_id = str(entry.get("id") or item_url or rel_route)
        item_obj: Dict[str, Any] = {
            "id": stable_id,
            "title": str(entry.get("title") or "Untitled"),
            "summary": str(entry.get("summary") or ""),
            "tags": [str(entry.get("category") or "Uncategorized")],
        }
        if item_url:
            item_obj["url"] = item_url
        if str(entry.get("date") or "").strip():
            item_obj["date_published"] = str(entry.get("date"))
        items_payload.append(item_obj)

    payload: Dict[str, Any] = {
        "version": "https://jsonfeed.org/version/1.1",
        "title": site_title or "IntegrityCMS",
        "description": site_description or "",
        "items": items_payload,
    }
    if public_root:
        payload["home_page_url"] = f"{public_root}/"
        payload["feed_url"] = f"{public_root}/feed.json"
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")


def _clean_index_text(raw_value: Any, max_length: int = 280) -> str:
    """Perform clean index text."""
    text = html.unescape(_HTML_TAG_RE.sub(" ", str(raw_value or "")))
    collapsed = _WHITESPACE_RE.sub(" ", text).strip()
    if len(collapsed) <= max_length:
        return collapsed
    return collapsed[: max_length - 1].rstrip() + "..."


def generate_search_index_json(
    search_items: List[Dict[str, Any]],
    site_title: str = "IntegrityCMS",
) -> str:
    """Emit a deterministic client-side static search index JSON payload."""
    normalized_items: List[Dict[str, Any]] = []
    seen_urls: Set[str] = set()
    for entry in search_items:
        rel_url = str(entry.get("url") or "").lstrip("/").strip()
        if not rel_url or rel_url in seen_urls:
            continue
        seen_urls.add(rel_url)
        raw_tags = entry.get("tags") or []
        clean_tags = [
            _clean_index_text(tag_item, max_length=60)
            for tag_item in raw_tags
            if _clean_index_text(tag_item, max_length=60)
        ]
        normalized_items.append(
            {
                "title": _clean_index_text(entry.get("title") or "Untitled", max_length=160),
                "url": rel_url,
                "type": _clean_index_text(entry.get("type") or "page", max_length=32).lower(),
                "category": _clean_index_text(entry.get("category") or "", max_length=80),
                "summary": _clean_index_text(entry.get("summary") or "", max_length=280),
                "date": _clean_index_text(entry.get("date") or "", max_length=32),
                "tags": clean_tags,
            }
        )

    payload: Dict[str, Any] = {
        "schema": "integritycms-search-v1",
        "site_title": _clean_index_text(site_title or "IntegrityCMS", max_length=120),
        "count": len(normalized_items),
        "items": normalized_items,
    }
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"

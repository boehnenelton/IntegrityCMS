"""
Tier 3 Domain: SEO Artifact Generator (sitemap.xml & robots.txt).
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List


def generate_sitemap_xml(base_url: str, relative_routes: Iterable[str]) -> str:
    """Build a valid XML sitemap for all emitted static HTML routes."""
    root = (base_url or "http://127.0.0.1:8000").rstrip("/")
    lastmod = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    entries = []
    for route in sorted(set(relative_routes)):
        clean = route.lstrip("/")
        loc = f"{root}/{clean}" if clean else f"{root}/"
        entries.append(
            f"  <url>\n    <loc>{html.escape(loc)}</loc>\n    <lastmod>{lastmod}</lastmod>\n  </url>"
        )

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(entries)
        + "\n</urlset>\n"
    )


def generate_robots_txt(base_url: str, policy: str = "User-agent: *\nAllow: /") -> str:
    """Build robots.txt referencing sitemap.xml."""
    root = (base_url or "http://127.0.0.1:8000").rstrip("/")
    body = (policy or "User-agent: *\nAllow: /").strip()
    return f"{body}\nSitemap: {root}/sitemap.xml\n"


def generate_rss_xml(
    base_url: str,
    site_title: str,
    site_description: str,
    feed_items: List[Dict[str, Any]],
) -> str:
    """Build an RSS 2.0 XML syndication feed for published entries."""
    root = (base_url or "http://127.0.0.1:8000").rstrip("/")
    item_blocks: List[str] = []
    for entry in feed_items:
        item_url = f"{root}/{str(entry.get('url', '')).lstrip('/')}"
        item_title = html.escape(str(entry.get("title") or "Untitled"))
        item_summary = html.escape(str(entry.get("summary") or ""))
        item_cat = html.escape(str(entry.get("category") or "General"))
        item_date = html.escape(str(entry.get("date") or ""))
        item_blocks.append(
            "    <item>\n"
            f"      <title>{item_title}</title>\n"
            f"      <link>{html.escape(item_url)}</link>\n"
            f"      <guid>{html.escape(item_url)}</guid>\n"
            f"      <category>{item_cat}</category>\n"
            f"      <description>{item_summary}</description>\n"
            f"      <pubDate>{item_date}</pubDate>\n"
            "    </item>"
        )

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0">\n'
        "  <channel>\n"
        f"    <title>{html.escape(site_title or 'IntegrityCMS')}</title>\n"
        f"    <link>{html.escape(root)}/</link>\n"
        f"    <description>{html.escape(site_description or '')}</description>\n"
        + "\n".join(item_blocks)
        + "\n  </channel>\n</rss>\n"
    )


def generate_json_feed(
    base_url: str,
    site_title: str,
    site_description: str,
    feed_items: List[Dict[str, Any]],
) -> str:
    """Build a JSON Feed 1.1 payload for published entries."""
    root = (base_url or "http://127.0.0.1:8000").rstrip("/")
    payload = {
        "version": "https://jsonfeed.org/version/1.1",
        "title": site_title or "IntegrityCMS",
        "home_page_url": f"{root}/",
        "feed_url": f"{root}/feed.json",
        "description": site_description or "",
        "items": [
            {
                "id": f"{root}/{str(entry.get('url', '')).lstrip('/')}",
                "url": f"{root}/{str(entry.get('url', '')).lstrip('/')}",
                "title": str(entry.get("title") or "Untitled"),
                "summary": str(entry.get("summary") or ""),
                "date_published": str(entry.get("date") or ""),
                "tags": [str(entry.get("category") or "General")],
            }
            for entry in feed_items
        ],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


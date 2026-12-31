# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service: Static Site Build Stage 7/8 SEO, Syndication, Search Index & Linter Emitters.
Extracted from svc_site_builder.py (V538 / TD-04a) to keep the static build orchestrator
concise and single-responsibility. Zero Flask imports permitted in this module.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

from src.domain.dom_projects import is_project_published
from src.domain.dom_routes import is_legacy_project_subpage_alias
from src.domain.dom_security import is_published_status, sanitize_slug
from src.domain.dom_seo_generator import (
    generate_json_feed,
    generate_robots_txt,
    generate_rss_xml,
    generate_search_index_json,
    generate_sitemap_xml,
)
from src.domain.dom_strategy_renderers import BuildContext
from src.domain.dom_token_engine import find_unreplaced_tokens
from src.domain.dom_videos import decode_video_metadata, normalize_video_visibility
from src.infra.inf_schema_fields import FIELDS
from src.infra.inf_time import effective_page_timestamp, format_pacific_date, pacific_sort_key
from src.lib import ensure_libraries_105

ensure_libraries_105()
from scaffold_fluff_linter import CODE_VERBOSE_TEXT, audit_template_coded

CMS_STATIC_SITE_PUBLIC_HEADERS = (
    "/*\n"
    "  X-Content-Type-Options: nosniff\n"
    "  Referrer-Policy: strict-origin-when-cross-origin\n"
    "  Permissions-Policy: camera=(), microphone=(), geolocation=()\n"
    "  Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; "
    "img-src 'self' data: https:; media-src 'self' https:; frame-src 'self' https:; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'\n"
    "/standalone_apps/*\n"
    "  Content-Security-Policy: default-src 'self' data: blob:; "
    "script-src 'self' 'unsafe-inline' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; "
    "img-src * data: blob:; object-src 'none'; base-uri 'self'\n"
)


def build_cms_static_site_syndication_items(snapshot: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Build ordered RSS and JSON Feed syndication items from published editorial pages."""
    if not snapshot["archetypes"].get("editorial", True):
        return []
    build_ctx: BuildContext = snapshot["build_ctx"]
    syndication_items: List[Dict[str, Any]] = []
    published_pages = sorted(
        [
            page_item
            for page_item in snapshot["pages"]
            if is_published_status(page_item.get(FIELDS.PAGE_STATUS))
        ],
        key=lambda page_item: pacific_sort_key(effective_page_timestamp(page_item)),
        reverse=True,
    )
    for page_record in published_pages:
        category_slug_value = build_ctx.category_slug(page_record.get(FIELDS.PAGE_CAT_UUID_FK))
        category_name_value = build_ctx.category_name(page_record.get(FIELDS.PAGE_CAT_UUID_FK))
        prefix_dir = "page" if (page_record.get(FIELDS.PAGE_TYPE) or "blog").strip().lower() == "page" else "blog"
        page_slug_value = sanitize_slug(
            page_record.get(FIELDS.PAGE_SLUG),
            fallback=sanitize_slug(page_record[FIELDS.RECORD_UUID]),
        )
        syndication_items.append(
            {
                "id": f"urn:uuid:{page_record[FIELDS.RECORD_UUID]}",
                "title": page_record.get(FIELDS.PAGE_TITLE) or "Untitled",
                "url": f"{prefix_dir}/{category_slug_value}/{page_slug_value}/index.html",
                "summary": page_record.get(FIELDS.PAGE_EXCERPT) or "",
                "category": category_name_value,
                "date": effective_page_timestamp(page_record),
            }
        )
    return syndication_items


def collect_cms_search_index_editorial_items(
    snapshot: Dict[str, Any],
    emitted: Dict[str, str],
) -> List[Dict[str, Any]]:
    """Collect emitted editorial blog and page entries for search-index.json."""
    if not (snapshot.get("archetypes") or {}).get("editorial", True):
        return []
    items: List[Dict[str, Any]] = []
    for synd_item in build_cms_static_site_syndication_items(snapshot):
        rel_url = str(synd_item.get("url") or "").lstrip("/")
        if rel_url not in emitted:
            continue
        item_type = "page" if rel_url.startswith("page/") else "blog"
        category_name = synd_item.get("category") or ""
        items.append(
            {
                "title": synd_item.get("title") or "Untitled",
                "url": rel_url,
                "type": item_type,
                "category": category_name,
                "summary": synd_item.get("summary") or "",
                "date": format_pacific_date(synd_item.get("date") or "")[0],
                "tags": [item_type, category_name],
            }
        )
    return items


def collect_cms_search_index_document_items(
    snapshot: Dict[str, Any],
    emitted: Dict[str, str],
) -> List[Dict[str, Any]]:
    """Collect emitted documentation entries for search-index.json."""
    if not (snapshot.get("archetypes") or {}).get("documentation", True):
        return []
    build_ctx: BuildContext = snapshot["build_ctx"]
    items: List[Dict[str, Any]] = []
    for doc_record in snapshot.get("documents", []):
        if not is_published_status(doc_record.get(FIELDS.DOC_STATUS)):
            continue
        cat_slug = build_ctx.category_slug(doc_record.get(FIELDS.DOC_CAT_UUID_FK), default_slug="general")
        cat_name = build_ctx.category_name(doc_record.get(FIELDS.DOC_CAT_UUID_FK), default_name="General")
        doc_slug = sanitize_slug(
            doc_record.get(FIELDS.DOC_SLUG),
            fallback=sanitize_slug(doc_record[FIELDS.RECORD_UUID]),
        )
        rel_url = f"docs/{cat_slug}/{doc_slug}/index.html"
        if rel_url not in emitted:
            continue
        items.append(
            {
                "title": doc_record.get(FIELDS.DOC_TITLE) or "Untitled Document",
                "url": rel_url,
                "type": "document",
                "category": cat_name,
                "summary": doc_record.get(FIELDS.DOC_SUMMARY) or "",
                "date": format_pacific_date(doc_record.get("doc_updated_at") or "")[0],
                "tags": ["document", str(doc_record.get(FIELDS.DOC_FORMAT) or "markdown"), cat_name],
            }
        )
    return items


def collect_cms_search_index_project_items(
    snapshot: Dict[str, Any],
    emitted: Dict[str, str],
) -> List[Dict[str, Any]]:
    """Collect emitted published portfolio project entries for search-index.json."""
    if not (snapshot.get("archetypes") or {}).get("portfolio", True):
        return []
    build_ctx: BuildContext = snapshot["build_ctx"]
    items: List[Dict[str, Any]] = []
    for proj_record in snapshot.get("projects", []):
        if not is_project_published(proj_record):
            continue
        proj_slug = build_ctx.project_slug(proj_record[FIELDS.RECORD_UUID])
        rel_url = f"projects/{proj_slug}/index.html"
        if rel_url not in emitted:
            continue
        raw_stack = str(proj_record.get(FIELDS.PROJECT_TECH_STACK) or "")
        stack_tags = [part.strip() for part in raw_stack.split(",") if part.strip()]
        items.append(
            {
                "title": proj_record.get(FIELDS.PROJECT_TITLE) or "Untitled Project",
                "url": rel_url,
                "type": "project",
                "category": "Projects",
                "summary": proj_record.get("project_subtitle") or "",
                "date": format_pacific_date(proj_record.get(FIELDS.PROJECT_CREATED_AT) or "")[0],
                "tags": ["project", *stack_tags[:6]],
            }
        )
    return items


def collect_cms_search_index_video_items(
    snapshot: Dict[str, Any],
    emitted: Dict[str, str],
) -> List[Dict[str, Any]]:
    """Collect emitted public video hub entries for search-index.json."""
    if not (snapshot.get("archetypes") or {}).get("video_hub", True):
        return []
    items: List[Dict[str, Any]] = []
    for vid_record in snapshot.get("videos", []):
        vid_meta = decode_video_metadata(vid_record.get("extmedia_description") or "")
        if normalize_video_visibility(vid_meta.get("visibility")) != "public":
            continue
        vid_slug = sanitize_slug(
            vid_record.get(FIELDS.EXTMEDIA_SLUG),
            fallback=sanitize_slug(vid_record[FIELDS.RECORD_UUID]),
        )
        rel_url = f"videos/{vid_slug}/index.html"
        if rel_url not in emitted:
            continue
        items.append(
            {
                "title": vid_record.get(FIELDS.EXTMEDIA_TITLE) or "Untitled Video",
                "url": rel_url,
                "type": "video",
                "category": "Videos",
                "summary": vid_meta.get("summary") or "",
                "date": format_pacific_date(vid_record.get("extmedia_published_at") or "")[0],
                "tags": ["video", str(vid_record.get("extmedia_platform") or "")],
            }
        )
    return items


def collect_cms_search_index_bulletin_items(
    snapshot: Dict[str, Any],
    emitted: Dict[str, str],
) -> List[Dict[str, Any]]:
    """Collect emitted published bulletin entries for search-index.json."""
    if not (snapshot.get("archetypes") or {}).get("editorial", True) or "bulletins/index.html" not in emitted:
        return []
    items: List[Dict[str, Any]] = []
    for bul_record in snapshot.get("bulletins", []):
        if not is_published_status(bul_record.get(FIELDS.BULLETIN_STATUS)):
            continue
        bul_slug = sanitize_slug(
            bul_record.get(FIELDS.BULLETIN_SLUG),
            fallback=sanitize_slug(bul_record[FIELDS.RECORD_UUID]),
        )
        items.append(
            {
                "title": bul_record.get(FIELDS.BULLETIN_TITLE) or "Bulletin",
                "url": f"bulletins/index.html#bulletin-{bul_slug}",
                "type": "bulletin",
                "category": "Bulletins",
                "summary": bul_record.get("bulletin_summary") or "",
                "date": format_pacific_date(bul_record.get("bulletin_published_at") or "")[0],
                "tags": ["bulletin"],
            }
        )
    return items


def assemble_cms_static_site_search_index_items(
    snapshot: Dict[str, Any],
    emitted: Dict[str, str],
) -> List[Dict[str, Any]]:
    """Assemble the complete cross-entity search index payload for static site builds."""
    return (
        collect_cms_search_index_editorial_items(snapshot, emitted)
        + collect_cms_search_index_document_items(snapshot, emitted)
        + collect_cms_search_index_project_items(snapshot, emitted)
        + collect_cms_search_index_video_items(snapshot, emitted)
        + collect_cms_search_index_bulletin_items(snapshot, emitted)
    )


def emit_cms_static_site_stage7_seo_artifacts(
    snapshot: Dict[str, Any],
    emitted: Dict[str, str],
    out_root: Path,
    log_callback: Callable[[List[str], str], None],
    log_lines: List[str],
) -> None:
    """Write sitemap.xml, robots.txt, feed.xml, feed.json, search-index.json, and _headers."""
    site_config = snapshot["site_config"]
    base_url = site_config.get("base_url", "")
    site_title = site_config.get("site_title", "IntegrityCMS")
    site_description = site_config.get("site_description", "")
    robots_policy = site_config.get("robots_policy", "User-agent: *\nAllow: /")
    sitemap_routes = [
        route
        for route in emitted
        if route != "404.html" and not is_legacy_project_subpage_alias(route, emitted)
    ]
    syndication_items = build_cms_static_site_syndication_items(snapshot)
    route_lastmods = {
        str(item.get("url", "")).lstrip("/"): str(item.get("date") or "")
        for item in syndication_items
        if item.get("url") and item.get("date")
    }
    build_ctx: BuildContext = snapshot["build_ctx"]
    for proj in snapshot.get("projects", []):
        if not is_project_published(proj):
            continue
        proj_date = format_pacific_date(proj.get(FIELDS.PROJECT_CREATED_AT) or "")[0]
        if not proj_date or proj_date == "0000-00-00":
            continue
        proj_slug = build_ctx.project_slug(proj[FIELDS.RECORD_UUID])
        prefix = f"projects/{proj_slug}/"
        for route in sitemap_routes:
            if route.startswith(prefix):
                route_lastmods.setdefault(route, proj_date)
    (out_root / "sitemap.xml").write_text(
        generate_sitemap_xml(base_url, sitemap_routes, route_lastmods=route_lastmods),
        encoding="utf-8",
    )
    (out_root / "robots.txt").write_text(generate_robots_txt(base_url, robots_policy), encoding="utf-8")
    (out_root / "feed.xml").write_text(
        generate_rss_xml(base_url, site_title, site_description, syndication_items),
        encoding="utf-8",
    )
    (out_root / "feed.json").write_text(
        generate_json_feed(base_url, site_title, site_description, syndication_items),
        encoding="utf-8",
    )
    search_items = assemble_cms_static_site_search_index_items(snapshot, emitted)
    (out_root / "search-index.json").write_text(
        generate_search_index_json(search_items, site_title=site_title),
        encoding="utf-8",
    )
    (out_root / "_headers").write_text(CMS_STATIC_SITE_PUBLIC_HEADERS, encoding="utf-8")
    log_callback(
        log_lines,
        f"Stage 7 OK: Wrote sitemap.xml, robots.txt, feed.xml, feed.json, search-index.json ({len(search_items)} "
        "items), and _headers",
    )


def lint_cms_static_site_stage8_html_outputs(
    written_html_paths: List[Path],
    out_root: Path,
    log_callback: Callable[[List[str], str], None],
    log_lines: List[str],
    emitted_content: Dict[str, str] | None = None,
) -> Tuple[Dict[str, List[str]], Dict[str, List[str]]]:
    """Run Stage 8 scaffold fluff linter and unreplaced token checks over emitted HTML files."""
    fluff_violations: Dict[str, List[str]] = {}
    token_violations: Dict[str, List[str]] = {}
    for html_file in written_html_paths:
        rel_posix = html_file.relative_to(out_root).as_posix()
        fluff_hits = [
            message
            for code, message in audit_template_coded(html_file)
            if code != CODE_VERBOSE_TEXT
        ]
        if fluff_hits:
            fluff_violations[rel_posix] = fluff_hits
        raw_html = (
            emitted_content[rel_posix]
            if emitted_content is not None and rel_posix in emitted_content
            else html_file.read_text(encoding="utf-8")
        )
        token_hits = find_unreplaced_tokens(raw_html)
        if token_hits:
            token_violations[rel_posix] = token_hits
    total = len(fluff_violations) + len(token_violations)
    log_callback(log_lines, f"Stage 8 OK: audit_template + token check = {total} violations")
    return fluff_violations, token_violations


__all__ = [
    "CMS_STATIC_SITE_PUBLIC_HEADERS",
    "assemble_cms_static_site_search_index_items",
    "build_cms_static_site_syndication_items",
    "collect_cms_search_index_bulletin_items",
    "collect_cms_search_index_document_items",
    "collect_cms_search_index_editorial_items",
    "collect_cms_search_index_project_items",
    "collect_cms_search_index_video_items",
    "emit_cms_static_site_stage7_seo_artifacts",
    "lint_cms_static_site_stage8_html_outputs",
]

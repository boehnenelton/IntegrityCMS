# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 2 Domain: Canonical Static Site Route & Media URL Builders.
Single source of truth for editorial, document, and project media relative URLs,
plus sitemap alias deduplication. Zero Flask or filesystem I/O imports.
"""

from __future__ import annotations

from typing import Collection

from src.domain.dom_security import sanitize_slug


def editorial_page_route(
    page_type: str,
    cat_slug: str,
    page_slug: str,
    rel_prefix: str = "",
) -> str:
    """Build the canonical relative route for an editorial blog post or static page."""
    prefix_dir = "page" if str(page_type or "blog").strip().lower() == "page" else "blog"
    clean_cat = sanitize_slug(cat_slug, fallback="general")
    clean_slug = sanitize_slug(page_slug, fallback="untitled")
    return f"{rel_prefix}{prefix_dir}/{clean_cat}/{clean_slug}/index.html"


def document_route(
    cat_slug: str,
    doc_slug: str,
    rel_prefix: str = "",
) -> str:
    """Build the canonical relative route for a documentation page."""
    clean_cat = sanitize_slug(cat_slug, fallback="general")
    clean_slug = sanitize_slug(doc_slug, fallback="document")
    return f"{rel_prefix}docs/{clean_cat}/{clean_slug}/index.html"


def project_media_route(
    proj_slug: str,
    filename: str,
    rel_prefix: str = "",
) -> str:
    """Build the canonical relative route for an isolated per-project media asset."""
    clean_proj = sanitize_slug(proj_slug, fallback="project")
    clean_file = str(filename or "").strip().lstrip("/")
    return f"{rel_prefix}projects/{clean_proj}/media/{clean_file}"


def is_legacy_project_subpage_alias(route: str, emitted_routes: Collection[str]) -> bool:
    """Return True when route is a legacy projects/<proj>/<sub>/index.html alias of projects/<proj>/<sub>.html."""
    parts = str(route or "").split("/")
    if len(parts) == 4 and parts[0] == "projects" and parts[3] == "index.html":
        flat_canonical = f"projects/{parts[1]}/{parts[2]}.html"
        return flat_canonical in emitted_routes
    return False

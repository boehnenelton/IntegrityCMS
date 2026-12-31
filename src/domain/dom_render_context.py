# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 3 Domain: Shared Static Build Render Context & Template Helpers.
Provides BuildContext, TAXONOMY_SKELETONS, rel_prefix_for, and render_sanitized_body
without circular dependencies across archetype strategy renderers.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set

from src.lib import ensure_libraries_105
from src.infra.inf_schema_fields import FIELDS

ensure_libraries_105()
from lib_bejson_IntegrityCMS_mtv_core import bejson_cms_resolve_confined_path

from src.domain.dom_security import (
    escape_user_text,
    sanitize_html,
    sanitize_slug,
    validate_template_name,
)


TEMPLATE_ALIASES: Dict[str, str] = {
    "skeletons/editorial/page.html": "scaffold_blog_post.html",
    "skeletons/documentation/page.html": "scaffold_document.html",
    "skeletons/portfolio/page.html": "scaffold_project_showcase.html",
}


TAXONOMY_SKELETONS: Dict[str, Dict[str, str]] = {
    "editorial": {"feed": "skeletons/editorial/feed.html", "page": "scaffold_blog_post.html"},
    "documentation": {"feed": "skeletons/documentation/feed.html", "page": "scaffold_document.html"},
    "portfolio": {"feed": "skeletons/portfolio/feed.html", "page": "scaffold_project_showcase.html"},
    "video_hub": {"feed": "skeletons/video_hub/feed.html", "page": "skeletons/video_hub/page.html"},
    "image_gallery": {"feed": "skeletons/image_gallery/feed.html", "page": "skeletons/image_gallery/page.html"},
    "apps": {"feed": "skeletons/apps/feed.html", "page": "skeletons/apps/page.html"},
}


@dataclass
class BuildContext:
    templates_dir: Path
    theme_name: str
    site_title: str
    site_description: str
    nav_links_builder: Callable[[str], str]
    social_links_html: str
    ad_builder: Callable[[str, str], str]
    categories_by_uuid: Dict[str, Dict[str, Any]]
    authors_by_uuid: Dict[str, Dict[str, Any]]
    assets_by_uuid: Dict[str, Dict[str, Any]]
    projects_by_uuid: Dict[str, Dict[str, Any]]
    read_body: Callable[[str], Dict[str, str]]
    slots: Dict[str, str]
    base_url: str = ""
    bulletins: List[Dict[str, Any]] = field(default_factory=list)
    site_config: Dict[str, str] = field(default_factory=dict)
    social_links: List[Dict[str, Any]] = field(default_factory=list)
    documents_by_uuid: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    videos_by_slug: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    private_video_urls: Set[str] = field(default_factory=set)
    private_gallery_asset_uuids: Set[str] = field(default_factory=set)
    video_embed_resolver: Optional[Callable[[str, str], str]] = None
    gallery_embed_resolver: Optional[Callable[[str, str], str]] = None
    _template_cache: Dict[str, str] = field(default_factory=dict, repr=False)
    _partial_cache: Dict[str, str] = field(default_factory=dict, repr=False)
    _project_slug_cache: Optional[Dict[str, str]] = field(default=None, repr=False)
    _author_slug_map: Dict[str, str] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self) -> None:
        """Finalize derived fields on BuildContext."""
        used_slugs: Set[str] = set()
        for author_uuid in sorted(self.authors_by_uuid.keys()):
            author = self.authors_by_uuid[author_uuid]
            author_name = author.get(FIELDS.AUTHOR_DISPLAY_NAME) or 'Author'
            base_slug = sanitize_slug(author_name, fallback=sanitize_slug(author_uuid))
            candidate = base_slug
            suffix_num = 2
            while candidate in used_slugs:
                candidate = f'{base_slug}-{suffix_num}'
                suffix_num += 1
            used_slugs.add(candidate)
            self._author_slug_map[author_uuid] = candidate

    def effective_author_uuid(self, record: Dict[str, Any]) -> Optional[str]:
        """Return explicit author UUID or configured SiteConfig default_author_uuid."""
        explicit = str(record.get(FIELDS.PAGE_AUTHOR_UUID_FK) or "").strip()
        if explicit:
            return explicit
        default_uuid = str(self.site_config.get("default_author_uuid") or "").strip()
        if default_uuid and default_uuid in self.authors_by_uuid:
            return default_uuid
        return None

    def author_slug(self, author_uuid: Optional[str]) -> str:
        """Perform author slug on BuildContext."""
        if not author_uuid:
            return 'author'
        if author_uuid in self._author_slug_map:
            return self._author_slug_map[author_uuid]
        return sanitize_slug(self.author_name(author_uuid), fallback=sanitize_slug(author_uuid))

    def _load_chrome_partial(self, partial_name: str) -> str:
        """Load a shared theme chrome partial with fallback to the default theme."""
        cached = self._partial_cache.get(partial_name)
        if cached is not None:
            return cached
        theme_partials = self.templates_dir.parent / "partials"
        candidate = theme_partials / partial_name
        if not candidate.is_file():
            candidate = self.templates_dir.parent.parent / "default" / "partials" / partial_name
        if not candidate.is_file():
            return ""
        with candidate.open("r", encoding="utf-8") as partial_handle:
            text = partial_handle.read().rstrip("\n")
        self._partial_cache[partial_name] = text
        return text

    def load_template(self, template_name: str) -> str:
        """Load a confined template by name and expand shared chrome partials."""
        safe_name = validate_template_name(template_name)
        cached = self._template_cache.get(safe_name)
        if cached is not None:
            return cached
        resolved_name = TEMPLATE_ALIASES.get(safe_name, safe_name)
        confined = Path(bejson_cms_resolve_confined_path(resolved_name, str(self.templates_dir)))
        content = confined.read_text(encoding="utf-8")
        if "{{ CHROME_HEADER }}" in content:
            header_html = self._load_chrome_partial("chrome_header.html")
            content = content.replace("  {{ CHROME_HEADER }}", header_html).replace("{{ CHROME_HEADER }}", header_html)
        if "{{ CHROME_FOOTER }}" in content:
            footer_html = self._load_chrome_partial("chrome_footer.html")
            content = content.replace("  {{ CHROME_FOOTER }}", footer_html).replace("{{ CHROME_FOOTER }}", footer_html)
        self._template_cache[safe_name] = content
        return content

    def base_tokens(self, rel_prefix: str, meta_description: str = "") -> Dict[str, str]:
        """Perform base tokens on BuildContext."""
        return {
            "SITE_TITLE": escape_user_text(self.site_title),
            "META_DESCRIPTION": escape_user_text(meta_description or self.site_description),
            "REL_PREFIX": rel_prefix,
            "THEME_DEFAULT": self.theme_name,
            "NAV_LINKS": self.nav_links_builder(rel_prefix),
            "SOCIAL_LINKS": self.social_links_html,
            "AD_HEADER": self.ad_builder("header", rel_prefix),
            "AD_FOOTER": self.ad_builder("footer", rel_prefix),
            "META_HEAD_TAGS": "",
            "POST_BELOW_WIDGET": "",
        }

    def author_name(self, author_uuid: Optional[str]) -> str:
        """Perform author name on BuildContext."""
        if not author_uuid:
            return "Author"
        rec = self.authors_by_uuid.get(author_uuid)
        return (rec.get(FIELDS.AUTHOR_DISPLAY_NAME) or "Author") if rec else "Author"

    def asset_filename(self, asset_uuid: Optional[str]) -> Optional[str]:
        """Perform asset filename on BuildContext."""
        if not asset_uuid:
            return None
        asset = self.assets_by_uuid.get(asset_uuid)
        return asset.get(FIELDS.ASSET_FILENAME) if asset else None

    def category_slug(self, cat_uuid: Optional[str], default_slug: str = "uncategorized") -> str:
        """Perform category slug on BuildContext."""
        if not cat_uuid:
            return default_slug
        category = self.categories_by_uuid.get(cat_uuid)
        return sanitize_slug(category.get(FIELDS.CAT_SLUG) if category else "", fallback=default_slug)

    def project_slug(self, project_uuid: Optional[str]) -> str:
        """Perform project slug on BuildContext."""
        if not project_uuid:
            return "project"
        if self._project_slug_cache is None:
            used: Set[str] = set()
            slug_map: Dict[str, str] = {}
            for rec_uuid in sorted(self.projects_by_uuid.keys()):
                proj_rec = self.projects_by_uuid[rec_uuid]
                base = sanitize_slug(proj_rec.get(FIELDS.PROJECT_SLUG), fallback=sanitize_slug(rec_uuid))
                candidate = base
                suffix = 2
                while candidate in used:
                    candidate = f"{base}-{suffix}"
                    suffix += 1
                used.add(candidate)
                slug_map[rec_uuid] = candidate
            self._project_slug_cache = slug_map
        return self._project_slug_cache.get(project_uuid, sanitize_slug(project_uuid, fallback="project"))

    def category_name(self, cat_uuid: Optional[str], default_name: str = "Uncategorized") -> str:
        """Perform category name on BuildContext."""
        if not cat_uuid:
            return default_name
        category = self.categories_by_uuid.get(cat_uuid)
        return (category.get(FIELDS.CAT_NAME) or default_name) if category else default_name


def rel_prefix_for(rel_output_path: str) -> str:
    """Perform rel prefix for."""
    depth = len(Path(rel_output_path).parts) - 1
    return "../" * depth if depth > 0 else ""


def render_sanitized_body(build_ctx: BuildContext, record_uuid: str, rel_prefix: str = "") -> str:
    """Render sanitized body."""
    body_data = build_ctx.read_body(record_uuid)
    raw_body = body_data.get("body_html") or f"<p>{escape_user_text(body_data.get('body_markdown', ''))}</p>"
    sanitized = sanitize_html(raw_body)
    if build_ctx.video_embed_resolver is not None and "[[video:" in sanitized:
        sanitized = build_ctx.video_embed_resolver(sanitized, rel_prefix)
    if build_ctx.gallery_embed_resolver is not None and ("[[gallery:" in sanitized or "[[image:" in sanitized):
        sanitized = build_ctx.gallery_embed_resolver(sanitized, rel_prefix)
    return sanitized



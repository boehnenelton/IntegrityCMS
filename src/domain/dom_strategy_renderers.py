# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 3 Domain: Polymorphic Archetype Strategy Renderers (Decomposed & Hardened).
Transforms read-only MFDB v1.40 snapshot dicts into static HTML route outputs
using allowlisted, confined BEHTML templates, sanitized URLs/HTML, and per-page rel_prefix.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from src.lib import ensure_libraries_105

ensure_libraries_105()
from lib_bejson_IntegrityCMS_mtv_core import bejson_cms_resolve_confined_path

from src.domain.dom_card_renderer import render_feed_card
from src.infra.inf_time import effective_page_timestamp, format_pacific_date, format_pacific_display_timestamp, pacific_sort_key
from src.domain.dom_projects import parse_project_meta, render_github_repo_widget, render_project_bulletin_feed, render_project_markdown
from src.domain.dom_routes import document_route, editorial_page_route, project_media_route
from src.domain.dom_seo_generator import resolve_public_base_url
from src.domain.dom_security import (
    format_byte_size,
    is_published_status,
    escape_user_text,
    safe_int,
    sanitize_embed_url,
    sanitize_html,
    sanitize_slug,
    sanitize_url,
    validate_template_name,
)
from src.domain.dom_token_engine import render_template
from src.domain.dom_widgets import render_page_widget_slot


TAXONOMY_SKELETONS: Dict[str, Dict[str, str]] = {
    "editorial": {"feed": "skeletons/editorial/feed.html", "page": "skeletons/editorial/page.html"},
    "documentation": {"feed": "skeletons/documentation/feed.html", "page": "skeletons/documentation/page.html"},
    "portfolio": {"feed": "skeletons/portfolio/feed.html", "page": "skeletons/portfolio/page.html"},
    "video_hub": {"feed": "skeletons/video_hub/feed.html", "page": "skeletons/video_hub/page.html"},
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
    _template_cache: Dict[str, str] = field(default_factory=dict, repr=False)
    _project_slug_cache: Optional[Dict[str, str]] = field(default=None, repr=False)
    _author_slug_map: Dict[str, str] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self) -> None:
        used_slugs: set[str] = set()
        for author_uuid in sorted(self.authors_by_uuid.keys()):
            author = self.authors_by_uuid[author_uuid]
            author_name = author.get('author_display_name') or 'Author'
            base_slug = sanitize_slug(author_name, fallback=sanitize_slug(author_uuid))
            candidate = base_slug
            suffix_num = 2
            while candidate in used_slugs:
                candidate = f'{base_slug}-{suffix_num}'
                suffix_num += 1
            used_slugs.add(candidate)
            self._author_slug_map[author_uuid] = candidate

    def author_slug(self, author_uuid: Optional[str]) -> str:
        if not author_uuid:
            return 'author'
        if author_uuid in self._author_slug_map:
            return self._author_slug_map[author_uuid]
        return sanitize_slug(self.author_name(author_uuid), fallback=sanitize_slug(author_uuid))

    def load_template(self, template_name: str) -> str:
        safe_name = validate_template_name(template_name)
        cached = self._template_cache.get(safe_name)
        if cached is not None:
            return cached
        confined = Path(bejson_cms_resolve_confined_path(safe_name, str(self.templates_dir)))
        content = confined.read_text(encoding="utf-8")
        self._template_cache[safe_name] = content
        return content

    def base_tokens(self, rel_prefix: str, meta_description: str = "") -> Dict[str, str]:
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
        if not author_uuid:
            return "Author"
        rec = self.authors_by_uuid.get(author_uuid)
        return (rec.get("author_display_name") or "Author") if rec else "Author"

    def asset_filename(self, asset_uuid: Optional[str]) -> Optional[str]:
        if not asset_uuid:
            return None
        asset = self.assets_by_uuid.get(asset_uuid)
        return asset.get("asset_filename") if asset else None

    def category_slug(self, cat_uuid: Optional[str], default_slug: str = "uncategorized") -> str:
        if not cat_uuid:
            return default_slug
        category = self.categories_by_uuid.get(cat_uuid)
        return sanitize_slug(category.get("cat_slug") if category else "", fallback=default_slug)

    def project_slug(self, project_uuid: Optional[str]) -> str:
        if not project_uuid:
            return "project"
        if self._project_slug_cache is None:
            used: set[str] = set()
            slug_map: Dict[str, str] = {}
            for rec_uuid in sorted(self.projects_by_uuid.keys()):
                proj_rec = self.projects_by_uuid[rec_uuid]
                base = sanitize_slug(proj_rec.get("project_slug"), fallback=sanitize_slug(rec_uuid))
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
        if not cat_uuid:
            return default_name
        category = self.categories_by_uuid.get(cat_uuid)
        return (category.get("cat_name") or default_name) if category else default_name


def _rel_prefix_for(rel_output_path: str) -> str:
    depth = len(Path(rel_output_path).parts) - 1
    return "../" * depth if depth > 0 else ""


def _render_sanitized_body(build_ctx: BuildContext, record_uuid: str) -> str:
    body_data = build_ctx.read_body(record_uuid)
    raw_body = body_data.get("body_html") or f"<p>{escape_user_text(body_data.get('body_markdown', ''))}</p>"
    return sanitize_html(raw_body)


class EditorialRenderer:
    """Renders PageRecord items (blog posts, pages, articles) and /blog/index.html."""

    def render(self, build_ctx: BuildContext, pages: List[Dict[str, Any]]) -> Dict[str, str]:
        outputs: Dict[str, str] = {}
        feed_cards: List[str] = []
        published = sorted(
            [page for page in pages if is_published_status(page.get("page_status"))],
            key=lambda page_item: pacific_sort_key(effective_page_timestamp(page_item)),
            reverse=True,
        )

        for page_record in published:
            out_rel, rendered_html, card_html = self._render_single_page(build_ctx, page_record, published)
            outputs[out_rel] = rendered_html
            if card_html:
                feed_cards.append(card_html)

        editorial_cats = sorted(
            [
                cat
                for cat in build_ctx.categories_by_uuid.values()
                if cat.get("cat_active", True) and (cat.get("cat_archetype_id") or "editorial").strip().lower() == "editorial"
            ],
            key=lambda cat: (safe_int(cat.get("cat_order"), 0), (cat.get("cat_name") or "").lower()),
        )
        cat_pills = ['<a class="becss-pill is-active" href="index.html">All</a>']
        for cat in editorial_cats:
            cat_slug = sanitize_slug(cat.get("cat_slug"), fallback=sanitize_slug(cat["record_uuid"]))
            cat_pills.append(
                f'<a class="becss-pill" href="../category/{cat_slug}/index.html">{escape_user_text(cat.get("cat_name") or "")}</a>'
            )
        cat_bar_html = f'<nav class="becss-pills" aria-label="Categories">{"".join(cat_pills)}</nav>'

        feed_tokens = build_ctx.base_tokens("../", "Editorial Feed")
        feed_tokens.update(
            {
                "FEED_TITLE": "Editorial Feed",
                "BREADCRUMBS": '<a href="../index.html">Home</a> / Blog',
                "CATEGORY_PILLS": cat_bar_html,
                "FEED_CARDS": "\n".join(feed_cards),
                "PAGINATION": "",
            }
        )
        outputs["blog/index.html"] = render_template(build_ctx.load_template(TAXONOMY_SKELETONS["editorial"]["feed"]), feed_tokens, strict=True)
        return outputs

    @staticmethod
    def _build_related_cards(
        build_ctx: BuildContext,
        page_record: Dict[str, Any],
        published_pages: List[Dict[str, Any]],
        rel_prefix: str,
    ) -> str:
        cat_uuid = page_record.get("page_cat_uuid_fk")
        if not cat_uuid:
            return ""
        current_uuid = page_record.get("record_uuid")
        siblings = [
            item
            for item in published_pages
            if item.get("record_uuid") != current_uuid and item.get("page_cat_uuid_fk") == cat_uuid
        ][:3]
        if not siblings:
            return ""
        cat_slug = build_ctx.category_slug(cat_uuid)
        cat_name = build_ctx.category_name(cat_uuid)
        cards: List[str] = []
        for sibling in siblings:
            sib_type = (sibling.get("page_type") or "blog").strip().lower()
            sib_dir = "page" if sib_type == "page" else "blog"
            sib_slug = sanitize_slug(sibling.get("page_slug"), fallback=sanitize_slug(sibling["record_uuid"]))
            cards.append(
                render_feed_card(
                    title=sibling.get("page_title") or "",
                    href=editorial_page_route(sib_dir, cat_slug, sib_slug, rel_prefix=rel_prefix),
                    category_label=cat_name,
                    excerpt=sibling.get("page_excerpt") or "",
                    featured_asset_filename=build_ctx.asset_filename(sibling.get("page_featured_asset_fk")),
                    theme_name=build_ctx.theme_name,
                    rel_prefix=rel_prefix,
                    author_name=build_ctx.author_name(sibling.get("page_author_uuid_fk")),
                    timestamp_iso=effective_page_timestamp(sibling),
                )
            )
        return "\n".join(cards)

    @staticmethod
    def _build_category_crumb(
        build_ctx: BuildContext,
        cat_uuid: Optional[str],
        cat_slug: str,
        cat_name: str,
        rel_prefix: str,
    ) -> str:
        if cat_uuid and cat_uuid in build_ctx.categories_by_uuid:
            return f'<a href="{rel_prefix}category/{cat_slug}/index.html">{escape_user_text(cat_name)}</a>'
        return "Uncategorized"

    @staticmethod
    def _build_author_byline(build_ctx: BuildContext, page_record: Dict[str, Any], rel_prefix: str) -> str:
        author = build_ctx.authors_by_uuid.get(page_record.get("page_author_uuid_fk") or "")
        parts: List[str] = []
        if author and author.get("author_display_name"):
            author_slug = build_ctx.author_slug(author["record_uuid"])
            parts.append(f'<a href="{rel_prefix}author/{author_slug}/index.html">{escape_user_text(author["author_display_name"])}</a>')
        else:
            parts.append("<span>Author</span>")
        ts_raw = effective_page_timestamp(page_record)
        display_ts = format_pacific_display_timestamp(ts_raw)
        if display_ts:
            iso_date = format_pacific_date(ts_raw)[0]
            parts.append(f'<time datetime="{escape_user_text(iso_date, quote=True)}" title="{escape_user_text(display_ts, quote=True)}">{escape_user_text(display_ts)}</time>')
        return " &middot; ".join(parts)

    @staticmethod
    def _is_public_base_url(base_url: str) -> bool:
        return resolve_public_base_url(base_url) is not None

    @classmethod
    def _build_meta_head_tags(
        cls,
        build_ctx: BuildContext,
        page_record: Dict[str, Any],
        out_rel: str,
        rel_prefix: str,
    ) -> str:
        base_url = (build_ctx.base_url or "").strip().rstrip("/")
        is_public = cls._is_public_base_url(base_url)
        canonical_href = f"{base_url}/{out_rel}" if is_public else f"{rel_prefix}{out_rel}"
        rss_href = f"{base_url}/feed.xml" if is_public else f"{rel_prefix}feed.xml"
        explicit_og = (
            build_ctx.asset_filename(page_record.get("page_og_asset_fk"))
            or build_ctx.asset_filename(page_record.get("page_featured_asset_fk"))
        )
        theme_key = "light" if (build_ctx.theme_name or "").strip().lower() == "light" else "dark"
        og_rel = f"assets/{escape_user_text(explicit_og)}" if explicit_og else f"assets/branding/feed_img_{theme_key}.webp"
        page_type = (page_record.get("page_type") or "blog").strip().lower()
        og_type = "website" if page_type == "page" else "article"
        title_esc = escape_user_text(page_record.get("page_title") or build_ctx.site_title)
        desc_esc = escape_user_text(page_record.get("page_excerpt") or build_ctx.site_description)
        site_esc = escape_user_text(build_ctx.site_title)
        tags = [
            f'<link rel="alternate" type="application/rss+xml" title="{site_esc} RSS" href="{escape_user_text(rss_href)}">',
            f'<meta property="og:type" content="{og_type}">',
            f'<meta property="og:title" content="{title_esc}">',
            f'<meta property="og:description" content="{desc_esc}">',
        ]
        if is_public:
            tags.insert(0, f'<link rel="canonical" href="{escape_user_text(canonical_href)}">')
            tags.append(f'<meta property="og:url" content="{escape_user_text(canonical_href)}">')
            tags.append(f'<meta property="og:image" content="{escape_user_text(base_url)}/{og_rel}">')
        tags.append('<meta name="twitter:card" content="summary_large_image">')
        return "\n  ".join(tags)

    @classmethod
    def _render_single_page(
        cls,
        build_ctx: BuildContext,
        page_record: Dict[str, Any],
        published_pages: Optional[List[Dict[str, Any]]] = None,
    ) -> Tuple[str, str, str]:
        page_type = (page_record.get("page_type") or "blog").strip().lower()
        cat_slug = build_ctx.category_slug(page_record.get("page_cat_uuid_fk"))
        cat_name = build_ctx.category_name(page_record.get("page_cat_uuid_fk"))
        page_slug = sanitize_slug(page_record.get("page_slug"), fallback=sanitize_slug(page_record["record_uuid"]))
        prefix_dir = "page" if page_type == "page" else "blog"
        out_rel = editorial_page_route(prefix_dir, cat_slug, page_slug)
        rel_prefix = _rel_prefix_for(out_rel)

        feat_fname = build_ctx.asset_filename(page_record.get("page_featured_asset_fk"))
        if feat_fname:
            hero_src = (
                sanitize_url(feat_fname, allow_relative=False, default="")
                if feat_fname.lower().startswith(("https://", "http://"))
                else f"{rel_prefix}assets/{feat_fname}"
            )
            hero_html = (
                f'<img src="{escape_user_text(hero_src, quote=True)}" alt="{escape_user_text(page_record.get("page_title", ""))}">'
                if hero_src
                else ""
            )
        else:
            hero_html = ""

        byline = cls._build_author_byline(build_ctx, page_record, rel_prefix)

        project = build_ctx.projects_by_uuid.get(page_record.get("page_project_uuid_fk") or "")
        project_strip = (
            f'<a class="becss-pill" href="{rel_prefix}projects/{build_ctx.project_slug(project["record_uuid"])}/index.html">'
            f'{escape_user_text(project["project_title"])}</a>'
            if project
            else ""
        )

        default_tpl = (
            "scaffold_content_page.html"
            if page_type == "page"
            else build_ctx.slots.get("article_slot", "scaffold_blog_post.html")
        )
        tpl_name = page_record.get("page_template_key") or default_tpl
        tokens = build_ctx.base_tokens(rel_prefix, page_record.get("page_excerpt") or "")
        cat_crumb = cls._build_category_crumb(build_ctx, page_record.get("page_cat_uuid_fk"), cat_slug, cat_name, rel_prefix)
        related_html = cls._build_related_cards(build_ctx, page_record, published_pages or [], rel_prefix)
        tokens.update(
            {
                "BREADCRUMBS": f'<a href="{rel_prefix}index.html">Home</a> / <a href="{rel_prefix}blog/index.html">Blog</a> / {cat_crumb}',
                "PAGE_TITLE": escape_user_text(page_record.get("page_title") or ""),
                "AUTHOR_BYLINE": byline,
                "HERO_MEDIA": hero_html,
                "PROJECT_STRIP": project_strip,
                "PAGE_BODY": _render_sanitized_body(build_ctx, page_record["record_uuid"]),
                "POST_BELOW_WIDGET": render_page_widget_slot(
                    "page_below" if page_type == "page" else "post_below",
                    build_ctx,
                    page_title=page_record.get("page_title") or "",
                    page_rel_path=out_rel,
                    rel_prefix=rel_prefix,
                ),
                "RELATED_CARDS": related_html,
                "META_HEAD_TAGS": cls._build_meta_head_tags(build_ctx, page_record, out_rel, rel_prefix),
            }
        )
        rendered_html = render_template(build_ctx.load_template(tpl_name), tokens, strict=True)
        card_html = (
            ""
            if page_type == "page"
            else render_feed_card(
                title=page_record.get("page_title") or "",
                href=f"../{out_rel}",
                category_label=cat_name,
                excerpt=page_record.get("page_excerpt") or "",
                featured_asset_filename=feat_fname,
                theme_name=build_ctx.theme_name,
                rel_prefix="../",
                author_name=build_ctx.author_name(page_record.get("page_author_uuid_fk")),
                timestamp_iso=effective_page_timestamp(page_record),
            )
        )
        return out_rel, rendered_html, card_html


class DocumentRenderer:
    """Renders DocumentRecord pages, SpecificationMetadata badges, and consolidated e-book."""

    def render(
        self,
        build_ctx: BuildContext,
        documents: List[Dict[str, Any]],
        specs_by_doc_uuid: Dict[str, Dict[str, Any]],
    ) -> Dict[str, str]:
        published_docs = sorted(
            [record for record in documents if (record.get("doc_status") or "published") == "published"],
            key=lambda record: (safe_int(record.get("doc_toc_order"), 0), record.get("doc_title") or ""),
        )
        sidebar_toc_html, ebook_toc_html = self._build_toc_html(build_ctx, published_docs)
        outputs, ebook_chapters_html = self._render_document_pages(
            build_ctx, published_docs, specs_by_doc_uuid, sidebar_toc_html
        )
        outputs["docs/index.html"] = self._render_docs_index(build_ctx, published_docs, specs_by_doc_uuid)
        outputs["docs/ebook/index.html"] = self._render_consolidated_ebook(
            build_ctx, ebook_toc_html, ebook_chapters_html
        )
        return outputs

    def _spec_badge(self, document_record: Dict[str, Any], specs_by_doc_uuid: Dict[str, Dict[str, Any]]) -> str:
        spec_record = specs_by_doc_uuid.get(document_record["record_uuid"])
        if not spec_record:
            return "DOC"
        parts: List[str] = []
        if spec_record.get("spec_version"):
            parts.append(f"v{spec_record['spec_version']}")
        if spec_record.get("spec_release_ver"):
            parts.append(f"R{spec_record['spec_release_ver']}")
        if spec_record.get("spec_author"):
            parts.append(str(spec_record["spec_author"]))
        return " / ".join(parts) if parts else "DOC"

    @staticmethod
    def _fmt_bytes(num_bytes: int) -> str:
        return format_byte_size(num_bytes)

    def _build_toc_html(self, build_ctx: BuildContext, published_docs: List[Dict[str, Any]]) -> tuple[str, str]:
        sidebar_links: List[str] = []
        ebook_links: List[str] = []
        for document_record in published_docs:
            category_slug = build_ctx.category_slug(document_record.get("doc_cat_uuid_fk"), default_slug="general")
            document_slug = sanitize_slug(document_record.get("doc_slug"), fallback=sanitize_slug(document_record["record_uuid"]))
            escaped_title = escape_user_text(document_record.get("doc_title") or "")
            is_nested = bool(document_record.get("doc_parent_doc_fk")) or safe_int(document_record.get("doc_toc_level"), 1) > 1
            cls_attr = ' class="becss-doc-toc__item--nested"' if is_nested else ""
            doc_href = escape_user_text(document_route(category_slug, document_slug, rel_prefix="../../../"), quote=True)
            sidebar_links.append(f'<div{cls_attr}><a href="{doc_href}">{escaped_title}</a></div>')
            ebook_links.append(f'<div{cls_attr}><a href="#ch-{document_slug}">{escaped_title}</a></div>')
        return "\n".join(sidebar_links), "\n".join(ebook_links)

    def _render_doc_meta_panel(
        self,
        build_ctx: BuildContext,
        document_record: Dict[str, Any],
        spec_record: Optional[Dict[str, Any]],
    ) -> str:
        fmt_label = str(document_record.get("doc_format") or "markdown").upper()
        src_label = "External Link" if document_record.get("doc_source_mode") == "external" else "Imported"
        items: List[str] = [
            f'<span class="becss-doc-meta__item"><strong>Format:</strong> {escape_user_text(fmt_label)}</span>',
            f'<span class="becss-doc-meta__item"><strong>Source:</strong> {escape_user_text(src_label)}</span>',
        ]
        if spec_record and spec_record.get("spec_version"):
            items.append(f'<span class="becss-doc-meta__item"><strong>Version:</strong> v{escape_user_text(spec_record["spec_version"])}</span>')
        if spec_record and spec_record.get("spec_author"):
            items.append(f'<span class="becss-doc-meta__item"><strong>Author:</strong> {escape_user_text(spec_record["spec_author"])}</span>')
        if spec_record and spec_record.get("spec_release_ver"):
            items.append(f'<span class="becss-doc-meta__item"><strong>Release:</strong> R{escape_user_text(spec_record["spec_release_ver"])}</span>')
        if spec_record and spec_record.get("spec_relational_id"):
            items.append(f'<span class="becss-doc-meta__item"><strong>ID:</strong> <code>{escape_user_text(spec_record["spec_relational_id"])}</code></span>')
        asset_fk = document_record.get("doc_asset_fk")
        asset_row = build_ctx.assets_by_uuid.get(asset_fk) if asset_fk else None
        if asset_row and asset_row.get("asset_file_size"):
            items.append(f'<span class="becss-doc-meta__item"><strong>Size:</strong> {escape_user_text(self._fmt_bytes(asset_row["asset_file_size"]))}</span>')
        created_date = str(document_record.get("doc_created_at") or "")[:10]
        if created_date:
            items.append(f'<span class="becss-doc-meta__item"><strong>Date:</strong> {escape_user_text(created_date)}</span>')
        summary = str(document_record.get("doc_summary") or "").strip()
        summary_html = f'<p class="becss-doc-meta__summary">{escape_user_text(summary)}</p>' if summary else ""
        return f'<div class="becss-doc-meta">{"".join(items)}</div>{summary_html}'

    def _render_doc_embed_body(
        self,
        build_ctx: BuildContext,
        document_record: Dict[str, Any],
        rel_prefix: str,
    ) -> str:
        prose_html = _render_sanitized_body(build_ctx, document_record["record_uuid"])
        doc_title = escape_user_text(document_record.get("doc_title") or "Document")
        source_mode = str(document_record.get("doc_source_mode") or "import")
        if source_mode == "external":
            ext_url = sanitize_url(document_record.get("doc_external_url") or "", allow_relative=False, default="")
            if not ext_url:
                return prose_html
            safe_url = escape_user_text(ext_url)
            ext_card = (
                f'<div class="becss-doc-external">'
                f'<p><strong>External Document:</strong> '
                f'<a class="becss-inline-link" href="{safe_url}" target="_blank" rel="noopener noreferrer">{safe_url}</a></p></div>'
            )
            return ext_card + prose_html

        asset_fk = document_record.get("doc_asset_fk")
        asset_row = build_ctx.assets_by_uuid.get(asset_fk) if asset_fk else None
        if not asset_row or not asset_row.get("asset_filename"):
            return prose_html
        raw_doc_asset = str(asset_row["asset_filename"]).strip()
        asset_href = escape_user_text(
            sanitize_url(raw_doc_asset, allow_relative=False, default="")
            if raw_doc_asset.lower().startswith(("https://", "http://"))
            else f"{rel_prefix}assets/{raw_doc_asset}",
            quote=True,
        )
        doc_fmt = str(document_record.get("doc_format") or "").lower()
        if doc_fmt == "pdf" or str(asset_row["asset_filename"]).lower().endswith(".pdf"):
            size_badge = (
                f'<span class="becss-badge">{escape_user_text(self._fmt_bytes(asset_row["asset_file_size"]))}</span>'
                if asset_row.get("asset_file_size")
                else ""
            )
            action_bar = (
                f'<div class="becss-doc-pdf-bar">{size_badge}'
                f'<a class="becss-pill is-active" href="{asset_href}" target="_blank" rel="noopener noreferrer">Open PDF in New Tab</a>'
                f'<a class="becss-pill" href="{asset_href}" download>Download PDF</a></div>'
            )
            embed = (
                f'{action_bar}'
                f'<iframe class="becss-doc-embed" src="{asset_href}" title="{doc_title}" loading="lazy"></iframe>'
            )
            return embed + prose_html
        dl_link = f'<p><a class="becss-inline-link" href="{asset_href}" download>Download Original Document &rarr;</a></p>'
        return prose_html + dl_link

    def _render_document_pages(
        self,
        build_ctx: BuildContext,
        published_docs: List[Dict[str, Any]],
        specs_by_doc_uuid: Dict[str, Dict[str, Any]],
        sidebar_toc_html: str,
    ) -> tuple[Dict[str, str], str]:
        outputs: Dict[str, str] = {}
        ebook_chapters: List[str] = []
        page_template = build_ctx.load_template(TAXONOMY_SKELETONS["documentation"]["page"])
        doc_links = [
            (
                build_ctx.category_slug(row.get("doc_cat_uuid_fk"), default_slug="general"),
                sanitize_slug(row.get("doc_slug"), fallback=sanitize_slug(row["record_uuid"])),
                escape_user_text(row.get("doc_title") or ""),
            )
            for row in published_docs
        ]
        for idx, document_record in enumerate(published_docs):
            category_slug, document_slug, escaped_title = doc_links[idx]
            output_rel_path = document_route(category_slug, document_slug)
            rel_prefix = _rel_prefix_for(output_rel_path)
            spec_rec = specs_by_doc_uuid.get(document_record["record_uuid"])
            body_html = self._render_doc_embed_body(build_ctx, document_record, rel_prefix)
            meta_html = self._render_doc_meta_panel(build_ctx, document_record, spec_rec)
            pager_parts: List[str] = []
            if idx > 0:
                prev_cat, prev_slug, prev_title = doc_links[idx - 1]
                prev_href = escape_user_text(document_route(prev_cat, prev_slug, rel_prefix=rel_prefix), quote=True)
                pager_parts.append(f'<a class="becss-pill" href="{prev_href}">&larr; {prev_title}</a>')
            if idx + 1 < len(doc_links):
                next_cat, next_slug, next_title = doc_links[idx + 1]
                next_href = escape_user_text(document_route(next_cat, next_slug, rel_prefix=rel_prefix), quote=True)
                pager_parts.append(f'<a class="becss-pill" href="{next_href}">{next_title} &rarr;</a>')
            pager_html = f'<nav class="becss-doc-pager" aria-label="Document Navigation">{"".join(pager_parts)}</nav>' if pager_parts else ""
            tokens = build_ctx.base_tokens(rel_prefix, document_record.get("doc_summary") or document_record.get("doc_title") or "")
            doc_cat_name = escape_user_text(build_ctx.category_name(document_record.get("doc_cat_uuid_fk"), default_name="General"))
            tokens.update(
                {
                    "BREADCRUMBS": (
                        f'<a href="{rel_prefix}index.html">Home</a> / '
                        f'<a href="{rel_prefix}docs/index.html">Docs</a> / '
                        f'<span>{doc_cat_name}</span> / <span>{escaped_title}</span>'
                    ),
                    "DOC_TITLE": escaped_title,
                    "SPEC_BADGE": escape_user_text(self._spec_badge(document_record, specs_by_doc_uuid)),
                    "DOC_SIDEBAR_TOC": sidebar_toc_html,
                    "DOC_META_PANEL": meta_html,
                    "DOC_BODY": body_html,
                    "DOC_PREV_NEXT": pager_html,
                }
            )
            outputs[output_rel_path] = render_template(page_template, tokens, strict=True)
            ebook_body_html = self._render_doc_embed_body(build_ctx, document_record, "../../")
            ebook_chapters.append(f'<section id="ch-{document_slug}"><h2>{escaped_title}</h2>{ebook_body_html}</section>')
        return outputs, "\n".join(ebook_chapters)

    def _render_docs_index(
        self,
        build_ctx: BuildContext,
        published_docs: List[Dict[str, Any]],
        specs_by_doc_uuid: Dict[str, Dict[str, Any]],
    ) -> str:
        index_rows: List[str] = []
        feed_toc_links: List[str] = []
        for document_record in published_docs:
            category_slug = build_ctx.category_slug(document_record.get("doc_cat_uuid_fk"), default_slug="general")
            document_slug = sanitize_slug(document_record.get("doc_slug"), fallback=sanitize_slug(document_record["record_uuid"]))
            doc_href = f"{category_slug}/{document_slug}/index.html"
            escaped_title = escape_user_text(document_record.get("doc_title") or "")
            fmt_label = escape_user_text(str(document_record.get("doc_format") or "markdown").upper())
            badge_label = escape_user_text(self._spec_badge(document_record, specs_by_doc_uuid))
            feed_toc_links.append(f'<div><a href="{doc_href}">{escaped_title}</a></div>')
            fmt_key = escape_user_text(str(document_record.get("doc_format") or "markdown").lower())
            search_blob = escape_user_text(f"{document_record.get('doc_title') or ''} {fmt_label} {badge_label} {document_record.get('doc_summary') or ''}".lower())
            index_rows.append(
                f'<tr data-doc-format="{fmt_key}" data-doc-search="{search_blob}">'
                f'<td>{safe_int(document_record.get("doc_toc_order"), 0)}</td>'
                f'<td><a class="becss-inline-link" href="{doc_href}">{escaped_title}</a></td>'
                f'<td><span class="becss-badge">{fmt_label}</span></td>'
                f'<td><span class="becss-badge">{badge_label}</span></td></tr>'
            )
        feed_tokens = build_ctx.base_tokens("../", "Technical Documentation Index")
        feed_tokens.update(
            {
                "FEED_TITLE": "Documentation",
                "BREADCRUMBS": '<a href="../index.html">Home</a> / Docs',
                "DOC_ACTIONS": '<a class="becss-pill is-active" href="ebook/index.html">Consolidated E-Book</a>',
                "DOC_SIDEBAR_TOC": "\n".join(feed_toc_links) or "<div>No documents published yet.</div>",
                "DOC_INDEX_ROWS": "\n".join(index_rows) or '<tr><td colspan="4">No documents published yet.</td></tr>',
            }
        )
        return render_template(
            build_ctx.load_template(TAXONOMY_SKELETONS["documentation"]["feed"]), feed_tokens, strict=True
        )

    def _render_consolidated_ebook(
        self, build_ctx: BuildContext, ebook_toc_html: str, ebook_chapters_html: str
    ) -> str:
        ebook_tokens = build_ctx.base_tokens("../../", "Consolidated Technical E-Book")
        ebook_tokens.update(
            {
                "BREADCRUMBS": '<a href="../../index.html">Home</a> / <a href="../index.html">Docs</a> / <span>Consolidated E-Book</span>',
                "BOOK_TITLE": escape_user_text(f"{build_ctx.site_title} Documentation Compendium"),
                "LEADER_TOC": ebook_toc_html,
                "ALL_CHAPTERS_HTML": ebook_chapters_html,
            }
        )
        return render_template(
            build_ctx.load_template("scaffold_consolidated_ebook.html"), ebook_tokens, strict=True
        )


class PortfolioRenderer:
    """Renders ProjectShowcase mini-sites (persistent banner + links + top subtabs, flat <sub_slug>.html pages) and /projects/index.html."""

    def render(
        self,
        build_ctx: BuildContext,
        projects: List[Dict[str, Any]],
        pages_by_project: Dict[str, List[Dict[str, Any]]],
    ) -> Dict[str, str]:
        outputs: Dict[str, str] = {}
        project_cards: List[str] = []

        for project_record in projects:
            proj_outputs, card_html = self._render_single_project(build_ctx, project_record, pages_by_project)
            outputs.update(proj_outputs)
            project_cards.append(card_html)

        feed_tokens = build_ctx.base_tokens("../", "Projects Showcase")
        feed_tokens.update(
            {
                "BREADCRUMBS": '<a href="../index.html">Home</a> / <span>Projects</span>',
                "FEED_TITLE": "Projects",
                "PROJECT_CARDS": "\n".join(project_cards),
            }
        )
        outputs["projects/index.html"] = render_template(
            build_ctx.load_template(TAXONOMY_SKELETONS["portfolio"]["feed"]), feed_tokens, strict=True
        )
        return outputs

    @staticmethod
    def _project_media_src(rel_prefix: str, proj_slug: str, filename: str) -> str:
        return escape_user_text(project_media_route(proj_slug, filename, rel_prefix=rel_prefix), quote=True)

    @staticmethod
    def _resolve_card_image_ref(
        build_ctx: BuildContext,
        project_record: Dict[str, Any],
        proj_slug: str,
        bindings: Dict[str, str],
    ) -> Optional[str]:
        for slot_key in ("project_banner", "project_page_header", "project_logo", "project_icon"):
            fname = bindings.get(slot_key)
            if fname:
                return project_media_route(proj_slug, fname)
        return build_ctx.asset_filename(project_record.get("project_featured_asset_fk"))

    @staticmethod
    def _render_github_meta_pills(stats: Dict[str, Any]) -> str:
        if not stats:
            return ""
        pills = [
            f'<span class="becss-pill">{escape_user_text(str(key))}: {escape_user_text(str(val))}</span>'
            for key, val in stats.items()
            if str(val).strip() != ""
        ]
        return f'<div class="becss-pills">{"".join(pills)}</div>' if pills else ""

    @staticmethod
    def _collect_resource_links(project_record: Dict[str, Any], meta: Dict[str, Any]) -> List[Dict[str, str]]:
        links: List[Dict[str, str]] = []
        seen: set[str] = set()
        bindings = meta.get("bindings") or {}
        candidates = [
            ("Project Link", bindings.get("project_link") or ""),
            ("Project Page", bindings.get("project_page_link") or ""),
            ("Repository", bindings.get("project_repo") or project_record.get("project_github_url") or ""),
            ("Live Demo", project_record.get("project_demo_url") or ""),
            ("Documentation", bindings.get("project_documentation_url") or ""),
        ]
        for label, raw_href in candidates:
            safe_href = sanitize_url(raw_href, allow_relative=False, default="")
            if safe_href and safe_href not in seen:
                links.append({"label": label, "url": safe_href})
                seen.add(safe_href)
        for ext_item in meta.get("external_links") or []:
            safe_href = sanitize_url(ext_item.get("url") or "", allow_relative=False, default="")
            if safe_href and safe_href not in seen:
                links.append({"label": ext_item.get("label") or safe_href, "url": safe_href})
                seen.add(safe_href)
        return links

    @staticmethod
    def _render_resource_list(links: List[Dict[str, str]]) -> str:
        if not links:
            return '<p class="becss-project-empty">No external resources linked yet.</p>'
        items = []
        for link_item in links:
            safe_href = escape_user_text(link_item["url"], quote=True)
            safe_label = escape_user_text(link_item["label"])
            items.append(
                f'<li class="becss-resource-item">'
                f'<a class="becss-resource-item__link" href="{safe_href}" target="_blank" rel="noopener noreferrer">{safe_label}</a>'
                f'<span class="becss-resource-item__url">{safe_href}</span>'
                f'</li>'
            )
        return f'<ul class="becss-resource-list">{"".join(items)}</ul>'

    @staticmethod
    def _build_tab_bar(
        sub_pages: List[Dict[str, Any]],
        resource_count: int,
        post_count: int,
        active_tab: str,
        legacy_nested: bool = False,
        has_readme: bool = False,
    ) -> str:
        prefix = "../" if legacy_nested else ""
        tabs: List[Tuple[str, str, str]] = [
            ("overview", "Overview", f"{prefix}index.html"),
        ]
        if has_readme:
            tabs.append(("readme", "README", f"{prefix}index.html#tab-readme"))
        for sub_item in sub_pages:
            sub_slug = sub_item["slug"]
            sub_href = f"{prefix}{sub_slug}/index.html" if legacy_nested else f"{sub_slug}.html"
            tabs.append((f"sub-{sub_slug}", sub_item["title"], sub_href))
        if resource_count > 0:
            tabs.append(("resources", f"Resources ({resource_count})", f"{prefix}index.html#tab-resources"))
        tabs.append(("posts", f"Posts ({post_count})", f"{prefix}index.html#tab-posts"))

        links_html: List[str] = []
        for tab_id, tab_label, tab_href in tabs:
            is_active = tab_id == active_tab
            cls = "becss-project-tab is-active" if is_active else "becss-project-tab"
            selected = "true" if is_active else "false"
            links_html.append(
                f'<a class="{cls}" role="tab" aria-selected="{selected}" '
                f'data-becss-tab-target="{escape_user_text(tab_id, quote=True)}" '
                f'href="{escape_user_text(tab_href, quote=True)}">{escape_user_text(tab_label)}</a>'
            )
        return (
            '<nav class="becss-project-tabs" role="tablist" aria-label="Project sections" '
            f'data-becss-project-tabs>{"".join(links_html)}</nav>'
        )

    def _render_banner_links_strip(
        self,
        build_ctx: BuildContext,
        bindings: Dict[str, str],
        resource_links: List[Dict[str, str]],
        rel_prefix: str,
    ) -> str:
        pills: List[str] = []
        for item in resource_links:
            esc_href = escape_user_text(item["url"], quote=True)
            esc_label = escape_user_text(item["label"])
            pills.append(
                f'<a class="becss-project-link-pill" href="{esc_href}" target="_blank" rel="noopener noreferrer">{esc_label}</a>'
            )
        rel_page_link = sanitize_url(bindings.get("project_page_link") or "", allow_relative=True, default="")
        if rel_page_link and not rel_page_link.lower().startswith(("http://", "https://")):
            esc_rel = escape_user_text(rel_page_link, quote=True)
            pills.append(f'<a class="becss-project-link-pill" href="{esc_rel}">Project Page</a>')
        doc_fk = bindings.get("project_doc_uuid_fk") or ""
        doc_rec = build_ctx.documents_by_uuid.get(doc_fk) if doc_fk else None
        if doc_rec and (doc_rec.get("doc_status") or "published") == "published":
            doc_cat = build_ctx.category_slug(doc_rec.get("doc_cat_uuid_fk"), default_slug="general")
            doc_slug = sanitize_slug(doc_rec.get("doc_slug"), fallback=sanitize_slug(doc_rec["record_uuid"]))
            doc_href = escape_user_text(document_route(doc_cat, doc_slug, rel_prefix=rel_prefix), quote=True)
            doc_title = escape_user_text(doc_rec.get("doc_title") or "Documentation")
            pills.append(f'<a class="becss-project-link-pill" href="{doc_href}">{doc_title}</a>')
        if not pills:
            return ""
        return f'<nav class="becss-project-links" aria-label="Project links">{"".join(pills)}</nav>'

    def _render_project_banner_header(
        self,
        build_ctx: BuildContext,
        project_record: Dict[str, Any],
        proj_slug: str,
        bindings: Dict[str, str],
        resource_links: List[Dict[str, str]],
        rel_prefix: str,
    ) -> str:
        proj_title = escape_user_text(project_record.get("project_title") or "")
        media_html = ""
        header_file = bindings.get("project_page_header") or bindings.get("project_banner")
        if header_file:
            media_html = (
                f'<div class="becss-project-banner__media"><img src="{self._project_media_src(rel_prefix, proj_slug, header_file)}" '
                f'alt="{proj_title}"></div>'
            )
        else:
            feat_fname = build_ctx.asset_filename(project_record.get("project_featured_asset_fk"))
            if feat_fname:
                media_html = (
                    f'<div class="becss-project-banner__media"><img src="{rel_prefix}assets/{escape_user_text(feat_fname, quote=True)}" '
                    f'alt="{proj_title}"></div>'
                )

        brand_imgs: List[str] = []
        for slot_key, alt_suffix in (("project_icon", "icon"), ("project_logo", "logo")):
            bound_file = bindings.get(slot_key)
            if bound_file:
                brand_imgs.append(
                    f'<img class="becss-project-brand__img" src="{self._project_media_src(rel_prefix, proj_slug, bound_file)}" '
                    f'alt="{proj_title} {alt_suffix}" loading="lazy">'
                )
        ver_val = bindings.get("project_version") or ""
        ver_badge = f'<span class="becss-pill">{escape_user_text(ver_val)}</span>' if ver_val else ""
        sub_val = str(project_record.get("project_sub") or "").strip()
        sub_html = f'<p class="becss-project-banner__sub">{escape_user_text(sub_val)}</p>' if sub_val else ""
        links_strip = self._render_banner_links_strip(build_ctx, bindings, resource_links, rel_prefix)
        return (
            '<header class="becss-project-banner">'
            f'{media_html}'
            f'<div class="becss-project-banner__identity">{"".join(brand_imgs)}'
            f'<h1 class="becss-project-banner__title">{proj_title}</h1>{ver_badge}</div>'
            f'{sub_html}{links_strip}'
            '</header>'
        )

    @staticmethod
    def _render_optional_binding_rows(
        build_ctx: BuildContext,
        project_record: Dict[str, Any],
        bindings: Dict[str, str],
        rel_prefix: str,
    ) -> List[str]:
        rows: List[str] = [
            f'<tr><th>Era</th><td>{escape_user_text(project_record.get("project_era") or "105")}</td></tr>',
            f'<tr><th>Summary</th><td>{escape_user_text(project_record.get("project_sub") or "")}</td></tr>',
        ]
        if bindings.get("project_version"):
            rows.append(f'<tr><th>Version</th><td><code>{escape_user_text(bindings["project_version"])}</code></td></tr>')
        if bindings.get("project_path"):
            rows.append(f'<tr><th>Project Path</th><td><code>{escape_user_text(bindings["project_path"])}</code></td></tr>')
        repo_url = bindings.get("project_repo") or project_record.get("project_github_url") or ""
        link_pairs = [
            ("Repository", repo_url, False),
            ("Project Link", bindings.get("project_link") or "", False),
            ("Project Page", bindings.get("project_page_link") or "", True),
            ("Demo", project_record.get("project_demo_url") or "", False),
            ("Documentation", bindings.get("project_documentation_url") or "", False),
        ]
        for label, raw_url, allow_rel in link_pairs:
            safe_url = sanitize_url(raw_url, allow_relative=allow_rel, default="")
            if not safe_url:
                continue
            esc_url = escape_user_text(safe_url, quote=True)
            is_ext = safe_url.lower().startswith(("http://", "https://"))
            target_attrs = ' target="_blank" rel="noopener noreferrer"' if is_ext else ""
            rows.append(
                f'<tr><th>{label}</th><td><a href="{esc_url}"{target_attrs}>{esc_url}</a></td></tr>'
            )
        doc_fk = bindings.get("project_doc_uuid_fk") or ""
        doc_rec = build_ctx.documents_by_uuid.get(doc_fk) if doc_fk else None
        if doc_rec and (doc_rec.get("doc_status") or "published") == "published":
            doc_cat = build_ctx.category_slug(doc_rec.get("doc_cat_uuid_fk"), default_slug="general")
            doc_slug = sanitize_slug(doc_rec.get("doc_slug"), fallback=sanitize_slug(doc_rec["record_uuid"]))
            doc_href = escape_user_text(document_route(doc_cat, doc_slug, rel_prefix=rel_prefix), quote=True)
            doc_title = escape_user_text(doc_rec.get("doc_title") or "Documentation")
            rows.append(f'<tr><th>CMS Documentation</th><td><a href="{doc_href}">{doc_title}</a></td></tr>')
        return rows

    @staticmethod
    def _render_project_video_block(bindings: Dict[str, str], proj_title: str) -> str:
        video_url = bindings.get("project_video_url") or ""
        if not video_url:
            return ""
        embed_url = sanitize_embed_url(video_url, default="")
        if embed_url:
            safe_embed = escape_user_text(embed_url, quote=True)
            return (
                '<section class="becss-project-video"><h2>Project Video</h2>'
                f'<iframe class="becss-frame" src="{safe_embed}" title="{escape_user_text(proj_title)} video" '
                'sandbox="allow-scripts allow-same-origin allow-presentation" allowfullscreen></iframe>'
                '</section>'
            )
        safe_link = escape_user_text(sanitize_url(video_url, allow_relative=False, default=""), quote=True)
        if not safe_link:
            return ""
        return (
            '<section class="becss-project-video"><h2>Project Video</h2>'
            f'<p><a class="becss-inline-link" href="{safe_link}" target="_blank" rel="noopener noreferrer">{safe_link}</a></p>'
            '</section>'
        )

    def _build_overview_panel(
        self,
        build_ctx: BuildContext,
        project_record: Dict[str, Any],
        proj_slug: str,
        meta: Dict[str, Any],
        resource_links: List[Dict[str, str]],
        linked_pages: List[Dict[str, Any]],
        rel_prefix: str,
    ) -> str:
        bindings = meta.get("bindings") or {}
        stack_pills = "".join(
            f'<span class="becss-pill">{escape_user_text(token.strip())}</span>'
            for token in (project_record.get("project_tech_stack") or "").split(",")
            if token.strip()
        )
        pills_block = f'<div class="becss-pills">{stack_pills}</div>' if stack_pills else ""
        stats_block = self._render_github_meta_pills(meta.get("stats") or {})
        spec_rows = self._render_optional_binding_rows(build_ctx, project_record, bindings, rel_prefix)
        sep_file = bindings.get("project_sep_image")
        sep_html = (
            f'<div class="becss-project-sep"><img src="{self._project_media_src(rel_prefix, proj_slug, sep_file)}" alt="" loading="lazy"></div>'
            if sep_file
            else ""
        )
        video_html = self._render_project_video_block(bindings, project_record.get("project_title") or "Project")
        overview_html = render_project_markdown(meta.get("overview_md") or "")
        overview_prose = f'<div class="becss-prose">{overview_html}</div>' if overview_html else ""
        resources_preview = (
            f'<section class="becss-project-resources"><h2>External Resources</h2>{self._render_resource_list(resource_links)}</section>'
            if resource_links
            else ""
        )
        repo_url = bindings.get("project_repo") or project_record.get("project_github_url") or ""
        gh_widget_html = render_github_repo_widget(repo_url, meta.get("stats") or {})
        proj_bulletins_html = (
            render_project_bulletin_feed(
                linked_pages,
                build_ctx,
                rel_prefix=rel_prefix,
                heading=f"{project_record.get('project_title') or 'Project'} Updates",
                limit=10,
                slot_id=f"project_bulletins_{proj_slug}",
                archive_href="#tab-posts",
                archive_label=f"All Posts ({len(linked_pages)})",
            )
            if linked_pages
            else ""
        )
        return (
            '<section class="becss-project-panel" role="tabpanel" data-becss-tab-panel="overview">'
            f'{pills_block}{stats_block}{gh_widget_html}{proj_bulletins_html}'
            f'<div class="becss-table-wrap"><table class="becss-spec-table"><tbody>{"".join(spec_rows)}</tbody></table></div>'
            f'{sep_html}{overview_prose}{video_html}{resources_preview}'
            '</section>'
        )

    def _build_readme_panel(self, proj_slug: str, bindings: Dict[str, str], rel_prefix: str) -> str:
        readme_md = bindings.get("project_readme_md") or ""
        if not readme_md.strip():
            return ""
        readme_html = render_project_markdown(readme_md)
        readme_file = bindings.get("project_readme_file") or ""
        dl_html = (
            f'<p><a class="becss-inline-link" href="{self._project_media_src(rel_prefix, proj_slug, readme_file)}" download>'
            f'Download {escape_user_text(readme_file)}</a></p>'
            if readme_file
            else ""
        )
        return (
            '<section class="becss-project-panel" role="tabpanel" data-becss-tab-panel="readme" hidden>'
            '<div class="becss-project-panel__head"><h2 class="becss-project-panel__title">README</h2></div>'
            f'{dl_html}<div class="becss-prose">{readme_html}</div>'
            '</section>'
        )

    @staticmethod
    def _build_subpage_panels(sub_pages: List[Dict[str, Any]]) -> List[str]:
        panels: List[str] = []
        for sub_item in sub_pages:
            sub_slug = escape_user_text(sub_item["slug"], quote=True)
            sub_title = escape_user_text(sub_item["title"])
            body_html = render_project_markdown(sub_item.get("body_md") or "")
            panels.append(
                f'<section class="becss-project-panel" role="tabpanel" data-becss-tab-panel="sub-{sub_slug}" hidden>'
                f'<div class="becss-project-panel__head">'
                f'<h2 class="becss-project-panel__title">{sub_title}</h2>'
                f'<a class="becss-project-panel__permalink" href="{sub_slug}.html">Direct link</a>'
                f'</div>'
                f'<div class="becss-prose">{body_html}</div>'
                f'</section>'
            )
        return panels

    def _render_subpage_document(
        self,
        build_ctx: BuildContext,
        tpl_raw: str,
        project_record: Dict[str, Any],
        proj_slug: str,
        bindings: Dict[str, str],
        sub_pages: List[Dict[str, Any]],
        sub_item: Dict[str, Any],
        resource_links: List[Dict[str, str]],
        linked_count: int,
        has_readme: bool,
        legacy_nested: bool,
    ) -> Tuple[str, str]:
        proj_title = project_record.get("project_title") or ""
        out_rel = (
            f"projects/{proj_slug}/{sub_item['slug']}/index.html"
            if legacy_nested
            else f"projects/{proj_slug}/{sub_item['slug']}.html"
        )
        sub_prefix = _rel_prefix_for(out_rel)
        proj_home_href = "../index.html" if legacy_nested else "index.html"
        sub_body = render_project_markdown(sub_item.get("body_md") or "")
        sub_panel = (
            f'<section class="becss-project-panel" role="tabpanel" data-becss-tab-panel="sub-{escape_user_text(sub_item["slug"], quote=True)}">'
            f'<div class="becss-project-panel__head">'
            f'<h2 class="becss-project-panel__title">{escape_user_text(sub_item["title"])}</h2>'
            f'</div>'
            f'<div class="becss-prose">{sub_body}</div>'
            f'</section>'
        )
        sub_tokens = build_ctx.base_tokens(sub_prefix, project_record.get("project_sub") or "")
        sub_tokens.update(
            {
                "BREADCRUMBS": (
                    f'<a href="{sub_prefix}index.html">Home</a> / '
                    f'<a href="{sub_prefix}projects/index.html">Projects</a> / '
                    f'<a href="{proj_home_href}">{escape_user_text(proj_title)}</a> / '
                    f'<span>{escape_user_text(sub_item["title"])}</span>'
                ),
                "PROJECT_TITLE": f'{escape_user_text(proj_title)} - {escape_user_text(sub_item["title"])}',
                "PROJECT_BANNER": self._render_project_banner_header(
                    build_ctx, project_record, proj_slug, bindings, resource_links, sub_prefix
                ),
                "PROJECT_TABS": self._build_tab_bar(
                    sub_pages,
                    len(resource_links),
                    linked_count,
                    f"sub-{sub_item['slug']}",
                    legacy_nested=legacy_nested,
                    has_readme=has_readme,
                ),
                "PROJECT_TAB_PANELS": sub_panel,
            }
        )
        return out_rel, render_template(tpl_raw, sub_tokens, strict=True)

    def _render_single_project(
        self,
        build_ctx: BuildContext,
        project_record: Dict[str, Any],
        pages_by_project: Dict[str, List[Dict[str, Any]]],
    ) -> Tuple[Dict[str, str], str]:
        proj_slug = build_ctx.project_slug(project_record["record_uuid"])
        proj_title = project_record.get("project_title") or ""
        meta = parse_project_meta(project_record.get("project_spec_meta_json") or "")
        bindings = meta.get("bindings") or {}
        sub_pages = meta["sub_pages"]
        resource_links = self._collect_resource_links(project_record, meta)
        linked_pages = pages_by_project.get(project_record["record_uuid"], [])

        out_rel = f"projects/{proj_slug}/index.html"
        rel_prefix = _rel_prefix_for(out_rel)
        linked_cards = [
            render_feed_card(
                title=linked_page.get("page_title") or "",
                href=editorial_page_route(
                    linked_page.get("page_type") or "blog",
                    build_ctx.category_slug(linked_page.get("page_cat_uuid_fk")),
                    sanitize_slug(linked_page.get("page_slug")),
                    rel_prefix=rel_prefix,
                ),
                category_label=build_ctx.category_name(linked_page.get("page_cat_uuid_fk")),
                excerpt=linked_page.get("page_excerpt") or "",
                featured_asset_filename=build_ctx.asset_filename(linked_page.get("page_featured_asset_fk")),
                theme_name=build_ctx.theme_name,
                rel_prefix=rel_prefix,
                author_name=build_ctx.author_name(linked_page.get("page_author_uuid_fk")),
                timestamp_iso=effective_page_timestamp(linked_page),
            )
            for linked_page in linked_pages
        ]

        readme_panel = self._build_readme_panel(proj_slug, bindings, rel_prefix)
        has_readme = bool(readme_panel)
        panels: List[str] = [self._build_overview_panel(build_ctx, project_record, proj_slug, meta, resource_links, linked_pages, rel_prefix)]
        if readme_panel:
            panels.append(readme_panel)
        panels.extend(self._build_subpage_panels(sub_pages))
        if resource_links:
            panels.append(
                '<section class="becss-project-panel" role="tabpanel" data-becss-tab-panel="resources" hidden>'
                '<div class="becss-project-panel__head"><h2 class="becss-project-panel__title">External Resources</h2></div>'
                f'{self._render_resource_list(resource_links)}'
                '</section>'
            )
        posts_inner = (
            f'<div class="becss-grid">{"".join(linked_cards)}</div>'
            if linked_cards
            else '<p class="becss-project-empty">No linked posts yet.</p>'
        )
        panels.append(
            '<section class="becss-project-panel" role="tabpanel" data-becss-tab-panel="posts" hidden>'
            '<div class="becss-project-panel__head"><h2 class="becss-project-panel__title">Project Posts</h2></div>'
            f'{posts_inner}'
            '</section>'
        )

        tpl_name = build_ctx.slots.get("projects_slot", "scaffold_project_showcase.html")
        tpl_raw = build_ctx.load_template(tpl_name)
        tokens = build_ctx.base_tokens(rel_prefix, project_record.get("project_sub") or "")
        tokens.update(
            {
                "BREADCRUMBS": (
                    f'<a href="{rel_prefix}index.html">Home</a> / '
                    f'<a href="{rel_prefix}projects/index.html">Projects</a> / '
                    f'<span>{escape_user_text(proj_title)}</span>'
                ),
                "PROJECT_TITLE": escape_user_text(proj_title),
                "PROJECT_BANNER": self._render_project_banner_header(
                    build_ctx, project_record, proj_slug, bindings, resource_links, rel_prefix
                ),
                "PROJECT_TABS": self._build_tab_bar(
                    sub_pages,
                    len(resource_links),
                    len(linked_pages),
                    "overview",
                    legacy_nested=False,
                    has_readme=has_readme,
                ),
                "PROJECT_TAB_PANELS": "\n".join(panels),
            }
        )

        proj_outputs: Dict[str, str] = {out_rel: render_template(tpl_raw, tokens, strict=True)}
        for sub_item in sub_pages:
            flat_rel, flat_html = self._render_subpage_document(
                build_ctx, tpl_raw, project_record, proj_slug, bindings, sub_pages, sub_item,
                resource_links, len(linked_pages), has_readme, legacy_nested=False,
            )
            proj_outputs[flat_rel] = flat_html
            nested_rel, nested_html = self._render_subpage_document(
                build_ctx, tpl_raw, project_record, proj_slug, bindings, sub_pages, sub_item,
                resource_links, len(linked_pages), has_readme, legacy_nested=True,
            )
            proj_outputs[nested_rel] = nested_html

        card_img_ref = self._resolve_card_image_ref(build_ctx, project_record, proj_slug, bindings)
        card_html = render_feed_card(
            title=proj_title,
            href=f"{proj_slug}/index.html",
            category_label=build_ctx.category_name(project_record.get("project_cat_uuid_fk")),
            excerpt=project_record.get("project_sub") or "",
            featured_asset_filename=card_img_ref,
            theme_name=build_ctx.theme_name,
            rel_prefix="../",
        )
        return proj_outputs, card_html

class VideoHubRenderer:
    """Renders ExternalMedia video player pages, playlists, and /videos/index.html."""

    def render(
        self,
        build_ctx: BuildContext,
        videos: List[Dict[str, Any]],
        playlists: List[Dict[str, Any]],
    ) -> Dict[str, str]:
        outputs: Dict[str, str] = {}
        video_cards: List[str] = []
        playlist_pills = "".join(
            f'<span class="becss-pill">{escape_user_text(playlist.get("playlist_title") or "")}</span>'
            for playlist in playlists
        )

        for video_record in videos:
            video_slug = sanitize_slug(video_record.get("extmedia_slug"), fallback=sanitize_slug(video_record["record_uuid"]))
            out_rel = f"videos/{video_slug}/index.html"
            rel_prefix = _rel_prefix_for(out_rel)
            thumb_fname = build_ctx.asset_filename(video_record.get("extmedia_thumb_asset_fk"))
            embed_url = escape_user_text(sanitize_embed_url(video_record.get("extmedia_url")), quote=True)
            embed_html = (
                f'<iframe class="becss-frame" src="{embed_url}" '
                f'title="{escape_user_text(video_record.get("extmedia_title") or "")}" '
                f'sandbox="allow-scripts allow-same-origin allow-presentation" allowfullscreen></iframe>'
            )

            tokens = build_ctx.base_tokens(rel_prefix, video_record.get("extmedia_title") or "")
            escaped_video_title = escape_user_text(video_record.get("extmedia_title") or "")
            tokens.update(
                {
                    "BREADCRUMBS": (
                        f'<a href="{rel_prefix}index.html">Home</a> / '
                        f'<a href="{rel_prefix}videos/index.html">Videos</a> / '
                        f'<span>{escaped_video_title}</span>'
                    ),
                    "VIDEO_TITLE": escaped_video_title,
                    "VIDEO_EMBED_HTML": embed_html,
                    "PLAYLIST_QUEUE": "",
                }
            )
            outputs[out_rel] = render_template(build_ctx.load_template(TAXONOMY_SKELETONS["video_hub"]["page"]), tokens, strict=True)
            video_cards.append(
                render_feed_card(
                    title=video_record.get("extmedia_title") or "",
                    href=f"{video_slug}/index.html",
                    category_label=video_record.get("extmedia_duration_formatted")
                    or build_ctx.category_name(video_record.get("extmedia_cat_uuid_fk")),
                    featured_asset_filename=thumb_fname,
                    theme_name=build_ctx.theme_name,
                    rel_prefix="../",
                )
            )

        feed_tokens = build_ctx.base_tokens("../", "Video Hub")
        feed_tokens.update(
            {
                "BREADCRUMBS": '<a href="../index.html">Home</a> / <span>Videos</span>',
                "FEED_TITLE": "Videos",
                "PLAYLIST_PILLS": playlist_pills,
                "VIDEO_CARDS": "\n".join(video_cards),
            }
        )
        outputs["videos/index.html"] = render_template(build_ctx.load_template(TAXONOMY_SKELETONS["video_hub"]["feed"]), feed_tokens, strict=True)
        return outputs


class AppsRenderer:
    """Renders StandaloneApp runner pages and /apps/index.html."""

    def render(self, build_ctx: BuildContext, apps: List[Dict[str, Any]]) -> Dict[str, str]:
        outputs: Dict[str, str] = {}
        app_cards: List[str] = []

        for app_record in apps:
            app_slug = sanitize_slug(app_record.get("app_slug"), fallback=sanitize_slug(app_record["record_uuid"]))
            out_rel = f"apps/{app_slug}/index.html"
            rel_prefix = _rel_prefix_for(out_rel)
            feat_fname = build_ctx.asset_filename(app_record.get("app_featured_asset_fk"))
            entry_clean = Path(app_record.get("app_entry_file") or "index.html").name
            entry_src = f"{rel_prefix}standalone_apps/{app_slug}/{escape_user_text(entry_clean, quote=True)}"

            tokens = build_ctx.base_tokens(rel_prefix, app_record.get("app_description") or "")
            escaped_app_name = escape_user_text(app_record.get("app_name") or "")
            tokens.update(
                {
                    "BREADCRUMBS": (
                        f'<a href="{rel_prefix}index.html">Home</a> / '
                        f'<a href="{rel_prefix}apps/index.html">Apps</a> / '
                        f'<span>{escaped_app_name}</span>'
                    ),
                    "APP_NAME": escaped_app_name,
                    "APP_DESCRIPTION": escape_user_text(app_record.get("app_description") or ""),
                    "APP_ENTRY_SRC": entry_src,
                }
            )
            outputs[out_rel] = render_template(build_ctx.load_template(TAXONOMY_SKELETONS["apps"]["page"]), tokens, strict=True)
            app_cards.append(
                render_feed_card(
                    title=app_record.get("app_name") or "",
                    href=f"{app_slug}/index.html",
                    category_label="App",
                    excerpt=app_record.get("app_description") or "",
                    featured_asset_filename=feat_fname,
                    theme_name=build_ctx.theme_name,
                    rel_prefix="../",
                )
            )

        feed_tokens = build_ctx.base_tokens("../", "Standalone Apps")
        feed_tokens.update(
            {
                "BREADCRUMBS": '<a href="../index.html">Home</a> / <span>Apps</span>',
                "FEED_TITLE": "Apps",
                "APP_CARDS": "\n".join(app_cards),
            }
        )
        outputs["apps/index.html"] = render_template(build_ctx.load_template(TAXONOMY_SKELETONS["apps"]["feed"]), feed_tokens, strict=True)
        return outputs

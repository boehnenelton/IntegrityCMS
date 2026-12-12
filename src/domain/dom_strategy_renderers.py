"""
Tier 3 Domain: Polymorphic Archetype Strategy Renderers (Decomposed & Hardened).
Transforms read-only MFDB v1.40 snapshot dicts into static HTML route outputs
using allowlisted, confined BEHTML templates, sanitized URLs/HTML, and per-page rel_prefix.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import html
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import src.lib  # noqa: F401
from lib_bejson_IntegrityCMS_mtv_core import bejson_cms_resolve_confined_path

from src.domain.dom_card_renderer import render_feed_card
from src.domain.dom_security import (
    safe_int,
    sanitize_embed_url,
    sanitize_html,
    sanitize_slug,
    sanitize_url,
    validate_template_name,
)
from src.domain.dom_token_engine import render_template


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
    _template_cache: Dict[str, str] = field(default_factory=dict, repr=False)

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
            "SITE_TITLE": html.escape(self.site_title),
            "META_DESCRIPTION": html.escape(meta_description or self.site_description),
            "REL_PREFIX": rel_prefix,
            "THEME_DEFAULT": self.theme_name,
            "NAV_LINKS": self.nav_links_builder(rel_prefix),
            "SOCIAL_LINKS": self.social_links_html,
            "AD_HEADER": self.ad_builder("header", rel_prefix),
            "AD_FOOTER": self.ad_builder("footer", rel_prefix),
        }

    def asset_filename(self, asset_uuid: Optional[str]) -> Optional[str]:
        if not asset_uuid:
            return None
        asset = self.assets_by_uuid.get(asset_uuid)
        return asset.get("asset_filename") if asset else None

    def category_slug(self, cat_uuid: Optional[str]) -> str:
        if not cat_uuid:
            return "general"
        category = self.categories_by_uuid.get(cat_uuid)
        return sanitize_slug(category.get("cat_slug") if category else "", fallback="general")

    def category_name(self, cat_uuid: Optional[str]) -> str:
        if not cat_uuid:
            return "General"
        category = self.categories_by_uuid.get(cat_uuid)
        return (category.get("cat_name") or "General") if category else "General"


def _rel_prefix_for(rel_output_path: str) -> str:
    depth = len(Path(rel_output_path).parts) - 1
    return "../" * depth if depth > 0 else ""


def _render_sanitized_body(build_ctx: BuildContext, record_uuid: str) -> str:
    body_data = build_ctx.read_body(record_uuid)
    raw_body = body_data.get("body_html") or f"<p>{html.escape(body_data.get('body_markdown', ''))}</p>"
    return sanitize_html(raw_body)


class EditorialRenderer:
    """Renders PageRecord items (blog posts, pages, articles) and /blog/index.html."""

    def render(self, build_ctx: BuildContext, pages: List[Dict[str, Any]]) -> Dict[str, str]:
        outputs: Dict[str, str] = {}
        feed_cards: List[str] = []
        published = [page for page in pages if (page.get("page_status") or "published") == "published"]

        for page_record in published:
            out_rel, rendered_html, card_html = self._render_single_page(build_ctx, page_record)
            outputs[out_rel] = rendered_html
            if card_html:
                feed_cards.append(card_html)

        feed_tokens = build_ctx.base_tokens("../", "Editorial Feed")
        feed_tokens.update(
            {
                "FEED_TITLE": "Editorial Feed",
                "BREADCRUMBS": '<a href="../index.html">Home</a> / Blog',
                "FEED_CARDS": "\n".join(feed_cards),
                "PAGINATION": "",
            }
        )
        outputs["blog/index.html"] = render_template(build_ctx.load_template(TAXONOMY_SKELETONS["editorial"]["feed"]), feed_tokens, strict=True)
        return outputs

    @staticmethod
    def _render_single_page(build_ctx: BuildContext, page_record: Dict[str, Any]) -> Tuple[str, str, str]:
        page_type = (page_record.get("page_type") or "blog").strip().lower()
        cat_slug = build_ctx.category_slug(page_record.get("page_cat_uuid_fk"))
        cat_name = build_ctx.category_name(page_record.get("page_cat_uuid_fk"))
        page_slug = sanitize_slug(page_record.get("page_slug"), fallback=sanitize_slug(page_record["record_uuid"]))
        prefix_dir = "page" if page_type == "page" else "blog"
        out_rel = f"{prefix_dir}/{cat_slug}/{page_slug}/index.html"
        rel_prefix = _rel_prefix_for(out_rel)

        feat_fname = build_ctx.asset_filename(page_record.get("page_featured_asset_fk"))
        hero_html = (
            f'<img src="{rel_prefix}assets/{html.escape(feat_fname)}" alt="{html.escape(page_record.get("page_title", ""))}">'
            if feat_fname
            else ""
        )

        author = build_ctx.authors_by_uuid.get(page_record.get("page_author_uuid_fk") or "")
        byline = ""
        if author and author.get("author_display_name"):
            author_slug = sanitize_slug(author["author_display_name"], fallback=sanitize_slug(author["record_uuid"]))
            byline = f'<a href="{rel_prefix}author/{author_slug}/index.html">{html.escape(author["author_display_name"])}</a>'

        project = build_ctx.projects_by_uuid.get(page_record.get("page_project_uuid_fk") or "")
        project_strip = (
            f'<a class="becss-pill" href="{rel_prefix}projects/{sanitize_slug(project.get("project_slug"), fallback="project")}/index.html">'
            f'{html.escape(project["project_title"])}</a>'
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
        tokens.update(
            {
                "BREADCRUMBS": f'<a href="{rel_prefix}index.html">Home</a> / <a href="{rel_prefix}blog/index.html">Blog</a> / {html.escape(cat_name)}',
                "PAGE_TITLE": html.escape(page_record.get("page_title") or ""),
                "AUTHOR_BYLINE": byline,
                "HERO_MEDIA": hero_html,
                "PROJECT_STRIP": project_strip,
                "PAGE_BODY": _render_sanitized_body(build_ctx, page_record["record_uuid"]),
                "RELATED_CARDS": "",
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
        return f"v{spec_record['spec_version']} / R{spec_record.get('spec_release_ver', '310')}" if spec_record else "DOC"

    def _build_toc_html(self, build_ctx: BuildContext, published_docs: List[Dict[str, Any]]) -> tuple[str, str]:
        sidebar_links: List[str] = []
        ebook_links: List[str] = []
        for document_record in published_docs:
            category_slug = build_ctx.category_slug(document_record.get("doc_cat_uuid_fk"))
            document_slug = sanitize_slug(document_record.get("doc_slug"), fallback=sanitize_slug(document_record["record_uuid"]))
            escaped_title = html.escape(document_record.get("doc_title") or "")
            sidebar_links.append(f'<div><a href="../../../docs/{category_slug}/{document_slug}/index.html">{escaped_title}</a></div>')
            ebook_links.append(f'<div><a href="#ch-{document_slug}">{escaped_title}</a></div>')
        return "\n".join(sidebar_links), "\n".join(ebook_links)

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
        for document_record in published_docs:
            category_slug = build_ctx.category_slug(document_record.get("doc_cat_uuid_fk"))
            document_slug = sanitize_slug(document_record.get("doc_slug"), fallback=sanitize_slug(document_record["record_uuid"]))
            output_rel_path = f"docs/{category_slug}/{document_slug}/index.html"
            body_html = _render_sanitized_body(build_ctx, document_record["record_uuid"])
            escaped_title = html.escape(document_record.get("doc_title") or "")
            tokens = build_ctx.base_tokens(_rel_prefix_for(output_rel_path), document_record.get("doc_title") or "")
            tokens.update(
                {
                    "DOC_TITLE": escaped_title,
                    "SPEC_BADGE": html.escape(self._spec_badge(document_record, specs_by_doc_uuid)),
                    "DOC_SIDEBAR_TOC": sidebar_toc_html,
                    "DOC_BODY": body_html,
                }
            )
            outputs[output_rel_path] = render_template(page_template, tokens, strict=True)
            ebook_chapters.append(f'<section id="ch-{document_slug}"><h2>{escaped_title}</h2>{body_html}</section>')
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
            category_slug = build_ctx.category_slug(document_record.get("doc_cat_uuid_fk"))
            document_slug = sanitize_slug(document_record.get("doc_slug"), fallback=sanitize_slug(document_record["record_uuid"]))
            doc_href = f"{category_slug}/{document_slug}/index.html"
            escaped_title = html.escape(document_record.get("doc_title") or "")
            badge_label = html.escape(self._spec_badge(document_record, specs_by_doc_uuid))
            feed_toc_links.append(f'<div><a href="{doc_href}">{escaped_title}</a></div>')
            index_rows.append(
                f'<tr><td>{safe_int(document_record.get("doc_toc_order"), 0)}</td>'
                f'<td><a href="{doc_href}">{escaped_title}</a></td>'
                f'<td><span class="becss-pill">{badge_label}</span></td></tr>'
            )
        feed_tokens = build_ctx.base_tokens("../", "Technical Documentation Index")
        feed_tokens.update(
            {
                "FEED_TITLE": "Documentation",
                "BREADCRUMBS": '<a href="../index.html">Home</a> / Docs',
                "DOC_ACTIONS": '<a class="becss-pill is-active" href="ebook/index.html">Consolidated E-Book</a>',
                "DOC_SIDEBAR_TOC": "\n".join(feed_toc_links) or "<div>No documents published yet.</div>",
                "DOC_INDEX_ROWS": "\n".join(index_rows) or '<tr><td colspan="3">No documents published yet.</td></tr>',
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
                "BOOK_TITLE": html.escape(f"{build_ctx.site_title} Documentation Compendium"),
                "LEADER_TOC": ebook_toc_html,
                "ALL_CHAPTERS_HTML": ebook_chapters_html,
            }
        )
        return render_template(
            build_ctx.load_template("scaffold_consolidated_ebook.html"), ebook_tokens, strict=True
        )


class PortfolioRenderer:
    """Renders ProjectShowcase detail pages and /projects/index.html."""

    def render(
        self,
        build_ctx: BuildContext,
        projects: List[Dict[str, Any]],
        pages_by_project: Dict[str, List[Dict[str, Any]]],
    ) -> Dict[str, str]:
        outputs: Dict[str, str] = {}
        project_cards: List[str] = []

        for project_record in projects:
            out_rel, rendered_html, card_html = self._render_single_project(build_ctx, project_record, pages_by_project)
            outputs[out_rel] = rendered_html
            project_cards.append(card_html)

        feed_tokens = build_ctx.base_tokens("../", "Projects Showcase")
        feed_tokens.update({"FEED_TITLE": "Projects", "PROJECT_CARDS": "\n".join(project_cards)})
        outputs["projects/index.html"] = render_template(
            build_ctx.load_template(TAXONOMY_SKELETONS["portfolio"]["feed"]), feed_tokens, strict=True
        )
        return outputs

    @staticmethod
    def _render_github_meta_pills(meta_json: str) -> str:
        if not meta_json:
            return ""
        try:
            meta = json.loads(meta_json)
        except (json.JSONDecodeError, TypeError):
            return ""
        if not isinstance(meta, dict) or not meta:
            return ""
        pills = [f'<span class="becss-pill">{html.escape(str(key))}: {html.escape(str(val))}</span>' for key, val in meta.items()]
        return f'<div class="becss-pills">{"".join(pills)}</div>'

    def _render_single_project(
        self,
        build_ctx: BuildContext,
        project_record: Dict[str, Any],
        pages_by_project: Dict[str, List[Dict[str, Any]]],
    ) -> Tuple[str, str, str]:
        proj_slug = sanitize_slug(project_record.get("project_slug"), fallback=sanitize_slug(project_record["record_uuid"]))
        out_rel = f"projects/{proj_slug}/index.html"
        rel_prefix = _rel_prefix_for(out_rel)
        feat_fname = build_ctx.asset_filename(project_record.get("project_featured_asset_fk"))
        hero_html = (
            f'<img src="{rel_prefix}assets/{html.escape(feat_fname)}" alt="{html.escape(project_record.get("project_title", ""))}">'
            if feat_fname
            else ""
        )
        stack_pills = "".join(
            f'<span class="becss-pill">{html.escape(token.strip())}</span>'
            for token in (project_record.get("project_tech_stack") or "").split(",")
            if token.strip()
        )
        spec_rows = [
            f'<tr><th>Era</th><td>{html.escape(project_record.get("project_era") or "105")}</td></tr>',
            f'<tr><th>Summary</th><td>{html.escape(project_record.get("project_sub") or "")}</td></tr>',
        ]
        if project_record.get("project_github_url"):
            safe_gh = html.escape(sanitize_url(project_record["project_github_url"], allow_relative=False, default="#"), quote=True)
            spec_rows.append(f'<tr><th>Repository</th><td><a href="{safe_gh}">{safe_gh}</a></td></tr>')
        if project_record.get("project_demo_url"):
            safe_demo = html.escape(sanitize_url(project_record["project_demo_url"], allow_relative=False, default="#"), quote=True)
            spec_rows.append(f'<tr><th>Demo</th><td><a href="{safe_demo}">{safe_demo}</a></td></tr>')

        linked_cards = [
            render_feed_card(
                title=linked_page.get("page_title") or "",
                href=f"{rel_prefix}blog/{build_ctx.category_slug(linked_page.get('page_cat_uuid_fk'))}/{sanitize_slug(linked_page.get('page_slug'))}/index.html",
                category_label=build_ctx.category_name(linked_page.get("page_cat_uuid_fk")),
                excerpt=linked_page.get("page_excerpt") or "",
                featured_asset_filename=build_ctx.asset_filename(linked_page.get("page_featured_asset_fk")),
                theme_name=build_ctx.theme_name,
                rel_prefix=rel_prefix,
            )
            for linked_page in pages_by_project.get(project_record["record_uuid"], [])
        ]

        tokens = build_ctx.base_tokens(rel_prefix, project_record.get("project_sub") or "")
        tokens.update(
            {
                "PROJECT_TITLE": html.escape(project_record.get("project_title") or ""),
                "HERO_MEDIA": hero_html,
                "TECH_STACK_PILLS": stack_pills,
                "GITHUB_STATS_CARD": self._render_github_meta_pills(project_record.get("project_spec_meta_json") or ""),
                "SPEC_ROWS": "\n".join(spec_rows),
                "LINKED_POSTS_GRID": "\n".join(linked_cards),
            }
        )
        tpl_name = build_ctx.slots.get("projects_slot", "scaffold_project_showcase.html")
        rendered_html = render_template(build_ctx.load_template(tpl_name), tokens, strict=True)
        card_html = render_feed_card(
            title=project_record.get("project_title") or "",
            href=f"{proj_slug}/index.html",
            category_label=build_ctx.category_name(project_record.get("project_cat_uuid_fk")),
            excerpt=project_record.get("project_sub") or "",
            featured_asset_filename=feat_fname,
            theme_name=build_ctx.theme_name,
            rel_prefix="../",
        )
        return out_rel, rendered_html, card_html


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
            f'<span class="becss-pill">{html.escape(playlist.get("playlist_title") or "")}</span>'
            for playlist in playlists
        )

        for video_record in videos:
            video_slug = sanitize_slug(video_record.get("extmedia_slug"), fallback=sanitize_slug(video_record["record_uuid"]))
            out_rel = f"videos/{video_slug}/index.html"
            rel_prefix = _rel_prefix_for(out_rel)
            thumb_fname = build_ctx.asset_filename(video_record.get("extmedia_thumb_asset_fk"))
            embed_url = html.escape(sanitize_embed_url(video_record.get("extmedia_url")), quote=True)
            embed_html = (
                f'<iframe class="becss-frame" src="{embed_url}" '
                f'title="{html.escape(video_record.get("extmedia_title") or "")}" '
                f'sandbox="allow-scripts allow-same-origin allow-presentation" allowfullscreen></iframe>'
            )

            tokens = build_ctx.base_tokens(rel_prefix, video_record.get("extmedia_title") or "")
            tokens.update(
                {
                    "VIDEO_TITLE": html.escape(video_record.get("extmedia_title") or ""),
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
        feed_tokens.update({"FEED_TITLE": "Videos", "PLAYLIST_PILLS": playlist_pills, "VIDEO_CARDS": "\n".join(video_cards)})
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
            entry_src = f"{rel_prefix}standalone_apps/{app_slug}/{html.escape(entry_clean, quote=True)}"

            tokens = build_ctx.base_tokens(rel_prefix, app_record.get("app_description") or "")
            tokens.update(
                {
                    "APP_NAME": html.escape(app_record.get("app_name") or ""),
                    "APP_DESCRIPTION": html.escape(app_record.get("app_description") or ""),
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
        feed_tokens.update({"FEED_TITLE": "Apps", "APP_CARDS": "\n".join(app_cards)})
        outputs["apps/index.html"] = render_template(build_ctx.load_template(TAXONOMY_SKELETONS["apps"]["feed"]), feed_tokens, strict=True)
        return outputs

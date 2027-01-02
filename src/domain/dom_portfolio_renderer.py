# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 3 Domain: Portfolio & Project Hub Strategy Renderer (Extracted from dom_strategy_renderers.py).
Compiles ProjectShowcase hubs, project sub-pages, per-project galleries, resource tabs,
linked editorial feeds, and GitHub/clone repository widgets into static HTML outputs.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

from src.domain.dom_card_renderer import render_feed_card
from src.domain.dom_gallery import is_icon_or_brand_imagery, render_project_album_carousel_html, resolve_asset_public_src
from src.domain.dom_projects import (
    is_project_published,
    parse_project_meta,
    render_clone_repo_bar,
    render_github_repo_widget,
    render_project_bulletin_feed,
    render_project_markdown,
)
from src.domain.dom_routes import document_route, editorial_page_route, project_media_route
from src.domain.dom_render_context import (
    BuildContext,
    TAXONOMY_SKELETONS,
    rel_prefix_for,
)
from src.domain.dom_security import (
    escape_user_text,
    is_published_status,
    sanitize_embed_url,
    sanitize_slug,
    sanitize_url,
)
from src.domain.dom_token_engine import render_template
from src.domain.dom_videos import (
    render_editorial_featured_video_html,
    render_media_asset_featured_video_html,
)
from src.infra.inf_time import (
    effective_page_timestamp,
    format_pacific_display_date,
)
from src.infra.inf_schema_fields import FIELDS


class PortfolioRenderer:
    """Renders ProjectShowcase mini-sites (persistent banner + links + top subtabs, flat <sub_slug>.html pages) and
    /projects/index.html.
    """

    def render(
        self,
        build_ctx: BuildContext,
        projects: List[Dict[str, Any]],
        pages_by_project: Dict[str, List[Dict[str, Any]]],
        bulletins_by_project: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    ) -> Dict[str, str]:
        """Render PortfolioRenderer."""
        outputs: Dict[str, str] = {}
        project_cards: List[str] = []
        proj_bulletins_map = bulletins_by_project or {}

        for project_record in projects:
            if not is_project_published(project_record):
                continue
            proj_outputs, card_html = self._render_single_project(
                build_ctx,
                project_record,
                pages_by_project,
                proj_bulletins_map.get(project_record[FIELDS.RECORD_UUID], []),
            )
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
        """Perform project media src on PortfolioRenderer."""
        return escape_user_text(project_media_route(proj_slug, filename, rel_prefix=rel_prefix), quote=True)

    @staticmethod
    def _resolve_card_image_ref(
        build_ctx: BuildContext,
        project_record: Dict[str, Any],
        proj_slug: str,
        bindings: Dict[str, str],
    ) -> Optional[str]:
        """Resolve card image ref."""
        for slot_key in ("project_banner", "project_page_header", "project_logo", "project_icon"):
            fname = bindings.get(slot_key)
            if fname:
                return project_media_route(proj_slug, fname)
        return build_ctx.asset_filename(project_record.get(FIELDS.PROJECT_FEATURED_ASSET_FK))

    @staticmethod
    def _render_github_meta_pills(stats: Dict[str, Any]) -> str:
        """Render github meta pills."""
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
        """Collect resource links."""
        links: List[Dict[str, str]] = []
        seen: Set[str] = set()
        bindings = meta.get("bindings") or {}
        candidates = [
            ("Project Link", bindings.get("project_link") or ""),
            ("Project Page", bindings.get("project_page_link") or ""),
            ("Repository", bindings.get("project_repo") or project_record.get(FIELDS.PROJECT_GITHUB_URL) or ""),
            ("Live Demo", project_record.get(FIELDS.PROJECT_DEMO_URL) or ""),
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
        """Render resource list."""
        if not links:
            return '<p class="becss-project-empty">No external resources linked yet.</p>'
        items = []
        for link_item in links:
            safe_href = escape_user_text(link_item["url"], quote=True)
            safe_label = escape_user_text(link_item["label"])
            items.append(
                f'<li class="becss-resource-item">'
                f'<a class="becss-resource-item__link" href="{safe_href}" target="_blank" rel="noopener noreferrer">'
                f'{safe_label}</a>'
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
        """Build tab bar."""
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
        """Render banner links strip."""
        pills: List[str] = []
        for item in resource_links:
            esc_href = escape_user_text(item["url"], quote=True)
            esc_label = escape_user_text(item["label"])
            pills.append(
                f'<a class="becss-project-link-pill" href="{esc_href}" target="_blank" rel="noopener noreferrer">'
                f'{esc_label}</a>'
            )
        rel_page_link = sanitize_url(bindings.get("project_page_link") or "", allow_relative=True, default="")
        if rel_page_link and not rel_page_link.lower().startswith(("http://", "https://")):
            esc_rel = escape_user_text(rel_page_link, quote=True)
            pills.append(f'<a class="becss-project-link-pill" href="{esc_rel}">Project Page</a>')
        doc_fk = bindings.get("project_doc_uuid_fk") or ""
        doc_rec = build_ctx.documents_by_uuid.get(doc_fk) if doc_fk else None
        if doc_rec and (doc_rec.get(FIELDS.DOC_STATUS) or "published") == "published":
            doc_cat = build_ctx.category_slug(doc_rec.get(FIELDS.DOC_CAT_UUID_FK), default_slug="general")
            doc_slug = sanitize_slug(doc_rec.get(FIELDS.DOC_SLUG), fallback=sanitize_slug(doc_rec[FIELDS.RECORD_UUID]))
            doc_href = escape_user_text(document_route(doc_cat, doc_slug, rel_prefix=rel_prefix), quote=True)
            doc_title = escape_user_text(doc_rec.get(FIELDS.DOC_TITLE) or "Documentation")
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
        """Render project banner header."""
        proj_title = escape_user_text(project_record.get(FIELDS.PROJECT_TITLE) or "")
        media_html = ""
        header_file = bindings.get("project_page_header") or bindings.get("project_banner")
        if header_file:
            media_html = (
                '<div class="becss-project-banner__media">'
                f'<img src="{self._project_media_src(rel_prefix, proj_slug, header_file)}" '
                f'alt="{proj_title}"></div>'
            )
        else:
            feat_fname = build_ctx.asset_filename(project_record.get(FIELDS.PROJECT_FEATURED_ASSET_FK))
            if feat_fname:
                raw_feat = str(feat_fname).strip()
                banner_src = (
                    sanitize_url(raw_feat, allow_relative=False, default="")
                    if raw_feat.lower().startswith(("https://", "http://"))
                    else f"{rel_prefix}assets/{raw_feat}"
                )
                if banner_src:
                    media_html = (
                        '<div class="becss-project-banner__media">'
                        f'<img src="{escape_user_text(banner_src, quote=True)}" '
                        f'alt="{proj_title}"></div>'
                    )

        brand_imgs: List[str] = []
        for slot_key, alt_suffix in (("project_icon", "icon"), ("project_logo", "logo")):
            bound_file = bindings.get(slot_key)
            if bound_file:
                brand_imgs.append(
                    '<img class="becss-project-brand__img" '
                    f'src="{self._project_media_src(rel_prefix, proj_slug, bound_file)}" '
                    f'alt="{proj_title} {alt_suffix}" loading="lazy">'
                )
        ver_val = bindings.get("project_version") or ""
        ver_badge = f'<span class="becss-pill">{escape_user_text(ver_val)}</span>' if ver_val else ""
        sub_val = str(project_record.get(FIELDS.PROJECT_SUB) or "").strip()
        sub_html = f'<p class="becss-project-banner__sub">{escape_user_text(sub_val)}</p>' if sub_val else ""
        links_strip = self._render_banner_links_strip(build_ctx, bindings, resource_links, rel_prefix)
        repo_url = bindings.get("project_repo") or project_record.get(FIELDS.PROJECT_GITHUB_URL) or ""
        clone_bar_html = render_clone_repo_bar(repo_url)
        return (
            '<header class="becss-project-banner">'
            f'{media_html}'
            f'<div class="becss-project-banner__identity">{"".join(brand_imgs)}'
            f'<h1 class="becss-project-banner__title">{proj_title}</h1>{ver_badge}</div>'
            f'{sub_html}{links_strip}{clone_bar_html}'
            '</header>'
        )

    @staticmethod
    def _render_optional_binding_rows(
        build_ctx: BuildContext,
        project_record: Dict[str, Any],
        bindings: Dict[str, str],
        rel_prefix: str,
    ) -> List[str]:
        """Render optional binding rows."""
        rows: List[str] = [
            f'<tr><th>Era</th><td>{escape_user_text(project_record.get(FIELDS.PROJECT_ERA) or "105")}</td></tr>',
            f'<tr><th>Summary</th><td>{escape_user_text(project_record.get(FIELDS.PROJECT_SUB) or "")}</td></tr>',
        ]
        if bindings.get("project_version"):
            ver_txt = escape_user_text(bindings["project_version"])
            rows.append(f"<tr><th>Version</th><td><code>{ver_txt}</code></td></tr>")
        if bindings.get("project_path"):
            path_txt = escape_user_text(bindings["project_path"])
            rows.append(f"<tr><th>Project Path</th><td><code>{path_txt}</code></td></tr>")
        repo_url = bindings.get("project_repo") or project_record.get(FIELDS.PROJECT_GITHUB_URL) or ""
        link_pairs = [
            ("Repository", repo_url, False),
            ("Project Link", bindings.get("project_link") or "", False),
            ("Project Page", bindings.get("project_page_link") or "", True),
            ("Demo", project_record.get(FIELDS.PROJECT_DEMO_URL) or "", False),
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
        doc_links_html = PortfolioRenderer._render_bound_doc_links(
            build_ctx,
            bindings,
            project_record.get(FIELDS.RECORD_UUID) or "",
            rel_prefix,
        )
        if doc_links_html:
            rows.append(f'<tr><th>CMS Documentation</th><td>{", ".join(doc_links_html)}</td></tr>')
        return rows

    @staticmethod
    def _render_bound_doc_links(
        build_ctx: BuildContext,
        bindings: Dict[str, str],
        proj_uuid: str,
        rel_prefix: str,
    ) -> List[str]:
        """Render bound doc links."""
        candidate_docs: List[Dict[str, Any]] = []
        doc_fk = bindings.get("project_doc_uuid_fk") or ""
        if doc_fk and doc_fk in build_ctx.documents_by_uuid:
            candidate_docs.append(build_ctx.documents_by_uuid[doc_fk])
        candidate_docs.extend(
            doc_item
            for doc_item in build_ctx.documents_by_uuid.values()
            if doc_item.get(FIELDS.DOC_PROJECT_UUID_FK) == proj_uuid
        )
        seen_doc_uuids: Set[str] = set()
        doc_links_html: List[str] = []
        for doc_rec in candidate_docs:
            doc_id = doc_rec.get(FIELDS.RECORD_UUID) or ""
            if doc_id in seen_doc_uuids or not is_published_status(doc_rec.get(FIELDS.DOC_STATUS)):
                continue
            seen_doc_uuids.add(doc_id)
            doc_cat = build_ctx.category_slug(doc_rec.get(FIELDS.DOC_CAT_UUID_FK), default_slug="general")
            doc_slug = sanitize_slug(doc_rec.get(FIELDS.DOC_SLUG), fallback=sanitize_slug(doc_id))
            doc_href = escape_user_text(document_route(doc_cat, doc_slug, rel_prefix=rel_prefix), quote=True)
            doc_title = escape_user_text(doc_rec.get(FIELDS.DOC_TITLE) or "Documentation")
            doc_links_html.append(f'<a href="{doc_href}">{doc_title}</a>')
        return doc_links_html

    @staticmethod
    def _render_project_video_block(bindings: Dict[str, str], proj_title: str, extra_hosts: str = "") -> str:
        """Render project video block."""
        video_url = bindings.get("project_video_url") or ""
        if not video_url:
            return ""
        embed_url = sanitize_embed_url(video_url, default="", extra_hosts=extra_hosts)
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
            f'<p><a class="becss-inline-link" href="{safe_link}" target="_blank" rel="noopener noreferrer">'
            f'{safe_link}</a></p>'
            '</section>'
        )

    @staticmethod
    def _render_bound_bulletins_section(bound_bulletins: List[Dict[str, Any]], rel_prefix: str) -> str:
        """Render bound bulletins section."""
        published_items = [item for item in bound_bulletins if is_published_status(item.get(FIELDS.BULLETIN_STATUS))]
        if not published_items:
            return ""
        rows = []
        for item in published_items[:10]:
            bulletin_title = escape_user_text(item.get(FIELDS.BULLETIN_TITLE) or "Update")
            bulletin_body = escape_user_text(item.get(FIELDS.BULLETIN_BODY) or "")
            bulletin_date = (
                format_pacific_display_date(
                    item.get(FIELDS.BULLETIN_UPDATED_AT) or item.get(FIELDS.BULLETIN_CREATED_AT) or ""
                )
            )
            date_tag = f' <span class="becss-badge">{escape_user_text(bulletin_date)}</span>' if bulletin_date else ""
            rows.append(f'<li><strong>{bulletin_title}</strong>{date_tag}: {bulletin_body}</li>')
        return (
            '<section class="becss-project-resources" aria-label="Project Bulletins">'
            f'<h2>Project Bulletins</h2><ul>{"".join(rows)}</ul>'
            f'<p><a class="becss-inline-link" href="{rel_prefix}bulletins/index.html">All Bulletins</a></p>'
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
        bound_bulletins: Optional[List[Dict[str, Any]]] = None,
    ) -> str:
        """Build overview panel."""
        bindings = meta.get("bindings") or {}
        stack_pills = "".join(
            f'<span class="becss-pill">{escape_user_text(token.strip())}</span>'
            for token in (project_record.get(FIELDS.PROJECT_TECH_STACK) or "").split(",")
            if token.strip()
        )
        pills_block = f'<div class="becss-pills">{stack_pills}</div>' if stack_pills else ""
        stats_block = self._render_github_meta_pills(meta.get("stats") or {})
        spec_rows = self._render_optional_binding_rows(build_ctx, project_record, bindings, rel_prefix)
        sep_file = bindings.get("project_sep_image")
        sep_html = (
            f'<div class="becss-project-sep"><img src="{self._project_media_src(rel_prefix, proj_slug, sep_file)}" '
            'alt="" loading="lazy"></div>'
            if sep_file
            else ""
        )
        video_html = self._render_project_video_block(
            bindings,
            project_record.get(FIELDS.PROJECT_TITLE) or "Project",
            extra_hosts=str(build_ctx.site_config.get("video_embed_hosts", ""))
        )
        overview_html = render_project_markdown(meta.get("overview_md") or "")
        overview_prose = f'<div class="becss-prose">{overview_html}</div>' if overview_html else ""
        resources_preview = (
            '<section class="becss-project-resources"><h2>External Resources</h2>'
            f'{self._render_resource_list(resource_links)}</section>'
            if resource_links
            else ""
        )
        repo_url = bindings.get("project_repo") or project_record.get(FIELDS.PROJECT_GITHUB_URL) or ""
        gh_widget_html = render_github_repo_widget(repo_url, meta.get("stats") or {})
        proj_bulletins_html = (
            render_project_bulletin_feed(
                linked_pages,
                build_ctx,
                rel_prefix=rel_prefix,
                heading=f"{project_record.get(FIELDS.PROJECT_TITLE) or 'Project'} Updates",
                limit=10,
                slot_id=f"project_bulletins_{proj_slug}",
                archive_href="#tab-posts",
                archive_label=f"All Posts ({len(linked_pages)})",
            )
            if linked_pages
            else ""
        )
        bound_bulletins_html = self._render_bound_bulletins_section(bound_bulletins or [], rel_prefix)
        return (
            '<section class="becss-project-panel" role="tabpanel" data-becss-tab-panel="overview">'
            f'{pills_block}{stats_block}{gh_widget_html}{proj_bulletins_html}{bound_bulletins_html}'
            f'<div class="becss-table-wrap"><table class="becss-spec-table"><tbody>{"".join(spec_rows)}</tbody>'
            '</table></div>'
            f'{sep_html}'
            f'{overview_prose}'
            f'{video_html}'
            f'{self._build_project_linked_videos_html(build_ctx, project_record[FIELDS.RECORD_UUID], rel_prefix)}'
            f'{self._build_project_linked_images_html(build_ctx, project_record, rel_prefix)}'
            f'{resources_preview}'
            '</section>'
        )

    @staticmethod
    def _is_project_video_asset(asset_rec: Dict[str, Any], project_uuid: str) -> bool:
        """Return whether project video asset."""
        return (
            str(asset_rec.get(FIELDS.ASSET_ASSOC_ENTITY) or "") == "ProjectShowcase"
            and str(asset_rec.get(FIELDS.ASSET_ASSOC_UUID) or "") == project_uuid
            and str(asset_rec.get(FIELDS.ASSET_MEDIA_TYPE) or "").strip().lower() in ("youtube", "video", "embed")
        )

    @staticmethod
    def _build_project_linked_videos_html(build_ctx: BuildContext, project_uuid: str, rel_prefix: str) -> str:
        """Render non-private Video Hub videos linked to this project and project-owned video MediaAssets."""
        blocks: List[str] = []
        seen_urls: Set[str] = set()
        extra_hosts = str(build_ctx.site_config.get("video_embed_hosts", ""))
        for entry in build_ctx.videos_by_slug.values():
            if str((entry.get("meta") or {}).get(FIELDS.PROJECT_UUID) or "") == project_uuid:
                entry_url = str((entry.get("record") or {}).get(FIELDS.EXTMEDIA_URL) or "").strip()
                seen_urls.add(entry_url)
                blocks.append(render_editorial_featured_video_html(entry, rel_prefix, extra_embed_hosts=extra_hosts))
        for asset_rec in build_ctx.assets_by_uuid.values():
            if not PortfolioRenderer._is_project_video_asset(asset_rec, project_uuid):
                continue
            asset_url = str(asset_rec.get(FIELDS.ASSET_FILENAME) or "").strip()
            if asset_url and (asset_url in seen_urls or asset_url in build_ctx.private_video_urls):
                continue
            seen_urls.add(asset_url)
            blocks.append(render_media_asset_featured_video_html(asset_rec, rel_prefix, extra_embed_hosts=extra_hosts))
        cleaned = [blk for blk in blocks if blk]
        if not cleaned:
            return ""
        return '<div class="becss-project-videos"><h3>Project Videos</h3>' + "".join(cleaned) + "</div>"

    @staticmethod
    def _is_project_image_asset(asset_rec: Dict[str, Any], project_uuid: str) -> bool:
        """Return whether project image asset (excluding icon/logo/branding imagery)."""
        if is_icon_or_brand_imagery(asset_rec):
            return False
        return (
            str(asset_rec.get(FIELDS.ASSET_ASSOC_ENTITY) or "") == "ProjectShowcase"
            and str(asset_rec.get(FIELDS.ASSET_ASSOC_UUID) or "") == project_uuid
            and str(asset_rec.get(FIELDS.ASSET_MEDIA_TYPE) or "").strip().lower() in ("image", "gif")
        )

    @staticmethod
    def _project_asset_sort_key(asset_rec: Dict[str, Any]) -> Tuple[int, str, str]:
        """Sort project album images deterministically ahead of loose linked assets."""
        fname = str(asset_rec.get(FIELDS.ASSET_FILENAME) or "")
        return (0 if "/album/" in fname else 1, str(asset_rec.get(FIELDS.ASSET_UPLOADED_AT) or ""), fname)

    @staticmethod
    def _build_project_linked_images_html(
        build_ctx: BuildContext,
        project_record: Dict[str, Any],
        rel_prefix: str,
    ) -> str:
        """Render non-private project album and linked image MediaAssets as an interactive carousel."""
        project_uuid = str(project_record.get(FIELDS.RECORD_UUID) or "")
        featured_uuid = str(project_record.get(FIELDS.PROJECT_FEATURED_ASSET_FK) or "")
        slides: List[Dict[str, str]] = []
        seen_srcs: Set[str] = set()
        ordered_assets = sorted(build_ctx.assets_by_uuid.values(), key=PortfolioRenderer._project_asset_sort_key)
        for asset_rec in ordered_assets:
            asset_uuid = str(asset_rec.get(FIELDS.RECORD_UUID) or "")
            if asset_uuid == featured_uuid or asset_uuid in build_ctx.private_gallery_asset_uuids:
                continue
            if not PortfolioRenderer._is_project_image_asset(asset_rec, project_uuid):
                continue
            raw_fname = str(asset_rec.get(FIELDS.ASSET_FILENAME) or "").strip()
            img_src = resolve_asset_public_src(raw_fname, rel_prefix) if raw_fname else ""
            if not img_src or img_src in seen_srcs:
                continue
            seen_srcs.add(img_src)
            caption = str(
                asset_rec.get(FIELDS.ASSET_CAPTION)
                or asset_rec.get("asset_alt_text")
                or asset_rec.get(FIELDS.ASSET_ORIGINAL_NAME)
                or raw_fname
                or "Project image"
            )
            slides.append({"src": img_src, "alt": caption, "caption": caption})
        if not slides:
            return ""
        return render_project_album_carousel_html(slides, heading="Project Gallery")

    def _build_readme_panel(self, proj_slug: str, bindings: Dict[str, str], rel_prefix: str) -> str:
        """Build readme panel."""
        readme_md = bindings.get("project_readme_md") or ""
        if not readme_md.strip():
            return ""
        readme_html = render_project_markdown(readme_md)
        readme_file = bindings.get("project_readme_file") or ""
        dl_html = (
            f'<p><a class="becss-inline-link" href="{self._project_media_src(rel_prefix, proj_slug, readme_file)}" '
            'download>'
            f'Download {escape_user_text(readme_file)}</a></p>'
            if readme_file
            else ""
        )
        return (
            '<section id="tab-readme" class="becss-project-panel" role="tabpanel" data-becss-tab-panel="readme" hidden>'
            '<div class="becss-project-panel__head"><h2 class="becss-project-panel__title">README</h2></div>'
            f'{dl_html}<div class="becss-prose">{readme_html}</div>'
            '</section>'
        )

    @staticmethod
    def _build_subpage_panels(sub_pages: List[Dict[str, Any]]) -> List[str]:
        """Build subpage panels."""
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
        """Render subpage document."""
        proj_title = project_record.get(FIELDS.PROJECT_TITLE) or ""
        out_rel = (
            f"projects/{proj_slug}/{sub_item['slug']}/index.html"
            if legacy_nested
            else f"projects/{proj_slug}/{sub_item['slug']}.html"
        )
        sub_prefix = rel_prefix_for(out_rel)
        proj_home_href = "../index.html" if legacy_nested else "index.html"
        sub_body = render_project_markdown(sub_item.get("body_md") or "")
        sub_panel = (
            '<section class="becss-project-panel" '
            f'role="tabpanel" data-becss-tab-panel="sub-{escape_user_text(sub_item["slug"], quote=True)}">'
            f'<div class="becss-project-panel__head">'
            f'<h2 class="becss-project-panel__title">{escape_user_text(sub_item["title"])}</h2>'
            f'</div>'
            f'<div class="becss-prose">{sub_body}</div>'
            f'</section>'
        )
        sub_tokens = build_ctx.base_tokens(sub_prefix, project_record.get(FIELDS.PROJECT_SUB) or "")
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

    def _build_project_panels(
        self,
        build_ctx: BuildContext,
        project_record: Dict[str, Any],
        proj_slug: str,
        meta: Dict[str, Any],
        bindings: Dict[str, Any],
        sub_pages: List[Dict[str, Any]],
        resource_links: List[Dict[str, str]],
        linked_pages: List[Dict[str, Any]],
        rel_prefix: str,
        bound_bulletins: Optional[List[Dict[str, Any]]] = None,
    ) -> Tuple[List[str], bool]:
        """Build the tabbed project panels list and return (panels, has_readme)."""
        linked_cards = [
            render_feed_card(
                title=linked_page.get(FIELDS.PAGE_TITLE) or "",
                href=editorial_page_route(
                    linked_page.get(FIELDS.PAGE_TYPE) or "blog",
                    build_ctx.category_slug(linked_page.get(FIELDS.PAGE_CAT_UUID_FK)),
                    sanitize_slug(linked_page.get(FIELDS.PAGE_SLUG)),
                    rel_prefix=rel_prefix,
                ),
                category_label=build_ctx.category_name(linked_page.get(FIELDS.PAGE_CAT_UUID_FK)),
                excerpt=linked_page.get(FIELDS.PAGE_EXCERPT) or "",
                featured_asset_filename=build_ctx.asset_filename(linked_page.get(FIELDS.PAGE_FEATURED_ASSET_FK)),
                theme_name=build_ctx.theme_name,
                rel_prefix=rel_prefix,
                author_name=build_ctx.author_name(linked_page.get(FIELDS.PAGE_AUTHOR_UUID_FK)),
                timestamp_iso=effective_page_timestamp(linked_page),
            )
            for linked_page in linked_pages
        ]
        readme_panel = self._build_readme_panel(proj_slug, bindings, rel_prefix)
        panels: List[str] = [
            self._build_overview_panel(
                build_ctx,
                project_record,
                proj_slug,
                meta,
                resource_links,
                linked_pages,
                rel_prefix,
                bound_bulletins=bound_bulletins,
            )
        ]
        if readme_panel:
            panels.append(readme_panel)
        panels.extend(self._build_subpage_panels(sub_pages))
        if resource_links:
            panels.append(
                '<section id="tab-resources" class="becss-project-panel" role="tabpanel"'
                ' data-becss-tab-panel="resources" hidden>'
                '<div class="becss-project-panel__head">'
                '<h2 class="becss-project-panel__title">External Resources</h2></div>'
                f"{self._render_resource_list(resource_links)}</section>"
            )
        posts_inner = (
            f'<div class="becss-grid">{"".join(linked_cards)}</div>'
            if linked_cards
            else '<p class="becss-project-empty">No linked posts yet.</p>'
        )
        panels.append(
            '<section id="tab-posts" class="becss-project-panel" role="tabpanel"'
            ' data-becss-tab-panel="posts" hidden>'
            '<div class="becss-project-panel__head">'
            '<h2 class="becss-project-panel__title">Project Posts</h2></div>'
            f"{posts_inner}</section>"
        )
        return panels, bool(readme_panel)

    def _render_single_project(
        self,
        build_ctx: BuildContext,
        project_record: Dict[str, Any],
        pages_by_project: Dict[str, List[Dict[str, Any]]],
        bound_bulletins: Optional[List[Dict[str, Any]]] = None,
    ) -> Tuple[Dict[str, str], str]:
        """Render single project."""
        proj_slug = build_ctx.project_slug(project_record[FIELDS.RECORD_UUID])
        proj_title = project_record.get(FIELDS.PROJECT_TITLE) or ""
        meta = parse_project_meta(project_record.get(FIELDS.PROJECT_SPEC_META_JSON) or "")
        bindings = meta.get("bindings") or {}
        sub_pages = meta["sub_pages"]
        resource_links = self._collect_resource_links(project_record, meta)
        linked_pages = pages_by_project.get(project_record[FIELDS.RECORD_UUID], [])

        out_rel = f"projects/{proj_slug}/index.html"
        rel_prefix = rel_prefix_for(out_rel)
        panels, has_readme = self._build_project_panels(
            build_ctx,
            project_record,
            proj_slug,
            meta,
            bindings,
            sub_pages,
            resource_links,
            linked_pages,
            rel_prefix,
            bound_bulletins=bound_bulletins,
        )

        tpl_name = build_ctx.slots.get("projects_slot", "scaffold_project_showcase.html")
        tpl_raw = build_ctx.load_template(tpl_name)
        tokens = build_ctx.base_tokens(rel_prefix, project_record.get(FIELDS.PROJECT_SUB) or "")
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
            title=proj_title, href=f"{proj_slug}/index.html",
            category_label=build_ctx.category_name(project_record.get(FIELDS.PROJECT_CAT_UUID_FK)),
            excerpt=project_record.get(FIELDS.PROJECT_SUB) or "", featured_asset_filename=card_img_ref,
            theme_name=build_ctx.theme_name, rel_prefix="../",
        )
        return proj_outputs, card_html


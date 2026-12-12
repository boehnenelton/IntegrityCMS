"""
Tier 4 Service: Deterministic 8-Stage Static Site Builder (Decomposed & Hardened).
Each build stage is an isolated method keeping cyclomatic complexity low and readable.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations


import html
import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

import src.lib  # noqa: F401
from scaffold_fluff_linter import audit_template

from src.domain.dom_card_renderer import default_backdrop_filename, render_feed_card
from src.domain.dom_security import sanitize_theme_pack, safe_int, sanitize_slug, sanitize_url
from src.domain.dom_seo_generator import (
    generate_json_feed,
    generate_robots_txt,
    generate_rss_xml,
    generate_sitemap_xml,
)
from src.domain.dom_strategy_renderers import (
    AppsRenderer,
    BuildContext,
    TAXONOMY_SKELETONS,
    DocumentRenderer,
    EditorialRenderer,
    PortfolioRenderer,
    VideoHubRenderer,
)
from src.domain.dom_theme_engine import compose_theme_css, normalize_theme
from src.domain.dom_token_engine import find_unreplaced_tokens, render_template
from src.infra.inf_db_105 import DB105Gateway
from src.infra.inf_paths import CMSPaths
from src.services.svc_lifecycle import (
    acquire_operation_lock,
    bootstrap_cms,
    ensure_default_brand_asset_files,
)

ASSET_REF_RE = re.compile(r'assets/([A-Za-z0-9._\-]+)')
CATEGORY_FEED_PAGE_SIZE = 12


class StaticSiteBuilder:
    """Deterministic 8-stage static site generator for IntegrityCMS."""

    def __init__(self, paths: CMSPaths) -> None:
        self.paths = paths
        self.db = DB105Gateway(paths)

    def _log(self, log_lines: List[str], message: str) -> None:
        stamp = datetime.now(timezone.utc).strftime("%H:%M:%S")
        line = f"[{stamp}] {message}"
        log_lines.append(line)
        self.paths.tmp_dir.mkdir(parents=True, exist_ok=True)
        with self.paths.build_log_path.open("a", encoding="utf-8") as log_file:
            log_file.write(line + "\n")

    def build(self, clean: bool = True, prune_unused_assets: bool = True) -> Dict[str, Any]:
        """Execute the full 8-stage deterministic static build."""
        if not self.paths.manifest_path.exists():
            bootstrap_cms(self.paths)

        log_lines: List[str] = []
        self.paths.tmp_dir.mkdir(parents=True, exist_ok=True)
        self.paths.build_log_path.write_text("", encoding="utf-8")

        with acquire_operation_lock(self.paths, operation_name="static_build"):
            verify_errors = self._stage1_verify(log_lines)
            if verify_errors:
                return {"ok": False, "stage": 1, "verify_errors": verify_errors, "log": log_lines}

            snapshot = self._stage3_load_snapshot(log_lines)
            active_theme = snapshot["active_theme"]
            theme_pack = snapshot["theme_pack"]
            apps_enabled = snapshot["archetypes"].get("apps", True)

            staging_dir = self.paths.builds_dir.parent / f".build_staging_{os.getpid()}"
            if staging_dir.exists():
                shutil.rmtree(staging_dir)
            try:
                if not clean and self.paths.builds_dir.exists():
                    shutil.copytree(self.paths.builds_dir, staging_dir, symlinks=False)
                self._stage2_materialize_assets(
                    clean,
                    active_theme,
                    log_lines,
                    theme_pack=theme_pack,
                    apps_enabled=apps_enabled,
                    target_dir=staging_dir,
                )

                emitted = self._stage4_render_archetypes(snapshot, log_lines)
                emitted.update(self._stage5_render_portal_and_feeds(snapshot))
                written_html_paths = self._write_emitted_pages(emitted, log_lines, target_dir=staging_dir)

                pruned_files = self._stage6_prune_assets(
                    emitted, active_theme, prune_unused_assets, log_lines, target_dir=staging_dir
                )
                self._stage7_emit_seo(snapshot, emitted, log_lines, target_dir=staging_dir)
                fluff_violations, token_violations = self._stage8_lint_outputs(
                    written_html_paths, log_lines, target_dir=staging_dir
                )

                build_ok = not fluff_violations and not token_violations
                if build_ok:
                    self._promote_staging_dir(staging_dir)
                else:
                    self._log(log_lines, "Stage 8 ABORT: Preserved previous build/ after lint violations")

                return {
                    "ok": build_ok,
                    "pages_emitted": len(written_html_paths),
                    "pruned_assets": pruned_files,
                    "fluff_violations": fluff_violations,
                    "token_violations": token_violations,
                    "theme": active_theme,
                    "theme_pack": theme_pack,
                    "build_dir": str(self.paths.builds_dir),
                    "log": log_lines,
                }
            finally:
                if staging_dir.exists():
                    shutil.rmtree(staging_dir, ignore_errors=True)

    def _promote_staging_dir(self, staging_dir: Path) -> None:
        """Atomically swap staging_dir into builds_dir with rollback on failure."""
        target = self.paths.builds_dir
        target.parent.mkdir(parents=True, exist_ok=True)
        prev_dir = target.parent / f".build_prev_{os.getpid()}"
        if prev_dir.exists():
            shutil.rmtree(prev_dir, ignore_errors=True)
        had_previous = target.exists()
        try:
            if had_previous:
                target.rename(prev_dir)
            staging_dir.rename(target)
        except OSError:
            if had_previous and prev_dir.exists() and not target.exists():
                prev_dir.rename(target)
            raise
        finally:
            if prev_dir.exists():
                shutil.rmtree(prev_dir, ignore_errors=True)

    # ------------------------------------------------------------------
    # Stage 1: MFDB v1.40 Integrity Pre-Flight
    # ------------------------------------------------------------------
    def _stage1_verify(self, log_lines: List[str]) -> List[Dict[str, Any]]:
        verify_errors = self.db.deep_verify()
        if verify_errors:
            self._log(log_lines, f"Stage 1 ABORT: mfdb_core_deep_verify found {len(verify_errors)} errors")
        else:
            self._log(log_lines, "Stage 1 OK: mfdb_core_deep_verify 0 errors")
        return verify_errors

    # ------------------------------------------------------------------
    # Stage 2: Asset & Theme Materialization
    # ------------------------------------------------------------------
    def _stage2_materialize_assets(
        self,
        clean: bool,
        active_theme: str,
        log_lines: List[str],
        theme_pack: str = "default",
        apps_enabled: bool = True,
        target_dir: Path | None = None,
    ) -> None:
        out_root = target_dir or self.paths.builds_dir
        out_assets = out_root / "assets"
        if clean and out_root.exists():
            shutil.rmtree(out_root)
        out_root.mkdir(parents=True, exist_ok=True)
        out_assets.mkdir(parents=True, exist_ok=True)

        if self.paths.assets_dir.exists():
            for asset_path in self.paths.assets_dir.iterdir():
                if asset_path.is_file() and not asset_path.is_symlink() and asset_path.name != "_thumbs":
                    shutil.copy2(asset_path, out_assets / asset_path.name)

        for brand_file in ensure_default_brand_asset_files(self.paths):
            dest_path = out_assets / brand_file.name
            if not dest_path.exists():
                shutil.copy2(brand_file, dest_path)

        if apps_enabled and self.paths.standalone_apps_dir.exists():
            dst_apps = out_root / "standalone_apps"
            if dst_apps.exists():
                shutil.rmtree(dst_apps)
            shutil.copytree(self.paths.standalone_apps_dir, dst_apps, symlinks=False)

        css_text = compose_theme_css(self.paths.theme_styles_dir(theme_pack), active_theme)
        (out_root / "style.css").write_text(css_text, encoding="utf-8")
        site_js_src = self.paths.scripts_dir / "becss-site.js"
        if site_js_src.exists():
            shutil.copy2(site_js_src, out_root / "becss-site.js")
        self._log(log_lines, f"Stage 2 OK: Materialized assets, style.css ({theme_pack}/{active_theme}), and becss-site.js")

    # ------------------------------------------------------------------
    # Stage 3: Read-Only Indexed Snapshot
    # ------------------------------------------------------------------
    def _stage3_load_snapshot(self, log_lines: List[str]) -> Dict[str, Any]:
        site_config = self.db.get_site_config_map()
        active_theme = normalize_theme(site_config.get("active_theme", "dark"))
        raw_pack = sanitize_theme_pack(site_config.get("theme_pack", "default"))
        theme_pack = raw_pack if raw_pack in self.paths.list_theme_packs() else "default"

        categories = self.db.load_records("Category")
        authors = self.db.load_records("AuthorProfile")
        assets = self.db.load_records("MediaAsset")
        nav_links = sorted(self.db.load_records("NavLink"), key=lambda row: safe_int(row.get("nav_order"), 0))
        social_links = sorted(self.db.load_records("SocialLink"), key=lambda row: safe_int(row.get("social_order"), 0))
        ad_units = [ad for ad in self.db.load_records("AdUnit") if ad.get("ad_active")]
        archetypes = {
            arch["arch_id"]: bool(arch.get("arch_enabled", True))
            for arch in self.db.load_records("ArchetypeRegistry")
        }

        pages = self.db.load_records("PageRecord")
        documents = self.db.load_records("DocumentRecord")
        specs = self.db.load_records("SpecificationMetadata")
        projects = self.db.load_records("ProjectShowcase")
        videos = self.db.load_records("ExternalMedia")
        playlists = self.db.load_records("MediaPlaylist")
        apps = self.db.load_records("StandaloneApp")

        assets_by_uuid = {asset["record_uuid"]: asset for asset in assets}
        pages_by_project: Dict[str, List[Dict[str, Any]]] = {}
        for page_record in pages:
            proj_uuid = page_record.get("page_project_uuid_fk")
            if proj_uuid:
                pages_by_project.setdefault(proj_uuid, []).append(page_record)

        build_ctx = BuildContext(
            templates_dir=self.paths.theme_templates_dir(theme_pack),
            theme_name=active_theme,
            site_title=site_config.get("site_title", "IntegrityCMS"),
            site_description=site_config.get("site_description", ""),
            nav_links_builder=lambda rel_prefix: self._render_nav_html(nav_links, rel_prefix, archetypes),
            social_links_html=self._render_social_html(social_links),
            ad_builder=lambda zone, rel_prefix: self._render_ads_html(ad_units, assets_by_uuid, zone, rel_prefix),
            categories_by_uuid={cat["record_uuid"]: cat for cat in categories},
            authors_by_uuid={author["record_uuid"]: author for author in authors},
            assets_by_uuid=assets_by_uuid,
            projects_by_uuid={proj["record_uuid"]: proj for proj in projects},
            read_body=self.db.read_content_body,
            slots={
                "home_slot": site_config.get("home_slot", "scaffold_master_index.html"),
                "article_slot": site_config.get("article_slot", "scaffold_blog_post.html"),
                "category_slot": site_config.get("category_slot", "scaffold_category_feed.html"),
                "projects_slot": site_config.get("projects_slot", "scaffold_project_showcase.html"),
            },
        )
        self._log(log_lines, "Stage 3 OK: Built read-only indexed snapshot")
        return {
            "site_config": site_config,
            "active_theme": active_theme,
            "theme_pack": theme_pack,
            "archetypes": archetypes,
            "build_ctx": build_ctx,
            "categories": categories,
            "authors": authors,
            "assets": assets,
            "pages": pages,
            "documents": documents,
            "specs_by_doc": {spec["spec_doc_uuid_fk"]: spec for spec in specs if spec.get("spec_doc_uuid_fk")},
            "projects": projects,
            "pages_by_project": pages_by_project,
            "videos": videos,
            "playlists": playlists,
            "apps": apps,
        }

    @staticmethod
    def _render_nav_html(
        nav_links: List[Dict[str, Any]],
        rel_prefix: str,
        archetypes: Dict[str, bool] | None = None,
    ) -> str:
        if nav_links:
            items = []
            for link in nav_links:
                raw_url = sanitize_url(link.get("nav_target_url"), allow_relative=True, default="#")
                if not raw_url.startswith(("http://", "https://", "/", "#")):
                    raw_url = f"{rel_prefix}{raw_url}"
                items.append(
                    f'<a href="{html.escape(raw_url, quote=True)}">{html.escape(link.get("nav_display_label") or "")}</a>'
                )
            return "".join(items)
        gates = archetypes or {}
        default_links = (
            ("blog/index.html", "Blog", "editorial"),
            ("categories/index.html", "Categories", None),
            ("docs/index.html", "Docs", "documentation"),
            ("projects/index.html", "Projects", "portfolio"),
            ("videos/index.html", "Videos", "video_hub"),
            ("gallery/index.html", "Gallery", None),
            ("apps/index.html", "Apps", "apps"),
        )
        return "".join(
            f'<a href="{rel_prefix}{path}">{label}</a>'
            for path, label, tax_key in default_links
            if tax_key is None or gates.get(tax_key, True)
        )

    @staticmethod
    def _render_social_html(social_links: List[Dict[str, Any]]) -> str:
        return " ".join(
            f'<a class="becss-pill" href="{html.escape(sanitize_url(link.get("social_target_url"), allow_relative=False, default="#"), quote=True)}">'
            f'{html.escape(link.get("social_platform_name") or "")}</a>'
            for link in social_links
        )

    @staticmethod
    def _render_ads_html(
        ad_units: List[Dict[str, Any]],
        assets_by_uuid: Dict[str, Dict[str, Any]],
        zone: str,
        rel_prefix: str,
    ) -> str:
        chunks = []
        for ad_unit in ad_units:
            if (ad_unit.get("ad_zone") or "").lower() != zone:
                continue
            banner_name = assets_by_uuid.get(ad_unit.get("ad_banner_asset_fk") or "", {}).get("asset_filename")
            target_url = html.escape(sanitize_url(ad_unit.get("ad_target_url"), allow_relative=True, default="#"), quote=True)
            label = html.escape(ad_unit.get("ad_name") or "Sponsor")
            if banner_name:
                chunks.append(
                    f'<div class="becss-hero"><a href="{target_url}"><img src="{rel_prefix}assets/{html.escape(banner_name, quote=True)}" alt="{label}"></a></div>'
                )
            else:
                chunks.append(f'<div class="becss-bulletin"><a href="{target_url}">{label}</a></div>')
        return "\n".join(chunks)

    # ------------------------------------------------------------------
    # Stage 4: Polymorphic Strategy Rendering
    # ------------------------------------------------------------------
    def _stage4_render_archetypes(self, snapshot: Dict[str, Any], log_lines: List[str]) -> Dict[str, str]:
        build_ctx: BuildContext = snapshot["build_ctx"]
        archetypes: Dict[str, bool] = snapshot["archetypes"]
        emitted: Dict[str, str] = {}

        if archetypes.get("editorial", True):
            emitted.update(EditorialRenderer().render(build_ctx, snapshot["pages"]))
        if archetypes.get("documentation", True):
            emitted.update(DocumentRenderer().render(build_ctx, snapshot["documents"], snapshot["specs_by_doc"]))
        if archetypes.get("portfolio", True):
            emitted.update(PortfolioRenderer().render(build_ctx, snapshot["projects"], snapshot["pages_by_project"]))
        if archetypes.get("video_hub", True):
            emitted.update(VideoHubRenderer().render(build_ctx, snapshot["videos"], snapshot["playlists"]))
        if archetypes.get("apps", True):
            emitted.update(AppsRenderer().render(build_ctx, snapshot["apps"]))

        self._log(log_lines, f"Stage 4 OK: Rendered {len(emitted)} archetype pages")
        return emitted

    # ------------------------------------------------------------------
    # Stage 5: Master Portal, Category Feeds, Authors, Gallery & 404
    # ------------------------------------------------------------------
    def _stage5_render_portal_and_feeds(self, snapshot: Dict[str, Any]) -> Dict[str, str]:
        emitted: Dict[str, str] = {}
        emitted["index.html"] = self._render_master_index(snapshot)
        emitted.update(self._render_category_feeds(snapshot))
        emitted.update(self._render_author_profiles(snapshot))
        emitted.update(self._render_gallery_and_media(snapshot))
        emitted["404.html"] = self._render_404(snapshot["build_ctx"])
        return emitted


    def _render_home_category_bar(
        self,
        categories: List[Dict[str, Any]],
        archetypes: Dict[str, bool],
    ) -> str:
        active_categories = sorted(
            [
                cat
                for cat in categories
                if cat.get("cat_active", True)
                and archetypes.get((cat.get("cat_archetype_id") or "editorial"), True)
            ],
            key=lambda cat: (safe_int(cat.get("cat_order"), 0), (cat.get("cat_name") or "").lower()),
        )
        pills = ['<a class="becss-pill is-active" href="categories/index.html">Categories</a>']
        for cat in active_categories:
            slug = sanitize_slug(cat.get("cat_slug"), fallback=sanitize_slug(cat["record_uuid"]))
            pills.append(
                f'<a class="becss-pill" href="category/{slug}/index.html">{html.escape(cat.get("cat_name") or "")}</a>'
            )
        return f'<nav class="becss-pills" aria-label="Categories">{"".join(pills)}</nav>'

    def _render_master_index(self, snapshot: Dict[str, Any]) -> str:
        build_ctx: BuildContext = snapshot["build_ctx"]
        site_config = snapshot["site_config"]
        active_theme = snapshot["active_theme"]

        bulletin_html = ""
        if site_config.get("bulletin_enabled", "false").lower() == "true":
            bulletin_html = render_template(
                build_ctx.load_template("scaffold_home_bulletin.html"),
                {
                    "BULLETIN_MODE": html.escape(site_config.get("bulletin_mode", "announcement")),
                    "BULLETIN_TITLE": html.escape(site_config.get("bulletin_title", "")),
                    "BULLETIN_CONTENT": html.escape(site_config.get("bulletin_body", "")),
                },
                strict=True,
            )

        archetypes: Dict[str, bool] = snapshot["archetypes"]
        featured_cards: List[str] = []
        for page_record in (snapshot["pages"] if archetypes.get("editorial", True) else []):
            if (page_record.get("page_status") or "published") != "published":
                continue
            cat_slug = build_ctx.category_slug(page_record.get("page_cat_uuid_fk"))
            prefix_dir = "page" if (page_record.get("page_type") or "blog").strip().lower() == "page" else "blog"
            page_slug = sanitize_slug(page_record.get("page_slug"), fallback=sanitize_slug(page_record["record_uuid"]))
            featured_cards.append(
                render_feed_card(
                    title=page_record.get("page_title") or "",
                    href=f"{prefix_dir}/{cat_slug}/{page_slug}/index.html",
                    category_label=build_ctx.category_name(page_record.get("page_cat_uuid_fk")),
                    excerpt=page_record.get("page_excerpt") or "",
                    featured_asset_filename=build_ctx.asset_filename(page_record.get("page_featured_asset_fk")),
                    theme_name=active_theme,
                    rel_prefix="",
                )
            )
        for project_record in (snapshot["projects"] if archetypes.get("portfolio", True) else []):
            proj_slug = sanitize_slug(project_record.get("project_slug"), fallback=sanitize_slug(project_record["record_uuid"]))
            featured_cards.append(
                render_feed_card(
                    title=project_record.get("project_title") or "",
                    href=f"projects/{proj_slug}/index.html",
                    category_label=build_ctx.category_name(project_record.get("project_cat_uuid_fk")),
                    excerpt=project_record.get("project_sub") or "",
                    featured_asset_filename=build_ctx.asset_filename(project_record.get("project_featured_asset_fk")),
                    theme_name=active_theme,
                    rel_prefix="",
                )
            )

        category_bar_html = self._render_home_category_bar(snapshot["categories"], archetypes)
        if not featured_cards:
            featured_cards.append(
                '<article class="becss-card"><div class="becss-card__body">'
                '<span class="becss-card__tag">Feed</span>'
                '<h2 class="becss-card__title">No Published Entries</h2>'
                '<p class="becss-card__excerpt">Create and publish pages or categories in Admin, then run Build.</p>'
                "</div></article>"
            )

        tokens = build_ctx.base_tokens("", build_ctx.site_description)
        tokens.update({"BULLETIN_BLOCK": bulletin_html + category_bar_html, "FEATURED_GRID": "\n".join(featured_cards)})
        return render_template(build_ctx.load_template(build_ctx.slots.get("home_slot", "scaffold_master_index.html")), tokens, strict=True)

    def _build_category_page_cards(
        self,
        category_record: Dict[str, Any],
        category_slug_value: str,
        page_records: List[Dict[str, Any]],
        build_ctx: BuildContext,
        active_theme: str,
        rel_prefix: str,
    ) -> List[str]:
        category_cards: List[str] = []
        category_uuid_value = category_record["record_uuid"]
        category_name_value = category_record.get("cat_name") or ""
        for page_record in page_records:
            if page_record.get("page_cat_uuid_fk") != category_uuid_value:
                continue
            if (page_record.get("page_status") or "published") != "published":
                continue
            prefix_dir = "page" if (page_record.get("page_type") or "blog").strip().lower() == "page" else "blog"
            page_slug_value = sanitize_slug(page_record.get("page_slug"), fallback=sanitize_slug(page_record["record_uuid"]))
            category_cards.append(
                render_feed_card(
                    title=page_record.get("page_title") or "",
                    href=f"{rel_prefix}{prefix_dir}/{category_slug_value}/{page_slug_value}/index.html",
                    category_label=category_name_value,
                    excerpt=page_record.get("page_excerpt") or "",
                    featured_asset_filename=build_ctx.asset_filename(page_record.get("page_featured_asset_fk")),
                    theme_name=active_theme,
                    rel_prefix=rel_prefix,
                )
            )
        return category_cards

    @staticmethod
    def _build_pagination_pills(
        current_page_index: int,
        total_page_count: int,
        category_slug_value: str,
        rel_to_root: str,
    ) -> str:
        if total_page_count <= 1:
            return ""
        pagination_pills: List[str] = []
        for feed_page_number in range(1, total_page_count + 1):
            page_href = (
                f"{rel_to_root}category/{category_slug_value}/index.html"
                if feed_page_number == 1
                else f"{rel_to_root}category/{category_slug_value}/page/{feed_page_number}/index.html"
            )
            active_class = " is-active" if feed_page_number == current_page_index else ""
            pagination_pills.append(f'<a class="becss-pill{active_class}" href="{page_href}">Page {feed_page_number}</a>')
        return "".join(pagination_pills)

    def _render_doc_category_feed(
        self,
        category_record: Dict[str, Any],
        category_slug_value: str,
        snapshot: Dict[str, Any],
    ) -> Tuple[str, int]:
        build_ctx: BuildContext = snapshot["build_ctx"]
        cat_uuid = category_record["record_uuid"]
        cat_name = category_record.get("cat_name") or ""
        matching_docs = sorted(
            [
                doc_row for doc_row in snapshot["documents"]
                if doc_row.get("doc_cat_uuid_fk") == cat_uuid and (doc_row.get("doc_status") or "published") == "published"
            ],
            key=lambda row: (safe_int(row.get("doc_toc_order"), 0), row.get("doc_title") or ""),
        )
        specs_by_doc = snapshot["specs_by_doc"]
        toc_links: List[str] = []
        index_rows: List[str] = []
        for doc_rec in matching_docs:
            doc_slug = sanitize_slug(doc_rec.get("doc_slug"), fallback=sanitize_slug(doc_rec["record_uuid"]))
            href = f"../../docs/{category_slug_value}/{doc_slug}/index.html"
            spec = specs_by_doc.get(doc_rec["record_uuid"])
            badge = f"v{spec['spec_version']} / R{spec.get('spec_release_ver', '310')}" if spec else "DOC"
            title_esc = html.escape(doc_rec.get("doc_title") or "")
            toc_links.append(f'<div><a href="{href}">{title_esc}</a></div>')
            index_rows.append(
                f'<tr><td>{safe_int(doc_rec.get("doc_toc_order"), 0)}</td>'
                f'<td><a href="{href}">{title_esc}</a></td>'
                f'<td><span class="becss-pill">{html.escape(badge)}</span></td></tr>'
            )
        tokens = build_ctx.base_tokens("../../", category_record.get("cat_description") or "")
        tokens.update(
            {
                "FEED_TITLE": html.escape(cat_name),
                "BREADCRUMBS": (
                    '<a href="../../index.html">Home</a> / '
                    '<a href="../../categories/index.html">Categories</a> / '
                    f"{html.escape(cat_name)}"
                ),
                "DOC_ACTIONS": '<a class="becss-pill" href="../../docs/index.html">All Docs</a>',
                "DOC_SIDEBAR_TOC": "\n".join(toc_links) or "<div>No documents in this category.</div>",
                "DOC_INDEX_ROWS": "\n".join(index_rows) or '<tr><td colspan="3">No documents in this category.</td></tr>',
            }
        )
        rendered = render_template(
            build_ctx.load_template(TAXONOMY_SKELETONS["documentation"]["feed"]), tokens, strict=True
        )
        return rendered, len(matching_docs)


    def _render_paginated_category_pages(
        self,
        category_record: Dict[str, Any],
        category_slug_value: str,
        category_name_value: str,
        all_category_cards: List[str],
        active_categories: List[Dict[str, Any]],
        page_records: List[Dict[str, Any]],
        build_ctx: BuildContext,
        active_theme: str,
    ) -> Dict[str, str]:
        outputs: Dict[str, str] = {}
        child_categories = [
            subcategory_record
            for subcategory_record in active_categories
            if subcategory_record.get("cat_parent_uuid_fk") == category_record["record_uuid"]
        ]
        total_page_count = max(1, (len(all_category_cards) + CATEGORY_FEED_PAGE_SIZE - 1) // CATEGORY_FEED_PAGE_SIZE)
        category_template_html = build_ctx.load_template(
            build_ctx.slots.get("category_slot", "scaffold_category_feed.html")
        )
        for current_page_index in range(1, total_page_count + 1):
            rel_prefix = "../../" if current_page_index == 1 else "../../../../"
            start_offset = (current_page_index - 1) * CATEGORY_FEED_PAGE_SIZE
            end_offset = current_page_index * CATEGORY_FEED_PAGE_SIZE
            sliced_cards = (
                all_category_cards[:CATEGORY_FEED_PAGE_SIZE]
                if current_page_index == 1
                else self._build_category_page_cards(
                    category_record, category_slug_value, page_records, build_ctx, active_theme, rel_prefix
                )[start_offset:end_offset]
            )
            subcategory_pills = "".join(
                f'<a class="becss-pill" href="{rel_prefix}category/{sanitize_slug(subcategory_record.get("cat_slug"))}/index.html">'
                f'{html.escape(subcategory_record.get("cat_name") or "")}</a>'
                for subcategory_record in child_categories
            )
            pager_pills = self._build_pagination_pills(
                current_page_index, total_page_count, category_slug_value, rel_prefix
            )
            page_tokens = build_ctx.base_tokens(rel_prefix, category_record.get("cat_description") or "")
            page_tokens.update(
                {
                    "BREADCRUMBS": (
                        f'<a href="{rel_prefix}index.html">Home</a> / '
                        f'<a href="{rel_prefix}categories/index.html">Categories</a> / '
                        f"{html.escape(category_name_value)}"
                    ),
                    "CAT_NAME": html.escape(
                        category_name_value
                        if current_page_index == 1
                        else f"{category_name_value} - Page {current_page_index}"
                    ),
                    "SUBCAT_PILLS": subcategory_pills + pager_pills,
                    "FEED_CARDS": "\n".join(sliced_cards),
                }
            )
            output_rel_path = (
                f"category/{category_slug_value}/index.html"
                if current_page_index == 1
                else f"category/{category_slug_value}/page/{current_page_index}/index.html"
            )
            outputs[output_rel_path] = render_template(category_template_html, page_tokens, strict=True)
        return outputs

    def _render_category_feeds(self, snapshot: Dict[str, Any]) -> Dict[str, str]:
        build_ctx: BuildContext = snapshot["build_ctx"]
        active_theme = snapshot["active_theme"]
        archetypes: Dict[str, bool] = snapshot["archetypes"]
        active_categories = sorted(
            [
                category_item
                for category_item in snapshot["categories"]
                if category_item.get("cat_active", True)
                and archetypes.get((category_item.get("cat_archetype_id") or "editorial"), True)
            ],
            key=lambda category_item: (safe_int(category_item.get("cat_order"), 0), (category_item.get("cat_name") or "").lower()),
        )
        page_records = snapshot["pages"]
        emitted_outputs: Dict[str, str] = {}
        category_hub_cards: List[str] = []

        for category_record in active_categories:
            category_slug_value = sanitize_slug(
                category_record.get("cat_slug"), fallback=sanitize_slug(category_record["record_uuid"])
            )
            category_name_value = category_record.get("cat_name") or ""
            cat_arch = (category_record.get("cat_archetype_id") or "editorial").strip().lower()
            if cat_arch == "documentation":
                doc_html, doc_count = self._render_doc_category_feed(category_record, category_slug_value, snapshot)
                emitted_outputs[f"category/{category_slug_value}/index.html"] = doc_html
                category_hub_cards.append(
                    render_feed_card(
                        title=category_name_value,
                        href=f"../category/{category_slug_value}/index.html",
                        category_label=f"{doc_count} Docs",
                        excerpt=category_record.get("cat_description") or "",
                        featured_asset_filename=None,
                        theme_name=active_theme,
                        rel_prefix="../",
                    )
                )
                continue
            all_category_cards = self._build_category_page_cards(
                category_record, category_slug_value, page_records, build_ctx, active_theme, "../../"
            )
            category_hub_cards.append(
                render_feed_card(
                    title=category_name_value,
                    href=f"../category/{category_slug_value}/index.html",
                    category_label=f"{len(all_category_cards)} Items",
                    excerpt=category_record.get("cat_description") or "",
                    featured_asset_filename=None,
                    theme_name=active_theme,
                    rel_prefix="../",
                )
            )
            emitted_outputs.update(
                self._render_paginated_category_pages(
                    category_record,
                    category_slug_value,
                    category_name_value,
                    all_category_cards,
                    active_categories,
                    page_records,
                    build_ctx,
                    active_theme,
                )
            )

        if not category_hub_cards:
            category_hub_cards.append(
                '<article class="becss-card"><div class="becss-card__body">'
                '<span class="becss-card__tag">Categories</span>'
                '<h2 class="becss-card__title">No Active Categories</h2>'
                '<p class="becss-card__excerpt">Create categories in Admin (/editorial/categories), then run Build.</p>'
                "</div></article>"
            )

        hub_tokens = build_ctx.base_tokens("../", "Categories Directory")
        hub_tokens.update(
            {
                "BREADCRUMBS": '<a href="../index.html">Home</a> / Categories',
                "FEED_TITLE": "Categories",
                "FEED_SUBTITLE": "Browse content grouped by category.",
                "FEED_CARDS": "\n".join(category_hub_cards),
                "PAGINATION": "",
            }
        )
        emitted_outputs["categories/index.html"] = render_template(
            build_ctx.load_template("scaffold_feed.html"), hub_tokens, strict=True
        )
        return emitted_outputs

    def _render_author_profiles(self, snapshot: Dict[str, Any]) -> Dict[str, str]:
        build_ctx: BuildContext = snapshot["build_ctx"]
        active_theme = snapshot["active_theme"]
        pages = snapshot["pages"]
        outputs: Dict[str, str] = {}

        for author in snapshot["authors"]:
            author_name = author.get("author_display_name") or "Author"
            author_slug = sanitize_slug(author_name, fallback=sanitize_slug(author["record_uuid"]))
            links_html = self._render_author_links(author.get("author_links_json") or "[]")
            author_cards = [
                render_feed_card(
                    title=page_record.get("page_title") or "",
                    href=f"../../blog/{build_ctx.category_slug(page_record.get('page_cat_uuid_fk'))}/{sanitize_slug(page_record.get('page_slug'))}/index.html",
                    category_label=build_ctx.category_name(page_record.get("page_cat_uuid_fk")),
                    excerpt=page_record.get("page_excerpt") or "",
                    featured_asset_filename=build_ctx.asset_filename(page_record.get("page_featured_asset_fk")),
                    theme_name=active_theme,
                    rel_prefix="../../",
                )
                for page_record in pages
                if page_record.get("page_author_uuid_fk") == author["record_uuid"]
            ]
            tokens = build_ctx.base_tokens("../../", author.get("author_bio") or author_name)
            tokens.update(
                {
                    "AUTHOR_NAME": html.escape(author_name),
                    "AUTHOR_BIO": f'<p>{html.escape(author.get("author_bio") or "")}</p>',
                    "AUTHOR_LINKS": links_html,
                    "AUTHOR_CARDS": "\n".join(author_cards),
                }
            )
            outputs[f"author/{author_slug}/index.html"] = render_template(
                build_ctx.load_template("scaffold_author_profile.html"), tokens, strict=True
            )
        return outputs

    @staticmethod
    def _render_author_links(links_json: str) -> str:
        try:
            parsed = json.loads(links_json)
        except (json.JSONDecodeError, TypeError):
            return ""
        if not isinstance(parsed, list):
            return ""
        pills = []
        for entry in parsed:
            raw_url = entry.get("url") if isinstance(entry, dict) else entry
            label = entry.get("label") if isinstance(entry, dict) else entry
            safe_url = html.escape(sanitize_url(raw_url, allow_relative=False, default="#"), quote=True)
            pills.append(f'<a class="becss-pill" href="{safe_url}">{html.escape(str(label))}</a>')
        return "".join(pills)

    def _render_gallery_and_media(self, snapshot: Dict[str, Any]) -> Dict[str, str]:
        build_ctx: BuildContext = snapshot["build_ctx"]
        active_theme = snapshot["active_theme"]
        gallery_assets = [
            asset
            for asset in snapshot["assets"]
            if not asset.get("asset_is_brand_default") and str(asset.get("asset_mime_type") or "").startswith("image/")
        ]
        img_cards = [
            render_feed_card(
                title=asset.get("asset_caption") or asset.get("asset_original_name") or asset.get("asset_filename") or "Image",
                href="lightbox/index.html",
                category_label=asset.get("asset_aspect_ratio") or "Image",
                featured_asset_filename=asset.get("asset_filename"),
                theme_name=active_theme,
                rel_prefix="../",
            )
            for asset in gallery_assets
        ]
        lb_items = [
            f'<figure class="becss-card"><img src="../../assets/{html.escape(asset["asset_filename"], quote=True)}" '
            f'alt="{html.escape(asset.get("asset_caption") or asset["asset_filename"])}">'
            f'<figcaption class="becss-card__body">{html.escape(asset.get("asset_caption") or asset["asset_filename"])}</figcaption></figure>'
            for asset in gallery_assets
        ]

        outputs: Dict[str, str] = {}
        gal_tokens = build_ctx.base_tokens("../", "Image Gallery")
        gal_tokens.update({"GALLERY_TITLE": "Gallery", "IMAGE_CARDS": "\n".join(img_cards)})
        outputs["gallery/index.html"] = render_template(build_ctx.load_template("scaffold_image_feed.html"), gal_tokens, strict=True)

        lb_tokens = build_ctx.base_tokens("../../", "Image Lightbox")
        lb_tokens.update({"GALLERY_TITLE": "Lightbox", "LIGHTBOX_ITEMS": "\n".join(lb_items)})
        outputs["gallery/lightbox/index.html"] = render_template(
            build_ctx.load_template("scaffold_image_lightbox.html"), lb_tokens, strict=True
        )

        media_tokens = build_ctx.base_tokens("../", "Media Archive")
        media_tokens.update({"FEED_TITLE": "Media", "MIXED_MEDIA_CARDS": "\n".join(img_cards)})
        outputs["media/index.html"] = render_template(build_ctx.load_template("scaffold_media_grid.html"), media_tokens, strict=True)
        return outputs

    @staticmethod
    def _render_404(build_ctx: BuildContext) -> str:
        tokens = build_ctx.base_tokens("", "Page Not Found")
        tokens.update({"ERROR_HEADING": "Not Found", "HOME_LABEL": "Return Home"})
        return render_template(build_ctx.load_template("scaffold_404.html"), tokens, strict=True)

    def _write_emitted_pages(
        self, emitted: Dict[str, str], log_lines: List[str], target_dir: Path | None = None
    ) -> List[Path]:
        out_root = target_dir or self.paths.builds_dir
        written_paths: List[Path] = []
        for rel_path, content in emitted.items():
            out_file = self.paths.resolve_confined(rel_path, out_root)
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_text(content, encoding="utf-8")
            written_paths.append(out_file)
        self._log(log_lines, f"Stage 5 OK: Emitted {len(written_paths)} total HTML pages")
        return written_paths

    # ------------------------------------------------------------------
    # Stage 6-8: Asset Pruning, SEO & Fluff/Token Linter Gate
    # ------------------------------------------------------------------
    def _stage6_prune_assets(
        self,
        emitted: Dict[str, str],
        active_theme: str,
        prune_unused_assets: bool,
        log_lines: List[str],
        target_dir: Path | None = None,
    ) -> List[str]:
        out_assets = (target_dir or self.paths.builds_dir) / "assets"
        pruned_files: List[str] = []
        if prune_unused_assets and out_assets.exists():
            referenced: Set[str] = {default_backdrop_filename(active_theme), "feed_img_light.webp", "feed_img_dark.webp"}
            for html_content in emitted.values():
                referenced.update(ASSET_REF_RE.findall(html_content))
            for asset_file in list(out_assets.iterdir()):
                if asset_file.is_file() and asset_file.name not in referenced:
                    asset_file.unlink()
                    pruned_files.append(asset_file.name)
        self._log(log_lines, f"Stage 6 OK: Pruned {len(pruned_files)} unreferenced build assets")
        return pruned_files

    def _build_syndication_items(self, snapshot: Dict[str, Any]) -> List[Dict[str, Any]]:
        if not snapshot["archetypes"].get("editorial", True):
            return []
        build_ctx: BuildContext = snapshot["build_ctx"]
        syndication_items: List[Dict[str, Any]] = []
        for page_record in snapshot["pages"]:
            if (page_record.get("page_status") or "published") != "published":
                continue
            category_slug_value = build_ctx.category_slug(page_record.get("page_cat_uuid_fk"))
            category_name_value = build_ctx.category_name(page_record.get("page_cat_uuid_fk"))
            prefix_dir = "page" if (page_record.get("page_type") or "blog").strip().lower() == "page" else "blog"
            page_slug_value = sanitize_slug(page_record.get("page_slug"), fallback=sanitize_slug(page_record["record_uuid"]))
            syndication_items.append(
                {
                    "title": page_record.get("page_title") or "Untitled",
                    "url": f"{prefix_dir}/{category_slug_value}/{page_slug_value}/index.html",
                    "summary": page_record.get("page_excerpt") or "",
                    "category": category_name_value,
                    "date": page_record.get("page_updated_at") or page_record.get("page_created_at") or "",
                }
            )
        return syndication_items

    def _stage7_emit_seo(
        self,
        snapshot: Dict[str, Any],
        emitted: Dict[str, str],
        log_lines: List[str],
        target_dir: Path | None = None,
    ) -> None:
        out_root = target_dir or self.paths.builds_dir
        site_config = snapshot["site_config"]
        base_url = site_config.get("base_url", "http://127.0.0.1:8000")
        site_title = site_config.get("site_title", "IntegrityCMS")
        site_description = site_config.get("site_description", "")
        robots_policy = site_config.get("robots_policy", "User-agent: *\nAllow: /")
        sitemap_routes = [route for route in emitted if route != "404.html"]
        syndication_items = self._build_syndication_items(snapshot)
        (out_root / "sitemap.xml").write_text(generate_sitemap_xml(base_url, sitemap_routes), encoding="utf-8")
        (out_root / "robots.txt").write_text(generate_robots_txt(base_url, robots_policy), encoding="utf-8")
        (out_root / "feed.xml").write_text(
            generate_rss_xml(base_url, site_title, site_description, syndication_items), encoding="utf-8"
        )
        (out_root / "feed.json").write_text(
            generate_json_feed(base_url, site_title, site_description, syndication_items), encoding="utf-8"
        )
        self._log(log_lines, "Stage 7 OK: Wrote sitemap.xml, robots.txt, feed.xml, and feed.json")

    def _stage8_lint_outputs(
        self,
        written_html_paths: List[Path],
        log_lines: List[str],
        target_dir: Path | None = None,
    ) -> tuple[Dict[str, List[str]], Dict[str, List[str]]]:
        out_root = target_dir or self.paths.builds_dir
        fluff_violations: Dict[str, List[str]] = {}
        token_violations: Dict[str, List[str]] = {}
        for html_file in written_html_paths:
            rel_name = str(html_file.relative_to(out_root))
            fluff_hits = audit_template(html_file)
            if fluff_hits:
                fluff_violations[rel_name] = fluff_hits
            token_hits = find_unreplaced_tokens(html_file.read_text(encoding="utf-8"))
            if token_hits:
                token_violations[rel_name] = token_hits
        total = len(fluff_violations) + len(token_violations)
        self._log(log_lines, f"Stage 8 OK: audit_template + token check = {total} violations")
        return fluff_violations, token_violations

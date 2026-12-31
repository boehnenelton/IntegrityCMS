# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service: Deterministic 8-Stage Static Site Builder (Orchestrator).
Delegates asset materialization/pruning/staging to svc_build_assets.py and
category/author/gallery feeds to svc_build_feeds.py (TDM-01).
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import tempfile
import time
from src.infra.inf_time import effective_page_timestamp, format_pacific_date, pacific_sort_key, utc_now_iso
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from src.lib import ensure_libraries_105
from src.infra.inf_schema_fields import FIELDS

ensure_libraries_105()
from scaffold_fluff_linter import audit_template

from src.domain.dom_bulletins import render_bulletins_archive_pages, render_featured_posts_list
from src.domain.dom_link_checker import check_build_internal_links
from src.domain.dom_projects import is_project_published
from src.domain.dom_home_widgets import (
    parse_home_layout_config,
    render_home_custom_section,
    render_home_widget,
)
from src.domain.dom_security import (
    escape_user_text,
    is_published_status,
    safe_int,
    sanitize_slug,
    sanitize_theme_pack,
    sanitize_typography_preset,
    sanitize_url,
)
from src.domain.dom_routes import is_legacy_project_subpage_alias
from src.domain.dom_seo_generator import (
    generate_json_feed,
    generate_robots_txt,
    generate_rss_xml,
    generate_search_index_json,
    generate_sitemap_xml,
)
from src.domain.dom_portfolio_renderer import PortfolioRenderer
from src.domain.dom_strategy_renderers import (
    AppsRenderer,
    BuildContext,
    DocumentRenderer,
    EditorialRenderer,
    TAXONOMY_SKELETONS,
    VideoHubRenderer,
)
from src.domain.dom_theme_engine import build_font_link_tags, normalize_font_choice, normalize_theme
from src.domain.dom_videos import (
    decode_video_metadata,
    expand_video_shortcodes,
    normalize_video_visibility,
)
from src.domain.dom_gallery import (
    decode_album_metadata,
    decode_image_metadata,
    expand_gallery_shortcodes,
    image_slug_for_asset,
    is_image_album_body,
    resolve_asset_public_src,
    normalize_gallery_visibility,
)
from src.domain.dom_token_engine import find_unreplaced_tokens, render_template
from src.infra.inf_db_105 import DB105Gateway
from src.infra.inf_logging import redact_sensitive_text
from src.infra.inf_paths import CMSPaths, write_text_atomic
from src.services.svc_build_assets import (
    materialize_theme_and_assets,
    promote_staging_dir,
    prune_unused_assets as prune_unused_build_assets,
    write_build_manifest_and_diff,
)
from src.services.svc_build_feeds import (
    render_author_profiles,
    render_category_feeds,
    render_gallery_and_media,
)
from src.services.svc_entity_crud import ensure_default_editorial_category
from src.services.svc_lifecycle import (
    acquire_operation_lock,
    bootstrap_cms,
)

__all__ = ["StaticSiteBuilder", "TAXONOMY_SKELETONS"]



PUBLIC_SITE_HEADERS = (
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


def _copy_incremental_safe(builds_dir: Path, staging_dir: Path) -> None:
    """Copy incremental safe."""
    if not builds_dir.exists():
        return
    for prev_file in builds_dir.rglob("*"):
        if prev_file.is_symlink() or not prev_file.is_file():
            continue
        rel_prev = prev_file.relative_to(builds_dir)
        if any(part.startswith(".") for part in rel_prev.parts):
            continue
        dest_prev = staging_dir / rel_prev
        dest_prev.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(prev_file, dest_prev)


def _prune_stale_incremental_html(staging_dir: Path, written_html_paths: List[Path]) -> None:
    """Prune stale incremental html."""
    emitted_set = {Path(project_item).resolve() for project_item in written_html_paths}
    for html_cand in list(staging_dir.rglob("*.html")):
        if html_cand.is_symlink():
            html_cand.unlink(missing_ok=True)
            continue
        if html_cand.resolve() not in emitted_set and "standalone_apps" not in html_cand.relative_to(staging_dir).parts:
            html_cand.unlink(missing_ok=True)


def _redact_file_secrets(out_file: Path, secrets_to_scrub: List[str]) -> bool:
    """Perform redact file secrets."""
    raw = out_file.read_text(encoding="utf-8", errors="ignore")
    updated = raw
    for secret_val in secrets_to_scrub:
        if secret_val in updated:
            updated = updated.replace(secret_val, "[REDACTED]")
    if updated == raw:
        return False
    out_file.write_text(updated, encoding="utf-8")
    return True


def _scrub_emitted_secrets(staging_dir: Path) -> int:
    """Scrub emitted secrets."""
    from src.infra.inf_secrets import SecretVaultResolver
    resolver = SecretVaultResolver()
    secrets_to_scrub = []
    for pointer in (
        "ENV:INTEGRITY_CMS_ADMIN_TOKEN",
        "ENV:CLOUDFLARE_API_TOKEN",
        "ENV:GITHUB_TOKEN",
    ):
        val = resolver.resolve_pointer(pointer)
        if val and len(val) >= 6:
            secrets_to_scrub.append(val)
    if not secrets_to_scrub:
        return 0
    redacted_files = 0
    for ext in ("*.html", "*.xml", "*.json", "*.js", "*.css", "*.txt"):
        for out_file in staging_dir.rglob(ext):
            if out_file.is_symlink() or not out_file.is_file():
                continue
            if _redact_file_secrets(out_file, secrets_to_scrub):
                redacted_files += 1
    return redacted_files


LOGGER = logging.getLogger(__name__)

STAGE8_EXEMPT_FLUFF_RULES = frozenset({"VERBOSE_PLACEHOLDER"})


def _classify_fluff_finding(finding: str) -> str:
    """Map an audit_template finding string to a stable rule code."""
    clean_finding = str(finding or "").strip()
    lower_finding = clean_finding.lower()
    if lower_finding.startswith("overly verbose placeholder text"):
        return "VERBOSE_PLACEHOLDER"
    if "banned" in lower_finding or "prohibited" in lower_finding:
        return "BANNED_FLUFF_TOKEN"
    return "TEMPLATE_FLUFF"


class StaticSiteBuilder:
    """Deterministic 8-stage static site generator for IntegrityCMS."""

    def __init__(self, paths: CMSPaths) -> None:
        """Initialize StaticSiteBuilder."""
        self.paths = paths
        self.db = DB105Gateway(paths)

    MAX_BUILD_LOG_BYTES = 2 * 1024 * 1024

    def _log(self, log_lines: List[str], message: str) -> None:
        """Record redacted, size-capped log output for StaticSiteBuilder."""
        stamp = utc_now_iso()
        safe_message = redact_sensitive_text(message)
        line = f"[{stamp}] [slot={self.paths.site_key}] {safe_message}"
        log_lines.append(line)
        self.paths.tmp_dir.mkdir(parents=True, exist_ok=True)
        current_size = self.paths.build_log_path.stat().st_size if self.paths.build_log_path.is_file() else 0
        if current_size >= self.MAX_BUILD_LOG_BYTES:
            rotated_path = self.paths.build_log_path.with_name(f"{self.paths.build_log_path.name}.1")
            try:
                os.replace(self.paths.build_log_path, rotated_path)
                self._build_log_capped = False
                with self.paths.build_log_path.open("a", encoding="utf-8") as log_file:
                    log_file.write(
                        f"[{stamp}] [ROTATED] [TRUNCATED] build.log exceeded {self.MAX_BUILD_LOG_BYTES} bytes; "
                        f"archived previous log to {rotated_path.name}.\n"
                    )
            except OSError:
                if not getattr(self, "_build_log_capped", False):
                    self._build_log_capped = True
                    with self.paths.build_log_path.open("a", encoding="utf-8") as log_file:
                        log_file.write(f"[{stamp}] [TRUNCATED] build.log reached {self.MAX_BUILD_LOG_BYTES} bytes.\n")
                return
        with self.paths.build_log_path.open("a", encoding="utf-8") as log_file:
            log_file.write(line + "\n")

    def build(self, clean: bool = True, prune_unused_assets: bool = True) -> Dict[str, Any]:
        """Execute the full 8-stage deterministic static build."""
        if not self.paths.manifest_path.exists():
            bootstrap_cms(self.paths)

        log_lines: List[str] = []
        self.paths.tmp_dir.mkdir(parents=True, exist_ok=True)

        build_start = time.perf_counter()
        LOGGER.info(
            "Static build started slot=%s clean=%s prune_unused_assets=%s",
            self.paths.site_key,
            clean,
            prune_unused_assets,
        )
        with acquire_operation_lock(self.paths, operation_name="static_build"):
            self._build_log_capped = False
            write_text_atomic(self.paths.build_log_path, "")
            with self.db.write_lock():
                verify_errors = self._stage1_verify(log_lines)
                if verify_errors:
                    duration_ms = round((time.perf_counter() - build_start) * 1000.0, 2)
                    LOGGER.warning(
                        "Static build aborted at Stage 1 slot=%s errors=%d duration_ms=%.2f",
                        self.paths.site_key,
                        len(verify_errors),
                        duration_ms,
                    )
                    return {"ok": False, "stage": 1, "verify_errors": verify_errors, "log": log_lines}
                snapshot = self._stage3_load_snapshot(log_lines)

            self._prepare_build_parent_dir()
            staging_dir = Path(tempfile.mkdtemp(prefix=".build_staging_", dir=str(self.paths.builds_dir.parent)))
            try:
                result = self._execute_staged_build(
                    snapshot=snapshot,
                    staging_dir=staging_dir,
                    clean=clean,
                    prune_unused_assets=prune_unused_assets,
                    log_lines=log_lines,
                )
            finally:
                if staging_dir.exists():
                    shutil.rmtree(staging_dir, ignore_errors=True)
            duration_ms = round((time.perf_counter() - build_start) * 1000.0, 2)
            if result.get("ok"):
                LOGGER.info(
                    "Static build completed slot=%s ok=True duration_ms=%.2f pages=%d pruned=%d",
                    self.paths.site_key,
                    duration_ms,
                    int(result.get("pages_emitted", 0)),
                    len(result.get("pruned_assets") or ()),
                )
            else:
                LOGGER.warning(
                    "Static build aborted at Stage 8 slot=%s ok=False duration_ms=%.2f fluff=%d tokens=%d",
                    self.paths.site_key,
                    duration_ms,
                    len(result.get("fluff_violations") or ()),
                    len(result.get("token_violations") or ()),
                )
            return result

    def _prepare_build_parent_dir(self) -> None:
        """Perform prepare build parent dir on StaticSiteBuilder."""
        parent_dir = self.paths.builds_dir.parent
        parent_dir.mkdir(parents=True, exist_ok=True)
        for stale_dir in parent_dir.glob(".build_staging_*"):
            shutil.rmtree(stale_dir, ignore_errors=True)
        stale_prevs = sorted(
            (entry for entry in parent_dir.glob(".build_prev_*") if entry.is_dir()),
            key=lambda entry: entry.stat().st_mtime,
            reverse=True,
        )
        if not self.paths.builds_dir.exists() and stale_prevs:
            stale_prevs[0].rename(self.paths.builds_dir)
            stale_prevs = stale_prevs[1:]
        for stale_prev in stale_prevs:
            shutil.rmtree(stale_prev, ignore_errors=True)

    def _finalize_staged_build(
        self,
        staging_dir: Path,
        written_html_paths: List[Path],
        emitted: Dict[str, str],
        pruned_files: List[str],
        active_theme: str,
        theme_pack: str,
        log_lines: List[str],
    ) -> Dict[str, Any]:
        """Run Stage 8 secret scrubbing, linting, link checking, and staging promotion."""
        scrubbed = _scrub_emitted_secrets(staging_dir)
        if scrubbed:
            self._log(log_lines, f"Stage 8 WARN: Scrubbed secret values from {scrubbed} emitted file(s)")
        fluff_violations, token_violations = self._stage8_lint_outputs(
            written_html_paths, log_lines, target_dir=staging_dir, emitted_content=emitted
        )
        link_check = check_build_internal_links(staging_dir)
        if link_check.get("broken_count", 0):
            self._log(
                log_lines,
                f"Stage 8 WARN: Internal link check found {link_check['broken_count']} "
                f"broken reference(s) ({link_check['links_checked']} checked)",
            )
        else:
            self._log(
                log_lines,
                f"Stage 8 OK: Internal link check = 0 broken ({link_check['links_checked']} "
                f"checked across {link_check['files_scanned']} files)",
            )
        build_ok = not fluff_violations and not token_violations
        build_hash = ""
        build_diff: Dict[str, Any] = {}
        if build_ok:
            build_hash, build_diff = write_build_manifest_and_diff(
                staging_dir, self.paths.builds_dir, log_lines, self._log, link_check=link_check
            )
            promote_staging_dir(staging_dir, self.paths.builds_dir)
        else:
            self._log(log_lines, "Stage 8 ABORT: Preserved previous build/ after lint violations")
        return {
            "ok": build_ok,
            "pages_emitted": len(written_html_paths),
            "pruned_assets": pruned_files,
            "fluff_violations": fluff_violations,
            "token_violations": token_violations,
            "broken_links": link_check.get("broken_links", []),
            "link_check": link_check,
            "build_hash": build_hash,
            "build_diff": build_diff,
            "theme": active_theme,
            "theme_pack": theme_pack,
            "build_dir": str(self.paths.builds_dir),
            "log": log_lines,
        }

    def _execute_staged_build(
        self,
        snapshot: Dict[str, Any],
        staging_dir: Path,
        clean: bool,
        prune_unused_assets: bool,
        log_lines: List[str],
    ) -> Dict[str, Any]:
        """Execute staged build."""
        active_theme = snapshot["active_theme"]
        theme_pack = snapshot["theme_pack"]
        typography_preset = snapshot["typography_preset"]
        font_heading = snapshot["font_heading"]
        font_body = snapshot["font_body"]
        font_mono = snapshot["font_mono"]
        apps_enabled = snapshot["archetypes"].get("apps", True)
        if not clean:
            _copy_incremental_safe(self.paths.builds_dir, staging_dir)
        materialize_theme_and_assets(
            self.paths,
            clean,
            active_theme,
            log_lines,
            self._log,
            theme_pack=theme_pack,
            apps_enabled=apps_enabled,
            target_dir=staging_dir,
            assets=snapshot.get("assets", []),
            active_project_slugs={
                snapshot["build_ctx"].project_slug(proj[FIELDS.RECORD_UUID])
                for proj in snapshot.get("projects", [])
                if is_project_published(proj)
            },
            typography_preset=typography_preset,
            font_heading=font_heading,
            font_body=font_body,
            font_mono=font_mono,
        )
        emitted = self._stage4_render_archetypes(snapshot, log_lines)
        emitted.update(self._stage5_render_portal_and_feeds(snapshot))
        font_links_html = build_font_link_tags(
            typography_preset=typography_preset,
            font_heading=font_heading,
            font_body=font_body,
            font_mono=font_mono,
        )
        written_html_paths = self._write_emitted_pages(
            emitted,
            log_lines,
            target_dir=staging_dir,
            font_links_html=font_links_html,
        )
        if not clean:
            _prune_stale_incremental_html(staging_dir, written_html_paths)
            if not apps_enabled and (staging_dir / "standalone_apps").exists():
                shutil.rmtree(staging_dir / "standalone_apps", ignore_errors=True)
        pruned_files = prune_unused_build_assets(
            self.paths,
            emitted,
            active_theme,
            prune_unused_assets,
            log_lines,
            self._log,
            target_dir=staging_dir,
            assets=snapshot.get("assets", []),
        )
        self._stage7_emit_seo(snapshot, emitted, log_lines, target_dir=staging_dir)
        return self._finalize_staged_build(
            staging_dir, written_html_paths, emitted, pruned_files, active_theme, theme_pack, log_lines
        )

    # ------------------------------------------------------------------
    # Stage 1: MFDB v1.40 Integrity Pre-Flight
    # ------------------------------------------------------------------
    def _stage1_verify(self, log_lines: List[str]) -> List[Dict[str, Any]]:
        """Perform stage1 verify on StaticSiteBuilder."""
        verify_errors = self.db.deep_verify()
        if verify_errors:
            self._log(log_lines, f"Stage 1 ABORT: mfdb_core_deep_verify found {len(verify_errors)} errors")
        else:
            self._log(log_lines, "Stage 1 OK: mfdb_core_deep_verify 0 errors")
        return verify_errors

    # ------------------------------------------------------------------
    # Stage 3: Read-Only Indexed Snapshot
    # ------------------------------------------------------------------
    def _load_snapshot_tables(self) -> Dict[str, Any]:
        """Load and normalize all Format 105 entity tables for a static build snapshot."""
        default_cat = ensure_default_editorial_category(self.db)
        categories = self.db.load_records("Category")
        known_cat_uuids = {cat[FIELDS.RECORD_UUID] for cat in categories}
        nav_links = sorted(self.db.load_records("NavLink"), key=lambda row: safe_int(row.get(FIELDS.NAV_ORDER), 0))
        social_links = sorted(
            self.db.load_records("SocialLink"), key=lambda row: safe_int(row.get(FIELDS.SOCIAL_ORDER), 0)
        )
        ad_units = [ad for ad in self.db.load_records("AdUnit") if ad.get(FIELDS.AD_ACTIVE)]
        archetypes = {
            arch[FIELDS.ARCH_ID]: bool(arch.get(FIELDS.ARCH_ENABLED, True))
            for arch in self.db.load_records("ArchetypeRegistry")
        }
        try:
            bulletins = self.db.load_records("BulletinRecord")
        except (FileNotFoundError, KeyError) as exc:
            LOGGER.warning("BulletinRecord table unavailable during build; defaulting to empty list: %s", exc)
            bulletins = []
        pages = self.db.load_records("PageRecord")
        for page_row in pages:
            if (
                not page_row.get(FIELDS.PAGE_CAT_UUID_FK)
                or page_row.get(FIELDS.PAGE_CAT_UUID_FK) not in known_cat_uuids
            ):
                page_row[FIELDS.PAGE_CAT_UUID_FK] = default_cat[FIELDS.RECORD_UUID]
        return {
            "categories": categories,
            "authors": self.db.load_records("AuthorProfile"),
            "assets": self.db.load_records("MediaAsset"),
            "nav_links": nav_links,
            "social_links": social_links,
            "ad_units": ad_units,
            "archetypes": archetypes,
            "bulletins": bulletins,
            "pages": pages,
            "documents": self.db.load_records("DocumentRecord"),
            "specs": self.db.load_records("SpecificationMetadata"),
            "projects": self.db.load_records("ProjectShowcase"),
            "videos": self.db.load_records("ExternalMedia"),
            "playlists": self.db.load_records("MediaPlaylist"),
            "apps": self.db.load_records("StandaloneApp"),
        }

    def _build_stage3_context(
        self,
        theme_pack: str,
        active_theme: str,
        site_config: Dict[str, str],
        tables: Dict[str, Any],
        assets_by_uuid: Dict[str, Dict[str, Any]],
        videos_by_slug: Dict[str, Dict[str, Any]],
        private_video_urls: Set[str],
        gallery_images: List[Dict[str, Any]],
        gallery_albums_by_slug: Dict[str, Any],
        gallery_images_by_slug: Dict[str, Any],
        nav_gates: Dict[str, bool],
        unresolved_video_slugs: List[str],
    ) -> BuildContext:
        """Assemble the read-only BuildContext for Stage 4/5 static rendering."""
        extra_embed_hosts = str(site_config.get("video_embed_hosts", ""))
        nav_links = tables["nav_links"]
        social_links = tables["social_links"]
        ad_units = tables["ad_units"]
        return BuildContext(
            templates_dir=self.paths.theme_templates_dir(theme_pack),
            theme_name=active_theme,
            site_title=site_config.get("site_title", "IntegrityCMS"),
            site_description=site_config.get("site_description", ""),
            base_url=site_config.get("base_url") or "",
            bulletins=tables["bulletins"],
            site_config=site_config,
            social_links=social_links,
            nav_links_builder=lambda rel_prefix: self._render_nav_html(nav_links, rel_prefix, nav_gates),
            social_links_html=self._render_social_html(social_links),
            ad_builder=lambda zone, rel_prefix: self._render_ads_html(ad_units, assets_by_uuid, zone, rel_prefix),
            categories_by_uuid={cat[FIELDS.RECORD_UUID]: cat for cat in tables["categories"]},
            authors_by_uuid={author[FIELDS.RECORD_UUID]: author for author in tables["authors"]},
            assets_by_uuid=assets_by_uuid,
            projects_by_uuid={proj[FIELDS.RECORD_UUID]: proj for proj in tables["projects"]},
            documents_by_uuid={doc[FIELDS.RECORD_UUID]: doc for doc in tables["documents"]},
            videos_by_slug=videos_by_slug,
            private_video_urls=private_video_urls,
            private_gallery_asset_uuids={
                str(item[FIELDS.RECORD_UUID])
                for item in gallery_images
                if normalize_gallery_visibility(item["gallery_meta"].get("visibility")) == "private"
            },
            video_embed_resolver=lambda body_html, rel_prefix: expand_video_shortcodes(
                body_html,
                videos_by_slug,
                rel_prefix=rel_prefix,
                extra_embed_hosts=extra_embed_hosts,
                unresolved_sink=unresolved_video_slugs,
            ),
            gallery_embed_resolver=lambda body_html, rel_prefix: expand_gallery_shortcodes(
                body_html,
                gallery_albums_by_slug,
                gallery_images_by_slug,
                rel_prefix=rel_prefix,
                unresolved_sink=unresolved_video_slugs,
            ),
            read_body=self.db.read_content_body,
            slots={
                "home_slot": site_config.get("home_slot", "scaffold_master_index.html"),
                "article_slot": site_config.get("article_slot", "scaffold_blog_post.html"),
                "category_slot": site_config.get("category_slot", "scaffold_category_feed.html"),
                "projects_slot": site_config.get("projects_slot", "scaffold_project_showcase.html"),
            },
        )

    def _stage3_load_snapshot(self, log_lines: List[str]) -> Dict[str, Any]:
        """Perform stage3 load snapshot on StaticSiteBuilder."""
        site_config = self.db.get_site_config_map()
        active_theme = normalize_theme(site_config.get("active_theme", "dark"))
        raw_pack = sanitize_theme_pack(site_config.get("theme_pack", "default"))
        theme_pack = raw_pack if raw_pack in self.paths.list_theme_packs() else "default"
        typography_preset = sanitize_typography_preset(site_config.get("typography_preset", "default"))
        font_heading = normalize_font_choice(site_config.get("font_heading", "default"), kind="sans")
        font_body = normalize_font_choice(site_config.get("font_body", "default"), kind="sans")
        font_mono = normalize_font_choice(site_config.get("font_mono", "default"), kind="mono")

        tables = self._load_snapshot_tables()
        categories, authors, assets = tables["categories"], tables["authors"], tables["assets"]
        nav_links, social_links, ad_units = tables["nav_links"], tables["social_links"], tables["ad_units"]
        archetypes, bulletins, pages = tables["archetypes"], tables["bulletins"], tables["pages"]
        documents, specs, projects = tables["documents"], tables["specs"], tables["projects"]
        videos, playlists, apps = tables["videos"], tables["playlists"], tables["apps"]

        assets_by_uuid = {asset[FIELDS.RECORD_UUID]: asset for asset in assets}
        pages_by_project = self._group_published_pages_by_project(pages)
        bulletins_by_project = self._group_published_bulletins_by_project(bulletins)
        video_bodies, videos_by_slug, private_video_urls = self._build_video_embed_index(videos, assets_by_uuid)
        gallery_images, images_by_uuid, gallery_images_by_slug = self._index_gallery_images(assets)
        video_playlists, image_albums, gallery_albums_by_slug = self._partition_playlists_and_albums(
            playlists, images_by_uuid
        )
        nav_gates = self._nav_archetype_gates(archetypes, site_config)
        unresolved_video_slugs: List[str] = []

        build_ctx = self._build_stage3_context(
            theme_pack, active_theme, site_config, tables, assets_by_uuid,
            videos_by_slug, private_video_urls, gallery_images,
            gallery_albums_by_slug, gallery_images_by_slug, nav_gates, unresolved_video_slugs,
        )
        self._log(log_lines, "Stage 3 OK: Built read-only indexed snapshot")
        return {
            "site_config": site_config,
            "active_theme": active_theme,
            "theme_pack": theme_pack,
            "typography_preset": typography_preset,
            "font_heading": font_heading,
            "font_body": font_body,
            "font_mono": font_mono,
            "archetypes": archetypes,
            "build_ctx": build_ctx,
            "categories": categories,
            "authors": authors,
            "assets": assets,
            "bulletins": bulletins,
            "pages": pages,
            "documents": documents,
            "specs_by_doc": (
                {spec[FIELDS.SPEC_DOC_UUID_FK]: spec for spec in specs if spec.get(FIELDS.SPEC_DOC_UUID_FK)}
            ),
            "projects": projects,
            "pages_by_project": pages_by_project,
            "bulletins_by_project": bulletins_by_project,
            "videos": videos,
            "video_bodies": video_bodies,
            "unresolved_video_slugs": unresolved_video_slugs,
            "playlists": video_playlists,
            "image_albums": image_albums,
            "gallery_images": gallery_images,
            "apps": apps,
        }

    @staticmethod
    def _nav_archetype_gates(archetypes: Dict[str, bool], site_config: Dict[str, str]) -> Dict[str, bool]:
        """Perform nav archetype gates on StaticSiteBuilder."""
        gates = dict(archetypes)
        feed_public = (
            str(site_config.get("video_feed_public", "true")).strip().lower()
            not in ("0", "false", "no", "off")
        )
        if not feed_public:
            gates["video_hub"] = False
        gallery_public = str(site_config.get(
            "gallery_feed_public",
            "true"
        )).strip().lower() not in ("0", "false", "no", "off")
        if not gallery_public:
            gates["image_gallery"] = False
        return gates

    def _index_gallery_images(
        self,
        assets: List[Dict[str, Any]],
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]]]:
        """Index gallery images."""
        gallery_images: List[Dict[str, Any]] = []
        images_by_uuid: Dict[str, Dict[str, Any]] = {}
        images_by_slug: Dict[str, Dict[str, Any]] = {}
        for asset in assets:
            if asset.get(FIELDS.ASSET_IS_BRAND_DEFAULT):
                continue
            if str(asset.get(FIELDS.ASSET_MEDIA_TYPE) or "").strip().lower() not in ("image", "gif"):
                continue
            if str(asset.get(FIELDS.ASSET_DOMAIN) or "content").strip().lower() not in ("content", "external"):
                continue
            item = dict(asset)
            meta = decode_image_metadata(self.db.read_content_body(str(asset[FIELDS.RECORD_UUID])))
            item["gallery_meta"] = meta
            slug_key = image_slug_for_asset(item, meta)
            item["gallery_slug"] = slug_key
            gallery_images.append(item)
            images_by_uuid[str(asset[FIELDS.RECORD_UUID])] = item
            if normalize_gallery_visibility(meta.get("visibility")) != "private":
                images_by_slug[slug_key] = item
        return gallery_images, images_by_uuid, images_by_slug

    def _partition_playlists_and_albums(
        self,
        playlists: List[Dict[str, Any]],
        images_by_uuid: Dict[str, Dict[str, Any]],
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
        """Perform partition playlists and albums on StaticSiteBuilder."""
        video_playlists: List[Dict[str, Any]] = []
        image_albums: List[Dict[str, Any]] = []
        albums_by_slug: Dict[str, Dict[str, Any]] = {}
        for pl_row in playlists:
            body_doc = self.db.read_content_body(str(pl_row[FIELDS.RECORD_UUID]))
            if not is_image_album_body(body_doc):
                video_playlists.append(pl_row)
                continue
            album_item = dict(pl_row)
            album_meta = decode_album_metadata(body_doc)
            try:
                raw_ids = json.loads(str(pl_row.get(FIELDS.PLAYLIST_EXTMEDIA_UUIDS_JSON) or "[]"))
                asset_ids = (
                    [str(uid).strip() for uid in raw_ids if str(uid).strip()] if isinstance(raw_ids, list) else []
                )
            except (ValueError, TypeError):
                asset_ids = []
            resolved_items = [
                images_by_uuid[uid]
                for uid in asset_ids
                if uid in images_by_uuid
                and normalize_gallery_visibility(images_by_uuid[uid]["gallery_meta"].get("visibility")) != "private"
            ]
            album_item["album_meta"] = album_meta
            album_item["items"] = resolved_items
            image_albums.append(album_item)
            if normalize_gallery_visibility(album_meta.get("visibility")) != "private":
                album_slug = (
                    sanitize_slug(str(pl_row.get(FIELDS.PLAYLIST_SLUG)
                    or pl_row.get(FIELDS.PLAYLIST_TITLE) or pl_row[FIELDS.RECORD_UUID]))
                )
                albums_by_slug[album_slug] = album_item
        return video_playlists, image_albums, albums_by_slug

    def _build_video_embed_index(
        self,
        videos: List[Dict[str, Any]],
        assets_by_uuid: Dict[str, Dict[str, Any]],
    ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], Set[str]]:
        """Build video embed index."""
        video_bodies: Dict[str, Dict[str, Any]] = {}
        videos_by_slug: Dict[str, Dict[str, Any]] = {}
        private_video_urls: Set[str] = set()
        for video_record in videos:
            rec_uuid = str(video_record[FIELDS.RECORD_UUID])
            body_doc = self.db.read_content_body(rec_uuid)
            video_bodies[rec_uuid] = body_doc
            video_meta = decode_video_metadata(body_doc)
            if normalize_video_visibility(video_meta.get("visibility")) == "private":
                for candidate_url in (video_record.get(FIELDS.EXTMEDIA_URL), video_meta.get("source_url")):
                    cleaned_url = str(candidate_url or "").strip()
                    if cleaned_url:
                        private_video_urls.add(cleaned_url)
                continue
            slug_key = sanitize_slug(video_record.get(FIELDS.EXTMEDIA_SLUG), fallback=sanitize_slug(rec_uuid))
            poster_asset = assets_by_uuid.get(str(video_record.get(FIELDS.EXTMEDIA_THUMB_ASSET_FK) or ""), {})
            local_asset = assets_by_uuid.get(str(video_meta.get("local_asset_fk") or ""), {})
            videos_by_slug[slug_key] = {
                "record": video_record,
                "meta": video_meta,
                "slug": slug_key,
                "poster_filename": str(poster_asset.get(FIELDS.ASSET_FILENAME) or ""),
                "local_filename": str(local_asset.get(FIELDS.ASSET_FILENAME) or ""),
            }
        return video_bodies, videos_by_slug, private_video_urls

    @staticmethod
    def _group_published_pages_by_project(pages: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
        """Group published pages by project."""
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for page_record in pages:
            if not is_published_status(page_record.get(FIELDS.PAGE_STATUS)):
                continue
            proj_uuid = page_record.get(FIELDS.PAGE_PROJECT_UUID_FK)
            if proj_uuid:
                grouped.setdefault(proj_uuid, []).append(page_record)
        for proj_pages in grouped.values():
            proj_pages.sort(
                key=lambda row: pacific_sort_key(effective_page_timestamp(row)),
                reverse=True,
            )
        return grouped

    @staticmethod
    def _group_published_bulletins_by_project(bulletins: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
        """Group published bulletins by project."""
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for bulletin_record in bulletins:
            if not is_published_status(bulletin_record.get(FIELDS.BULLETIN_STATUS)):
                continue
            proj_uuid = bulletin_record.get(FIELDS.BULLETIN_PROJECT_UUID_FK)
            if proj_uuid:
                grouped.setdefault(proj_uuid, []).append(bulletin_record)
        for proj_bulletins in grouped.values():
            proj_bulletins.sort(
                key=lambda row: pacific_sort_key(
                    row.get(FIELDS.BULLETIN_UPDATED_AT) or row.get(FIELDS.BULLETIN_CREATED_AT) or ""
                ),
                reverse=True,
            )
        return grouped

    @staticmethod
    def _render_nav_html(
        nav_links: List[Dict[str, Any]],
        rel_prefix: str,
        archetypes: Dict[str, bool] | None = None,
    ) -> str:
        """Render nav html."""
        if nav_links:
            items = []
            has_home_link = False
            for link in nav_links:
                raw_url = sanitize_url(link.get(FIELDS.NAV_TARGET_URL), allow_relative=True, default="#")
                normalized_target = raw_url.lstrip("./").rstrip("/")
                label_text = str(link.get(FIELDS.NAV_DISPLAY_LABEL) or "")
                if normalized_target in ("", "index.html") or label_text.strip().lower() == "home":
                    has_home_link = True
                if not raw_url.startswith(("http://", "https://", "/", "#")):
                    raw_url = f"{rel_prefix}{raw_url}"
                items.append(
                    f'<a href="{escape_user_text(raw_url, quote=True)}">{escape_user_text(label_text)}</a>'
                )
            if not has_home_link:
                items.insert(0, f'<a href="{rel_prefix}index.html">Home</a>')
            return "".join(items)
        gates = archetypes or {}
        default_links = (
            ("index.html", "Home", None),
            ("blog/index.html", "Blog", "editorial"),
            ("docs/index.html", "Docs", "documentation"),
            ("projects/index.html", "Projects", "portfolio"),
            ("videos/index.html", "Videos", "video_hub"),
            ("gallery/index.html", "Gallery", "image_gallery"),
            ("apps/index.html", "Apps", "apps"),
        )
        return "".join(
            f'<a href="{rel_prefix}{path}">{label}</a>'
            for path, label, tax_key in default_links
            if tax_key is None or gates.get(tax_key, True)
        )

    @staticmethod
    def _render_social_html(social_links: List[Dict[str, Any]]) -> str:
        """Render social html."""
        return " ".join(
            '<a class="becss-pill" href="'
            + escape_user_text(
                sanitize_url(link.get(FIELDS.SOCIAL_TARGET_URL), allow_relative=False, default="#"),
                quote=True,
            )
            + '">'
            f'{escape_user_text(link.get(FIELDS.SOCIAL_PLATFORM_NAME) or "")}</a>'
            for link in social_links
        )

    @staticmethod
    def _render_ads_html(
        ad_units: List[Dict[str, Any]],
        assets_by_uuid: Dict[str, Dict[str, Any]],
        zone: str,
        rel_prefix: str,
    ) -> str:
        """Render ads html."""
        chunks = []
        for ad_unit in ad_units:
            if (ad_unit.get(FIELDS.AD_ZONE) or "").lower() != zone:
                continue
            banner_name = assets_by_uuid.get(
                ad_unit.get(FIELDS.AD_BANNER_ASSET_FK) or "",
                {}
            ).get(FIELDS.ASSET_FILENAME)
            target_url = escape_user_text(
                sanitize_url(ad_unit.get(FIELDS.AD_TARGET_URL), allow_relative=True, default="#"),
                quote=True
            )
            label = escape_user_text(ad_unit.get(FIELDS.AD_NAME) or "Sponsor")
            banner_src = resolve_asset_public_src(banner_name, rel_prefix) if banner_name else ""
            if banner_src:
                chunks.append(
                    f'<div class="becss-hero"><a href="{target_url}">'
                    f'<img src="{escape_user_text(banner_src, quote=True)}" alt="{label}"></a></div>'
                )
            else:
                chunks.append(f'<div class="becss-bulletin"><a href="{target_url}">{label}</a></div>')
        return "\n".join(chunks)

    # ------------------------------------------------------------------
    # Stage 4: Polymorphic Strategy Rendering
    # ------------------------------------------------------------------
    def _stage4_render_archetypes(self, snapshot: Dict[str, Any], log_lines: List[str]) -> Dict[str, str]:
        """Perform stage4 render archetypes on StaticSiteBuilder."""
        build_ctx: BuildContext = snapshot["build_ctx"]
        archetypes: Dict[str, bool] = snapshot["archetypes"]
        emitted: Dict[str, str] = {}

        if archetypes.get("editorial", True):
            emitted.update(EditorialRenderer().render(build_ctx, snapshot["pages"]))
        if archetypes.get("documentation", True):
            emitted.update(DocumentRenderer().render(build_ctx, snapshot["documents"], snapshot["specs_by_doc"]))
        if archetypes.get("portfolio", True):
            emitted.update(
                PortfolioRenderer().render(
                    build_ctx,
                    snapshot["projects"],
                    snapshot["pages_by_project"],
                    bulletins_by_project=snapshot.get("bulletins_by_project"),
                )
            )
        if archetypes.get("video_hub", True):
            emitted.update(VideoHubRenderer().render(
                build_ctx,
                snapshot["videos"],
                snapshot["playlists"],
                video_bodies=snapshot.get("video_bodies")
            ))
        if archetypes.get("apps", True):
            emitted.update(AppsRenderer().render(build_ctx, snapshot["apps"]))

        unresolved_slugs = snapshot.get("unresolved_video_slugs") or []
        if unresolved_slugs:
            self._log(
                log_lines,
                f"Stage 4 WARN: Skipped {len(unresolved_slugs)} unresolved/private [[video:...]] shortcode(s): "
            f"{unresolved_slugs}")
        self._log(log_lines, f"Stage 4 OK: Rendered {len(emitted)} archetype pages")
        return emitted

    # ------------------------------------------------------------------
    # Stage 5: Master Portal, Category Feeds, Authors, Gallery & 404
    # ------------------------------------------------------------------
    def _stage5_render_portal_and_feeds(self, snapshot: Dict[str, Any]) -> Dict[str, str]:
        """Perform stage5 render portal and feeds on StaticSiteBuilder."""
        emitted: Dict[str, str] = {}
        emitted["index.html"] = self._render_master_index(snapshot)
        emitted.update(render_bulletins_archive_pages(snapshot["build_ctx"], snapshot["bulletins"]))
        emitted.update(render_category_feeds(snapshot))
        emitted.update(render_author_profiles(snapshot))
        emitted.update(render_gallery_and_media(snapshot))
        emitted["404.html"] = self._render_404(snapshot["build_ctx"])
        return emitted

    def _render_home_category_bar(
        self,
        categories: List[Dict[str, Any]],
        archetypes: Dict[str, bool],
    ) -> str:
        """Render home category bar."""
        active_categories = sorted(
            [
                cat
                for cat in categories
                if cat.get(FIELDS.CAT_ACTIVE, True)
                and (cat.get(FIELDS.CAT_ARCHETYPE_ID) or "editorial").strip().lower() == "editorial"
                and archetypes.get("editorial", True)
            ],
            key=lambda cat: (safe_int(cat.get(FIELDS.CAT_ORDER), 0), (cat.get(FIELDS.CAT_NAME) or "").lower()),
        )
        pills = ['<a class="becss-pill is-active" href="index.html">All</a>']
        for cat in active_categories:
            slug = sanitize_slug(cat.get(FIELDS.CAT_SLUG), fallback=sanitize_slug(cat[FIELDS.RECORD_UUID]))
            pills.append(
                f'<a class="becss-pill" href="category/{slug}/index.html">'
                f'{escape_user_text(cat.get(FIELDS.CAT_NAME) or "")}</a>'
            )
        return f'<nav class="becss-pills" aria-label="Categories">{"".join(pills)}</nav>'

    @staticmethod
    def _select_home_featured_pages(
        published_pages: List[Dict[str, Any]],
        home_cfg: Dict[str, Any],
        consumed_uuids: List[str],
    ) -> List[Dict[str, Any]]:
        """Select home featured pages."""
        selected = list(published_pages)
        if home_cfg["featured_mode"] == "category_filtered" and home_cfg["featured_category_uuid"]:
            target_cat = home_cfg["featured_category_uuid"]
            selected = [page_item for page_item in selected if page_item.get(FIELDS.PAGE_CAT_UUID_FK) == target_cat]
        if home_cfg["exclude_top_ids"] and consumed_uuids:
            excluded = set(consumed_uuids)
            filtered = [page_item for page_item in selected if page_item.get(FIELDS.RECORD_UUID) not in excluded]
            if filtered:
                selected = filtered
        return selected[: home_cfg["featured_limit"]]

    def _render_master_index(self, snapshot: Dict[str, Any]) -> str:
        """Render master index."""
        build_ctx: BuildContext = snapshot["build_ctx"]
        site_config = snapshot["site_config"]
        archetypes: Dict[str, bool] = snapshot["archetypes"]
        home_cfg = parse_home_layout_config(site_config)

        published_pages = [
            page_item
            for page_item in (snapshot["pages"] if archetypes.get("editorial", True) else [])
            if is_published_status(page_item.get(FIELDS.PAGE_STATUS))
        ]
        published_pages.sort(
            key=lambda page_item: pacific_sort_key(effective_page_timestamp(page_item)),
            reverse=True,
        )

        top_html, consumed_uuids = (
            render_home_widget("home_top_8x3", home_cfg["top_type"], home_cfg["top_config"], build_ctx, published_pages)
            if home_cfg["top_enabled"]
            else ("", [])
        )
        left_html, _ = render_home_widget(
            "home_mid_left_4x4", home_cfg["mid_left_type"], home_cfg["mid_left_config"], build_ctx, published_pages
        )
        right_html, _ = render_home_widget(
            "home_mid_right_4x4", home_cfg["mid_right_type"], home_cfg["mid_right_config"], build_ctx, published_pages
        )
        mid_slots = [block for block in (left_html, right_html) if block]
        mid_row_html = (
            f'<section class="becss-home-zone--4x4-row" aria-label="Featured Callouts">{"".join(mid_slots)}</section>'
            if mid_slots
            else ""
        )

        featured_pages = self._select_home_featured_pages(published_pages, home_cfg, consumed_uuids)
        featured_list_html = render_featured_posts_list(featured_pages, build_ctx)

        section_head = f'<h2 class="becss-home-section-head">{escape_user_text(home_cfg["featured_heading"])}</h2>'
        category_bar_html = section_head + self._render_home_category_bar(snapshot["categories"], archetypes)
        tokens = build_ctx.base_tokens("", build_ctx.site_description)
        custom_section_html = render_home_custom_section(home_cfg, build_ctx, published_pages)
        tokens.update(
            {
                "HOME_TOP_8X3": top_html,
                "HOME_CUSTOM_SECTION": custom_section_html,
                "HOME_MID_4X4_ROW": mid_row_html,
                "HOME_CATEGORY_BAR": category_bar_html,
                "FEATURED_GRID": featured_list_html,
            }
        )
        return render_template(build_ctx.load_template(build_ctx.slots["home_slot"]), tokens, strict=True)

    @staticmethod
    def _render_404(build_ctx: BuildContext) -> str:
        """Render 404."""
        tokens = build_ctx.base_tokens("", "Page Not Found")
        tokens.update({
            "BREADCRUMBS": '<a href="index.html">Home</a> / <span>404</span>',
            "ERROR_HEADING": "Not Found",
            "HOME_LABEL": "Return Home"
        })
        return render_template(build_ctx.load_template("scaffold_404.html"), tokens, strict=True)

    def _write_emitted_pages(
        self,
        emitted: Dict[str, str],
        log_lines: List[str],
        target_dir: Path | None = None,
        font_links_html: str = "",
    ) -> List[Path]:
        """Write emitted pages."""
        out_root = target_dir or self.paths.builds_dir
        written_paths: List[Path] = []
        skipped_unchanged = 0
        for rel_path, content in emitted.items():
            if (
                font_links_html and rel_path.endswith(".html")
                and "</head>" in content and font_links_html not in content
            ):
                content = content.replace("</head>", f"{font_links_html}\n</head>", 1)
            if rel_path.endswith(".html"):
                content = content.replace(
                    '<span class="becss-topbar__brand-mark" aria-hidden="true"></span>IntegrityCMS',
                    '<span class="becss-topbar__brand-mark" aria-hidden="true"></span>'
                    'Integrity<span class="becss-brand-accent">CMS</span>',
                ).replace(
                    '<span class="becss-footer__brand">IntegrityCMS</span>',
                    '<span class="becss-footer__brand">Integrity<span class="becss-brand-accent">CMS</span></span>',
                )
            out_file = self.paths.resolve_confined(rel_path, out_root)
            out_file.parent.mkdir(parents=True, exist_ok=True)
            encoded_html = content.encode("utf-8")
            if out_file.is_file() and not out_file.is_symlink():
                try:
                    existing_hash = hashlib.sha256(out_file.read_bytes()).digest()
                    if existing_hash == hashlib.sha256(encoded_html).digest():
                        skipped_unchanged += 1
                        written_paths.append(out_file)
                        continue
                except OSError as exc:
                    LOGGER.debug("Incremental hash read skipped for %s: %s", out_file, exc)
            out_file.write_bytes(encoded_html)
            written_paths.append(out_file)
        self._log(
            log_lines,
            f"Stage 5 OK: Emitted {len(written_paths)} total HTML pages (unchanged skipped: {skipped_unchanged})",
        )
        return written_paths

    # ------------------------------------------------------------------
    # Stage 7-8: SEO & Fluff/Token Linter Gate
    # ------------------------------------------------------------------
    def _build_syndication_items(self, snapshot: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Build syndication items."""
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
                fallback=sanitize_slug(page_record[FIELDS.RECORD_UUID])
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


    def _search_items_editorial(self, snapshot: Dict[str, Any], emitted: Dict[str, str]) -> List[Dict[str, Any]]:
        """Perform search items editorial on StaticSiteBuilder."""
        if not (snapshot.get("archetypes") or {}).get("editorial", True):
            return []
        items: List[Dict[str, Any]] = []
        for synd_item in self._build_syndication_items(snapshot):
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

    def _search_items_documents(self, snapshot: Dict[str, Any], emitted: Dict[str, str]) -> List[Dict[str, Any]]:
        """Perform search items documents on StaticSiteBuilder."""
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
                fallback=sanitize_slug(doc_record[FIELDS.RECORD_UUID])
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

    def _search_items_projects(self, snapshot: Dict[str, Any], emitted: Dict[str, str]) -> List[Dict[str, Any]]:
        """Perform search items projects on StaticSiteBuilder."""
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

    def _search_items_videos(self, snapshot: Dict[str, Any], emitted: Dict[str, str]) -> List[Dict[str, Any]]:
        """Perform search items videos on StaticSiteBuilder."""
        if not (snapshot.get("archetypes") or {}).get("video_hub", True):
            return []
        items: List[Dict[str, Any]] = []
        for vid_record in snapshot.get("videos", []):
            vid_meta = decode_video_metadata(vid_record.get("extmedia_description") or "")
            if normalize_video_visibility(vid_meta.get("visibility")) != "public":
                continue
            vid_slug = sanitize_slug(
                vid_record.get(FIELDS.EXTMEDIA_SLUG),
                fallback=sanitize_slug(vid_record[FIELDS.RECORD_UUID])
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

    def _search_items_bulletins(self, snapshot: Dict[str, Any], emitted: Dict[str, str]) -> List[Dict[str, Any]]:
        """Perform search items bulletins on StaticSiteBuilder."""
        if not (snapshot.get("archetypes") or {}).get("editorial", True) or "bulletins/index.html" not in emitted:
            return []
        items: List[Dict[str, Any]] = []
        for bul_record in snapshot.get("bulletins", []):
            if not is_published_status(bul_record.get(FIELDS.BULLETIN_STATUS)):
                continue
            bul_slug = sanitize_slug(
                bul_record.get(FIELDS.BULLETIN_SLUG),
                fallback=sanitize_slug(bul_record[FIELDS.RECORD_UUID])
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

    def _build_search_index_items(
        self,
        snapshot: Dict[str, Any],
        emitted: Dict[str, str],
    ) -> List[Dict[str, Any]]:
        """Build search index items."""
        return (
            self._search_items_editorial(snapshot, emitted)
            + self._search_items_documents(snapshot, emitted)
            + self._search_items_projects(snapshot, emitted)
            + self._search_items_videos(snapshot, emitted)
            + self._search_items_bulletins(snapshot, emitted)
        )

    def _stage7_emit_seo(
        self,
        snapshot: Dict[str, Any],
        emitted: Dict[str, str],
        log_lines: List[str],
        target_dir: Path | None = None,
    ) -> None:
        """Perform stage7 emit seo on StaticSiteBuilder."""
        out_root = target_dir or self.paths.builds_dir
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
        syndication_items = self._build_syndication_items(snapshot)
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
            generate_sitemap_xml(base_url, sitemap_routes, route_lastmods=route_lastmods), encoding="utf-8"
        )
        (out_root / "robots.txt").write_text(generate_robots_txt(base_url, robots_policy), encoding="utf-8")
        (out_root / "feed.xml").write_text(
            generate_rss_xml(base_url, site_title, site_description, syndication_items), encoding="utf-8"
        )
        (out_root / "feed.json").write_text(
            generate_json_feed(base_url, site_title, site_description, syndication_items), encoding="utf-8"
        )
        search_items = self._build_search_index_items(snapshot, emitted)
        (out_root / "search-index.json").write_text(
            generate_search_index_json(search_items, site_title=site_title),
            encoding="utf-8",
        )
        (out_root / "_headers").write_text(PUBLIC_SITE_HEADERS, encoding="utf-8")
        self._emit_root_favicon(out_root)
        self._log(
            log_lines,
            f"Stage 7 OK: Wrote sitemap.xml, robots.txt, feed.xml, feed.json, search-index.json ({len(search_items)} "
            "items), _headers, and favicon.ico",
        )

    def _emit_root_favicon(self, out_root: Path) -> None:
        """Emit a root favicon.ico from the active branding icon so browsers never 404 on /favicon.ico."""
        favicon_dest = out_root / "favicon.ico"
        branding_dir = out_root / "assets" / "branding"
        candidates = [
            branding_dir / "integrity_cms_icon.png",
            branding_dir / "bejson_brand_3_icon.jpeg",
            branding_dir / "bejson_brand_3_icon.png",
        ]
        source_icon = next((candidate_path for candidate_path in candidates if candidate_path.is_file()), None)
        if source_icon is not None:
            try:
                from PIL import Image  # type: ignore

                with Image.open(source_icon) as img:
                    img.convert("RGBA").resize((32, 32), Image.Resampling.LANCZOS).save(
                        favicon_dest, format="ICO", sizes=[(32, 32)]
                    )
                return
            except (ImportError, OSError, ValueError) as exc:
                LOGGER.warning("Unable to generate favicon.ico from %s: %s", source_icon.name, exc)
        if not favicon_dest.is_file():
            favicon_dest.write_bytes(
                bytes.fromhex(
                    "00000100010001010000010020003000000016000000"
                    "28000000010000000200000001002000000000000400000000000000000000000000000000000000"
                    "2626deff00000000"
                )
            )

    def _stage8_lint_outputs(
        self,
        written_html_paths: List[Path],
        log_lines: List[str],
        target_dir: Path | None = None,
        emitted_content: Dict[str, str] | None = None,
    ) -> Tuple[Dict[str, List[str]], Dict[str, List[str]]]:
        """Perform stage8 lint outputs on StaticSiteBuilder."""
        out_root = target_dir or self.paths.builds_dir
        fluff_violations: Dict[str, List[str]] = {}
        token_violations: Dict[str, List[str]] = {}
        for html_file in written_html_paths:
            rel_posix = html_file.relative_to(out_root).as_posix()
            fluff_hits = [
                hit
                for hit in audit_template(html_file)
                if _classify_fluff_finding(hit) not in STAGE8_EXEMPT_FLUFF_RULES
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
        self._log(log_lines, f"Stage 8 OK: audit_template + token check = {total} violations")
        return fluff_violations, token_violations

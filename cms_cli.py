#!/usr/bin/env python3
# Domains: [global, python, data_bejson, branding, libraries_105]
"""
IntegrityCMS Headless CLI.
Provides full Flask-free administrative control parity across internal1..5 and external1..5 slots:
status, build, build-log, export-zip, preview, deploy, reset, lint, check-links, config, snapshot,
sites, theme, taxonomies, categories, authors, pages, bulletins, media, docs, projects, videos,
gallery, nav, social, ads, widgets, and apps.
"""

from __future__ import annotations

from typing import List

# RELATIONAL_ID: 0e4aa6f9-06d3-40a8-960f-75df84212ead
from src.infra.inf_version import get_project_version

VERSION = get_project_version()

import argparse
import json
import logging
import sys
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from src.lib import ensure_libraries_105

ensure_libraries_105()
from scaffold_fluff_linter import audit_template

from src.domain.dom_link_checker import check_build_internal_links
from src.domain.dom_security import sanitize_theme_pack, sanitize_typography_preset
from src.domain.dom_theme_engine import normalize_font_choice
from src.infra.inf_logging import configure_logging, reset_log_context, set_log_context
from src.infra.inf_paths import CMSPaths
from src.services.svc_cli_admin import (
    run_cli_apps,
    run_cli_authors,
    run_cli_build_log,
    run_cli_bulletins,
    run_cli_categories,
    run_cli_chrome,
    run_cli_config,
    run_cli_export_zip,
    run_cli_gallery,
    run_cli_snapshot,
    run_cli_status,
    run_cli_taxonomies,
    run_cli_videos,
    run_cli_widgets,
)
from src.services.svc_cli_crud import run_cli_docs, run_cli_media, run_cli_pages, run_cli_projects
from src.services.svc_cloudflare import deploy_to_cloudflare_pages
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms, factory_reset
from src.services.svc_preview_server import PreviewServerManager
from src.services.svc_site_builder import StaticSiteBuilder
from src.services.svc_site_registry import SiteRegistryService
from src.services.svc_themes import clone_theme_pack, list_theme_packs_info


LOGGER = logging.getLogger("src.cms_cli")


def _write_stdout(text: str) -> None:
    """Write a line to stdout without using bare print()."""
    sys.stdout.write(text + "\n")


def _write_stderr(text: str) -> None:
    """Write a line to stderr without using bare print()."""
    sys.stderr.write(text + "\n")


def _emit_tuple(code: int, payload: dict) -> int:
    """Emit tuple."""
    _write_stdout(json.dumps(payload, indent=2))
    return code


def cmd_build(paths: CMSPaths, args: argparse.Namespace, registry: SiteRegistryService | None = None) -> int:
    """Perform cmd build."""
    slot_exists = paths.manifest_path.exists()
    if args.site and not slot_exists and not getattr(args, "init", False):
        msg = f"Refusing to build uninitialized slot '{paths.site_key}'. Activate it in /sites or pass --init."
        LOGGER.warning(msg)
        _write_stderr(msg)
        return 2
    bootstrap_cms(paths)
    if registry is not None:
        registry.mark_slot_initialized(paths.site_key)
    builder = StaticSiteBuilder(paths)
    res = builder.build(clean=not args.incremental, prune_unused_assets=not args.no_prune)
    _write_stdout(json.dumps(res, indent=2))
    return 0 if res.get("ok") else 1


def cmd_preview(paths: CMSPaths, args: argparse.Namespace) -> int:
    """Perform cmd preview."""
    mgr = PreviewServerManager(paths, host=args.host, port=args.port)
    info = mgr.start()
    _write_stdout(f"Preview server running at {info['url']} (serving {info['directory']})")
    if args.once:
        mgr.stop()
        return 0
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        mgr.stop()
        return 0


def cmd_deploy(paths: CMSPaths, args: argparse.Namespace) -> int:
    """Perform cmd deploy."""
    project_name = str(args.project or "").strip()
    if not project_name:
        from src.services.svc_entity_crud import EntityCRUDService

        project_name = str(EntityCRUDService(paths).get_site_config_map().get("cloudflare_project") or "").strip()
    if not project_name:
        _write_stdout(
            json.dumps(
                {"ok": False, "error": "Missing --project and SiteConfig.cloudflare_project is empty."},
                indent=2,
            )
        )
        return 1
    res = deploy_to_cloudflare_pages(
        paths,
        project_name=project_name,
        token_pointer_ref=args.token_ref,
        dry_run=args.dry_run,
    )
    _write_stdout(json.dumps(res, indent=2))
    return 0 if res.get("ok") else 1


def cmd_reset(paths: CMSPaths, args: argparse.Namespace) -> int:
    """Perform cmd reset."""
    if not args.confirm:
        LOGGER.warning("Refusing Factory Reset without --confirm flag.")
        _write_stderr("Refusing Factory Reset without --confirm flag.")
        return 2
    res = factory_reset(paths)
    _write_stdout(json.dumps(res, indent=2))
    return 0 if not res.get("verify_errors") else 1


def cmd_lint(paths: CMSPaths, args: argparse.Namespace) -> int:
    """Perform cmd lint (fail-closed if target directory is missing or has zero HTML files)."""
    if args.builds:
        target = paths.builds_dir
    else:
        site_config = EntityCRUDService(paths).get_site_config_map() if paths.manifest_path.exists() else {}
        active_pack = sanitize_theme_pack(site_config.get("theme_pack", "default"))
        target = paths.theme_templates_dir(active_pack)
    if not target.is_dir():
        _write_stdout(
            json.dumps(
                {
                    "ok": False,
                    "error": f"Lint target directory not found: {target}",
                    "target": str(target),
                    "files_linted": 0,
                    "violations": {},
                },
                indent=2,
            )
        )
        return 2
    html_files = sorted(target.rglob("*.html"))
    if not html_files:
        _write_stdout(
            json.dumps(
                {
                    "ok": False,
                    "error": f"No HTML files found in lint target: {target}",
                    "target": str(target),
                    "files_linted": 0,
                    "violations": {},
                },
                indent=2,
            )
        )
        return 2
    violations = {}
    for html_file in html_files:
        template_violations = audit_template(html_file)
        if template_violations:
            violations[str(html_file.relative_to(target))] = template_violations
    _write_stdout(
        json.dumps(
            {
                "ok": not violations,
                "target": str(target),
                "files_linted": len(html_files),
                "violations": violations,
            },
            indent=2,
        )
    )
    return 0 if not violations else 1


def cmd_check_links(paths: CMSPaths, _args: argparse.Namespace) -> int:
    """Perform cmd check links."""
    if not paths.builds_dir.exists():
        _write_stdout(json.dumps({"ok": False, "error": f"Build directory not found: {paths.builds_dir}"}, indent=2))
        return 2
    report = check_build_internal_links(paths.builds_dir)
    _write_stdout(json.dumps(report, indent=2))
    return 0 if report.get("ok") else 1


def cmd_theme(paths: CMSPaths, args: argparse.Namespace) -> int:
    """Perform cmd theme."""
    if args.theme_action == "list":
        return _emit_tuple(0, {"ok": True, "themes": list_theme_packs_info(paths)})
    if args.theme_action == "clone":
        try:
            cloned = clone_theme_pack(paths, args.source, args.new_name, activate=bool(args.activate))
        except ValueError as exc:
            return _emit_tuple(1, {"ok": False, "error": str(exc)})
        return _emit_tuple(0, cloned)
    if args.theme_action == "use":
        if not paths.manifest_path.exists():
            bootstrap_cms(paths)
        available = {item["name"] for item in list_theme_packs_info(paths)}
        pack_name = sanitize_theme_pack(args.pack_name)
        if pack_name not in available:
            return _emit_tuple(1, {"ok": False, "error": f"Theme pack not found or invalid: {args.pack_name!r}"})
        EntityCRUDService(paths).set_site_config("theme_pack", pack_name)
        return _emit_tuple(0, {"ok": True, "theme_pack": pack_name})
    if args.theme_action == "mode":
        if not paths.manifest_path.exists():
            bootstrap_cms(paths)
        EntityCRUDService(paths).set_site_config("active_theme", args.color_mode)
        return _emit_tuple(0, {"ok": True, "active_theme": args.color_mode})
    if args.theme_action == "typography":
        if not paths.manifest_path.exists():
            bootstrap_cms(paths)
        preset_name = sanitize_typography_preset(args.preset_name)
        EntityCRUDService(paths).set_site_config("typography_preset", preset_name, group="theme")
        return _emit_tuple(0, {"ok": True, "typography_preset": preset_name})
    if args.theme_action == "fonts":
        if not paths.manifest_path.exists():
            bootstrap_cms(paths)
        crud = EntityCRUDService(paths)
        current_cfg = crud.get_site_config_map()
        selected_heading = (
            normalize_font_choice(args.heading, kind="sans")
            if args.heading is not None
            else normalize_font_choice(current_cfg.get("font_heading", "default"), kind="sans")
        )
        selected_body = (
            normalize_font_choice(args.body, kind="sans")
            if args.body is not None
            else normalize_font_choice(current_cfg.get("font_body", "default"), kind="sans")
        )
        selected_mono = (
            normalize_font_choice(args.mono, kind="mono")
            if args.mono is not None
            else normalize_font_choice(current_cfg.get("font_mono", "default"), kind="mono")
        )
        crud.set_site_configs(
            {
                "font_heading": selected_heading,
                "font_body": selected_body,
                "font_mono": selected_mono,
            },
            group="theme",
        )
        return _emit_tuple(
            0,
            {
                "ok": True,
                "font_heading": selected_heading,
                "font_body": selected_body,
                "font_mono": selected_mono,
            },
        )
    return 2


def cmd_sites(paths: CMSPaths, args: argparse.Namespace, registry: SiteRegistryService) -> int:
    """Perform cmd sites."""
    if args.sites_action == "list":
        slots = registry.list_slots(mode=args.mode)
        return _emit_tuple(0, {"ok": True, "slots": slots})
    try:
        if args.sites_action == "clone":
            cloned = registry.clone_slot(args.source_slot, args.target_slot, overwrite=bool(args.overwrite))
            return _emit_tuple(0, {"ok": True, **cloned})
        if args.sites_action == "switch":
            new_paths = registry.switch_active_slot(args.slot_key, current_paths=paths)
            return _emit_tuple(0, {"ok": True, "active_slot": new_paths.site_key, "build_mode": new_paths.build_mode})
        if args.sites_action == "rename":
            renamed = registry.rename_slot(args.slot_key, args.label)
            return _emit_tuple(0, {"ok": True, "slot": renamed})
        if args.sites_action == "build-mode":
            updated_paths = registry.configure_build_mode(
                args.build_mode,
                external_build_root=args.external_root or "",
                current_paths=paths,
            )
            return _emit_tuple(
                0,
                {
                    "ok": True,
                    "build_mode": updated_paths.build_mode,
                    "active_slot": updated_paths.site_key,
                    "builds_dir": str(updated_paths.builds_dir),
                },
            )
    except (OSError, ValueError) as exc:
        return _emit_tuple(1, {"ok": False, "error": str(exc)})
    return 2


# ------------------------------------------------------------------
# Modular Subparser Registrations (kept compact for CC <= 20)
# ------------------------------------------------------------------
def _register_pages_subparser(sub: argparse._SubParsersAction) -> None:
    """Register pages subparser."""
    pages_parser = sub.add_parser("pages", help="Headless CRUD, duplicate & HTML import for PageRecord entries")
    pages_sub = pages_parser.add_subparsers(dest="pages_action", required=True)

    pages_list = pages_sub.add_parser("list", help="List pages")
    pages_list.add_argument("--status", default=None)
    pages_list.add_argument("--type", default=None)
    pages_list.add_argument("--search", default=None)

    pages_get = pages_sub.add_parser("get", help="Get page metadata and body by UUID or slug")
    pages_get.add_argument("identifier")

    pages_create = pages_sub.add_parser("create", help="Create a new page")
    pages_create.add_argument("--title", required=True)
    pages_create.add_argument("--slug", default=None)
    pages_create.add_argument("--type", default="page", choices=["blog", "page", "article"])
    pages_create.add_argument("--status", default="draft", choices=["published", "draft", "review", "archived"])
    pages_create.add_argument("--excerpt", default="")
    pages_create.add_argument("--category", default=None, help="Optional Category UUID or slug")
    pages_create.add_argument("--author", default=None, help="Optional AuthorProfile UUID or display name")
    pages_create.add_argument("--featured-asset", dest="featured_asset", default=None, help="Optional MediaAsset UUID")
    pages_create.add_argument("--og-asset", dest="og_asset", default=None, help="Optional OpenGraph MediaAsset UUID")
    pages_create.add_argument("--project", default=None, help="Optional ProjectShowcase UUID or slug")
    pages_create.add_argument("--template", default="scaffold_content_page.html")
    pages_create.add_argument("--body", default=None)
    pages_create.add_argument("--body-file", default=None)

    pages_update = pages_sub.add_parser("update", help="Update an existing page by UUID or slug")
    pages_update.add_argument("identifier")
    pages_update.add_argument("--title", default=None)
    pages_update.add_argument("--slug", default=None)
    pages_update.add_argument("--type", default=None, choices=["blog", "page", "article"])
    pages_update.add_argument("--status", default=None, choices=["published", "draft", "review", "archived"])
    pages_update.add_argument("--excerpt", default=None)
    pages_update.add_argument("--category", default=None, help="Bind to Category UUID/slug (empty string clears)")
    pages_update.add_argument("--author", default=None, help="Bind to Author UUID/name (empty string clears)")
    pages_update.add_argument("--featured-asset", dest="featured_asset", default=None)
    pages_update.add_argument("--og-asset", dest="og_asset", default=None)
    pages_update.add_argument("--project", default=None, help="Bind to ProjectShowcase UUID/slug (empty string clears)")
    pages_update.add_argument("--body", default=None)
    pages_update.add_argument("--body-file", default=None)

    pages_dup = pages_sub.add_parser("duplicate", help="Duplicate an existing page into a new draft copy")
    pages_dup.add_argument("identifier")

    pages_import = pages_sub.add_parser("import-html", help="Batch import HTML files or directory into PageRecord")
    pages_import.add_argument("paths", nargs="+", help="One or more .html files or directories")
    pages_import.add_argument("--type", default="page", choices=["blog", "page", "article"])
    pages_import.add_argument("--status", default="draft", choices=["published", "draft", "review", "archived"])
    pages_import.add_argument("--category", default=None)
    pages_import.add_argument("--author", default=None)

    pages_delete = pages_sub.add_parser("delete", help="Delete a page by UUID or slug")
    pages_delete.add_argument("identifier")
    pages_delete.add_argument("--confirm", action="store_true", help="Confirm destructive delete")


def _register_media_subparser(sub: argparse._SubParsersAction) -> None:
    """Register media subparser."""
    media_parser = sub.add_parser("media", help="Headless CRUD, external URL registration, audit & GC for MediaAsset")
    media_sub = media_parser.add_subparsers(dest="media_action", required=True)

    media_list = media_sub.add_parser("list", help="List media assets")
    media_list.add_argument("--domain", default=None)
    media_list.add_argument("--role", default=None)

    media_upload = media_sub.add_parser("upload", help="Upload a local media file into the active slot")
    media_upload.add_argument("file_path")
    media_upload.add_argument("--caption", default="")
    media_upload.add_argument("--domain", default="content")
    media_upload.add_argument("--role", default="unassigned")
    media_upload.add_argument("--keep-unused", action="store_true")

    media_reg = media_sub.add_parser("register-url", help="Register an external media URL as a MediaAsset")
    media_reg.add_argument("url")
    media_reg.add_argument("--title", default="")
    media_reg.add_argument("--caption", default="")
    media_reg.add_argument("--domain", default="external")
    media_reg.add_argument("--role", default="unassigned")
    media_reg.add_argument("--media-type", dest="media_type", default="")
    media_reg.add_argument("--no-keep", dest="no_keep", action="store_true")

    media_keep = media_sub.add_parser("toggle-keep", help="Toggle keep_unused protection on a MediaAsset")
    media_keep.add_argument("asset_uuid")

    media_delete = media_sub.add_parser("delete", help="Delete a media asset by UUID")
    media_delete.add_argument("asset_uuid")
    media_delete.add_argument("--confirm", action="store_true", help="Confirm destructive delete")

    media_sub.add_parser("audit", help="Audit missing, unregistered, and orphaned media/body files")
    media_gc = media_sub.add_parser("gc", help="Garbage-collect orphaned media files, content bodies, and thumbnails")
    media_gc.add_argument("--dry-run", action="store_true", help="Report reclaimable items without deleting files")
    media_gc.add_argument(
        "--include-unused-records",
        action="store_true",
        help="Also delete unreferenced content MediaAsset records"
    )


def _register_docs_subparser(sub: argparse._SubParsersAction) -> None:
    """Register docs subparser."""
    docs_parser = sub.add_parser("docs", help="Headless CRUD, import & e-book compilation for DocumentRecord entries")
    docs_sub = docs_parser.add_subparsers(dest="docs_action", required=True)

    docs_list = docs_sub.add_parser("list", help="List documents")
    docs_list.add_argument("--format", default=None)
    docs_list.add_argument("--status", default=None)

    docs_get = docs_sub.add_parser("get", help="Get document metadata and body by UUID or slug")
    docs_get.add_argument("identifier")

    docs_import = docs_sub.add_parser("import", help="Import a local document file with format auto-detection")
    docs_import.add_argument("file_path")
    docs_import.add_argument("--title", default="")
    docs_import.add_argument("--slug", default="")
    docs_import.add_argument("--summary", default="")
    docs_import.add_argument("--category", default="")
    docs_import.add_argument("--parent", default="")
    docs_import.add_argument("--status", default="published")
    docs_import.add_argument("--order", type=int, default=0)
    docs_import.add_argument("--level", type=int, default=1)
    docs_import.add_argument("--spec-version", dest="spec_version", default="")
    docs_import.add_argument("--author", default="")
    docs_import.add_argument("--release-ver", dest="release_ver", default="")
    docs_import.add_argument("--relational-id", dest="relational_id", default="")

    docs_link = docs_sub.add_parser("link", help="Link an external document URL")
    docs_link.add_argument("url")
    docs_link.add_argument("--title", required=True)
    docs_link.add_argument("--slug", default="")
    docs_link.add_argument("--summary", default="")
    docs_link.add_argument("--category", default="")
    docs_link.add_argument("--parent", default="")
    docs_link.add_argument("--status", default="published")
    docs_link.add_argument("--order", type=int, default=0)
    docs_link.add_argument("--level", type=int, default=1)
    docs_link.add_argument("--spec-version", dest="spec_version", default="")
    docs_link.add_argument("--author", default="")
    docs_link.add_argument("--release-ver", dest="release_ver", default="")
    docs_link.add_argument("--relational-id", dest="relational_id", default="")

    docs_update = docs_sub.add_parser("update", help="Update an existing document by UUID or slug")
    docs_update.add_argument("identifier")
    docs_update.add_argument("--title", default=None)
    docs_update.add_argument("--slug", default=None)
    docs_update.add_argument("--summary", default=None)
    docs_update.add_argument("--status", default=None)
    docs_update.add_argument("--order", type=int, default=None)
    docs_update.add_argument("--level", type=int, default=None)
    docs_update.add_argument("--body", default=None)
    docs_update.add_argument("--body-file", default=None)

    docs_sub.add_parser("ebook-build", help="Compile all published documents into the slot e-book")

    docs_delete = docs_sub.add_parser("delete", help="Delete a document by UUID or slug")
    docs_delete.add_argument("identifier")
    docs_delete.add_argument("--confirm", action="store_true", help="Confirm destructive delete")


def _register_projects_subparser(sub: argparse._SubParsersAction) -> None:
    """Register projects subparser."""
    projects_parser = sub.add_parser("projects", help="Headless CRUD, GitHub sync & sub-pages for ProjectShowcase")
    proj_sub = projects_parser.add_subparsers(dest="projects_action", required=True)

    proj_list = proj_sub.add_parser("list", help="List projects")
    proj_list.add_argument("--status", default=None, choices=["published", "draft", "archived"])
    proj_list.add_argument("--search", default=None)

    proj_get = proj_sub.add_parser("get", help="Get project record by UUID or slug")
    proj_get.add_argument("identifier")

    proj_create = proj_sub.add_parser("create", help="Create a new project")
    proj_create.add_argument("--title", required=True)
    proj_create.add_argument("--slug", default="")
    proj_create.add_argument("--subtitle", default="")
    proj_create.add_argument("--era", default="105")
    proj_create.add_argument("--tech-stack", dest="tech_stack", default="")
    proj_create.add_argument("--repo", default="")
    proj_create.add_argument("--demo", default="")
    proj_create.add_argument("--status", default="published", choices=["published", "draft", "archived"])
    proj_create.add_argument("--overview", default="")

    proj_update = proj_sub.add_parser("update", help="Update an existing project by UUID or slug")
    proj_update.add_argument("identifier")
    proj_update.add_argument("--title", default=None)
    proj_update.add_argument("--slug", default=None)
    proj_update.add_argument("--subtitle", default=None)
    proj_update.add_argument("--era", default=None)
    proj_update.add_argument("--tech-stack", dest="tech_stack", default=None)
    proj_update.add_argument("--repo", default=None)
    proj_update.add_argument("--demo", default=None)
    proj_update.add_argument("--status", default=None, choices=["published", "draft", "archived"])
    proj_update.add_argument("--overview", default=None)

    proj_sync = proj_sub.add_parser("github-sync", help="Import GitHub user repos or sync stats for a project")
    proj_sync.add_argument("--username", default=None, help="GitHub username to import repositories from")
    proj_sync.add_argument("--project", dest="identifier", default=None, help="Project UUID or slug to sync stats for")

    proj_sub_list = proj_sub.add_parser("subpages-list", help="List sub-pages for a project")
    proj_sub_list.add_argument("identifier")

    proj_sub_upsert = proj_sub.add_parser("subpages-upsert", help="Create or update a project sub-page")
    proj_sub_upsert.add_argument("identifier")
    proj_sub_upsert.add_argument("--title", required=True)
    proj_sub_upsert.add_argument("--sub-slug", dest="sub_slug", default="")
    proj_sub_upsert.add_argument("--order", type=int, default=None)
    proj_sub_upsert.add_argument("--body", default=None)
    proj_sub_upsert.add_argument("--body-file", default=None)

    proj_delete = proj_sub.add_parser("delete", help="Delete a project by UUID or slug")
    proj_delete.add_argument("identifier")
    proj_delete.add_argument("--confirm", action="store_true", help="Confirm destructive delete")


def _register_ops_subparsers(sub: argparse._SubParsersAction) -> None:
    """Register ops subparsers."""
    sub.add_parser("status", help="Show active slot health, deep-verify status, and entity counts")

    log_parser = sub.add_parser("build-log", help="Tail the active slot build.log")
    log_parser.add_argument("--tail", type=int, default=50, help="Number of trailing lines to show")

    zip_parser = sub.add_parser("export-zip", help="Export active slot build/ directory to a clean ZIP")
    zip_parser.add_argument("output_path", help="Destination .zip file path")

    cfg_parser = sub.add_parser("config", help="List, get, or set SiteConfig keys")
    cfg_sub = cfg_parser.add_subparsers(dest="config_action", required=True)
    cfg_sub.add_parser("list", help="List all SiteConfig key-value pairs")
    cfg_get = cfg_sub.add_parser("get", help="Get a SiteConfig value")
    cfg_get.add_argument("key")
    cfg_set = cfg_sub.add_parser("set", help="Set an allowlisted SiteConfig value")
    cfg_set.add_argument("key")
    cfg_set.add_argument("value")

    snap_parser = sub.add_parser("snapshot", help="Export or restore validated per-slot MFDB snapshots")
    snap_sub = snap_parser.add_subparsers(dest="snapshot_action", required=True)
    snap_exp = snap_sub.add_parser("export", help="Export active slot snapshot (.105a.bejson or .zip)")
    snap_exp.add_argument("output_path")
    snap_exp.add_argument("--format", default="bejson", choices=["bejson", "zip"])
    snap_res = snap_sub.add_parser("restore", help="Restore active slot from a snapshot file")
    snap_res.add_argument("file_path")
    snap_res.add_argument("--confirm", action="store_true", help="Confirm destructive restore")

    tax_parser = sub.add_parser("taxonomies", help="List or toggle ArchetypeRegistry build gates")
    tax_sub = tax_parser.add_subparsers(dest="taxonomies_action", required=True)
    tax_sub.add_parser("list", help="List all taxonomies")
    tax_tog = tax_sub.add_parser("toggle", help="Toggle or set a taxonomy build gate")
    tax_tog.add_argument("arch_id")
    tax_tog.add_argument("--enable", action="store_true")
    tax_tog.add_argument("--disable", action="store_true")


def _register_editorial_admin_subparsers(sub: argparse._SubParsersAction) -> None:
    """Register editorial admin subparsers."""
    cat_parser = sub.add_parser("categories", help="Headless CRUD for editorial Categories")
    cat_sub = cat_parser.add_subparsers(dest="categories_action", required=True)
    cat_sub.add_parser("list", help="List editorial categories")
    cat_create = cat_sub.add_parser("create", help="Create an editorial category")
    cat_create.add_argument("--name", required=True)
    cat_create.add_argument("--slug", default="")
    cat_create.add_argument("--description", default="")
    cat_create.add_argument("--parent", default=None)
    cat_create.add_argument("--order", type=int, default=0)
    cat_upd = cat_sub.add_parser("update", help="Update an editorial category")
    cat_upd.add_argument("identifier")
    cat_upd.add_argument("--name", default=None)
    cat_upd.add_argument("--slug", default=None)
    cat_upd.add_argument("--description", default=None)
    cat_upd.add_argument("--order", type=int, default=None)
    cat_tog = cat_sub.add_parser("toggle", help="Toggle category active state")
    cat_tog.add_argument("identifier")
    cat_del = cat_sub.add_parser("delete", help="Delete a category")
    cat_del.add_argument("identifier")
    cat_del.add_argument("--confirm", action="store_true")

    auth_parser = sub.add_parser("authors", help="Headless CRUD for AuthorProfile entries")
    auth_sub = auth_parser.add_subparsers(dest="authors_action", required=True)
    auth_sub.add_parser("list", help="List authors")
    auth_create = auth_sub.add_parser("create", help="Create an author profile")
    auth_create.add_argument("--name", required=True)
    auth_create.add_argument("--bio", default="")
    auth_create.add_argument("--avatar", default="")
    auth_create.add_argument("--links", default="")
    auth_upd = auth_sub.add_parser("update", help="Update an author profile")
    auth_upd.add_argument("identifier")
    auth_upd.add_argument("--name", default=None)
    auth_upd.add_argument("--bio", default=None)
    auth_upd.add_argument("--avatar", default=None)
    auth_upd.add_argument("--links", default=None)
    auth_del = auth_sub.add_parser("delete", help="Delete an author profile")
    auth_del.add_argument("identifier")
    auth_del.add_argument("--confirm", action="store_true")

    bul_parser = sub.add_parser("bulletins", help="Headless CRUD for BulletinRecord entries")
    bul_sub = bul_parser.add_subparsers(dest="bulletins_action", required=True)
    bul_list = bul_sub.add_parser("list", help="List bulletins")
    bul_list.add_argument("--status", default=None, choices=["published", "draft"])
    bul_create = bul_sub.add_parser("create", help="Create a bulletin")
    bul_create.add_argument("--title", required=True)
    bul_create.add_argument("--body", required=True)
    bul_create.add_argument("--slug", default="")
    bul_create.add_argument("--status", default="published", choices=["published", "draft"])
    bul_create.add_argument("--project", default="")
    bul_upd = bul_sub.add_parser("update", help="Update a bulletin")
    bul_upd.add_argument("identifier")
    bul_upd.add_argument("--title", default=None)
    bul_upd.add_argument("--body", default=None)
    bul_upd.add_argument("--status", default=None, choices=["published", "draft"])
    bul_upd.add_argument("--project", default=None)
    bul_del = bul_sub.add_parser("delete", help="Delete a bulletin")
    bul_del.add_argument("identifier")
    bul_del.add_argument("--confirm", action="store_true")


def _register_media_hubs_subparsers(sub: argparse._SubParsersAction) -> None:
    """Register media hubs subparsers."""
    vid_parser = sub.add_parser("videos", help="Headless Video Hub CRUD, playlists & settings")
    vid_sub = vid_parser.add_subparsers(dest="videos_action", required=True)
    vid_sub.add_parser("list", help="List videos")
    vid_create = vid_sub.add_parser("create", help="Create a video record")
    vid_create.add_argument("--title", required=True)
    vid_create.add_argument("--url", required=True)
    vid_create.add_argument("--platform", default="youtube")
    vid_create.add_argument("--visibility", default="public", choices=["public", "unlisted", "private"])
    vid_create.add_argument("--summary", default="")
    vid_create.add_argument("--tags", default="")
    vid_del = vid_sub.add_parser("delete", help="Delete a video")
    vid_del.add_argument("record_uuid")
    vid_del.add_argument("--confirm", action="store_true")
    vid_sub.add_parser("playlists", help="List video playlists")
    vid_set = vid_sub.add_parser("settings", help="View or update video hub feed settings")
    vid_set.add_argument("--feed-enabled", dest="feed_enabled", default=None, choices=["on", "off"])
    vid_set.add_argument("--hero-mode", dest="hero_mode", default=None, choices=["latest", "featured"])

    gal_parser = sub.add_parser("gallery", help="Headless Image Gallery management")
    gal_sub = gal_parser.add_subparsers(dest="gallery_action", required=True)
    gal_sub.add_parser("list", help="List gallery images")
    gal_sub.add_parser("albums", help="List gallery albums")
    gal_del = gal_sub.add_parser("delete", help="Delete a gallery image")
    gal_del.add_argument("asset_uuid")
    gal_del.add_argument("--confirm", action="store_true")
    gal_post = gal_sub.add_parser("assign-post", help="Assign gallery image to a page/post")
    gal_post.add_argument("asset_uuid")
    gal_post.add_argument("page_uuid")
    gal_post.add_argument("--slot", default="featured", choices=["featured", "og"])
    gal_proj = gal_sub.add_parser("assign-project", help="Assign gallery image to a project")
    gal_proj.add_argument("asset_uuid")
    gal_proj.add_argument("project_uuid")
    gal_proj.add_argument("--hero", action="store_true")
    gal_set = gal_sub.add_parser("settings", help="View or update gallery feed settings")
    gal_set.add_argument("--feed-enabled", dest="feed_enabled", default=None, choices=["on", "off"])


def _register_chrome_and_apps_subparsers(sub: argparse._SubParsersAction) -> None:
    """Register chrome and apps subparsers."""
    nav_parser = sub.add_parser("nav", help="Manage NavLink items")
    nav_sub = nav_parser.add_subparsers(dest="chrome_action", required=True)
    nav_sub.add_parser("list", help="List nav links")
    nav_add = nav_sub.add_parser("add", help="Add a nav link")
    nav_add.add_argument("--label", required=True)
    nav_add.add_argument("--url", required=True)
    nav_add.add_argument("--zone", default="header", choices=["header", "footer"])
    nav_add.add_argument("--order", type=int, default=0)
    nav_del = nav_sub.add_parser("delete", help="Delete a nav link")
    nav_del.add_argument("record_uuid")
    nav_del.add_argument("--confirm", action="store_true")

    soc_parser = sub.add_parser("social", help="Manage SocialLink items")
    soc_sub = soc_parser.add_subparsers(dest="chrome_action", required=True)
    soc_sub.add_parser("list", help="List social links")
    soc_add = soc_sub.add_parser("add", help="Add a social link")
    soc_add.add_argument("--platform", required=True)
    soc_add.add_argument("--url", required=True)
    soc_add.add_argument("--order", type=int, default=0)
    soc_del = soc_sub.add_parser("delete", help="Delete a social link")
    soc_del.add_argument("record_uuid")
    soc_del.add_argument("--confirm", action="store_true")

    ad_parser = sub.add_parser("ads", help="Manage AdUnit items")
    ad_sub = ad_parser.add_subparsers(dest="chrome_action", required=True)
    ad_sub.add_parser("list", help="List ad units")
    ad_add = ad_sub.add_parser("add", help="Add an ad unit")
    ad_add.add_argument("--label", required=True)
    ad_add.add_argument("--url", required=True)
    ad_add.add_argument("--zone", default="sidebar")
    ad_add.add_argument("--banner-asset", dest="banner_asset", default="")
    ad_del = ad_sub.add_parser("delete", help="Delete an ad unit")
    ad_del.add_argument("record_uuid")
    ad_del.add_argument("--confirm", action="store_true")

    wid_parser = sub.add_parser("widgets", help="Inspect reusable widgets and assign widget slots")
    wid_sub = wid_parser.add_subparsers(dest="widgets_action", required=True)
    wid_sub.add_parser("list", help="List reusable widgets and current slot bindings")
    wid_slots = wid_sub.add_parser("slots", help="Inspect or assign a widget to a slot")
    wid_slots.add_argument("--slot", default=None)
    wid_slots.add_argument("--widget", default=None)

    app_parser = sub.add_parser("apps", help="Manage StandaloneApp bundles")
    app_sub = app_parser.add_subparsers(dest="apps_action", required=True)
    app_sub.add_parser("list", help="List standalone apps")
    app_up = app_sub.add_parser("upload", help="Upload a standalone app ZIP bundle")
    app_up.add_argument("zip_path")
    app_up.add_argument("--title", required=True)
    app_up.add_argument("--description", default="")
    app_up.add_argument("--entry-file", dest="entry_file", default="index.html")
    app_del = app_sub.add_parser("delete", help="Delete a standalone app")
    app_del.add_argument("app_uuid")
    app_del.add_argument("--confirm", action="store_true")


def _register_theme_and_sites_subparsers(sub: argparse._SubParsersAction) -> None:
    """Register theme and sites subparsers."""
    theme_parser = sub.add_parser("theme", help="List, clone, activate, or switch color mode for theme packs")
    theme_sub = theme_parser.add_subparsers(dest="theme_action", required=True)
    theme_sub.add_parser("list", help="List available validated theme packs")
    theme_clone = theme_sub.add_parser("clone", help="Clone an existing theme pack into a new validated theme pack")
    theme_clone.add_argument("source", help="Source theme pack name (e.g. default)")
    theme_clone.add_argument("new_name", help="New theme pack name (lowercase alphanumeric, -, _)")
    theme_clone.add_argument("--activate", action="store_true", help="Activate the newly cloned theme pack")
    theme_use = theme_sub.add_parser("use", help="Activate an existing validated theme pack")
    theme_use.add_argument("pack_name")
    theme_mode = theme_sub.add_parser("mode", help="Switch active color mode (dark or light)")
    theme_mode.add_argument("color_mode", choices=["dark", "light"])
    theme_typography = theme_sub.add_parser(
        "typography",
        help="Switch per-site typography preset (default or modern_blog)",
    )
    theme_typography.add_argument("preset_name", choices=["default", "modern_blog"])
    theme_fonts = theme_sub.add_parser(
        "fonts",
        help="Persist per-site heading, body, and code fonts for future builds",
    )
    theme_fonts.add_argument(
        "--heading",
        default=None,
        help="Heading font family (e.g. 'Plus Jakarta Sans', 'Lora', 'system', 'default')"
    )
    theme_fonts.add_argument(
        "--body",
        default=None,
        help="Body font family (e.g. 'Inter', 'DM Sans', 'Source Serif 4', 'system', 'default')"
    )
    theme_fonts.add_argument(
        "--mono",
        default=None,
        help="Code/mono font family (e.g. 'JetBrains Mono', 'Fira Code', 'system', 'default')"
    )

    sites_parser = sub.add_parser("sites", help="List, switch, rename, clone, or configure build-mode for site slots")
    sites_sub = sites_parser.add_subparsers(dest="sites_action", required=True)
    sites_list = sites_sub.add_parser("list", help="List configured site slots")
    sites_list.add_argument("--mode", default=None, choices=["internal", "external"])
    sites_clone = sites_sub.add_parser("clone", help="Clone an initialized site slot into another slot")
    sites_clone.add_argument("source_slot")
    sites_clone.add_argument("target_slot")
    sites_clone.add_argument("--overwrite", action="store_true")
    sites_switch = sites_sub.add_parser("switch", help="Switch the default active site slot")
    sites_switch.add_argument("slot_key")
    sites_rename = sites_sub.add_parser("rename", help="Rename a site slot label")
    sites_rename.add_argument("slot_key")
    sites_rename.add_argument("label")
    sites_mode = sites_sub.add_parser("build-mode", help="Configure internal or external build mode")
    sites_mode.add_argument("build_mode", choices=["internal", "external"])
    sites_mode.add_argument("--external-root", dest="external_root", default="")


def build_parser() -> argparse.ArgumentParser:
    """Build parser."""
    parser = argparse.ArgumentParser(prog="cms_cli.py", description="IntegrityCMS Headless CLI")
    parser.add_argument("--root", default=str(SCRIPT_DIR), help="Project root directory")
    parser.add_argument("--site", default=None, help="Target site slot key (internal1..5 or external1..5)")
    parser.add_argument("--version", action="version", version=f"IntegrityCMS V{VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    build_sub = sub.add_parser("build", help="Run 8-stage deterministic static site build")
    build_sub.add_argument("--incremental", action="store_true", help="Skip full clean of active slot build/")
    build_sub.add_argument("--no-prune", action="store_true", help="Keep unreferenced build assets")
    build_sub.add_argument("--init", action="store_true", help="Initialize a dormant --site slot before building")

    preview_sub = sub.add_parser("preview", help="Serve active slot build/ locally")
    preview_sub.add_argument("--host", default="127.0.0.1")
    preview_sub.add_argument("--port", type=int, default=8000)
    preview_sub.add_argument("--once", action="store_true", help="Start and stop immediately (smoke test)")

    deploy_sub = sub.add_parser("deploy", help="Deploy active slot build/ to Cloudflare Pages")
    deploy_sub.add_argument(
        "--project",
        default="",
        help="Cloudflare Pages project name (defaults to SiteConfig.cloudflare_project)",
    )
    deploy_sub.add_argument("--token-ref", default="ENV:CLOUDFLARE_API_TOKEN")
    deploy_sub.add_argument("--dry-run", action="store_true")

    reset_sub = sub.add_parser("reset", help="Execute Protected Factory Reset for active slot")
    reset_sub.add_argument("--confirm", action="store_true", help="Confirm destructive reset")

    lint_sub = sub.add_parser("lint", help="Run Lib_PY/IntegrityCMS scaffold_fluff_linter")
    lint_sub.add_argument(
        "--builds",
        action="store_true",
        help="Lint active slot build/ instead of resources/templates/"
    )
    sub.add_parser("check-links", help="Audit active slot build/ HTML for broken internal links and anchors")

    _register_ops_subparsers(sub)
    _register_theme_and_sites_subparsers(sub)
    _register_pages_subparser(sub)
    _register_media_subparser(sub)
    _register_docs_subparser(sub)
    _register_projects_subparser(sub)
    _register_editorial_admin_subparsers(sub)
    _register_media_hubs_subparsers(sub)
    _register_chrome_and_apps_subparsers(sub)
    return parser


def main(argv: List[str] | None = None) -> int:
    """Perform main."""
    parser = build_parser()
    args = parser.parse_args(argv)
    base_paths = CMSPaths.from_root(args.root)
    registry = SiteRegistryService(base_paths)
    registry.bootstrap_registry()
    paths = registry.resolve_slot_paths(args.site)
    configure_logging(paths, enable_stream=False)
    log_tokens = set_log_context(req_id=f"cli:{args.command}", slot=paths.site_key)
    try:
        if args.command == "build":
            return cmd_build(paths, args, registry=registry)
        if args.command == "sites":
            return cmd_sites(paths, args, registry=registry)
        tuple_dispatch = {
            "status": run_cli_status,
            "build-log": run_cli_build_log,
            "export-zip": run_cli_export_zip,
            "config": run_cli_config,
            "snapshot": run_cli_snapshot,
            "taxonomies": run_cli_taxonomies,
            "categories": run_cli_categories,
            "authors": run_cli_authors,
            "bulletins": run_cli_bulletins,
            "pages": run_cli_pages,
            "media": run_cli_media,
            "docs": run_cli_docs,
            "projects": run_cli_projects,
            "videos": run_cli_videos,
            "gallery": run_cli_gallery,
            "widgets": run_cli_widgets,
            "apps": run_cli_apps,
        }
        if args.command in tuple_dispatch:
            return _emit_tuple(*tuple_dispatch[args.command](paths, args))
        chrome_map = {"nav": "NavLink", "social": "SocialLink", "ads": "AdUnit"}
        if args.command in chrome_map:
            return _emit_tuple(*run_cli_chrome(paths, args, chrome_map[args.command]))
        direct_dispatch = {
            "preview": cmd_preview,
            "deploy": cmd_deploy,
            "reset": cmd_reset,
            "lint": cmd_lint,
            "check-links": cmd_check_links,
            "theme": cmd_theme,
        }
        return direct_dispatch[args.command](paths, args)
    finally:
        reset_log_context(log_tokens)


if __name__ == "__main__":
    raise SystemExit(main())

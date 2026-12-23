#!/usr/bin/env python3
# Domains: [global, python, data_bejson, branding, libraries_105]
"""
IntegrityCMS Headless CLI.
Supports: build, preview, deploy, reset, lint, pages, media across internal1..5 and external1..5 slots.
Runs completely without Flask.
"""

from __future__ import annotations

# RELATIONAL_ID: b34a2b34-5e40-4f5d-83c2-f7d6d7a88d1d
from src.infra.inf_version import get_project_version

VERSION = get_project_version()

import argparse
import json
import sys
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from src.lib import ensure_libraries_105

ensure_libraries_105()
from scaffold_fluff_linter import audit_template

from src.infra.inf_logging import configure_logging, reset_log_context, set_log_context
from src.infra.inf_paths import CMSPaths
from src.services.svc_cli_crud import run_cli_docs, run_cli_media, run_cli_pages, run_cli_projects
from src.services.svc_cloudflare import deploy_to_cloudflare_pages
from src.services.svc_lifecycle import bootstrap_cms, factory_reset
from src.services.svc_preview_server import PreviewServerManager
from src.services.svc_site_builder import StaticSiteBuilder
from src.services.svc_site_registry import SiteRegistryService


def cmd_build(paths: CMSPaths, args: argparse.Namespace, registry: SiteRegistryService | None = None) -> int:
    slot_exists = paths.manifest_path.exists()
    if args.site and not slot_exists and not getattr(args, "init", False):
        print(
            f"Refusing to build uninitialized slot '{paths.site_key}'. "
            "Activate it in /sites or pass --init.",
            file=sys.stderr,
        )
        return 2
    bootstrap_cms(paths)
    if registry is not None:
        registry.mark_slot_initialized(paths.site_key)
    builder = StaticSiteBuilder(paths)
    res = builder.build(clean=not args.incremental, prune_unused_assets=not args.no_prune)
    print(json.dumps(res, indent=2))
    return 0 if res.get("ok") else 1


def cmd_preview(paths: CMSPaths, args: argparse.Namespace) -> int:
    mgr = PreviewServerManager(paths, host=args.host, port=args.port)
    info = mgr.start()
    print(f"Preview server running at {info['url']} (serving {info['directory']})")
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
    res = deploy_to_cloudflare_pages(
        paths,
        project_name=args.project,
        token_pointer_ref=args.token_ref,
        dry_run=args.dry_run,
    )
    print(json.dumps(res, indent=2))
    return 0 if res.get("ok") else 1


def cmd_reset(paths: CMSPaths, args: argparse.Namespace) -> int:
    if not args.confirm:
        print("Refusing Factory Reset without --confirm flag.", file=sys.stderr)
        return 2
    res = factory_reset(paths)
    print(json.dumps(res, indent=2))
    return 0 if not res.get("verify_errors") else 1


def cmd_lint(paths: CMSPaths, args: argparse.Namespace) -> int:
    if args.builds:
        target = paths.builds_dir
    else:
        from src.domain.dom_security import sanitize_theme_pack
        from src.services.svc_entity_crud import EntityCRUDService

        site_config = EntityCRUDService(paths).get_site_config_map() if paths.manifest_path.exists() else {}
        active_pack = sanitize_theme_pack(site_config.get("theme_pack", "default"))
        target = paths.theme_templates_dir(active_pack)
    violations = {}
    for html_file in sorted(target.rglob("*.html")):
        template_violations = audit_template(html_file)
        if template_violations:
            violations[str(html_file.relative_to(target))] = template_violations
    print(json.dumps({"target": str(target), "violations": violations}, indent=2))
    return 0 if not violations else 1



def cmd_pages(paths: CMSPaths, args: argparse.Namespace) -> int:
    code, payload = run_cli_pages(paths, args)
    print(json.dumps(payload, indent=2))
    return code


def cmd_media(paths: CMSPaths, args: argparse.Namespace) -> int:
    code, payload = run_cli_media(paths, args)
    print(json.dumps(payload, indent=2))
    return code


def cmd_docs(paths: CMSPaths, args: argparse.Namespace) -> int:
    code, payload = run_cli_docs(paths, args)
    print(json.dumps(payload, indent=2))
    return code


def cmd_projects(paths: CMSPaths, args: argparse.Namespace) -> int:
    code, payload = run_cli_projects(paths, args)
    print(json.dumps(payload, indent=2))
    return code


def _register_pages_subparser(sub: argparse._SubParsersAction) -> None:
    pages_parser = sub.add_parser("pages", help="Headless CRUD for editorial PageRecord entries")
    pages_sub = pages_parser.add_subparsers(dest="pages_action", required=True)

    pages_list_parser = pages_sub.add_parser("list", help="List pages")
    pages_list_parser.add_argument("--status", default=None)
    pages_list_parser.add_argument("--type", default=None)
    pages_list_parser.add_argument("--search", default=None)

    pages_get_parser = pages_sub.add_parser("get", help="Get page metadata and body by UUID or slug")
    pages_get_parser.add_argument("identifier")

    pages_create_parser = pages_sub.add_parser("create", help="Create a new page")
    pages_create_parser.add_argument("--title", required=True)
    pages_create_parser.add_argument("--slug", default=None)
    pages_create_parser.add_argument("--type", default="page", choices=["blog", "page", "article"])
    pages_create_parser.add_argument("--status", default="draft", choices=["published", "draft", "review", "archived"])
    pages_create_parser.add_argument("--excerpt", default="")
    pages_create_parser.add_argument("--project", default=None, help="Optional ProjectShowcase UUID or slug")
    pages_create_parser.add_argument("--template", default="scaffold_content_page.html")
    pages_create_parser.add_argument("--body", default=None)
    pages_create_parser.add_argument("--body-file", default=None)

    pages_update_parser = pages_sub.add_parser("update", help="Update an existing page by UUID or slug")
    pages_update_parser.add_argument("identifier")
    pages_update_parser.add_argument("--title", default=None)
    pages_update_parser.add_argument("--slug", default=None)
    pages_update_parser.add_argument("--type", default=None, choices=["blog", "page", "article"])
    pages_update_parser.add_argument("--status", default=None, choices=["published", "draft", "review", "archived"])
    pages_update_parser.add_argument("--excerpt", default=None)
    pages_update_parser.add_argument("--project", default=None, help="Bind to ProjectShowcase UUID/slug (empty string clears)")
    pages_update_parser.add_argument("--body", default=None)
    pages_update_parser.add_argument("--body-file", default=None)

    pages_delete_parser = pages_sub.add_parser("delete", help="Delete a page by UUID or slug")
    pages_delete_parser.add_argument("identifier")
    pages_delete_parser.add_argument("--confirm", action="store_true", help="Confirm destructive delete")


def _register_media_subparser(sub: argparse._SubParsersAction) -> None:
    media_parser = sub.add_parser("media", help="Headless CRUD & audit for MediaAsset entries")
    media_sub = media_parser.add_subparsers(dest="media_action", required=True)

    media_list_parser = media_sub.add_parser("list", help="List media assets")
    media_list_parser.add_argument("--domain", default=None)
    media_list_parser.add_argument("--role", default=None)

    media_upload_parser = media_sub.add_parser("upload", help="Upload a local media file into the active slot")
    media_upload_parser.add_argument("file_path")
    media_upload_parser.add_argument("--caption", default="")
    media_upload_parser.add_argument("--domain", default="content")
    media_upload_parser.add_argument("--role", default="unassigned")
    media_upload_parser.add_argument("--keep-unused", action="store_true")

    media_delete_parser = media_sub.add_parser("delete", help="Delete a media asset by UUID")
    media_delete_parser.add_argument("asset_uuid")
    media_delete_parser.add_argument("--confirm", action="store_true", help="Confirm destructive delete")

    media_sub.add_parser("audit", help="Audit missing and unregistered media files")



def _register_docs_subparser(sub: argparse._SubParsersAction) -> None:
    docs_parser = sub.add_parser("docs", help="Headless CRUD & import for DocumentRecord entries")
    docs_sub = docs_parser.add_subparsers(dest="docs_action", required=True)

    docs_list_parser = docs_sub.add_parser("list", help="List documents")
    docs_list_parser.add_argument("--format", default=None, help="Filter by format (pdf, markdown, html, bejson, text, external)")
    docs_list_parser.add_argument("--status", default=None, help="Filter by status (published, draft, review, archived)")

    docs_get_parser = docs_sub.add_parser("get", help="Get document metadata and body by UUID or slug")
    docs_get_parser.add_argument("identifier", help="Document record_uuid or doc_slug")

    docs_import_parser = docs_sub.add_parser("import", help="Import a local document file with format auto-detection")
    docs_import_parser.add_argument("file_path", help="Local path to PDF, MD, HTML, TXT, or BEJSON file")
    docs_import_parser.add_argument("--title", default="", help="Optional title override")
    docs_import_parser.add_argument("--slug", default="", help="Optional custom slug")
    docs_import_parser.add_argument("--summary", default="", help="Optional summary")
    docs_import_parser.add_argument("--category", default="", help="Optional Category UUID")
    docs_import_parser.add_argument("--parent", default="", help="Optional Parent Document UUID")
    docs_import_parser.add_argument("--status", default="published", help="Document status")
    docs_import_parser.add_argument("--order", type=int, default=0, help="TOC order")
    docs_import_parser.add_argument("--level", type=int, default=1, help="TOC level (1-6)")
    docs_import_parser.add_argument("--spec-version", dest="spec_version", default="", help="Specification version")
    docs_import_parser.add_argument("--author", default="", help="Specification author")
    docs_import_parser.add_argument("--release-ver", dest="release_ver", default="", help="Specification release version")
    docs_import_parser.add_argument("--relational-id", dest="relational_id", default="", help="Specification relational ID")

    docs_link_parser = docs_sub.add_parser("link", help="Link an external document URL")
    docs_link_parser.add_argument("url", help="External http:// or https:// document URL")
    docs_link_parser.add_argument("--title", required=True, help="Document title")
    docs_link_parser.add_argument("--slug", default="", help="Optional custom slug")
    docs_link_parser.add_argument("--summary", default="", help="Optional summary")
    docs_link_parser.add_argument("--category", default="", help="Optional Category UUID")
    docs_link_parser.add_argument("--parent", default="", help="Optional Parent Document UUID")
    docs_link_parser.add_argument("--status", default="published", help="Document status")
    docs_link_parser.add_argument("--order", type=int, default=0, help="TOC order")
    docs_link_parser.add_argument("--level", type=int, default=1, help="TOC level (1-6)")
    docs_link_parser.add_argument("--spec-version", dest="spec_version", default="", help="Specification version")
    docs_link_parser.add_argument("--author", default="", help="Specification author")
    docs_link_parser.add_argument("--release-ver", dest="release_ver", default="", help="Specification release version")
    docs_link_parser.add_argument("--relational-id", dest="relational_id", default="", help="Specification relational ID")

    docs_delete_parser = docs_sub.add_parser("delete", help="Delete a document by UUID or slug")
    docs_delete_parser.add_argument("identifier", help="Document record_uuid or doc_slug")


def _register_projects_subparser(sub: argparse._SubParsersAction) -> None:
    projects_parser = sub.add_parser("projects", help="Headless CRUD for ProjectShowcase hubs")
    proj_sub = projects_parser.add_subparsers(dest="projects_action", required=True)

    pr_list = proj_sub.add_parser("list", help="List projects")
    pr_list.add_argument("--status", default=None, choices=["published", "draft", "archived"])
    pr_list.add_argument("--search", default=None)

    pr_get = proj_sub.add_parser("get", help="Get project record by UUID or slug")
    pr_get.add_argument("identifier", help="ProjectShowcase record_uuid or project_slug")

    pr_create = proj_sub.add_parser("create", help="Create a new project")
    pr_create.add_argument("--title", required=True)
    pr_create.add_argument("--slug", default="")
    pr_create.add_argument("--subtitle", default="")
    pr_create.add_argument("--era", default="105")
    pr_create.add_argument("--tech-stack", dest="tech_stack", default="")
    pr_create.add_argument("--repo", default="")
    pr_create.add_argument("--demo", default="")
    pr_create.add_argument("--status", default="published", choices=["published", "draft", "archived"])
    pr_create.add_argument("--overview", default="")

    pr_update = proj_sub.add_parser("update", help="Update an existing project by UUID or slug")
    pr_update.add_argument("identifier", help="ProjectShowcase record_uuid or project_slug")
    pr_update.add_argument("--title", default=None)
    pr_update.add_argument("--slug", default=None)
    pr_update.add_argument("--subtitle", default=None)
    pr_update.add_argument("--era", default=None)
    pr_update.add_argument("--tech-stack", dest="tech_stack", default=None)
    pr_update.add_argument("--repo", default=None)
    pr_update.add_argument("--demo", default=None)
    pr_update.add_argument("--status", default=None, choices=["published", "draft", "archived"])
    pr_update.add_argument("--overview", default=None)

    pr_delete = proj_sub.add_parser("delete", help="Delete a project by UUID or slug")
    pr_delete.add_argument("identifier", help="ProjectShowcase record_uuid or project_slug")
    pr_delete.add_argument("--confirm", action="store_true", help="Confirm destructive delete")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cms_cli.py", description="IntegrityCMS Headless CLI")
    parser.add_argument("--root", default=str(SCRIPT_DIR), help="Project root directory")
    parser.add_argument("--site", default=None, help="Target site slot key (internal1..5 or external1..5)")
    sub = parser.add_subparsers(dest="command", required=True)

    build_parser = sub.add_parser("build", help="Run 8-stage deterministic static site build")
    build_parser.add_argument("--incremental", action="store_true", help="Skip full clean of active slot build/")
    build_parser.add_argument("--no-prune", action="store_true", help="Keep unreferenced build assets")
    build_parser.add_argument("--init", action="store_true", help="Initialize a dormant --site slot before building")

    preview_parser = sub.add_parser("preview", help="Serve active slot build/ locally")
    preview_parser.add_argument("--host", default="127.0.0.1")
    preview_parser.add_argument("--port", type=int, default=8000)
    preview_parser.add_argument("--once", action="store_true", help="Start and stop immediately (smoke test)")

    deploy_parser = sub.add_parser("deploy", help="Deploy active slot build/ to Cloudflare Pages")
    deploy_parser.add_argument("--project", required=True, help="Cloudflare Pages project name")
    deploy_parser.add_argument("--token-ref", default="ENV:CLOUDFLARE_API_TOKEN")
    deploy_parser.add_argument("--dry-run", action="store_true")

    reset_parser = sub.add_parser("reset", help="Execute Protected Factory Reset for active slot")
    reset_parser.add_argument("--confirm", action="store_true", help="Confirm destructive reset")

    lint_parser = sub.add_parser("lint", help="Run Lib_PY/IntegrityCMS scaffold_fluff_linter")
    lint_parser.add_argument("--builds", action="store_true", help="Lint active slot build/ instead of resources/templates/")
    _register_pages_subparser(sub)
    _register_media_subparser(sub)
    _register_docs_subparser(sub)
    _register_projects_subparser(sub)

    return parser


def main(argv: list[str] | None = None) -> int:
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
        dispatch = {
            "preview": cmd_preview,
            "deploy": cmd_deploy,
            "reset": cmd_reset,
            "lint": cmd_lint,
            "pages": cmd_pages,
            "media": cmd_media,
            "docs": cmd_docs,
            "projects": cmd_projects,
        }
        return dispatch[args.command](paths, args)
    finally:
        reset_log_context(log_tokens)


if __name__ == "__main__":
    raise SystemExit(main())

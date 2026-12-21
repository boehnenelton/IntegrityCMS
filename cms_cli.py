#!/usr/bin/env python3
# Domains: [global, python, data_bejson, branding, libraries_105]
"""
IntegrityCMS Headless CLI.
Supports: build, preview, deploy, reset, lint, pages, media across internal1..5 and external1..5 slots.
Runs completely without Flask.
"""

from __future__ import annotations

# RELATIONAL_ID: c411c5fd-2efc-423a-9bb7-0081bf7bd19a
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

from src.infra.inf_paths import CMSPaths
from src.services.svc_cli_crud import run_cli_docs, run_cli_media, run_cli_pages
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


def _register_pages_subparser(sub: argparse._SubParsersAction) -> None:
    p_pages = sub.add_parser("pages", help="Headless CRUD for editorial PageRecord entries")
    pages_sub = p_pages.add_subparsers(dest="pages_action", required=True)

    pl = pages_sub.add_parser("list", help="List pages")
    pl.add_argument("--status", default=None)
    pl.add_argument("--type", default=None)
    pl.add_argument("--search", default=None)

    pg = pages_sub.add_parser("get", help="Get page metadata and body by UUID or slug")
    pg.add_argument("identifier")

    pc = pages_sub.add_parser("create", help="Create a new page")
    pc.add_argument("--title", required=True)
    pc.add_argument("--slug", default=None)
    pc.add_argument("--type", default="page", choices=["blog", "page", "article"])
    pc.add_argument("--status", default="draft", choices=["published", "draft", "review", "archived"])
    pc.add_argument("--excerpt", default="")
    pc.add_argument("--template", default="scaffold_content_page.html")
    pc.add_argument("--body", default=None)
    pc.add_argument("--body-file", default=None)

    pu = pages_sub.add_parser("update", help="Update an existing page by UUID or slug")
    pu.add_argument("identifier")
    pu.add_argument("--title", default=None)
    pu.add_argument("--slug", default=None)
    pu.add_argument("--type", default=None, choices=["blog", "page", "article"])
    pu.add_argument("--status", default=None, choices=["published", "draft", "review", "archived"])
    pu.add_argument("--excerpt", default=None)
    pu.add_argument("--body", default=None)
    pu.add_argument("--body-file", default=None)

    pd = pages_sub.add_parser("delete", help="Delete a page by UUID or slug")
    pd.add_argument("identifier")
    pd.add_argument("--confirm", action="store_true", help="Confirm destructive delete")


def _register_media_subparser(sub: argparse._SubParsersAction) -> None:
    p_media = sub.add_parser("media", help="Headless CRUD & audit for MediaAsset entries")
    media_sub = p_media.add_subparsers(dest="media_action", required=True)

    ml = media_sub.add_parser("list", help="List media assets")
    ml.add_argument("--domain", default=None)
    ml.add_argument("--role", default=None)

    mu = media_sub.add_parser("upload", help="Upload a local media file into the active slot")
    mu.add_argument("file_path")
    mu.add_argument("--caption", default="")
    mu.add_argument("--domain", default="content")
    mu.add_argument("--role", default="unassigned")
    mu.add_argument("--keep-unused", action="store_true")

    md = media_sub.add_parser("delete", help="Delete a media asset by UUID")
    md.add_argument("asset_uuid")
    md.add_argument("--confirm", action="store_true", help="Confirm destructive delete")

    media_sub.add_parser("audit", help="Audit missing and unregistered media files")



def _register_docs_subparser(sub: argparse._SubParsersAction) -> None:
    p_docs = sub.add_parser("docs", help="Headless CRUD & import for DocumentRecord entries")
    docs_sub = p_docs.add_subparsers(dest="docs_action", required=True)

    dl = docs_sub.add_parser("list", help="List documents")
    dl.add_argument("--format", default=None, help="Filter by format (pdf, markdown, html, bejson, text, external)")
    dl.add_argument("--status", default=None, help="Filter by status (published, draft, review, archived)")

    dg = docs_sub.add_parser("get", help="Get document metadata and body by UUID or slug")
    dg.add_argument("identifier", help="Document record_uuid or doc_slug")

    di = docs_sub.add_parser("import", help="Import a local document file with format auto-detection")
    di.add_argument("file_path", help="Local path to PDF, MD, HTML, TXT, or BEJSON file")
    di.add_argument("--title", default="", help="Optional title override")
    di.add_argument("--slug", default="", help="Optional custom slug")
    di.add_argument("--summary", default="", help="Optional summary")
    di.add_argument("--category", default="", help="Optional Category UUID")
    di.add_argument("--parent", default="", help="Optional Parent Document UUID")
    di.add_argument("--status", default="published", help="Document status")
    di.add_argument("--order", type=int, default=0, help="TOC order")
    di.add_argument("--level", type=int, default=1, help="TOC level (1-6)")
    di.add_argument("--spec-version", dest="spec_version", default="", help="Specification version")
    di.add_argument("--author", default="", help="Specification author")
    di.add_argument("--release-ver", dest="release_ver", default="", help="Specification release version")
    di.add_argument("--relational-id", dest="relational_id", default="", help="Specification relational ID")

    dk = docs_sub.add_parser("link", help="Link an external document URL")
    dk.add_argument("url", help="External http:// or https:// document URL")
    dk.add_argument("--title", required=True, help="Document title")
    dk.add_argument("--slug", default="", help="Optional custom slug")
    dk.add_argument("--summary", default="", help="Optional summary")
    dk.add_argument("--category", default="", help="Optional Category UUID")
    dk.add_argument("--parent", default="", help="Optional Parent Document UUID")
    dk.add_argument("--status", default="published", help="Document status")
    dk.add_argument("--order", type=int, default=0, help="TOC order")
    dk.add_argument("--level", type=int, default=1, help="TOC level (1-6)")
    dk.add_argument("--spec-version", dest="spec_version", default="", help="Specification version")
    dk.add_argument("--author", default="", help="Specification author")
    dk.add_argument("--release-ver", dest="release_ver", default="", help="Specification release version")
    dk.add_argument("--relational-id", dest="relational_id", default="", help="Specification relational ID")

    dd = docs_sub.add_parser("delete", help="Delete a document by UUID or slug")
    dd.add_argument("identifier", help="Document record_uuid or doc_slug")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cms_cli.py", description="IntegrityCMS Headless CLI")
    parser.add_argument("--root", default=str(SCRIPT_DIR), help="Project root directory")
    parser.add_argument("--site", default=None, help="Target site slot key (internal1..5 or external1..5)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", help="Run 8-stage deterministic static site build")
    p_build.add_argument("--incremental", action="store_true", help="Skip full clean of active slot build/")
    p_build.add_argument("--no-prune", action="store_true", help="Keep unreferenced build assets")
    p_build.add_argument("--init", action="store_true", help="Initialize a dormant --site slot before building")

    p_prev = sub.add_parser("preview", help="Serve active slot build/ locally")
    p_prev.add_argument("--host", default="127.0.0.1")
    p_prev.add_argument("--port", type=int, default=8000)
    p_prev.add_argument("--once", action="store_true", help="Start and stop immediately (smoke test)")

    p_dep = sub.add_parser("deploy", help="Deploy active slot build/ to Cloudflare Pages")
    p_dep.add_argument("--project", required=True, help="Cloudflare Pages project name")
    p_dep.add_argument("--token-ref", default="ENV:CLOUDFLARE_API_TOKEN")
    p_dep.add_argument("--dry-run", action="store_true")

    p_rst = sub.add_parser("reset", help="Execute Protected Factory Reset for active slot")
    p_rst.add_argument("--confirm", action="store_true", help="Confirm destructive reset")

    p_lint = sub.add_parser("lint", help="Run Lib_PY/IntegrityCMS scaffold_fluff_linter")
    p_lint.add_argument("--builds", action="store_true", help="Lint active slot build/ instead of resources/templates/")
    _register_pages_subparser(sub)
    _register_media_subparser(sub)
    _register_docs_subparser(sub)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    base_paths = CMSPaths.from_root(args.root)
    registry = SiteRegistryService(base_paths)
    registry.bootstrap_registry()
    paths = registry.resolve_slot_paths(args.site)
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
    }
    return dispatch[args.command](paths, args)


if __name__ == "__main__":
    raise SystemExit(main())

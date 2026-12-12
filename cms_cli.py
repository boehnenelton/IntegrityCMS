#!/usr/bin/env python3
"""
IntegrityCMS Headless CLI.
Supports: build, preview, deploy, migrate-104, reset, lint across internal1..5 and external1..5 slots.
Runs completely without Flask.
"""

from __future__ import annotations

# RELATIONAL_ID: 8a6a5965-f2f5-49e5-9298-7db47f99b0fa
VERSION = 447

import argparse
import json
import sys
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import src.lib  # noqa: F401
from scaffold_fluff_linter import audit_template

from src.infra.inf_paths import CMSPaths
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
    return 0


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


def cmd_migrate_104(paths: CMSPaths, args: argparse.Namespace) -> int:
    from src.services.svc_migrate_104 import migrate_legacy_104_cms

    res = migrate_legacy_104_cms(paths, Path(args.source), dry_run=args.dry_run)
    print(json.dumps(res, indent=2))
    return 0 if res.get("ok") else 1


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

    p_mig = sub.add_parser("migrate-104", help="Lossless 104 -> 105 legacy BEJSON_CMS migration")
    p_mig.add_argument("--source", required=True, help="Path to legacy BEJSON_CMS root")
    p_mig.add_argument("--dry-run", action="store_true")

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
        "migrate-104": cmd_migrate_104,
    }
    return dispatch[args.command](paths, args)


if __name__ == "__main__":
    raise SystemExit(main())

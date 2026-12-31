# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service: Headless CLI Administrative Control Handlers (V525).
Provides Flask-free CLI parity for System/Config, Snapshots, Taxonomies,
Editorial Categories & Authors, Bulletins, Video Hub, Image Gallery,
Site Chrome (Nav/Social/Ads), Widgets, Standalone Apps, Build Logs, and Build ZIP Export.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from src.domain.dom_security import sanitize_slug, sanitize_url
from src.domain.dom_widgets import (
    PAGE_WIDGET_SLOTS,
    REUSABLE_WIDGET_REGISTRY,
    WIDGET_SLOTS_GROUP,
    parse_widget_settings,
    parse_widget_slots,
    slot_enabled_key,
    slot_widget_key,
)
from src.infra.inf_db_105 import DB105Gateway
from src.infra.inf_paths import CMSPaths, write_text_atomic
from src.infra.inf_time import utc_now_iso
from src.services.svc_apps import StandaloneAppsService
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_gallery import ImageGalleryService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_snapshot import (
    create_slot_snapshot_chunked_105,
    create_slot_snapshot_zip,
    restore_slot_snapshot,
)
from src.services.svc_videos import VideoHubService
from src.infra.inf_schema_fields import FIELDS


def _ensure_bootstrapped(paths: CMSPaths) -> None:
    """Ensure bootstrapped."""
    if not paths.manifest_path.exists():
        bootstrap_cms(paths)


# ------------------------------------------------------------------
# Status & Diagnostics
# ------------------------------------------------------------------
def run_cli_status(paths: CMSPaths, _args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Return active slot health, MFDB deep-verify status, and entity counts."""
    _ensure_bootstrapped(paths)
    db_gateway = DB105Gateway(paths)
    verify_errors = db_gateway.deep_verify()
    site_config = db_gateway.get_site_config_map()
    entity_counts: Dict[str, int] = {}
    for entity_name in db_gateway.list_entity_names():
        entity_counts[entity_name] = len(db_gateway.load_records(entity_name))
    return (
        0 if not verify_errors else 1,
        {
            "ok": not verify_errors,
            "slot_key": paths.site_key,
            "build_mode": paths.build_mode,
            "active_theme": site_config.get("active_theme", "dark"),
            "theme_pack": site_config.get("theme_pack", "default"),
            "typography_preset": site_config.get("typography_preset", "default"),
            "font_heading": site_config.get("font_heading", "default"),
            "font_body": site_config.get("font_body", "default"),
            "font_mono": site_config.get("font_mono", "default"),
            "build_exists": paths.builds_dir.exists(),
            "verify_errors": len(verify_errors),
            "entity_counts": entity_counts,
        },
    )


def run_cli_build_log(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Tail the active slot build.log file."""
    log_path = paths.build_log_path
    if not log_path.is_file():
        return 0, {"ok": True, "lines": [], "path": str(log_path)}
    tail_count = max(1, min(int(getattr(args, "tail", 50) or 50), 500))
    all_lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    return 0, {"ok": True, "lines": all_lines[-tail_count:], "total_lines": len(all_lines)}


def run_cli_export_zip(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Export the active slot build/ directory to a clean symlink-free ZIP archive."""
    if not paths.builds_dir.exists():
        return 1, {"ok": False, "error": f"Build directory not found: {paths.builds_dir}"}
    out_path = Path(args.output_path).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    file_count = 0
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for file_path in sorted(paths.builds_dir.rglob("*")):
            if file_path.is_symlink() or not file_path.is_file():
                continue
            rel_posix = file_path.relative_to(paths.builds_dir).as_posix()
            if any(part.startswith(".") for part in Path(rel_posix).parts):
                continue
            archive.write(file_path, arcname=rel_posix)
            file_count += 1
    return 0, {"ok": True, "output_path": str(out_path), "files_packed": file_count}


# ------------------------------------------------------------------
# SiteConfig (System / Home Editor Settings)
# ------------------------------------------------------------------
def run_cli_config(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """List, get, or set allowlisted SiteConfig keys."""
    _ensure_bootstrapped(paths)
    crud = EntityCRUDService(paths)
    action = args.config_action
    try:
        if action == "list":
            return 0, {"ok": True, "config": crud.get_site_config_map()}
        if action == "get":
            site_config = crud.get_site_config_map()
            if args.key not in site_config:
                return 1, {"ok": False, "error": f"SiteConfig key not found: {args.key!r}"}
            return 0, {"ok": True, "key": args.key, "value": site_config[args.key]}
        if action == "set":
            crud.set_site_config(args.key, args.value)
            return 0, {"ok": True, "key": args.key, "value": args.value}
        return 2, {"ok": False, "error": f"Unknown config action: {action!r}"}
    except (OSError, ValueError) as exc:
        return 1, {"ok": False, "error": str(exc)}


# ------------------------------------------------------------------
# Slot Snapshot Backup & Restore
# ------------------------------------------------------------------
def run_cli_snapshot(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Export or restore a validated per-slot MFDB snapshot (.105a.bejson or .zip)."""
    _ensure_bootstrapped(paths)
    action = args.snapshot_action
    try:
        if action == "export":
            out_path = Path(args.output_path).expanduser().resolve()
            out_path.parent.mkdir(parents=True, exist_ok=True)
            fmt = (args.format or "bejson").strip().lower()
            if fmt == "zip":
                summary = create_slot_snapshot_zip(paths, out_path)
                return 0, {"ok": True, "format": "zip", "output_path": str(out_path), **summary}
            doc = create_slot_snapshot_chunked_105(paths, include_binary=True)
            write_text_atomic(out_path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
            return 0, {
                "ok": True,
                "format": "bejson",
                "output_path": str(out_path),
                "files_packed": len(doc.get("Values") or []),
            }
        if action == "restore":
            if not args.confirm:
                return 2, {"ok": False, "error": "Refusing to restore snapshot without --confirm flag."}
            src_path = Path(args.file_path).expanduser()
            if not src_path.is_file():
                return 1, {"ok": False, "error": f"Snapshot file not found: {src_path}"}
            result = restore_slot_snapshot(paths, src_path.read_bytes(), src_path.name)
            return 0, {"ok": True, "restore": result}
        return 2, {"ok": False, "error": f"Unknown snapshot action: {action!r}"}
    except (OSError, ValueError) as exc:
        return 1, {"ok": False, "error": str(exc)}


# ------------------------------------------------------------------
# Taxonomies / Archetype Build Gates
# ------------------------------------------------------------------
def run_cli_taxonomies(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """List or toggle ArchetypeRegistry build gates."""
    _ensure_bootstrapped(paths)
    crud = EntityCRUDService(paths)
    action = args.taxonomies_action
    try:
        if action == "list":
            rows = crud.list_records("ArchetypeRegistry")
            return 0, {"ok": True, "count": len(rows), "taxonomies": rows}
        if action == "toggle":
            target_id = args.arch_id.strip().lower()
            rows = crud.list_records("ArchetypeRegistry")
            matched = next((row for row in rows if str(row.get(FIELDS.ARCH_ID) or "").lower() == target_id), None)
            if matched is None:
                return 1, {"ok": False, "error": f"Taxonomy not found: {target_id!r}"}
            if getattr(args, "enable", False):
                next_state = True
            elif getattr(args, "disable", False):
                next_state = False
            else:
                next_state = not bool(matched.get(FIELDS.ARCH_ENABLED, True))
            updated = crud.update_record("ArchetypeRegistry", matched[FIELDS.RECORD_UUID], {"arch_enabled": next_state})
            return 0, {"ok": True, "taxonomy": updated}
        return 2, {"ok": False, "error": f"Unknown taxonomies action: {action!r}"}
    except (OSError, ValueError) as exc:
        return 1, {"ok": False, "error": str(exc)}


# ------------------------------------------------------------------
# Editorial Categories
# ------------------------------------------------------------------
def _resolve_category(crud: EntityCRUDService, identifier: str) -> Optional[Dict[str, Any]]:
    """Resolve category."""
    ident = (identifier or "").strip()
    if not ident:
        return None
    direct = crud.get_record("Category", ident)
    if direct is not None:
        return direct
    for row in crud.list_records("Category"):
        if str(row.get(FIELDS.CAT_SLUG) or "") == ident:
            return row
    return None


def _categories_create(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform categories create."""
    cat_name = args.name.strip()[:120]
    if not cat_name:
        return 1, {"ok": False, "error": "Category name is required."}
    cat_slug = sanitize_slug(args.slug or cat_name, fallback="category")[:120]
    parent_fk = None
    if getattr(args, "parent", None):
        parent_rec = _resolve_category(crud, args.parent)
        if parent_rec is None:
            return 1, {"ok": False, "error": f"Parent category not found: {args.parent!r}"}
        parent_fk = parent_rec[FIELDS.RECORD_UUID]
    created = crud.create_record(
        "Category",
        {
            "cat_name": cat_name,
            "cat_slug": cat_slug,
            "cat_archetype_id": "editorial",
            "cat_description": (args.description or "").strip()[:400],
            "cat_parent_uuid_fk": parent_fk,
            "cat_order": int(args.order or 0),
            "cat_active": True,
        },
    )
    return 0, {"ok": True, "category": created}


def _categories_update(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform categories update."""
    record = _resolve_category(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Category not found: {args.identifier!r}"}
    updates: Dict[str, Any] = {}
    if args.name is not None:
        updates[FIELDS.CAT_NAME] = args.name.strip()[:120]
    if args.slug is not None:
        updates[FIELDS.CAT_SLUG] = sanitize_slug(args.slug, fallback=record.get(FIELDS.CAT_SLUG) or "category")[:120]
    if args.description is not None:
        updates[FIELDS.CAT_DESCRIPTION] = args.description.strip()[:400]
    if args.order is not None:
        updates[FIELDS.CAT_ORDER] = int(args.order)
    if not updates:
        return 1, {"ok": False, "error": "No category update fields provided."}
    updated = crud.update_record("Category", record[FIELDS.RECORD_UUID], updates)
    return 0, {"ok": True, "category": updated}


def _categories_toggle(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform categories toggle."""
    record = _resolve_category(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Category not found: {args.identifier!r}"}
    updated = crud.update_record(
        "Category",
        record[FIELDS.RECORD_UUID],
        {"cat_active": not bool(record.get(FIELDS.CAT_ACTIVE, True))}
    )
    return 0, {"ok": True, "category": updated}


def _categories_delete(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform categories delete."""
    if not args.confirm:
        return 2, {"ok": False, "error": "Refusing to delete category without --confirm flag."}
    record = _resolve_category(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Category not found: {args.identifier!r}"}
    if str(record.get(FIELDS.CAT_SLUG) or "") == "uncategorized":
        return 1, {"ok": False, "error": "Cannot delete protected default 'uncategorized' category."}
    crud.delete_record("Category", record[FIELDS.RECORD_UUID])
    return 0, {"ok": True, "deleted_uuid": record[FIELDS.RECORD_UUID]}


def run_cli_categories(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Headless CRUD for editorial Category entries."""
    _ensure_bootstrapped(paths)
    crud = EntityCRUDService(paths)
    try:
        if args.categories_action == "list":
            rows = (
                [row for row in crud.list_records("Category")
                if (row.get(FIELDS.CAT_ARCHETYPE_ID) or "editorial") == "editorial"]
            )
            return 0, {"ok": True, "count": len(rows), "categories": rows}
        handlers = {
            "create": _categories_create,
            "update": _categories_update,
            "toggle": _categories_toggle,
            "delete": _categories_delete,
        }
        return handlers[args.categories_action](crud, args)
    except (OSError, ValueError) as exc:
        return 1, {"ok": False, "error": str(exc)}


# ------------------------------------------------------------------
# Editorial Authors
# ------------------------------------------------------------------
def _resolve_author(crud: EntityCRUDService, identifier: str) -> Optional[Dict[str, Any]]:
    """Resolve author."""
    ident = (identifier or "").strip()
    if not ident:
        return None
    direct = crud.get_record("AuthorProfile", ident)
    if direct is not None:
        return direct
    for row in crud.list_records("AuthorProfile"):
        if str(row.get(FIELDS.AUTHOR_DISPLAY_NAME) or "").lower() == ident.lower():
            return row
    return None


def _authors_create(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform authors create."""
    display_name = args.name.strip()[:120]
    if not display_name:
        return 1, {"ok": False, "error": "Author display name is required."}
    created = crud.create_record(
        "AuthorProfile",
        {
            "author_display_name": display_name,
            "author_bio": (args.bio or "").strip()[:1000],
            "author_avatar_asset_fk": (args.avatar or "").strip() or None,
            "author_links_json": (args.links or "").strip()[:4000],
        },
    )
    return 0, {"ok": True, "author": created}


def _authors_update(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform authors update."""
    record = _resolve_author(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Author not found: {args.identifier!r}"}
    updates: Dict[str, Any] = {}
    if args.name is not None:
        updates[FIELDS.AUTHOR_DISPLAY_NAME] = args.name.strip()[:120]
    if args.bio is not None:
        updates[FIELDS.AUTHOR_BIO] = args.bio.strip()[:1000]
    if args.avatar is not None:
        updates[FIELDS.AUTHOR_AVATAR_ASSET_FK] = args.avatar.strip() or None
    if args.links is not None:
        updates[FIELDS.AUTHOR_LINKS_JSON] = args.links.strip()[:4000]
    if not updates:
        return 1, {"ok": False, "error": "No author update fields provided."}
    updated = crud.update_record("AuthorProfile", record[FIELDS.RECORD_UUID], updates)
    return 0, {"ok": True, "author": updated}


def _authors_delete(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform authors delete."""
    if not args.confirm:
        return 2, {"ok": False, "error": "Refusing to delete author without --confirm flag."}
    record = _resolve_author(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Author not found: {args.identifier!r}"}
    author_uuid = record[FIELDS.RECORD_UUID]
    with crud.db.write_lock():
        for page_row in crud.list_records("PageRecord"):
            if page_row.get(FIELDS.PAGE_AUTHOR_UUID_FK) == author_uuid:
                crud.update_record("PageRecord", page_row[FIELDS.RECORD_UUID], {"page_author_uuid_fk": None})
        crud.delete_record("AuthorProfile", author_uuid)
    return 0, {"ok": True, "deleted_uuid": author_uuid}


def run_cli_authors(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Headless CRUD for AuthorProfile entries."""
    _ensure_bootstrapped(paths)
    crud = EntityCRUDService(paths)
    try:
        if args.authors_action == "list":
            rows = crud.list_records("AuthorProfile")
            return 0, {"ok": True, "count": len(rows), "authors": rows}
        handlers = {"create": _authors_create, "update": _authors_update, "delete": _authors_delete}
        return handlers[args.authors_action](crud, args)
    except (OSError, ValueError) as exc:
        return 1, {"ok": False, "error": str(exc)}


# ------------------------------------------------------------------
# Bulletins
# ------------------------------------------------------------------
def _resolve_bulletin(crud: EntityCRUDService, identifier: str) -> Optional[Dict[str, Any]]:
    """Resolve bulletin."""
    ident = (identifier or "").strip()
    if not ident:
        return None
    direct = crud.get_record("BulletinRecord", ident)
    if direct is not None:
        return direct
    for row in crud.list_records("BulletinRecord"):
        if str(row.get(FIELDS.BULLETIN_SLUG) or "") == ident:
            return row
    return None


def _bulletins_create(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform bulletins create."""
    title = args.title.strip()[:140]
    body_text = args.body.strip()[:280]
    if not title or not body_text:
        return 1, {"ok": False, "error": "Bulletin --title and --body are required."}
    slug = sanitize_slug(args.slug or title, fallback="bulletin")
    now_iso = utc_now_iso()
    created = crud.create_record(
        "BulletinRecord",
        {
            "bulletin_title": title,
            "bulletin_slug": slug,
            "bulletin_body": body_text,
            "bulletin_status": args.status,
            "bulletin_project_uuid_fk": (args.project or "").strip() or None,
            "bulletin_created_at": now_iso,
            "bulletin_updated_at": now_iso,
        },
    )
    return 0, {"ok": True, "bulletin": created}


def _bulletins_update(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform bulletins update."""
    record = _resolve_bulletin(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Bulletin not found: {args.identifier!r}"}
    updates: Dict[str, Any] = {}
    if args.title is not None:
        updates[FIELDS.BULLETIN_TITLE] = args.title.strip()[:140]
    if args.body is not None:
        updates[FIELDS.BULLETIN_BODY] = args.body.strip()[:280]
    if args.status is not None:
        updates[FIELDS.BULLETIN_STATUS] = args.status
    if args.project is not None:
        updates[FIELDS.BULLETIN_PROJECT_UUID_FK] = args.project.strip() or None
    if not updates:
        return 1, {"ok": False, "error": "No bulletin update fields provided."}
    updates[FIELDS.BULLETIN_UPDATED_AT] = utc_now_iso()
    updated = crud.update_record("BulletinRecord", record[FIELDS.RECORD_UUID], updates)
    return 0, {"ok": True, "bulletin": updated}


def _bulletins_delete(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform bulletins delete."""
    if not args.confirm:
        return 2, {"ok": False, "error": "Refusing to delete bulletin without --confirm flag."}
    record = _resolve_bulletin(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Bulletin not found: {args.identifier!r}"}
    crud.delete_record("BulletinRecord", record[FIELDS.RECORD_UUID])
    return 0, {"ok": True, "deleted_uuid": record[FIELDS.RECORD_UUID]}


def run_cli_bulletins(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Headless CRUD for BulletinRecord entries."""
    _ensure_bootstrapped(paths)
    crud = EntityCRUDService(paths)
    try:
        if args.bulletins_action == "list":
            rows = crud.list_records("BulletinRecord")
            if getattr(args, "status", None):
                rows = [row for row in rows if row.get(FIELDS.BULLETIN_STATUS) == args.status]
            return 0, {"ok": True, "count": len(rows), "bulletins": rows}
        handlers = {"create": _bulletins_create, "update": _bulletins_update, "delete": _bulletins_delete}
        return handlers[args.bulletins_action](crud, args)
    except (OSError, ValueError) as exc:
        return 1, {"ok": False, "error": str(exc)}


# ------------------------------------------------------------------
# Video Hub
# ------------------------------------------------------------------
def run_cli_videos(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Headless CRUD, playlists, and feed settings for Video Hub."""
    _ensure_bootstrapped(paths)
    video_svc = VideoHubService(paths)
    action = args.videos_action
    try:
        if action == "list":
            rows = video_svc.list_videos()
            return 0, {"ok": True, "count": len(rows), "videos": rows}
        if action == "create":
            form_data = {
                "extmedia_title": args.title,
                "extmedia_url": args.url,
                "extmedia_type": args.platform,
                "video_visibility": args.visibility,
                "video_description": args.summary or "",
                "video_tags": args.tags or "",
            }
            created = video_svc.create_video(form_data)
            return 0, {"ok": True, "video": created}
        if action == "delete":
            if not args.confirm:
                return 2, {"ok": False, "error": "Refusing to delete video without --confirm flag."}
            deleted = video_svc.delete_video(args.record_uuid)
            if not deleted:
                return 1, {"ok": False, "error": f"Video not found: {args.record_uuid!r}"}
            return 0, {"ok": True, "deleted_uuid": args.record_uuid}
        if action == "playlists":
            rows = video_svc.list_playlists()
            return 0, {"ok": True, "count": len(rows), "playlists": rows}
        if action == "settings":
            if args.feed_enabled is None and args.hero_mode is None:
                return 0, {"ok": True, "settings": video_svc.get_feed_settings()}
            current = video_svc.get_feed_settings()
            is_public = (
                (args.feed_enabled == "on")
                if args.feed_enabled else bool(current.get("video_feed_public", False))
            )
            form_data = {
                "video_feed_public": "1" if is_public else "",
                "video_feed_hero_mode": args.hero_mode or current.get("video_feed_hero_mode", "latest"),
                "video_feed_featured_uuid": current.get("video_feed_featured_uuid", ""),
            }
            saved = video_svc.save_feed_settings(form_data)
            return 0, {"ok": True, "settings": saved}
        return 2, {"ok": False, "error": f"Unknown videos action: {action!r}"}
    except (OSError, ValueError) as exc:
        return 1, {"ok": False, "error": str(exc)}


# ------------------------------------------------------------------
# Image Gallery
# ------------------------------------------------------------------
def run_cli_gallery(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Headless list, albums, assignments, delete, and settings for Image Gallery."""
    _ensure_bootstrapped(paths)
    gallery_svc = ImageGalleryService(paths)
    action = args.gallery_action
    try:
        if action == "list":
            rows = gallery_svc.list_images()
            return 0, {"ok": True, "count": len(rows), "images": rows}
        if action == "albums":
            rows = gallery_svc.list_albums()
            return 0, {"ok": True, "count": len(rows), "albums": rows}
        if action == "delete":
            if not args.confirm:
                return 2, {"ok": False, "error": "Refusing to delete gallery image without --confirm flag."}
            deleted = gallery_svc.delete_image(args.asset_uuid)
            if not deleted:
                return 1, {"ok": False, "error": f"Gallery image not found: {args.asset_uuid!r}"}
            return 0, {"ok": True, "deleted_uuid": args.asset_uuid}
        if action == "assign-post":
            updated = gallery_svc.assign_image_to_post(args.asset_uuid, args.page_uuid, slot=args.slot)
            return 0, {"ok": True, "assignment": updated}
        if action == "assign-project":
            slot_name = "hero" if bool(getattr(args, "hero", False)) else getattr(args, "slot", "featured")
            updated = gallery_svc.assign_image_to_project(args.asset_uuid, args.project_uuid, slot=slot_name)
            return 0, {"ok": True, "assignment": updated}
        if action == "settings":
            if args.feed_enabled is None:
                return 0, {"ok": True, "settings": gallery_svc.get_gallery_settings()}
            current = gallery_svc.get_gallery_settings()
            saved = gallery_svc.save_gallery_settings(
                {
                    "gallery_feed_public": "1" if args.feed_enabled == "on" else "",
                    "gallery_feed_hero_mode": current.get("gallery_feed_hero_mode", "latest"),
                    "gallery_feed_featured_uuid": current.get("gallery_feed_featured_uuid", ""),
                    "imgbb_api_key_ref": current.get("imgbb_api_key_ref", "ENV:IMGBB_API_KEY"),
                    "imgbb_default_expiration": str(current.get("imgbb_default_expiration", 0)),
                }
            )
            return 0, {"ok": True, "settings": saved}
        return 2, {"ok": False, "error": f"Unknown gallery action: {action!r}"}
    except (OSError, ValueError) as exc:
        return 1, {"ok": False, "error": str(exc)}


# ------------------------------------------------------------------
# Site Chrome (NavLink, SocialLink, AdUnit) & Widgets & Apps
# ------------------------------------------------------------------
def _chrome_add_nav(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform chrome add nav."""
    safe_href = sanitize_url(args.url, allow_relative=True)
    if not safe_href:
        return 1, {"ok": False, "error": f"Invalid nav URL: {args.url!r}"}
    created = crud.create_record(
        "NavLink",
        {
            "nav_display_label": args.label.strip()[:80],
            "nav_target_url": safe_href,
            "nav_zone": args.zone,
            "nav_order": int(args.order or 0),
        },
    )
    return 0, {"ok": True, "nav": created}


def _chrome_add_social(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform chrome add social."""
    safe_href = sanitize_url(args.url, allow_relative=False)
    if not safe_href:
        return 1, {"ok": False, "error": f"Invalid social URL: {args.url!r}"}
    created = crud.create_record(
        "SocialLink",
        {
            "social_platform_name": args.platform.strip()[:60],
            "social_target_url": safe_href,
            "social_order": int(args.order or 0),
        },
    )
    return 0, {"ok": True, "social": created}


def _chrome_add_ad(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform chrome add ad."""
    safe_href = sanitize_url(args.url, allow_relative=False)
    if not safe_href:
        return 1, {"ok": False, "error": f"Invalid ad target URL: {args.url!r}"}
    created = crud.create_record(
        "AdUnit",
        {
            "ad_name": args.label.strip()[:120],
            "ad_target_url": safe_href,
            "ad_zone": args.zone,
            "ad_banner_asset_fk": (args.banner_asset or "").strip() or None,
            "ad_active": True,
        },
    )
    return 0, {"ok": True, "ad": created}


def run_cli_chrome(paths: CMSPaths, args: argparse.Namespace, entity_name: str) -> Tuple[int, Dict[str, Any]]:
    """Headless list/add/delete for NavLink, SocialLink, and AdUnit."""
    _ensure_bootstrapped(paths)
    crud = EntityCRUDService(paths)
    action = args.chrome_action
    try:
        if action == "list":
            rows = crud.list_records(entity_name)
            return 0, {"ok": True, "entity": entity_name, "count": len(rows), "items": rows}
        if action == "delete":
            if not args.confirm:
                return 2, {"ok": False, "error": f"Refusing to delete {entity_name} without --confirm flag."}
            deleted = crud.delete_record(entity_name, args.record_uuid)
            if not deleted:
                return 1, {"ok": False, "error": f"{entity_name} not found: {args.record_uuid!r}"}
            return 0, {"ok": True, "deleted_uuid": args.record_uuid}
        if action == "add":
            add_map = {
                "NavLink": _chrome_add_nav,
                "SocialLink": _chrome_add_social,
                "AdUnit": _chrome_add_ad,
            }
            return add_map[entity_name](crud, args)
        return 2, {"ok": False, "error": f"Unknown action: {action!r}"}
    except (OSError, ValueError) as exc:
        return 1, {"ok": False, "error": str(exc)}


def run_cli_widgets(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Inspect reusable widget configs and slot assignments."""
    _ensure_bootstrapped(paths)
    crud = EntityCRUDService(paths)
    site_config = crud.get_site_config_map()
    action = args.widgets_action
    if action == "list":
        configs = (
            {widget_key: parse_widget_settings(site_config, widget_key)
            for widget_key in REUSABLE_WIDGET_REGISTRY}
        )
        return 0, {"ok": True, "widgets": configs, "slots": parse_widget_slots(site_config)}
    if action == "slots":
        if getattr(args, "slot", None) and getattr(args, "widget", None) is not None:
            slot_key = args.slot.strip()
            if slot_key not in PAGE_WIDGET_SLOTS:
                return 1, {"ok": False, "error": f"Unknown widget slot: {slot_key!r}"}
            widget_key = args.widget.strip()
            enabled_val = "false" if widget_key == "none" else "true"
            crud.set_site_config(slot_widget_key(slot_key), widget_key, group=WIDGET_SLOTS_GROUP)
            crud.set_site_config(slot_enabled_key(slot_key), enabled_val, group=WIDGET_SLOTS_GROUP)
            return 0, {"ok": True, "slots": parse_widget_slots(crud.get_site_config_map())}
        return 0, {"ok": True, "slots": parse_widget_slots(site_config)}
    return 2, {"ok": False, "error": f"Unknown widgets action: {action!r}"}


def run_cli_apps(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Headless list/upload/delete for StandaloneApp bundles."""
    _ensure_bootstrapped(paths)
    apps_svc = StandaloneAppsService(paths)
    action = args.apps_action
    try:
        if action == "list":
            rows = apps_svc.list_apps()
            return 0, {"ok": True, "count": len(rows), "apps": rows}
        if action == "upload":
            zip_path = Path(args.zip_path).expanduser()
            if not zip_path.is_file():
                return 1, {"ok": False, "error": f"ZIP file not found: {zip_path}"}
            created = apps_svc.upload_app_bundle(
                app_name=args.title,
                raw_bytes=zip_path.read_bytes(),
                filename=zip_path.name,
                description=getattr(args, "description", "") or "",
                entry_file=args.entry_file or "index.html",
            )
            return 0, {"ok": True, "app": created}
        if action == "delete":
            if not args.confirm:
                return 2, {"ok": False, "error": "Refusing to delete standalone app without --confirm flag."}
            deleted = apps_svc.delete_app(args.app_uuid)
            if not deleted:
                return 1, {"ok": False, "error": f"Standalone app not found: {args.app_uuid!r}"}
            return 0, {"ok": True, "deleted_uuid": args.app_uuid}
        return 2, {"ok": False, "error": f"Unknown apps action: {action!r}"}
    except (OSError, ValueError) as exc:
        return 1, {"ok": False, "error": str(exc)}

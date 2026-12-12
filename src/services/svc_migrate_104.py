"""
Tier 4 Service: Lossless 104 -> 105 / 105SF Legacy BEJSON_CMS Migration Bridge (Decomposed).
Uses Lib_PY/Core/lib_bejson_Core_bejson_core.py (105 / 105SF) and shared unpack_105_records().
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import src.lib  # noqa: F401
from lib_bejson_Core_bejson_core import (
    bejson_core_create_105,
    sf_core_add_record,
    sf_core_create_document,
    sf_core_define_field,
    sf_core_get_records,
)
from lib_bejson_Core_bejson_validator import validate_bejson

from src.domain.dom_security import safe_int, sanitize_slug
from src.infra.inf_db_105 import DB105Gateway, unpack_105_records
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService, markdown_to_html
from src.services.svc_lifecycle import bootstrap_cms


def _build_sf_record_dict(
    ordered_field_names: List[str],
    legacy_row_values: List[Any],
    value_offset: int,
) -> Dict[str, Any]:
    migrated_record_dict: Dict[str, Any] = {}
    for field_index, field_name in enumerate(ordered_field_names):
        if field_name == "record_uuid":
            continue
        cell_position = field_index + value_offset
        if cell_position < len(legacy_row_values):
            migrated_record_dict[field_name] = legacy_row_values[cell_position]
    return migrated_record_dict


def _convert_multi_entity_to_105sf(
    raw_doc: Dict[str, Any],
    format_version: str,
    records_types: List[str],
    primary_record_type: str,
    field_descriptors: List[Dict[str, Any]],
) -> Dict[str, Any]:
    sf_entities_map: Dict[str, List[Dict[str, Any]]] = {
        entity_name: [
            sf_core_define_field(
                str(field_item["name"]),
                str(field_item.get("type", "string")),
            )
            for field_item in field_descriptors
            if field_item.get("name") and field_item.get("name") != "record_uuid"
        ]
        for entity_name in records_types
    }
    if len(sf_entities_map) < 2:
        sf_entities_map["LegacyCompanion"] = [sf_core_define_field("placeholder_id", "string")]
    sf_document = sf_core_create_document(sf_entities_map, format_version="105SF", validate=True)
    ordered_field_names = [
        field_item["name"] for field_item in field_descriptors if field_item.get("name")
    ]
    value_offset = 1 if format_version == "105db" else 0
    for legacy_row_values in raw_doc.get("Values") or []:
        if isinstance(legacy_row_values, list):
            migrated_record_dict = _build_sf_record_dict(
                ordered_field_names, legacy_row_values, value_offset
            )
            sf_core_add_record(sf_document, primary_record_type, migrated_record_dict, enforce_fk=False)
    return sf_document


def _convert_legacy_doc_to_105_or_sf(raw_doc: Dict[str, Any]) -> Dict[str, Any]:
    """Upgrade a 104/104a/104db/105db document to validated 105 or 105SF."""
    format_version = str(raw_doc.get("Format_Version", "104"))
    if format_version in ("105", "105a", "105SF"):
        return raw_doc

    records_types = list(raw_doc.get("Records_Type") or ["Record"])
    primary_record_type = next(iter(records_types), "Record")
    field_descriptors = [
        dict(field_item)
        for field_item in (raw_doc.get("Fields") or [])
        if isinstance(field_item, dict)
    ]

    if len(records_types) >= 2 or format_version in ("104db", "105db"):
        return _convert_multi_entity_to_105sf(
            raw_doc, format_version, records_types, primary_record_type, field_descriptors
        )

    legacy_values = list(raw_doc.get("Values") or [])
    upgraded_document = bejson_core_create_105(primary_record_type, field_descriptors, legacy_values)
    validation_result = validate_bejson(upgraded_document)
    if not getattr(validation_result, "valid", True):
        raise ValueError(f"104->105 upgrade failed validation for {primary_record_type}")
    return upgraded_document


def _dry_run_upgrade_summary(raw_doc: Dict[str, Any], source_path: str) -> Dict[str, Any]:
    format_version = str(raw_doc.get("Format_Version", "unknown"))
    target_version = "105SF" if format_version in ("104db", "105db", "105SF") else "105"
    return {
        "source_path": source_path,
        "source_version": format_version,
        "target_version": target_version,
        "records_type": list(raw_doc.get("Records_Type") or []),
        "row_count": len(raw_doc.get("Values") or []),
        "needs_upgrade": format_version not in ("105", "105a", "105SF"),
    }


def _extract_upgraded_table_records(upgraded_doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    if upgraded_doc.get("Format_Version") != "105SF":
        return unpack_105_records(upgraded_doc)
    merged_records: List[Dict[str, Any]] = []
    for entity_name in upgraded_doc.get("Records_Type") or []:
        if str(entity_name) != "LegacyCompanion":
            merged_records.extend(sf_core_get_records(upgraded_doc, entity_name))
    return merged_records


def _upgrade_legacy_tables(
    data_dir: Path,
    dry_run: bool,
) -> Tuple[Dict[str, Any], Dict[str, List[Dict[str, Any]]]]:
    dry_reports: Dict[str, Any] = {}
    upgraded_tables: Dict[str, List[Dict[str, Any]]] = {}
    for table_file in sorted(data_dir.glob("*.bejson")):
        raw_doc = json.loads(table_file.read_text(encoding="utf-8"))
        table_stem = table_file.stem.lower()
        dry_reports[table_stem] = _dry_run_upgrade_summary(raw_doc, source_path=str(table_file))
        if not dry_run:
            upgraded_doc = _convert_legacy_doc_to_105_or_sf(raw_doc)
            upgraded_tables[table_stem] = _extract_upgraded_table_records(upgraded_doc)
    return dry_reports, upgraded_tables


def _copy_legacy_media_trees(paths: CMSPaths, legacy_root: Path) -> None:
    legacy_assets = legacy_root / "storage" / "mfdb" / "assets"
    if legacy_assets.exists():
        paths.assets_dir.mkdir(parents=True, exist_ok=True)
        for asset_item in legacy_assets.iterdir():
            if asset_item.is_file() and not asset_item.is_symlink() and asset_item.name != "default_page_image.webp":
                shutil.copy2(asset_item, paths.assets_dir / asset_item.name)

    legacy_apps = legacy_root / "storage" / "mfdb" / "standalone_apps"
    if legacy_apps.exists():
        paths.standalone_apps_dir.mkdir(parents=True, exist_ok=True)
        for app_item in legacy_apps.iterdir():
            if app_item.is_dir() and not app_item.is_symlink():
                dst_dir = paths.standalone_apps_dir / app_item.name
                if dst_dir.exists():
                    shutil.rmtree(dst_dir)
                shutil.copytree(app_item, dst_dir, symlinks=False)


def _import_categories_and_authors(
    crud: EntityCRUDService,
    upgraded_tables: Dict[str, List[Dict[str, Any]]],
) -> Tuple[Dict[str, str], Dict[str, str]]:
    cat_by_name: Dict[str, str] = {}
    for row in upgraded_tables.get("category", []) + upgraded_tables.get("categories", []):
        cat_name = row.get("cat_name") or row.get("name") or "General"
        cat_slug = row.get("cat_slug") or sanitize_slug(cat_name)
        created = crud.create_record(
            "Category",
            {
                "cat_slug": cat_slug,
                "cat_name": cat_name,
                "cat_description": row.get("cat_description") or "",
                "cat_parent_uuid_fk": None,
                "cat_archetype_id": row.get("cat_archetype_id") or "editorial",
                "cat_order": safe_int(row.get("cat_order"), 0),
                "cat_active": True,
            },
        )
        cat_by_name[cat_name.lower()] = created["record_uuid"]
        cat_by_name[cat_slug.lower()] = created["record_uuid"]

    author_by_name: Dict[str, str] = {}
    for row in upgraded_tables.get("authorprofile", []) + upgraded_tables.get("authors", []):
        author_name = row.get("author_display_name") or row.get("name") or "Author"
        created = crud.create_record(
            "AuthorProfile",
            {
                "author_display_name": author_name,
                "author_bio": row.get("author_bio") or "",
                "author_avatar_asset_fk": None,
                "author_links_json": row.get("author_links_json") or "[]",
            },
        )
        author_by_name[author_name.lower()] = created["record_uuid"]
    return cat_by_name, author_by_name


def _ensure_named_entity(
    crud: EntityCRUDService,
    cache_by_name: Dict[str, str],
    entity_name: str,
    raw_name: Optional[str],
    payload: Dict[str, Any],
) -> Optional[str]:
    if not raw_name:
        return None
    key = raw_name.strip().lower()
    if key in cache_by_name:
        return cache_by_name[key]
    created = crud.create_record(entity_name, payload)
    cache_by_name[key] = created["record_uuid"]
    return created["record_uuid"]


def _ensure_category(crud: EntityCRUDService, cat_by_name: Dict[str, str], name: Optional[str]) -> Optional[str]:
    cleaned = (name or "").strip()
    return _ensure_named_entity(
        crud,
        cat_by_name,
        "Category",
        cleaned,
        {
            "cat_slug": sanitize_slug(cleaned),
            "cat_name": cleaned,
            "cat_description": "",
            "cat_parent_uuid_fk": None,
            "cat_archetype_id": "editorial",
            "cat_order": 0,
            "cat_active": True,
        },
    )


def _ensure_author(crud: EntityCRUDService, author_by_name: Dict[str, str], name: Optional[str]) -> Optional[str]:
    cleaned = (name or "").strip()
    return _ensure_named_entity(
        crud,
        author_by_name,
        "AuthorProfile",
        cleaned,
        {
            "author_display_name": cleaned,
            "author_bio": "",
            "author_avatar_asset_fk": None,
            "author_links_json": "[]",
        },
    )


def _resolve_featured_asset(asset_by_fname: Dict[str, str], raw_image_name: Optional[str]) -> Optional[str]:
    cleaned = (raw_image_name or "").strip()
    if not cleaned or cleaned == "default_page_image.webp":
        return None
    return asset_by_fname.get(cleaned)


def _import_legacy_projects(
    crud: EntityCRUDService,
    legacy_pages: List[Dict[str, Any]],
    cat_by_name: Dict[str, str],
    asset_by_fname: Dict[str, str],
) -> Tuple[Dict[str, str], int]:
    legacy_to_new: Dict[str, str] = {}
    count = 0
    for row in legacy_pages:
        if (row.get("page_type") or "").strip().lower() != "project":
            continue
        legacy_uuid = row.get("page_uuid") or row["record_uuid"]
        created = crud.create_record(
            "ProjectShowcase",
            {
                "project_uuid": legacy_uuid,
                "project_slug": row.get("page_slug") or sanitize_slug(row.get("page_title") or "project"),
                "project_title": row.get("page_title") or "Untitled Project",
                "project_sub": row.get("page_excerpt") or "",
                "project_era": "105",
                "project_tech_stack": row.get("page_tech_stack") or "",
                "project_cat_uuid_fk": _ensure_category(crud, cat_by_name, row.get("page_cat_name")),
                "project_featured_asset_fk": _resolve_featured_asset(asset_by_fname, row.get("page_featured_img")),
                "project_github_url": row.get("page_github_url") or "",
                "project_demo_url": row.get("page_demo_url") or "",
                "project_spec_meta_json": "{}",
            },
        )
        legacy_to_new[legacy_uuid] = created["record_uuid"]
        count += 1
    return legacy_to_new, count


def _import_legacy_pages(
    crud: EntityCRUDService,
    legacy_pages: List[Dict[str, Any]],
    pages_db_dir: Path,
    cat_by_name: Dict[str, str],
    author_by_name: Dict[str, str],
    asset_by_fname: Dict[str, str],
    project_uuid_map: Dict[str, str],
) -> Tuple[int, int]:
    migrated_pages = 0
    migrated_bodies = 0
    for row in legacy_pages:
        if (row.get("page_type") or "").strip().lower() == "project":
            continue
        legacy_uuid = row.get("page_uuid") or row["record_uuid"]
        body_md, body_html, has_body = _read_legacy_page_body(pages_db_dir, legacy_uuid)
        if has_body:
            migrated_bodies += 1

        crud.create_record(
            "PageRecord",
            {
                "page_uuid": legacy_uuid,
                "page_slug": row.get("page_slug") or sanitize_slug(row.get("page_title") or "post"),
                "page_title": row.get("page_title") or "Untitled",
                "page_type": (row.get("page_type") or "blog").strip().lower(),
                "page_cat_uuid_fk": _ensure_category(crud, cat_by_name, row.get("page_cat_name")),
                "page_author_uuid_fk": _ensure_author(crud, author_by_name, row.get("page_author_name")),
                "page_featured_asset_fk": _resolve_featured_asset(asset_by_fname, row.get("page_featured_img")),
                "page_project_uuid_fk": project_uuid_map.get(row.get("page_project_uuid") or ""),
                "page_template_key": row.get("page_template_key") or "scaffold_blog_post.html",
                "page_excerpt": row.get("page_excerpt") or "",
                "page_topical_links_json": row.get("page_topical_links_json") or "[]",
                "page_featured_diagram_fk": "",
                "page_status": row.get("page_status") or "published",
            },
            body_markdown=body_md,
            body_html=body_html,
        )
        migrated_pages += 1
    return migrated_pages, migrated_bodies


def _read_legacy_page_body(pages_db_dir: Path, legacy_uuid: str) -> Tuple[str, Optional[str], bool]:
    body_file = pages_db_dir / f"{legacy_uuid}.json"
    if not body_file.exists():
        return "", None, False
    body_data = json.loads(body_file.read_text(encoding="utf-8"))
    body_md = body_data.get("markdown") or body_data.get("body_markdown") or body_data.get("content") or ""
    body_html = body_data.get("html") or body_data.get("body_html") or markdown_to_html(body_md)
    return body_md, body_html, True


def migrate_legacy_104_cms(
    paths: CMSPaths,
    legacy_root: Path,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Run dry-run or full lossless 104 -> 105 migration from a legacy BEJSON_CMS tree."""
    resolved_root = Path(legacy_root).expanduser().resolve()
    data_dir = resolved_root / "storage" / "mfdb" / "site_master" / "data"
    if not data_dir.exists():
        return {"ok": False, "error": f"Legacy 104 data directory not found: {data_dir}"}

    dry_reports, upgraded_tables = _upgrade_legacy_tables(data_dir, dry_run=dry_run)
    if dry_run:
        return {"ok": True, "dry_run": True, "tables": dry_reports}

    if not paths.manifest_path.exists():
        bootstrap_cms(paths)

    crud = EntityCRUDService(paths)
    db = DB105Gateway(paths)
    _copy_legacy_media_trees(paths, resolved_root)

    cat_by_name, author_by_name = _import_categories_and_authors(crud, upgraded_tables)
    asset_by_fname = {
        asset["asset_filename"]: asset["record_uuid"]
        for asset in crud.list_records("MediaAsset")
        if asset.get("asset_filename")
    }
    legacy_pages = upgraded_tables.get("pagerecord", []) + upgraded_tables.get("pages", [])
    project_uuid_map, migrated_projects = _import_legacy_projects(crud, legacy_pages, cat_by_name, asset_by_fname)
    migrated_pages, migrated_bodies = _import_legacy_pages(
        crud,
        legacy_pages,
        resolved_root / "storage" / "mfdb" / "pages_db",
        cat_by_name,
        author_by_name,
        asset_by_fname,
        project_uuid_map,
    )

    verify_errors = db.deep_verify()
    return {
        "ok": len(verify_errors) == 0,
        "migrated_pages": migrated_pages,
        "migrated_projects": migrated_projects,
        "migrated_bodies": migrated_bodies,
        "verify_errors": verify_errors,
    }

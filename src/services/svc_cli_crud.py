# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service: Headless CLI CRUD Handlers for Pages, Media, Docs, and Projects (M-09 / R-18 / V473 / V525).
Provides direct terminal CRUD parity over EntityCRUDService, MediaService, ProjectService,
GitHubPortfolioService, svc_documents, and svc_import with zero Flask or HTTP server dependency.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.domain.dom_projects import VALID_PROJECT_STATUSES, normalize_project_status
from src.domain.dom_security import sanitize_slug, validate_template_name
from src.infra.inf_paths import CMSPaths
from src.services.svc_documents import (
    ALLOWED_DOC_STATUSES,
    MAX_SINGLE_DOC_BYTES,
    allocate_unique_doc_slug,
    cleanup_unused_doc_asset,
    compile_ebook_for_slot,
    ingest_document_file,
    upsert_specification_metadata,
    validate_external_doc_url,
    validate_parent_doc,
)
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_github import GitHubPortfolioService
from src.services.svc_import import batch_import_html_pages
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_media import MediaService
from src.services.svc_projects import ProjectService
from src.infra.inf_schema_fields import FIELDS

_VALID_PAGE_TYPES = frozenset({"blog", "page", "article"})
_VALID_PAGE_STATUSES = frozenset({"published", "draft", "review", "archived"})


def _ensure_slot_bootstrapped(paths: CMSPaths) -> None:
    """Ensure slot bootstrapped."""
    if not paths.manifest_path.exists():
        bootstrap_cms(paths)


def _resolve_page(crud: EntityCRUDService, identifier: str) -> Optional[Dict[str, Any]]:
    """Resolve page."""
    needle = (identifier or "").strip()
    if not needle:
        return None
    direct = crud.get_record("PageRecord", needle)
    if direct is not None:
        return direct
    for row in crud.list_records("PageRecord"):
        if str(row.get(FIELDS.PAGE_SLUG) or "") == needle:
            return row
    return None


def _resolve_project(crud: EntityCRUDService, identifier: str) -> Optional[Dict[str, Any]]:
    """Resolve project."""
    needle = (identifier or "").strip()
    if not needle:
        return None
    direct = crud.get_record("ProjectShowcase", needle)
    if direct is not None:
        return direct
    for row in crud.list_records("ProjectShowcase"):
        if str(row.get(FIELDS.PROJECT_SLUG) or "") == needle:
            return row
    return None


def _resolve_category_fk(crud: EntityCRUDService, raw_value: Optional[str]) -> Optional[str]:
    """Resolve category fk."""
    needle = (raw_value or "").strip()
    if not needle:
        return None
    direct = crud.get_record("Category", needle)
    if direct is not None:
        return direct[FIELDS.RECORD_UUID]
    for row in crud.list_records("Category"):
        if str(row.get(FIELDS.CAT_SLUG) or "") == needle:
            return row[FIELDS.RECORD_UUID]
    raise ValueError(f"Category not found: {needle!r}")


def _resolve_author_fk(crud: EntityCRUDService, raw_value: Optional[str]) -> Optional[str]:
    """Resolve author fk."""
    needle = (raw_value or "").strip()
    if not needle:
        return None
    direct = crud.get_record("AuthorProfile", needle)
    if direct is not None:
        return direct[FIELDS.RECORD_UUID]
    for row in crud.list_records("AuthorProfile"):
        if str(row.get(FIELDS.AUTHOR_DISPLAY_NAME) or "").lower() == needle.lower():
            return row[FIELDS.RECORD_UUID]
    raise ValueError(f"Author not found: {needle!r}")


def _resolve_asset_fk(crud: EntityCRUDService, raw_value: Optional[str]) -> Optional[str]:
    """Resolve asset fk."""
    needle = (raw_value or "").strip()
    if not needle:
        return None
    direct = crud.get_record("MediaAsset", needle)
    if direct is not None:
        return direct[FIELDS.RECORD_UUID]
    raise ValueError(f"MediaAsset not found: {needle!r}")


def _unique_slug(crud: EntityCRUDService, page_type: str, raw_slug: str, exclude_uuid: str = "") -> str:
    """Perform unique slug."""
    base_slug = sanitize_slug(raw_slug, fallback="page")
    existing = {
        str(row.get(FIELDS.PAGE_SLUG) or "")
        for row in crud.list_records("PageRecord")
        if row.get(FIELDS.PAGE_TYPE) == page_type and row.get(FIELDS.RECORD_UUID) != exclude_uuid
    }
    candidate = base_slug
    counter = 2
    while candidate in existing:
        candidate = f"{base_slug}-{counter}"
        counter += 1
    return candidate


def _read_body_argument(args: argparse.Namespace) -> Optional[str]:
    """Read body argument."""
    if getattr(args, "body_file", None):
        return Path(args.body_file).expanduser().read_text(encoding="utf-8")
    if getattr(args, "body", None) is not None:
        return str(args.body)
    return None


def _pages_list(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform pages list."""
    rows = crud.list_records("PageRecord")
    status_filter = (args.status or "").strip().lower()
    type_filter = (args.type or "").strip().lower()
    query = (args.search or "").strip().lower()
    filtered: List[Dict[str, Any]] = []
    for row in rows:
        if status_filter and str(row.get(FIELDS.PAGE_STATUS) or "").lower() != status_filter:
            continue
        if type_filter and str(row.get(FIELDS.PAGE_TYPE) or "").lower() != type_filter:
            continue
        if query and query not in str(row.get(FIELDS.PAGE_TITLE)
            or "").lower() and query not in str(row.get(FIELDS.PAGE_SLUG) or "").lower():
            continue
        filtered.append(row)
    return 0, {"ok": True, "count": len(filtered), "pages": filtered}


def _pages_get(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform pages get."""
    record = _resolve_page(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Page not found: {args.identifier!r}"}
    body = crud.read_body(record[FIELDS.RECORD_UUID])
    return 0, {"ok": True, "page": record, "body": body}


def _pages_create(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform pages create."""
    title = (args.title or "").strip()
    if not title:
        return 1, {"ok": False, "error": "Page --title is required."}
    page_type = args.type if args.type in _VALID_PAGE_TYPES else "page"
    page_status = args.status if args.status in _VALID_PAGE_STATUSES else "draft"
    template_key = validate_template_name(args.template or "scaffold_content_page.html")
    body_md = _read_body_argument(args) or ""

    project_fk: Optional[str] = None
    raw_project = (getattr(args, "project", None) or "").strip()
    if raw_project:
        proj_rec = _resolve_project(crud, raw_project)
        if proj_rec is None:
            return 1, {"ok": False, "error": f"Project not found: {raw_project!r}"}
        project_fk = proj_rec[FIELDS.RECORD_UUID]

    cat_fk = _resolve_category_fk(crud, getattr(args, "category", None))
    author_fk = _resolve_author_fk(crud, getattr(args, "author", None))
    featured_fk = _resolve_asset_fk(crud, getattr(args, "featured_asset", None))
    og_fk = _resolve_asset_fk(crud, getattr(args, "og_asset", None))

    with crud.db.write_lock():
        slug = _unique_slug(crud, page_type, args.slug or title)
        created = crud.create_record(
            "PageRecord",
            {
                "page_slug": slug,
                "page_title": title,
                "page_type": page_type,
                "page_cat_uuid_fk": cat_fk,
                "page_author_uuid_fk": author_fk,
                "page_featured_asset_fk": featured_fk,
                "page_og_asset_fk": og_fk,
                "page_project_uuid_fk": project_fk,
                "page_template_key": template_key,
                "page_excerpt": (args.excerpt or "").strip(),
                "page_topical_links_json": "[]",
                "page_featured_diagram_fk": "",
                "page_status": page_status,
            },
            body_markdown=body_md,
        )
    return 0, {"ok": True, "page": created}


def _apply_page_fk_updates(crud: EntityCRUDService, args: argparse.Namespace, updates: Dict[str, Any]) -> None:
    """Apply page fk updates."""
    raw_project = getattr(args, "project", None)
    if raw_project is not None:
        cleaned_project = raw_project.strip()
        if not cleaned_project:
            updates[FIELDS.PAGE_PROJECT_UUID_FK] = None
        else:
            proj_rec = _resolve_project(crud, cleaned_project)
            if proj_rec is None:
                raise ValueError(f"Project not found: {cleaned_project!r}")
            updates[FIELDS.PAGE_PROJECT_UUID_FK] = proj_rec[FIELDS.RECORD_UUID]
    if getattr(args, "category", None) is not None:
        updates[FIELDS.PAGE_CAT_UUID_FK] = _resolve_category_fk(crud, args.category)
    if getattr(args, "author", None) is not None:
        updates[FIELDS.PAGE_AUTHOR_UUID_FK] = _resolve_author_fk(crud, args.author)
    if getattr(args, "featured_asset", None) is not None:
        updates[FIELDS.PAGE_FEATURED_ASSET_FK] = _resolve_asset_fk(crud, args.featured_asset)
    if getattr(args, "og_asset", None) is not None:
        updates[FIELDS.PAGE_OG_ASSET_FK] = _resolve_asset_fk(crud, args.og_asset)


def _pages_update(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform pages update."""
    record = _resolve_page(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Page not found: {args.identifier!r}"}
    updates: Dict[str, Any] = {}
    if args.title is not None:
        updates[FIELDS.PAGE_TITLE] = args.title.strip()
    if args.type is not None and args.type in _VALID_PAGE_TYPES:
        updates[FIELDS.PAGE_TYPE] = args.type
    if args.status is not None and args.status in _VALID_PAGE_STATUSES:
        updates[FIELDS.PAGE_STATUS] = args.status
    if args.excerpt is not None:
        updates[FIELDS.PAGE_EXCERPT] = args.excerpt.strip()
    _apply_page_fk_updates(crud, args, updates)
    target_type = updates.get(FIELDS.PAGE_TYPE, record.get(FIELDS.PAGE_TYPE, "page"))
    if args.slug is not None:
        updates[FIELDS.PAGE_SLUG] = _unique_slug(crud, target_type, args.slug, exclude_uuid=record[FIELDS.RECORD_UUID])
    body_md = _read_body_argument(args)
    if not updates and body_md is None:
        return 1, {"ok": False, "error": "No update fields provided."}
    updated = crud.update_record("PageRecord", record[FIELDS.RECORD_UUID], updates, body_markdown=body_md)
    return 0, {"ok": True, "page": updated}


def _pages_duplicate(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform pages duplicate."""
    record = _resolve_page(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Page not found: {args.identifier!r}"}
    body_doc = crud.read_body(record[FIELDS.RECORD_UUID])
    page_type = str(record.get(FIELDS.PAGE_TYPE) or "page")
    with crud.db.write_lock():
        new_slug = _unique_slug(crud, page_type, f"{record.get(FIELDS.PAGE_SLUG) or 'page'}-copy")
        created = crud.create_record(
            "PageRecord",
            {
                "page_slug": new_slug,
                "page_title": f"{record.get(FIELDS.PAGE_TITLE) or 'Untitled'} (Copy)",
                "page_type": page_type,
                "page_cat_uuid_fk": record.get(FIELDS.PAGE_CAT_UUID_FK),
                "page_author_uuid_fk": record.get(FIELDS.PAGE_AUTHOR_UUID_FK),
                "page_featured_asset_fk": record.get(FIELDS.PAGE_FEATURED_ASSET_FK),
                "page_og_asset_fk": record.get(FIELDS.PAGE_OG_ASSET_FK),
                "page_project_uuid_fk": record.get(FIELDS.PAGE_PROJECT_UUID_FK),
                "page_template_key": record.get(FIELDS.PAGE_TEMPLATE_KEY) or "scaffold_content_page.html",
                "page_excerpt": record.get(FIELDS.PAGE_EXCERPT) or "",
                "page_topical_links_json": record.get(FIELDS.PAGE_TOPICAL_LINKS_JSON) or "[]",
                "page_featured_diagram_fk": record.get(FIELDS.PAGE_FEATURED_DIAGRAM_FK) or "",
                "page_status": "draft",
            },
            body_markdown=str(body_doc.get("body_markdown") or ""),
            body_html=str(body_doc.get("body_html") or ""),
        )
    return 0, {"ok": True, "page": created}


def _pages_import_html(
    paths: CMSPaths,
    crud: EntityCRUDService,
    args: argparse.Namespace
) -> Tuple[int, Dict[str, Any]]:
    """Perform pages import html."""
    file_entries: List[Tuple[str, bytes]] = []
    for raw_target in args.paths:
        target_path = Path(raw_target).expanduser().resolve()
        if target_path.is_dir():
            for html_file in sorted(target_path.glob("*.html")):
                file_entries.append((html_file.name, html_file.read_bytes()))
        elif target_path.is_file():
            file_entries.append((target_path.name, target_path.read_bytes()))
        else:
            return 1, {"ok": False, "error": f"HTML import path not found: {raw_target!r}"}
    if not file_entries:
        return 1, {"ok": False, "error": "No HTML files found to import."}
    cat_fk = _resolve_category_fk(crud, getattr(args, "category", None))
    author_fk = _resolve_author_fk(crud, getattr(args, "author", None))
    summary = batch_import_html_pages(
        paths,
        file_entries,
        category_uuid=cat_fk,
        author_uuid=author_fk,
        page_type=args.type,
        page_status=args.status,
    )
    return 0, {"ok": True, **summary}


def _pages_delete(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform pages delete."""
    if not args.confirm:
        return 2, {"ok": False, "error": "Refusing to delete page without --confirm flag."}
    record = _resolve_page(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Page not found: {args.identifier!r}"}
    crud.delete_record("PageRecord", record[FIELDS.RECORD_UUID])
    return 0, {"ok": True, "deleted_uuid": record[FIELDS.RECORD_UUID], "slug": record.get(FIELDS.PAGE_SLUG, "")}


def run_cli_pages(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Dispatch headless `cms_cli.py pages <action>` commands."""
    _ensure_slot_bootstrapped(paths)
    crud = EntityCRUDService(paths)
    try:
        if args.pages_action == "import-html":
            return _pages_import_html(paths, crud, args)
        handlers = {
            "list": _pages_list,
            "get": _pages_get,
            "create": _pages_create,
            "update": _pages_update,
            "duplicate": _pages_duplicate,
            "delete": _pages_delete,
        }
        return handlers[args.pages_action](crud, args)
    except (OSError, ValueError) as exc:
        return 1, {"ok": False, "error": str(exc)}


def _media_list(media_svc: MediaService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform media list."""
    domain_filter = (args.domain or "").strip().lower()
    role_filter = (args.role or "").strip().lower()
    assets = media_svc.list_assets()
    filtered = [
        item
        for item in assets
        if (not domain_filter or str(item.get(FIELDS.ASSET_DOMAIN) or "").lower() == domain_filter)
        and (not role_filter or str(item.get(FIELDS.ASSET_ROLE) or "").lower() == role_filter)
    ]
    return 0, {"ok": True, "count": len(filtered), "assets": filtered}


def _media_upload(media_svc: MediaService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform media upload."""
    src_path = Path(args.file_path).expanduser()
    if not src_path.is_file():
        return 1, {"ok": False, "error": f"File not found: {src_path}"}
    result = media_svc.upload_bytes(
        src_path.name,
        src_path.read_bytes(),
        domain=args.domain,
        role=args.role,
        caption=args.caption or "",
        keep_unused=bool(args.keep_unused),
    )
    return 0, {"ok": True, "asset": result["asset"]}


def _media_register_url(media_svc: MediaService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform media register url."""
    result = media_svc.register_external_url(
        raw_url=args.url,
        title=args.title or "",
        caption=args.caption or "",
        domain=args.domain,
        role=args.role,
        media_type=args.media_type or "",
        keep_unused=not bool(getattr(args, "no_keep", False)),
    )
    return 0, {"ok": True, **result}


def _media_toggle_keep(media_svc: MediaService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform media toggle keep."""
    existing = next((item for item in media_svc.list_assets() if item.get(FIELDS.RECORD_UUID) == args.asset_uuid), None)
    if existing is None:
        return 1, {"ok": False, "error": f"Media asset not found: {args.asset_uuid!r}"}
    next_keep = not bool(existing.get(FIELDS.ASSET_KEEP_UNUSED, False))
    updated = media_svc.update_asset_metadata(args.asset_uuid, {"asset_keep_unused": next_keep})
    return 0, {"ok": True, "asset": updated}


def _media_delete(media_svc: MediaService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform media delete."""
    if not args.confirm:
        return 2, {"ok": False, "error": "Refusing to delete media asset without --confirm flag."}
    deleted = media_svc.delete_asset(args.asset_uuid)
    if not deleted:
        return 1, {"ok": False, "error": f"Media asset not found: {args.asset_uuid!r}"}
    return 0, {"ok": True, "deleted_uuid": args.asset_uuid}


def _media_audit(media_svc: MediaService, _args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform media audit."""
    audit = media_svc.audit_orphaned_storage()
    return 0, {"ok": True, "audit": audit}


def _media_gc(media_svc: MediaService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform media gc."""
    report = media_svc.garbage_collect_orphans(
        remove_unregistered=True,
        remove_orphaned_bodies=True,
        remove_orphaned_thumbs=True,
        remove_unused_records=bool(getattr(args, "include_unused_records", False)),
        dry_run=bool(getattr(args, "dry_run", False)),
    )
    return 0, {"ok": True, "gc": report}


def run_cli_media(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Dispatch headless `cms_cli.py media <action>` commands."""
    _ensure_slot_bootstrapped(paths)
    media_svc = MediaService(paths)
    handlers = {
        "list": _media_list,
        "upload": _media_upload,
        "register-url": _media_register_url,
        "toggle-keep": _media_toggle_keep,
        "delete": _media_delete,
        "audit": _media_audit,
        "gc": _media_gc,
    }
    try:
        return handlers[args.media_action](media_svc, args)
    except (OSError, ValueError) as exc:
        return 1, {"ok": False, "error": str(exc)}


def _resolve_doc(crud: EntityCRUDService, identifier: str) -> Optional[Dict[str, Any]]:
    """Resolve doc."""
    ident = (identifier or "").strip()
    if not ident:
        return None
    direct = crud.get_record("DocumentRecord", ident)
    if direct is not None:
        return direct
    for row in crud.list_records("DocumentRecord"):
        if row.get(FIELDS.DOC_SLUG) == ident:
            return row
    return None


def _docs_list(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform docs list."""
    rows = crud.list_records("DocumentRecord")
    if getattr(args, "format", None):
        rows = [row for row in rows if row.get(FIELDS.DOC_FORMAT) == args.format]
    if getattr(args, "status", None):
        rows = [row for row in rows if row.get(FIELDS.DOC_STATUS) == args.status]
    rows.sort(key=lambda row: (int(row.get(FIELDS.DOC_TOC_ORDER) or 0), str(row.get(FIELDS.DOC_TITLE) or "")))
    return 0, {"ok": True, "count": len(rows), "documents": rows}


def _docs_get(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform docs get."""
    record = _resolve_doc(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Document not found: {args.identifier}"}
    spec = next(
        (row for row in crud.list_records("SpecificationMetadata")
            if row.get(FIELDS.SPEC_DOC_UUID_FK) == record[FIELDS.RECORD_UUID]),
        None
    )
    return 0, {"ok": True, "document": record, "metadata": spec, "body": crud.read_body(record[FIELDS.RECORD_UUID])}


def _validate_cli_doc_fks(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[Optional[str], Optional[str]]:
    """Validate cli doc fks."""
    cat_uuid = (getattr(args, "category", "") or "").strip() or None
    if cat_uuid and crud.get_record("Category", cat_uuid) is None:
        raise ValueError(f"Category not found: {cat_uuid}")
    parent_uuid = validate_parent_doc(crud, getattr(args, "parent", "") or "")
    return cat_uuid, parent_uuid


def _docs_import(paths: CMSPaths, crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform docs import."""
    file_path = Path(args.file_path).expanduser().resolve()
    if not file_path.is_file():
        return 1, {"ok": False, "error": f"File not found: {args.file_path}"}
    if file_path.stat().st_size > MAX_SINGLE_DOC_BYTES:
        return 1, {"ok": False, "error": f"File exceeds {MAX_SINGLE_DOC_BYTES} byte limit."}
    cat_uuid, parent_uuid = _validate_cli_doc_fks(crud, args)
    status = args.status if args.status in ALLOWED_DOC_STATUSES else "published"
    ingested = ingest_document_file(
        paths,
        file_path.name,
        file_path.read_bytes(),
        title_override=(args.title or "").strip()
    )
    slug = allocate_unique_doc_slug(crud, (args.slug or "").strip() or ingested[FIELDS.DOC_TITLE])
    doc = crud.create_record(
        "DocumentRecord",
        {
            "doc_slug": slug,
            "doc_title": ingested[FIELDS.DOC_TITLE],
            "doc_format": ingested[FIELDS.DOC_FORMAT],
            "doc_source_mode": "import",
            "doc_external_url": "",
            "doc_asset_fk": ingested[FIELDS.DOC_ASSET_FK],
            "doc_summary": (args.summary or "").strip() or ingested[FIELDS.DOC_SUMMARY],
            "doc_toc_level": max(1, min(6, int(args.level or 1))),
            "doc_toc_order": int(args.order or 0),
            "doc_cat_uuid_fk": cat_uuid,
            "doc_parent_doc_fk": parent_uuid,
            "doc_status": status,
        },
        body_markdown=ingested["body_markdown"],
        body_html=ingested["body_html"],
    )
    spec = upsert_specification_metadata(
        crud,
        doc[FIELDS.RECORD_UUID],
        {
            "spec_version": args.spec_version or "",
            "spec_author": args.author or "",
            "spec_release_ver": args.release_ver or "",
            "spec_relational_id": args.relational_id or "",
        },
    )
    return 0, {"ok": True, "document": doc, "metadata": spec}


def _docs_link(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform docs link."""
    ext_url = validate_external_doc_url(args.url)
    title = (args.title or "").strip()
    if not title:
        return 1, {"ok": False, "error": "--title is required when linking an external document."}
    cat_uuid, parent_uuid = _validate_cli_doc_fks(crud, args)
    status = args.status if args.status in ALLOWED_DOC_STATUSES else "published"
    slug = allocate_unique_doc_slug(crud, (args.slug or "").strip() or title)
    doc = crud.create_record(
        "DocumentRecord",
        {
            "doc_slug": slug,
            "doc_title": title,
            "doc_format": "external",
            "doc_source_mode": "external",
            "doc_external_url": ext_url,
            "doc_asset_fk": None,
            "doc_summary": (args.summary or "").strip(),
            "doc_toc_level": max(1, min(6, int(args.level or 1))),
            "doc_toc_order": int(args.order or 0),
            "doc_cat_uuid_fk": cat_uuid,
            "doc_parent_doc_fk": parent_uuid,
            "doc_status": status,
        },
        body_markdown="",
        body_html="",
    )
    spec = upsert_specification_metadata(
        crud,
        doc[FIELDS.RECORD_UUID],
        {
            "spec_version": args.spec_version or "",
            "spec_author": args.author or "",
            "spec_release_ver": args.release_ver or "",
            "spec_relational_id": args.relational_id or "",
        },
    )
    return 0, {"ok": True, "document": doc, "metadata": spec}


def _docs_update(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform docs update."""
    record = _resolve_doc(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Document not found: {args.identifier}"}
    updates: Dict[str, Any] = {}
    if args.title is not None:
        updates[FIELDS.DOC_TITLE] = args.title.strip()
    if args.slug is not None:
        updates[FIELDS.DOC_SLUG] = allocate_unique_doc_slug(
            crud,
            args.slug.strip(),
            exclude_uuid=record[FIELDS.RECORD_UUID]
        )
    if args.summary is not None:
        updates[FIELDS.DOC_SUMMARY] = args.summary.strip()
    if args.status is not None and args.status in ALLOWED_DOC_STATUSES:
        updates[FIELDS.DOC_STATUS] = args.status
    if args.order is not None:
        updates[FIELDS.DOC_TOC_ORDER] = int(args.order)
    if args.level is not None:
        updates[FIELDS.DOC_TOC_LEVEL] = max(1, min(6, int(args.level)))
    body_md = _read_body_argument(args)
    if not updates and body_md is None:
        return 1, {"ok": False, "error": "No document update fields provided."}
    updated = crud.update_record("DocumentRecord", record[FIELDS.RECORD_UUID], updates, body_markdown=body_md)
    return 0, {"ok": True, "document": updated}


def _docs_ebook_build(paths: CMSPaths) -> Tuple[int, Dict[str, Any]]:
    """Perform docs ebook build."""
    result = compile_ebook_for_slot(paths)
    return 0, {"ok": True, **result}


def _docs_delete(paths: CMSPaths, crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform docs delete."""
    if not getattr(args, "confirm", False):
        return 2, {"ok": False, "error": "Refusing to delete document without --confirm flag."}
    record = _resolve_doc(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Document not found: {args.identifier}"}
    old_asset_fk = record.get(FIELDS.DOC_ASSET_FK)
    crud.delete_record("DocumentRecord", record[FIELDS.RECORD_UUID])
    ProjectService(paths).detach_deleted_document(record[FIELDS.RECORD_UUID])
    cleanup_unused_doc_asset(paths, crud, old_asset_fk)
    return 0, {"ok": True, "deleted_uuid": record[FIELDS.RECORD_UUID], "doc_slug": record.get(FIELDS.DOC_SLUG)}


def run_cli_docs(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Dispatch `cms_cli.py docs <action>` directly over EntityCRUDService and svc_documents."""
    _ensure_slot_bootstrapped(paths)
    crud = EntityCRUDService(paths)
    action = args.docs_action
    try:
        if action == "list":
            return _docs_list(crud, args)
        if action == "get":
            return _docs_get(crud, args)
        if action == "import":
            return _docs_import(paths, crud, args)
        if action == "link":
            return _docs_link(crud, args)
        if action == "update":
            return _docs_update(crud, args)
        if action == "ebook-build":
            return _docs_ebook_build(paths)
        if action == "delete":
            return _docs_delete(paths, crud, args)
        return 1, {"ok": False, "error": f"Unknown docs action: {action}"}
    except (OSError, ValueError) as exc:
        return 1, {"ok": False, "error": str(exc)}


def _projects_list(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform projects list."""
    rows = crud.list_records("ProjectShowcase")
    status_filter = (getattr(args, "status", None) or "").strip().lower()
    if status_filter:
        rows = (
            [row for row in rows
            if normalize_project_status(row.get(FIELDS.PROJECT_STATUS) or "published") == status_filter]
        )
    query = (getattr(args, "search", None) or "").strip().lower()
    if query:
        rows = [
            row
            for row in rows
            if query in str(row.get(FIELDS.PROJECT_TITLE) or "").lower()
            or query in str(row.get(FIELDS.PROJECT_SLUG) or "").lower()
        ]
    return 0, {"ok": True, "count": len(rows), "projects": rows}


def _projects_get(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform projects get."""
    record = _resolve_project(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Project not found: {args.identifier!r}"}
    return 0, {"ok": True, "project": record}


def _projects_create(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform projects create."""
    title = (args.title or "").strip()
    if not title:
        return 1, {"ok": False, "error": "Project --title is required."}
    status = (args.status or "published").strip().lower()
    if status not in VALID_PROJECT_STATUSES:
        return 1, {"ok": False, "error": f"Invalid project status: {status!r}"}
    repo_url = (getattr(args, "repo", "") or "").strip()
    bindings = {"project_repo": repo_url} if repo_url else None
    created = ProjectService(paths).create_project(
        title=title,
        slug=(args.slug or "").strip(),
        subtitle=(args.subtitle or "").strip(),
        era=(args.era or "105").strip(),
        tech_stack=(args.tech_stack or "").strip(),
        github_url=repo_url,
        demo_url=(args.demo or "").strip(),
        overview_md=(args.overview or "").strip(),
        bindings=bindings,
        project_status=status,
    )
    return 0, {"ok": True, "project": created}


def _pick_str(override_val: Optional[str], existing_val: Any, default: str = "") -> str:
    """Perform pick str."""
    return override_val if override_val is not None else str(existing_val or default)


def _projects_update(paths: CMSPaths, crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform projects update."""
    record = _resolve_project(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Project not found: {args.identifier!r}"}
    status = args.status.strip().lower() if args.status is not None else None
    if status is not None and status not in VALID_PROJECT_STATUSES:
        return 1, {"ok": False, "error": f"Invalid project status: {status!r}"}
    repo_url = _pick_str(args.repo, record.get(FIELDS.PROJECT_GITHUB_URL)).strip()
    bindings = {"project_repo": repo_url} if args.repo is not None else None
    updated = ProjectService(paths).update_project(
        project_uuid=record[FIELDS.RECORD_UUID],
        title=_pick_str(args.title, record.get(FIELDS.PROJECT_TITLE)),
        slug=_pick_str(args.slug, record.get(FIELDS.PROJECT_SLUG)),
        subtitle=_pick_str(args.subtitle, record.get(FIELDS.PROJECT_SUB)),
        era=_pick_str(args.era, record.get(FIELDS.PROJECT_ERA), "105"),
        tech_stack=_pick_str(args.tech_stack, record.get(FIELDS.PROJECT_TECH_STACK)),
        cat_uuid_fk=record.get(FIELDS.PROJECT_CAT_UUID_FK),
        featured_asset_fk=record.get(FIELDS.PROJECT_FEATURED_ASSET_FK),
        github_url=repo_url,
        demo_url=_pick_str(args.demo, record.get(FIELDS.PROJECT_DEMO_URL)),
        overview_md=args.overview,
        bindings=bindings,
        project_status=status,
    )
    return 0, {"ok": True, "project": updated}


def _projects_github_sync(
    paths: CMSPaths,
    crud: EntityCRUDService,
    args: argparse.Namespace
) -> Tuple[int, Dict[str, Any]]:
    """Perform projects github sync."""
    github_svc = GitHubPortfolioService(paths)
    if getattr(args, "username", None):
        result = github_svc.import_user_repos(args.username.strip())
        return 0, {"ok": True, **result}
    if getattr(args, "identifier", None):
        record = _resolve_project(crud, args.identifier)
        if record is None:
            return 1, {"ok": False, "error": f"Project not found: {args.identifier!r}"}
        result = github_svc.sync_project_stats(record[FIELDS.RECORD_UUID])
        return 0, {"ok": True, **result}
    return 1, {"ok": False, "error": "Provide either --username or --project <identifier> for github-sync."}


def _projects_subpages_list(
    paths: CMSPaths,
    crud: EntityCRUDService,
    args: argparse.Namespace
) -> Tuple[int, Dict[str, Any]]:
    """Perform projects subpages list."""
    record = _resolve_project(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Project not found: {args.identifier!r}"}
    subpages = ProjectService(paths).list_sub_pages(record[FIELDS.RECORD_UUID])
    return 0, {"ok": True, "count": len(subpages), "subpages": subpages}


def _projects_subpages_upsert(
    paths: CMSPaths,
    crud: EntityCRUDService,
    args: argparse.Namespace
) -> Tuple[int, Dict[str, Any]]:
    """Perform projects subpages upsert."""
    record = _resolve_project(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Project not found: {args.identifier!r}"}
    body_md = _read_body_argument(args) or ""
    saved = ProjectService(paths).upsert_sub_page(
        project_uuid=record[FIELDS.RECORD_UUID],
        title=args.title.strip(),
        body_md=body_md,
        sub_slug=(args.sub_slug or "").strip(),
        order=args.order,
    )
    return 0, {"ok": True, "subpage": saved}


def _projects_delete(paths: CMSPaths, crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Perform projects delete."""
    if not args.confirm:
        return 2, {"ok": False, "error": "Refusing to delete project without --confirm flag."}
    record = _resolve_project(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Project not found: {args.identifier!r}"}
    ProjectService(paths).delete_project(record[FIELDS.RECORD_UUID])
    return 0, {"ok": True, "deleted_uuid": record[FIELDS.RECORD_UUID], "slug": record.get(FIELDS.PROJECT_SLUG, "")}


def run_cli_projects(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Dispatch headless `cms_cli.py projects <action>` commands."""
    _ensure_slot_bootstrapped(paths)
    crud = EntityCRUDService(paths)
    action = args.projects_action
    try:
        if action == "list":
            return _projects_list(crud, args)
        if action == "get":
            return _projects_get(crud, args)
        if action == "create":
            return _projects_create(paths, args)
        if action == "update":
            return _projects_update(paths, crud, args)
        if action == "github-sync":
            return _projects_github_sync(paths, crud, args)
        if action == "subpages-list":
            return _projects_subpages_list(paths, crud, args)
        if action == "subpages-upsert":
            return _projects_subpages_upsert(paths, crud, args)
        if action == "delete":
            return _projects_delete(paths, crud, args)
        return 1, {"ok": False, "error": f"Unknown projects action: {action}"}
    except (OSError, ValueError) as exc:
        return 1, {"ok": False, "error": str(exc)}

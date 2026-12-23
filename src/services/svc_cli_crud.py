# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service: Headless CLI CRUD Handlers for Pages & Media (M-09 / R-18 / V473).
Provides direct terminal CRUD parity over EntityCRUDService and MediaService with
zero Flask or HTTP server dependency.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.domain.dom_projects import VALID_PROJECT_STATUSES, normalize_project_status
from src.domain.dom_security import sanitize_slug, validate_template_name
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_media import MediaService
from src.services.svc_projects import ProjectService
from src.services.svc_documents import (
    ALLOWED_DOC_STATUSES,
    MAX_SINGLE_DOC_BYTES,
    validate_parent_doc,
    allocate_unique_doc_slug,
    cleanup_unused_doc_asset,
    ingest_document_file,
    upsert_specification_metadata,
    validate_external_doc_url,
)

_VALID_PAGE_TYPES = frozenset({"blog", "page", "article"})
_VALID_PAGE_STATUSES = frozenset({"published", "draft", "review", "archived"})


def _ensure_slot_bootstrapped(paths: CMSPaths) -> None:
    if not paths.manifest_path.exists():
        bootstrap_cms(paths)


def _resolve_page(crud: EntityCRUDService, identifier: str) -> Optional[Dict[str, Any]]:
    needle = (identifier or "").strip()
    if not needle:
        return None
    direct = crud.get_record("PageRecord", needle)
    if direct is not None:
        return direct
    for row in crud.list_records("PageRecord"):
        if str(row.get("page_slug") or "") == needle:
            return row
    return None


def _resolve_project(crud: EntityCRUDService, identifier: str) -> Optional[Dict[str, Any]]:
    needle = (identifier or "").strip()
    if not needle:
        return None
    direct = crud.get_record("ProjectShowcase", needle)
    if direct is not None:
        return direct
    for row in crud.list_records("ProjectShowcase"):
        if str(row.get("project_slug") or "") == needle:
            return row
    return None


def _unique_slug(crud: EntityCRUDService, page_type: str, raw_slug: str, exclude_uuid: str = "") -> str:
    base_slug = sanitize_slug(raw_slug, fallback="page")
    existing = {
        str(row.get("page_slug") or "")
        for row in crud.list_records("PageRecord")
        if row.get("page_type") == page_type and row.get("record_uuid") != exclude_uuid
    }
    candidate = base_slug
    counter = 2
    while candidate in existing:
        candidate = f"{base_slug}-{counter}"
        counter += 1
    return candidate


def _read_body_argument(args: argparse.Namespace) -> Optional[str]:
    if getattr(args, "body_file", None):
        return Path(args.body_file).expanduser().read_text(encoding="utf-8")
    if getattr(args, "body", None) is not None:
        return str(args.body)
    return None


def _pages_list(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    rows = crud.list_records("PageRecord")
    status_filter = (args.status or "").strip().lower()
    type_filter = (args.type or "").strip().lower()
    query = (args.search or "").strip().lower()
    filtered: List[Dict[str, Any]] = []
    for row in rows:
        if status_filter and str(row.get("page_status") or "").lower() != status_filter:
            continue
        if type_filter and str(row.get("page_type") or "").lower() != type_filter:
            continue
        if query and query not in str(row.get("page_title") or "").lower() and query not in str(row.get("page_slug") or "").lower():
            continue
        filtered.append(row)
    return 0, {"ok": True, "count": len(filtered), "pages": filtered}


def _pages_get(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    record = _resolve_page(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Page not found: {args.identifier!r}"}
    body = crud.read_body(record["record_uuid"])
    return 0, {"ok": True, "page": record, "body": body}


def _pages_create(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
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
        project_fk = proj_rec["record_uuid"]

    with crud.db.write_lock():
        slug = _unique_slug(crud, page_type, args.slug or title)
        created = crud.create_record(
            "PageRecord",
            {
                "page_slug": slug,
                "page_title": title,
                "page_type": page_type,
                "page_cat_uuid_fk": None,
                "page_author_uuid_fk": None,
                "page_featured_asset_fk": None,
                "page_og_asset_fk": None,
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


def _pages_update(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    record = _resolve_page(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Page not found: {args.identifier!r}"}
    updates: Dict[str, Any] = {}
    if args.title is not None:
        updates["page_title"] = args.title.strip()
    if args.type is not None and args.type in _VALID_PAGE_TYPES:
        updates["page_type"] = args.type
    if args.status is not None and args.status in _VALID_PAGE_STATUSES:
        updates["page_status"] = args.status
    if args.excerpt is not None:
        updates["page_excerpt"] = args.excerpt.strip()
    raw_project = getattr(args, "project", None)
    if raw_project is not None:
        cleaned_project = raw_project.strip()
        if not cleaned_project:
            updates["page_project_uuid_fk"] = None
        else:
            proj_rec = _resolve_project(crud, cleaned_project)
            if proj_rec is None:
                return 1, {"ok": False, "error": f"Project not found: {cleaned_project!r}"}
            updates["page_project_uuid_fk"] = proj_rec["record_uuid"]
    target_type = updates.get("page_type", record.get("page_type", "page"))
    if args.slug is not None:
        updates["page_slug"] = _unique_slug(crud, target_type, args.slug, exclude_uuid=record["record_uuid"])
    body_md = _read_body_argument(args)
    if not updates and body_md is None:
        return 1, {"ok": False, "error": "No update fields provided."}
    updated = crud.update_record("PageRecord", record["record_uuid"], updates, body_markdown=body_md)
    return 0, {"ok": True, "page": updated}


def _pages_delete(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    if not args.confirm:
        return 2, {"ok": False, "error": "Refusing to delete page without --confirm flag."}
    record = _resolve_page(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Page not found: {args.identifier!r}"}
    crud.delete_record("PageRecord", record["record_uuid"])
    return 0, {"ok": True, "deleted_uuid": record["record_uuid"], "slug": record.get("page_slug", "")}


def run_cli_pages(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Dispatch headless `cms_cli.py pages <action>` commands."""
    _ensure_slot_bootstrapped(paths)
    crud = EntityCRUDService(paths)
    handlers = {
        "list": _pages_list,
        "get": _pages_get,
        "create": _pages_create,
        "update": _pages_update,
        "delete": _pages_delete,
    }
    try:
        return handlers[args.pages_action](crud, args)
    except (OSError, ValueError) as exc:
        return 1, {"ok": False, "error": str(exc)}


def _media_list(media_svc: MediaService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    domain_filter = (args.domain or "").strip().lower()
    role_filter = (args.role or "").strip().lower()
    assets = media_svc.list_assets()
    filtered = [
        item
        for item in assets
        if (not domain_filter or str(item.get("asset_domain") or "").lower() == domain_filter)
        and (not role_filter or str(item.get("asset_role") or "").lower() == role_filter)
    ]
    return 0, {"ok": True, "count": len(filtered), "assets": filtered}


def _media_upload(media_svc: MediaService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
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


def _media_delete(media_svc: MediaService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    if not args.confirm:
        return 2, {"ok": False, "error": "Refusing to delete media asset without --confirm flag."}
    deleted = media_svc.delete_asset(args.asset_uuid)
    if not deleted:
        return 1, {"ok": False, "error": f"Media asset not found: {args.asset_uuid!r}"}
    return 0, {"ok": True, "deleted_uuid": args.asset_uuid}


def _media_audit(media_svc: MediaService, _args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    audit = media_svc.audit_orphan_assets()
    return 0, {"ok": True, "audit": audit}


def run_cli_media(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    """Dispatch headless `cms_cli.py media <action>` commands."""
    _ensure_slot_bootstrapped(paths)
    media_svc = MediaService(paths)
    handlers = {
        "list": _media_list,
        "upload": _media_upload,
        "delete": _media_delete,
        "audit": _media_audit,
    }
    try:
        return handlers[args.media_action](media_svc, args)
    except (OSError, ValueError) as exc:
        return 1, {"ok": False, "error": str(exc)}


def _resolve_doc(crud: EntityCRUDService, identifier: str) -> Optional[Dict[str, Any]]:
    ident = (identifier or "").strip()
    if not ident:
        return None
    direct = crud.get_record("DocumentRecord", ident)
    if direct is not None:
        return direct
    for row in crud.list_records("DocumentRecord"):
        if row.get("doc_slug") == ident:
            return row
    return None


def _docs_list(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    rows = crud.list_records("DocumentRecord")
    if getattr(args, "format", None):
        rows = [row for row in rows if row.get("doc_format") == args.format]
    if getattr(args, "status", None):
        rows = [row for row in rows if row.get("doc_status") == args.status]
    rows.sort(key=lambda row: (int(row.get("doc_toc_order") or 0), str(row.get("doc_title") or "")))
    return 0, {"ok": True, "count": len(rows), "documents": rows}


def _docs_get(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    record = _resolve_doc(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Document not found: {args.identifier}"}
    spec = next((row for row in crud.list_records("SpecificationMetadata") if row.get("spec_doc_uuid_fk") == record["record_uuid"]), None)
    return 0, {"ok": True, "document": record, "metadata": spec, "body": crud.read_body(record["record_uuid"])}


def _validate_cli_doc_fks(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[Optional[str], Optional[str]]:
    cat_uuid = (getattr(args, "category", "") or "").strip() or None
    if cat_uuid and crud.get_record("Category", cat_uuid) is None:
        raise ValueError(f"Category not found: {cat_uuid}")
    parent_uuid = validate_parent_doc(crud, getattr(args, "parent", "") or "")
    return cat_uuid, parent_uuid


def _docs_import(paths: CMSPaths, crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    file_path = Path(args.file_path).expanduser().resolve()
    if not file_path.is_file():
        return 1, {"ok": False, "error": f"File not found: {args.file_path}"}
    if file_path.stat().st_size > MAX_SINGLE_DOC_BYTES:
        return 1, {"ok": False, "error": f"File exceeds {MAX_SINGLE_DOC_BYTES} byte limit."}
    cat_uuid, parent_uuid = _validate_cli_doc_fks(crud, args)
    status = args.status if args.status in ALLOWED_DOC_STATUSES else "published"
    ingested = ingest_document_file(paths, file_path.name, file_path.read_bytes(), title_override=(args.title or "").strip())
    slug = allocate_unique_doc_slug(crud, (args.slug or "").strip() or ingested["doc_title"])
    doc = crud.create_record(
        "DocumentRecord",
        {
            "doc_slug": slug,
            "doc_title": ingested["doc_title"],
            "doc_format": ingested["doc_format"],
            "doc_source_mode": "import",
            "doc_external_url": "",
            "doc_asset_fk": ingested["doc_asset_fk"],
            "doc_summary": (args.summary or "").strip() or ingested["doc_summary"],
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
        doc["record_uuid"],
        {
            "spec_version": args.spec_version or "",
            "spec_author": args.author or "",
            "spec_release_ver": args.release_ver or "",
            "spec_relational_id": args.relational_id or "",
        },
    )
    return 0, {"ok": True, "document": doc, "metadata": spec}


def _docs_link(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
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
        doc["record_uuid"],
        {
            "spec_version": args.spec_version or "",
            "spec_author": args.author or "",
            "spec_release_ver": args.release_ver or "",
            "spec_relational_id": args.relational_id or "",
        },
    )
    return 0, {"ok": True, "document": doc, "metadata": spec}


def _docs_delete(paths: CMSPaths, crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    record = _resolve_doc(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Document not found: {args.identifier}"}
    old_asset_fk = record.get("doc_asset_fk")
    crud.delete_record("DocumentRecord", record["record_uuid"])
    ProjectService(paths).detach_deleted_document(record["record_uuid"])
    cleanup_unused_doc_asset(paths, crud, old_asset_fk)
    return 0, {"ok": True, "deleted_uuid": record["record_uuid"], "doc_slug": record.get("doc_slug")}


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
        if action == "delete":
            return _docs_delete(paths, crud, args)
        return 1, {"ok": False, "error": f"Unknown docs action: {action}"}
    except ValueError as exc:
        return 1, {"ok": False, "error": str(exc)}


def _projects_list(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    rows = crud.list_records("ProjectShowcase")
    status_filter = (getattr(args, "status", None) or "").strip().lower()
    if status_filter:
        rows = [row for row in rows if normalize_project_status(row.get("project_status") or "published") == status_filter]
    query = (getattr(args, "search", None) or "").strip().lower()
    if query:
        rows = [
            row
            for row in rows
            if query in str(row.get("project_title") or "").lower()
            or query in str(row.get("project_slug") or "").lower()
        ]
    return 0, {"ok": True, "count": len(rows), "projects": rows}


def _projects_get(crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    record = _resolve_project(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Project not found: {args.identifier!r}"}
    return 0, {"ok": True, "project": record}


def _projects_create(paths: CMSPaths, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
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
    return override_val if override_val is not None else str(existing_val or default)


def _projects_update(paths: CMSPaths, crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    record = _resolve_project(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Project not found: {args.identifier!r}"}
    status = args.status.strip().lower() if args.status is not None else None
    if status is not None and status not in VALID_PROJECT_STATUSES:
        return 1, {"ok": False, "error": f"Invalid project status: {status!r}"}
    repo_url = _pick_str(args.repo, record.get("project_github_url")).strip()
    bindings = {"project_repo": repo_url} if args.repo is not None else None
    updated = ProjectService(paths).update_project(
        project_uuid=record["record_uuid"],
        title=_pick_str(args.title, record.get("project_title")),
        slug=_pick_str(args.slug, record.get("project_slug")),
        subtitle=_pick_str(args.subtitle, record.get("project_sub")),
        era=_pick_str(args.era, record.get("project_era"), "105"),
        tech_stack=_pick_str(args.tech_stack, record.get("project_tech_stack")),
        cat_uuid_fk=record.get("project_cat_uuid_fk"),
        featured_asset_fk=record.get("project_featured_asset_fk"),
        github_url=repo_url,
        demo_url=_pick_str(args.demo, record.get("project_demo_url")),
        overview_md=args.overview,
        bindings=bindings,
        project_status=status,
    )
    return 0, {"ok": True, "project": updated}


def _projects_delete(paths: CMSPaths, crud: EntityCRUDService, args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    if not args.confirm:
        return 2, {"ok": False, "error": "Refusing to delete project without --confirm flag."}
    record = _resolve_project(crud, args.identifier)
    if record is None:
        return 1, {"ok": False, "error": f"Project not found: {args.identifier!r}"}
    ProjectService(paths).delete_project(record["record_uuid"])
    return 0, {"ok": True, "deleted_uuid": record["record_uuid"], "slug": record.get("project_slug", "")}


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
        if action == "delete":
            return _projects_delete(paths, crud, args)
        return 1, {"ok": False, "error": f"Unknown projects action: {action}"}
    except (OSError, ValueError) as exc:
        return 1, {"ok": False, "error": str(exc)}

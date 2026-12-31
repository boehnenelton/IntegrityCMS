# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service: Document Taxonomy Ingestion, Format Auto-Detection, Batch Import & Metadata Upsert (V476).
Auto-detects uploaded document formats (PDF, Markdown, HTML, BEJSON/JSON, Plaintext, File),
renders structured BEJSON/JSON summary headers + pretty-printed code, supports batch multi-document
import, validates parent document hierarchy, synthesizes E-Book Markdown for non-Markdown docs,
stores binary/downloadable files via MediaService (domain='download', role='document_file'),
and cleans up orphaned document assets on replace/delete.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations
import logging

import html
import json
import os
import re
import secrets
import shutil
from pathlib import Path

from src.lib import ensure_libraries_105
from src.infra.inf_schema_fields import FIELDS

ensure_libraries_105()
from lib_bejson_EBook_orchestrator import orchestrate_ebook_compilation
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from src.domain.dom_security import (
    format_byte_size,
    is_published_status,
    safe_int,
    sanitize_html,
    sanitize_slug,
    sanitize_url,
)
from src.infra.inf_paths import CMSPaths, write_text_atomic
from src.services.svc_entity_crud import EntityCRUDService, markdown_to_html
from src.services.svc_import import derive_title_from_filename, extract_html_document
from src.services.svc_media import MediaService

ALLOWED_DOC_SOURCE_MODES = frozenset({"import", "external"})
ALLOWED_DOC_FORMATS = frozenset({"markdown", "pdf", "html", "bejson", "text", "external", "file"})
ALLOWED_DOC_STATUSES = frozenset({"published", "draft", "review", "archived"})

_TEXT_EXTS = frozenset({".txt", ".csv", ".log", ".xml", ".yaml", ".yml", ".ini", ".toml"})
_MD_EXTS = frozenset({".md", ".markdown"})
_HTML_EXTS = frozenset({".html", ".htm"})
_BEJSON_EXTS = frozenset({".bejson", ".json"})
_H1_MD_RE = re.compile(r"^\s*#\s+(.+?)\s*$", re.MULTILINE)
_TAG_STRIP_RE = re.compile(r"<[^>]+>")
_MAX_TEXT_DOC_BYTES = 5 * 1024 * 1024
MAX_SINGLE_DOC_BYTES = 10 * 1024 * 1024
MAX_BATCH_DOC_FILES = 50
MAX_BATCH_DOC_BYTES = 25 * 1024 * 1024
_ASSET_FK_TABLES = (
    ("DocumentRecord", ("doc_asset_fk",)),
    ("PageRecord", ("page_featured_asset_fk", "page_og_asset_fk")),
    ("ProjectShowcase", ("project_featured_asset_fk",)),
    ("AdUnit", ("ad_banner_asset_fk",)),
    ("AuthorProfile", ("author_avatar_asset_fk",)),
    ("ExternalMedia", ("extmedia_thumb_asset_fk",)),
    ("StandaloneApp", ("app_featured_asset_fk",)),
)


LOGGER = logging.getLogger(__name__)

def format_file_size(size_bytes: int) -> str:
    """Format a byte count using the shared domain byte-size formatter."""
    return format_byte_size(size_bytes)


def detect_document_format(filename: str, raw_bytes: bytes = b"") -> str:
    """Auto-detect canonical document format from extension and verify PDF magic-byte parity."""
    ext = Path(str(filename or "")).suffix.lower()
    if ext == ".pdf":
        return "pdf"
    if raw_bytes[:5] == b"%PDF-":
        raise ValueError("PDF file content must use a .pdf file extension.")
    if ext in _MD_EXTS:
        return "markdown"
    if ext in _HTML_EXTS:
        return "html"
    if ext in _BEJSON_EXTS:
        return "bejson"
    if ext in _TEXT_EXTS:
        return "text"
    return "file"


def _decode_utf8_text(raw_bytes: bytes) -> str:
    """Perform decode utf8 text."""
    if len(raw_bytes) > _MAX_TEXT_DOC_BYTES:
        raise ValueError("Text document exceeds 5 MiB limit.")
    if b"\x00" in raw_bytes:
        raise ValueError("Binary NUL bytes rejected in text document.")
    try:
        return raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("Document is not valid UTF-8 text.") from exc


def _render_bejson_document_html(raw_text: str) -> str:
    """Pretty-print valid JSON/BEJSON and prepend a structured BEJSON header summary when present."""
    display_text = raw_text
    summary_html = ""
    try:
        parsed = json.loads(raw_text)
        display_text = json.dumps(parsed, indent=2, ensure_ascii=False)
        if isinstance(parsed, dict):
            summary_items: List[str] = []
            if parsed.get("Format"):
                summary_items.append(f"<span><strong>Format:</strong> {html.escape(str(parsed['Format']))}</span>")
            if parsed.get("Format_Version"):
                ver_s = html.escape(str(parsed["Format_Version"]))
                summary_items.append(f"<span><strong>Version:</strong> {ver_s}</span>")
            if parsed.get("Records_Type"):
                rec_type = parsed["Records_Type"]
                rec_label = ", ".join(str(item) for item in rec_type) if isinstance(rec_type, list) else str(rec_type)
                summary_items.append(f"<span><strong>Records_Type:</strong> {html.escape(rec_label)}</span>")
            if isinstance(parsed.get("Fields"), list):
                summary_items.append(f"<span><strong>Fields:</strong> {len(parsed['Fields'])}</span>")
            if isinstance(parsed.get("Values"), list):
                summary_items.append(f"<span><strong>Records:</strong> {len(parsed['Values'])}</span>")
            if summary_items:
                summary_html = f'<div class="becss-doc-bejson-summary">{"".join(summary_items)}</div>'
    except (ValueError, TypeError) as exc:
        LOGGER.warning("Malformed BEJSON document preview JSON (%s); rendering raw text.", exc)
        display_text = raw_text
    code_html = f'<pre class="becss-doc-code"><code>{html.escape(display_text)}</code></pre>'
    return sanitize_html(summary_html + code_html)


def ingest_document_file(
    paths: CMSPaths,
    filename: str,
    raw_bytes: bytes,
    title_override: str = "",
) -> Dict[str, Any]:
    """Ingest an uploaded document file, auto-detecting format and preparing embed payload."""
    if not raw_bytes:
        raise ValueError("Uploaded document file is empty.")
    if len(raw_bytes) > MAX_SINGLE_DOC_BYTES:
        raise ValueError(f"Uploaded document exceeds {format_file_size(MAX_SINGLE_DOC_BYTES)} limit.")
    safe_name = Path(str(filename or "document")).name
    detected_format = detect_document_format(safe_name, raw_bytes)
    fallback_title = derive_title_from_filename(safe_name)

    if detected_format == "markdown":
        md_text = _decode_utf8_text(raw_bytes)
        h1_match = _H1_MD_RE.search(md_text)
        title = (title_override or (h1_match.group(1).strip() if h1_match else "") or fallback_title)[:200]
        return {
            "doc_format": "markdown",
            "doc_title": title,
            "doc_summary": "",
            "doc_asset_fk": None,
            "body_markdown": md_text,
            "body_html": markdown_to_html(md_text),
        }

    if detected_format == "html":
        extracted = extract_html_document(_decode_utf8_text(raw_bytes), safe_name)
        return {
            "doc_format": "html",
            "doc_title": (title_override or extracted["title"])[:200],
            "doc_summary": extracted["excerpt"],
            "doc_asset_fk": None,
            "body_markdown": "",
            "body_html": extracted["body_html"],
        }

    if detected_format in ("text", "bejson"):
        raw_text = _decode_utf8_text(raw_bytes)
        asset_fk = None
        if Path(safe_name).suffix.lower() in _BEJSON_EXTS:
            uploaded = MediaService(paths).upload_bytes(
                safe_name, raw_bytes, domain="download", role="document_file", keep_unused=False
            )
            asset_fk = uploaded["asset"][FIELDS.RECORD_UUID]
        rendered_html = (
            _render_bejson_document_html(raw_text)
            if detected_format == "bejson"
            else sanitize_html(f'<pre class="becss-doc-code"><code>{html.escape(raw_text)}</code></pre>')
        )
        return {
            "doc_format": detected_format,
            "doc_title": (title_override or fallback_title)[:200],
            "doc_summary": "",
            "doc_asset_fk": asset_fk,
            "body_markdown": "",
            "body_html": rendered_html,
        }

    uploaded = MediaService(paths).upload_bytes(
        safe_name, raw_bytes, domain="download", role="document_file", keep_unused=False
    )
    return {
        "doc_format": detected_format,
        "doc_title": (title_override or fallback_title)[:200],
        "doc_summary": "",
        "doc_asset_fk": uploaded["asset"][FIELDS.RECORD_UUID],
        "body_markdown": "",
        "body_html": "",
    }


def validate_external_doc_url(raw_url: str) -> str:
    """Validate an external document URL (requires explicit http:// or https:// scheme)."""
    cleaned = sanitize_url(raw_url, allow_relative=False, default="")
    if not cleaned or not cleaned.startswith(("http://", "https://")):
        raise ValueError("External document URL must start with http:// or https://.")
    return cleaned


def validate_parent_doc(
    crud: EntityCRUDService,
    raw_parent_uuid: str,
    exclude_uuid: str = "",
) -> Optional[str]:
    """Validate optional parent DocumentRecord FK and prevent self-parenting or cycles."""
    parent_uuid = (raw_parent_uuid or "").strip()
    if not parent_uuid:
        return None
    if exclude_uuid and parent_uuid == exclude_uuid:
        raise ValueError("A document cannot be its own parent.")
    by_uuid = {row[FIELDS.RECORD_UUID]: row for row in crud.list_records("DocumentRecord")}
    if parent_uuid not in by_uuid:
        raise ValueError("Selected parent document does not exist.")
    cursor = parent_uuid
    visited = {exclude_uuid} if exclude_uuid else set()
    while cursor:
        if cursor in visited:
            raise ValueError("Parent document selection would create a cycle.")
        visited.add(cursor)
        cursor = str(by_uuid.get(cursor, {}).get(FIELDS.DOC_PARENT_DOC_FK) or "")
    return parent_uuid


def upsert_specification_metadata(
    crud: EntityCRUDService,
    doc_uuid: str,
    spec_fields: Dict[str, str],
) -> Optional[Dict[str, Any]]:
    """Create, update, or clear SpecificationMetadata linked to a DocumentRecord."""
    cleaned = {
        "spec_version": (spec_fields.get(FIELDS.SPEC_VERSION) or "").strip(),
        "spec_relational_id": (spec_fields.get(FIELDS.SPEC_RELATIONAL_ID) or "").strip(),
        "spec_author": (spec_fields.get(FIELDS.SPEC_AUTHOR) or "").strip(),
        "spec_release_ver": (spec_fields.get(FIELDS.SPEC_RELEASE_VER) or "").strip(),
    }
    with crud.db.write_lock():
        existing = next(
            (row for row in crud.list_records("SpecificationMetadata") if row.get(FIELDS.SPEC_DOC_UUID_FK) == doc_uuid),
            None,
        )
        if not any(cleaned.values()):
            if existing is not None:
                crud.delete_record("SpecificationMetadata", existing[FIELDS.RECORD_UUID])
            return None
        payload = {
            "spec_doc_uuid_fk": doc_uuid,
            "spec_version": cleaned[FIELDS.SPEC_VERSION] or "1.0.0",
            "spec_relational_id": cleaned[FIELDS.SPEC_RELATIONAL_ID],
            "spec_author": cleaned[FIELDS.SPEC_AUTHOR],
            "spec_release_ver": cleaned[FIELDS.SPEC_RELEASE_VER],
        }
        if existing is not None:
            return crud.update_record("SpecificationMetadata", existing[FIELDS.RECORD_UUID], payload)
        return crud.create_record("SpecificationMetadata", payload)


def _is_asset_referenced_anywhere(crud: EntityCRUDService, asset_uuid: str) -> bool:
    """Return whether asset referenced anywhere."""
    for entity_name, fk_fields in _ASSET_FK_TABLES:
        if any(row.get(fk_field) == asset_uuid for row in crud.list_records(entity_name) for fk_field in fk_fields):
            return True
    return False


def cleanup_unused_doc_asset(
    paths: CMSPaths,
    crud: EntityCRUDService,
    asset_uuid: Optional[str],
) -> bool:
    """Delete a replaced/orphaned document MediaAsset only if zero entities reference it."""
    if not asset_uuid:
        return False
    if _is_asset_referenced_anywhere(crud, asset_uuid):
        return False
    try:
        return bool(MediaService(paths).delete_asset(asset_uuid))
    except (ValueError, KeyError, FileNotFoundError):
        return False


def allocate_unique_doc_slug(crud: EntityCRUDService, raw_slug: str, exclude_uuid: str = "") -> str:
    """Return a unique sanitized DocumentRecord slug."""
    base_slug = sanitize_slug(raw_slug, fallback="document")
    existing = {
        str(row.get(FIELDS.DOC_SLUG) or "")
        for row in crud.list_records("DocumentRecord")
        if row.get(FIELDS.RECORD_UUID) != exclude_uuid
    }
    candidate = base_slug
    counter = 2
    while candidate in existing:
        candidate = f"{base_slug}-{counter}"
        counter += 1
    return candidate


def _allocate_slug_from_set(used_slugs: Set[str], raw_slug: str) -> str:
    """Perform allocate slug from set."""
    base_slug = sanitize_slug(raw_slug, fallback="document")
    candidate = base_slug
    counter = 2
    while candidate in used_slugs:
        candidate = f"{base_slug}-{counter}"
        counter += 1
    used_slugs.add(candidate)
    return candidate


def batch_ingest_documents(
    paths: CMSPaths,
    files: Iterable[Tuple[str, bytes]],
    *,
    category_uuid: Optional[str] = None,
    status: str = "published",
    spec_author: str = "",
    spec_release_ver: str = "",
) -> Dict[str, Any]:
    """Batch-import mixed document files into DocumentRecord with O(N) slugging and batch caps."""
    file_list = list(files)
    if len(file_list) > MAX_BATCH_DOC_FILES:
        raise ValueError(f"Batch import exceeds maximum of {MAX_BATCH_DOC_FILES} files per upload.")
    total_bytes = sum(len(raw or b"") for _, raw in file_list)
    if total_bytes > MAX_BATCH_DOC_BYTES:
        raise ValueError(f"Batch import exceeds cumulative {format_file_size(MAX_BATCH_DOC_BYTES)} limit.")

    crud = EntityCRUDService(paths)
    clean_status = status if status in ALLOWED_DOC_STATUSES else "published"
    if category_uuid and crud.get_record("Category", category_uuid) is None:
        raise ValueError("Selected category does not exist.")
    results: List[Dict[str, Any]] = []
    imported_count = 0
    failed_count = 0
    with crud.db.write_lock():
        existing_docs = crud.list_records("DocumentRecord")
        used_slugs = {str(row.get(FIELDS.DOC_SLUG) or "") for row in existing_docs}
        next_order = max((safe_int(row.get(FIELDS.DOC_TOC_ORDER), 0) for row in existing_docs), default=0) + 1
        for filename, raw_bytes in file_list:
            safe_name = Path(str(filename or "")).name
            try:
                ingested = ingest_document_file(paths, safe_name, raw_bytes)
                slug = _allocate_slug_from_set(used_slugs, ingested[FIELDS.DOC_TITLE])
                doc = crud.create_record(
                    "DocumentRecord",
                    {
                        "doc_slug": slug,
                        "doc_title": ingested[FIELDS.DOC_TITLE],
                        "doc_format": ingested[FIELDS.DOC_FORMAT],
                        "doc_source_mode": "import",
                        "doc_external_url": "",
                        "doc_asset_fk": ingested[FIELDS.DOC_ASSET_FK],
                        "doc_summary": ingested[FIELDS.DOC_SUMMARY],
                        "doc_toc_level": 1,
                        "doc_toc_order": next_order,
                        "doc_cat_uuid_fk": category_uuid or None,
                        "doc_parent_doc_fk": None,
                        "doc_status": clean_status,
                    },
                    body_markdown=ingested["body_markdown"],
                    body_html=ingested["body_html"],
                )
                if spec_author or spec_release_ver:
                    crud.create_record(
                        "SpecificationMetadata",
                        {
                            "spec_doc_uuid_fk": doc[FIELDS.RECORD_UUID],
                            "spec_version": "1.0.0",
                            "spec_relational_id": "",
                            "spec_author": spec_author,
                            "spec_release_ver": spec_release_ver,
                        },
                    )
                next_order += 1
                imported_count += 1
                results.append({
                    "filename": safe_name,
                    "ok": True,
                    "record_uuid": doc[FIELDS.RECORD_UUID],
                    "doc_title": doc[FIELDS.DOC_TITLE],
                    "doc_slug": doc[FIELDS.DOC_SLUG],
                    "doc_format": doc[FIELDS.DOC_FORMAT],
                })
            except ValueError as exc:
                failed_count += 1
                results.append({"filename": safe_name, "ok": False, "error": str(exc)})
    return {"imported_count": imported_count, "failed_count": failed_count, "results": results}


def render_doc_for_ebook_markdown(
    doc: Dict[str, Any],
    body_doc: Dict[str, Any],
    asset_row: Optional[Dict[str, Any]] = None,
) -> str:
    """Synthesize Markdown chapter text for any DocumentRecord format (Markdown, HTML, BEJSON, PDF, External)."""
    md_body = (body_doc.get("body_markdown") or "").strip()
    if md_body:
        return md_body
    lines: List[str] = []
    summary = str(doc.get(FIELDS.DOC_SUMMARY) or "").strip()
    if summary:
        lines.append(summary)
    source_mode = str(doc.get(FIELDS.DOC_SOURCE_MODE) or "import")
    doc_fmt = str(doc.get(FIELDS.DOC_FORMAT) or "markdown").lower()
    if source_mode == "external" and doc.get(FIELDS.DOC_EXTERNAL_URL):
        lines.append(f"External Document URL: {doc[FIELDS.DOC_EXTERNAL_URL]}")
    elif asset_row and asset_row.get(FIELDS.ASSET_FILENAME):
        size_txt = format_file_size(safe_int(asset_row.get(FIELDS.ASSET_FILE_SIZE), 0))
        lines.append(f"Attached {doc_fmt.upper()} Asset: `{asset_row[FIELDS.ASSET_FILENAME]}` ({size_txt})")
    body_html = (body_doc.get("body_html") or "").strip()
    if body_html:
        plain_text = html.unescape(_TAG_STRIP_RE.sub(" ", body_html))
        compact = re.sub(r"\s+", " ", plain_text).strip()
        if compact:
            lines.append(compact[:4000])
    return "\n\n".join(lines) or f"Document format: {doc_fmt.upper()}"


def _swap_directory_atomic(stage_dir: Path, target_dir: Path, prev_dir: Path) -> None:
    """Perform swap directory atomic."""
    had_existing = target_dir.exists()
    if had_existing:
        os.replace(target_dir, prev_dir)
    try:
        os.replace(stage_dir, target_dir)
    except Exception:
        if had_existing and prev_dir.exists() and not target_dir.exists():
            os.replace(prev_dir, target_dir)
        raise
    if prev_dir.exists():
        shutil.rmtree(prev_dir, ignore_errors=True)


def compile_ebook_for_slot(paths: CMSPaths) -> Dict[str, Any]:
    """Stage published DocumentRecords as Markdown and compile the slot E-Book compendium."""
    from src.services.svc_lifecycle import acquire_operation_lock

    with acquire_operation_lock(paths, operation_name="ebook_build"):
        crud = EntityCRUDService(paths)
        docs = [doc for doc in crud.list_records("DocumentRecord") if is_published_status(doc.get(FIELDS.DOC_STATUS))]
        if not docs:
            raise ValueError("No published documents available to compile.")
        site_config = {row[FIELDS.SYS_KEY]: row[FIELDS.SYS_VALUE] for row in crud.list_records("SiteConfig")}
        assets_by_uuid = {row[FIELDS.RECORD_UUID]: row for row in crud.list_records("MediaAsset")}

        md_stage = paths.ebook_stage_dir
        if md_stage.exists():
            shutil.rmtree(md_stage)
        md_stage.mkdir(parents=True, exist_ok=True)
        md_files: List[str] = []
        for doc in sorted(docs, key=lambda doc_record: safe_int(doc_record.get(FIELDS.DOC_TOC_ORDER), 0)):
            body_doc = crud.read_body(doc[FIELDS.RECORD_UUID])
            slug = sanitize_slug(doc.get(FIELDS.DOC_SLUG), fallback=sanitize_slug(doc[FIELDS.RECORD_UUID]))
            asset_row = assets_by_uuid.get(doc.get(FIELDS.DOC_ASSET_FK)) if doc.get(FIELDS.DOC_ASSET_FK) else None
            chapter_md = render_doc_for_ebook_markdown(doc, body_doc, asset_row)
            md_file = paths.resolve_confined(f"{slug}.md", md_stage)
            write_text_atomic(md_file, f"# {doc.get(FIELDS.DOC_TITLE) or slug}\n\n{chapter_md}\n")
            md_files.append(str(md_file))

        ebook_root = paths.ebook_compiled_dir
        ebook_root.parent.mkdir(parents=True, exist_ok=True)
        token = secrets.token_hex(4)
        ebook_stage = ebook_root.parent / f".ebook_stage_{token}"
        ebook_prev = ebook_root.parent / f".ebook_prev_{token}"
        ebook_stage.mkdir(parents=True, exist_ok=True)
        try:
            orchestrate_ebook_compilation(
                markdown_files=md_files,
                ebook_root_dir=str(ebook_stage),
                taxonomy="documentation",
                portal_title=site_config.get("site_title", "IntegrityCMS"),
                portal_subtitle="Compiled E-Book Compendium",
                theme=site_config.get("active_theme", "dark"),
                move_legacy_files=False,
            )
            _swap_directory_atomic(ebook_stage, ebook_root, ebook_prev)
        except Exception:
            shutil.rmtree(ebook_stage, ignore_errors=True)
            raise
        return {"ok": True, "ebook_root": "build/ebook_compiled", "chapter_count": len(md_files)}

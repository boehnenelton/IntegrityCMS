# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Blueprint: Document Taxonomy, Batch Import & E-Book Compiler (V476).
Routes:
- /docs-admin (document table feed + Batch Import + E-Book compiler)
- /docs-admin/new (Import/Upload auto-detecting MD/PDF/HTML/TXT/BEJSON OR Link External URL radio toggle + full metadata)
- /docs-admin/edit/<uuid> (edit document, replace file or switch source mode, edit metadata & parent)
- /docs-admin/delete/<uuid> (delete document with asset cleanup)
- /docs-admin/batch-import (multi-file mixed document batch ingestion)
- /docs-admin/ebook/build (compile consolidated E-Book via Lib_PY/EBook)
"""

from __future__ import annotations

import html
import os
import secrets
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from flask import Blueprint, current_app, jsonify, request

from src.lib import ensure_libraries_105

ensure_libraries_105()
from lib_bejson_EBook_orchestrator import orchestrate_ebook_compilation

from src.domain.dom_security import is_published_status, safe_int, sanitize_slug
from src.infra.inf_web_shell import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_documents import (
    ALLOWED_DOC_FORMATS,
    ALLOWED_DOC_SOURCE_MODES,
    ALLOWED_DOC_STATUSES,
    MAX_BATCH_DOC_BYTES,
    MAX_BATCH_DOC_FILES,
    MAX_SINGLE_DOC_BYTES,
    allocate_unique_doc_slug,
    batch_ingest_documents,
    cleanup_unused_doc_asset,
    ingest_document_file,
    render_doc_for_ebook_markdown,
    upsert_specification_metadata,
    validate_external_doc_url,
    validate_parent_doc,
)
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_projects import ProjectService
from src.services.svc_lifecycle import acquire_operation_lock, get_dashboard_summary
from src.web.ui_components import redirect_with_flash, render_select_options

bp_docs = Blueprint("bp_docs", __name__)

_DOC_FORMAT_CHOICES = [
    ("markdown", "Markdown (auto/inline)"),
    ("pdf", "PDF Document"),
    ("html", "HTML Document"),
    ("bejson", "BEJSON / JSON"),
    ("text", "Plaintext / Code"),
    ("external", "External Link"),
    ("file", "File Attachment"),
]
_DOC_STATUS_CHOICES = [(opt, opt) for opt in ("published", "draft", "review", "archived")]
_NON_MARKDOWN_FORMATS = frozenset({"html", "bejson", "text", "pdf", "file"})


def _spec_for_doc(crud: EntityCRUDService, doc_uuid: str) -> Dict[str, Any]:
    for row in crud.list_records("SpecificationMetadata"):
        if row.get("spec_doc_uuid_fk") == doc_uuid:
            return row
    return {}


def _doc_category_options(crud: EntityCRUDService, selected_uuid: str = "") -> str:
    cats = crud.list_records("Category")
    pairs = [(row["record_uuid"], row.get("cat_name") or row["record_uuid"]) for row in cats]
    return render_select_options(pairs, selected_value=selected_uuid)


def _doc_parent_options(crud: EntityCRUDService, selected_uuid: str = "", exclude_uuid: str = "") -> str:
    docs = sorted(
        crud.list_records("DocumentRecord"),
        key=lambda item: (safe_int(item.get("doc_toc_order"), 0), item.get("doc_title") or ""),
    )
    pairs = [
        (row["record_uuid"], row.get("doc_title") or row["record_uuid"])
        for row in docs
        if row.get("record_uuid") != exclude_uuid
    ]
    return render_select_options(pairs, selected_value=selected_uuid)


def _render_doc_metadata_fieldset(crud: EntityCRUDService, rec: Dict[str, Any], spec: Dict[str, Any]) -> str:
    cat_opts = _doc_category_options(crud, selected_uuid=str(rec.get("doc_cat_uuid_fk") or ""))
    parent_opts = _doc_parent_options(
        crud,
        selected_uuid=str(rec.get("doc_parent_doc_fk") or ""),
        exclude_uuid=str(rec.get("record_uuid") or ""),
    )
    fmt_opts = render_select_options(_DOC_FORMAT_CHOICES, selected_value=str(rec.get("doc_format") or "markdown"))
    status_opts = render_select_options(_DOC_STATUS_CHOICES, selected_value=str(rec.get("doc_status") or "published"))
    return (
        '<fieldset><legend>Document Metadata</legend>'
        '<label>Title (leave blank to auto-detect from uploaded file)</label>'
        f'<input type="text" name="doc_title" value="{html.escape(str(rec.get("doc_title") or ""))}">'
        f'<label>Slug</label><input type="text" name="doc_slug" value="{html.escape(str(rec.get("doc_slug") or ""))}">'
        f'<label>Summary / Description</label><input type="text" name="doc_summary" value="{html.escape(str(rec.get("doc_summary") or ""))}">'
        f'<label>Category</label><select name="doc_cat_uuid_fk"><option value="">General (None)</option>{cat_opts}</select>'
        f'<label>Parent Document (optional hierarchy)</label><select name="doc_parent_doc_fk"><option value="">Top-Level (None)</option>{parent_opts}</select>'
        f'<label>Format (auto-overridden on file upload)</label><select name="doc_format">{fmt_opts}</select>'
        f'<label>Status</label><select name="doc_status">{status_opts}</select>'
        f'<label>TOC Order</label><input type="number" name="doc_toc_order" value="{safe_int(rec.get("doc_toc_order"), 0)}">'
        f'<label>TOC Level</label><input type="number" name="doc_toc_level" min="1" max="6" value="{safe_int(rec.get("doc_toc_level"), 1)}">'
        f'<label>Spec Version</label><input type="text" name="spec_version" value="{html.escape(str(spec.get("spec_version") or ""))}" placeholder="1.0.0">'
        f'<label>Author</label><input type="text" name="spec_author" value="{html.escape(str(spec.get("spec_author") or ""))}" placeholder="Elton Boehnen">'
        f'<label>Release Version</label><input type="text" name="spec_release_ver" value="{html.escape(str(spec.get("spec_release_ver") or ""))}" placeholder="320">'
        f'<label>Relational ID</label><input type="text" name="spec_relational_id" value="{html.escape(str(spec.get("spec_relational_id") or ""))}">'
        '</fieldset>'
    )


def _render_doc_form(
    crud: EntityCRUDService,
    heading: str,
    submit_label: str,
    rec: Optional[Dict[str, Any]] = None,
    spec: Optional[Dict[str, Any]] = None,
    body_md: str = "",
) -> str:
    rec = rec or {}
    spec = spec or {}
    source_mode = rec.get("doc_source_mode") or "import"
    if source_mode not in ALLOWED_DOC_SOURCE_MODES:
        source_mode = "import"
    is_external = source_mode == "external"
    import_checked = "" if is_external else " checked"
    external_checked = " checked" if is_external else ""
    import_hidden = " hidden" if is_external else ""
    external_hidden = "" if is_external else " hidden"

    asset_note = (
        f'<p class="muted">Current attached file asset ID: <code>{html.escape(str(rec["doc_asset_fk"]))}</code> (upload a new file to replace).</p>'
        if rec.get("doc_asset_fk")
        else ""
    )
    meta_fieldset = _render_doc_metadata_fieldset(crud, rec, spec)
    return (
        f'<div class="card"><h2>{html.escape(heading)}</h2>'
        '<form method="post" enctype="multipart/form-data">' + csrf_input() + ''
        '<fieldset><legend>Document Source</legend>'
        f'<label class="icms-check-chip"><input type="radio" name="doc_source_mode" value="import"{import_checked}> Import / Upload Document (auto-detects MD, PDF, HTML, TXT, BEJSON)</label>'
        f'<label class="icms-check-chip"><input type="radio" name="doc_source_mode" value="external"{external_checked}> Link External Document URL</label>'
        '</fieldset>'
        f'<div data-doc-panel="import"{import_hidden}>'
        '<label>Upload Document File (optional for inline Markdown)</label>'
        '<input type="file" name="doc_file" accept=".md,.markdown,.pdf,.html,.htm,.txt,.json,.bejson,.csv,.xml,.yaml,.yml,.zip">'
        '<p class="muted" data-doc-detected-format></p>'
        f'{asset_note}</div>'
        f'<div data-doc-panel="external"{external_hidden}>'
        '<label>External Document URL</label>'
        f'<input type="url" name="doc_external_url" value="{html.escape(str(rec.get("doc_external_url") or ""))}" placeholder="https://example.org/spec.pdf">'
        '</div>'
        f'{meta_fieldset}'
        f'<label>Inline Markdown Body / Notes</label><textarea name="body_markdown">{html.escape(body_md)}</textarea>'
        f'<div class="icms-row--sm"><button class="btn btn-red" type="submit">{html.escape(submit_label)}</button>'
        '<a class="btn" href="/docs-admin">Back to Documents</a></div></form></div>'
    )


def _validate_doc_category(crud: EntityCRUDService, raw_cat_uuid: str) -> Optional[str]:
    cleaned_cat = (raw_cat_uuid or "").strip()
    if not cleaned_cat:
        return None
    if crud.get_record("Category", cleaned_cat) is None:
        raise ValueError("Selected category does not exist.")
    return cleaned_cat


def _resolve_doc_source_payload(
    paths,
    source_mode: str,
    existing_rec: Dict[str, Any],
    title: str,
    summary: str,
    doc_format: str,
) -> Dict[str, Any]:
    submitted_md = request.form.get("body_markdown", "")
    if source_mode == "external":
        return {
            "doc_title": title,
            "doc_summary": summary,
            "doc_format": "external",
            "doc_external_url": validate_external_doc_url(request.form.get("doc_external_url", "")),
            "doc_asset_fk": None,
            "body_markdown": submitted_md,
            "body_html": None,
        }
    uploaded = request.files.get("doc_file")
    if uploaded and uploaded.filename:
        raw_bytes = uploaded.read(MAX_SINGLE_DOC_BYTES + 1)
        ingested = ingest_document_file(paths, uploaded.filename, raw_bytes, title_override=title)
        return {
            "doc_title": title or ingested["doc_title"],
            "doc_summary": summary or ingested["doc_summary"],
            "doc_format": ingested["doc_format"],
            "doc_external_url": "",
            "doc_asset_fk": ingested["doc_asset_fk"],
            "body_markdown": ingested["body_markdown"],
            "body_html": ingested["body_html"],
        }
    preserve_body = bool(existing_rec and existing_rec.get("doc_format") in _NON_MARKDOWN_FORMATS and not submitted_md)
    return {
        "doc_title": title,
        "doc_summary": summary,
        "doc_format": doc_format,
        "doc_external_url": "",
        "doc_asset_fk": existing_rec.get("doc_asset_fk") or None,
        "body_markdown": None if preserve_body else submitted_md,
        "body_html": None,
    }


def _extract_doc_submission(
    paths,
    crud: EntityCRUDService,
    existing_rec: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    existing_rec = existing_rec or {}
    source_mode = (request.form.get("doc_source_mode") or existing_rec.get("doc_source_mode") or "import").strip().lower()
    if source_mode not in ALLOWED_DOC_SOURCE_MODES:
        source_mode = "import"

    doc_format = (request.form.get("doc_format") or existing_rec.get("doc_format") or "markdown").strip().lower()
    if doc_format not in ALLOWED_DOC_FORMATS:
        doc_format = "markdown"
    status = (request.form.get("doc_status") or existing_rec.get("doc_status") or "published").strip().lower()
    if status not in ALLOWED_DOC_STATUSES:
        raise ValueError(f"Invalid document status: {status!r}")
    cat_uuid = _validate_doc_category(crud, request.form.get("doc_cat_uuid_fk", ""))
    parent_uuid = validate_parent_doc(
        crud,
        request.form.get("doc_parent_doc_fk", str(existing_rec.get("doc_parent_doc_fk") or "")),
        exclude_uuid=str(existing_rec.get("record_uuid") or ""),
    )

    resolved = _resolve_doc_source_payload(
        paths,
        source_mode,
        existing_rec,
        request.form.get("doc_title", "").strip(),
        request.form.get("doc_summary", "").strip(),
        doc_format,
    )
    if not resolved["doc_title"]:
        raise ValueError("Document title is required (or upload a file to derive one automatically).")

    default_level = safe_int(existing_rec.get("doc_toc_level"), 1)
    toc_level = max(1, min(6, safe_int(request.form.get("doc_toc_level"), default_level)))
    return {
        "doc_title": resolved["doc_title"],
        "doc_format": resolved["doc_format"],
        "doc_source_mode": source_mode,
        "doc_external_url": resolved["doc_external_url"],
        "doc_asset_fk": resolved["doc_asset_fk"],
        "doc_summary": resolved["doc_summary"],
        "doc_toc_level": toc_level,
        "doc_toc_order": safe_int(request.form.get("doc_toc_order"), 0),
        "doc_cat_uuid_fk": cat_uuid,
        "doc_parent_doc_fk": parent_uuid,
        "doc_status": status,
        "body_markdown": resolved["body_markdown"],
        "body_html": resolved["body_html"],
    }


@bp_docs.route("/docs-admin")
def docs_index() -> Any:
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    docs = sorted(
        crud.list_records("DocumentRecord"),
        key=lambda item: (safe_int(item.get("doc_toc_order"), 0), item.get("doc_title") or ""),
    )
    specs_by_doc = {row.get("spec_doc_uuid_fk"): row for row in crud.list_records("SpecificationMetadata")}
    rows: List[str] = []
    for doc_record in docs:
        uid = html.escape(doc_record["record_uuid"])
        spec = specs_by_doc.get(doc_record["record_uuid"])
        ver_label = f"v{spec['spec_version']}" if spec and spec.get("spec_version") else "-"
        fmt_label = str(doc_record.get("doc_format") or "markdown").upper()
        src_label = str(doc_record.get("doc_source_mode") or "import")
        rows.append(
            f"<tr><td><div class='row-actions'><a class='btn' href='/docs-admin/edit/{uid}'>Edit</a>"
            f"<form class='icms-m-0' method='post' action='/docs-admin/delete/{uid}'>{csrf_input()}"
            "<button class='btn btn-danger' type='submit'>Delete</button></form></div></td>"
            f"<td>{html.escape(doc_record.get('doc_title') or '')}</td>"
            f"<td><code>{html.escape(fmt_label)}</code> ({html.escape(src_label)})</td>"
            f"<td>{html.escape(ver_label)}</td>"
            f"<td>{html.escape(doc_record.get('doc_status') or 'published')}</td>"
            f"<td>{safe_int(doc_record.get('doc_toc_order'), 0)}</td></tr>"
        )
    body = (
        '<div class="card"><div class="icms-row--md icms-row--nowrap icms-mb-12">'
        '<a class="btn btn-red" href="/docs-admin/new">New / Import Document</a>'
        '<a class="btn" href="/docs-admin/batch-import">Batch Import</a>'
        '<form class="icms-m-0" method="post" action="/docs-admin/ebook/build">' + csrf_input() + ''
        '<button class="btn" type="submit">Compile E-Book (Lib_PY/EBook)</button></form></div>'
        f'{render_scroll_table(["Actions", "Title", "Format / Source", "Version", "Status", "Order"], "".join(rows), empty_message="No documents yet.")}</div>'
    )
    return render_admin_shell(
        "Documentation",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Documentation",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_docs.route("/docs-admin/new", methods=["GET", "POST"])
def docs_new() -> Any:
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    if request.method == "POST":
        try:
            data = _extract_doc_submission(paths, crud)
            raw_slug = request.form.get("doc_slug", "").strip() or data["doc_title"]
            slug = allocate_unique_doc_slug(crud, raw_slug)
            fields = {key: val for key, val in data.items() if key not in ("body_markdown", "body_html")}
            fields["doc_slug"] = slug
            doc = crud.create_record(
                "DocumentRecord",
                fields,
                body_markdown=data["body_markdown"],
                body_html=data["body_html"],
            )
            upsert_specification_metadata(crud, doc["record_uuid"], dict(request.form))
            return redirect_with_flash("/docs-admin", f"Created document: {data['doc_title']}")
        except ValueError as exc:
            return redirect_with_flash("/docs-admin/new", str(exc), "err")

    body = _render_doc_form(crud, "New / Import Document", "Save Document")
    return render_admin_shell(
        "New Document",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Documentation / New",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_docs.route("/docs-admin/edit/<record_uuid>", methods=["GET", "POST"])
def docs_edit(record_uuid: str) -> Any:
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    rec = crud.get_record("DocumentRecord", record_uuid)
    if rec is None:
        return redirect_with_flash("/docs-admin", "Document not found.", "err")

    if request.method == "POST":
        try:
            old_asset_fk = rec.get("doc_asset_fk")
            data = _extract_doc_submission(paths, crud, existing_rec=rec)
            raw_slug = request.form.get("doc_slug", "").strip() or rec.get("doc_slug") or data["doc_title"]
            slug = allocate_unique_doc_slug(crud, raw_slug, exclude_uuid=record_uuid)
            fields = {key: val for key, val in data.items() if key not in ("body_markdown", "body_html")}
            fields["doc_slug"] = slug
            crud.update_record(
                "DocumentRecord",
                record_uuid,
                fields,
                body_markdown=data["body_markdown"],
                body_html=data["body_html"],
            )
            upsert_specification_metadata(crud, record_uuid, dict(request.form))
            if old_asset_fk and old_asset_fk != data.get("doc_asset_fk"):
                cleanup_unused_doc_asset(paths, crud, old_asset_fk)
            return redirect_with_flash("/docs-admin", f"Updated document: {data['doc_title']}")
        except ValueError as exc:
            return redirect_with_flash(f"/docs-admin/edit/{record_uuid}", str(exc), "err")

    body_doc = crud.read_body(record_uuid)
    spec = _spec_for_doc(crud, record_uuid)
    body = _render_doc_form(
        crud,
        "Edit Document",
        "Save Changes",
        rec=rec,
        spec=spec,
        body_md=body_doc.get("body_markdown") or "",
    )
    return render_admin_shell(
        "Edit Document",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Documentation / Edit",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_docs.route("/docs-admin/delete/<record_uuid>", methods=["POST"])
def docs_delete(record_uuid: str) -> Any:
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    rec = crud.get_record("DocumentRecord", record_uuid)
    if rec is None:
        return redirect_with_flash("/docs-admin", "Document not found.", "err")
    old_asset_fk = rec.get("doc_asset_fk")
    crud.delete_record("DocumentRecord", record_uuid)
    ProjectService(paths).detach_deleted_document(record_uuid)
    cleanup_unused_doc_asset(paths, crud, old_asset_fk)
    return redirect_with_flash("/docs-admin", "Deleted document.")


def _read_batch_doc_uploads(uploads: List[Any]) -> List[tuple[str, bytes]]:
    file_pairs: List[tuple[str, bytes]] = []
    running_bytes = 0
    for item in uploads:
        chunk = item.read(MAX_SINGLE_DOC_BYTES + 1)
        running_bytes += len(chunk)
        if running_bytes > MAX_BATCH_DOC_BYTES:
            raise ValueError("Batch upload exceeds cumulative 25.0 MB limit.")
        file_pairs.append((item.filename, chunk))
    return file_pairs


def _render_batch_import_report(summary: Dict[str, Any]) -> str:
    result_rows = []
    for entry in summary["results"]:
        status_cell = (
            f"<code>{html.escape(entry['doc_format'].upper())}</code>"
            if entry["ok"]
            else f"Error: {html.escape(entry['error'])}"
        )
        title_cell = html.escape(entry.get("doc_title") or "-")
        result_rows.append(f"<tr><td>{html.escape(entry['filename'])}</td><td>{title_cell}</td><td>{status_cell}</td></tr>")
    return (
        f'<div class="card"><h3>Import Results ({summary["imported_count"]} imported, {summary["failed_count"]} failed)</h3>'
        f'{render_scroll_table(["File", "Title", "Result"], "".join(result_rows))}</div>'
    )


@bp_docs.route("/docs-admin/batch-import", methods=["GET", "POST"])
def docs_batch_import() -> Any:
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    report_html = ""
    flash_msg = request.args.get("msg", "")
    flash_level = request.args.get("level", "info")

    if request.method == "POST":
        uploads = [item for item in request.files.getlist("doc_files") if item and item.filename]
        if not uploads:
            return redirect_with_flash("/docs-admin/batch-import", "Select at least one document file to import.", "err")
        if len(uploads) > MAX_BATCH_DOC_FILES:
            return redirect_with_flash("/docs-admin/batch-import", f"Maximum {MAX_BATCH_DOC_FILES} files per batch.", "err")
        try:
            file_pairs = _read_batch_doc_uploads(uploads)
            summary = batch_ingest_documents(
                paths,
                file_pairs,
                category_uuid=(request.form.get("doc_cat_uuid_fk") or "").strip() or None,
                status=(request.form.get("doc_status") or "published").strip().lower(),
                spec_author=request.form.get("spec_author", "").strip(),
                spec_release_ver=request.form.get("spec_release_ver", "").strip(),
            )
        except ValueError as exc:
            return redirect_with_flash("/docs-admin/batch-import", str(exc), "err")
        report_html = _render_batch_import_report(summary)
        flash_msg = f"Batch import finished: {summary['imported_count']} imported, {summary['failed_count']} failed."
        flash_level = "info" if summary["failed_count"] == 0 else "err"

    cat_opts = _doc_category_options(crud)
    status_opts = render_select_options(_DOC_STATUS_CHOICES, selected_value="published")
    form_html = (
        '<div class="card"><h2>Batch Import Documents</h2>'
        '<form method="post" enctype="multipart/form-data">' + csrf_input() + ''
        '<label>Select Document Files (PDF, MD, HTML, TXT, BEJSON, JSON)</label>'
        '<input type="file" name="doc_files" multiple required accept=".md,.markdown,.pdf,.html,.htm,.txt,.json,.bejson,.csv,.xml,.yaml,.yml">'
        f'<label>Category</label><select name="doc_cat_uuid_fk"><option value="">General (None)</option>{cat_opts}</select>'
        f'<label>Status</label><select name="doc_status">{status_opts}</select>'
        '<label>Default Author (optional)</label><input type="text" name="spec_author" placeholder="Elton Boehnen">'
        '<label>Default Release Version (optional)</label><input type="text" name="spec_release_ver" placeholder="320">'
        '<div class="icms-row--sm"><button class="btn btn-red" type="submit">Import Selected Documents</button>'
        '<a class="btn" href="/docs-admin">Back to Documents</a></div></form></div>'
    )
    return render_admin_shell(
        "Batch Import Documents",
        form_html + report_html,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Documentation / Batch Import",
        flash_msg=flash_msg,
        flash_level=flash_level,
    )


@bp_docs.route("/docs-admin/ebook/build", methods=["POST"])
def docs_ebook_build() -> Any:
    paths = current_app.config["CMS_PATHS"]
    with acquire_operation_lock(paths, "ebook_build"):
        crud = EntityCRUDService(paths)
        site_config = crud.get_site_config_map()
        docs = [
            row for row in crud.list_records("DocumentRecord")
            if is_published_status(row.get("doc_status"))
        ]
        if not docs:
            return jsonify({"ok": False, "error": "No published documents available to compile."}), 400
        assets_by_uuid = {row["record_uuid"]: row for row in crud.list_records("MediaAsset")}

        md_stage = paths.ebook_stage_dir
        if md_stage.exists():
            shutil.rmtree(md_stage)
        md_stage.mkdir(parents=True, exist_ok=True)
        md_files: list[str] = []
        for doc in sorted(docs, key=lambda doc_record: safe_int(doc_record.get("doc_toc_order"), 0)):
            body_doc = crud.read_body(doc["record_uuid"])
            slug = sanitize_slug(doc.get("doc_slug"), fallback=sanitize_slug(doc["record_uuid"]))
            asset_row = assets_by_uuid.get(doc.get("doc_asset_fk")) if doc.get("doc_asset_fk") else None
            chapter_md = render_doc_for_ebook_markdown(doc, body_doc, asset_row)
            md_file = paths.resolve_confined(f"{slug}.md", md_stage)
            md_file.write_text(f"# {doc.get('doc_title') or slug}\n\n{chapter_md}\n", encoding="utf-8")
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
        return jsonify({"ok": True, "ebook_root": "build/ebook_compiled", "chapter_count": len(md_files)})


def _swap_directory_atomic(stage_dir: Path, target_dir: Path, prev_dir: Path) -> None:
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

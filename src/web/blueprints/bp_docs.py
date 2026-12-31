# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Blueprint: Document Taxonomy, Batch Import & E-Book Compiler (V476).
Routes:
- /docs-admin (document table feed + Batch Import + E-Book compiler)
- /docs-admin/new (Import/Upload auto-detecting MD/PDF/HTML/TXT/BEJSON or Link External URL + metadata)
- /docs-admin/edit/<uuid> (edit document, replace file or switch source mode, edit metadata & parent)
- /docs-admin/delete/<uuid> (delete document with asset cleanup)
- /docs-admin/batch-import (multi-file mixed document batch ingestion)
- /docs-admin/ebook/build (compile consolidated E-Book via Lib_PY/EBook)
"""

from __future__ import annotations

import html
from typing import Any, Dict, List, Optional

from flask import Blueprint, current_app, jsonify, request

from src.domain.dom_security import safe_int
from src.web.web_admin_shell_renderer import csrf_input, render_admin_shell, render_scroll_table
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
    compile_ebook_for_slot,
    upsert_specification_metadata,
    validate_external_doc_url,
    validate_parent_doc,
)
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_projects import ProjectService
from src.services.svc_lifecycle import get_dashboard_summary
from src.web.ui_components import (
    extract_multi_uploads,
    extract_single_upload,
    redirect_with_flash,
    render_select_options,
    render_server_file_picker,
)
from src.infra.inf_schema_fields import FIELDS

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
    """Perform spec for doc."""
    for row in crud.list_records("SpecificationMetadata"):
        if row.get(FIELDS.SPEC_DOC_UUID_FK) == doc_uuid:
            return row
    return {}


def _doc_category_options(crud: EntityCRUDService, selected_uuid: str = "") -> str:
    """Perform doc category options."""
    cats = crud.list_records("Category")
    pairs = [(row[FIELDS.RECORD_UUID], row.get(FIELDS.CAT_NAME) or row[FIELDS.RECORD_UUID]) for row in cats]
    return render_select_options(pairs, selected_value=selected_uuid)


def _doc_parent_options(crud: EntityCRUDService, selected_uuid: str = "", exclude_uuid: str = "") -> str:
    """Perform doc parent options."""
    docs = sorted(
        crud.list_records("DocumentRecord"),
        key=lambda item: (safe_int(item.get(FIELDS.DOC_TOC_ORDER), 0), item.get(FIELDS.DOC_TITLE) or ""),
    )
    pairs = [
        (row[FIELDS.RECORD_UUID], row.get(FIELDS.DOC_TITLE) or row[FIELDS.RECORD_UUID])
        for row in docs
        if row.get(FIELDS.RECORD_UUID) != exclude_uuid
    ]
    return render_select_options(pairs, selected_value=selected_uuid)


def _doc_project_options(crud: EntityCRUDService, selected_uuid: str = "") -> str:
    """Perform doc project options."""
    projects = sorted(
        crud.list_records("ProjectShowcase"),
        key=lambda item: (item.get(FIELDS.PROJECT_TITLE) or item.get(FIELDS.PROJECT_SLUG) or "").lower(),
    )
    pairs = [(row[FIELDS.RECORD_UUID], row.get(FIELDS.PROJECT_TITLE) or row[FIELDS.RECORD_UUID]) for row in projects]
    return render_select_options(pairs, selected_value=selected_uuid)


def _render_doc_metadata_fieldset(crud: EntityCRUDService, rec: Dict[str, Any], spec: Dict[str, Any]) -> str:
    """Render doc metadata fieldset."""
    cat_opts = _doc_category_options(crud, selected_uuid=str(rec.get(FIELDS.DOC_CAT_UUID_FK) or ""))
    parent_opts = _doc_parent_options(
        crud,
        selected_uuid=str(rec.get(FIELDS.DOC_PARENT_DOC_FK) or ""),
        exclude_uuid=str(rec.get(FIELDS.RECORD_UUID) or ""),
    )
    proj_opts = _doc_project_options(crud, selected_uuid=str(rec.get(FIELDS.DOC_PROJECT_UUID_FK) or ""))
    fmt_opts = render_select_options(_DOC_FORMAT_CHOICES, selected_value=str(rec.get(FIELDS.DOC_FORMAT) or "markdown"))
    status_opts = render_select_options(
        _DOC_STATUS_CHOICES,
        selected_value=str(rec.get(FIELDS.DOC_STATUS) or "published")
    )
    return (
        '<fieldset><legend>Document Metadata</legend>'
        '<label>Title (leave blank to auto-detect from uploaded file)</label>'
        f'<input type="text" name="doc_title" value="{html.escape(str(rec.get(FIELDS.DOC_TITLE) or ""))}">'
        '<label>Slug</label><input type="text" name="doc_slug" '
        f'value="{html.escape(str(rec.get(FIELDS.DOC_SLUG) or ""))}">'
        '<label>Summary / Description</label><input type="text" name="doc_summary" '
        f'value="{html.escape(str(rec.get(FIELDS.DOC_SUMMARY) or ""))}">'
        '<label>Category</label><select name="doc_cat_uuid_fk"><option value="">General (None)</option>'
        f'{cat_opts}</select>'
        '<label>Parent Document (optional hierarchy)</label><select name="doc_parent_doc_fk"><option value="">'
        f'Top-Level (None)</option>{parent_opts}</select>'
        '<label>Linked Project (optional)</label><select name="doc_project_uuid_fk"><option value="">None</option>'
        f'{proj_opts}</select>'
        f'<label>Format (auto-overridden on file upload)</label><select name="doc_format">{fmt_opts}</select>'
        f'<label>Status</label><select name="doc_status">{status_opts}</select>'
        '<label>TOC Order</label><input type="number" name="doc_toc_order" '
        f'value="{safe_int(rec.get(FIELDS.DOC_TOC_ORDER), 0)}">'
        '<label>TOC Level</label><input type="number" name="doc_toc_level" '
        f'min="1" max="6" value="{safe_int(rec.get(FIELDS.DOC_TOC_LEVEL), 1)}">'
        '<label>Spec Version</label><input type="text" name="spec_version" '
        f'value="{html.escape(str(spec.get(FIELDS.SPEC_VERSION) or ""))}" placeholder="1.0.0">'
        '<label>Author</label><input type="text" name="spec_author" '
        f'value="{html.escape(str(spec.get(FIELDS.SPEC_AUTHOR) or ""))}" placeholder="Elton Boehnen">'
        '<label>Release Version</label><input type="text" name="spec_release_ver" '
        f'value="{html.escape(str(spec.get(FIELDS.SPEC_RELEASE_VER) or ""))}" placeholder="320">'
        '<label>Relational ID</label><input type="text" name="spec_relational_id" '
        f'value="{html.escape(str(spec.get(FIELDS.SPEC_RELATIONAL_ID) or ""))}">'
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
    """Render doc form."""
    rec = rec or {}
    spec = spec or {}
    source_mode = rec.get(FIELDS.DOC_SOURCE_MODE) or "import"
    if source_mode not in ALLOWED_DOC_SOURCE_MODES:
        source_mode = "import"
    is_external = source_mode == "external"
    import_checked = "" if is_external else " checked"
    external_checked = " checked" if is_external else ""
    import_hidden = " hidden" if is_external else ""
    external_hidden = "" if is_external else " hidden"

    asset_note = (
        f'<p class="muted">Current attached file asset ID: <code>{html.escape(str(rec[FIELDS.DOC_ASSET_FK]))}</code>'
        ' (upload a new file to replace).</p>'
        if rec.get(FIELDS.DOC_ASSET_FK)
        else ""
    )
    meta_fieldset = _render_doc_metadata_fieldset(crud, rec, spec)
    return (
        f'<div class="card"><h2>{html.escape(heading)}</h2>'
        '<form method="post" enctype="multipart/form-data">' + csrf_input() + ''
        '<fieldset><legend>Document Source</legend>'
        f'<label class="icms-check-chip"><input type="radio" name="doc_source_mode" value="import"{import_checked}>'
        ' Import / Upload Document (auto-detects MD, PDF, HTML, TXT, BEJSON)</label>'
        '<label class="icms-check-chip"><input type="radio" name="doc_source_mode" '
        f'value="external"{external_checked}> Link External Document URL</label>'
        '</fieldset>'
        f'<div data-doc-panel="import"{import_hidden}>'
        + render_server_file_picker(
            "doc_file",
            label="Select Document File (optional for inline Markdown)",
            accept=".md,.markdown,.pdf,.html,.htm,.txt,.json,.bejson,.csv,.xml,.yaml,.yml,.zip",
            button_label="Browse Document Files",
        ) +
        '<p class="muted" data-doc-detected-format></p>'
        f'{asset_note}</div>'
        f'<div data-doc-panel="external"{external_hidden}>'
        '<label>External Document URL</label>'
        f'<input type="url" name="doc_external_url" value="{html.escape(str(rec.get(FIELDS.DOC_EXTERNAL_URL) or ""))}" '
        'placeholder="https://example.org/spec.pdf">'
        '</div>'
        f'{meta_fieldset}'
        f'<label>Inline Markdown Body / Notes</label><textarea name="body_markdown">{html.escape(body_md)}</textarea>'
        f'<div class="icms-row--sm"><button class="btn btn-red" type="submit">{html.escape(submit_label)}</button>'
        '<a class="btn" href="/docs-admin">Back to Documents</a></div></form></div>'
    )


def _validate_doc_category(crud: EntityCRUDService, raw_cat_uuid: str) -> Optional[str]:
    """Validate doc category."""
    cleaned_cat = (raw_cat_uuid or "").strip()
    if not cleaned_cat:
        return None
    if crud.get_record("Category", cleaned_cat) is None:
        raise ValueError("Selected category does not exist.")
    return cleaned_cat


def _validate_doc_project(crud: EntityCRUDService, raw_project_uuid: str) -> Optional[str]:
    """Validate doc project."""
    cleaned_proj = (raw_project_uuid or "").strip()
    if not cleaned_proj:
        return None
    if crud.get_record("ProjectShowcase", cleaned_proj) is None:
        raise ValueError("Selected project does not exist.")
    return cleaned_proj


def _resolve_doc_source_payload(
    paths,
    source_mode: str,
    existing_rec: Dict[str, Any],
    title: str,
    summary: str,
    doc_format: str,
) -> Dict[str, Any]:
    """Resolve doc source payload."""
    submitted_md = request.form.get("body_markdown", "")
    if source_mode == "external":
        return {
            "doc_title": title,
            "doc_summary": summary,
            "doc_format": "external",
            "doc_external_url": validate_external_doc_url(request.form.get(FIELDS.DOC_EXTERNAL_URL, "")),
            "doc_asset_fk": None,
            "body_markdown": submitted_md,
            "body_html": None,
        }
    picked = extract_single_upload(paths, "doc_file", max_bytes=MAX_SINGLE_DOC_BYTES)
    if picked:
        picked_name, raw_bytes = picked
        ingested = ingest_document_file(paths, picked_name, raw_bytes, title_override=title)
        return {
            "doc_title": title or ingested[FIELDS.DOC_TITLE],
            "doc_summary": summary or ingested[FIELDS.DOC_SUMMARY],
            "doc_format": ingested[FIELDS.DOC_FORMAT],
            "doc_external_url": "",
            "doc_asset_fk": ingested[FIELDS.DOC_ASSET_FK],
            "body_markdown": ingested["body_markdown"],
            "body_html": ingested["body_html"],
        }
    preserve_body = (
        bool(existing_rec
        and existing_rec.get(FIELDS.DOC_FORMAT) in _NON_MARKDOWN_FORMATS and not submitted_md)
    )
    return {
        "doc_title": title,
        "doc_summary": summary,
        "doc_format": doc_format,
        "doc_external_url": "",
        "doc_asset_fk": existing_rec.get(FIELDS.DOC_ASSET_FK) or None,
        "body_markdown": None if preserve_body else submitted_md,
        "body_html": None,
    }


def _extract_doc_submission(
    paths,
    crud: EntityCRUDService,
    existing_rec: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Extract doc submission."""
    existing_rec = existing_rec or {}
    source_mode = (
        (request.form.get(FIELDS.DOC_SOURCE_MODE)
        or existing_rec.get(FIELDS.DOC_SOURCE_MODE) or "import").strip().lower()
    )
    if source_mode not in ALLOWED_DOC_SOURCE_MODES:
        source_mode = "import"

    doc_format = (
        (request.form.get(FIELDS.DOC_FORMAT)
        or existing_rec.get(FIELDS.DOC_FORMAT) or "markdown").strip().lower()
    )
    if doc_format not in ALLOWED_DOC_FORMATS:
        doc_format = "markdown"
    status = (request.form.get(FIELDS.DOC_STATUS) or existing_rec.get(FIELDS.DOC_STATUS) or "published").strip().lower()
    if status not in ALLOWED_DOC_STATUSES:
        raise ValueError(f"Invalid document status: {status!r}")
    cat_uuid = _validate_doc_category(crud, request.form.get(FIELDS.DOC_CAT_UUID_FK, ""))
    proj_uuid = _validate_doc_project(crud, request.form.get(FIELDS.DOC_PROJECT_UUID_FK, ""))
    parent_uuid = validate_parent_doc(
        crud,
        request.form.get(FIELDS.DOC_PARENT_DOC_FK, str(existing_rec.get(FIELDS.DOC_PARENT_DOC_FK) or "")),
        exclude_uuid=str(existing_rec.get(FIELDS.RECORD_UUID) or ""),
    )

    resolved = _resolve_doc_source_payload(
        paths,
        source_mode,
        existing_rec,
        request.form.get(FIELDS.DOC_TITLE, "").strip(),
        request.form.get(FIELDS.DOC_SUMMARY, "").strip(),
        doc_format,
    )
    if not resolved[FIELDS.DOC_TITLE]:
        raise ValueError("Document title is required (or upload a file to derive one automatically).")

    default_level = safe_int(existing_rec.get(FIELDS.DOC_TOC_LEVEL), 1)
    toc_level = max(1, min(6, safe_int(request.form.get(FIELDS.DOC_TOC_LEVEL), default_level)))
    return {
        "doc_title": resolved[FIELDS.DOC_TITLE],
        "doc_format": resolved[FIELDS.DOC_FORMAT],
        "doc_source_mode": source_mode,
        "doc_external_url": resolved[FIELDS.DOC_EXTERNAL_URL],
        "doc_asset_fk": resolved[FIELDS.DOC_ASSET_FK],
        "doc_summary": resolved[FIELDS.DOC_SUMMARY],
        "doc_toc_level": toc_level,
        "doc_toc_order": safe_int(request.form.get(FIELDS.DOC_TOC_ORDER), 0),
        "doc_cat_uuid_fk": cat_uuid,
        "doc_parent_doc_fk": parent_uuid,
        "doc_project_uuid_fk": proj_uuid,
        "doc_status": status,
        "body_markdown": resolved["body_markdown"],
        "body_html": resolved["body_html"],
    }


@bp_docs.route("/docs-admin")
def docs_index() -> Any:
    """Handle GET /docs-admin (docs index)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    docs = sorted(
        crud.list_records("DocumentRecord"),
        key=lambda item: (safe_int(item.get(FIELDS.DOC_TOC_ORDER), 0), item.get(FIELDS.DOC_TITLE) or ""),
    )
    specs_by_doc = {row.get(FIELDS.SPEC_DOC_UUID_FK): row for row in crud.list_records("SpecificationMetadata")}
    rows: List[str] = []
    for doc_record in docs:
        uid = html.escape(doc_record[FIELDS.RECORD_UUID])
        spec = specs_by_doc.get(doc_record[FIELDS.RECORD_UUID])
        ver_label = f"v{spec[FIELDS.SPEC_VERSION]}" if spec and spec.get(FIELDS.SPEC_VERSION) else "-"
        fmt_label = str(doc_record.get(FIELDS.DOC_FORMAT) or "markdown").upper()
        src_label = str(doc_record.get(FIELDS.DOC_SOURCE_MODE) or "import")
        rows.append(
            "<tr><td><div class='row-actions'>"
            f"<a class='btn' href='/docs-admin/edit/{html.escape(str(uid), quote=True)}'>Edit</a>"
            f"<form class='icms-m-0' method='post' action='/docs-admin/delete/{html.escape(str(uid), quote=True)}'>"
            f"{csrf_input()}"
            "<button class='btn btn-danger' type='submit'>Delete</button></form></div></td>"
            f"<td>{html.escape(doc_record.get(FIELDS.DOC_TITLE) or '')}</td>"
            f"<td><code>{html.escape(fmt_label)}</code> ({html.escape(src_label)})</td>"
            f"<td>{html.escape(ver_label)}</td>"
            f"<td>{html.escape(doc_record.get(FIELDS.DOC_STATUS) or 'published')}</td>"
            f"<td>{safe_int(doc_record.get(FIELDS.DOC_TOC_ORDER), 0)}</td></tr>"
        )
    body = (
        '<div class="card"><div class="icms-row--md icms-row--nowrap icms-mb-12">'
        '<a class="btn btn-red" href="/docs-admin/new">New / Import Document</a>'
        '<a class="btn" href="/docs-admin/batch-import">Batch Import</a>'
        '<form class="icms-m-0" method="post" action="/docs-admin/ebook/build">' + csrf_input() + ''
        '<button class="btn" type="submit">Compile E-Book (Lib_PY/EBook)</button></form></div>'
        + render_scroll_table(
            ["Actions", "Title", "Format / Source", "Version", "Status", "Order"],
            "".join(rows),
            empty_message="No documents yet.",
        )
        + "</div>"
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
    """Handle GET/POST /docs-admin/new (docs new)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    if request.method == "POST":
        try:
            data = _extract_doc_submission(paths, crud)
            raw_slug = request.form.get(FIELDS.DOC_SLUG, "").strip() or data[FIELDS.DOC_TITLE]
            slug = allocate_unique_doc_slug(crud, raw_slug)
            fields = {key: val for key, val in data.items() if key not in ("body_markdown", "body_html")}
            fields[FIELDS.DOC_SLUG] = slug
            doc = crud.create_record(
                "DocumentRecord",
                fields,
                body_markdown=data["body_markdown"],
                body_html=data["body_html"],
            )
            upsert_specification_metadata(crud, doc[FIELDS.RECORD_UUID], dict(request.form))
            return redirect_with_flash("/docs-admin", f"Created document: {data[FIELDS.DOC_TITLE]}")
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
    """Handle GET/POST /docs-admin/edit/<record_uuid> (docs edit)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    rec = crud.get_record("DocumentRecord", record_uuid)
    if rec is None:
        return redirect_with_flash("/docs-admin", "Document not found.", "err")

    if request.method == "POST":
        try:
            old_asset_fk = rec.get(FIELDS.DOC_ASSET_FK)
            data = _extract_doc_submission(paths, crud, existing_rec=rec)
            raw_slug = (
                request.form.get(FIELDS.DOC_SLUG, "").strip()
                or rec.get(FIELDS.DOC_SLUG) or data[FIELDS.DOC_TITLE]
            )
            slug = allocate_unique_doc_slug(crud, raw_slug, exclude_uuid=record_uuid)
            fields = {key: val for key, val in data.items() if key not in ("body_markdown", "body_html")}
            fields[FIELDS.DOC_SLUG] = slug
            crud.update_record(
                "DocumentRecord",
                record_uuid,
                fields,
                body_markdown=data["body_markdown"],
                body_html=data["body_html"],
            )
            upsert_specification_metadata(crud, record_uuid, dict(request.form))
            if old_asset_fk and old_asset_fk != data.get(FIELDS.DOC_ASSET_FK):
                cleanup_unused_doc_asset(paths, crud, old_asset_fk)
            return redirect_with_flash("/docs-admin", f"Updated document: {data[FIELDS.DOC_TITLE]}")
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
    """Handle POST /docs-admin/delete/<record_uuid> (docs delete)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    rec = crud.get_record("DocumentRecord", record_uuid)
    if rec is None:
        return redirect_with_flash("/docs-admin", "Document not found.", "err")
    old_asset_fk = rec.get(FIELDS.DOC_ASSET_FK)
    crud.delete_record("DocumentRecord", record_uuid)
    ProjectService(paths).detach_deleted_document(record_uuid)
    cleanup_unused_doc_asset(paths, crud, old_asset_fk)
    return redirect_with_flash("/docs-admin", "Deleted document.")


def _render_batch_import_report(summary: Dict[str, Any]) -> str:
    """Render batch import report."""
    result_rows = []
    for entry in summary["results"]:
        status_cell = (
            f"<code>{html.escape(entry[FIELDS.DOC_FORMAT].upper())}</code>"
            if entry["ok"]
            else f"Error: {html.escape(entry['error'])}"
        )
        title_cell = html.escape(entry.get(FIELDS.DOC_TITLE) or "-")
        fname_esc = html.escape(entry["filename"])
        result_rows.append(f"<tr><td>{fname_esc}</td><td>{title_cell}</td><td>{status_cell}</td></tr>")
    return (
        f'<div class="card"><h3>Import Results ({summary["imported_count"]} imported, {summary["failed_count"]} '
        'failed)</h3>'
        f'{render_scroll_table(["File", "Title", "Result"], "".join(result_rows))}</div>'
    )


@bp_docs.route("/docs-admin/batch-import", methods=["GET", "POST"])
def docs_batch_import() -> Any:
    """Handle GET/POST /docs-admin/batch-import (docs batch import)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    report_html = ""
    flash_msg = request.args.get("msg", "")
    flash_level = request.args.get("level", "info")

    if request.method == "POST":
        try:
            file_pairs = extract_multi_uploads(
                paths,
                "doc_files",
                max_bytes_per_file=MAX_SINGLE_DOC_BYTES,
                max_total_bytes=MAX_BATCH_DOC_BYTES,
                max_files=MAX_BATCH_DOC_FILES,
            )
            if not file_pairs:
                return redirect_with_flash(
                    "/docs-admin/batch-import",
                    "Select at least one document file to import.",
                    "err"
                )
            summary = batch_ingest_documents(
                paths,
                file_pairs,
                category_uuid=(request.form.get(FIELDS.DOC_CAT_UUID_FK) or "").strip() or None,
                status=(request.form.get(FIELDS.DOC_STATUS) or "published").strip().lower(),
                spec_author=request.form.get(FIELDS.SPEC_AUTHOR, "").strip(),
                spec_release_ver=request.form.get(FIELDS.SPEC_RELEASE_VER, "").strip(),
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
        + render_server_file_picker(
            "doc_files",
            label="Select Document Files (PDF, MD, HTML, TXT, BEJSON, JSON)",
            accept=".md,.markdown,.pdf,.html,.htm,.txt,.json,.bejson,.csv,.xml,.yaml,.yml",
            multiple=True,
            required=True,
            button_label="Browse Document Files",
        ) +
        '<label>Category</label><select name="doc_cat_uuid_fk"><option value="">General (None)</option>'
        f'{cat_opts}</select>'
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
    """Handle POST /docs-admin/ebook/build (docs ebook build)."""
    paths = current_app.config["CMS_PATHS"]
    try:
        result = compile_ebook_for_slot(paths)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify(result)

"""
Tier 5 Blueprint: Technical Documentation & E-Book Compiler
(/docs-admin, /docs-admin/new, /docs-admin/edit/<uuid>, /docs-admin/ebook/build).
Integrates Lib_PY/EBook/lib_bejson_EBook_orchestrator.py (orchestrate_ebook_compilation).
"""

from __future__ import annotations

import html
from flask import Blueprint, current_app, jsonify, redirect, request

from src.lib import ensure_libraries_105

ensure_libraries_105()
from lib_bejson_EBook_orchestrator import orchestrate_ebook_compilation

from src.infra.inf_web_shell import csrf_input, render_admin_shell, render_scroll_table
from src.domain.dom_security import safe_int, sanitize_slug
from src.domain.dom_security import sanitize_slug
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import get_dashboard_summary

bp_docs = Blueprint("bp_docs", __name__)


@bp_docs.route("/docs-admin")
def docs_index():
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    docs = crud.list_records("DocumentRecord")
    rows_html = "".join(
        f"<tr><td><div class='row-actions'><a class='btn' href='/docs-admin/edit/{html.escape(doc_record['record_uuid'])}'>Edit</a></div></td>"
        f"<td>{html.escape(doc_record.get('doc_title') or '')}</td>"
        f"<td>{html.escape(doc_record.get('doc_slug') or '')}</td>"
        f"<td>{doc_record.get('doc_toc_order', 0)}</td></tr>"
        for doc_record in docs
    )
    body = (
        '<div class="card"><div class="icms-row--md icms-row--nowrap icms-mb-12">'
        '<a class="btn btn-red" href="/docs-admin/new">New Document</a>'
        '<form class="icms-m-0" method="post" action="/docs-admin/ebook/build">' + csrf_input() + ''
        '<button class="btn" type="submit">Compile E-Book (Lib_PY/EBook)</button></form></div>'
        f'{render_scroll_table(["Actions", "Title", "Slug", "Order"], rows_html, empty_message="No documents yet.")}</div>'
    )
    return render_admin_shell("Documentation", body, get_dashboard_summary(paths), breadcrumb="Dashboard / Documentation")


@bp_docs.route("/docs-admin/new", methods=["GET", "POST"])
def docs_new():
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    if request.method == "POST":
        title = request.form.get("doc_title", "").strip()
        slug = request.form.get("doc_slug", "").strip() or sanitize_slug(title)
        doc = crud.create_record(
            "DocumentRecord",
            {
                "doc_slug": slug,
                "doc_title": title,
                "doc_format": request.form.get("doc_format", "markdown"),
                "doc_toc_level": safe_int(request.form.get("doc_toc_level"), 1),
                "doc_toc_order": safe_int(request.form.get("doc_toc_order"), 0),
                "doc_cat_uuid_fk": request.form.get("doc_cat_uuid_fk") or None,
                "doc_parent_doc_fk": None,
                "doc_status": request.form.get("doc_status", "published"),
            },
            body_markdown=request.form.get("body_markdown", ""),
        )
        if request.form.get("spec_version"):
            crud.create_record(
                "SpecificationMetadata",
                {
                    "spec_doc_uuid_fk": doc["record_uuid"],
                    "spec_version": request.form.get("spec_version", "1.0.0"),
                    "spec_relational_id": request.form.get("spec_relational_id", ""),
                    "spec_author": request.form.get("spec_author", "Elton Boehnen"),
                    "spec_release_ver": request.form.get("spec_release_ver", "310"),
                },
            )
        return redirect("/docs-admin")

    body = (
        '<div class="card"><h2>New Technical Document</h2><form method="post">' + csrf_input() + ''
        '<label>Title</label><input type="text" name="doc_title" required>'
        '<label>Slug</label><input type="text" name="doc_slug">'
        '<label>TOC Order</label><input type="number" name="doc_toc_order" value="0">'
        '<label>Spec Version (optional)</label><input type="text" name="spec_version">'
        '<label>Markdown Body</label><textarea name="body_markdown"></textarea>'
        '<button class="btn btn-red" type="submit">Create Document</button></form></div>'
    )
    return render_admin_shell("New Document", body, get_dashboard_summary(paths), breadcrumb="Dashboard / Documentation / New")


@bp_docs.route("/docs-admin/edit/<record_uuid>", methods=["GET", "POST"])
def docs_edit(record_uuid: str):
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    if request.method == "POST":
        crud.update_record(
            "DocumentRecord",
            record_uuid,
            {
                "doc_title": request.form.get("doc_title", "").strip(),
                "doc_slug": request.form.get("doc_slug", "").strip(),
                "doc_toc_order": safe_int(request.form.get("doc_toc_order"), 0),
                "doc_status": request.form.get("doc_status", "published"),
            },
            body_markdown=request.form.get("body_markdown", ""),
        )
        return redirect("/docs-admin")

    rec = crud.get_record("DocumentRecord", record_uuid) or {}
    body_doc = crud.read_body(record_uuid)
    body = (
        '<div class="card"><h2>Edit Document</h2><form method="post">' + csrf_input() + ''
        f'<label>Title</label><input type="text" name="doc_title" value="{html.escape(rec.get("doc_title") or "")}" required>'
        f'<label>Slug</label><input type="text" name="doc_slug" value="{html.escape(rec.get("doc_slug") or "")}">'
        f'<label>TOC Order</label><input type="number" name="doc_toc_order" value="{rec.get("doc_toc_order", 0)}">'
        f'<label>Markdown Body</label><textarea name="body_markdown">{html.escape(body_doc.get("body_markdown") or "")}</textarea>'
        '<button class="btn btn-red" type="submit">Save</button></form></div>'
    )
    return render_admin_shell("Edit Document", body, get_dashboard_summary(paths), breadcrumb="Dashboard / Documentation / Edit")


@bp_docs.route("/docs-admin/ebook/build", methods=["POST"])
def docs_ebook_build():
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    site_config = crud.get_site_config_map()
    docs = crud.list_records("DocumentRecord")

    md_stage = paths.tmp_dir / "ebook_md_stage"
    md_stage.mkdir(parents=True, exist_ok=True)
    md_files: list[str] = []
    for doc in sorted(docs, key=lambda doc_record: safe_int(doc_record.get("doc_toc_order"), 0)):
        body_doc = crud.read_body(doc["record_uuid"])
        slug = sanitize_slug(doc.get("doc_slug"), fallback=sanitize_slug(doc["record_uuid"]))
        md_file = paths.resolve_confined(f"{slug}.md", md_stage)
        md_file.write_text(f"# {doc.get('doc_title') or slug}\n\n{body_doc.get('body_markdown') or ''}\n", encoding="utf-8")
        md_files.append(str(md_file))

    ebook_root = paths.builds_dir / "ebook_compiled"
    ebook_root.mkdir(parents=True, exist_ok=True)
    result = orchestrate_ebook_compilation(
        markdown_files=md_files,
        ebook_root_dir=str(ebook_root),
        taxonomy="documentation",
        portal_title=site_config.get("site_title", "IntegrityCMS"),
        portal_subtitle="Compiled E-Book Compendium",
        theme=site_config.get("active_theme", "dark"),
        move_legacy_files=False,
    )
    return jsonify({"ok": True, "ebook_root": str(ebook_root), "result": str(result)})

# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 3 Domain: Documentation Archetype Renderer.
Renders technical documentation pages, category feeds, and consolidated e-book
publications. Extracted from dom_strategy_renderers.py for module cohesion.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from src.domain.dom_routes import document_route
from src.domain.dom_token_engine import render_template

from src.domain.dom_render_context import (
    BuildContext,
    TAXONOMY_SKELETONS,
    rel_prefix_for,
    render_sanitized_body,
)
from src.domain.dom_security import (
    escape_user_text,
    format_byte_size,
    safe_int,
    sanitize_slug,
    sanitize_url,
)
from src.infra.inf_schema_fields import FIELDS


class DocumentRenderer:
    """Renders DocumentRecord pages, SpecificationMetadata badges, and consolidated e-book."""

    def render(
        self,
        build_ctx: BuildContext,
        documents: List[Dict[str, Any]],
        specs_by_doc_uuid: Dict[str, Dict[str, Any]],
    ) -> Dict[str, str]:
        """Render DocumentRenderer."""
        published_docs = sorted(
            [record for record in documents if (record.get(FIELDS.DOC_STATUS) or "published") == "published"],
            key=lambda record: (safe_int(record.get(FIELDS.DOC_TOC_ORDER), 0), record.get(FIELDS.DOC_TITLE) or ""),
        )
        sidebar_toc_html, ebook_toc_html = self._build_toc_html(build_ctx, published_docs)
        outputs, ebook_chapters_html = self._render_document_pages(
            build_ctx, published_docs, specs_by_doc_uuid, sidebar_toc_html
        )
        outputs["docs/index.html"] = self._render_docs_index(build_ctx, published_docs, specs_by_doc_uuid)
        outputs["docs/ebook/index.html"] = self._render_consolidated_ebook(
            build_ctx, ebook_toc_html, ebook_chapters_html
        )
        return outputs

    def _spec_badge(self, document_record: Dict[str, Any], specs_by_doc_uuid: Dict[str, Dict[str, Any]]) -> str:
        """Perform spec badge on DocumentRenderer."""
        spec_record = specs_by_doc_uuid.get(document_record[FIELDS.RECORD_UUID])
        if not spec_record:
            return "DOC"
        parts: List[str] = []
        if spec_record.get(FIELDS.SPEC_VERSION):
            parts.append(f"v{spec_record[FIELDS.SPEC_VERSION]}")
        if spec_record.get(FIELDS.SPEC_RELEASE_VER):
            parts.append(f"R{spec_record[FIELDS.SPEC_RELEASE_VER]}")
        if spec_record.get(FIELDS.SPEC_AUTHOR):
            parts.append(str(spec_record[FIELDS.SPEC_AUTHOR]))
        return " / ".join(parts) if parts else "DOC"

    @staticmethod
    def _fmt_bytes(num_bytes: int) -> str:
        """Perform fmt bytes on DocumentRenderer."""
        return format_byte_size(num_bytes)

    def _build_toc_html(self, build_ctx: BuildContext, published_docs: List[Dict[str, Any]]) -> Tuple[str, str]:
        """Build toc html."""
        sidebar_links: List[str] = []
        ebook_links: List[str] = []
        for document_record in published_docs:
            category_slug = build_ctx.category_slug(document_record.get(FIELDS.DOC_CAT_UUID_FK), default_slug="general")
            document_slug = sanitize_slug(
                document_record.get(FIELDS.DOC_SLUG),
                fallback=sanitize_slug(document_record[FIELDS.RECORD_UUID])
            )
            escaped_title = escape_user_text(document_record.get(FIELDS.DOC_TITLE) or "")
            is_nested = bool(document_record.get(FIELDS.DOC_PARENT_DOC_FK)) or safe_int(
                document_record.get(FIELDS.DOC_TOC_LEVEL),
                1
            ) > 1
            cls_attr = ' class="becss-doc-toc__item--nested"' if is_nested else ""
            doc_href = escape_user_text(
                document_route(category_slug, document_slug, rel_prefix="../../../"),
                quote=True
            )
            sidebar_links.append(f'<div{cls_attr}><a href="{doc_href}">{escaped_title}</a></div>')
            ebook_links.append(f'<div{cls_attr}><a href="#ch-{document_slug}">{escaped_title}</a></div>')
        return "\n".join(sidebar_links), "\n".join(ebook_links)

    def _render_doc_meta_panel(
        self,
        build_ctx: BuildContext,
        document_record: Dict[str, Any],
        spec_record: Optional[Dict[str, Any]],
    ) -> str:
        """Render doc meta panel."""
        fmt_label = str(document_record.get(FIELDS.DOC_FORMAT) or "markdown").upper()
        src_label = "External Link" if document_record.get(FIELDS.DOC_SOURCE_MODE) == "external" else "Imported"
        items: List[str] = [
            f'<span class="becss-doc-meta__item"><strong>Format:</strong> {escape_user_text(fmt_label)}</span>',
            f'<span class="becss-doc-meta__item"><strong>Source:</strong> {escape_user_text(src_label)}</span>',
        ]
        if spec_record and spec_record.get(FIELDS.SPEC_VERSION):
            items.append('<span class="becss-doc-meta__item"><strong>Version:</strong>'
            f' v{escape_user_text(spec_record[FIELDS.SPEC_VERSION])}</span>')
        if spec_record and spec_record.get(FIELDS.SPEC_AUTHOR):
            items.append('<span class="becss-doc-meta__item"><strong>Author:</strong>'
            f' {escape_user_text(spec_record[FIELDS.SPEC_AUTHOR])}</span>')
        if spec_record and spec_record.get(FIELDS.SPEC_RELEASE_VER):
            items.append('<span class="becss-doc-meta__item"><strong>Release:</strong>'
            f' R{escape_user_text(spec_record[FIELDS.SPEC_RELEASE_VER])}</span>')
        if spec_record and spec_record.get(FIELDS.SPEC_RELATIONAL_ID):
            items.append('<span class="becss-doc-meta__item"><strong>ID:</strong> <code>'
            f'{escape_user_text(spec_record[FIELDS.SPEC_RELATIONAL_ID])}</code></span>')
        asset_fk = document_record.get(FIELDS.DOC_ASSET_FK)
        asset_row = build_ctx.assets_by_uuid.get(asset_fk) if asset_fk else None
        if asset_row and asset_row.get(FIELDS.ASSET_FILE_SIZE):
            items.append('<span class="becss-doc-meta__item"><strong>Size:</strong>'
            f' {escape_user_text(self._fmt_bytes(asset_row[FIELDS.ASSET_FILE_SIZE]))}</span>')
        created_date = str(document_record.get(FIELDS.DOC_CREATED_AT) or "")[:10]
        if created_date:
            safe_date = escape_user_text(created_date)
            items.append(f'<span class="becss-doc-meta__item"><strong>Date:</strong> {safe_date}</span>')
        summary = str(document_record.get(FIELDS.DOC_SUMMARY) or "").strip()
        summary_html = f'<p class="becss-doc-meta__summary">{escape_user_text(summary)}</p>' if summary else ""
        return f'<div class="becss-doc-meta">{"".join(items)}</div>{summary_html}'

    def _render_doc_embed_body(
        self,
        build_ctx: BuildContext,
        document_record: Dict[str, Any],
        rel_prefix: str,
    ) -> str:
        """Render doc embed body."""
        prose_html = render_sanitized_body(build_ctx, document_record[FIELDS.RECORD_UUID], rel_prefix=rel_prefix)
        doc_title = escape_user_text(document_record.get(FIELDS.DOC_TITLE) or "Document")
        source_mode = str(document_record.get(FIELDS.DOC_SOURCE_MODE) or "import")
        if source_mode == "external":
            ext_url = sanitize_url(document_record.get(FIELDS.DOC_EXTERNAL_URL) or "", allow_relative=False, default="")
            if not ext_url:
                return prose_html
            safe_url = escape_user_text(ext_url)
            ext_card = (
                f'<div class="becss-doc-external">'
                f'<p><strong>External Document:</strong> '
                f'<a class="becss-inline-link" href="{safe_url}" target="_blank" rel="noopener noreferrer">'
                f'{safe_url}</a></p></div>'
            )
            return ext_card + prose_html

        asset_fk = document_record.get(FIELDS.DOC_ASSET_FK)
        asset_row = build_ctx.assets_by_uuid.get(asset_fk) if asset_fk else None
        if not asset_row or not asset_row.get(FIELDS.ASSET_FILENAME):
            return prose_html
        raw_doc_asset = str(asset_row[FIELDS.ASSET_FILENAME]).strip()
        asset_href = escape_user_text(
            sanitize_url(raw_doc_asset, allow_relative=False, default="")
            if raw_doc_asset.lower().startswith(("https://", "http://"))
            else f"{rel_prefix}assets/{raw_doc_asset}",
            quote=True,
        )
        doc_fmt = str(document_record.get(FIELDS.DOC_FORMAT) or "").lower()
        if doc_fmt == "pdf" or str(asset_row[FIELDS.ASSET_FILENAME]).lower().endswith(".pdf"):
            size_badge = (
                '<span class="becss-badge">'
                f'{escape_user_text(self._fmt_bytes(asset_row[FIELDS.ASSET_FILE_SIZE]))}</span>'
                if asset_row.get(FIELDS.ASSET_FILE_SIZE)
                else ""
            )
            action_bar = (
                f'<div class="becss-doc-pdf-bar">{size_badge}'
                f'<a class="becss-pill is-active" href="{asset_href}" target="_blank" rel="noopener noreferrer">'
                'Open PDF in New Tab</a>'
                f'<a class="becss-pill" href="{asset_href}" download>Download PDF</a></div>'
            )
            embed = (
                f'{action_bar}'
                f'<iframe class="becss-doc-embed" src="{asset_href}" title="{doc_title}" loading="lazy"></iframe>'
            )
            return embed + prose_html
        dl_link = (
            f'<p><a class="becss-inline-link" href="{asset_href}" download>'
            "Download Original Document &rarr;</a></p>"
        )
        return prose_html + dl_link

    def _render_document_pages(
        self,
        build_ctx: BuildContext,
        published_docs: List[Dict[str, Any]],
        specs_by_doc_uuid: Dict[str, Dict[str, Any]],
        sidebar_toc_html: str,
    ) -> Tuple[Dict[str, str], str]:
        """Render document pages."""
        outputs: Dict[str, str] = {}
        ebook_chapters: List[str] = []
        page_template = build_ctx.load_template(TAXONOMY_SKELETONS["documentation"]["page"])
        doc_links = [
            (
                build_ctx.category_slug(row.get(FIELDS.DOC_CAT_UUID_FK), default_slug="general"),
                sanitize_slug(row.get(FIELDS.DOC_SLUG), fallback=sanitize_slug(row[FIELDS.RECORD_UUID])),
                escape_user_text(row.get(FIELDS.DOC_TITLE) or ""),
            )
            for row in published_docs
        ]
        for idx, document_record in enumerate(published_docs):
            category_slug, document_slug, escaped_title = doc_links[idx]
            output_rel_path = document_route(category_slug, document_slug)
            rel_prefix = rel_prefix_for(output_rel_path)
            spec_rec = specs_by_doc_uuid.get(document_record[FIELDS.RECORD_UUID])
            body_html = self._render_doc_embed_body(build_ctx, document_record, rel_prefix)
            meta_html = self._render_doc_meta_panel(build_ctx, document_record, spec_rec)
            pager_parts: List[str] = []
            if idx > 0:
                prev_cat, prev_slug, prev_title = doc_links[idx - 1]
                prev_href = escape_user_text(document_route(prev_cat, prev_slug, rel_prefix=rel_prefix), quote=True)
                pager_parts.append(f'<a class="becss-pill" href="{prev_href}">&larr; {prev_title}</a>')
            if idx + 1 < len(doc_links):
                next_cat, next_slug, next_title = doc_links[idx + 1]
                next_href = escape_user_text(document_route(next_cat, next_slug, rel_prefix=rel_prefix), quote=True)
                pager_parts.append(f'<a class="becss-pill" href="{next_href}">{next_title} &rarr;</a>')
            pager_html = (
                f'<nav class="becss-doc-pager" aria-label="Document Navigation">{"".join(pager_parts)}</nav>'
                if pager_parts else ""
            )
            tokens = build_ctx.base_tokens(
                rel_prefix,
                document_record.get(FIELDS.DOC_SUMMARY) or document_record.get(FIELDS.DOC_TITLE) or ""
            )
            doc_cat_name = escape_user_text(build_ctx.category_name(
                document_record.get(FIELDS.DOC_CAT_UUID_FK),
                default_name="General"
            ))
            tokens.update(
                {
                    "BREADCRUMBS": (
                        f'<a href="{rel_prefix}index.html">Home</a> / '
                        f'<a href="{rel_prefix}docs/index.html">Docs</a> / '
                        f'<span>{doc_cat_name}</span> / <span>{escaped_title}</span>'
                    ),
                    "DOC_TITLE": escaped_title,
                    "SPEC_BADGE": escape_user_text(self._spec_badge(document_record, specs_by_doc_uuid)),
                    "DOC_SIDEBAR_TOC": sidebar_toc_html,
                    "DOC_META_PANEL": meta_html,
                    "DOC_BODY": body_html,
                    "DOC_PREV_NEXT": pager_html,
                }
            )
            outputs[output_rel_path] = render_template(page_template, tokens, strict=True)
            ebook_body_html = self._render_doc_embed_body(build_ctx, document_record, "../../")
            ebook_chapters.append(
                f'<section id="ch-{document_slug}"><h2>{escaped_title}</h2>{ebook_body_html}</section>'
            )
        return outputs, "\n".join(ebook_chapters)

    def _render_docs_index(
        self,
        build_ctx: BuildContext,
        published_docs: List[Dict[str, Any]],
        specs_by_doc_uuid: Dict[str, Dict[str, Any]],
    ) -> str:
        """Render docs index."""
        index_rows: List[str] = []
        feed_toc_links: List[str] = []
        for document_record in published_docs:
            category_slug = build_ctx.category_slug(document_record.get(FIELDS.DOC_CAT_UUID_FK), default_slug="general")
            document_slug = sanitize_slug(
                document_record.get(FIELDS.DOC_SLUG),
                fallback=sanitize_slug(document_record[FIELDS.RECORD_UUID])
            )
            doc_href = f"{category_slug}/{document_slug}/index.html"
            escaped_title = escape_user_text(document_record.get(FIELDS.DOC_TITLE) or "")
            fmt_label = escape_user_text(str(document_record.get(FIELDS.DOC_FORMAT) or "markdown").upper())
            badge_label = escape_user_text(self._spec_badge(document_record, specs_by_doc_uuid))
            feed_toc_links.append(f'<div><a href="{doc_href}">{escaped_title}</a></div>')
            fmt_key = escape_user_text(str(document_record.get(FIELDS.DOC_FORMAT) or "markdown").lower())
            search_blob = escape_user_text(f"{document_record.get(FIELDS.DOC_TITLE) or ''} {fmt_label} {badge_label} "
            f"{document_record.get(FIELDS.DOC_SUMMARY) or ''}".lower())
            index_rows.append(
                f'<tr data-doc-format="{fmt_key}" data-doc-search="{search_blob}">'
                f'<td>{safe_int(document_record.get(FIELDS.DOC_TOC_ORDER), 0)}</td>'
                f'<td><a class="becss-inline-link" href="{doc_href}">{escaped_title}</a></td>'
                f'<td><span class="becss-badge">{fmt_label}</span></td>'
                f'<td><span class="becss-badge">{badge_label}</span></td></tr>'
            )
        feed_tokens = build_ctx.base_tokens("../", "Technical Documentation Index")
        feed_tokens.update(
            {
                "FEED_TITLE": "Documentation",
                "BREADCRUMBS": '<a href="../index.html">Home</a> / Docs',
                "DOC_ACTIONS": '<a class="becss-pill is-active" href="ebook/index.html">Consolidated E-Book</a>',
                "DOC_SIDEBAR_TOC": "\n".join(feed_toc_links) or "<div>No documents published yet.</div>",
                "DOC_INDEX_ROWS": "\n".join(index_rows) or '<tr><td colspan="4">No documents published yet.</td></tr>',
            }
        )
        return render_template(
            build_ctx.load_template(TAXONOMY_SKELETONS["documentation"]["feed"]), feed_tokens, strict=True
        )

    def _render_consolidated_ebook(
        self, build_ctx: BuildContext, ebook_toc_html: str, ebook_chapters_html: str
    ) -> str:
        """Render consolidated ebook."""
        ebook_tokens = build_ctx.base_tokens("../../", "Consolidated Technical E-Book")
        ebook_tokens.update(
            {
                "BREADCRUMBS": '<a href="../../index.html">Home</a> / <a href="../index.html">Docs</a> / <span>'
                'Consolidated E-Book</span>',
                "BOOK_TITLE": escape_user_text(f"{build_ctx.site_title} Documentation Compendium"),
                "LEADER_TOC": ebook_toc_html,
                "ALL_CHAPTERS_HTML": ebook_chapters_html,
            }
        )
        return render_template(
            build_ctx.load_template("scaffold_consolidated_ebook.html"), ebook_tokens, strict=True
        )


__all__ = ["DocumentRenderer"]

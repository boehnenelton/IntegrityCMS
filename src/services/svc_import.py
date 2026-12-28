# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service: Batch .html / .htm Document Ingestion into Editorial Pages (R-16 / V472).
Ingests multiple HTML files strictly into PageRecord (respecting the pages-only scope freeze),
extracting titles (<title> -> <h1> -> filename fallback), excerpts (<meta description> -> text),
sanitizing bodies via dom_security.sanitize_html(), allocating unique slugs, and reporting
per-file outcomes. Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from src.domain.dom_security import sanitize_html, sanitize_slug, validate_template_name
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.infra.inf_schema_fields import FIELDS

ALLOWED_HTML_EXTENSIONS = frozenset({".html", ".htm"})
ALLOWED_IMPORT_PAGE_TYPES = frozenset({"blog", "page", "article"})
ALLOWED_IMPORT_STATUSES = frozenset({"published", "draft", "review", "archived"})
_MAX_BATCH_FILES = 100
_MAX_FILE_BYTES = 5 * 1024 * 1024
_MAX_TOTAL_BYTES = 32 * 1024 * 1024

_BODY_RE = re.compile(r"<body\b[^>]*>(.*?)</body>", re.IGNORECASE | re.DOTALL)
_DROP_BLOCKS_RE = re.compile(r"<(head|script|style|noscript)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_TAG_STRIP_RE = re.compile(r"<[^>]+>")
_WS_COLLAPSE_RE = re.compile(r"\s+")


class _HTMLMetadataExtractor(HTMLParser):
    """Lightweight stdlib parser for <title>, first <h1>, and <meta name='description'>."""

    def __init__(self) -> None:
        """Initialize _HTMLMetadataExtractor."""
        super().__init__(convert_charrefs=True)
        self.title_parts: List[str] = []
        self.h1_parts: List[str] = []
        self.meta_description: str = ""
        self._in_title = False
        self._in_h1 = False
        self._captured_h1 = False

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        """Handle starttag."""
        lower_tag = tag.lower()
        if lower_tag == "title":
            self._in_title = True
        elif lower_tag == "h1" and not self._captured_h1:
            self._in_h1 = True
        elif lower_tag == "meta" and not self.meta_description:
            attr_map = {str(attr_key).lower(): str(attr_val or "") for attr_key, attr_val in attrs}
            if attr_map.get("name", "").strip().lower() == "description":
                self.meta_description = attr_map.get("content", "").strip()

    def handle_endtag(self, tag: str) -> None:
        """Handle endtag."""
        lower_tag = tag.lower()
        if lower_tag == "title":
            self._in_title = False
        elif lower_tag == "h1" and self._in_h1:
            self._in_h1 = False
            self._captured_h1 = True

    def handle_data(self, data: str) -> None:
        """Handle data."""
        if self._in_title:
            self.title_parts.append(data)
        elif self._in_h1:
            self.h1_parts.append(data)


def derive_title_from_filename(filename: str) -> str:
    """Convert a filename stem (e.g. 'release_notes-v2.htm') into a clean fallback title."""
    stem = Path(str(filename or "untitled")).stem
    cleaned = re.sub(r"[_\-.]+", " ", stem)
    cleaned = _WS_COLLAPSE_RE.sub(" ", cleaned).strip()
    return cleaned.title() if cleaned else "Untitled Page"


def extract_html_document(raw_html: str, filename: str) -> Dict[str, str]:
    """Extract title, excerpt, and sanitized body HTML from a raw .html/.htm string."""
    parser = _HTMLMetadataExtractor()
    parser.feed(raw_html)
    parser.close()

    title_text = _WS_COLLAPSE_RE.sub(" ", "".join(parser.title_parts)).strip()
    h1_text = _WS_COLLAPSE_RE.sub(" ", "".join(parser.h1_parts)).strip()
    resolved_title = (title_text or h1_text or derive_title_from_filename(filename))[:200]

    body_match = _BODY_RE.search(raw_html)
    body_fragment = body_match.group(1) if body_match else _DROP_BLOCKS_RE.sub("", raw_html)
    body_fragment = _DROP_BLOCKS_RE.sub("", body_fragment)
    clean_body = sanitize_html(body_fragment).strip()

    plain_text = _WS_COLLAPSE_RE.sub(" ", html.unescape(_TAG_STRIP_RE.sub(" ", clean_body))).strip()
    excerpt = (parser.meta_description or plain_text[:180]).strip()[:300]

    return {
        "title": resolved_title,
        "excerpt": excerpt,
        "body_html": clean_body,
    }


def _allocate_unique_slug(existing_slugs: Set[str], raw_slug: str) -> str:
    """Perform allocate unique slug."""
    base_slug = sanitize_slug(raw_slug, fallback="page")
    candidate = base_slug
    counter = 2
    while candidate in existing_slugs:
        candidate = f"{base_slug}-{counter}"
        counter += 1
    existing_slugs.add(candidate)
    return candidate


def _decode_html_bytes(raw_bytes: bytes) -> str:
    """Perform decode html bytes."""
    if not raw_bytes:
        raise ValueError("File is empty.")
    if len(raw_bytes) > _MAX_FILE_BYTES:
        raise ValueError(f"File exceeds {_MAX_FILE_BYTES // (1024 * 1024)} MiB limit.")
    if b"\x00" in raw_bytes:
        raise ValueError("Binary NUL bytes rejected in HTML file.")
    try:
        return raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("File is not valid UTF-8 HTML.") from exc


def _ingest_single_file(
    crud: EntityCRUDService,
    existing_slugs: Set[str],
    filename: str,
    raw_bytes: bytes,
    options: Dict[str, Any],
) -> Dict[str, Any]:
    """Perform ingest single file."""
    safe_name = Path(str(filename or "")).name
    if Path(safe_name).suffix.lower() not in ALLOWED_HTML_EXTENSIONS:
        return {
            "filename": safe_name or "(unnamed)",
            "status": "skipped",
            "error": "Only .html and .htm files are supported."
        }
    try:
        raw_text = _decode_html_bytes(raw_bytes)
        extracted = extract_html_document(raw_text, safe_name)
        if not extracted["body_html"]:
            return {
                "filename": safe_name,
                "status": "skipped",
                "error": "No usable HTML body content remained after sanitization."
            }
        slug = _allocate_unique_slug(existing_slugs, extracted["title"])
        created = crud.create_record(
            "PageRecord",
            {
                "page_slug": slug,
                "page_title": extracted["title"],
                "page_type": options[FIELDS.PAGE_TYPE],
                "page_cat_uuid_fk": options["category_uuid"],
                "page_author_uuid_fk": options[FIELDS.AUTHOR_UUID],
                "page_featured_asset_fk": None,
                "page_og_asset_fk": None,
                "page_project_uuid_fk": None,
                "page_template_key": options["template_key"],
                "page_excerpt": extracted["excerpt"],
                "page_topical_links_json": "[]",
                "page_featured_diagram_fk": "",
                "page_status": options[FIELDS.PAGE_STATUS],
            },
            body_html=extracted["body_html"],
        )
        return {
            "filename": safe_name,
            "status": "imported",
            "record_uuid": created[FIELDS.RECORD_UUID],
            "title": extracted["title"],
            "slug": slug,
        }
    except (ValueError, OSError) as exc:
        return {"filename": safe_name or "(unnamed)", "status": "skipped", "error": str(exc)}


def _validate_html_batch_limits(file_list: List[Tuple[str, bytes]]) -> None:
    """Validate html batch limits."""
    if not file_list:
        raise ValueError("Please select at least one .html or .htm file to import.")
    if len(file_list) > _MAX_BATCH_FILES:
        raise ValueError(f"Batch exceeds maximum of {_MAX_BATCH_FILES} files.")
    total_bytes = sum(len(payload or b"") for _, payload in file_list)
    if total_bytes > _MAX_TOTAL_BYTES:
        raise ValueError(f"Batch exceeds {_MAX_TOTAL_BYTES // (1024 * 1024)} MiB total size limit.")


def _normalize_batch_import_options(
    category_uuid: Optional[str],
    author_uuid: Optional[str],
    page_type: str,
    page_status: str,
    template_key: str,
) -> Dict[str, Any]:
    """Normalize batch import options."""
    return {
        "category_uuid": (category_uuid or "").strip() or None,
        "author_uuid": (author_uuid or "").strip() or None,
        "page_type": page_type if page_type in ALLOWED_IMPORT_PAGE_TYPES else "page",
        "page_status": page_status if page_status in ALLOWED_IMPORT_STATUSES else "draft",
        "template_key": validate_template_name(template_key or "scaffold_content_page.html"),
    }


def batch_import_html_pages(
    paths: CMSPaths,
    files: Iterable[Tuple[str, bytes]],
    *,
    category_uuid: Optional[str] = None,
    author_uuid: Optional[str] = None,
    page_type: str = "page",
    page_status: str = "draft",
    template_key: str = "scaffold_content_page.html",
) -> Dict[str, Any]:
    """Ingest a batch of (filename, raw_bytes) HTML documents strictly into PageRecord."""
    file_list = list(files)
    _validate_html_batch_limits(file_list)
    options = _normalize_batch_import_options(category_uuid, author_uuid, page_type, page_status, template_key)
    norm_type = options[FIELDS.PAGE_TYPE]

    crud = EntityCRUDService(paths)
    results: List[Dict[str, Any]] = []
    with crud.db.write_lock():
        existing_slugs = {
            str(row.get(FIELDS.PAGE_SLUG) or "")
            for row in crud.list_records("PageRecord")
            if row.get(FIELDS.PAGE_TYPE) == norm_type
        }
        for filename, raw_bytes in file_list:
            results.append(_ingest_single_file(crud, existing_slugs, filename, raw_bytes, options))

    imported_count = sum(1 for item in results if item["status"] == "imported")
    failed_count = len(results) - imported_count
    return {
        "ok": imported_count > 0,
        "imported_count": imported_count,
        "failed_count": failed_count,
        "results": results,
    }

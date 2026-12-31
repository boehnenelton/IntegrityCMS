# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service: Unified Format 105 Entity CRUD & Two-Tier Content Body Sync.
Automatically sanitizes slugs, validates template keys, and sanitizes Markdown -> HTML.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

from src.infra.inf_time import normalize_pacific_timestamp, pacific_now_str, utc_now_iso
from typing import Any, Dict, List, Optional

import markdown

from src.domain.dom_security import (
    VALID_BULLETIN_STATUSES,
    VALID_DOC_STATUSES,
    VALID_PAGE_STATUSES,
    is_allowed_site_config_key,
    sanitize_html,
    sanitize_slug,
    validate_template_name,
)
from src.infra.inf_db_105 import DB105Gateway
from src.infra.inf_paths import CMSPaths, restore_bytes_or_unlink
from src.infra.inf_schema_fields import FIELDS

ENTITY_UUID_PK_FIELD = {
    "Category": "cat_uuid",
    "AuthorProfile": "author_uuid",
    "MediaAsset": "asset_uuid",
    "NavLink": "nav_uuid",
    "SocialLink": "social_uuid",
    "AdUnit": "ad_uuid",
    "PageRecord": "page_uuid",
    "DocumentRecord": "doc_uuid",
    "SpecificationMetadata": "spec_uuid",
    "ProjectShowcase": "project_uuid",
    "ExternalMedia": "extmedia_uuid",
    "MediaPlaylist": "playlist_uuid",
    "StandaloneApp": "app_uuid",
}


DEFAULT_EDITORIAL_CATEGORY_SLUG = "uncategorized"
DEFAULT_EDITORIAL_CATEGORY_NAME = "Uncategorized"


def ensure_default_editorial_category(db: DB105Gateway) -> Dict[str, Any]:
    """Ensure the canonical default 'Uncategorized' editorial Category record exists."""
    for row in db.load_records("Category"):
        if (
            (row.get(FIELDS.CAT_SLUG) or "").strip().lower() == DEFAULT_EDITORIAL_CATEGORY_SLUG
            and (row.get(FIELDS.CAT_ARCHETYPE_ID) or "editorial").strip().lower() == "editorial"
        ):
            return row
    res = db.add_record(
        "Category",
        {
            "cat_uuid": "",
            "cat_slug": DEFAULT_EDITORIAL_CATEGORY_SLUG,
            "cat_name": DEFAULT_EDITORIAL_CATEGORY_NAME,
            "cat_parent_uuid_fk": None,
            "cat_description": "Default category for unassigned editorial pages.",
            "cat_archetype_id": "editorial",
            "cat_order": 999,
            "cat_active": True,
        },
    )
    rec_uuid = res[FIELDS.RECORD_UUID]
    db.update_record("Category", rec_uuid, {"cat_uuid": rec_uuid})
    return db.get_record_by_uuid("Category", rec_uuid) or {
        "record_uuid": rec_uuid,
        "cat_slug": DEFAULT_EDITORIAL_CATEGORY_SLUG,
        "cat_name": DEFAULT_EDITORIAL_CATEGORY_NAME,
    }


def _github_heading_slugify(value: str, separator: str = "-") -> str:
    """Emit GitHub-compatible heading anchor IDs so Markdown TOC #anchor links resolve cleanly."""
    import re as _re

    cleaned = _re.sub(r"[^a-z0-9 _-]", "", str(value or "").lower()).strip()
    return _re.sub(r"\s", separator, cleaned)


def markdown_to_html(md_text: str) -> str:
    """Perform markdown to html with GitHub-compatible heading anchor IDs."""
    raw_html = markdown.markdown(
        md_text or "",
        extensions=["fenced_code", "tables", "toc"],
        extension_configs={"toc": {"slugify": _github_heading_slugify}},
    )
    return sanitize_html(raw_html)


def _normalize_payload(fields: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize payload."""
    payload = dict(fields)
    for field_key in list(payload.keys()):
        if field_key.endswith("_slug") and payload[field_key] is not None:
            payload[field_key] = sanitize_slug(payload[field_key])
    if payload.get(FIELDS.PAGE_TEMPLATE_KEY):
        payload[FIELDS.PAGE_TEMPLATE_KEY] = validate_template_name(str(payload[FIELDS.PAGE_TEMPLATE_KEY]))
    status_rules = (
        ("page_status", VALID_PAGE_STATUSES),
        ("doc_status", VALID_DOC_STATUSES),
        ("bulletin_status", VALID_BULLETIN_STATUSES),
    )
    for field_name, allowed_set in status_rules:
        if field_name in payload and payload[field_name] is not None:
            norm_status = str(payload[field_name]).strip().lower()
            if norm_status and norm_status not in allowed_set:
                raise ValueError(f"Invalid {field_name}: {payload[field_name]!r}")
            if norm_status:
                payload[field_name] = norm_status
    return payload


class EntityCRUDService:
    """Typed Format 105 CRUD service backed by MFDB v1.40."""

    def __init__(self, paths: CMSPaths) -> None:
        """Initialize EntityCRUDService."""
        self.paths = paths
        self.db = DB105Gateway(paths)

    def list_records(self, entity_name: str) -> List[Dict[str, Any]]:
        """List records."""
        return self.db.load_records(entity_name)

    def get_record(self, entity_name: str, record_uuid: str) -> Optional[Dict[str, Any]]:
        """Return record."""
        return self.db.get_record_by_uuid(entity_name, record_uuid)

    def ensure_default_editorial_category(self) -> Dict[str, Any]:
        """Ensure default editorial category."""
        return ensure_default_editorial_category(self.db)

    def create_record(
        self,
        entity_name: str,
        fields: Dict[str, Any],
        body_markdown: Optional[str] = None,
        body_html: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create record."""
        now_iso = utc_now_iso()
        payload = _normalize_payload(fields)

        for ts_key in (
            "doc_created_at",
            "project_created_at",
            "extmedia_created_at",
            "playlist_created_at",
            "app_created_at",
            "asset_uploaded_at",
            "sys_updated_at",
        ):
            if ts_key in payload and not payload[ts_key]:
                payload[ts_key] = now_iso

        if entity_name == "PageRecord":
            if not payload.get(FIELDS.PAGE_STATUS):
                payload[FIELDS.PAGE_STATUS] = "draft"
            payload[FIELDS.PAGE_CREATED_AT] = normalize_pacific_timestamp(
                payload.get(FIELDS.PAGE_CREATED_AT), fallback_now=True
            )
            if payload.get(FIELDS.PAGE_UPDATED_AT):
                payload[FIELDS.PAGE_UPDATED_AT] = normalize_pacific_timestamp(
                    payload.get(FIELDS.PAGE_UPDATED_AT), fallback_now=True
                )
            else:
                payload[FIELDS.PAGE_UPDATED_AT] = payload[FIELDS.PAGE_CREATED_AT]

        with self.db.write_lock():
            if entity_name == "PageRecord" and not payload.get(FIELDS.PAGE_CAT_UUID_FK):
                default_cat = self.ensure_default_editorial_category()
                payload[FIELDS.PAGE_CAT_UUID_FK] = default_cat[FIELDS.RECORD_UUID]
            res = self.db.add_record(entity_name, payload)
            rec_uuid = res[FIELDS.RECORD_UUID]

            pk_field = ENTITY_UUID_PK_FIELD.get(entity_name)
            if pk_field and not payload.get(pk_field):
                self.db.update_record(entity_name, rec_uuid, {pk_field: rec_uuid})

            if body_markdown is not None or body_html is not None:
                md_val = body_markdown or ""
                html_val = sanitize_html(body_html) if body_html is not None else markdown_to_html(md_val)
                try:
                    self.db.write_content_body(rec_uuid, md_val, html_val)
                except OSError:
                    self.db.delete_record(entity_name, rec_uuid)
                    raise

            return self.db.get_record_by_uuid(entity_name, rec_uuid) or {"record_uuid": rec_uuid}

    def update_record(
        self,
        entity_name: str,
        record_uuid: str,
        updates: Dict[str, Any],
        body_markdown: Optional[str] = None,
        body_html: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Update record."""
        payload = _normalize_payload(updates)
        if entity_name == "PageRecord":
            if "page_created_at" in payload:
                normalized_created = normalize_pacific_timestamp(
                    payload.get(FIELDS.PAGE_CREATED_AT),
                    fallback_now=False
                )
                if normalized_created:
                    payload[FIELDS.PAGE_CREATED_AT] = normalized_created
                else:
                    payload.pop(FIELDS.PAGE_CREATED_AT, None)
            payload[FIELDS.PAGE_UPDATED_AT] = pacific_now_str()
        with self.db.write_lock():
            if entity_name == "PageRecord" and "page_cat_uuid_fk" in payload and not payload[FIELDS.PAGE_CAT_UUID_FK]:
                default_cat = self.ensure_default_editorial_category()
                payload[FIELDS.PAGE_CAT_UUID_FK] = default_cat[FIELDS.RECORD_UUID]
            body_written = False
            body_path = None
            prior_body_bytes = None
            if body_markdown is not None or body_html is not None:
                md_val = body_markdown or ""
                html_val = sanitize_html(body_html) if body_html is not None else markdown_to_html(md_val)
                body_path = self.db._body_file_path(record_uuid)
                prior_body_bytes = body_path.read_bytes() if body_path.is_file() else None
                self.db.write_content_body(record_uuid, md_val, html_val)
                body_written = True

            if payload:
                self._update_with_body_rollback(
                    entity_name, record_uuid, payload, body_path if body_written else None, prior_body_bytes
                )

            return self.db.get_record_by_uuid(entity_name, record_uuid) or {"record_uuid": record_uuid}


    def _update_with_body_rollback(
        self,
        entity_name: str,
        record_uuid: str,
        payload: Dict[str, Any],
        body_path: Optional[Path],
        prior_body_bytes: Optional[bytes],
    ) -> None:
        """Update DB record and restore prior body file if the DB write fails."""
        try:
            self.db.update_record(entity_name, record_uuid, payload)
        except Exception:
            if body_path is not None:
                restore_bytes_or_unlink(body_path, prior_body_bytes)
            raise

    def delete_record(self, entity_name: str, record_uuid: str) -> Dict[str, Any]:
        """Delete record."""
        with self.db.write_lock():
            result = self.db.delete_record(entity_name, record_uuid)
            self.db.delete_content_body(record_uuid)
            return result

    def read_body(self, record_uuid: str) -> Dict[str, str]:
        """Read body."""
        return self.db.read_content_body(record_uuid)

    def get_site_config_map(self) -> Dict[str, str]:
        """Return site config map."""
        return self.db.get_site_config_map()

    def set_site_config(self, key: str, value: str, group: str = "general") -> None:
        """Set site config."""
        self.set_site_configs({key: value}, group=group)

    def set_site_configs(self, updates: Dict[str, Any], group: str = "general") -> None:
        """Set site configs."""
        if not updates:
            return
        disallowed = sorted(cfg_key for cfg_key in updates if not is_allowed_site_config_key(cfg_key))
        if disallowed:
            raise ValueError(f"Disallowed SiteConfig key(s): {disallowed}")
        now_iso = utc_now_iso()
        with self.db.write_lock():
            existing_by_key = {
                row.get(FIELDS.SYS_KEY): row[FIELDS.RECORD_UUID]
                for row in self.db.load_records("SiteConfig")
                if row.get(FIELDS.SYS_KEY)
            }
            for cfg_key, cfg_val in updates.items():
                existing_uuid = existing_by_key.get(cfg_key)
                if existing_uuid:
                    self.db.update_record(
                        "SiteConfig",
                        existing_uuid,
                        {"sys_value": str(cfg_val), "sys_updated_at": now_iso},
                    )
                else:
                    created = self.db.add_record(
                        "SiteConfig",
                        {"sys_key": cfg_key, "sys_value": str(cfg_val), "sys_group": group, "sys_updated_at": now_iso},
                    )
                    existing_by_key[cfg_key] = created[FIELDS.RECORD_UUID]

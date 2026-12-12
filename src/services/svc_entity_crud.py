"""
Tier 4 Service: Unified Format 105 Entity CRUD & Two-Tier Content Body Sync.
Automatically sanitizes slugs, validates template keys, and sanitizes Markdown -> HTML.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import markdown

from src.domain.dom_security import sanitize_html, sanitize_slug, validate_template_name
from src.infra.inf_db_105 import DB105Gateway
from src.infra.inf_paths import CMSPaths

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


def slugify(text: str) -> str:
    return sanitize_slug(text)


def markdown_to_html(md_text: str) -> str:
    raw_html = markdown.markdown(md_text or "", extensions=["fenced_code", "tables"])
    return sanitize_html(raw_html)


def _normalize_payload(fields: Dict[str, Any]) -> Dict[str, Any]:
    payload = dict(fields)
    for field_key in list(payload.keys()):
        if field_key.endswith("_slug") and payload[field_key] is not None:
            payload[field_key] = sanitize_slug(payload[field_key])
    if payload.get("page_template_key"):
        payload["page_template_key"] = validate_template_name(str(payload["page_template_key"]))
    return payload


class EntityCRUDService:
    """Typed Format 105 CRUD service backed by MFDB v1.40."""

    def __init__(self, paths: CMSPaths) -> None:
        self.paths = paths
        self.db = DB105Gateway(paths)

    def list_records(self, entity_name: str) -> List[Dict[str, Any]]:
        return self.db.load_records(entity_name)

    def get_record(self, entity_name: str, record_uuid: str) -> Optional[Dict[str, Any]]:
        return self.db.get_record_by_uuid(entity_name, record_uuid)

    def create_record(
        self,
        entity_name: str,
        fields: Dict[str, Any],
        body_markdown: Optional[str] = None,
        body_html: Optional[str] = None,
    ) -> Dict[str, Any]:
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        payload = _normalize_payload(fields)

        for ts_key in (
            "page_created_at",
            "page_updated_at",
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

        with self.db.write_lock():
            res = self.db.add_record(entity_name, payload)
            rec_uuid = res["record_uuid"]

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
        payload = _normalize_payload(updates)
        if entity_name == "PageRecord":
            payload["page_updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self.db.write_lock():
            if payload:
                self.db.update_record(entity_name, record_uuid, payload)

            if body_markdown is not None or body_html is not None:
                md_val = body_markdown or ""
                html_val = sanitize_html(body_html) if body_html is not None else markdown_to_html(md_val)
                self.db.write_content_body(record_uuid, md_val, html_val)

            return self.db.get_record_by_uuid(entity_name, record_uuid) or {"record_uuid": record_uuid}

    def delete_record(self, entity_name: str, record_uuid: str) -> Dict[str, Any]:
        with self.db.write_lock():
            result = self.db.delete_record(entity_name, record_uuid)
            self.db.delete_content_body(record_uuid)
            return result

    def read_body(self, record_uuid: str) -> Dict[str, str]:
        return self.db.read_content_body(record_uuid)

    def get_site_config_map(self) -> Dict[str, str]:
        return self.db.get_site_config_map()

    def set_site_config(self, key: str, value: str, group: str = "general") -> None:
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for row in self.db.load_records("SiteConfig"):
            if row.get("sys_key") == key:
                self.db.update_record("SiteConfig", row["record_uuid"], {"sys_value": str(value), "sys_updated_at": now_iso})
                return
        self.db.add_record(
            "SiteConfig",
            {"sys_key": key, "sys_value": str(value), "sys_group": group, "sys_updated_at": now_iso},
        )

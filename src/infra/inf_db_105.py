"""
Tier 2 Infrastructure: MFDB v1.40 & Format 105 Persistence Wrapper.
Wraps Lib_PY/Core with ResilientPIDLock, atomic writes, FK enforcement,
shared Format 105 row unpacking, SiteConfig map lookup, and two-tier content_bodies.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import hashlib
import threading
import json
from contextlib import contextmanager
from src.infra.inf_time import utc_now_iso
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from src.lib import ensure_libraries_105

ensure_libraries_105()
from lib_bejson_IntegrityCMS_mtv_core import bejson_105_mint_uuid
from lib_bejson_Core_bejson_core import (
    ResilientPIDLock,
    bejson_core_atomic_write,
    bejson_core_get_field_map,
    bejson_core_transaction,
)
from lib_bejson_Core_mfdb_core import (
    MFDBCoreError,
    mfdb_core_add_entity_record_105,
    mfdb_core_create_database,
    mfdb_core_create_entity_file,
    mfdb_core_deep_verify,
    mfdb_core_delete_entity_record_105,
    mfdb_core_enable_ref_integrity,
    mfdb_core_get_entity_doc,
    mfdb_core_join,
    mfdb_core_load_manifest,
    mfdb_core_update_entity_record_batch_105,
)

from src.infra.inf_paths import CMSPaths

BODY_FIELD_UUIDS = {
    "body_record_uuid": "c105a000-0000-4000-8000-000000000001",
    "body_markdown": "c105a000-0000-4000-8000-000000000002",
    "body_html": "c105a000-0000-4000-8000-000000000003",
    "body_checksum_sha256": "c105a000-0000-4000-8000-000000000004",
    "body_updated_at": "c105a000-0000-4000-8000-000000000005",
}


def unpack_105_records(bejson_doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Hydrate all rows of a Format 105/105a BEJSON document into dicts including record_uuid."""
    field_map = bejson_core_get_field_map(bejson_doc)
    records: List[Dict[str, Any]] = []
    for row in bejson_doc.get("Values", []):
        record: Dict[str, Any] = {"record_uuid": row[0]}
        for field_name, col_idx in field_map.items():
            if col_idx < len(row):
                record[field_name] = row[col_idx]
        records.append(record)
    return records


class DB105Gateway:
    """Thread/process-safe Format 105 MFDB v1.40 gateway backed by libraries_105."""

    def __init__(self, paths: CMSPaths, lock_timeout_seconds: int = 10) -> None:
        self.paths = paths
        self.lock_timeout_seconds = lock_timeout_seconds
        self._lock_state = threading.local()

    @property
    def _manifest_str(self) -> str:
        return str(self.paths.manifest_path)

    @contextmanager
    def write_lock(self) -> Iterator[None]:
        depth = getattr(self._lock_state, "depth", 0)
        if depth > 0:
            self._lock_state.depth = depth + 1
            try:
                yield
            finally:
                self._lock_state.depth = depth
            return
        self.paths.tmp_dir.mkdir(parents=True, exist_ok=True)
        lock = ResilientPIDLock(self.paths.db_lock_path, timeout_seconds=self.lock_timeout_seconds)
        with lock:
            self._lock_state.depth = 1
            try:
                yield
            finally:
                self._lock_state.depth = 0

    def create_database(
        self,
        entities: List[Dict[str, Any]],
        db_name: str = "site_master",
        db_description: str = "IntegrityCMS Integrity Era Master Database",
        schema_version: str = "1.0.0",
        author: str = "Elton Boehnen",
    ) -> str:
        self.paths.ensure_runtime_dirs()
        with self.write_lock():
            manifest = mfdb_core_create_database(
                root_dir=str(self.paths.site_master_dir),
                db_name=db_name,
                entities=entities,
                db_description=db_description,
                schema_version=schema_version,
                author=author,
                mfdb_version="1.40",
            )
            for entity_spec in entities:
                self._apply_explicit_field_uuids(entity_spec["name"], entity_spec.get("fields", []))
            mfdb_core_enable_ref_integrity(manifest)
            return manifest

    def _resolve_entity_file_path(self, entity_name: str) -> Path:
        default_file = self.paths.site_master_dir / f"data/{entity_name.lower()}.105.bejson"
        if default_file.exists():
            return default_file
        for entry in mfdb_core_load_manifest(self._manifest_str):
            if isinstance(entry, dict) and entry.get("entity_name") == entity_name:
                return self.paths.site_master_dir / entry["file_path"]
        return default_file

    def _apply_explicit_field_uuids(self, entity_name: str, fields: List[Dict[str, Any]]) -> None:
        desired_uuids = {field["name"]: field["field_uuid"] for field in fields if field.get("field_uuid")}
        if not desired_uuids:
            return
        entity_doc = mfdb_core_get_entity_doc(self._manifest_str, entity_name)
        changed = False
        for field_def in entity_doc.get("Fields", []):
            expected_uuid = desired_uuids.get(field_def.get("name"))
            if expected_uuid and field_def.get("field_uuid") != expected_uuid:
                field_def["field_uuid"] = expected_uuid
                changed = True
        if changed:
            entity_file = self._resolve_entity_file_path(entity_name)
            with bejson_core_transaction(entity_doc):
                bejson_core_atomic_write(str(entity_file), entity_doc)

    def add_entity_table(
        self,
        entity_name: str,
        fields: List[Dict[str, Any]],
        description: str = "",
        primary_key: str = "",
        schema_version: str = "1.0",
    ) -> str:
        with self.write_lock():
            entity_path = mfdb_core_create_entity_file(
                manifest_path=self._manifest_str,
                entity_name=entity_name,
                fields=fields,
                description=description,
                primary_key=primary_key,
                schema_version=schema_version,
                file_path_rel=f"data/{entity_name.lower()}.105.bejson",
                format_version="105",
            )
            self._apply_explicit_field_uuids(entity_name, fields)
            return entity_path

    def sync_entity_schema(self, entity_name: str, expected_fields: List[Dict[str, Any]]) -> bool:
        """Append any missing canonical fields to an existing Format 105 table (C-01)."""
        with self.write_lock():
            entity_doc = mfdb_core_get_entity_doc(self._manifest_str, entity_name)
            live_fields = entity_doc.get("Fields", [])
            live_by_name = {field_def["name"]: field_def for field_def in live_fields}
            added_count = 0
            changed = False
            for spec in expected_fields:
                spec_name = spec["name"]
                if spec_name not in live_by_name:
                    new_field = {"name": spec_name, "type": spec.get("type", "string")}
                    if spec.get("field_uuid"):
                        new_field["field_uuid"] = spec["field_uuid"]
                    if spec.get("fk_target_entity"):
                        new_field["fk_target_entity"] = spec["fk_target_entity"]
                    if spec.get("fk_on_delete"):
                        new_field["fk_on_delete"] = spec["fk_on_delete"]
                    live_fields.append(new_field)
                    added_count += 1
                    changed = True
                elif spec.get("field_uuid") and live_by_name[spec_name].get("field_uuid") != spec["field_uuid"]:
                    live_by_name[spec_name]["field_uuid"] = spec["field_uuid"]
                    changed = True
            if added_count > 0:
                for row in entity_doc.get("Values", []):
                    row.extend([None] * added_count)
            if changed:
                entity_file = self._resolve_entity_file_path(entity_name)
                with bejson_core_transaction(entity_doc):
                    bejson_core_atomic_write(str(entity_file), entity_doc)
            return changed

    def deep_verify(self) -> List[Dict[str, Any]]:
        if not self.paths.manifest_path.exists():
            return [{"code": "E_MANIFEST_MISSING", "message": "site_master manifest does not exist"}]
        return mfdb_core_deep_verify(self._manifest_str)

    @staticmethod
    def normalize_manifest_entries(manifest_raw: Any) -> List[Dict[str, Any]]:
        """Normalize raw manifest payloads (dict-rows, list-rows, or {'Values': [...]}) into entity dicts."""
        raw_entries = manifest_raw if isinstance(manifest_raw, list) else (manifest_raw or {}).get("Values", [])
        normalized: List[Dict[str, Any]] = []
        for entry in raw_entries:
            if isinstance(entry, dict) and entry.get("entity_name"):
                normalized.append(dict(entry))
            elif isinstance(entry, (list, tuple)) and entry and entry[0]:
                name = str(entry[0])
                normalized.append(
                    {
                        "entity_name": name,
                        "file_path": str(entry[1]) if len(entry) > 1 and entry[1] else f"data/{name.lower()}.105.bejson",
                        "description": str(entry[2] or "") if len(entry) > 2 else "",
                        "schema_version": str(entry[4] or "1.0") if len(entry) > 4 else "1.0",
                        "primary_key": str(entry[5] or "") if len(entry) > 5 else "",
                    }
                )
        return normalized

    def load_manifest(self) -> List[Dict[str, Any]]:
        return self.normalize_manifest_entries(mfdb_core_load_manifest(self._manifest_str))

    def get_entity_doc(self, entity_name: str) -> Dict[str, Any]:
        return mfdb_core_get_entity_doc(self._manifest_str, entity_name)

    def load_records(self, entity_name: str) -> List[Dict[str, Any]]:
        return unpack_105_records(mfdb_core_get_entity_doc(self._manifest_str, entity_name))

    def get_site_config_map(self) -> Dict[str, str]:
        return {row["sys_key"]: str(row.get("sys_value") or "") for row in self.load_records("SiteConfig")}

    def get_record_by_uuid(self, entity_name: str, record_uuid: str) -> Optional[Dict[str, Any]]:
        for record in self.load_records(entity_name):
            if record.get("record_uuid") == record_uuid:
                return record
        return None

    def join(
        self,
        from_entity: str,
        to_entity: str,
        from_fk: str,
        to_pk: str = "record_uuid",
    ) -> List[Dict[str, Any]]:
        return mfdb_core_join(self._manifest_str, from_entity, to_entity, from_fk, to_pk)

    @staticmethod
    def _validate_known_fields(entity_name: str, entity_doc: Dict[str, Any], payload: Dict[str, Any]) -> None:
        known = {field_def["name"] for field_def in entity_doc.get("Fields", [])}
        unknown = sorted(key for key in payload if key != "record_uuid" and key not in known)
        if unknown:
            raise ValueError(f"Unknown field(s) for {entity_name}: {unknown}")

    def add_record(self, entity_name: str, field_values: Dict[str, Any], sync_count: bool = True) -> Dict[str, Any]:
        with self.write_lock():
            entity_doc = mfdb_core_get_entity_doc(self._manifest_str, entity_name)
            self._validate_known_fields(entity_name, entity_doc, field_values)
            ordered_values = [field_values.get(field_def["name"]) for field_def in entity_doc.get("Fields", [])]
            updated_doc = mfdb_core_add_entity_record_105(
                self._manifest_str,
                entity_name,
                ordered_values,
                sync_count=sync_count,
            )
            if isinstance(updated_doc, dict) and "record_uuid" in updated_doc:
                return updated_doc
            values = updated_doc.get("Values", []) if isinstance(updated_doc, dict) else []
            new_uuid = values[-1][0] if values else ""
            return {"record_uuid": new_uuid, "doc": updated_doc}

    def update_record(self, entity_name: str, record_uuid: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        pending_updates = [field_name for field_name in updates if field_name != "record_uuid"]
        if not pending_updates:
            return {"record_uuid": record_uuid, "updated": []}
        with self.write_lock():
            entity_doc = mfdb_core_get_entity_doc(self._manifest_str, entity_name)
            self._validate_known_fields(entity_name, entity_doc, updates)
            mfdb_core_update_entity_record_batch_105(
                self._manifest_str,
                entity_name,
                record_uuid,
                updates,
            )
        return {"record_uuid": record_uuid, "updated": pending_updates}

    def delete_record(self, entity_name: str, record_uuid: str, sync_count: bool = True) -> Dict[str, Any]:
        with self.write_lock():
            return mfdb_core_delete_entity_record_105(
                self._manifest_str,
                entity_name,
                record_uuid,
                sync_count=sync_count,
            )

    def _body_file_path(self, record_uuid: str) -> Path:
        return self.paths.resolve_confined(f"{record_uuid}.105a.bejson", self.paths.content_bodies_dir)

    @staticmethod
    def compute_body_checksum(body_markdown: str, body_html: str) -> str:
        payload = f"{body_markdown}\n---\n{body_html}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def write_content_body(self, record_uuid: str, body_markdown: str = "", body_html: str = "") -> Dict[str, Any]:
        self.paths.content_bodies_dir.mkdir(parents=True, exist_ok=True)
        target = self._body_file_path(record_uuid)
        checksum = self.compute_body_checksum(body_markdown, body_html)
        now_iso = utc_now_iso()

        body_doc = {
            "Format": "BEJSON",
            "Format_Version": "105a",
            "Format_Creator": "Elton Boehnen",
            "Records_Type": ["ContentBody"],
            "Schema_Version": "1.0.0",
            "Fields": [
                {"name": "body_record_uuid", "type": "string", "field_uuid": BODY_FIELD_UUIDS["body_record_uuid"]},
                {"name": "body_markdown", "type": "string", "field_uuid": BODY_FIELD_UUIDS["body_markdown"]},
                {"name": "body_html", "type": "string", "field_uuid": BODY_FIELD_UUIDS["body_html"]},
                {"name": "body_checksum_sha256", "type": "string", "field_uuid": BODY_FIELD_UUIDS["body_checksum_sha256"]},
                {"name": "body_updated_at", "type": "string", "field_uuid": BODY_FIELD_UUIDS["body_updated_at"]},
            ],
            "Values": [
                [bejson_105_mint_uuid(), record_uuid, body_markdown, body_html, checksum, now_iso]
            ],
        }
        with self.write_lock():
            with bejson_core_transaction(body_doc):
                bejson_core_atomic_write(str(target), body_doc)

        return {
            "body_record_uuid": record_uuid,
            "body_markdown": body_markdown,
            "body_html": body_html,
            "body_checksum_sha256": checksum,
            "body_updated_at": now_iso,
        }

    def read_content_body(self, record_uuid: str) -> Dict[str, str]:
        empty_body = {
            "body_record_uuid": record_uuid,
            "body_markdown": "",
            "body_html": "",
            "body_checksum_sha256": "",
            "body_updated_at": "",
        }
        target = self._body_file_path(record_uuid)
        if not target.exists():
            return empty_body
        body_doc = json.loads(target.read_text(encoding="utf-8"))
        records = unpack_105_records(body_doc)
        if not records:
            return empty_body
        row = records[0]
        return {
            "body_record_uuid": row.get("body_record_uuid") or record_uuid,
            "body_markdown": row.get("body_markdown") or "",
            "body_html": row.get("body_html") or "",
            "body_checksum_sha256": row.get("body_checksum_sha256") or "",
            "body_updated_at": row.get("body_updated_at") or "",
        }

    def delete_content_body(self, record_uuid: str) -> bool:
        target = self._body_file_path(record_uuid)
        if target.exists():
            with self.write_lock():
                target.unlink(missing_ok=True)
            return True
        return False


__all__ = ["DB105Gateway", "MFDBCoreError", "unpack_105_records"]

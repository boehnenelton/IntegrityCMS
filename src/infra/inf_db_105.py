# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 2 Infrastructure: MFDB v1.40 & Format 105 Persistence Wrapper.
Wraps Lib_PY/Core with ResilientPIDLock, atomic writes, FK enforcement,
shared Format 105 row unpacking, SiteConfig map lookup, and two-tier content_bodies.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import hashlib
import logging
import threading
import json
from src.infra.inf_schema_fields import FIELDS
try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX platforms
    fcntl = None  # type: ignore[assignment]
from collections import OrderedDict
from contextlib import contextmanager
from src.infra.inf_time import utc_now_iso
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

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


_THREAD_LOCK_DEPTHS = threading.local()
LOGGER = logging.getLogger(__name__)
_CACHE_LOCK = threading.Lock()
_MAX_ENTITY_CACHE_ENTRIES = 128
_MAX_VERIFY_CACHE_ENTRIES = 32
_ENTITY_READ_CACHE: (
    "OrderedDict[Tuple[str, str], Tuple[Tuple[int, int], List[Dict[str, Any]], Dict[str, Dict[str, Any]]]]"
) = OrderedDict()
_VERIFY_CACHE: "OrderedDict[str, Tuple[Tuple[Tuple[str, int, int], ...], List[Dict[str, Any]]]]" = OrderedDict()


def clear_db_caches(manifest_path: Optional[Path] = None) -> None:
    """Evict cached entity tables and verify results (globally or for one manifest path)."""
    with _CACHE_LOCK:
        if manifest_path is None:
            _ENTITY_READ_CACHE.clear()
            _VERIFY_CACHE.clear()
            return
        manifest_key = str(manifest_path.resolve())
        _VERIFY_CACHE.pop(manifest_key, None)
        stale_keys = [key for key in _ENTITY_READ_CACHE if key[0] == manifest_key]
        for key in stale_keys:
            _ENTITY_READ_CACHE.pop(key, None)


class DB105Gateway:
    """Thread/process-safe Format 105 MFDB v1.40 gateway backed by libraries_105."""

    def __init__(self, paths: CMSPaths, lock_timeout_seconds: int = 10) -> None:
        """Initialize DB105Gateway."""
        self.paths = paths
        self.lock_timeout_seconds = lock_timeout_seconds

    @property
    def _manifest_str(self) -> str:
        """Return the manifest str property value."""
        return str(self.paths.manifest_path)

    def _invalidate_cache(self, entity_name: Optional[str] = None) -> None:
        """Perform invalidate cache on DB105Gateway."""
        manifest_key = str(self.paths.manifest_path.resolve())
        with _CACHE_LOCK:
            _VERIFY_CACHE.pop(manifest_key, None)
            if entity_name is None:
                stale_keys = [key for key in _ENTITY_READ_CACHE if key[0] == manifest_key]
                for key in stale_keys:
                    _ENTITY_READ_CACHE.pop(key, None)
            else:
                _ENTITY_READ_CACHE.pop((manifest_key, entity_name), None)

    @contextmanager
    def write_lock(self) -> Iterator[None]:
        """Write lock."""
        depths: Optional[Dict[str, int]] = getattr(_THREAD_LOCK_DEPTHS, "by_path", None)
        if depths is None:
            depths = {}
            _THREAD_LOCK_DEPTHS.by_path = depths
        lock_key = str(self.paths.db_lock_path.resolve())
        depth = depths.get(lock_key, 0)
        if depth > 0:
            depths[lock_key] = depth + 1
            try:
                yield
            finally:
                depths[lock_key] = depth
            return
        self.paths.tmp_dir.mkdir(parents=True, exist_ok=True)
        flock_handle = None
        if fcntl is not None:
            flock_path = self.paths.db_lock_path.with_suffix(".flock")
            flock_handle = flock_path.open("a+", encoding="utf-8")
            try:
                fcntl.flock(flock_handle.fileno(), fcntl.LOCK_EX)
            except OSError as flock_exc:
                flock_handle.close()
                flock_handle = None
                if flock_exc.errno not in (38, 95, 22):
                    raise
        try:
            lock = ResilientPIDLock(self.paths.db_lock_path, timeout_seconds=self.lock_timeout_seconds)
            with lock:
                depths[lock_key] = 1
                try:
                    yield
                finally:
                    depths.pop(lock_key, None)
        finally:
            if flock_handle is not None:
                try:
                    fcntl.flock(flock_handle.fileno(), fcntl.LOCK_UN)
                except OSError as unlock_exc:
                    logging.getLogger(__name__).debug("Advisory flock unlock skipped: %s", unlock_exc)
                finally:
                    flock_handle.close()

    def create_database(
        self,
        entities: List[Dict[str, Any]],
        db_name: str = "site_master",
        db_description: str = "IntegrityCMS Integrity Era Master Database",
        schema_version: str = "1.0.0",
        author: str = "Elton Boehnen",
    ) -> str:
        """Create database."""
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

    def list_entity_names(self) -> List[str]:
        """Return all registered MFDB entity table names from the active manifest."""
        if not self.paths.manifest_path.exists():
            return []
        names: List[str] = []
        for entry in mfdb_core_load_manifest(self._manifest_str):
            if isinstance(entry, dict) and entry.get("entity_name"):
                names.append(str(entry["entity_name"]))
        return names

    def _resolve_entity_file_path(self, entity_name: str) -> Path:
        """Resolve entity file path."""
        default_file = self.paths.site_master_dir / f"data/{entity_name.lower()}.105.bejson"
        if default_file.exists():
            return default_file
        for entry in mfdb_core_load_manifest(self._manifest_str):
            if isinstance(entry, dict) and entry.get("entity_name") == entity_name:
                return self.paths.site_master_dir / entry["file_path"]
        return default_file

    def _apply_explicit_field_uuids(self, entity_name: str, fields: List[Dict[str, Any]]) -> None:
        """Apply explicit field uuids."""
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
        """Perform add entity table on DB105Gateway."""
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

    @staticmethod
    def _build_field_definition(spec: Dict[str, Any]) -> Dict[str, Any]:
        """Build field definition."""
        new_field = {"name": spec["name"], "type": spec.get("type", "string")}
        for opt_key in ("field_uuid", "fk_target_entity", "fk_on_delete"):
            if spec.get(opt_key):
                new_field[opt_key] = spec[opt_key]
        return new_field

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
                    live_fields.append(self._build_field_definition(spec))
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
                self._invalidate_cache(entity_name)
            return changed

    def deep_verify(self) -> List[Dict[str, Any]]:
        """Perform deep verify on DB105Gateway."""
        if not self.paths.manifest_path.exists():
            return [{"code": "E_MANIFEST_MISSING", "message": "site_master manifest does not exist"}]
        return mfdb_core_deep_verify(self._manifest_str)

    def _site_master_mtime_sig(self) -> Tuple[Tuple[str, int, int], ...]:
        """Perform site master mtime sig on DB105Gateway."""
        entries: List[Tuple[str, int, int]] = []
        manifest_path = self.paths.manifest_path
        if manifest_path.exists():
            manifest_stat = manifest_path.stat()
            entries.append((manifest_path.name, manifest_stat.st_mtime_ns, manifest_stat.st_size))
        data_dir = self.paths.site_master_data_dir
        if data_dir.is_dir():
            stat_failures: List[str] = []
            for bejson_file in sorted(data_dir.glob("*.bejson")):
                try:
                    file_stat = bejson_file.stat()
                    entries.append((bejson_file.name, file_stat.st_mtime_ns, file_stat.st_size))
                except OSError as exc:
                    stat_failures.append(f"{bejson_file.name} ({type(exc).__name__})")
                    entries.append((bejson_file.name, -1, -1))
            if stat_failures:
                LOGGER.warning(
                    "Failed to stat %d BEJSON entity file(s): %s",
                    len(stat_failures),
                    ", ".join(stat_failures[:5]),
                )
        return tuple(entries)

    def deep_verify_cached(self) -> List[Dict[str, Any]]:
        """Perform deep verify cached on DB105Gateway."""
        if not self.paths.manifest_path.exists():
            return [{"code": "E_MANIFEST_MISSING", "message": "site_master manifest does not exist"}]
        manifest_key = str(self.paths.manifest_path.resolve())
        sig = self._site_master_mtime_sig()
        with _CACHE_LOCK:
            cached = _VERIFY_CACHE.get(manifest_key)
            if cached is not None and cached[0] == sig:
                _VERIFY_CACHE.move_to_end(manifest_key)
                return list(cached[1])
        errors = mfdb_core_deep_verify(self._manifest_str)
        with _CACHE_LOCK:
            _VERIFY_CACHE[manifest_key] = (sig, list(errors))
            _VERIFY_CACHE.move_to_end(manifest_key)
            while len(_VERIFY_CACHE) > _MAX_VERIFY_CACHE_ENTRIES:
                _VERIFY_CACHE.popitem(last=False)
        return errors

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
                        "file_path": str(entry[1]) if len(entry) > 1
                            and entry[1] else f"data/{name.lower()}.105.bejson",
                        "description": str(entry[2] or "") if len(entry) > 2 else "",
                        "schema_version": str(entry[4] or "1.0") if len(entry) > 4 else "1.0",
                        "primary_key": str(entry[5] or "") if len(entry) > 5 else "",
                    }
                )
        return normalized

    def load_manifest(self) -> List[Dict[str, Any]]:
        """Load manifest."""
        return self.normalize_manifest_entries(mfdb_core_load_manifest(self._manifest_str))

    def get_entity_doc(self, entity_name: str) -> Dict[str, Any]:
        """Return entity doc."""
        return mfdb_core_get_entity_doc(self._manifest_str, entity_name)

    def _load_records_cached(self, entity_name: str) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
        """Load records cached."""
        manifest_key = str(self.paths.manifest_path.resolve())
        cache_key = (manifest_key, entity_name)
        entity_file = self.paths.site_master_data_dir / f"{entity_name.lower()}.105.bejson"
        file_sig: Optional[Tuple[int, int]] = None
        if entity_file.is_file():
            try:
                file_stat = entity_file.stat()
                file_sig = (file_stat.st_mtime_ns, file_stat.st_size)
            except OSError as exc:
                LOGGER.warning(
                    "Unable to stat entity file %s for cache key (%s); bypassing cache.",
                    entity_file.name,
                    exc
                )
                file_sig = None
        if file_sig is not None:
            with _CACHE_LOCK:
                cached = _ENTITY_READ_CACHE.get(cache_key)
                if cached is not None and cached[0] == file_sig:
                    _ENTITY_READ_CACHE.move_to_end(cache_key)
                    return cached[1], cached[2]
        rows = unpack_105_records(mfdb_core_get_entity_doc(self._manifest_str, entity_name))
        by_uuid = {row[FIELDS.RECORD_UUID]: row for row in rows if row.get(FIELDS.RECORD_UUID)}
        if file_sig is not None:
            with _CACHE_LOCK:
                _ENTITY_READ_CACHE[cache_key] = (file_sig, rows, by_uuid)
                _ENTITY_READ_CACHE.move_to_end(cache_key)
                while len(_ENTITY_READ_CACHE) > _MAX_ENTITY_CACHE_ENTRIES:
                    _ENTITY_READ_CACHE.popitem(last=False)
        return rows, by_uuid

    def load_records(self, entity_name: str) -> List[Dict[str, Any]]:
        """Load records."""
        rows, _ = self._load_records_cached(entity_name)
        return [dict(row) for row in rows]

    def get_site_config_map(self) -> Dict[str, str]:
        """Return site config map."""
        return {row[FIELDS.SYS_KEY]: str(row.get(FIELDS.SYS_VALUE) or "") for row in self.load_records("SiteConfig")}

    def get_record_by_uuid(self, entity_name: str, record_uuid: str) -> Optional[Dict[str, Any]]:
        """Return record by uuid."""
        _, by_uuid = self._load_records_cached(entity_name)
        found = by_uuid.get(record_uuid)
        return dict(found) if found is not None else None

    def join(
        self,
        from_entity: str,
        to_entity: str,
        from_fk: str,
        to_pk: str = "record_uuid",
    ) -> List[Dict[str, Any]]:
        """Perform join on DB105Gateway."""
        return mfdb_core_join(self._manifest_str, from_entity, to_entity, from_fk, to_pk)

    @staticmethod
    def _validate_known_fields(entity_name: str, entity_doc: Dict[str, Any], payload: Dict[str, Any]) -> None:
        """Validate known fields."""
        known = {field_def["name"] for field_def in entity_doc.get("Fields", [])}
        unknown = sorted(key for key in payload if key != "record_uuid" and key not in known)
        if unknown:
            raise ValueError(f"Unknown field(s) for {entity_name}: {unknown}")

    def add_record(self, entity_name: str, field_values: Dict[str, Any], sync_count: bool = True) -> Dict[str, Any]:
        """Perform add record on DB105Gateway."""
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
            self._invalidate_cache(entity_name)
            if isinstance(updated_doc, dict) and "record_uuid" in updated_doc:
                return updated_doc
            values = updated_doc.get("Values", []) if isinstance(updated_doc, dict) else []
            new_uuid = values[-1][0] if values else ""
            return {"record_uuid": new_uuid, "doc": updated_doc}

    def update_record(self, entity_name: str, record_uuid: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update record."""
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
            self._invalidate_cache(entity_name)
        return {"record_uuid": record_uuid, "updated": pending_updates}

    @staticmethod
    def _apply_row_updates(row: List[Any], payload: Dict[str, Any], field_index: Dict[str, int]) -> bool:
        """Apply row updates."""
        row_changed = False
        for field_name, new_val in payload.items():
            if field_name == "record_uuid":
                continue
            col_idx = field_index[field_name]
            if row[col_idx] != new_val:
                row[col_idx] = new_val
                row_changed = True
        return row_changed

    def batch_update_records(self, entity_name: str, updates_by_uuid: Dict[str, Dict[str, Any]]) -> int:
        """Apply field updates to multiple records in a single atomic BEJSON 105 table write."""
        if not updates_by_uuid:
            return 0
        with self.write_lock():
            entity_doc = mfdb_core_get_entity_doc(self._manifest_str, entity_name)
            field_index = {field_def["name"]: idx + 1 for idx, field_def in enumerate(entity_doc.get("Fields", []))}
            for payload in updates_by_uuid.values():
                self._validate_known_fields(entity_name, entity_doc, payload)
            modified = sum(
                1
                for row in entity_doc.get("Values", [])
                if row and row[0] in updates_by_uuid
                and self._apply_row_updates(row, updates_by_uuid[row[0]], field_index)
            )
            if modified > 0:
                entity_file = self._resolve_entity_file_path(entity_name)
                with bejson_core_transaction(entity_doc):
                    bejson_core_atomic_write(str(entity_file), entity_doc)
                self._invalidate_cache(entity_name)
            return modified

    def delete_record(self, entity_name: str, record_uuid: str, sync_count: bool = True) -> Dict[str, Any]:
        """Delete record."""
        with self.write_lock():
            result = mfdb_core_delete_entity_record_105(
                self._manifest_str,
                entity_name,
                record_uuid,
                sync_count=sync_count,
            )
            self._invalidate_cache(entity_name)
            return result

    def _body_file_path(self, record_uuid: str) -> Path:
        """Perform body file path on DB105Gateway."""
        return self.paths.resolve_confined(f"{record_uuid}.105a.bejson", self.paths.content_bodies_dir)

    @staticmethod
    def compute_body_checksum(body_markdown: str, body_html: str) -> str:
        """Compute body checksum."""
        payload = f"{body_markdown}\n---\n{body_html}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def write_content_body(self, record_uuid: str, body_markdown: str = "", body_html: str = "") -> Dict[str, Any]:
        """Write content body."""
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
                {
                    "name": "body_checksum_sha256",
                    "type": "string",
                    "field_uuid": BODY_FIELD_UUIDS["body_checksum_sha256"]
                },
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
        """Read content body."""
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
        try:
            body_doc = json.loads(target.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            LOGGER.error(
                "Corrupted content body file record_uuid=%s file=%s: %s",
                record_uuid,
                target.name,
                exc,
            )
            raise ValueError(
                f"Corrupted content body file for record {record_uuid} ({target.name}): {exc}"
            ) from exc
        records = unpack_105_records(body_doc)
        if not records:
            return empty_body
        row = records[0]
        body_md = row.get("body_markdown") or ""
        body_html = row.get("body_html") or ""
        stored_checksum = row.get("body_checksum_sha256") or ""
        if stored_checksum and stored_checksum != self.compute_body_checksum(body_md, body_html):
            LOGGER.warning(
                "Content body checksum mismatch record_uuid=%s file=%s",
                record_uuid,
                target.name,
            )
        return {
            "body_record_uuid": row.get("body_record_uuid") or record_uuid,
            "body_markdown": body_md,
            "body_html": body_html,
            "body_checksum_sha256": stored_checksum,
            "body_updated_at": row.get("body_updated_at") or "",
        }

    def verify_content_body(self, record_uuid: str) -> Tuple[bool, str]:
        """Verify JSON syntax and SHA-256 checksum integrity for a content body file."""
        target = self._body_file_path(record_uuid)
        if not target.exists():
            return True, "missing_ok"
        try:
            body = self.read_content_body(record_uuid)
        except (OSError, ValueError) as exc:
            return False, str(exc)
        stored = body.get("body_checksum_sha256") or ""
        if not stored:
            return True, "no_checksum"
        expected = self.compute_body_checksum(body.get("body_markdown") or "", body.get("body_html") or "")
        if stored != expected:
            return False, f"checksum_mismatch:{target.name}"
        return True, "ok"

    def delete_content_body(self, record_uuid: str) -> bool:
        """Delete content body."""
        target = self._body_file_path(record_uuid)
        if target.exists():
            with self.write_lock():
                target.unlink(missing_ok=True)
            return True
        return False


__all__ = ["DB105Gateway", "MFDBCoreError", "clear_db_caches", "unpack_105_records"]

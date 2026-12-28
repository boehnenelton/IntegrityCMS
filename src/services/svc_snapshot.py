# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service: Per-Slot MFDB Snapshot Backup & Validated Restore (R-12 / V470).
Supports CLI_Chunker_105-compatible BEJSON Chunked-105a (.105a.bejson) and 105SF
single-file snapshots alongside standard ZIP snapshots with strict path confinement,
Zip-Slip/symlink/case-collision rejection, SHA-256 verification, pre-swap MFDB
deep_verify(), and automatic rollback on failure.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import logging
import os
import posixpath
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from src.lib import ensure_libraries_105

ensure_libraries_105()
from lib_bejson_Core_bejson_core import (
    bejson_core_add_record_105,
    bejson_core_define_field,
    bejson_core_get_field_map,
    bejson_core_transaction,
    sf_core_get_records,
)
from lib_bejson_Core_bejson_validator import validate_bejson

from src.infra.inf_db_105 import DB105Gateway, clear_db_caches
from src.infra.inf_paths import CMSPaths, fsync_file
from src.infra.inf_time import utc_now_iso, utc_stamp_compact
from src.infra.inf_version import get_project_version
from src.services.svc_lifecycle import (
    RESET_BACKUP_DIRNAME,
    prune_reset_backups,
    restore_from_stash,
    stash_for_reset,
    acquire_operation_lock,
)

LOGGER = logging.getLogger(__name__)

CHUNK_RECORD_TYPE_105 = "105_Chunk"
CHUNKED_105_FIELD_SPECS: List[Tuple[str, str]] = [
    ("File_Name", "string"),
    ("File_Extension", "string"),
    ("File_Content", "string"),
    ("File_Version", "string"),
    ("File_Hash", "string"),
    ("Relative_Path", "string"),
    ("Is_Binary", "boolean"),
    ("Is_Mounted", "boolean"),
]

_ALLOWED_SLOT_ROOTS = frozenset({"site_master", "content_bodies", "assets", "standalone_apps", "projects"})
_MAX_SNAPSHOT_FILES = 5000
_MAX_SNAPSHOT_BYTES = 128 * 1024 * 1024  # 128 MiB uncompressed ceiling


def _slot_dir_pairs(paths: CMSPaths) -> List[Tuple[str, Path]]:
    """Perform slot dir pairs."""
    return [
        ("site_master", paths.site_master_dir),
        ("content_bodies", paths.content_bodies_dir),
        ("assets", paths.assets_dir),
        ("standalone_apps", paths.standalone_apps_dir),
        ("projects", paths.projects_media_dir),
    ]


def _iter_slot_files(paths: CMSPaths) -> List[Tuple[str, Path]]:
    """Perform iter slot files."""
    collected: List[Tuple[str, Path]] = []
    for root_name, src_dir in _slot_dir_pairs(paths):
        if not src_dir.exists() or src_dir.is_symlink():
            continue
        for current_dir, dirnames, filenames in os.walk(src_dir, followlinks=False):
            cur_path = Path(current_dir)
            dirnames[:] = sorted(
                dirname for dirname in dirnames if not dirname.startswith(".") and not (cur_path / dirname).is_symlink()
            )
            for filename in sorted(filenames):
                if filename.startswith("."):
                    continue
                candidate = cur_path / filename
                if candidate.is_symlink() or not candidate.is_file():
                    continue
                rel_parts = candidate.relative_to(src_dir).parts
                rel_posix = "/".join((root_name, *rel_parts))
                collected.append((rel_posix, candidate))
    return collected


def _encode_file_payload(raw_bytes: bytes) -> Tuple[str, bool]:
    """Perform encode file payload."""
    if b"\x00" not in raw_bytes:
        try:
            return raw_bytes.decode("utf-8"), False
        except UnicodeDecodeError:
            LOGGER.debug("Snapshot payload is non-UTF-8 binary; falling back to base64 encoding.")
    return base64.b64encode(raw_bytes).decode("ascii"), True


def _build_chunked_105_header(paths: CMSPaths, project_version: str) -> Dict[str, Any]:
    """Build chunked 105 header."""
    doc: Dict[str, Any] = {
        "Format": "BEJSON",
        "Format_Version": "105a",
        "Format_Creator": "Elton Boehnen",
        "Records_Type": [CHUNK_RECORD_TYPE_105],
        "Schema_Name": "Chunked-105a",
        "Schema_Version": "1.0.5",
        "Schema_Description": "Integrity Era BEJSON 105a slot snapshot (CLI_Chunker_105 compatible).",
        "Chunk_Date": utc_now_iso()[:10],
        "Session_Is_Mounted": False,
        "Mount_Path": "",
        "Package_Version": project_version,
        "Snapshot_Slot_Key": paths.site_key,
        "Fields": [],
        "Values": [],
    }
    for field_name, field_type in CHUNKED_105_FIELD_SPECS:
        bejson_core_define_field(doc, field_name, field_type)
    return doc


def create_slot_snapshot_chunked_105(paths: CMSPaths, include_binary: bool = True) -> Dict[str, Any]:
    """Build a lock-synced, CLI_Chunker_105-compatible BEJSON Chunked-105a slot snapshot."""
    project_version = str(get_project_version())
    doc = _build_chunked_105_header(paths, project_version)
    db_gateway = DB105Gateway(paths)

    with acquire_operation_lock(paths, "slot_snapshot_export"), db_gateway.write_lock():
        slot_files = _iter_slot_files(paths)
        with bejson_core_transaction(doc):
            for rel_posix, file_path in slot_files:
                raw_bytes = file_path.read_bytes()
                encoded_content, is_binary = _encode_file_payload(raw_bytes)
                if is_binary and not include_binary:
                    continue
                digest = hashlib.sha256(raw_bytes).hexdigest()
                bejson_core_add_record_105(
                    doc,
                    [
                        file_path.name,
                        file_path.suffix,
                        encoded_content,
                        project_version,
                        digest,
                        rel_posix,
                        is_binary,
                        False,
                    ],
                )

    clean_doc = {key: val for key, val in doc.items() if not str(key).startswith("_")}
    validation = validate_bejson(clean_doc, is_file=False)
    if not validation.valid:
        raise RuntimeError(f"Generated Chunked-105a snapshot failed validation: {validation.errors}")
    return clean_doc


def create_slot_snapshot_zip(paths: CMSPaths, dest_zip: Path) -> Dict[str, Any]:
    """Write a lock-synced, atomic per-slot ZIP snapshot containing all 4 user-content directories."""
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    tmp_handle = tempfile.NamedTemporaryFile(
        dir=str(dest_zip.parent),
        prefix=".snapshot_",
        suffix=".tmp",
        delete=False,
    )
    tmp_path = Path(tmp_handle.name)
    tmp_handle.close()
    db_gateway = DB105Gateway(paths)
    file_count = 0
    try:
        with acquire_operation_lock(paths, "slot_snapshot_export"), db_gateway.write_lock():
            slot_files = _iter_slot_files(paths)
            with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as archive:
                for rel_posix, file_path in slot_files:
                    archive.write(file_path, arcname=rel_posix)
                    file_count += 1
        fsync_file(tmp_path)
        os.replace(tmp_path, dest_zip)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return {"ok": True, "format": "zip", "files_packed": file_count, "path": str(dest_zip)}


def populate_slot_snapshot_zip_stream(paths: CMSPaths, buffer: Any) -> int:
    """Stream a lock-synced per-slot ZIP snapshot into a caller-managed buffer/SpooledTemporaryFile."""
    db_gateway = DB105Gateway(paths)
    file_count = 0
    with acquire_operation_lock(paths, "slot_snapshot_export"), db_gateway.write_lock():
        slot_files = _iter_slot_files(paths)
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for rel_posix, file_path in slot_files:
                archive.write(file_path, arcname=rel_posix)
                file_count += 1
    buffer.seek(0)
    return file_count


def _normalize_snapshot_relpath(raw_path: str) -> str:
    """Normalize snapshot relpath."""
    cleaned = str(raw_path or "").replace("\\", "/").strip()
    if not cleaned or cleaned.startswith("/") or ":" in cleaned.split("/", 1)[0]:
        raise ValueError(f"Invalid snapshot path: {raw_path!r}")
    normalized = posixpath.normpath(cleaned)
    if normalized in (".", "..") or normalized.startswith("../"):
        raise ValueError(f"Path traversal rejected in snapshot: {raw_path!r}")
    parts = normalized.split("/")
    if len(parts) < 2 or parts[0] not in _ALLOWED_SLOT_ROOTS:
        raise ValueError(f"Snapshot entry outside allowed slot roots: {raw_path!r}")
    if any(part in ("", ".", "..") or part.startswith(".") for part in parts):
        raise ValueError(f"Hidden or invalid path segment in snapshot: {raw_path!r}")
    return normalized


def _extract_chunked_105_entries(doc: Dict[str, Any]) -> List[Tuple[str, bytes]]:
    """Extract chunked 105 entries."""
    fmt_ver = doc.get("Format_Version")
    records_type = doc.get("Records_Type", [])
    schema_name = doc.get("Schema_Name", "")
    raw_rows: List[Tuple[str, str, bool, str]] = []

    if fmt_ver == "105SF":
        for rec in sf_core_get_records(doc, "FileContent"):
            raw_rows.append(
                (
                    str(rec.get("file_path") or ""),
                    str(rec.get("content") or ""),
                    bool(rec.get("is_binary", False)),
                    str(rec.get("file_hash") or ""),
                )
            )
    elif fmt_ver in ("105a", "105") and (
        CHUNK_RECORD_TYPE_105 in records_type or "Chunked" in records_type or schema_name == "Chunked-105a"
    ):
        fmap = bejson_core_get_field_map(doc)
        path_idx = fmap["Relative_Path"]
        content_idx = fmap["File_Content"]
        bin_idx = fmap["Is_Binary"]
        hash_idx = fmap.get("File_Hash", -1)
        for row in doc.get("Values", []):
            expected_hash = str(row[hash_idx] or "") if hash_idx != -1 else ""
            raw_rows.append((str(row[path_idx] or ""), str(row[content_idx] or ""), bool(row[bin_idx]), expected_hash))
    else:
        raise ValueError(
            f"Unrecognized BEJSON 105 snapshot schema: Format_Version={fmt_ver!r}, Schema_Name={schema_name!r}"
        )

    return _decode_and_verify_rows(raw_rows)


def _decode_and_verify_rows(raw_rows: List[Tuple[str, str, bool, str]]) -> List[Tuple[str, bytes]]:
    """Perform decode and verify rows."""
    if len(raw_rows) > _MAX_SNAPSHOT_FILES:
        raise ValueError(f"Snapshot exceeds maximum file count ({_MAX_SNAPSHOT_FILES}).")
    seen_lower: Set[str] = set()
    total_bytes = 0
    entries: List[Tuple[str, bytes]] = []
    for raw_path, content_str, is_binary, expected_hash in raw_rows:
        rel_posix = _normalize_snapshot_relpath(raw_path)
        lower_key = rel_posix.lower()
        if lower_key in seen_lower:
            raise ValueError(f"Case-colliding path in snapshot: {rel_posix!r}")
        seen_lower.add(lower_key)
        payload = base64.b64decode(content_str, validate=True) if is_binary else content_str.encode("utf-8")
        total_bytes += len(payload)
        if total_bytes > _MAX_SNAPSHOT_BYTES:
            raise ValueError("Snapshot exceeds uncompressed size limit.")
        if expected_hash and hashlib.sha256(payload).hexdigest() != expected_hash:
            raise ValueError(f"SHA-256 hash mismatch for snapshot entry {rel_posix!r}")
        entries.append((rel_posix, payload))
    return entries


def _read_zip_member_bounded(archive: zipfile.ZipFile, info: zipfile.ZipInfo, remaining_bytes: int) -> bytes:
    """Read zip member bounded."""
    chunks: List[bytes] = []
    read_total = 0
    with archive.open(info, "r") as stream:
        while True:
            chunk = stream.read(65536)
            if not chunk:
                break
            read_total += len(chunk)
            if read_total > remaining_bytes:
                raise ValueError("Snapshot ZIP exceeds uncompressed size limit.")
            chunks.append(chunk)
    return b"".join(chunks)


def _extract_zip_entries(raw_bytes: bytes, max_bytes: int = _MAX_SNAPSHOT_BYTES) -> List[Tuple[str, bytes]]:
    """Extract zip entries."""
    entries: List[Tuple[str, bytes]] = []
    seen_lower: Set[str] = set()
    total_bytes = 0
    with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as archive:
        members = archive.infolist()
        if len(members) > _MAX_SNAPSHOT_FILES:
            raise ValueError(f"Snapshot ZIP exceeds maximum entry count ({_MAX_SNAPSHOT_FILES}).")
        for info in members:
            if stat.S_ISLNK(info.external_attr >> 16):
                raise ValueError(f"Symlink entry rejected in snapshot ZIP: {info.filename!r}")
            if info.is_dir():
                continue
            rel_posix = _normalize_snapshot_relpath(info.filename)
            lower_key = rel_posix.lower()
            if lower_key in seen_lower:
                raise ValueError(f"Case-colliding path in snapshot ZIP: {rel_posix!r}")
            seen_lower.add(lower_key)
            payload = _read_zip_member_bounded(archive, info, max_bytes - total_bytes)
            total_bytes += len(payload)
            entries.append((rel_posix, payload))
    return entries


def _parse_snapshot_payload(raw_bytes: bytes, filename: str) -> Tuple[str, List[Tuple[str, bytes]]]:
    """Parse snapshot payload."""
    lower_name = (filename or "").lower()
    if raw_bytes[:4] == b"PK\x03\x04" or lower_name.endswith(".zip"):
        try:
            return "zip", _extract_zip_entries(raw_bytes)
        except zipfile.BadZipFile as exc:
            raise ValueError("Uploaded file is not a valid ZIP archive.") from exc

    try:
        doc = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("Snapshot must be a valid BEJSON 105a/105SF file or ZIP archive.") from exc
    if not isinstance(doc, dict):
        raise ValueError("BEJSON snapshot root must be a JSON object.")
    validation = validate_bejson(doc, is_file=False)
    if not validation.valid:
        raise ValueError(f"BEJSON 105 validation failed: {'; '.join(validation.errors[:3])}")
    return str(doc.get("Format_Version") or "105a"), _extract_chunked_105_entries(doc)


def _stage_and_verify_snapshot(paths: CMSPaths, entries: List[Tuple[str, bytes]], stage_dir: Path) -> None:
    """Perform stage and verify snapshot."""
    if not entries:
        raise ValueError("Snapshot contains no restorable files.")
    for rel_posix, payload in entries:
        dest_file = paths.resolve_confined(rel_posix, stage_dir)
        dest_file.parent.mkdir(parents=True, exist_ok=True)
        dest_file.write_bytes(payload)

    manifest_name = paths.manifest_path.name
    staged_manifest = stage_dir / "site_master" / manifest_name
    if not staged_manifest.is_file():
        raise ValueError(f"Snapshot is missing site_master/{manifest_name}.")

    staged_paths = CMSPaths(
        root=paths.root,
        site_key=paths.site_key,
        build_mode=paths.build_mode,
        site_data_dir=stage_dir,
        site_build_dir=stage_dir / "_build_verify",
    )
    verify_errors = DB105Gateway(staged_paths).deep_verify()
    if verify_errors:
        raise ValueError(f"Snapshot MFDB integrity check failed: {'; '.join(verify_errors[:3])}")


def _stop_preview_safely(preview_manager: Optional[Any]) -> None:
    """Perform stop preview safely."""
    if preview_manager is None or not hasattr(preview_manager, "stop"):
        return
    try:
        preview_manager.stop()
    except (OSError, RuntimeError) as exc:
        LOGGER.debug("Preview manager stop skipped during snapshot restore: %s", exc)


def _unique_backup_root(backups_dir: Path) -> Path:
    """Perform unique backup root."""
    base_stamp = utc_stamp_compact()
    candidate = backups_dir / f"pre_restore_{base_stamp}"
    suffix = 1
    while candidate.exists():
        candidate = backups_dir / f"pre_restore_{base_stamp}_{suffix}"
        suffix += 1
    return candidate


def _swap_staged_into_live(paths: CMSPaths, stage_dir: Path, moved: List[Tuple[Path, Path]], backup_root: Path) -> None:
    """Perform swap staged into live."""
    try:
        for root_name, live_dir in _slot_dir_pairs(paths):
            staged_sub = stage_dir / root_name
            if staged_sub.exists():
                os.replace(staged_sub, live_dir)
            else:
                live_dir.mkdir(parents=True, exist_ok=True)
        live_errors = DB105Gateway(paths).deep_verify()
        if live_errors:
            raise RuntimeError(f"Post-restore MFDB verification failed: {live_errors}")
    except BaseException:
        LOGGER.error("Snapshot restore failed; rolling back live slot=%s", paths.site_key)
        restore_from_stash(moved)
        shutil.rmtree(backup_root, ignore_errors=True)
        raise


def restore_slot_snapshot(
    paths: CMSPaths,
    raw_bytes: bytes,
    filename: str = "",
    preview_manager: Optional[Any] = None,
) -> Dict[str, Any]:
    """Validate and atomically restore a per-slot snapshot (CLI_Chunker_105 BEJSON 105a/105SF or ZIP).

    Stashes live slot content to tmp/reset_backups/<stamp>/ and rolls back automatically on failure.
    """
    if not raw_bytes:
        raise ValueError("Uploaded snapshot file is empty.")
    fmt_label, entries = _parse_snapshot_payload(raw_bytes, filename)

    with acquire_operation_lock(paths, operation_name="slot_snapshot_restore"):
        paths.tmp_dir.mkdir(parents=True, exist_ok=True)
        stage_dir = Path(tempfile.mkdtemp(prefix="snapshot_stage_", dir=str(paths.tmp_dir)))
        try:
            _stage_and_verify_snapshot(paths, entries, stage_dir)
            _stop_preview_safely(preview_manager)
            backups_dir = paths.tmp_dir / RESET_BACKUP_DIRNAME
            backup_root = _unique_backup_root(backups_dir)
            with DB105Gateway(paths).write_lock():
                moved = stash_for_reset(paths, backup_root)
                if paths.builds_dir.exists():
                    shutil.rmtree(paths.builds_dir)
                _swap_staged_into_live(paths, stage_dir, moved, backup_root)
            clear_db_caches(paths.manifest_path)
            prune_reset_backups(backups_dir)
        finally:
            shutil.rmtree(stage_dir, ignore_errors=True)

    return {
        "ok": True,
        "format": fmt_label,
        "files_restored": len(entries),
        "verify_errors": [],
        "backup_dir": str(backup_root) if moved else "",
    }

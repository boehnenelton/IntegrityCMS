# @bejson:mod id=mfdb_core deps=bejson_core,bejson_env,bejson_errors,bejson_path_guard,mfdb_validator
"""
Library:        lib_bejson_Core_mfdb_core.py
Family:         Core
Description:    Multi-file database orchestrator managing manifests and entity synchronization.
Version:        3.1.2
Date:           2026-12-31
Author:         Elton Boehnen
Contact:        boehnenelton2024@gmail.com | boehnenelton2024.pages.dev | github.com/boehnenelton
Format_Creator: Elton Boehnen
RELATIONAL_ID:  516efeee-2526-4a2e-a120-953fc5593af9
Release_Version: 350

CHANGE (2026-10-06): Consolidation re-merge -- the V6-PKG101 silent-exception
logging fix (14 sites: _read_file_content, mount's sticky-manifest fast
path, resurrect_file, mfdb_core_discover, _mfdb_core_repair_hierarchy,
mfdb_federation_push_config temp-cleanup, the 3 debug-flag helpers,
_mfdb_meta_auto_trim, _mfdb_debug_schema_snapshot inner catch,
mfdb_core_get_debug_log, mfdb_core_clear_debug_log,
mfdb_core_detect_schema_drift) had been reverted/lost on the forward
V10-PKG102 branch; re-applied here on top of the current 3.0.0 content
(including the Phase 6 Referential Integrity additions below), no
behavior change, only logging.debug() added to previously-silent
except blocks.

FEATURE (2026-08-19): Phase 6, 105-series Referential Integrity. New
Ref_Integrity manifest switch (mfdb_core_enable/disable_ref_integrity),
same convention as Debug_Mode -- zero overhead when off. FK declared
directly on a 105-series Field dict (fk_target_entity, fk_on_delete:
restrict/cascade/null). New uuid-addressed CRUD entry points
(mfdb_core_add/update/delete_entity_record_105) check FK-exists on write
and walk+resolve every dependent per fk_on_delete on delete (cascade is
cycle-guarded). mfdb_core_check_entity_droppable() is the read-only
entity-level equivalent (no entity-drop function exists yet to wire it
into). ZERO changes to any 104/104a/104db code path -- every new function
gates on Format_Version up front; a 104-series entity never touches any
of this code.

FEATURE (2026-07-31): Meta-GUID debug entity system. Every MFDB optionally
carries a meta-{uuid4} entity that logs every write operation with entity,
field, field_exists flag, row_index, success, duration_ms, pid, and notes.
Gated by Debug_Mode manifest header — zero overhead when off. Auto-trims at
Debug_Row_Cap rows. Debug_Reads flag adds read-path audit. Schema snapshot
on enable; mfdb_core_detect_schema_drift diffs live fields against snapshot.
mfdb_core_debug_summary and mfdb_core_get_failed_ops surface aggregated view.

FEATURE (2026-07-30): Step 5 (1.32 finalization) — ResilientPIDLock wired
around all 4 critical read-modify-write cycles.

FEATURE (2026-07-29): Federated Master/Slave node system.
mfdb_federation_push_config (Master→Slave atomic drop-zone push),
mfdb_federation_poll_dropzone (Slave polls its own dir for incoming configs),
and mfdb_federation_distill_logs (Slave truncates overflow rows and pushes
distilled metrics to Master's poll dir). Network_Role was already emitted on
manifest creation (2.0.1) — federation functions now wire the full protocol.
Module Purpose: Multi-file database orchestrator managing manifests and entity synchronization.
Architecture:   BEJSON Integrity Era (105/105a/105SF + Legacy 104/104a, MFDB 1.40/1.31)
"""

# v1.21 adds Dynamic Recovery and Self-Healing.

import json
import os
import shutil
import tempfile
import time
import uuid
import zipfile
import hashlib
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from lib_bejson_Core_bejson_core import (
    BEJSONCoreError,
    ResilientPIDLock,
    bejson_core_atomic_write,
    bejson_core_add_record,
    bejson_core_remove_record,
    bejson_core_update_field,
    bejson_core_load_file,
    bejson_core_get_record_count,
    bejson_core_filter_rows,
    bejson_core_sort_by_field,
    bejson_core_get_field_index,
        bejson_core_get_field_map,
    bejson_core_add_record_105,
    bejson_core_write_cell,
    bejson_core_transaction,
    bejson_core_delete_record,
    bejson_core_resolve_field_index,
    _bejson_core_find_row_by_uuid,
    _bejson_core_abs_col,
)
from lib_bejson_Core_mfdb_validator import (
    MFDBValidationError,
    mfdb_validator_validate_manifest,
    _load_json,
    _rows_as_dicts,
    _resolve_entity_path,
    E_MFDB_BIDIRECTIONAL_FAIL,
    E_MFDB_ENTITY_NOT_FOUND,
    E_MFDB_MANIFEST_NOT_FOUND,
)

try:
    from lib_bejson_Core_bejson_errors import (
        E_MFDB_CORE_MANIFEST_NOT_FOUND,
        E_MFDB_CORE_ENTITY_NOT_FOUND,
        E_MFDB_CORE_WRITE_FAILED,
        E_MFDB_CORE_LOCK_FAILED,
        E_MFDB_CORE_INVALID_OPERATION,
        E_MFDB_CORE_INDEX_OUT_OF_BOUNDS,
        E_MFDB_CORE_JOIN_FAILED,
        E_MFDB_BIDIRECTIONAL_FAIL,
        E_MFDB_CORE_DUPLICATE_ENTITY_NAME,
        E_MFDB_CORE_ARCHIVE_ERROR,
        E_MFDB_CORE_MOUNT_CONFLICT,
        E_MFDB_FK_UNRESOLVED,
        E_MFDB_FK_TARGET_ENTITY_UNKNOWN,
        E_MFDB_FK_RESTRICT_VIOLATION,
        E_MFDB_FK_CASCADE_CYCLE,
        E_MFDB_FK_ENTITY_STILL_REFERENCED,
        E_MFDB_FK_INVALID_ON_DELETE,
    )
except ImportError as e:
    import logging
    logging.critical(f"[MFDB_CORE] FATAL: Error registry unreachable: {e}")
    raise SystemExit(1)

class MFDBCoreError(Exception):
    """Raised when an MFDB core operation fails."""
    def __init__(self, message: str, code: int):
        super().__init__(message)
        self.code = code

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _get_manifest_entries(manifest_path: str) -> list[dict]:
    doc = _load_json(manifest_path)
    return _rows_as_dicts(doc)

def _get_manifest_entry(manifest_path: str, entity_name: str) -> dict:
    entries = _get_manifest_entries(manifest_path)
    entry   = next((e for e in entries if e.get("entity_name") == entity_name), None)
    if entry is None:
        raise MFDBCoreError(
            f"Entity '{entity_name}' not found in manifest: {manifest_path}",
            E_MFDB_CORE_ENTITY_NOT_FOUND,
        )
    return entry

def _read_file_content(path: str) -> Optional[str]:
    """Reads file content, supporting .mfdb.zip archives."""
    p = Path(path)
    try:
        if p.is_file() and not path.lower().endswith(".zip"):
            return p.read_text(encoding="utf-8")
        
        # Check for zip path parts
        parts = p.parts
        for i, part in enumerate(parts):
            if part.lower().endswith(".zip"):
                zip_path = str(Path(*parts[:i+1]))
                inner_path = "/".join(parts[i+1:])
                if os.path.exists(zip_path):
                    with zipfile.ZipFile(zip_path, "r") as z:
                        if inner_path in z.namelist():
                            return z.read(inner_path).decode("utf-8")
                        elif not inner_path and "105a.mfdb.bejson" in z.namelist():
                             return z.read("105a.mfdb.bejson").decode("utf-8")
        
        if not p.exists():
            return None
            
        return p.read_text(encoding="utf-8")
    except Exception as e:
        logging.debug(f"[MFDB_Core] Could not read file content at {path}: {e}")
        return None

def _get_entity_path(manifest_path: str, entity_name: str) -> str:
    entry = _get_manifest_entry(manifest_path, entity_name)
    fp = entry["file_path"]
    if not manifest_path.lower().endswith(".zip"):
        from lib_bejson_Core_bejson_path_guard import bejson_path_guard_is_within_root
        manifest_dir = os.path.dirname(os.path.abspath(manifest_path))
        if not bejson_path_guard_is_within_root(fp, manifest_dir):
            raise MFDBCoreError(f"Entity file_path escapes MFDB root: {fp}", code=E_MFDB_BIDIRECTIONAL_FAIL)
    return _resolve_entity_path(manifest_path, fp)

def _load_entity_doc(manifest_path: str, entity_name: str) -> dict:
    """Load and validate the raw BEJSON 104 doc for an entity."""
    entity_path = _get_entity_path(manifest_path, entity_name)
    content = _read_file_content(entity_path)
    if content is None:
        raise MFDBCoreError(
            f"Failed to read entity file: {entity_name} ({entity_path})",
            E_MFDB_CORE_ENTITY_NOT_FOUND
        )
    from lib_bejson_Core_bejson_core import bejson_core_load_string
    doc = bejson_core_load_string(content)
    if doc is None:
        raise MFDBCoreError(
            f"Failed to load entity doc: {entity_name} ({entity_path})",
            E_MFDB_CORE_ENTITY_NOT_FOUND
        )
    return doc

def _write_entity_doc(doc: dict, entity_path: str) -> None:
    if not bejson_core_atomic_write(entity_path, doc):
        raise MFDBCoreError(f"Failed to write entity doc to {entity_path}", E_MFDB_CORE_WRITE_FAILED)

def _write_manifest_doc(doc: dict, manifest_path: str) -> None:
    if not bejson_core_atomic_write(manifest_path, doc):
        raise MFDBCoreError(f"Failed to write manifest doc to {manifest_path}", E_MFDB_CORE_WRITE_FAILED)

def _write_checked(doc: dict, path: str, label: str = "file") -> None:
    if not bejson_core_atomic_write(path, doc):
        raise MFDBCoreError(f"Failed to write {label} to {path}", E_MFDB_CORE_WRITE_FAILED)

import contextlib as _contextlib
import threading as _threading

_MFDB_HELD_LOCKS = _threading.local()

@_contextlib.contextmanager
def _mfdb_acquire_sorted_locks(paths, timeout_seconds: int = 10):
    """Acquire ResilientPIDLock instances in strict canonical sorted order.
    Re-entrant within the same thread for already-held canonical paths so
    nested helpers inside a multi-file cascade never self-deadlock."""
    held = getattr(_MFDB_HELD_LOCKS, "paths", None)
    if held is None:
        held = set()
        _MFDB_HELD_LOCKS.paths = held
    canonical = sorted({os.path.abspath(str(p)) for p in paths if p})
    to_acquire = [p for p in canonical if p not in held]
    with _contextlib.ExitStack() as stack:
        acquired = []
        try:
            for p in to_acquire:
                stack.enter_context(ResilientPIDLock(p, timeout_seconds=timeout_seconds))
                held.add(p)
                acquired.append(p)
            yield
        finally:
            for p in acquired:
                held.discard(p)


def _update_manifest_record_count(
    manifest_path: str, entity_name: str, count: int
) -> None:
    """Write a corrected record_count into the manifest for one entity under lock."""
    with _mfdb_acquire_sorted_locks([manifest_path], timeout_seconds=10):
        doc        = _load_json(manifest_path)
        fm = bejson_core_get_field_map(doc)
        if "record_count" not in fm or "entity_name" not in fm:
            return
        rc_idx = fm["record_count"]
        en_idx = fm["entity_name"]
        for row in doc["Values"]:
            if row[en_idx] == entity_name:
                row[rc_idx] = count
                break
        _write_manifest_doc(doc, manifest_path)

def _calculate_file_hash(file_path: str) -> str:
    """Generate SHA-256 hash for archive integrity checks."""
    sha256 = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(4096), b""):
            sha256.update(chunk)
    return sha256.hexdigest()

# ---------------------------------------------------------------------------
# MFDBArchive (v1.2 Feature)
# ---------------------------------------------------------------------------

class MFDBArchive:
    """
    Handles .mfdb.zip packaging, virtual mounting, and atomic repacking.
    Standardized in MFDB v1.2 for portable transport.
    Enhanced for CoreEvolution with sticky mounting and validation safety.
    """

    @staticmethod
    def mount(archive_path: str, target_dir: str, force: bool = False, sticky: bool = True) -> str:
        """
        Extract an MFDB archive to a workspace and create a session lock.
        If sticky=True, it reuses existing valid extracted files.
        Returns the absolute path to the extracted manifest.
        """
        arc_p = Path(archive_path)
        if not arc_p.exists():
            raise MFDBCoreError(f"Archive not found: {archive_path}", E_MFDB_CORE_ARCHIVE_ERROR)

        target_p = Path(target_dir)
        lock_file = target_p / ".mfdb_lock"
        manifest_path = target_p / "105a.mfdb.bejson"
        mount_guard_path = str(target_p.resolve()) + ".mount_guard"
        os.makedirs(os.path.dirname(mount_guard_path) or ".", exist_ok=True)
        with _mfdb_acquire_sorted_locks([mount_guard_path], timeout_seconds=10):
            return MFDBArchive._mount_locked(
                arc_p, archive_path, target_p, target_dir, lock_file, manifest_path, sticky, force
            )

    @staticmethod
    def _mount_locked(
        arc_p: Path, archive_path: str, target_p: Path, target_dir: str,
        lock_file: Path, manifest_path: Path, sticky: bool, force: bool,
    ) -> str:
        # Sticky check: If valid files exist and hash matches, just return manifest
        if sticky and lock_file.exists() and manifest_path.exists():
            try:
                with open(lock_file, "r") as f:
                    lock_data = json.load(f)
                
                # Check if archive hash matches the one we mounted
                current_arc_hash = _calculate_file_hash(archive_path)
                if lock_data.get("original_hash") == current_arc_hash:
                    # Validate the database structure before trusting the sticky mount
                    from lib_bejson_Core_mfdb_validator import mfdb_validator_validate_database
                    if mfdb_validator_validate_database(str(manifest_path)):
                        return str(manifest_path.absolute())
            except Exception as e:
                logging.debug(f"[MFDB_Core] Sticky-manifest fast path failed, falling through to full re-extract: {e}")

        if lock_file.exists() and not force:
            with open(lock_file, "r") as f:
                lock_data = json.load(f)
            if lock_data.get("pid") != os.getpid():
                raise MFDBCoreError(
                    f"Workspace {target_dir} is already locked by PID {lock_data.get('pid')}",
                    E_MFDB_CORE_MOUNT_CONFLICT
                )

        # Clear existing workspace if it was invalid or if we are forcing re-extract
        if target_p.exists():
            shutil.rmtree(target_dir)
        target_p.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(archive_path, 'r') as zip_ref:
            # Secure extraction loop to mitigate Zip Slip.
            from lib_bejson_Core_bejson_path_guard import bejson_safe_join
            for member in zip_ref.namelist():
                # Skip directories as safe_join/open will handle them
                if member.endswith('/'): continue
                
                # Boundary check via safe_join
                try:
                    safe_path = bejson_safe_join(target_dir, member)
                    # Ensure parent directory exists
                    os.makedirs(os.path.dirname(safe_path), exist_ok=True)
                    with zip_ref.open(member) as source, open(safe_path, "wb") as target:
                        shutil.copyfileobj(source, target)
                except ValueError as e:
                    logging.error(f"[MFDB_CORE] Security Alert: {e}")
                    raise MFDBCoreError(f"Secure extraction failed: {e}", E_MFDB_CORE_ARCHIVE_ERROR)

        if not manifest_path.exists():
            shutil.rmtree(target_dir)
            raise MFDBCoreError("Invalid MFDB Archive: 105a.mfdb.bejson missing.", E_MFDB_CORE_ARCHIVE_ERROR)

        # Create session lock with metadata
        lock_data = {
            "pid": os.getpid(),
            "thread_id": _threading.get_ident(),
            "mounted_at": datetime.now(timezone.utc).isoformat(),
            "original_hash": _calculate_file_hash(archive_path),
            "archive_path": str(arc_p.absolute())
        }
        _tmp_lock = f"{lock_file}.{os.getpid()}.tmp"
        with open(_tmp_lock, "w", encoding="utf-8") as f:
            json.dump(lock_data, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(_tmp_lock, lock_file)

        return str(manifest_path.absolute())

    @staticmethod
    def commit(mount_dir: str, archive_path: Optional[str] = None, validate: bool = True) -> str:
        """
        Repack the workspace into a .mfdb.zip file atomically.
        Refuses to write if validation fails (if validate=True).
        """
        mount_p = Path(mount_dir)
        lock_file = mount_p / ".mfdb_lock"
        manifest_path = mount_p / "105a.mfdb.bejson"
        
        if not lock_file.exists():
            raise MFDBCoreError(f"No active mount session found in {mount_dir}", E_MFDB_CORE_INVALID_OPERATION)

        if validate:
            if not manifest_path.exists():
                raise MFDBCoreError("Commit rejected: Manifest missing in workspace.", E_MFDB_CORE_WRITE_FAILED)
            
            # Run full database validation before repacking
            from lib_bejson_Core_mfdb_validator import mfdb_validator_validate_database
            try:
                mfdb_validator_validate_database(str(manifest_path))
            except Exception as e:
                raise MFDBCoreError(f"Commit rejected: Validation failed. {str(e)}", E_MFDB_CORE_WRITE_FAILED)

        with open(lock_file, "r") as f:
            lock_data = json.load(f)

        dest_path = archive_path or lock_data.get("archive_path")
        if not dest_path:
            raise MFDBCoreError("Destination archive path unknown.", E_MFDB_CORE_ARCHIVE_ERROR)

        # Create new archive in temp location
        fd, temp_arc = tempfile.mkstemp(suffix=".mfdb.zip")
        os.close(fd)

        try:
            with zipfile.ZipFile(temp_arc, 'w', zipfile.ZIP_DEFLATED) as zipf:
                for root, dirs, files in os.walk(mount_dir):
                    for file in files:
                        if file == ".mfdb_lock": continue
                        file_path = Path(root) / file
                        arc_name = file_path.relative_to(mount_dir)
                        zipf.write(file_path, arc_name)
            
            # Atomic swap
            shutil.move(temp_arc, dest_path)
            
            # Update lock with new hash to maintain sticky state
            lock_data["original_hash"] = _calculate_file_hash(dest_path)
            _tmp_lock = f"{lock_file}.{os.getpid()}.tmp"
            with open(_tmp_lock, "w", encoding="utf-8") as f:
                json.dump(lock_data, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(_tmp_lock, lock_file)
                
        except Exception as e:
            if os.path.exists(temp_arc): os.remove(temp_arc)
            raise MFDBCoreError(f"Commit failed: {str(e)}", E_MFDB_CORE_WRITE_FAILED)

        return dest_path

    @staticmethod
    def resurrect_file(mount_dir: str, relative_path: str) -> bool:
        """
        Surgically extract a single file from the .mfdb.zip archive into the workspace.
        Used for recovery when an entity file is missing or corrupted.
        """
        mount_p = Path(mount_dir)
        lock_file = mount_p / ".mfdb_lock"
        if not lock_file.exists():
            return False

        with open(lock_file, "r") as f:
            lock_data = json.load(f)
        
        archive_path = lock_data.get("archive_path")
        if not archive_path or not os.path.exists(archive_path):
            return False

        try:
            with zipfile.ZipFile(archive_path, 'r') as zip_ref:
                # Check if file exists in zip
                if relative_path in zip_ref.namelist():
                    zip_ref.extract(relative_path, mount_dir)
                    return True
        except Exception as e:
            logging.debug(f"[MFDB_Core] Could not resurrect {relative_path} from archive: {e}")
        return False

    @staticmethod
    def unmount(mount_dir: str, cleanup: bool = True):
        """Release the lock and optionally delete the workspace."""
        mount_p = Path(mount_dir)
        lock_file = mount_p / ".mfdb_lock"
        if lock_file.exists():
            os.remove(lock_file)
        if cleanup and mount_p.exists():
            shutil.rmtree(mount_dir)

# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------

def mfdb_core_discover(file_path: str) -> str:
    """
    Identify the MFDB role of any file.
    Returns one of: 'manifest', 'entity', 'archive', 'standalone', 'corrupt'
    """
    p = Path(file_path)
    if not p.exists():
        raise MFDBCoreError(f"File not found: {file_path}", E_MFDB_CORE_MANIFEST_NOT_FOUND)

    if p.suffix == ".zip" and ".mfdb" in p.name:
        return "archive"

    try:
        doc = _load_json(file_path)
    except Exception as e:
        logging.warning(f"[MFDB_Core] Could not parse {file_path} as JSON during discovery, classifying as corrupt: {e}")
        return "corrupt"

    version  = doc.get("Format_Version", "")
    filename = p.name
    if version == "105a" and filename.endswith(".mfdb.bejson"):
        return "manifest"
    if version == "105" and doc.get("Parent_Hierarchy"):
        return "entity"
    return "standalone"

# ---------------------------------------------------------------------------
# Recovery & Repair (v1.21 Feature)
# ---------------------------------------------------------------------------

def mfdb_core_deep_verify(manifest_path: str) -> List[Dict[str, Any]]:
    """
    Performs a deep audit of the entire MFDB database.
    Checks for:
      - Positional integrity (field vs value length)
      - Type adherence (basic primitives)
      - Manifest-entity consistency (record counts)
      - Foreign key potential breakage (optional warnings)
    Returns a list of finding dicts.
    """
    findings = []
    manifest_doc = bejson_core_load_file(manifest_path)
    entries = _rows_as_dicts(manifest_doc)
    
    for entry in entries:
        entity_name = entry.get("entity_name")
        file_path_rel = entry.get("file_path")
        expected_count = entry.get("record_count")
        
        entity_path = _resolve_entity_path(manifest_path, file_path_rel)
        if not os.path.exists(entity_path):
            findings.append({"entity": entity_name, "error": "MISSING_FILE", "path": file_path_rel})
            continue
            
        try:
            entity_doc = bejson_core_load_file(entity_path)
            # 1. Check positional integrity
            fields = entity_doc.get("Fields", [])
            is_105 = entity_doc.get("Format_Version") in ("105", "105a")
            # 105-series rows carry one extra reserved record_uuid cell (see _bejson_core_abs_col)
            field_count = len(fields) + (1 if is_105 else 0)
            values = entity_doc.get("Values", [])
            actual_count = len(values)
            
            if expected_count is not None and expected_count != actual_count:
                findings.append({
                    "entity": entity_name, 
                    "warning": "COUNT_MISMATCH", 
                    "expected": expected_count, 
                    "actual": actual_count
                })
            
            for i, row in enumerate(values):
                if len(row) != field_count:
                    findings.append({
                        "entity": entity_name, 
                        "error": "POSITIONAL_VIOLATION", 
                        "row": i, 
                        "expected": field_count, 
                        "actual": len(row)
                    })
                
                if len(row) != field_count:
                    continue  # type checks are meaningless on a mis-sized row
                # 2. Basic Type verification (column-offset aware for 105-series)
                for j, f_def in enumerate(fields):
                    col = _bejson_core_abs_col(entity_doc, j)
                    val = row[col]
                    if val is None: continue
                    f_type = f_def.get("type")
                    if f_type == "integer" and not isinstance(val, int):
                         findings.append({"entity": entity_name, "warning": "TYPE_MISMATCH", "row": i, "field": fields[j]["name"], "expected": "integer", "actual": type(val).__name__})
                    elif f_type == "number" and not isinstance(val, (int, float)):
                         findings.append({"entity": entity_name, "warning": "TYPE_MISMATCH", "row": i, "field": fields[j]["name"], "expected": "number", "actual": type(val).__name__})
                    elif f_type == "boolean" and not isinstance(val, bool):
                         findings.append({"entity": entity_name, "warning": "TYPE_MISMATCH", "row": i, "field": fields[j]["name"], "expected": "boolean", "actual": type(val).__name__})

        except Exception as e:
            findings.append({"entity": entity_name, "error": "CORRUPT_JSON", "message": str(e)})
            
    return findings

def mfdb_core_self_heal(manifest_path: str) -> Dict[str, Any]:
    """
    Attempts to fix common issues identified by deep_verify.
    Actions:
      - Resyncs record_count in manifest.
      - Padds short records with nulls (Positional Repair).
      - Removes invalid records if necessary (Extreme measure).
    Returns a report of actions taken.
    """
    _mfdb_require_clean_journal(manifest_path)
    report = {"actions": [], "remaining_errors": []}
    findings = mfdb_core_deep_verify(manifest_path)
    
    needs_manifest_sync = False
    
    for f in findings:
        entity = f.get("entity")
        try:
            if f.get("warning") == "COUNT_MISMATCH":
                # FIX (N1): was f["actual"] - direct bracket access while
                # every other field in this loop uses .get(). A malformed
                # deep_verify() finding missing "actual" (or a race between
                # verify and heal) raised an unhandled KeyError that aborted
                # the whole self-heal pass mid-loop, leaving already-healed
                # findings healed but everything after silently unprocessed.
                # Now: skip this one finding and keep going, same as any
                # other per-finding failure below.
                actual = f.get("actual")
                if actual is None:
                    report["remaining_errors"].append(
                        f"Skipped COUNT_MISMATCH heal for {entity}: finding has no 'actual' value"
                    )
                    continue
                _update_manifest_record_count(manifest_path, entity, actual)
                report["actions"].append(f"Resynced record_count for {entity} to {actual}")

            elif f.get("error") == "POSITIONAL_VIOLATION":
                # Attempt repair
                entity_path = _get_entity_path(manifest_path, entity)
                try:
                    doc = bejson_core_load_file(entity_path)
                    if doc.get("Format_Version") in ("105", "105a"):
                        # Never guess which cell of a 105 row is missing/extra: padding or
                        # truncating can silently overwrite record_uuid or real data.
                        report["remaining_errors"].append(
                            f"{entity}: positional violation in a 105-series entity -- not auto-repaired "
                            f"(manual fix; self_heal only repairs 104-series rows)")
                        continue
                    field_count = len(doc["Fields"])
                    repaired = 0
                    for i, row in enumerate(doc["Values"]):
                        if len(row) < field_count:
                            doc["Values"][i] = row + [None] * (field_count - len(row))
                            repaired += 1
                        elif len(row) > field_count:
                            doc["Values"][i] = row[:field_count]
                            repaired += 1
                    if repaired > 0:
                        _write_entity_doc(doc, entity_path)
                        report["actions"].append(f"Repaired {repaired} positional violations in {entity}")
                except Exception as e:
                    report["remaining_errors"].append(f"Failed to repair {entity}: {str(e)}")

            elif f.get("error") == "MISSING_FILE":
                # Attempt resurrection
                mount_dir = os.path.dirname(os.path.abspath(manifest_path))
                fpath = f.get("path")
                if fpath is None:
                    report["remaining_errors"].append(f"Skipped resurrection for {entity}: finding has no 'path' value")
                    continue
                if MFDBArchive.resurrect_file(mount_dir, fpath):
                    report["actions"].append(f"Resurrected missing entity file: {fpath}")
                else:
                    report["remaining_errors"].append(f"Could not resurrect {entity}")

            elif f.get("error"):
                report["remaining_errors"].append(f"{entity}: {f.get('error')} - {f.get('message', '')}")
        except Exception as e:
            # FIX (N1, extended): any other unexpected shape of a single
            # finding can no longer abort the batch either - captured and
            # reported like any other heal failure, and the loop continues.
            report["remaining_errors"].append(f"Unexpected error healing finding for {entity}: {e}")

    return report

def _mfdb_core_repair_hierarchy(entity_path: str, new_hierarchy: str) -> bool:
    """Surgically update the Parent_Hierarchy header in a BEJSON 104 file."""
    try:
        doc = bejson_core_load_file(entity_path)
        doc["Parent_Hierarchy"] = new_hierarchy
        _write_entity_doc(doc, entity_path)
        return True
    except Exception as e:
        logging.debug(f"[MFDB_Core] Could not repair Parent_Hierarchy on {entity_path}: {e}")
        return False

def mfdb_core_smart_repair(manifest_path: str, error: MFDBValidationError) -> bool:
    """
    Attempt to automatically repair the MFDB workspace based on a validation error.
    Supported:
      - E_MFDB_ENTITY_NOT_FOUND (33): Resurrects from archive.
      - E_MFDB_BIDIRECTIONAL_FAIL (38) / E_MFDB_MANIFEST_NOT_FOUND (37): Patches Parent_Hierarchy.
    """
    _mfdb_require_clean_journal(manifest_path)
    mount_dir = os.path.dirname(os.path.abspath(manifest_path))
    ctx = error.context

    if error.code == E_MFDB_ENTITY_NOT_FOUND or error.code == 33:
        rel_path = ctx.get("file_path_rel")
        if rel_path:
            return MFDBArchive.resurrect_file(mount_dir, rel_path)

    if error.code == E_MFDB_BIDIRECTIONAL_FAIL or error.code == E_MFDB_MANIFEST_NOT_FOUND:
        entity_path = ctx.get("actual_path")
        new_hierarchy = ctx.get("suggested_hierarchy")
        # If suggested_hierarchy is missing but we are in a mount_dir, 
        # assume standard v1.21 structure
        if not new_hierarchy and entity_path:
             new_hierarchy = "../105a.mfdb.bejson"

        if entity_path and new_hierarchy:
            return _mfdb_core_repair_hierarchy(entity_path, new_hierarchy)

    return False

# ---------------------------------------------------------------------------
# Read operations
# ---------------------------------------------------------------------------

def mfdb_core_load_manifest(manifest_path: str) -> list[dict]:
    """
    Validate and load the manifest.
    Returns all manifest records as a list of field-name-keyed dicts.
    """
    mfdb_validator_validate_manifest(manifest_path)
    doc = _load_json(manifest_path)
    if not isinstance(doc, dict):
        raise MFDBCoreError(f"Failed to load manifest: {manifest_path} (not a dict)", E_MFDB_CORE_MANIFEST_NOT_FOUND)
    return _rows_as_dicts(doc)

def mfdb_core_load_entity(manifest_path: str, entity_name: str) -> list[dict]:
    """
    Load all records for a named entity.
    Returns a list of field-name-keyed dicts (dense - no null-padding).
    When Debug_Reads is enabled, logs a READ entry to the meta entity.
    """
    _t0 = time.monotonic()
    doc = _load_entity_doc(manifest_path, entity_name)
    if not isinstance(doc, dict):
        raise MFDBCoreError(f"Failed to load entity: {entity_name} (not a dict)", E_MFDB_CORE_ENTITY_NOT_FOUND)
    result = _rows_as_dicts(doc)
    _mfdb_meta_log(
        manifest_path, "READ", entity_name,
        field_name=None, field_exists=None,
        row_index=None, success=True,
        duration_ms=int((time.monotonic() - _t0) * 1000),
        notes=f"rows_returned={len(result)}",
        reads_only=True,
    )
    return result

def mfdb_core_get_entity_doc(manifest_path: str, entity_name: str) -> dict:
    """Return the raw BEJSON 104 document dict for a named entity."""
    return _load_entity_doc(manifest_path, entity_name)

def mfdb_core_get_stats(manifest_path: str) -> dict:
    """Return a summary statistics dict for the entire MFDB."""
    doc     = _load_json(manifest_path)
    entries = _rows_as_dicts(doc)

    entity_stats = []
    for entry in entries:
        resolved = _resolve_entity_path(manifest_path, entry["file_path"])
        if os.path.exists(resolved):
            edoc        = _load_json(resolved)
            rec_count   = len(edoc.get("Values", []))
            field_count = len(edoc.get("Fields", []))
        else:
            rec_count   = -1
            field_count = -1

        entity_stats.append({
            "entity_name":  entry["entity_name"],
            "file_path":    entry["file_path"],
            "record_count": rec_count,
            "field_count":  field_count,
            "primary_key":  entry.get("primary_key"),
        })

    return {
        "db_name":        doc.get("DB_Name", ""),
        "schema_version": doc.get("Schema_Version", ""),
        "entity_count":   len(entries),
        "entities":       entity_stats,
    }

# ---------------------------------------------------------------------------
# Query operations
# ---------------------------------------------------------------------------

def mfdb_core_query_entity(
    manifest_path: str,
    entity_name: str,
    predicate: Callable[[dict], bool],
) -> list[dict]:
    """Return all records from an entity for which predicate(record) is True."""
    records = mfdb_core_load_entity(manifest_path, entity_name)
    return [r for r in records if predicate(r)]

def mfdb_core_build_index(
    manifest_path: str,
    entity_name: str,
    field_name: str,
) -> dict:
    """Build an in-memory hash index on a field for fast lookups."""
    records = mfdb_core_load_entity(manifest_path, entity_name)
    return {r[field_name]: r for r in records if r.get(field_name) is not None}

def mfdb_core_join(
    manifest_path: str,
    from_entity:   str,
    to_entity:     str,
    from_fk:       str,
    to_pk:         str,
) -> list[dict]:
    """Cross-entity equi-join."""
    from_records = mfdb_core_load_entity(manifest_path, from_entity)
    to_index     = mfdb_core_build_index(manifest_path, to_entity, to_pk)

    results = []
    for record in from_records:
        fk_val = record.get(from_fk)
        target = to_index.get(fk_val, {})
        merged = dict(record)
        for k, v in target.items():
            merged[f"{to_entity}__{k}"] = v
        results.append(merged)

    return results

# ---------------------------------------------------------------------------
# Write operations
# ---------------------------------------------------------------------------

def mfdb_core_add_entity_record(
    manifest_path: str,
    entity_name:   str,
    values:        list,
    sync_count:    bool = True,
) -> dict:
    """Append a record to an entity file. Lock held for the full read-modify-write cycle."""
    _mfdb_require_clean_journal(manifest_path)
    _t0 = time.monotonic()
    _success = False
    entity_path = _get_entity_path(manifest_path, entity_name)
    try:
        with ResilientPIDLock(entity_path, timeout_seconds=10):
            doc = _load_entity_doc(manifest_path, entity_name)
            if not bejson_core_add_record(doc, values):
                raise BEJSONCoreError(f"Failed to add record to {entity_name}")
            _write_entity_doc(doc, entity_path)
            if sync_count:
                _update_manifest_record_count(manifest_path, entity_name, len(doc["Values"]))
        _success = True
        return doc
    finally:
        _mfdb_meta_log(
            manifest_path, "ADD", entity_name,
            field_name=None, field_exists=None,
            row_index=None, success=_success,
            duration_ms=int((time.monotonic() - _t0) * 1000),
            notes="" if _success else "add_record returned False",
        )

def mfdb_core_remove_entity_record(
    manifest_path: str,
    entity_name:   str,
    record_index:  int,
    sync_count:    bool = True,
) -> dict:
    """Remove a record at record_index from an entity file. Lock held for the full read-modify-write cycle."""
    _mfdb_require_clean_journal(manifest_path)
    _t0 = time.monotonic()
    _success = False
    entity_path = _get_entity_path(manifest_path, entity_name)
    try:
        with ResilientPIDLock(entity_path, timeout_seconds=10):
            doc = _load_entity_doc(manifest_path, entity_name)
            if not bejson_core_remove_record(doc, record_index):
                raise BEJSONCoreError(f"Failed to remove record {record_index} from {entity_name}")
            _write_entity_doc(doc, entity_path)
            if sync_count:
                _update_manifest_record_count(manifest_path, entity_name, len(doc["Values"]))
        _success = True
        return doc
    finally:
        _mfdb_meta_log(
            manifest_path, "REMOVE", entity_name,
            field_name=None, field_exists=None,
            row_index=record_index, success=_success,
            duration_ms=int((time.monotonic() - _t0) * 1000),
            notes="",
        )

def mfdb_core_update_entity_record(
    manifest_path: str,
    entity_name:   str,
    record_index:  int,
    field_name:    str,
    new_value:     Any,
) -> dict:
    """Update a single named field in a specific record. Lock held for the full read-modify-write cycle."""
    _mfdb_require_clean_journal(manifest_path)
    _t0 = time.monotonic()
    _success = False
    _field_exists = None
    entity_path = _get_entity_path(manifest_path, entity_name)
    try:
        with ResilientPIDLock(entity_path, timeout_seconds=10):
            doc = _load_entity_doc(manifest_path, entity_name)
            if not isinstance(doc, dict):
                raise BEJSONCoreError(f"Malformed entity doc for {entity_name}")
            _field_exists = any(f["name"] == field_name for f in doc.get("Fields", []))
            if not bejson_core_update_field(doc, record_index, field_name, new_value):
                raise BEJSONCoreError(f"Failed to update field '{field_name}' in {entity_name}")
            _write_entity_doc(doc, entity_path)
        _success = True
        return doc
    finally:
        _mfdb_meta_log(
            manifest_path, "UPDATE", entity_name,
            field_name=field_name, field_exists=_field_exists,
            row_index=record_index, success=_success,
            duration_ms=int((time.monotonic() - _t0) * 1000),
            notes="" if _field_exists else f"SCHEMA DRIFT: field '{field_name}' not in Fields[]",
        )

def mfdb_core_update_entity_record_bulk(
    manifest_path: str,
    entity_name:   str,
    record_index:  int,
    updates:       Dict[str, Any],
) -> dict:
    """Update multiple named fields in a specific record. Lock held for the full read-modify-write cycle."""
    _mfdb_require_clean_journal(manifest_path)
    _t0 = time.monotonic()
    _success = False
    _missing_fields: list = []
    entity_path = _get_entity_path(manifest_path, entity_name)
    try:
        with ResilientPIDLock(entity_path, timeout_seconds=10):
            doc = _load_entity_doc(manifest_path, entity_name)
            if not isinstance(doc, dict):
                raise BEJSONCoreError(f"Malformed entity doc for {entity_name}")
            _known = {f["name"] for f in doc.get("Fields", [])}
            _missing_fields = [k for k in updates if k not in _known]
            for field_name, new_value in updates.items():
                if not bejson_core_update_field(doc, record_index, field_name, new_value):
                    raise BEJSONCoreError(f"Failed to update field '{field_name}' in {entity_name}")
            _write_entity_doc(doc, entity_path)
        _success = True
        return doc
    finally:
        _notes = (f"SCHEMA DRIFT: unknown fields {_missing_fields}" if _missing_fields else "")
        _mfdb_meta_log(
            manifest_path, "UPDATE_BULK", entity_name,
            field_name=",".join(updates.keys()),
            field_exists=(len(_missing_fields) == 0),
            row_index=record_index, success=_success,
            duration_ms=int((time.monotonic() - _t0) * 1000),
            notes=_notes,
        )

# ---------------------------------------------------------------------------
# Manifest sync
# ---------------------------------------------------------------------------

def mfdb_core_sync_manifest_count(manifest_path: str, entity_name: str) -> int:
    """Re-count actual rows in an entity file and update the manifest."""
    _mfdb_require_clean_journal(manifest_path)
    entity_path = _get_entity_path(manifest_path, entity_name)
    edoc        = _load_json(entity_path)
    count       = len(edoc.get("Values", []))
    _update_manifest_record_count(manifest_path, entity_name, count)
    return count

def mfdb_core_sync_all_counts(manifest_path: str) -> dict:
    """Sync record_count for every entity listed in the manifest."""
    _mfdb_require_clean_journal(manifest_path)
    entries = _get_manifest_entries(manifest_path)
    results = {}
    for entry in entries:
        name = entry["entity_name"]
        results[name] = mfdb_core_sync_manifest_count(manifest_path, name)
    return results

# ---------------------------------------------------------------------------
# Database creation
# ---------------------------------------------------------------------------

def mfdb_core_create_entity_file(
    manifest_path:  str,
    entity_name:    str,
    fields:         list[dict],
    description:    str = "",
    primary_key:    str = "",
    schema_version: str = "1.0",
    file_path_rel:  str = "",
    format_version: str = "105",
) -> str:
    """Create a new entity file and register it in an existing manifest.
    format_version defaults to "104" -- existing behavior, byte-for-byte
    unchanged. Pass "105" to create a 105-series entity instead: every field
    gets a field_uuid stamped on creation (required for uuid-addressed CRUD
    and Ref_Integrity FK resolution)."""
    if format_version != "105":
        raise MFDBCoreError(
            f"format_version must be '105', got {format_version!r}",
            E_MFDB_CORE_INVALID_OPERATION,
        )
    _mfdb_require_clean_journal(manifest_path)
    manifest_dir = os.path.dirname(os.path.abspath(manifest_path))

    if not file_path_rel:
        file_path_rel = f"data/{entity_name.lower()}.bejson"

    resolved = os.path.normpath(os.path.join(manifest_dir, file_path_rel))
    os.makedirs(os.path.dirname(resolved), exist_ok=True)

    entity_dir         = os.path.dirname(resolved)
    rel_to_manifest    = os.path.relpath(manifest_path, entity_dir)

    doc_fields = fields
    if format_version == "105":
        doc_fields = [{**f, "field_uuid": f.get("field_uuid") or str(uuid.uuid4())} for f in fields]

    entity_doc = {
        "Format":           "BEJSON",
        "Format_Version":   format_version,
        "Format_Creator":   "Elton Boehnen",
        "Parent_Hierarchy": rel_to_manifest,
        "Records_Type":     [entity_name],
        "Fields":           doc_fields,
        "Values":           [],
    }
    _write_entity_doc(entity_doc, resolved)

    manifest_doc = _load_json(manifest_path)
    fn_list      = [f["name"] for f in manifest_doc["Fields"]]

    new_row = [str(uuid.uuid4())]
    for fn in fn_list:
        if   fn == "entity_name":    new_row.append(entity_name)
        elif fn == "file_path":      new_row.append(file_path_rel)
        elif fn == "description":    new_row.append(description or None)
        elif fn == "record_count":   new_row.append(0)
        elif fn == "schema_version": new_row.append(schema_version)
        elif fn == "primary_key":    new_row.append(primary_key or None)
        else:                        new_row.append(None)

    manifest_doc["Values"].append(new_row)
    _write_manifest_doc(manifest_doc, manifest_path)

    return resolved

def mfdb_core_create_database(
    root_dir:       str,
    db_name:        str,
    entities:       list[dict],
    db_description: str = "",
    schema_version: str = "1.0.0",
    author:         str = "Elton Boehnen",
    mfdb_version:   str = "1.40",
    network_role:   str = "Master",
    debug_mode:     bool = False,
    debug_row_cap:  int  = 500,
    debug_reads:    bool = False,
) -> str:
    """
    Create a new MFDB from scratch.
    debug_mode=True auto-creates a meta-{uuid} entity and activates write/read
    audit logging. Zero overhead when False.
    """
    root = Path(root_dir)
    root.mkdir(parents=True, exist_ok=True)
    is_legacy_131 = str(mfdb_version).startswith("1.3")
    manifest_fname = "104a.mfdb.bejson" if is_legacy_131 else "105a.mfdb.bejson"
    manifest_fmt = "104a" if is_legacy_131 else "105a"
    manifest_path = str(root / manifest_fname)

    manifest_fields = [
        {"name": "entity_name",    "type": "string",  **({} if is_legacy_131 else {"field_uuid": str(uuid.uuid4())})},
        {"name": "file_path",      "type": "string",  **({} if is_legacy_131 else {"field_uuid": str(uuid.uuid4())})},
        {"name": "description",    "type": "string",  **({} if is_legacy_131 else {"field_uuid": str(uuid.uuid4())})},
        {"name": "record_count",   "type": "integer", **({} if is_legacy_131 else {"field_uuid": str(uuid.uuid4())})},
        {"name": "schema_version", "type": "string",  **({} if is_legacy_131 else {"field_uuid": str(uuid.uuid4())})},
        {"name": "primary_key",    "type": "string",  **({} if is_legacy_131 else {"field_uuid": str(uuid.uuid4())})},
    ]

    manifest_values     = []
    entity_defs_to_file = []

    for entity in entities:
        name   = entity["name"]
        fp_rel = entity.get("file_path", f"data/{name.lower()}.bejson")
        desc   = entity.get("description", "")
        pk     = entity.get("primary_key", "")
        sv     = entity.get("schema_version", "1.0")
        fields = entity["fields"]
        fver   = entity.get("format_version", "104" if is_legacy_131 else "105")
        if fver not in ("104", "105"):
            raise MFDBCoreError(
                f"Entity '{name}': format_version must be '104' or '105', got {fver!r}",
                E_MFDB_CORE_INVALID_OPERATION,
            )

        row_base = [name, fp_rel, desc or None, 0, sv, pk or None]
        manifest_values.append(row_base if is_legacy_131 else [str(uuid.uuid4()), *row_base])
        entity_defs_to_file.append((name, fp_rel, fields, fver))

    created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    manifest_doc = {
        "Format":          "BEJSON",
        "Format_Version":  manifest_fmt,
        "Format_Creator":  "Elton Boehnen",
        "MFDB_Version":    mfdb_version,
        "Network_Role": network_role,
        "DB_Name":         db_name,
        "DB_Description":  db_description,
        "Schema_Version":  schema_version,
        "Author":          author,
        "Created_At":      created_at,
        "Records_Type":    ["mfdb"],
        "Fields":          manifest_fields,
        "Values":          manifest_values,
    }

    _write_manifest_doc(manifest_doc, manifest_path)

    for entity_name, fp_rel, fields, fver in entity_defs_to_file:
        resolved   = os.path.normpath(os.path.join(root_dir, fp_rel))
        entity_dir = os.path.dirname(resolved)
        os.makedirs(entity_dir, exist_ok=True)

        rel_to_manifest = os.path.relpath(manifest_path, entity_dir)

        doc_fields = fields
        if fver == "105":
            doc_fields = [{**f, "field_uuid": f.get("field_uuid") or str(uuid.uuid4())} for f in fields]

        entity_doc = {
            "Format":           "BEJSON",
            "Format_Version":   fver,
            "Format_Creator":   "Elton Boehnen",
            "Parent_Hierarchy": rel_to_manifest,
            "Records_Type":     [entity_name],
            "Fields":           doc_fields,
            "Values":           [],
        }
        _write_entity_doc(entity_doc, resolved)

    if debug_mode:
        mfdb_core_enable_debug(manifest_path, row_cap=debug_row_cap, debug_reads=debug_reads)

    return manifest_path

# ---------------------------------------------------------------------------
# 105-series Referential Integrity (Phase 6, 2026-08-19)
# Additive only. Everything below gates on Format_Version == 105/105a/105db
# and either raises E_MFDB_CORE_INVALID_OPERATION up front (the *_105 CRUD
# entry points) or is simply never reached (the private FK-walk helpers,
# which only scan entities that already ARE 105-series). Nothing above this
# section -- the entire 104-series CRUD path -- is touched by any of it.
# ---------------------------------------------------------------------------

VERSION = "3.0.4"
RELATIONAL_ID = "4f8b2d19-6c3a-4e7f-9b5d-1a2c8e4f7b31"
_105_SERIES = ("105", "105a")


def mfdb_core_enable_ref_integrity(manifest_path: str) -> None:
    """Turn on FK enforcement for this MFDB. Same convention as
    mfdb_core_enable_debug(): a manifest custom header (Ref_Integrity),
    checked live on every *_105 write/delete call. Zero overhead when off,
    and has no effect at all on 104-series entities regardless of setting."""
    _mfdb_require_clean_journal(manifest_path)
    doc = _load_json(manifest_path)
    doc["Ref_Integrity"] = "true"
    _write_manifest_doc(doc, manifest_path)


def mfdb_core_disable_ref_integrity(manifest_path: str) -> None:
    _mfdb_require_clean_journal(manifest_path)
    doc = _load_json(manifest_path)
    doc["Ref_Integrity"] = "false"
    _write_manifest_doc(doc, manifest_path)


def _mfdb_ref_integrity_enabled(manifest_path: str) -> bool:
    doc = _load_json(manifest_path)
    return doc.get("Ref_Integrity") == "true"


def _mfdb_get_fk_fields(entity_doc: dict) -> list:
    """Every Field in this entity that declares fk_target_entity."""
    return [f for f in entity_doc.get("Fields", []) if f.get("fk_target_entity")]


def _mfdb_validate_fk_field_def(fk_field: dict, manifest_path: str, from_entity: str) -> None:
    on_delete = fk_field.get("fk_on_delete", "restrict")
    if on_delete not in ("restrict", "cascade", "null"):
        raise MFDBCoreError(
            f"{from_entity}.{fk_field['name']}: fk_on_delete must be restrict/cascade/null, "
            f"got {on_delete!r}",
            E_MFDB_FK_INVALID_ON_DELETE,
        )
    target = fk_field["fk_target_entity"]
    entries = _get_manifest_entries(manifest_path)
    if not any(e.get("entity_name") == target for e in entries):
        raise MFDBCoreError(
            f"{from_entity}.{fk_field['name']}: fk_target_entity {target!r} is not "
            f"registered in this manifest",
            E_MFDB_FK_TARGET_ENTITY_UNKNOWN,
        )


def _mfdb_check_fk_write(manifest_path: str, from_entity: str, fk_field: dict, value: Any) -> None:
    """Write-time exists-check for one FK field's value. None always passes
    (nullable FK -- 'not set yet' is always valid)."""
    if value is None:
        return
    _mfdb_validate_fk_field_def(fk_field, manifest_path, from_entity)
    target = fk_field["fk_target_entity"]
    target_doc = _load_entity_doc(manifest_path, target)
    if target_doc.get("Format_Version") not in _105_SERIES:
        raise MFDBCoreError(
            f"{from_entity}.{fk_field['name']}: fk_target_entity {target!r} is not a "
            f"105-series entity -- cannot resolve a record_uuid against it",
            E_MFDB_FK_TARGET_ENTITY_UNKNOWN,
        )
    if _bejson_core_find_row_by_uuid(target_doc, value) is None:
        raise MFDBCoreError(
            f"{from_entity}.{fk_field['name']}: {value!r} does not exist in {target}",
            E_MFDB_FK_UNRESOLVED,
        )


def _mfdb_check_fk_writes_for_row(manifest_path: str, entity_name: str, entity_doc: dict, values: list) -> None:
    """values is the caller-supplied row WITHOUT the record_uuid prefix,
    ordered exactly like Fields (matching bejson_core_add_record_105's own
    contract). For 105db, values[0] is the Record_Type_Parent discriminator
    and Fields[0] is Record_Type_Parent, so values[i] <-> Fields[i] for every
    i with no shift. Checks every declared FK field present in the row before
    the row is ever written."""
    fk_fields = _mfdb_get_fk_fields(entity_doc)
    if not fk_fields:
        return
    fields = entity_doc.get("Fields", [])
    for fk_field in fk_fields:
        idx = next((i for i, f in enumerate(fields) if f["name"] == fk_field["name"]), None)
        if idx is None or idx >= len(values):
            continue
        _mfdb_check_fk_write(manifest_path, entity_name, fk_field, values[idx])


def _mfdb_find_referencing_rows(manifest_path: str, target_entity: str, target_record_uuid: str) -> list:
    """Cross-entity scan: every (entity_name, fk_field_name, referencing_record_uuid)
    where some OTHER 105-series entity's declared FK field points at
    target_record_uuid in target_entity."""
    results = []
    for entry in _get_manifest_entries(manifest_path):
        entity_name = entry.get("entity_name")
        # Fail closed: an unreadable entity may hold references, so let the error propagate.
        doc = _load_entity_doc(manifest_path, entity_name)
        if doc.get("Format_Version") not in _105_SERIES:
            continue
        fk_fields = [f for f in _mfdb_get_fk_fields(doc) if f["fk_target_entity"] == target_entity]
        if not fk_fields:
            continue
        uuid_col = 0
        for fk_field in fk_fields:
            col = bejson_core_resolve_field_index(doc, fk_field["name"])
            for row in doc.get("Values", []):
                if entity_name == target_entity and row[uuid_col] == target_record_uuid:
                    continue  # a row never blocks its own delete
                if len(row) > col and row[col] == target_record_uuid:
                    results.append((entity_name, fk_field["name"], row[uuid_col]))
    return results


def mfdb_core_check_entity_droppable(manifest_path: str, entity_name: str) -> list:
    """Read-only: returns every (referencing_entity, fk_field_name,
    referencing_record_uuid) tuple where some OTHER entity's FK schema
    targets entity_name -- i.e. every reason this entity is NOT safely
    droppable. Empty list means it's safe to drop. Does not itself drop
    anything; there is no entity-drop function in this library yet -- this
    is the integrity check a future one should call first."""
    results = []
    for entry in _get_manifest_entries(manifest_path):
        other_name = entry.get("entity_name")
        if other_name == entity_name:
            continue
        doc = _load_entity_doc(manifest_path, other_name)
        fk_fields = [f for f in _mfdb_get_fk_fields(doc) if f["fk_target_entity"] == entity_name]
        if fk_fields:
            uuid_col = 0
            for fk_field in fk_fields:
                for row in doc.get("Values", []):
                    if len(row) > uuid_col:
                        results.append((other_name, fk_field["name"], row[uuid_col]))
    return results


def _mfdb_write_cell_105(manifest_path: str, entity_name: str, record_uuid: str, field_name: str, value: Any) -> None:
    entity_path = _get_entity_path(manifest_path, entity_name)
    with _mfdb_acquire_sorted_locks([entity_path], timeout_seconds=10):
        doc = _load_entity_doc(manifest_path, entity_name)
        field_uuid = next(f["field_uuid"] for f in doc["Fields"] if f["name"] == field_name)
        bejson_core_write_cell(doc, record_uuid, field_uuid, value)
        _write_entity_doc(doc, entity_path)


def _mfdb_delete_record_105_raw(manifest_path: str, entity_name: str, record_uuid: str, sync_count: bool = True) -> None:
    entity_path = _get_entity_path(manifest_path, entity_name)
    with _mfdb_acquire_sorted_locks([entity_path], timeout_seconds=10):
        doc = _load_entity_doc(manifest_path, entity_name)
        bejson_core_delete_record(doc, record_uuid)
        _write_entity_doc(doc, entity_path)
        if sync_count:
            _update_manifest_record_count(manifest_path, entity_name, len(doc["Values"]))


def _mfdb_plan_cascade_delete(
    manifest_path: str, entity_name: str, record_uuid: str,
    in_path: set, deleted: set, ops: list,
) -> None:
    """PHASE 1 of a cascade delete: pure in-memory traversal, ZERO disk writes.

    Resolves every row that references (entity_name, record_uuid) per its FK's
    fk_on_delete and appends the resulting operations to `ops` in a safe
    execution order (children before parents):
        ("null",   entity, record_uuid, fk_field_name)
        ("delete", entity, record_uuid)
    A restrict violation or a genuine cascade cycle raises BEFORE anything has
    been touched, so a refused delete can never leave partial damage behind.

    in_path  : the keys on the CURRENT recursion path (true cycle detection;
               a record reached twice via two different parents -- a diamond --
               is legitimate and is planned once, not reported as a cycle).
    deleted  : keys already scheduled for deletion (dedupe across branches)."""
    key = (entity_name, record_uuid)
    if key in in_path:
        raise MFDBCoreError(
            f"Cascade cycle detected: {entity_name}#{record_uuid} revisited during cascade delete",
            E_MFDB_FK_CASCADE_CYCLE,
        )
    in_path.add(key)
    try:
        for ref_entity, fk_field_name, ref_record_uuid in _mfdb_find_referencing_rows(
            manifest_path, entity_name, record_uuid
        ):
            ref_key = (ref_entity, ref_record_uuid)
            if ref_key in deleted:
                continue  # already scheduled for deletion; its FK is moot
            ref_doc = _load_entity_doc(manifest_path, ref_entity)
            fk_field = next(f for f in ref_doc["Fields"] if f["name"] == fk_field_name)
            on_delete = fk_field.get("fk_on_delete", "restrict")

            if on_delete == "restrict":
                raise MFDBCoreError(
                    f"Cannot delete {entity_name}#{record_uuid}: restricted by "
                    f"{ref_entity}.{fk_field_name} -> record {ref_record_uuid}",
                    E_MFDB_FK_RESTRICT_VIOLATION,
                )
            elif on_delete == "null":
                ops.append(("null", ref_entity, ref_record_uuid, fk_field_name))
            elif on_delete == "cascade":
                _mfdb_plan_cascade_delete(manifest_path, ref_entity, ref_record_uuid, in_path, deleted, ops)
                if ref_key not in deleted:
                    deleted.add(ref_key)
                    ops.append(("delete", ref_entity, ref_record_uuid))
            else:
                raise MFDBCoreError(
                    f"{ref_entity}.{fk_field_name}: fk_on_delete must be restrict/cascade/null, got {on_delete!r}",
                    E_MFDB_FK_INVALID_ON_DELETE,
                )
    finally:
        in_path.discard(key)


def _mfdb_journal_path_for(paths: list) -> Optional[str]:
    for p in paths:
        if p and os.path.isfile(p) and not p.lower().endswith(".zip"):
            return f"{os.path.abspath(p)}.mfdb_tx_journal.json"
    return None


def _mfdb_snapshot_files(paths: list) -> dict:
    """Chunk-streamed (64KB) file-backed snapshot of every regular file in
    `paths`, persisted to a per-tx journal directory + manifest
    (.mfdb_tx_journal.json) before any cascade mutation begins so peak RAM
    stays O(1) while supporting automatic crash recovery.
    Targets and blob names are stored relative to the DB root / blob dir so
    recovery works from any working directory or after moving the DB folder."""
    snap = {}
    disk_blobs = {}
    jpath = _mfdb_journal_path_for(paths)
    jdir = (jpath + ".blobs") if jpath else None
    real_root = os.path.realpath(os.path.dirname(jpath)) if jpath else None
    if jdir:
        os.makedirs(jdir, exist_ok=True)
    idx = 0
    for path in paths:
        if not path or not os.path.isfile(path):
            continue
        real_p = os.path.realpath(path)
        if real_p in snap:
            continue
        if jdir and real_root:
            if not real_p.startswith(real_root + os.sep):
                raise MFDBCoreError(
                    f"Journal snapshot target outside DB root: {path}",
                    E_MFDB_CORE_WRITE_FAILED,
                )
            blob_name = f"snap_{idx}.bak"
            blob_path = os.path.join(jdir, blob_name)
            idx += 1
            with open(real_p, "rb") as src_fh, open(blob_path, "wb") as dst_fh:
                shutil.copyfileobj(src_fh, dst_fh, length=65536)
                dst_fh.flush()
                os.fsync(dst_fh.fileno())
            snap[real_p] = blob_path
            rel_target = os.path.relpath(real_p, real_root).replace(os.sep, "/")
            disk_blobs[rel_target] = blob_name
        else:
            with open(real_p, "rb") as fh:
                snap[real_p] = fh.read()
    if jpath and disk_blobs:
        try:
            parent_dir = os.path.dirname(jpath) or "."
            fd, tmp = tempfile.mkstemp(dir=parent_dir, suffix=".journal_tmp")
            payload = {"__format__": "file_blobs_v2", "blobs": disk_blobs}
            with os.fdopen(fd, "w", encoding="utf-8") as jfh:
                json.dump(payload, jfh)
                jfh.flush()
                os.fsync(jfh.fileno())
            os.replace(tmp, jpath)
        except Exception as exc:
            raise MFDBCoreError(f"Could not write tx journal {jpath}: {exc}", E_MFDB_CORE_WRITE_FAILED)
    return snap


def _mfdb_clear_journal(paths: list) -> None:
    """Removes the on-disk write-ahead rollback journal and blob dir after commit."""
    jpath = _mfdb_journal_path_for(paths)
    if jpath:
        if os.path.exists(jpath):
            try:
                os.unlink(jpath)
            except OSError:
                pass
        jdir = jpath + ".blobs"
        if os.path.isdir(jdir):
            shutil.rmtree(jdir, ignore_errors=True)


def _mfdb_restore_files(snap: dict, paths: Optional[list] = None) -> bool:
    """Atomically put every snapshotted file back byte-for-byte with 64KB
    chunked streaming + file/directory fsync, then unlink the rollback journal."""
    ok = True
    for path, data in snap.items():
        try:
            if isinstance(data, str) and not os.path.isfile(data):
                raise FileNotFoundError(f"backup blob missing: {data}")
            pdir = os.path.dirname(os.path.abspath(path)) or "."
            fd, tmp = tempfile.mkstemp(dir=pdir, suffix=".rollback")
            try:
                with os.fdopen(fd, "wb") as fh:
                    if isinstance(data, str) and os.path.isfile(data):
                        with open(data, "rb") as src_fh:
                            shutil.copyfileobj(src_fh, fh, length=65536)
                    elif isinstance(data, (bytes, bytearray)):
                        fh.write(data)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(tmp, path)
                if os.name != "nt":
                    try:
                        dfd = os.open(pdir, os.O_RDONLY)
                        try:
                            os.fsync(dfd)
                        finally:
                            os.close(dfd)
                    except OSError:
                        pass
            except Exception:
                if os.path.exists(tmp):
                    os.unlink(tmp)
                raise
        except Exception as exc:
            ok = False
            logging.error("[MFDB_CORE] Rollback failed for %s: %s", path, exc)
    if ok:  # keep the journal and blobs for a later retry if any file failed
        _mfdb_clear_journal(paths or list(snap.keys()))
    return ok


def mfdb_core_recover_journal(manifest_path: str) -> bool:
    """Rolls back an interrupted cascade from its on-disk journal. Returns True
    if files were restored, False if there is no journal or it cannot be applied
    (the journal is then left in place)."""
    manifest_abs = os.path.abspath(manifest_path)
    jpath = f"{manifest_abs}.mfdb_tx_journal.json"
    if not os.path.isfile(jpath):
        return False
    root = os.path.dirname(manifest_abs)
    try:
        lock_targets = [manifest_abs] + [
            _get_entity_path(manifest_abs, e["entity_name"]) for e in _get_manifest_entries(manifest_abs)
        ]
    except Exception as exc:
        logging.warning("[MFDB_CORE] Manifest unreadable during recovery, locking it alone: %s", exc)
        lock_targets = [manifest_abs]
    try:
        with _mfdb_acquire_sorted_locks(lock_targets, timeout_seconds=10):
            if not os.path.isfile(jpath):
                return False  # the owning transaction finished while we waited
            with open(jpath, "r", encoding="utf-8") as jfh:
                payload = json.load(jfh)
            if payload.get("__format__") != "file_blobs_v2":
                raise ValueError("unknown journal format")
            blobs = payload["blobs"]
            real_root = os.path.realpath(root)
            real_blobs = os.path.realpath(jpath + ".blobs")
            resolved_blobs = {}
            for raw_target, raw_blob in blobs.items():
                if not isinstance(raw_target, str) or not isinstance(raw_blob, str):
                    raise ValueError("journal entry must map string target to string blob")
                target_cand = raw_target if os.path.isabs(raw_target) else os.path.join(real_root, raw_target)
                resolved_target = os.path.realpath(target_cand)
                if not resolved_target.startswith(real_root + os.sep):
                    raise ValueError(f"journal target outside DB root: {raw_target}")
                blob_cand = raw_blob if os.path.isabs(raw_blob) else os.path.join(real_blobs, raw_blob)
                resolved_blob = os.path.realpath(blob_cand)
                if not resolved_blob.startswith(real_blobs + os.sep) or not os.path.isfile(resolved_blob):
                    raise ValueError(f"journal blob missing or misplaced: {raw_blob}")
                resolved_blobs[resolved_target] = resolved_blob
            return _mfdb_restore_files(resolved_blobs, [manifest_abs])
    except Exception as exc:
        logging.error("[MFDB_CORE] Journal recovery failed for %s: %s", jpath, exc)
        return False


def _mfdb_require_clean_journal(manifest_path: str) -> None:
    """Pre-write gate: recover any interrupted transaction, or refuse to write."""
    jpath = f"{os.path.abspath(manifest_path)}.mfdb_tx_journal.json"
    if os.path.isfile(jpath) and not mfdb_core_recover_journal(manifest_path) and os.path.isfile(jpath):
        raise MFDBCoreError(f"Unrecovered transaction journal: {jpath}", E_MFDB_CORE_WRITE_FAILED)


def _mfdb_apply_cascade_ops(manifest_path: str, ops: list, deleted: set) -> None:
    """PHASE 2: execute a plan produced by _mfdb_plan_cascade_delete."""
    for op in ops:
        if op[0] == "null":
            if (op[1], op[2]) in deleted:
                continue  # row is being deleted anyway
            _mfdb_write_cell_105(manifest_path, op[1], op[2], op[3], None)
        else:
            _mfdb_delete_record_105_raw(manifest_path, op[1], op[2])


def _mfdb_cascade_delete_dependents(manifest_path: str, entity_name: str, record_uuid: str, visited: set = None) -> None:
    """Resolves every OTHER row across the MFDB that references
    (entity_name, record_uuid), per each referencing FK's declared
    fk_on_delete. Does NOT delete (entity_name, record_uuid) itself -- the
    caller does that after this returns cleanly."""
    ops: list = []
    deleted: set = set()
    _mfdb_plan_cascade_delete(manifest_path, entity_name, record_uuid, set(), deleted, ops)
    if not ops:
        return
    touched = [manifest_path] + [_get_entity_path(manifest_path, name) for name in {op[1] for op in ops}]
    snap = _mfdb_snapshot_files(touched)
    try:
        _mfdb_apply_cascade_ops(manifest_path, ops, deleted)
        _mfdb_clear_journal(touched)
    except Exception:
        _mfdb_restore_files(snap, touched)
        raise


def mfdb_core_add_entity_record_105(manifest_path: str, entity_name: str, values: list, sync_count: bool = True) -> dict:
    """105-series, uuid-addressed add (bejson_core_add_record_105 under the
    hood). If Ref_Integrity is on, every declared FK field's value in this
    row is checked against its target entity BEFORE the write -- an
    unresolvable FK raises and nothing is written. 104-series entities:
    raises E_MFDB_CORE_INVALID_OPERATION; use mfdb_core_add_entity_record()
    instead, which is completely unaffected by any of this."""
    _mfdb_require_clean_journal(manifest_path)
    _t0 = time.monotonic()
    _success = False
    entity_path = _get_entity_path(manifest_path, entity_name)
    try:
        lock_targets = [manifest_path, entity_path]
        try:
            _pre_doc = _load_entity_doc(manifest_path, entity_name)
            for _f in _pre_doc.get("Fields", []):
                _tgt = _f.get("fk_target_entity")
                if _tgt:
                    lock_targets.append(_get_entity_path(manifest_path, _tgt))
        except Exception as _pre_exc:
            logging.warning("[MFDB] Pre-scan lock target resolution failed for %s: %s", entity_name, _pre_exc)
        with _mfdb_acquire_sorted_locks(lock_targets, timeout_seconds=10):
            doc = _load_entity_doc(manifest_path, entity_name)
            if doc.get("Format_Version") not in _105_SERIES:
                raise MFDBCoreError(
                    f"{entity_name} is {doc.get('Format_Version')!r}, not 105-series -- "
                    f"use mfdb_core_add_entity_record() for 104-series entities",
                    E_MFDB_CORE_INVALID_OPERATION,
                )
            if _mfdb_ref_integrity_enabled(manifest_path):
                _mfdb_check_fk_writes_for_row(manifest_path, entity_name, doc, values)
            bejson_core_add_record_105(doc, values)
            _write_entity_doc(doc, entity_path)
            if sync_count:
                _update_manifest_record_count(manifest_path, entity_name, len(doc["Values"]))
        _success = True
        return doc
    finally:
        _mfdb_meta_log(
            manifest_path, "ADD_105", entity_name,
            field_name=None, field_exists=None,
            row_index=None, success=_success,
            duration_ms=int((time.monotonic() - _t0) * 1000),
            notes="" if _success else "add_record_105 failed",
        )


def mfdb_core_update_entity_record_105(
    manifest_path: str, entity_name: str, record_uuid: str, field_name: str, new_value: Any,
) -> dict:
    """105-series, uuid-addressed field update (bejson_core_write_cell under
    the hood). If field_name is a declared FK and Ref_Integrity is on, the
    new value is checked against the FK's target entity before the write."""
    _mfdb_require_clean_journal(manifest_path)
    _t0 = time.monotonic()
    _success = False
    _field_exists = None
    entity_path = _get_entity_path(manifest_path, entity_name)
    try:
        lock_targets = [entity_path]
        try:
            _pre_doc = _load_entity_doc(manifest_path, entity_name)
            for _f in _pre_doc.get("Fields", []):
                if _f.get("name") == field_name and _f.get("fk_target_entity"):
                    lock_targets.append(_get_entity_path(manifest_path, _f["fk_target_entity"]))
        except Exception as _pre_exc:
            logging.warning("[MFDB] Pre-scan lock target resolution failed for %s: %s", entity_name, _pre_exc)
        with _mfdb_acquire_sorted_locks(lock_targets, timeout_seconds=10):
            doc = _load_entity_doc(manifest_path, entity_name)
            if doc.get("Format_Version") not in _105_SERIES:
                raise MFDBCoreError(
                    f"{entity_name} is {doc.get('Format_Version')!r}, not 105-series -- "
                    f"use mfdb_core_update_entity_record() for 104-series entities",
                    E_MFDB_CORE_INVALID_OPERATION,
                )
            field_def = next((f for f in doc.get("Fields", []) if f["name"] == field_name), None)
            _field_exists = field_def is not None
            if not _field_exists:
                raise MFDBCoreError(f"Field '{field_name}' not in {entity_name}", E_MFDB_CORE_INVALID_OPERATION)

            if _mfdb_ref_integrity_enabled(manifest_path) and field_def.get("fk_target_entity"):
                _mfdb_check_fk_write(manifest_path, entity_name, field_def, new_value)

            bejson_core_write_cell(doc, record_uuid, field_def["field_uuid"], new_value)
            _write_entity_doc(doc, entity_path)
        _success = True
        return doc
    finally:
        _mfdb_meta_log(
            manifest_path, "UPDATE_105", entity_name,
            field_name=field_name, field_exists=_field_exists,
            row_index=None, success=_success,
            duration_ms=int((time.monotonic() - _t0) * 1000),
            notes="" if _success else "write_cell failed",
        )



def mfdb_core_update_entity_record_batch_105(
    manifest_path: str, entity_name: str, record_uuid: str, updates: Dict[str, Any],
) -> dict:
    """105-series, uuid-addressed multi-field atomic batch update.
    Pre-validates every field name and FK target under a single ResilientPIDLock
    before applying all cell writes in a single atomic disk flush (zero torn writes)."""
    _mfdb_require_clean_journal(manifest_path)
    _t0 = time.monotonic()
    _success = False
    pending = [(k, v) for k, v in updates.items() if k != "record_uuid"]
    entity_path = _get_entity_path(manifest_path, entity_name)
    try:
        lock_targets = [entity_path]
        try:
            _pre_doc = _load_entity_doc(manifest_path, entity_name)
            for _f in _pre_doc.get("Fields", []):
                if _f.get("name") in updates and _f.get("fk_target_entity"):
                    lock_targets.append(_get_entity_path(manifest_path, _f["fk_target_entity"]))
        except Exception as _pre_exc:
            logging.warning("[MFDB] Pre-scan lock target resolution failed for %s: %s", entity_name, _pre_exc)
        with _mfdb_acquire_sorted_locks(lock_targets, timeout_seconds=10):
            doc = _load_entity_doc(manifest_path, entity_name)
            if doc.get("Format_Version") not in _105_SERIES:
                raise MFDBCoreError(
                    f"{entity_name} is {doc.get('Format_Version')!r}, not 105-series -- "
                    f"use mfdb_core_update_entity_record() for 104-series entities",
                    E_MFDB_CORE_INVALID_OPERATION,
                )
            if not pending:
                _success = True
                return doc
            fields_by_name = {f["name"]: f for f in doc.get("Fields", []) if f.get("name")}
            ref_integrity = _mfdb_ref_integrity_enabled(manifest_path)
            resolved_ops = []
            for field_name, new_value in pending:
                field_def = fields_by_name.get(field_name)
                if field_def is None:
                    raise MFDBCoreError(
                        f"Field '{field_name}' not in {entity_name}",
                        E_MFDB_CORE_INVALID_OPERATION,
                    )
                if ref_integrity and field_def.get("fk_target_entity"):
                    _mfdb_check_fk_write(manifest_path, entity_name, field_def, new_value)
                resolved_ops.append((field_def["field_uuid"], new_value))

            with bejson_core_transaction(doc):
                for field_uuid, new_value in resolved_ops:
                    bejson_core_write_cell(doc, record_uuid, field_uuid, new_value)
                _write_entity_doc(doc, entity_path)
        _success = True
        return doc
    finally:
        _mfdb_meta_log(
            manifest_path, "UPDATE_BATCH_105", entity_name,
            field_name=",".join(k for k, _ in pending),
            field_exists=True if _success else None,
            row_index=None, success=_success,
            duration_ms=int((time.monotonic() - _t0) * 1000),
            notes="" if _success else "batch write_cell failed",
        )

def mfdb_core_delete_entity_record_105(manifest_path: str, entity_name: str, record_uuid: str, sync_count: bool = True) -> dict:
    """105-series, uuid-addressed delete (bejson_core_delete_record under
    the hood). If Ref_Integrity is on, every other entity's FK referencing
    this record is resolved first per its declared fk_on_delete: restrict
    blocks the whole delete, cascade recursively deletes dependents
    (cycle-guarded), null clears the referencing FK value. Only once every
    dependent is resolved does this record itself get deleted."""
    _mfdb_require_clean_journal(manifest_path)
    _t0 = time.monotonic()
    _success = False
    entity_path = _get_entity_path(manifest_path, entity_name)
    try:
        doc_check = _load_entity_doc(manifest_path, entity_name)
        if doc_check.get("Format_Version") not in _105_SERIES:
            raise MFDBCoreError(
                f"{entity_name} is {doc_check.get('Format_Version')!r}, not 105-series -- "
                f"use mfdb_core_remove_entity_record() for 104-series entities",
                E_MFDB_CORE_INVALID_OPERATION,
            )

        all_entity_paths = [manifest_path, entity_path]
        try:
            _m_doc = _load_json(manifest_path)
            _m_fm = bejson_core_get_field_map(_m_doc)
            if "file_path" in _m_fm:
                _fp_idx = _m_fm["file_path"]
                for _mrow in _m_doc.get("Values", []):
                    if len(_mrow) > _fp_idx and _mrow[_fp_idx]:
                        all_entity_paths.append(_resolve_entity_path(manifest_path, _mrow[_fp_idx]))
        except Exception as _pre_exc:
            logging.warning("[MFDB] Delete pre-scan lock resolution failed for %s: %s", entity_name, _pre_exc)

        with _mfdb_acquire_sorted_locks(all_entity_paths, timeout_seconds=10):
            ops: list = []
            deleted: set = set()
            if _mfdb_ref_integrity_enabled(manifest_path):
                _mfdb_plan_cascade_delete(manifest_path, entity_name, record_uuid, set(), deleted, ops)

            touched = [manifest_path, entity_path] + [_get_entity_path(manifest_path, n) for n in {op[1] for op in ops}]
            snap = _mfdb_snapshot_files(touched)
            try:
                _mfdb_apply_cascade_ops(manifest_path, ops, deleted)
                doc = _load_entity_doc(manifest_path, entity_name)
                bejson_core_delete_record(doc, record_uuid)
                _write_entity_doc(doc, entity_path)
                if sync_count:
                    _update_manifest_record_count(manifest_path, entity_name, len(doc["Values"]))
                _mfdb_clear_journal(touched)
            except Exception:
                if snap:
                    _mfdb_restore_files(snap, touched)
                raise
        _success = True
        return doc
    finally:
        _mfdb_meta_log(
            manifest_path, "DELETE_105", entity_name,
            field_name=None, field_exists=None,
            row_index=None, success=_success,
            duration_ms=int((time.monotonic() - _t0) * 1000),
            notes="" if _success else "delete_record failed",
        )

def mfdb_core_resolve_path(path_str: str) -> str:
    """
    Hardening: Resolve system placeholders in paths using lib_bejson_Core_bejson_env.
    Supports: {INTERNAL_STORAGE}, {ADMIN_ROOT}, {PROJECTS_ROOT}, 
             internal_storage, ~, and environment variables in ${VAR} format.
    """
    if not path_str:
        return path_str
    
    from lib_bejson_Core_bejson_env import resolve_path
    return resolve_path(path_str)


# ── Federated Master / Slave node system ───────────────────────────────────────
# Network_Role ("Master" | "Slave") is already emitted on manifest creation
# (mfdb_core_create_database). This block wires the full runtime protocol:
#   - ConnectedSlave entity schema + creator (Master side)
#   - mfdb_federation_push_config   — Master atomically drops a 104a doc into
#                                      a Slave's local dropzone directory
#   - mfdb_federation_poll_dropzone — Slave polls its own dropzone for incoming
#                                      Master configs
#   - mfdb_federation_distill_logs  — Slave truncates overflow entity rows and
#                                      pushes a distilled summary to Master

CONNECTED_SLAVE_SCHEMA: List[Dict[str, str]] = [
    {"name": "slave_id",           "type": "string"},
    {"name": "label",              "type": "string"},
    {"name": "url",                "type": "string"},
    {"name": "role",               "type": "string"},
    {"name": "status",             "type": "string"},
    {"name": "supported_entities", "type": "array"},
]


def mfdb_core_create_connected_slave_entity(manifest_path: str) -> str:
    """
    Register a ConnectedSlave entity in the Master manifest and create its
    entity file. Raises if the node is not a Master (Network_Role check).
    Returns the created entity file path.
    """
    _mfdb_require_clean_journal(manifest_path)
    manifest_doc = _load_json(manifest_path)
    role = manifest_doc.get("Network_Role", "")
    if role != "Master":
        raise ValueError(
            "ConnectedSlave entity may only be created on a Master node "
            f"(Network_Role='Master'). Got: '{role}'"
        )
    return mfdb_core_create_entity_file(
        manifest_path=manifest_path,
        entity_name="ConnectedSlave",
        fields=CONNECTED_SLAVE_SCHEMA,
        description="Registry of Slave nodes connected to this Master.",
        primary_key="slave_id",
    )


def mfdb_federation_push_config(config_doc: dict, slave_target_path: str) -> bool:
    """
    Master → Slave atomic drop-zone push.
    Writes config_doc as a BEJSON 104a document to slave_target_path using a
    same-directory temp file + OS rename — guards against partial reads on the
    Slave side if it polls mid-write.
    """
    dest = os.path.abspath(slave_target_path)
    dest_dir = os.path.dirname(dest)
    os.makedirs(dest_dir, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(dir=dest_dir, suffix=".tmp")
    os.close(fd)
    try:
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(config_doc, f, indent=2)
        os.rename(temp_path, dest)
        return True
    except Exception as e:
        logging.error(f"[MFDB_FEDERATION] push_config failed: {e}")
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except Exception as cleanup_e:
                logging.debug(f"[MFDB_FEDERATION] Could not remove leftover temp file {temp_path}: {cleanup_e}")
        return False


def mfdb_federation_poll_dropzone(
    dropzone_dir: str,
    callback: Callable[[str, dict], None],
    poll_interval: float = 2.0,
    timeout: float = 60.0,
) -> int:
    """
    Slave: poll a local dropzone directory for incoming BEJSON 104a config docs
    pushed by the Master. Each .bejson file found is parsed, passed to callback,
    then removed. Runs until timeout seconds elapse.
    Returns the count of configs processed.
    """
    dropzone_p = Path(dropzone_dir)
    dropzone_p.mkdir(parents=True, exist_ok=True)

    processed = 0
    deadline  = time.time() + timeout

    while time.time() < deadline:
        for fpath in sorted(dropzone_p.glob("*.bejson")):
            try:
                doc = json.loads(fpath.read_text(encoding="utf-8"))
                callback(str(fpath), doc)
                fpath.unlink()
                processed += 1
            except Exception as e:
                logging.warning(f"[MFDB_FEDERATION] poll_dropzone skipped {fpath}: {e}")
        time.sleep(poll_interval)

    return processed


def mfdb_federation_distill_logs(
    slave_manifest_path: str,
    entity_name: str,
    master_poll_dir: str,
    max_rows: int = 100,
) -> bool:
    """
    Slave → Master one-way push (log distillation).
    Reads the entity file, extracts rows above max_rows (oldest overflow),
    pushes a distilled summary doc to master_poll_dir via an atomic rename,
    then truncates the local entity file back to max_rows.
    Returns True on success, False if nothing to distill or on error.
    """
    _mfdb_require_clean_journal(slave_manifest_path)
    try:
        entity_path = _resolve_entity_path(slave_manifest_path, entity_name)
        doc  = _load_json(entity_path)
        rows = doc.get("Values", [])

        if len(rows) <= max_rows:
            return True  # Nothing to distill

        overflow = rows[:-max_rows]
        kept     = rows[-max_rows:]

        # Push distilled summary to Master's poll dir
        master_poll_p = Path(master_poll_dir)
        master_poll_p.mkdir(parents=True, exist_ok=True)

        ts      = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        dest    = str(master_poll_p / f"distilled_{entity_name}_{ts}.bejson")

        summary_doc = {
            "Format":             "BEJSON",
            "Format_Version":     "105a",
            "Format_Creator":     "Elton Boehnen",
            "Distill_Source":     entity_name,
            "Distill_Timestamp":  datetime.now(timezone.utc).isoformat(),
            "Records_Type":       ["DistilledLog"],
            "Fields":             doc.get("Fields", []),
            "Values":             overflow,
        }

        if not mfdb_federation_push_config(summary_doc, dest):
            return False

        # Truncate local entity to max_rows
        doc["Values"] = kept
        _write_entity_doc(doc, entity_path)

        # Update record count in manifest
        manifest_doc = _load_json(slave_manifest_path)
        fm     = bejson_core_get_field_map(manifest_doc)
        for row in manifest_doc.get("Values", []):
            if row[fm.get("entity_name", 0)] == entity_name and "record_count" in fm:
                row[fm["record_count"]] = len(kept)
                break
        _write_manifest_doc(manifest_doc, slave_manifest_path)

        return True

    except Exception as e:
        logging.error(f"[MFDB_FEDERATION] distill_logs failed: {e}")
        return False


# ── Meta-GUID Debug Entity System ──────────────────────────────────────────────
# Auto-created per MFDB when debug_mode=True. Named meta-{uuid4} to guarantee
# no collision with any user-defined entity. Gated entirely by Debug_Mode header
# on the manifest — zero overhead when off. _mfdb_meta_log() is a direct writer
# that bypasses the normal write functions to prevent infinite recursion.

META_DEBUG_FIELDS: List[Dict[str, str]] = [
    {"name": "timestamp",     "type": "string"},   # ISO 8601 UTC
    {"name": "operation",     "type": "string"},   # ADD|REMOVE|UPDATE|UPDATE_BULK|READ|SCHEMA_SNAPSHOT|ERROR
    {"name": "target_entity", "type": "string"},   # which entity was targeted
    {"name": "field_name",    "type": "string"},   # field targeted (UPDATE only, else null)
    {"name": "field_exists",  "type": "boolean"},  # was the field in Fields[]? (UPDATE only)
    {"name": "row_index",     "type": "integer"},  # record index (REMOVE/UPDATE only, else null)
    {"name": "success",       "type": "boolean"},  # did the operation succeed?
    {"name": "duration_ms",   "type": "integer"},  # wall-clock ms
    {"name": "pid",           "type": "integer"},  # process ID
    {"name": "notes",         "type": "string"},   # extra context, drift warnings, etc.
]


def _mfdb_debug_is_enabled(manifest_path: str) -> bool:
    """Return True if Debug_Mode is 'true' in the manifest headers."""
    try:
        doc = _load_json(manifest_path)
        return str(doc.get("Debug_Mode", "false")).lower() == "true"
    except Exception as e:
        logging.debug(f"[MFDB_DEBUG] Could not read Debug_Mode from {manifest_path}: {e}")
        return False


def _mfdb_debug_reads_enabled(manifest_path: str) -> bool:
    """Return True if Debug_Reads is also 'true' (separate flag for read audit)."""
    try:
        doc = _load_json(manifest_path)
        return str(doc.get("Debug_Reads", "false")).lower() == "true"
    except Exception as e:
        logging.debug(f"[MFDB_DEBUG] Could not read Debug_Reads from {manifest_path}: {e}")
        return False


def _mfdb_debug_get_meta_entity_name(manifest_path: str) -> Optional[str]:
    """Return the meta entity name from the manifest header, or None."""
    try:
        doc = _load_json(manifest_path)
        name = doc.get("Debug_Meta_Entity", "")
        return name if name else None
    except Exception as e:
        logging.debug(f"[MFDB_DEBUG] Could not read Debug_Meta_Entity from {manifest_path}: {e}")
        return None


def _mfdb_meta_log(
    manifest_path: str,
    operation:     str,
    target_entity: str,
    field_name:    Optional[str],
    field_exists:  Optional[bool],
    row_index:     Optional[int],
    success:       bool,
    duration_ms:   int,
    notes:         str,
    reads_only:    bool = False,
) -> None:
    """
    Direct writer for the meta debug entity. Bypasses all normal write
    functions to prevent recursion. Silently no-ops when debug is off,
    or when reads_only=True and Debug_Reads is off.
    Acquires its own ResilientPIDLock on the meta entity file.
    """
    try:
        if not _mfdb_debug_is_enabled(manifest_path):
            return
        if reads_only and not _mfdb_debug_reads_enabled(manifest_path):
            return

        meta_name = _mfdb_debug_get_meta_entity_name(manifest_path)
        if not meta_name:
            return

        meta_path = _get_entity_path(manifest_path, meta_name)
        row = [
            datetime.now(timezone.utc).isoformat(),
            operation,
            target_entity,
            field_name,
            field_exists,
            row_index,
            success,
            duration_ms,
            os.getpid(),
            notes or "",
        ]

        with ResilientPIDLock(meta_path, timeout_seconds=5):
            doc = _load_json(meta_path)
            doc.setdefault("Values", []).append(row)
            _write_checked(doc, meta_path, "debug meta log")

        # Auto-trim if over cap
        _mfdb_meta_auto_trim(manifest_path, meta_name, meta_path)

    except Exception as e:
        logging.debug(f"[MFDB_DEBUG] meta log write failed (non-fatal): {e}")


def _mfdb_meta_auto_trim(manifest_path: str, meta_name: str, meta_path: str) -> None:
    """Trim meta entity to Debug_Row_Cap rows when exceeded. Oldest rows removed first."""
    try:
        cap_str = _load_json(manifest_path).get("Debug_Row_Cap", "500")
        cap = int(cap_str)
        doc = _load_json(meta_path)
        rows = doc.get("Values", [])
        if len(rows) > cap:
            doc["Values"] = rows[-cap:]
            _write_checked(doc, meta_path, "debug meta log")
            _update_manifest_record_count(manifest_path, meta_name, len(doc["Values"]))
    except Exception as e:
        logging.debug(f"[MFDB_DEBUG] Meta auto-trim failed for {meta_path}: {e}")


def _mfdb_debug_schema_snapshot(manifest_path: str, meta_name: str) -> None:
    """
    Log a SCHEMA_SNAPSHOT entry for every registered entity.
    Called once on enable_debug(). Used by detect_schema_drift() as the
    baseline to diff against.
    """
    try:
        entries = _get_manifest_entries(manifest_path)
        for entry in entries:
            ename = entry.get("entity_name", "")
            if not ename or ename == meta_name:
                continue
            try:
                edoc   = _load_json(_get_entity_path(manifest_path, ename))
                fields = [f["name"] for f in edoc.get("Fields", [])]
                _mfdb_meta_log(
                    manifest_path, "SCHEMA_SNAPSHOT", ename,
                    field_name=",".join(fields),
                    field_exists=True,
                    row_index=None, success=True,
                    duration_ms=0,
                    notes=f"field_count={len(fields)}",
                )
            except Exception as inner_e:
                logging.debug(f"[MFDB_DEBUG] schema snapshot failed for entity {ename}: {inner_e}")
    except Exception as e:
        logging.debug(f"[MFDB_DEBUG] schema snapshot failed: {e}")


# ── Public Debug API ───────────────────────────────────────────────────────────

def mfdb_core_enable_debug(
    manifest_path:  str,
    row_cap:        int  = 500,
    debug_reads:    bool = False,
) -> str:
    """
    Activate the debug system on an existing MFDB.
    Creates a meta-{uuid4} entity, writes Debug_Mode/Debug_Meta_Entity/
    Debug_Row_Cap/Debug_Reads headers to the manifest, then logs an initial
    SCHEMA_SNAPSHOT of all registered entities as the drift baseline.
    Returns the meta entity name.
    """
    _mfdb_require_clean_journal(manifest_path)
    doc = _load_json(manifest_path)

    # Reuse existing meta entity if already present
    existing = doc.get("Debug_Meta_Entity", "")
    if existing:
        meta_name = existing
    else:
        meta_name = f"meta-{uuid.uuid4()}"

    doc["Debug_Mode"]        = "true"
    doc["Debug_Meta_Entity"] = meta_name
    doc["Debug_Row_Cap"]     = str(row_cap)
    doc["Debug_Reads"]       = "true" if debug_reads else "false"
    _write_manifest_doc(doc, manifest_path)

    # Create meta entity file if it doesn't exist
    meta_fp_rel  = f"data/{meta_name}.bejson"
    manifest_dir = os.path.dirname(os.path.abspath(manifest_path))
    meta_abs     = os.path.join(manifest_dir, meta_fp_rel)

    if not os.path.exists(meta_abs):
        os.makedirs(os.path.dirname(meta_abs), exist_ok=True)
        rel_to_manifest = os.path.relpath(manifest_path, os.path.dirname(meta_abs))
        meta_doc = {
            "Format":           "BEJSON",
            "Format_Version":   "105",
            "Format_Creator":   "Elton Boehnen",
            "Parent_Hierarchy": rel_to_manifest,
            "Records_Type":     [meta_name],
            "Fields":           [{**f, "field_uuid": str(uuid.uuid4())} for f in META_DEBUG_FIELDS],
            "Values":           [],
        }
        _write_checked(meta_doc, meta_abs, "debug meta entity")

        # Register in manifest if not already there
        entries = _get_manifest_entries(manifest_path)
        if not any(e.get("entity_name") == meta_name for e in entries):
            doc2 = _load_json(manifest_path)
            doc2.setdefault("Values", []).append(
                [str(uuid.uuid4()), meta_name, meta_fp_rel, "Debug audit log (auto-generated)", 0, "1.0", None]
            )
            _write_manifest_doc(doc2, manifest_path)

    # Initial schema snapshot as drift baseline
    _mfdb_debug_schema_snapshot(manifest_path, meta_name)
    return meta_name


def mfdb_core_disable_debug(manifest_path: str) -> None:
    """Set Debug_Mode=false. Meta entity and its data are preserved."""
    _mfdb_require_clean_journal(manifest_path)
    doc = _load_json(manifest_path)
    doc["Debug_Mode"] = "false"
    _write_manifest_doc(doc, manifest_path)


def mfdb_core_get_debug_log(manifest_path: str) -> List[Dict[str, Any]]:
    """
    Return all meta entity rows as list-of-dicts keyed by META_DEBUG_FIELDS.
    Returns empty list when debug is off or meta entity missing.
    """
    meta_name = _mfdb_debug_get_meta_entity_name(manifest_path)
    if not meta_name:
        return []
    try:
        doc   = _load_json(_get_entity_path(manifest_path, meta_name))
        fm    = {f["name"]: i for i, f in enumerate(doc.get("Fields", META_DEBUG_FIELDS))}
        return [
            {field: row[idx] for field, idx in fm.items()}
            for row in doc.get("Values", [])
        ]
    except Exception as e:
        logging.debug(f"[MFDB_DEBUG] Could not read debug log from {manifest_path}: {e}")
        return []


def mfdb_core_get_failed_ops(manifest_path: str) -> List[Dict[str, Any]]:
    """
    Return only failed (success=False) operations from the debug log,
    sorted by timestamp ascending. Useful for post-mortem review.
    """
    all_rows = mfdb_core_get_debug_log(manifest_path)
    return sorted(
        [r for r in all_rows if r.get("success") is False],
        key=lambda r: r.get("timestamp", ""),
    )


def mfdb_core_clear_debug_log(manifest_path: str) -> int:
    """
    Wipe all rows from the meta entity. Schema is preserved.
    Returns the number of rows deleted.
    """
    _mfdb_require_clean_journal(manifest_path)
    meta_name = _mfdb_debug_get_meta_entity_name(manifest_path)
    if not meta_name:
        return 0
    try:
        meta_path = _get_entity_path(manifest_path, meta_name)
        with ResilientPIDLock(meta_path, timeout_seconds=10):
            doc  = _load_json(meta_path)
            deleted = len(doc.get("Values", []))
            doc["Values"] = []
            _write_checked(doc, meta_path, "debug meta log")
        _update_manifest_record_count(manifest_path, meta_name, 0)
        return deleted
    except MFDBCoreError:
        raise
    except Exception as e:
        logging.warning(f"[MFDB_DEBUG] Could not clear debug log at {manifest_path}: {e}")
        raise MFDBCoreError(
            f"Could not clear debug log at {manifest_path}: {type(e).__name__}",
            E_MFDB_CORE_WRITE_FAILED,
        ) from e


def mfdb_core_debug_summary(manifest_path: str) -> Dict[str, Any]:
    """
    Aggregate view of the debug log:
      - total_ops           int
      - unique_entities     list[str]
      - failed_ops          int
      - schema_drift_hits   int   (field_exists=False count)
      - top_3_slowest       list[dict]   (op, entity, duration_ms)
      - reads_logged        int
      - writes_logged       int
      - ops_by_type         dict[str, int]
    Returns empty dict when debug is off.
    """
    if not _mfdb_debug_is_enabled(manifest_path):
        return {}

    rows = mfdb_core_get_debug_log(manifest_path)
    if not rows:
        return {"total_ops": 0}

    write_ops = {"ADD", "REMOVE", "UPDATE", "UPDATE_BULK"}

    ops_by_type: Dict[str, int] = {}
    for r in rows:
        ops_by_type[r["operation"]] = ops_by_type.get(r["operation"], 0) + 1

    return {
        "total_ops":         len(rows),
        "unique_entities":   sorted({r["target_entity"] for r in rows}),
        "failed_ops":        sum(1 for r in rows if r.get("success") is False),
        "schema_drift_hits": sum(1 for r in rows if r.get("field_exists") is False),
        "top_3_slowest":     sorted(
            [{"op": r["operation"], "entity": r["target_entity"], "duration_ms": r["duration_ms"]}
             for r in rows],
            key=lambda x: x["duration_ms"], reverse=True
        )[:3],
        "reads_logged":      sum(1 for r in rows if r["operation"] == "READ"),
        "writes_logged":     sum(1 for r in rows if r["operation"] in write_ops),
        "ops_by_type":       ops_by_type,
    }


def mfdb_core_detect_schema_drift(manifest_path: str) -> Dict[str, Dict[str, Any]]:
    """
    Compare each entity's live Fields[] against the SCHEMA_SNAPSHOT baseline
    stored in the debug log when enable_debug() was called.

    Returns a dict keyed by entity_name:
      {
        "entity_name": {
          "added_fields":   [str],   # in live schema, not in snapshot
          "removed_fields": [str],   # in snapshot, not in live schema
          "drifted":        bool,
        }
      }
    Returns empty dict when debug is off or no snapshot exists.
    """
    if not _mfdb_debug_is_enabled(manifest_path):
        return {}

    rows = mfdb_core_get_debug_log(manifest_path)
    # Find the most recent SCHEMA_SNAPSHOT entry per entity
    snapshots: Dict[str, set] = {}
    for r in rows:
        if r["operation"] == "SCHEMA_SNAPSHOT" and r.get("field_name"):
            snap_fields = set(r["field_name"].split(",")) if r["field_name"] else set()
            snapshots[r["target_entity"]] = snap_fields

    if not snapshots:
        return {}

    report: Dict[str, Dict[str, Any]] = {}
    for ename, snap_fields in snapshots.items():
        try:
            edoc        = _load_json(_get_entity_path(manifest_path, ename))
            live_fields = {f["name"] for f in edoc.get("Fields", [])}
            added       = sorted(live_fields - snap_fields)
            removed     = sorted(snap_fields - live_fields)
            report[ename] = {
                "added_fields":   added,
                "removed_fields": removed,
                "drifted":        bool(added or removed),
            }
        except Exception as e:
            logging.debug(f"[MFDB_DEBUG] Could not compute schema drift for entity {ename}: {e}")

    return report


def mfdb_core_register_entity(manifest_path: str, record: dict) -> bool:
    """Register an entity record in the MFDB manifest (4-language H4 parity).
    Raises MFDBCoreError(E_MFDB_CORE_DUPLICATE_ENTITY_NAME=57) if entity_name already exists."""
    if not os.path.exists(manifest_path):
        raise MFDBCoreError(f"Manifest not found: {manifest_path}", code=E_MFDB_CORE_MANIFEST_NOT_FOUND)
    _mfdb_require_clean_journal(manifest_path)
    with open(manifest_path, "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    fields = [f["name"] for f in doc.get("Fields", [])]
    is_105 = doc.get("Format_Version") in ("105", "105a")
    off = 1 if is_105 else 0
    en_idx = fields.index("entity_name") + off if "entity_name" in fields else -1
    entity_name = record.get("entity_name")
    if en_idx >= 0:
        for row in doc.get("Values", []):
            if len(row) > en_idx and row[en_idx] == entity_name:
                raise MFDBCoreError(
                    f"Entity '{entity_name}' already registered",
                    code=E_MFDB_CORE_DUPLICATE_ENTITY_NAME,
                )
    row = ([str(uuid.uuid4())] if is_105 else []) + [record.get(n, None) for n in fields]
    doc.setdefault("Values", []).append(row)
    bejson_core_atomic_write(manifest_path, doc)
    return True


def mfdb_core_unregister_entity(manifest_path: str, entity_name: str) -> bool:
    """Unregister an entity record from the MFDB manifest by entity_name (4-language H4 parity)."""
    if not os.path.exists(manifest_path):
        raise MFDBCoreError(f"Manifest not found: {manifest_path}", code=E_MFDB_CORE_MANIFEST_NOT_FOUND)
    _mfdb_require_clean_journal(manifest_path)
    with open(manifest_path, "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    fields = [f["name"] for f in doc.get("Fields", [])]
    off = 1 if doc.get("Format_Version") in ("105", "105a") else 0
    en_idx = fields.index("entity_name") + off if "entity_name" in fields else -1
    before = len(doc.get("Values", []))
    doc["Values"] = [r for r in doc.get("Values", []) if not (en_idx >= 0 and len(r) > en_idx and r[en_idx] == entity_name)]
    if len(doc["Values"]) == before:
        raise MFDBCoreError(f"Entity '{entity_name}' not found in manifest", code=E_MFDB_CORE_ENTITY_NOT_FOUND)
    bejson_core_atomic_write(manifest_path, doc)
    return True

# @bejson:mod id=bejson_core deps=bejson_env,bejson_errors,bejson_validator
"""
Library:        lib_bejson_Core_bejson_core.py
Family:         Core
Description:    Low-level atomic operations and data structure management.
BEJSON:         BEJSON stands for BOEHNEN ELTON JSON. Authoritative definition;
                do not restate or reinterpret this acronym elsewhere.
                (Pronounced Bee-Jay-Son / Bay-nin Elton JSON)
MFDB:           MFDB stands for Multi File Database. Authoritative definition;
                do not restate or reinterpret this acronym elsewhere.
Version:        3.6.1
Date:           2026-12-31
Author:         Elton Boehnen
Contact:        boehnenelton2024@gmail.com | boehnenelton2024.pages.dev | github.com/boehnenelton
Format_Creator: Elton Boehnen
RELATIONAL_ID:  06638268-a071-46be-8b72-dba16aae58ab
Release_Version: 350

Changelog:
  3.6.0 - 105 writers mirror 104 strictness: add_record_105 checks row length and
          value types (and 105db discriminator); write_cell checks value type;
          add_field validates the type string on the 105 path. The 104 adder
          bejson_core_add_record now RAISES on 105-series docs (it used to append
          a uuid-less row) -- use add_record_105.
  3.5.3 - ResilientPIDLock reclaim-guard fix: added atomic reclaim-guard lockdir
          and post-guard re-verification of lock_meta.json to eliminate overlapping
          lock holders under concurrent stale-reclaim contention (verified by stress suite).
  3.5.2 - Initial ResilientPIDLock per-owner token check on release() and stale
          owner detection.
  3.5.1 - Consolidation re-merge: the V6-PKG101 silent-exception logging fix
          (lock-owner liveness retry, field-map cache attach) had been
          reverted/lost on the forward V10-PKG102 branch; re-applied on top
          of the current 3.5.0 content, no behavior change.
  3.5.0 - SELF-VALIDATING 104 FIELD MAP. The 104/104a/104db map is now
          self-validating like 105: checked against the live field-layout
          fingerprint on every read, so a map can no longer go stale after
          add_field / out-of-band Fields edits (it used to return the old map
          forever). Built lazily on first lookup -- 104 load stays untouched
          per the standing contract. Runtime keys _bejson_field_map/_bejson_field_map_fp are stripped
          on serialize/atomic_write like every other '_' key.
  3.4.0 - SELF-MAINTAINING FIELD MAP for 105-series. No caller ever builds or
          refreshes it: every lookup/read/mutation checks the cache against
          the document's live field layout (cheap name+uuid fingerprint) and
          rebuilds if missing, wrong-shaped or stale; 105 documents are warmed
          the moment they are loaded (load_file/load_string) or upgraded.
          FIXED two real bugs from the old two-caches-one-slot design:
          (a) after any 105 operation, bejson_core_get_field_index() returned
          -1 (row[-1] = silently the LAST column); (b) a plain lookup followed
          by a 105 call crashed with KeyError 'content_hash'.
          bejson_core_get_field_map()/get_field_index() on a 105 doc now
          return name -> ROW position (record_uuid/discriminator offset
          applied), so row[idx] is right on every Format_Version. Cache gains
          'by_name_row' + 'fingerprint'; old by_name/by_uuid/content_hash
          unchanged. 104-series behavior untouched.
  3.3.0 - REMOVED bejson_core_upsert_105, bejson_core_row_checksum,
          bejson_core_verify_row_checksums, bejson_core_paginate_105 per
          Be25 -- only UUID features, FK referential integrity and the
          UUID-aware field map cache are kept in 105. The field map
          (_bejson_core_build_field_map: by_name + by_uuid + content_hash)
          is unchanged and still drives resolve_field_index/write_cell.
  3.2.0 - bejson_core_define_field(): removed required/unique/enum/min/max/
          minLength/maxLength keyword params and their option-shape checks,
          per Be25. field_type validation, name-uniqueness check, and the
          fk_target_entity/fk_on_delete params + their validation are
          unchanged -- FK/cascade is explicitly kept. row_checksum,
          verify_row_checksums, upsert_105, and paginate_105 are untouched;
          none of them ever enforced schema constraints (that lived solely
          in the validator, see lib_bejson_Core_bejson_validator.py 3.3.0).
  3.1.0 - Phase 8: 4 functions selected as highest-impact/lowest-effort from
          the Core Library Function Enhancements proposal --
          bejson_core_define_field() (the one sanctioned, eagerly-validated
          way to add a field to a 105-series doc under construction),
          bejson_core_upsert_105(), bejson_core_row_checksum()/
          verify_row_checksums() (104+105, tamper detection), and
          bejson_core_paginate_105() (cursor-based, stable under
          concurrent inserts/deletes -- the reason it's 105-only).
  3.0.0 - Format_Version 105 / 105a / 105db ("Integrity Era") support
          landed per Format105_Master_Plan_Rev2 Phase 2 (\u00a72.1-\u00a72.6):
          hybrid field-index resolver, dual-key write_cell with coordinate
          healing, UUID-addressed add_field/remove_field/delete_record,
          content-hash field-map cache + bejson_core_transaction() batching,
          bejson_core_serialize() strip-on-serialize, and a zero-write
          bejson_core_verify_105_integrity() health check. Strictly additive:
          every 104/104a/104db code path is untouched byte-for-byte.
          Deviation from plan naming (flagged for Elton): bejson_core_add_record
          already exists (live callers: mfdb_core.py, cms_config.py, MD family)
          with an incompatible bool-return/fixed-length signature, so the new
          105-series record adder ships as bejson_core_add_record_105 instead
          of overloading that name. remove_field/delete_record also gained the
          bejson_core_ family prefix (bejson_core_remove_field /
          bejson_core_delete_record) for consistency with every other public
          function in this file.
  3.0.1 - Audit fix (2026-08-16): removed two dead imports introduced in
          3.0.0 (E_UPGRADE_VALIDATION_FAILED belongs only to bejson_upgrade.py;
          E_DUPLICATE_FIELD_UUID was reserved but never actually raised --
          add_field's collision loop regenerates silently instead of raising).
Module Purpose: Low-level atomic operations and data structure management.
Architecture:   BEJSON Integrity Era (105/105a/105SF + Legacy 104/104a, MFDB 1.40/1.31)
"""
from __future__ import annotations

import json
import uuid
import os
import sys
import time
import shutil
import tempfile
import hashlib
import uuid as _uuid
import logging
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from lib_bejson_Core_bejson_errors import (
    E_FIELD_INTEGRITY_MISMATCH,
    E_FORMAT_UNSUPPORTED,
    E_RECORD_NOT_FOUND,
    E_DUPLICATE_FIELD_NAME,
    E_RECORD_LENGTH_MISMATCH,
    E_TYPE_MISMATCH,
)

_105_SERIES = ("105", "105a")

# Universal library release line (Policy 2026-08-14). Only this file --
# the Core BEJSON file -- defines Release_Version as a real code variable;
# all other library files declare it in the header comment only.
RELEASE_VERSION: int = 350

class BEJSONCoreError(Exception):
    """Raised when a BEJSON core operation fails."""
    def __init__(self, message: str, code: int = None):
        super().__init__(message)
        self.code = code

class ResilientPIDLock:
    """Cross-process mutex built on an atomic mkdir() lock directory.

    Stale-lock recovery (owner PID dead) is race-safe:
      * the lock directory is *renamed* to a unique tombstone (atomic -- only
        one reclaimer can win) and only then deleted; there is no
        check-then-rmdir window in which a freshly acquired lock can be
        destroyed;
      * the owner that was observed dead is re-verified from the tombstone
        (per-acquisition token); if it turns out the directory had been
        replaced by a live owner in the meantime, it is renamed straight back;
      * release() only ever removes a lock whose token is the caller's own, so
        a holder that was (wrongly or rightly) reclaimed can never rmdir the
        lock now owned by someone else.
    """
    _NO_META_GRACE_SECONDS = 5.0  # owner may be between mkdir() and writing meta

    def __init__(self, target_path: Union[str, Path], timeout_seconds: int = 10):
        self.target    = Path(target_path)
        self.lock_dir  = Path(f"{target_path}.lockdir")
        self.meta_file = self.lock_dir / "lock_meta.json"
        self.timeout   = timeout_seconds
        self._token: Optional[str] = None  # set only while WE hold the lock
        self._flock_fd: Optional[int] = None

    # -- helpers ------------------------------------------------------------
    @staticmethod
    def _pid_alive(pid) -> bool:
        if not isinstance(pid, int) or pid <= 0:
            return False
        if os.name == "nt":
            return True  # os.kill(pid, 0) is not a liveness probe on Windows
        try:
            os.kill(pid, 0)  # Signal 0: existence check only
        except ProcessLookupError:
            return False
        except PermissionError:
            return True      # process exists, owned by another user -- NOT dead
        except OSError:
            return False
        return True

    @staticmethod
    def _read_meta_at(meta_path: Path) -> Optional[dict]:
        try:
            meta = json.loads(meta_path.read_text())
            return meta if isinstance(meta, dict) else None
        except (OSError, ValueError):
            return None

    def _lock_dir_is_stale(self, meta: Optional[dict]) -> bool:
        if meta is None:
            # No readable meta: either the owner is mid-acquire or it crashed
            # right after mkdir(). Only call it stale after a grace period.
            try:
                age = time.time() - self.lock_dir.stat().st_mtime
            except OSError:
                return False
            return age > self._NO_META_GRACE_SECONDS
        return not self._pid_alive(meta.get("pid"))

    _GUARD_STALE_SECONDS = 5.0  # a reclaim guard is held for microseconds; older = its holder died

    def _reclaim_stale(self, observed: Optional[dict]) -> None:
        """Remove a lock directory observed to be stale -- identity-checked."""
        guard = Path(f"{self.lock_dir}.reclaim")
        try:
            guard.mkdir(exist_ok=False)
        except FileExistsError:
            try:
                if time.time() - guard.stat().st_mtime > self._GUARD_STALE_SECONDS:
                    dead = Path(f"{guard}.dead-{_uuid.uuid4().hex}")
                    os.rename(guard, dead)          # abandoned guard (holder died)
                    shutil.rmtree(dead, ignore_errors=True)
            except OSError:
                pass
            return                                   # let the caller retry
        except OSError:
            return
        try:
            current = self._read_meta_at(self.meta_file)
            same_owner = (
                (current is None and observed is None)
                or (current is not None and observed is not None
                    and current.get("token") == observed.get("token")
                    and current.get("pid") == observed.get("pid"))
            )
            if not same_owner or not self.lock_dir.exists() or not self._lock_dir_is_stale(current):
                return                               # replaced or revived since we looked
            tomb = Path(f"{self.lock_dir}.stale-{_uuid.uuid4().hex}")
            try:
                os.rename(self.lock_dir, tomb)
            except OSError:
                return
            shutil.rmtree(tomb, ignore_errors=True)
        finally:
            try:
                guard.rmdir()
            except OSError:
                pass

    # -- public API ---------------------------------------------------------
    def acquire(self) -> bool:
        start_time = time.time()
        while time.time() - start_time < self.timeout:
            try:
                self.lock_dir.mkdir(exist_ok=False)
            except FileExistsError:
                observed = self._read_meta_at(self.meta_file)
                if self._lock_dir_is_stale(observed):
                    self._reclaim_stale(observed)
                    continue
                time.sleep(0.1)
                continue
            try:
                _dir_st = self.lock_dir.stat()
                _dir_id = (_dir_st.st_dev, _dir_st.st_ino)
            except OSError:
                continue  # removed immediately under us -- retry
            token = _uuid.uuid4().hex
            _meta_tmp = self.meta_file.with_name(f".{self.meta_file.name}.{os.getpid()}.{token[:8]}.tmp")
            try:
                _meta_payload = json.dumps({
                    "pid":       os.getpid(),
                    "timestamp": int(time.time()),
                    "token":     token,
                })
                with open(_meta_tmp, "w", encoding="utf-8") as _mfh:
                    _mfh.write(_meta_payload)
                    _mfh.flush()
                    os.fsync(_mfh.fileno())
                os.replace(_meta_tmp, self.meta_file)
                _post_st = self.lock_dir.stat()
                if (_post_st.st_dev, _post_st.st_ino) != _dir_id:
                    continue  # directory was reclaimed and recreated -- lost the race, retry
                try:
                    import fcntl
                    fd = os.open(str(self.meta_file), os.O_RDONLY)
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        self._flock_fd = fd
                    except OSError:
                        os.close(fd)
                except ImportError:
                    pass
            except OSError:
                try:
                    _cur_st = self.lock_dir.stat()
                    _still_ours = (_cur_st.st_dev, _cur_st.st_ino) == _dir_id
                except OSError:
                    _still_ours = False
                if not _still_ours:
                    continue  # our directory was reclaimed (and possibly replaced) -- lost the race, retry
                try:
                    _meta_tmp.unlink()
                except OSError:
                    pass
                try:
                    self.lock_dir.rmdir()
                except OSError:
                    pass
                raise
            self._token = token
            return True
        return False

    def release(self):
        if self._flock_fd is not None:
            try:
                import fcntl
                fcntl.flock(self._flock_fd, fcntl.LOCK_UN)
            except Exception:
                pass
            try:
                os.close(self._flock_fd)
            except OSError:
                pass
            self._flock_fd = None
        if self._token is None:
            return  # we do not hold this lock -- never touch someone else's
        meta = self._read_meta_at(self.meta_file)
        owned = meta is not None and meta.get("token") == self._token
        self._token = None
        if not owned:
            return  # reclaimed and/or re-acquired by another process: leave it alone
        try:
            self.meta_file.unlink()
        except OSError:
            pass
        try:
            self.lock_dir.rmdir()
        except OSError:
            pass

    def __enter__(self):
        if not self.acquire():
            raise OSError(53, "Mutex lock timeout expired (E_MFDB_CORE_LOCK_FAILED)")
        return self

    def __exit__(self, *_):
        self.release()

from lib_bejson_Core_bejson_env import resolve_path

FIELD_MAP_CACHE_KEY = "_bejson_field_map"

class _FieldMap(dict):
    """Provenance marker for engine-built field maps."""
    __slots__ = ()

def bejson_core_strip_persisted_cache(doc: Any) -> Any:
    """Discards a persisted field-map cache from a freshly loaded document (untrusted input)."""
    if isinstance(doc, dict):
        if doc.pop(FIELD_MAP_CACHE_KEY, None) is not None:
            logging.warning("[BEJSON_CORE] Discarded persisted %s (untrusted cache)", FIELD_MAP_CACHE_KEY)
        doc.pop("_bejson_field_map_fp", None)
    return doc

def _field_name(f: Any) -> str:
    return f.get("name", "") if isinstance(f, dict) else str(f)

def bejson_core_field_map_is_fresh(doc: dict) -> bool:
    """O(1) provenance + shape + boundary probe for an attached 104 field map."""
    cached = doc.get(FIELD_MAP_CACHE_KEY)
    fields = doc.get("Fields")
    if not isinstance(cached, _FieldMap) or not isinstance(fields, list):
        return False
    n = len(fields)
    if len(cached) != n:
        return False
    if n == 0:
        return True
    mid = n >> 1
    return (
        cached.get(_field_name(fields[0])) == 0
        and cached.get(_field_name(fields[mid])) == mid
        and cached.get(_field_name(fields[n - 1])) == n - 1
    )

def _bejson_warm_on_load(doc):
    """Strips any persisted cache first, then warms 105-series documents."""
    bejson_core_strip_persisted_cache(doc)
    if isinstance(doc, dict) and doc.get("Format_Version") in _105_SERIES and isinstance(doc.get("Fields"), list):
        _bejson_get_field_map_cache(doc)
    return doc

def bejson_core_load_file(path: str) -> Optional[dict]:
    """Loads a BEJSON file and returns the dictionary."""
    path = resolve_path(path)
    if not path:
        return None
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return _bejson_warm_on_load(json.load(f))
    except Exception as e:
        logging.error(f"[BEJSON_CORE] Failed to load {path}: {e}")
        return None

def _fsync_parent_directory(directory_path: str) -> None:
    """Flushes the parent directory entry after os.replace on POSIX filesystems."""
    if os.name == "nt":
        return
    try:
        dir_fd = os.open(directory_path, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError:
        pass

def bejson_core_atomic_write(path: str, data: dict) -> bool:
    """Writes a BEJSON file atomically using a temp file, file fsync, replace, and parent directory fsync."""
    target_dir = os.path.dirname(os.path.abspath(path))
    os.makedirs(target_dir, exist_ok=True)

    # Strip internal metadata keys (starting with _) before write
    clean_data = {k: v for k, v in data.items() if not k.startswith("_")}

    fd, tmp_path = tempfile.mkstemp(dir=target_dir, suffix=".tmp")
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(clean_data, f, indent=2, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
        _fsync_parent_directory(target_dir)
        return True
    except Exception as e:
        logging.error(f"[BEJSON_CORE] Atomic write failed for {path}: {e}")
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        return False

def bejson_core_acquire_lock(file_path: str, timeout: int = 10) -> bool:
    """Acquire a simple directory-based lock."""
    lock_path = file_path + ".lock"
    start_time = time.time()
    while time.time() - start_time < timeout:
        try:
            os.mkdir(lock_path)
            return True
        except FileExistsError:
            time.sleep(0.1)
    return False

def bejson_core_release_lock(file_path: str) -> None:
    """Release the simple directory-based lock."""
    lock_path = file_path + ".lock"
    try:
        os.rmdir(lock_path)
    except OSError:
        pass

# Global Field Map Cache
# Key: tuple of field names (sorted or as-is)
# Value: dict of {name: index}
_FIELD_MAP_CACHE: Dict[tuple, Dict[str, int]] = {}

def bejson_core_get_field_map(doc: dict) -> Dict[str, int]:
    """
    Returns a mapping of field name to index.
    Utilizes both in-document caching and a global cache for performance.
    """
    # 105-series: same call, self-maintaining cache. Returns name -> ROW
    # position (record_uuid / discriminator offset already applied), so
    # row[get_field_map(doc)[name]] is correct on every Format_Version.
    if doc.get("Format_Version") == "105SF":
        return sf_core_get_field_map(doc)
    if doc.get("Format_Version") in _105_SERIES:
        return _bejson_get_field_map_cache(doc)["by_name_row"]

    # 104-series: SELF-VALIDATING in-document cache. The cached map is only
    # trusted while the doc's live field layout still matches the fingerprint
    # it was built from, so add_field / an out-of-band Fields edit can never
    # leave a stale map behind (3.5.0 -- this was the 104-series half of the
    # self-maintaining design; 105 got it in 3.4.0).
    if bejson_core_field_map_is_fresh(doc):
        return doc[FIELD_MAP_CACHE_KEY]

    fields = doc.get("Fields", [])
    if not isinstance(fields, list) or not fields:
        doc.pop(FIELD_MAP_CACHE_KEY, None)
        return _FieldMap()

    field_map = _FieldMap((_field_name(f), i) for i, f in enumerate(fields))

    # Inject into document for subsequent O(1) lookups
    try:
        doc[FIELD_MAP_CACHE_KEY] = field_map
    except Exception as e:
        logging.debug(f"[Core] Could not attach field-map cache to document (immutable or not a dict): {e}")

    return field_map

def bejson_core_get_field_index(doc: dict, field_name: str) -> int:
    """Returns the positional index of a field name using the cache."""
    field_map = bejson_core_get_field_map(doc)
    return field_map.get(field_name, -1)

def _bejson_ensure_105_fields(fields: list) -> list:
    out = []
    for f in fields:
        nf = dict(f)
        if not nf.get("field_uuid"):
            nf["field_uuid"] = str(_uuid.uuid4())
        out.append(nf)
    return out

def _bejson_ensure_105_values(values: list, field_count: int) -> list:
    out = []
    for row in (values or []):
        r = list(row)
        if len(r) == field_count:
            r = [str(_uuid.uuid4())] + r
        out.append(r)
    return out

def bejson_core_create_105(record_type: str, fields: list, values: list = None) -> dict:
    stamped_fields = _bejson_ensure_105_fields(fields)
    doc = {
        "Format": "BEJSON",
        "Format_Version": "105",
        "Format_Creator": "Elton Boehnen",
        "Records_Type": [record_type],
        "Fields": stamped_fields,
        "Values": _bejson_ensure_105_values(values or [], len(stamped_fields)),
    }
    return _bejson_warm_on_load(doc)

def bejson_core_create_105a(record_type: str, fields: list, values: list = None, **custom) -> dict:
    stamped_fields = _bejson_ensure_105_fields(fields)
    doc = {
        "Format": "BEJSON",
        "Format_Version": "105a",
        "Format_Creator": "Elton Boehnen",
        "Records_Type": [record_type],
        "Fields": stamped_fields,
        "Values": _bejson_ensure_105_values(values or [], len(stamped_fields)),
    }
    doc.update(custom)
    return _bejson_warm_on_load(doc)

# --- Missing Functions for MFDB and Parser Compatibility ---

def bejson_core_load_string(content: str) -> Optional[dict]:
    try:
        return _bejson_warm_on_load(json.loads(content))
    except Exception as e:
        logging.error(f"[BEJSON_CORE] Failed to load JSON string: {e}")
        return None

def bejson_core_get_record_count(doc: dict) -> int:
    return len(doc.get("Values", []))

def bejson_core_add_record(doc: dict, record: list) -> bool:
    fmt = doc.get("Format_Version")
    if fmt not in _105_SERIES:
        raise BEJSONCoreError(
            f"E_FORMAT_UNSUPPORTED: unsupported Format_Version {fmt!r} (expected '105' or '105a').",
            code=E_FORMAT_UNSUPPORTED,
        )
    fields = doc.get("Fields", [])
    if len(record) == len(fields):
        bejson_core_add_record_105(doc, list(record))
        return True
    if len(record) == len(fields) + 1 and isinstance(record[0], str) and record[0]:
        bejson_core_add_record_105(doc, list(record[1:]), record_uuid=record[0])
        return True
    return False

def bejson_core_remove_record(doc: dict, index: int) -> bool:
    values = doc.get("Values", [])
    if 0 <= index < len(values):
        values.pop(index)
        return True
    return False

def bejson_core_update_field(doc: dict, row_index: int, field_name: str, value: Any) -> bool:
    idx = bejson_core_get_field_index(doc, field_name)
    if idx == -1: return False
    values = doc.get("Values", [])
    if 0 <= row_index < len(values):
        values[row_index][idx] = value
        return True
    return False

def bejson_core_filter_rows(doc: dict, field_name: str, value: Any) -> list:
    idx = bejson_core_get_field_index(doc, field_name)
    if idx == -1: return []
    return [row for row in doc.get("Values", []) if row[idx] == value]

def bejson_core_sort_by_field(doc: dict, field_name: str, reverse: bool = False) -> None:
    idx = bejson_core_get_field_index(doc, field_name)
    if idx == -1: return
    doc["Values"].sort(key=lambda x: x[idx] if x[idx] is not None else "", reverse=reverse)

def bejson_core_is_valid(doc: dict) -> bool:
    # Simplified validity check
    required = ["Format", "Format_Version", "Format_Creator", "Records_Type", "Fields", "Values"]
    return all(k in doc for k in required)

def bejson_core_get_version(doc: dict) -> str:
    return doc.get("Format_Version", "unknown")

def bejson_core_get_stats(doc: dict) -> dict:
    return {
        "record_count": bejson_core_get_record_count(doc),
        "field_count": len(doc.get("Fields", [])),
        "version": bejson_core_get_version(doc)
    }

# ---------------------------------------------------------------------------
# Format_Version 105 / 105a / 105db ("Integrity Era")
# Master Plan: Format105_Master_Plan_Rev2, Phase 2 (\u00a72.1-\u00a72.6)
# Strictly opt-in. Every function below either version-dispatches with the
# 104-series path fully unchanged, or is 105-series-only and raises
# E_FORMAT_UNSUPPORTED otherwise. No 104/104a/104db caller is affected.
# ---------------------------------------------------------------------------

# --- \u00a72.4 Write-through caching & transactional batching -----------------

def _bejson_content_hash(doc: dict) -> str:
    raw = json.dumps(doc.get("Fields", []), sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]

def _bejson_row_offset(doc: dict) -> int:
    """Reserved leading columns in a row that Fields does not describe:
    0 for 104-series, 1 for 105/105a (record_uuid). For 105db this is 1 for
    every field EXCEPT Fields[0] -- see _bejson_core_abs_col(); never add this
    offset blindly to a 105db field index."""
    fmt = doc.get("Format_Version")
    return 1 if fmt in ("105", "105a") else 0

def bejson_core_abs_col(doc: dict, field_idx: int) -> int:
    """Public absolute Values-row column for Fields[field_idx].
    105/105a: row = [record_uuid, *Fields] -> field_idx + 1.
    Legacy 104-series: field_idx."""
    fmt = doc.get("Format_Version")
    return field_idx + (1 if fmt in ("105", "105a") else 0)

def _bejson_core_abs_col(doc: dict, field_idx: int) -> int:
    return bejson_core_abs_col(doc, field_idx)

def bejson_core_coerce_value(value, field_type: str):
    """Strict BEJSON cell type check/coercion (P4 canonical contract).
    None passes through; non-conforming types (including bool-as-int, NaN/Inf, strings) raise E_TYPE_MISMATCH (8)."""
    if value is None:
        return None
    from lib_bejson_Core_bejson_validator import _bejson_validator_type_problem
    problem = _bejson_validator_type_problem(value, field_type)
    if problem:
        raise BEJSONCoreError(f"E_TYPE_MISMATCH: coerce ({field_type}): {problem}", code=E_TYPE_MISMATCH)
    return value


def _bejson_fields_fingerprint(doc: dict) -> tuple:
    """O(1) boundary probe of the field layout (version, length, and first/mid/last name+uuid)."""
    fields = doc.get("Fields")
    if not isinstance(fields, list):
        return (doc.get("Format_Version"), -1)
    n = len(fields)
    if n == 0:
        return (doc.get("Format_Version"), 0)
    f0, fm, fl = fields[0], fields[n >> 1], fields[n - 1]
    return (
        doc.get("Format_Version"),
        n,
        (f0.get("name"), f0.get("field_uuid")) if isinstance(f0, dict) else f0,
        (fm.get("name"), fm.get("field_uuid")) if isinstance(fm, dict) else fm,
        (fl.get("name"), fl.get("field_uuid")) if isinstance(fl, dict) else fl,
    )

def _bejson_core_build_field_map(doc: dict) -> dict:
    by_name, by_uuid = {}, {}
    for idx, field in enumerate(doc.get("Fields", [])):
        by_name[field["name"]] = idx
        by_uuid[field.get("field_uuid")] = idx
    return _FieldMap({
        "by_name": by_name,                                     # name -> Fields index
        "by_uuid": by_uuid,                                     # field_uuid -> Fields index
        "by_name_row": {n: _bejson_core_abs_col(doc, i) for n, i in by_name.items()},  # name -> row position
        "content_hash": _bejson_content_hash(doc),
        "fingerprint": _bejson_fields_fingerprint(doc),
    })

def _bejson_is_105_cache(cached) -> bool:
    """True only for an engine-built _FieldMap 105 cache (forged/JSON-loaded dicts fail O(1) provenance)."""
    return isinstance(cached, _FieldMap) and isinstance(cached.get("by_name"), dict) and "fingerprint" in cached

def _bejson_core_invalidate_cache(doc: dict) -> None:
    """Rebuilds the 105-series field map cache, unless inside an open
    bejson_core_transaction() block -- then it just flags dirty and defers."""
    if doc.get("_bejson_txn_active"):
        doc["_bejson_txn_dirty"] = True
        return
    doc["_bejson_field_map"] = _bejson_core_build_field_map(doc)

def _bejson_get_field_map_cache(doc: dict) -> dict:
    """105-series field map cache. SELF-MAINTAINING: every read checks the
    cache against the document's current field layout and (re)builds it if
    it is missing, the wrong shape, or out of date -- callers never build or
    refresh it. Every 105 lookup, load and mutation goes through here."""
    cached = doc.get("_bejson_field_map")
    if not _bejson_is_105_cache(cached) or cached["fingerprint"] != _bejson_fields_fingerprint(doc):
        cached = doc["_bejson_field_map"] = _bejson_core_build_field_map(doc)
    return cached

@contextmanager
def bejson_core_transaction(doc: dict):
    """
    Batches N mutations into exactly one field-map rebuild, applied at exit.
    Use for bulk pastes / CSV imports against a 105-series doc:

        with bejson_core_transaction(doc):
            for row in csv_rows:
                bejson_core_add_record_105(doc, row)
    """
    doc["_bejson_txn_active"] = True
    doc["_bejson_txn_dirty"] = False
    try:
        yield doc
    finally:
        doc["_bejson_txn_active"] = False
        if doc.get("_bejson_txn_dirty"):
            doc["_bejson_field_map"] = _bejson_core_build_field_map(doc)
        doc.pop("_bejson_txn_dirty", None)

def bejson_core_serialize(doc: dict) -> dict:
    """Strip-on-Serialize: drop every runtime key ('_' / '*' prefix) before
    writing to disk. _bejson_txn_active/_bejson_txn_dirty are runtime keys
    too, so a transaction left open across a crash never reaches disk."""
    return {k: v for k, v in doc.items() if not (k.startswith("_") or k.startswith("*"))}

_UUID_INDEX_CACHE: dict = {}
_UUID_INDEX_CACHE_MAX = 64

def _bejson_core_invalidate_row_index(doc: dict) -> None:
    """Drop only the lazy record_uuid -> row index without mutating doc or rehashing Fields."""
    if isinstance(doc, dict):
        _UUID_INDEX_CACHE.pop(id(doc), None)

def _bejson_core_get_row_index(doc: dict) -> dict:
    values = doc.get("Values", [])
    doc_id = id(doc)
    val_id = id(values)
    val_len = len(values)
    entry = _UUID_INDEX_CACHE.get(doc_id)
    if entry is not None and entry[0] == val_id and entry[1] == val_len:
        return entry[2]
    new_idx = {}
    for i, row in enumerate(values):
        if len(row) > 0:
            new_idx[row[0]] = i
    if len(_UUID_INDEX_CACHE) >= _UUID_INDEX_CACHE_MAX:
        _UUID_INDEX_CACHE.pop(next(iter(_UUID_INDEX_CACHE)))
    _UUID_INDEX_CACHE[doc_id] = (val_id, val_len, new_idx)
    return new_idx

def _bejson_core_find_row_by_uuid(doc: dict, record_uuid: str) -> Optional[int]:
    values = doc.get("Values", [])
    idx = _bejson_core_get_row_index(doc)
    pos = idx.get(record_uuid)
    if pos is not None and 0 <= pos < len(values) and len(values[pos]) > 0 and values[pos][0] == record_uuid:
        return pos
    # Fallback rebuild if rows were mutated directly outside Core helpers
    _bejson_core_invalidate_row_index(doc)
    idx = _bejson_core_get_row_index(doc)
    pos = idx.get(record_uuid)
    if pos is not None and 0 <= pos < len(values) and len(values[pos]) > 0 and values[pos][0] == record_uuid:
        return pos
    return None

# --- \u00a72.1 Hybrid Index Resolver ------------------------------------------

def bejson_core_resolve_field_index(doc: dict, field_target: Union[str, Dict[str, str]]) -> int:
    """
    Resolve a field's positional index using its field_uuid, its name, or
    both (double-verification dict). Never trust a hardcoded position for a
    105-series document -- the field map cache is the only source of truth.

    field_target forms:
      "author_name"                                  -> resolve by name
      "6e1c2b4a-...-uuid"                             -> resolve by field_uuid
      {"name": "author_name", "field_uuid": "6e1..."} -> both must agree
    """
    fmt = doc.get("Format_Version")
    if fmt not in _105_SERIES:
        raise BEJSONCoreError(
            f"E_FORMAT_UNSUPPORTED: resolve_field_index requires a 105-series document, got {fmt!r}",
            code=E_FORMAT_UNSUPPORTED,
        )

    field_map = _bejson_get_field_map_cache(doc)

    if isinstance(field_target, dict):
        name, fuuid = field_target.get("name"), field_target.get("field_uuid")
        by_name = field_map["by_name"].get(name)
        by_uuid = field_map["by_uuid"].get(fuuid)
        if by_name is None or by_uuid is None or by_name != by_uuid:
            raise BEJSONCoreError(
                f"E_FIELD_INTEGRITY_MISMATCH: name={name!r} resolves to {by_name!r}, "
                f"field_uuid={fuuid!r} resolves to {by_uuid!r}",
                code=E_FIELD_INTEGRITY_MISMATCH,
            )
        return _bejson_core_abs_col(doc, by_name)

    if field_target in field_map["by_uuid"]:
        return _bejson_core_abs_col(doc, field_map["by_uuid"][field_target])
    if field_target in field_map["by_name"]:
        return _bejson_core_abs_col(doc, field_map["by_name"][field_target])

    raise BEJSONCoreError(
        f"E_FIELD_INTEGRITY_MISMATCH: unresolvable target {field_target!r}",
        code=E_FIELD_INTEGRITY_MISMATCH,
    )

# --- \u00a72.2 Dual-Key Write Verification ------------------------------------

def _bejson_core_check_value_type(field: dict, value, where: str) -> None:
    """Same typing rule the validator applies (None always allowed)."""
    from lib_bejson_Core_bejson_validator import _bejson_validator_type_problem
    problem = _bejson_validator_type_problem(value, field.get("type"))
    if problem:
        raise BEJSONCoreError(f"E_TYPE_MISMATCH: {where} ({field.get('name')}): {problem}",
                               code=E_TYPE_MISMATCH)

def bejson_core_write_cell(
    doc: dict,
    record_uuid: str,
    field_uuid: str,
    new_value,
    *,
    expected_row: int = None,
    expected_col: int = None,
) -> dict:
    """
    Write new_value into the cell identified by (record_uuid, field_uuid).
    expected_row/expected_col are the caller's last-known coordinates -- a
    mismatch does not fail the write; it re-locates and heals it, reporting
    healed: true so the caller can refresh its cached coordinates.
    """
    if doc.get("Format_Version") not in _105_SERIES:
        raise BEJSONCoreError(
            f"E_FORMAT_UNSUPPORTED: write_cell requires a 105-series document, "
            f"got {doc.get('Format_Version')!r}. Use bejson_core_update_field() for 104-series.",
            code=E_FORMAT_UNSUPPORTED,
        )

    field_map = _bejson_get_field_map_cache(doc)
    col = field_map["by_uuid"].get(field_uuid)
    if col is None:
        raise BEJSONCoreError(f"E_FIELD_INTEGRITY_MISMATCH: unknown field_uuid {field_uuid!r}",
                               code=E_FIELD_INTEGRITY_MISMATCH)

    row = _bejson_core_find_row_by_uuid(doc, record_uuid)
    if row is None:
        raise BEJSONCoreError(f"E_RECORD_NOT_FOUND: unknown record_uuid {record_uuid!r}",
                               code=E_RECORD_NOT_FOUND)

    abs_col = _bejson_core_abs_col(doc, col)
    _bejson_core_check_value_type(doc["Fields"][col], new_value, f"write_cell record {record_uuid}")

    healed = False
    if expected_row is not None and expected_row != row:
        healed = True
    if expected_col is not None and expected_col != abs_col:
        healed = True

    doc["Values"][row][abs_col] = new_value
    if doc.get("_bejson_txn_active"):
        doc["_bejson_txn_dirty"] = True

    return {
        "row": row, "col": abs_col, "healed": healed,
        "field_map_version": doc["_bejson_field_map"]["content_hash"],
    }

# --- \u00a72.3 Automatic UUID Schema Generation -------------------------------

def _bejson_core_add_field_legacy_104(doc: dict, name: str, field_type: str) -> None:
    """No add_field precedent existed for 104-series prior to this plan;
    this is a new, self-contained capability -- append the field and pad
    every existing row with None so structural validity (E_RECORD_LENGTH_MISMATCH)
    is preserved. Does not touch bejson_core_add_record or any other
    existing 104-series function."""
    doc.setdefault("Fields", []).append({"name": name, "type": field_type})
    for row in doc.get("Values", []):
        row.append(None)
    bejson_core_get_field_map(doc)  # self-validating: fingerprint changed -> rebuilt now, not on next lookup

def bejson_core_add_field(doc: dict, name: str, field_type: str) -> Optional[str]:
    """Version-dispatched field adder. 104-series: appends + pads rows,
    returns None (no UUID concept). 105-series: generates a field_uuid."""
    if doc.get("Format_Version") not in _105_SERIES:
        _bejson_core_add_field_legacy_104(doc, name, field_type)
        return None

    from lib_bejson_Core_bejson_validator import VALID_FIELD_TYPES
    if field_type not in VALID_FIELD_TYPES:
        raise BEJSONCoreError(
            f"E_FIELD_INTEGRITY_MISMATCH: field_type must be one of {sorted(VALID_FIELD_TYPES)}, "
            f"got {field_type!r}",
            code=E_FIELD_INTEGRITY_MISMATCH,
        )
    existing_names = {f["name"] for f in doc.get("Fields", [])}
    existing_uuids = {f.get("field_uuid") for f in doc.get("Fields", [])}
    if name in existing_names:
        raise BEJSONCoreError(f"E_DUPLICATE_FIELD_NAME: {name!r} already exists",
                               code=E_DUPLICATE_FIELD_NAME)

    new_uuid = str(_uuid.uuid4())
    while new_uuid in existing_uuids:  # collision is ~impossible; regenerate defensively anyway
        new_uuid = str(_uuid.uuid4())

    doc.setdefault("Fields", []).append({"name": name, "type": field_type, "field_uuid": new_uuid})
    # Bugfix vs. Master_Plan_Rev2 \u00a72.3 draft: the plan's add_field never padded
    # existing rows, which desyncs positional integrity the moment an older
    # row is addressed by absolute column (write_cell, remove_field) after a
    # newer row picks up the field. Every row gets None for the new column,
    # matching what the 104-series legacy path already does above.
    for row in doc.get("Values", []):
        row.append(None)
    _bejson_core_invalidate_cache(doc)
    return new_uuid

def bejson_core_add_record_105(doc: dict, values: list) -> str:
    """105-series record adder (UUID-addressed). Named _105 rather than
    overloading bejson_core_add_record -- see file Changelog for why. For
    104-series documents, use the existing bejson_core_add_record()."""
    if doc.get("Format_Version") not in _105_SERIES:
        raise BEJSONCoreError(
            f"E_FORMAT_UNSUPPORTED: add_record_105 requires a 105-series document, "
            f"got {doc.get('Format_Version')!r}. Use bejson_core_add_record() for 104-series.",
            code=E_FORMAT_UNSUPPORTED,
        )

    fields = doc.get("Fields", [])
    if len(values) != len(fields):
        raise BEJSONCoreError(
            f"E_RECORD_LENGTH_MISMATCH: add_record_105 expects {len(fields)} values "
            f"(one per field, WITHOUT record_uuid), got {len(values)}",
            code=E_RECORD_LENGTH_MISMATCH,
        )
    for j, f in enumerate(fields):
        _bejson_core_check_value_type(f, values[j], "add_record_105 value")
    record_uuid = str(_uuid.uuid4())
    row = [record_uuid] + list(values)

    values_list = doc.setdefault("Values", [])
    values_list.append(row)
    if doc.get("_bejson_txn_active"):
        doc["_bejson_txn_dirty"] = True
    entry = _UUID_INDEX_CACHE.get(id(doc))
    if entry is not None and entry[0] == id(values_list) and entry[1] == len(values_list) - 1:
        entry[2][record_uuid] = len(values_list) - 1
        _UUID_INDEX_CACHE[id(doc)] = (entry[0], len(values_list), entry[2])
    else:
        _bejson_core_invalidate_row_index(doc)
    return record_uuid

# --- \u00a72.5 Additional Core Mutators (remove_field / delete_record) -------

def bejson_core_remove_field(doc: dict, field_target: str) -> None:
    """Version-dispatched field remover.
    105-series: removed by field_uuid or name (never by index, so a
    concurrent edit can't remove the wrong column); cache evicted immediately.
    104-series: new capability (no prior remove_field existed) -- removed by
    name only, since 104 Fields align 1:1 with Values columns with no offset."""
    if doc.get("Format_Version") not in _105_SERIES:
        fields = doc.get("Fields", [])
        col = next((i for i, f in enumerate(fields) if f.get("name") == field_target), None)
        if col is None:
            raise BEJSONCoreError(f"E_FIELD_INTEGRITY_MISMATCH: unknown field {field_target!r}",
                                   code=E_FIELD_INTEGRITY_MISMATCH)
        del fields[col]
        for row in doc.get("Values", []):
            if len(row) > col:
                del row[col]
        return

    field_map = _bejson_get_field_map_cache(doc)
    col = field_map["by_uuid"].get(field_target)
    if col is None:
        col = field_map["by_name"].get(field_target)
    if col is None:
        raise BEJSONCoreError(f"E_FIELD_INTEGRITY_MISMATCH: unknown field {field_target!r}",
                               code=E_FIELD_INTEGRITY_MISMATCH)

    # Pure 105/105a: all declared fields are removable by UUID or name
    abs_col = _bejson_core_abs_col(doc, col)
    del doc["Fields"][col]
    for row in doc["Values"]:
        del row[abs_col]

    _bejson_core_invalidate_cache(doc)

def bejson_core_delete_record(doc: dict, record_uuid: str) -> None:
    """105-series only: removed by record_uuid (never by row offset, so
    removal is immune to coordinate drift from other in-flight writes).
    104-series has no record_uuid concept -- use bejson_core_remove_record(doc, index)."""
    if doc.get("Format_Version") not in _105_SERIES:
        raise BEJSONCoreError(
            f"E_FORMAT_UNSUPPORTED: delete_record requires a 105-series document, "
            f"got {doc.get('Format_Version')!r}. Use bejson_core_remove_record() for 104-series.",
            code=E_FORMAT_UNSUPPORTED,
        )

    row = _bejson_core_find_row_by_uuid(doc, record_uuid)
    if row is None:
        raise BEJSONCoreError(f"E_RECORD_NOT_FOUND: unknown record_uuid {record_uuid!r}",
                               code=E_RECORD_NOT_FOUND)

    del doc["Values"][row]
    if doc.get("_bejson_txn_active"):
        doc["_bejson_txn_dirty"] = True
    _bejson_core_invalidate_row_index(doc)

# --- \u00a72.6 Read-Only Integrity Verification -------------------------------

def bejson_core_verify_105_integrity(doc: dict) -> dict:
    """
    Read-only health check for a 105-series document. Never writes to disk,
    never mutates doc. Safe for cron / background-service use.
    """
    if doc.get("Format_Version") not in _105_SERIES:
        return {"ok": False, "reason": "E_FORMAT_UNSUPPORTED", "errors": []}

    from lib_bejson_Core_bejson_validator import bejson_validator_check_105_strict_integrity
    errors = bejson_validator_check_105_strict_integrity(doc)
    field_map = _bejson_core_build_field_map(doc)  # built fresh, cache untouched

    return {
        "ok": len(errors) == 0,
        "field_count": len(doc.get("Fields", [])),
        "record_count": len(doc.get("Values", [])),
        "field_map_content_hash": field_map["content_hash"],
        "errors": errors,
    }

# ---------------------------------------------------------------------------
# Phase 8 (2026-08-22): Core Library Function Enhancements -- the 4 functions
# selected as highest-impact / lowest-effort from that proposal. Same rule
# as everything above: 105-series only where noted, and every function
# gates on Format_Version up front.
# ---------------------------------------------------------------------------

def bejson_core_define_field(
    doc: dict,
    name: str,
    field_type: str,
    *,
    fk_target_entity: str = None,
    fk_on_delete: str = None,
) -> str:
    """
    The one sanctioned way to add a field to a 105-series document under
    construction. Validates EAGERLY, before the field is ever appended --
    nothing is written to doc["Fields"] on a failed call:
      - field_type must be one of BEJSON's 6 canonical types
      - name must not already exist on this document
      - fk_on_delete, if given, requires fk_target_entity and must be one
        of restrict/cascade/null (Phase 6 convention)
    Returns the generated field_uuid.
    """
    if doc.get("Format_Version") not in _105_SERIES:
        raise BEJSONCoreError(
            f"E_FORMAT_UNSUPPORTED: define_field requires a 105-series document, "
            f"got {doc.get('Format_Version')!r}",
            code=E_FORMAT_UNSUPPORTED,
        )

    from lib_bejson_Core_bejson_validator import VALID_FIELD_TYPES
    if field_type not in VALID_FIELD_TYPES:
        raise BEJSONCoreError(
            f"E_FIELD_INTEGRITY_MISMATCH: field_type must be one of {sorted(VALID_FIELD_TYPES)}, "
            f"got {field_type!r}",
            code=E_FIELD_INTEGRITY_MISMATCH,
        )

    existing_names = {f["name"] for f in doc.get("Fields", [])}
    if name in existing_names:
        raise BEJSONCoreError(f"E_DUPLICATE_FIELD_NAME: {name!r} already exists",
                               code=E_DUPLICATE_FIELD_NAME)

    if fk_on_delete is not None:
        if fk_target_entity is None:
            raise BEJSONCoreError(
                f"E_FIELD_INTEGRITY_MISMATCH: fk_on_delete requires fk_target_entity to also be set",
                code=E_FIELD_INTEGRITY_MISMATCH,
            )
        if fk_on_delete not in ("restrict", "cascade", "null"):
            raise BEJSONCoreError(
                f"E_FIELD_INTEGRITY_MISMATCH: fk_on_delete must be restrict/cascade/null, "
                f"got {fk_on_delete!r}",
                code=E_FIELD_INTEGRITY_MISMATCH,
            )

    new_uuid = str(_uuid.uuid4())
    while new_uuid in {f.get("field_uuid") for f in doc.get("Fields", [])}:
        new_uuid = str(_uuid.uuid4())  # collision is ~impossible; regenerate defensively anyway

    field = {"name": name, "type": field_type, "field_uuid": new_uuid}
    if fk_target_entity is not None: field["fk_target_entity"] = fk_target_entity
    if fk_on_delete is not None:    field["fk_on_delete"] = fk_on_delete

    doc.setdefault("Fields", []).append(field)
    for row in doc.get("Values", []):
        row.append(None)  # positional integrity -- same fix applied to add_field in Phase 2
    _bejson_core_invalidate_cache(doc)
    return new_uuid


# ==============================================================================
# CONVERGED 105SF CORE ENGINE (Official BEJSON Core: 105 | 105a | 105SF)
# ==============================================================================
from contextlib import contextmanager as _sf_contextmanager
from pathlib import Path as _SFCorePath
from typing import Callable as _SFCallable, Iterator as _SFIterator

from lib_bejson_Core_bejson_errors import (
    E_CORE_INVALID_OPERATION,
    E_FIELD_INTEGRITY_MISMATCH,
    E_INVALID_FIELDS,
    E_INVALID_JSON,
    E_INVALID_RECORDS_TYPE,
    E_INVALID_VERSION,
    E_MFDB_FK_CASCADE_CYCLE,
    E_MFDB_FK_INVALID_ON_DELETE,
    E_MFDB_FK_RESTRICT_VIOLATION,
    E_MFDB_FK_UNRESOLVED,
    E_RECORD_NOT_FOUND,
    E_RESERVED_KEY_COLLISION,
    E_SF_DUPLICATE_RECORD_UUID,
    E_SF_INVALID_ENTITY_NAME,
    E_TYPE_MISMATCH,
)
from lib_bejson_Core_bejson_validator import (
    ALLOWED_FK_ACTIONS,
    ALLOWED_TYPES,
    ENTITY_NAME_RE,
    IN_MEMORY_SF_KEYS,
    SUPPORTED_SF_VERSIONS,
    _is_valid_uuid4,
    _matches_type,
    validate_sf_document,
)

_shared_atomic_write = bejson_core_atomic_write

SF_FIELD_MAP_CACHE_KEY = "_bejson_field_map"


class SFCoreError(Exception):
    """Base error for BEJSON SF (104SF / 105SF) operations."""

    def __init__(self, message: str, code: int = E_CORE_INVALID_OPERATION) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code


class SFCascadeCycleError(SFCoreError):
    """Raised when an FK cascade encounters a cycle (E_MFDB_FK_CASCADE_CYCLE = 45)."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code=E_MFDB_FK_CASCADE_CYCLE)


def sf_core_serialize(doc: dict[str, Any]) -> dict[str, Any]:
    """Strip-on-Serialize: drop every runtime key ('_' / '*' prefix) before persisting."""
    return {k: v for k, v in doc.items() if not (k.startswith("_") or k.startswith("*"))}


def _fallback_atomic_write(path: str | _SFCorePath, doc: dict[str, Any], indent: int = 2) -> None:
    target = _SFCorePath(path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".bejson_sf_", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(sf_core_serialize(doc), fh, indent=indent, ensure_ascii=False, allow_nan=False)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, target)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def _sf_fields_fingerprint(doc: dict[str, Any]) -> tuple[Any, ...]:
    """
    Fast structural tuple fingerprint for the hot path (no json.dumps / SHA-256).
    Captures Format_Version, Records_Type order, and every entity's field names,
    field_uuids, and FK declarations so any schema mutation invalidates the cache.
    """
    entities = doc.get("Records_Type")
    if not isinstance(entities, list):
        return (doc.get("Format_Version"), ())
    ent_sigs = tuple(
        (
            ent,
            tuple(
                (
                    f.get("name"),
                    f.get("field_uuid"),
                    f.get("fk_target_entity"),
                    f.get("fk_on_delete"),
                )
                for f in doc.get(f"Fields_{ent}", ())
                if isinstance(f, dict)
            ),
        )
        for ent in entities
    )
    return (doc.get("Format_Version"), ent_sigs)


def _sf_is_valid_cache(cached: Any) -> bool:
    return (
        isinstance(cached, dict)
        and isinstance(cached.get("by_entity"), dict)
        and isinstance(cached.get("by_uuid"), dict)
        and isinstance(cached.get("reverse_fks"), dict)
        and "fingerprint" in cached
    )


def _sf_build_field_map(doc: dict[str, Any]) -> dict[str, Any]:
    """Build two-level O(1) field_map for 104SF (0-offset) or 105SF (uniform +1 offset)."""
    version = doc.get("Format_Version")
    if version not in SUPPORTED_SF_VERSIONS:
        raise SFCoreError(
            f"Expected Format_Version in {sorted(SUPPORTED_SF_VERSIONS)}, got '{version}'.",
            code=E_INVALID_VERSION,
        )

    is_105sf = version == "105SF"
    row_offset = 1 if is_105sf else 0
    entities = doc["Records_Type"]

    by_entity: dict[str, dict[str, Any]] = {}
    global_by_uuid: dict[str, tuple[str, int]] = {}
    reverse_fks: dict[str, list[tuple[str, int, str, str]]] = {ent: [] for ent in entities}

    for ent in entities:
        fields = doc[f"Fields_{ent}"]
        by_name_row: dict[str, int] = {}
        by_col_type: dict[int, str] = {}
        ent_by_uuid: dict[str, int] = {}
        fk_fields: dict[int, tuple[str, str]] = {}

        for idx, f_def in enumerate(fields):
            row_col = idx + row_offset
            f_name = f_def["name"]
            by_name_row[f_name] = row_col
            by_col_type[row_col] = f_def["type"]

            if is_105sf:
                f_uuid = f_def["field_uuid"]
                ent_by_uuid[f_uuid] = row_col
                global_by_uuid[f_uuid] = (ent, row_col)

                target_ent = f_def.get("fk_target_entity")
                if target_ent is not None:
                    action = f_def.get("fk_on_delete")
                    if action not in ALLOWED_FK_ACTIONS:
                        raise SFCoreError(
                            f"Field '{ent}.{f_name}' declares fk_target_entity with missing or invalid fk_on_delete {action!r}.",
                            code=E_MFDB_FK_INVALID_ON_DELETE,
                        )
                    fk_fields[row_col] = (target_ent, action)
                    reverse_fks.setdefault(target_ent, []).append((ent, row_col, action, f_name))

        by_entity[ent] = {
            "by_name_row": by_name_row,
            "by_col_type": by_col_type,
            "by_uuid": ent_by_uuid,
            "row_width": len(fields) + row_offset,
            "fk_fields": fk_fields,
        }

    return {
        "format_version": version,
        "by_entity": by_entity,
        "by_uuid": global_by_uuid,
        "reverse_fks": reverse_fks,
        "fingerprint": _sf_fields_fingerprint(doc),
    }


def _sf_invalidate_cache(doc: dict[str, Any]) -> None:
    """Rebuild the SF field map cache immediately, or defer if inside sf_core_transaction()."""
    if doc.get("_bejson_txn_active"):
        doc["_bejson_txn_dirty"] = True
        return
    doc[SF_FIELD_MAP_CACHE_KEY] = _sf_build_field_map(doc)


def sf_core_get_field_map(doc: dict[str, Any]) -> dict[str, Any]:
    """
    Self-maintaining two-level O(1) field_map cache attached to doc['_bejson_field_map'].
    Checks the fast tuple fingerprint on every call and transparently rebuilds if missing
    or stale — callers never need to build or pass field_map manually.
    """
    cached = doc.get(SF_FIELD_MAP_CACHE_KEY)
    if _sf_is_valid_cache(cached) and cached["fingerprint"] == _sf_fields_fingerprint(doc):
        return cached
    rebuilt = _sf_build_field_map(doc)
    doc[SF_FIELD_MAP_CACHE_KEY] = rebuilt
    return rebuilt


def sf_core_field_map_is_fresh(doc: dict[str, Any], field_map: dict[str, Any] | None = None) -> bool:
    """
    Return True iff the field_map (or doc's attached _bejson_field_map cache when omitted)
    matches the current document schema.
    """
    target = field_map if field_map is not None else doc.get(SF_FIELD_MAP_CACHE_KEY)
    if not _sf_is_valid_cache(target):
        return False
    return target["fingerprint"] == _sf_fields_fingerprint(doc)


def _ensure_field_map(doc: dict[str, Any], field_map: dict[str, Any] | None) -> dict[str, Any]:
    if field_map is not None:
        if _sf_is_valid_cache(field_map) and field_map["fingerprint"] == _sf_fields_fingerprint(doc):
            return field_map
    return sf_core_get_field_map(doc)


@_sf_contextmanager
def sf_core_transaction(doc: dict[str, Any]) -> _SFIterator[dict[str, Any]]:
    """Batch multiple SF mutations into a single field-map rebuild on exit."""
    doc["_bejson_txn_active"] = True
    doc["_bejson_txn_dirty"] = False
    try:
        yield doc
    finally:
        doc["_bejson_txn_active"] = False
        if doc.get("_bejson_txn_dirty"):
            doc[SF_FIELD_MAP_CACHE_KEY] = _sf_build_field_map(doc)
        doc.pop("_bejson_txn_dirty", None)
        doc.pop("_bejson_txn_active", None)


def sf_core_define_field(
    name: str,
    field_type: str,
    *,
    format_version: str = "105SF",
    field_uuid: str | None = None,
    fk_target_entity: str | None = None,
    fk_on_delete: str | None = None,
) -> dict[str, Any]:
    """Construct a compliant 104SF or 105SF field descriptor (with optional FK metadata for 105SF)."""
    if format_version not in SUPPORTED_SF_VERSIONS:
        raise SFCoreError(f"Unsupported SF format_version '{format_version}'.", code=E_INVALID_VERSION)
    if not name or name.startswith("_") or (format_version == "105SF" and name == "record_uuid"):
        raise SFCoreError(f"Invalid or reserved field name '{name}'.", code=E_RESERVED_KEY_COLLISION)
    if field_type not in ALLOWED_TYPES:
        raise SFCoreError(f"Unsupported field type '{field_type}'.", code=E_INVALID_FIELDS)

    spec: dict[str, Any] = {"name": name, "type": field_type}
    if format_version != "105SF":
        raise SFCoreError(f"Unsupported SF Format_Version {format_version!r} (only '105SF' is supported).", code=E_FORMAT_UNSUPPORTED)
    # Pure 105SF: field_uuid required, FK metadata allowed
    if field_uuid is not None and not _is_valid_uuid4(field_uuid):
        raise SFCoreError(f"Invalid UUIDv4 field_uuid '{field_uuid}'.", code=E_FIELD_INTEGRITY_MISMATCH)
    spec["field_uuid"] = field_uuid or str(uuid.uuid4())
    if fk_target_entity is not None:
        if field_type != "string":
            raise SFCoreError(f"FK field '{name}' must have type 'string'.", code=E_MFDB_FK_INVALID_ON_DELETE)
        action = fk_on_delete or "restrict"
        if action not in ALLOWED_FK_ACTIONS:
            raise SFCoreError(f"Invalid fk_on_delete '{action}'.", code=E_MFDB_FK_INVALID_ON_DELETE)
        spec["fk_target_entity"] = fk_target_entity
        spec["fk_on_delete"] = action
    elif fk_on_delete is not None:
        raise SFCoreError(f"Field '{name}' declares fk_on_delete without fk_target_entity.", code=E_MFDB_FK_INVALID_ON_DELETE)
    return spec


def sf_core_create_document(
    entities: dict[str, list[dict[str, Any]]],
    *,
    format_version: str = "105SF",
    validate: bool = True,
) -> dict[str, Any]:
    """Create a new empty 104SF or 105SF document (born warm with cached _bejson_field_map)."""
    if format_version not in SUPPORTED_SF_VERSIONS:
        raise SFCoreError(f"Unsupported SF format_version '{format_version}'.", code=E_INVALID_VERSION)
    if len(entities) < 2:
        raise SFCoreError(f"{format_version} requires at least 2 entities in Records_Type.", code=E_INVALID_RECORDS_TYPE)

    entity_names = list(entities.keys())
    for ent in entity_names:
        if not ENTITY_NAME_RE.match(ent):
            raise SFCoreError(f"Invalid entity identifier '{ent}'.", code=E_SF_INVALID_ENTITY_NAME)

    doc: dict[str, Any] = {
        "Format": "BEJSON",
        "Format_Version": format_version,
        "Format_Creator": "Elton Boehnen",
        "Records_Type": entity_names,
    }
    for ent, fields in entities.items():
        doc[f"Fields_{ent}"] = [dict(f) if isinstance(f, dict) else f for f in fields]
        doc[f"Values_{ent}"] = []

    if validate:
        res = validate_sf_document(doc)
        if not res.valid:
            summary = "; ".join(f"{e.code}: {e.message}" for e in res.errors)
            raise SFCoreError(f"Invalid {format_version} document: {summary}", code=res.errors[0].code)

    sf_core_get_field_map(doc)  # born warm
    return doc


def _sf_get_uuid_index(doc: dict[str, Any], fmap: dict[str, Any]) -> dict[str, Any]:
    """Row-count-stamped O(1) UUID index cached on fmap (auto-rebuilds on external row mutation)."""
    entities = doc["Records_Type"]
    counts = tuple(len(doc[f"Values_{ent}"]) for ent in entities)
    idx = fmap.get("_uuid_index")
    if idx is not None and idx["counts"] == counts:
        return idx
    by_entity: dict[str, set[str]] = {}
    all_uuids: set[str] = set()
    for ent in entities:
        s = {row[0] for row in doc[f"Values_{ent}"] if row}
        by_entity[ent] = s
        all_uuids.update(s)
    idx = {"counts": counts, "by_entity": by_entity, "all_uuids": all_uuids}
    fmap["_uuid_index"] = idx
    return idx


def _entity_uuid_set(doc: dict[str, Any], entity: str, fmap: dict[str, Any] | None = None) -> set[str]:
    if fmap is not None and fmap.get("format_version") == "105SF":
        return _sf_get_uuid_index(doc, fmap)["by_entity"].get(entity, set())
    return {row[0] for row in doc[f"Values_{entity}"] if row}


def _all_record_uuids(doc: dict[str, Any], fmap: dict[str, Any] | None = None) -> set[str]:
    if fmap is not None and fmap.get("format_version") == "105SF":
        return _sf_get_uuid_index(doc, fmap)["all_uuids"]
    out: set[str] = set()
    for ent in doc["Records_Type"]:
        for row in doc[f"Values_{ent}"]:
            if row:
                out.add(row[0])
    return out


def sf_core_add_record(
    doc: dict[str, Any],
    entity: str,
    record: dict[str, Any],
    *,
    record_uuid: str | None = None,
    field_map: dict[str, Any] | None = None,
    enforce_fk: bool = True,
) -> str | int:
    """
    Append a dense row to Values_<entity>.
    Returns assigned record_uuid (str) for 105SF, or appended row index (int) for 104SF.
    """
    fmap = _ensure_field_map(doc, field_map)
    ent_meta = fmap["by_entity"].get(entity)
    if ent_meta is None:
        raise SFCoreError(f"Unknown entity '{entity}'.", code=E_INVALID_RECORDS_TYPE)

    unknown = set(record.keys()) - set(ent_meta["by_name_row"].keys())
    if unknown:
        raise SFCoreError(f"Unknown fields for '{entity}': {sorted(unknown)}", code=E_INVALID_FIELDS)

    is_105sf = fmap["format_version"] == "105SF"
    row: list[Any] = [None] * ent_meta["row_width"]
    col_types = ent_meta["by_col_type"]

    rec_id: str | None = None
    uuid_idx: dict[str, Any] | None = None
    if is_105sf:
        if record_uuid is not None and not _is_valid_uuid4(record_uuid):
            raise SFCoreError(f"Invalid UUIDv4 record_uuid '{record_uuid}'.", code=E_RECORD_NOT_FOUND)
        rec_id = record_uuid or str(uuid.uuid4())
        uuid_idx = _sf_get_uuid_index(doc, fmap)
        if rec_id in uuid_idx["all_uuids"]:
            raise SFCoreError(f"Duplicate document-wide record_uuid '{rec_id}'.", code=E_SF_DUPLICATE_RECORD_UUID)
        row[0] = rec_id

    for k, v in record.items():
        col_idx = ent_meta["by_name_row"][k]
        expected_type = col_types[col_idx]
        if not _matches_type(v, expected_type):
            raise SFCoreError(
                f"Type mismatch on '{entity}.{k}': expected {expected_type}, got {type(v).__name__}.",
                code=E_TYPE_MISMATCH,
            )
        if is_105sf and enforce_fk and col_idx in ent_meta["fk_fields"] and v is not None:
            target_ent, _ = ent_meta["fk_fields"][col_idx]
            if v not in uuid_idx["by_entity"].get(target_ent, set()):
                raise SFCoreError(
                    f"Dangling FK on '{entity}.{k}': '{v}' not found in '{target_ent}'.",
                    code=E_MFDB_FK_UNRESOLVED,
                )
        row[col_idx] = v

    doc[f"Values_{entity}"].append(row)
    if is_105sf and uuid_idx is not None and rec_id is not None:
        uuid_idx["all_uuids"].add(rec_id)
        uuid_idx["by_entity"][entity].add(rec_id)
        uuid_idx["counts"] = tuple(len(doc[f"Values_{e}"]) for e in doc["Records_Type"])
    return rec_id if is_105sf else (len(doc[f"Values_{entity}"]) - 1)


def sf_core_get_records(
    doc: dict[str, Any],
    entity: str,
    predicate: _SFCallable[[dict[str, Any]], bool] | None = None,
    *,
    field_map: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Read records for `entity` as dicts (includes 'record_uuid' for 105SF)."""
    fmap = _ensure_field_map(doc, field_map)
    ent_meta = fmap["by_entity"].get(entity)
    if ent_meta is None:
        raise SFCoreError(f"Unknown entity '{entity}'.", code=E_INVALID_RECORDS_TYPE)

    is_105sf = fmap["format_version"] == "105SF"
    cols = ent_meta["by_name_row"]
    results: list[dict[str, Any]] = []
    for row in doc[f"Values_{entity}"]:
        item: dict[str, Any] = {"record_uuid": row[0]} if is_105sf else {}
        for col_name, col_idx in cols.items():
            item[col_name] = row[col_idx]
        if predicate is None or predicate(item):
            results.append(item)
    return results


def sf_core_get_by_uuid(
    doc: dict[str, Any],
    entity: str,
    record_uuid: str,
    *,
    field_map: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Return a single 105SF record dict by (entity, record_uuid), or None."""
    fmap = _ensure_field_map(doc, field_map)
    if fmap["format_version"] != "105SF":
        raise SFCoreError("sf_core_get_by_uuid requires Format_Version '105SF'.", code=E_INVALID_VERSION)
    ent_meta = fmap["by_entity"].get(entity)
    if ent_meta is None:
        raise SFCoreError(f"Unknown entity '{entity}'.", code=E_INVALID_RECORDS_TYPE)

    cols = ent_meta["by_name_row"]
    for row in doc[f"Values_{entity}"]:
        if row[0] == record_uuid:
            item: dict[str, Any] = {"record_uuid": row[0]}
            for col_name, col_idx in cols.items():
                item[col_name] = row[col_idx]
            return item
    return None


def sf_core_update_record(
    doc: dict[str, Any],
    entity: str,
    record_uuid: str,
    updates: dict[str, Any],
    *,
    field_map: dict[str, Any] | None = None,
    enforce_fk: bool = True,
) -> bool:
    """Update fields on an existing 105SF record in-place (atomic per record). Returns True if found."""
    fmap = _ensure_field_map(doc, field_map)
    if fmap["format_version"] != "105SF":
        raise SFCoreError("sf_core_update_record requires Format_Version '105SF'.", code=E_INVALID_VERSION)
    ent_meta = fmap["by_entity"].get(entity)
    if ent_meta is None:
        raise SFCoreError(f"Unknown entity '{entity}'.", code=E_INVALID_RECORDS_TYPE)

    unknown = set(updates.keys()) - set(ent_meta["by_name_row"].keys())
    if unknown:
        raise SFCoreError(f"Unknown fields for '{entity}': {sorted(unknown)}", code=E_INVALID_FIELDS)

    col_types = ent_meta["by_col_type"]
    uuid_idx = _sf_get_uuid_index(doc, fmap) if enforce_fk else None
    for k, v in updates.items():
        col_idx = ent_meta["by_name_row"][k]
        expected_type = col_types[col_idx]
        if not _matches_type(v, expected_type):
            raise SFCoreError(
                f"Type mismatch on '{entity}.{k}': expected {expected_type}, got {type(v).__name__}.",
                code=E_TYPE_MISMATCH,
            )
        if enforce_fk and col_idx in ent_meta["fk_fields"] and v is not None:
            target_ent, _ = ent_meta["fk_fields"][col_idx]
            if v not in uuid_idx["by_entity"].get(target_ent, set()):
                raise SFCoreError(
                    f"Dangling FK on '{entity}.{k}': '{v}' not found in '{target_ent}'.",
                    code=E_MFDB_FK_UNRESOLVED,
                )

    for row in doc[f"Values_{entity}"]:
        if row[0] == record_uuid:
            for k, v in updates.items():
                row[ent_meta["by_name_row"][k]] = v
            return True
    return False


def sf_core_delete_record(
    doc: dict[str, Any],
    entity: str,
    record_uuid: str,
    *,
    field_map: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Atomically delete (entity, record_uuid) in memory on a 105SF document with FK
    cascade/restrict/null enforcement and deterministic cycle breaking.
    If any restrict or cycle error occurs, `doc` is completely untouched.
    """
    fmap = _ensure_field_map(doc, field_map)
    if fmap["format_version"] != "105SF":
        raise SFCoreError("sf_core_delete_record requires Format_Version '105SF'.", code=E_INVALID_VERSION)
    if entity not in fmap["by_entity"]:
        raise SFCoreError(f"Unknown entity '{entity}'.", code=E_INVALID_RECORDS_TYPE)
    if record_uuid not in _entity_uuid_set(doc, entity, fmap):
        raise SFCoreError(f"Record '{record_uuid}' not found in '{entity}'.", code=E_RECORD_NOT_FOUND)

    # Phase 1: Iterative two-pass plan (stack-safe, deterministic cycle breaking, diamond-safe restrict)
    to_delete: set[tuple[str, str]] = set()
    to_nullify: list[tuple[str, str, int, str]] = []
    pending_restricts: list[tuple[str, str, str, str, str]] = []
    visiting: set[tuple[str, str]] = set()
    reverse_fks = fmap["reverse_fks"]

    # Build reverse FK lookup index for O(1) child lookup per parent UUID during cascade
    rev_rows_by_edge: dict[tuple[str, int], dict[str, list[str]]] = {}
    for target_ent, edges in reverse_fks.items():
        for child_ent, col_idx, _action, _f_name in edges:
            edge_key = (child_ent, col_idx)
            if edge_key not in rev_rows_by_edge:
                idx_map: dict[str, list[str]] = {}
                for crow in doc[f"Values_{child_ent}"]:
                    fk_val = crow[col_idx]
                    if fk_val is not None:
                        idx_map.setdefault(fk_val, []).append(crow[0])
                rev_rows_by_edge[edge_key] = idx_map

    # Iterative DFS with explicit ENTER(0) / EXIT(1) frames
    stack: list[tuple[int, str, str]] = [(0, entity, record_uuid)]
    while stack:
        phase, cur_ent, cur_uuid = stack.pop()
        node = (cur_ent, cur_uuid)
        if phase == 1:
            visiting.discard(node)
            continue
        if node in visiting:
            raise SFCascadeCycleError(f"FK cascade cycle detected involving ({cur_ent}, {cur_uuid}).")
        if node in to_delete:
            continue

        visiting.add(node)
        to_delete.add(node)
        stack.append((1, cur_ent, cur_uuid))

        cascade_children: list[tuple[str, str]] = []
        for child_ent, col_idx, action, f_name in reverse_fks.get(cur_ent, ()):
            child_uuids = rev_rows_by_edge.get((child_ent, col_idx), {}).get(cur_uuid, ())
            for child_uuid in child_uuids:
                if action == "restrict":
                    pending_restricts.append((child_ent, child_uuid, f_name, cur_ent, cur_uuid))
                elif action == "cascade":
                    cascade_children.append((child_ent, child_uuid))
                elif action == "null":
                    to_nullify.append((child_ent, child_uuid, col_idx, f_name))
                else:
                    raise SFCoreError(
                        f"Field '{child_ent}.{f_name}' has invalid fk_on_delete {action!r}.",
                        code=E_MFDB_FK_INVALID_ON_DELETE,
                    )

        for c_ent, c_uuid in reversed(cascade_children):
            stack.append((0, c_ent, c_uuid))

    # Pass 2: Enforce restrict constraints only after full cascade closure is computed
    for child_ent, child_uuid, f_name, cur_ent, cur_uuid in pending_restricts:
        if (child_ent, child_uuid) not in to_delete:
            raise SFCoreError(
                f"FK restrict violation: '{child_ent}.{f_name}' on record '{child_uuid}' "
                f"references '{cur_ent}' record '{cur_uuid}'.",
                code=E_MFDB_FK_RESTRICT_VIOLATION,
            )

    # Phase 2: Commit atomically in memory
    deleted_by_entity: dict[str, set[str]] = {}
    for del_ent, del_uuid in to_delete:
        deleted_by_entity.setdefault(del_ent, set()).add(del_uuid)

    applied_nulls: list[tuple[str, str, str]] = []
    null_index: dict[tuple[str, str], list[tuple[int, str]]] = {}
    for child_ent, child_uuid, col_idx, f_name in to_nullify:
        if (child_ent, child_uuid) not in to_delete:
            null_index.setdefault((child_ent, child_uuid), []).append((col_idx, f_name))

    for ent in doc["Records_Type"]:
        del_set = deleted_by_entity.get(ent)
        new_rows: list[list[Any]] = []
        for row in doc[f"Values_{ent}"]:
            if del_set and row[0] in del_set:
                continue
            null_cols = null_index.get((ent, row[0]))
            if null_cols:
                for col_idx, f_name in null_cols:
                    row[col_idx] = None
                    applied_nulls.append((ent, row[0], f_name))
            new_rows.append(row)
        doc[f"Values_{ent}"] = new_rows

    fmap.pop("_uuid_index", None)
    return {
        "deleted": {ent: sorted(uuids) for ent, uuids in deleted_by_entity.items()},
        "nullified": applied_nulls,
    }


def sf_core_load_file(path: str | _SFCorePath, *, validate: bool = True) -> dict[str, Any]:
    from lib_bejson_Core_bejson_validator import _reject_non_finite_json_constant
    try:
        with _SFCorePath(path).open("r", encoding="utf-8") as fh:
            doc = json.load(fh, parse_constant=_reject_non_finite_json_constant)
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        raise SFCoreError(f"Failed to read/parse SF file: {exc}", code=E_INVALID_JSON) from exc
    if validate:
        res = validate_sf_document(doc, persisted=True)
        if not res.valid:
            summary = "; ".join(f"{e.code}: {e.message}" for e in res.errors)
            raise SFCoreError(f"Validation failed: {summary}", code=res.errors[0].code)
    sf_core_get_field_map(doc)  # born warm
    return doc


def sf_core_atomic_write(path: str | _SFCorePath, doc: dict[str, Any], *, validate: bool = True) -> None:
    if validate:
        res = validate_sf_document(doc)
        if not res.valid:
            summary = "; ".join(f"{e.code}: {e.message}" for e in res.errors)
            raise SFCoreError(f"Refusing to write invalid SF document: {summary}", code=res.errors[0].code)
    clean_doc = sf_core_serialize(doc)
    if _shared_atomic_write is not None:
        _shared_atomic_write(str(path), clean_doc)
    else:
        _fallback_atomic_write(path, clean_doc)

# Official Core 105SF convenience aliases
bejson_core_create_105sf = sf_core_create_document
bejson_core_define_105sf_field = sf_core_define_field
bejson_core_add_record_105sf = sf_core_add_record
bejson_core_get_records_105sf = sf_core_get_records
bejson_core_update_record_105sf = sf_core_update_record
bejson_core_delete_record_105sf = sf_core_delete_record

def bejson_core_get_field_index_or_throw(doc: dict, field_name: str) -> int:
    """Throwing variant of bejson_core_get_field_index (4-language M3 parity)."""
    idx = bejson_core_get_field_index(doc, field_name)
    if idx == -1:
        from lib_bejson_Core_bejson_errors import E_CORE_FIELD_NOT_FOUND
        raise BEJSONCoreError(f"Field not found: {field_name}", code=E_CORE_FIELD_NOT_FOUND)
    return idx

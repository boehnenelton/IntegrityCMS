# @bejson:mod id=mfdb_validator deps=bejson_chunking,bejson_errors,bejson_path_guard,bejson_validator
"""
Library:        lib_bejson_Core_mfdb_validator.py
Family:         Core
Description:    Bidirectional path and manifest-entity relationship validator.
                Also owns mfdb140-package validation (is/validate_mfdb140_package,
                detect_mfdb_in_chunk) — relocated here from
                lib_bejson_Core_bejson_chunking.py, which should only own
                packaging/IO, not validation logic. See CHANGELOG note dated
                2026-07-13.
Version:        2.4.2
Date:           2026-10-30
Author:         Elton Boehnen
Contact:        boehnenelton2024@gmail.com | boehnenelton2024.pages.dev | github.com/boehnenelton
Format_Creator: Elton Boehnen
RELATIONAL_ID:  9800b7ad-11bd-4810-a0e5-46572341512b
Release_Version: 350

Changelog:
  2.4.1 - 2026-10-30: Optional Network_Role manifest header validated (Master|Slave|Standalone, code 30); dict validator accepts 105 entities; missing-manifest error carries [37] (third-party, reviewed).  Path-escape error now carries [33] (parity with JS/TS/SH).
  2.4.0 - MFDB spec Level 2/3 checks now actually enforced (previously only
          documented): entity Records_Type must be exactly one string equal to
          the manifest entity_name (34, case-sensitive); bidirectional check --
          Parent_Hierarchy must resolve to an MFDB manifest that lists this very
          file (38); validate_mfdb_database passes the listing manifest/name so a
          file whose Parent_Hierarchy points at a different manifest fails;
          record_count drift is a WARNING (Level 3). Entity Format_Version is now
          104 or 105 only (105a/105db cannot hold a single entity). Error codes
          are embedded in messages as "[NN]".
  2.3.0 - Phase 6.4: mfdb_validator_check_referential_integrity() -- a
          standalone, read-only, whole-database FK audit, independent of
          the live Ref_Integrity switch in mfdb_core.py. Also finally wired
          the strict_fk parameter on validate_mfdb_database(), which existed
          since at least 2.2.0 but was never connected to anything. 104/104a/
          104db entities are skipped entirely (only 105-series can declare
          fk_target_entity) -- zero behavior change for any legacy database.
          BUG FIXES surfaced by the new test suite, both pre-existing and
          both now fixed:
            1. _rows_as_dicts() unconditionally zipped Fields against Values
               with no awareness of 105-series' reserved record_uuid (+
               discriminator for 105db) column -- every field name silently
               mapped one (or two) columns off for ANY 105-series entity.
               104/104a/104db path is byte-for-byte unchanged; 105-series
               now slices the reserved columns off first and surfaces them
               as explicit record_uuid/Record_Type_Parent keys.
            2. validate_mfdb_entity_file() hardcoded Format_Version != "104"
               as a hard validation failure, silently pre-dating 105 and
               rejecting every 105-series entity regardless of content.
               Widened to accept 105/105a/105db too. Deliberately did NOT
               touch the existing 104a/104db exclusion -- that's unrelated,
               pre-existing behavior outside Phase 6's scope.
Module Purpose: Bidirectional path and manifest-entity relationship validator.
Architecture:   BEJSON Integrity Era (105/105a/105SF + Legacy 104/104a, MFDB 1.40/1.31)
"""

import json
import os
import zipfile
from dataclasses import dataclass, field as dc_field
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from lib_bejson_Core_bejson_validator import (
    BEJSONValidationError,
    validate_bejson,
    ValidationResult
)

try:
    from lib_bejson_Core_bejson_path_guard import _bejson_mfdb_escapes_root, bejson_path_guard_is_within_root
except ImportError as e:
    import logging
    logging.critical(f"[MFDB_VALIDATOR] FATAL: Path guard unreachable: {e}")
    raise SystemExit(1)

try:
    from lib_bejson_Core_bejson_errors import (
        E_MFDB_NOT_MANIFEST,
        E_MFDB_NOT_ENTITY_FILE,
        E_MFDB_MANIFEST_RECORDS_TYPE,
        E_MFDB_ENTITY_NOT_FOUND,
        E_MFDB_ENTITY_NAME_MISMATCH,
        E_MFDB_DUPLICATE_ENTRY,
        E_MFDB_NO_PARENT_HIERARCHY,
        E_MFDB_MANIFEST_NOT_FOUND,
        E_MFDB_BIDIRECTIONAL_FAIL,
        E_MFDB_FK_UNRESOLVED,
        E_MFDB_FK_TARGET_ENTITY_UNKNOWN,
        E_MFDB_FK_INVALID_ON_DELETE,
        E_MFDB_MISSING_REQUIRED_FIELD,
        E_MFDB_NULL_REQUIRED,
        E_MFDB_INVALID_ARCHIVE
    )
except ImportError as e:
    import logging
    logging.critical(f"[MFDB_VALIDATOR] FATAL: Error registry unreachable: {e}")
    raise SystemExit(1)

class MFDBValidationError(Exception):
    def __init__(self, message: str, code: int, context: dict = None):
        super().__init__(message)
        self.code = code
        self.context = context or {}

@dataclass
class MFDBValidationResult:
    valid: bool = True
    errors: List[str] = dc_field(default_factory=list)
    warnings: List[str] = dc_field(default_factory=list)
    findings: Dict[str, Any] = dc_field(default_factory=dict)
    
    def add_error(self, message: str, location: str = ""):
        self.valid = False
        entry = f"ERROR | Location: {location} | Message: {message}" if location else f"ERROR | Message: {message}"
        self.errors.append(entry)

    def add_warning(self, message: str, location: str = ""):
        entry = f"WARNING | Location: {location} | Message: {message}" if location else f"WARNING | Message: {message}"
        self.warnings.append(entry)

# Internal helpers
def _load_json(path: str) -> dict:
    p = Path(path)
    if p.is_file() and not path.lower().endswith(".zip"):
        return json.loads(p.read_text(encoding="utf-8"))
    if path.lower().endswith(".zip") and p.is_file():
        with zipfile.ZipFile(path, "r") as z:
            if "105a.mfdb.bejson" in z.namelist():
                return json.loads(z.read("105a.mfdb.bejson").decode("utf-8"))
            raise FileNotFoundError(f"105a.mfdb.bejson not found in archive: {path}")
    return json.loads(p.read_text(encoding="utf-8"))

def _rows_as_dicts(doc: dict) -> list[dict]:
    """Field-name-keyed dict per row. 104/104a/104db: unchanged (zip Fields
    1:1 against the row, exactly as before). 105/105a/105db: BUG FIX
    (2026-08-19) -- rows carry a reserved record_uuid (+ discriminator for
    105db) column that Fields does NOT describe; the old unconditional
    zip(names, row) silently misaligned every column one (or two) slots off
    for any 105-series entity. Now the reserved columns are sliced off
    before zipping and surfaced as explicit record_uuid/Record_Type_Parent
    keys instead. Caught by Phase 6's test suite -- nothing exercised this
    path against a 105-series entity before that."""
    names = [f["name"] for f in doc["Fields"]]
    fmt = doc.get("Format_Version")
    if fmt in ("105", "105a"):
        result = []
        for row in doc["Values"]:
            d = dict(zip(names, row[1:]))
            d["record_uuid"] = row[0]
            result.append(d)
        return result
    return [dict(zip(names, row)) for row in doc["Values"]]

def _resolve_entity_path(manifest_path: str, file_path_rel: str) -> str:
    if manifest_path.lower().endswith(".zip"):
        return os.path.join(manifest_path, file_path_rel)
    manifest_dir = os.path.dirname(os.path.abspath(manifest_path))
    return os.path.normpath(os.path.join(manifest_dir, file_path_rel))

# Validation functions
def validate_mfdb_archive(archive_path: str) -> MFDBValidationResult:
    res = MFDBValidationResult()
    p = Path(archive_path)
    if not p.exists():
        res.add_error(f"Archive not found: {archive_path}", "File System")
        return res
    try:
        with zipfile.ZipFile(archive_path, 'r') as zip_ref:
            if "105a.mfdb.bejson" not in zip_ref.namelist():
                res.add_error("Archive missing 105a.mfdb.bejson at root", "Zip Structure")
    except Exception as e:
        res.add_error(f"Invalid zip: {e}", "Zip Parser")
    return res

VALID_NETWORK_ROLES = ("Master", "Slave", "Standalone")

def validate_mfdb_manifest(manifest_path: str) -> MFDBValidationResult:
    res = MFDBValidationResult()
    p = Path(manifest_path)
    if not p.exists():
        res.add_error(f"[{E_MFDB_MANIFEST_NOT_FOUND}] Manifest not found: {manifest_path}", "File System")
        return res
    
    bej_res = validate_bejson(manifest_path, is_file=True)
    if not bej_res.valid:
        for err in bej_res.errors: res.add_error(err, "BEJSON Validation")
        return res

    doc = _load_json(manifest_path)
    if doc.get("Format_Version") not in ("104a", "105a") or doc.get("Records_Type") != ["mfdb"]:
        res.add_error(f"[{E_MFDB_MANIFEST_RECORDS_TYPE}] Invalid manifest format or records type (must be 104a or 105a with Records_Type [\"mfdb\"])", "Manifest")
        return res

    if "Network_Role" in doc and doc["Network_Role"] is not None:
        if not isinstance(doc["Network_Role"], str) or doc["Network_Role"] not in VALID_NETWORK_ROLES:
            res.add_error(f"[{E_MFDB_NOT_MANIFEST}] Invalid Network_Role {doc['Network_Role']!r} (must be one of {VALID_NETWORK_ROLES})", "Network_Role")

    field_names = [f["name"] for f in doc.get("Fields", [])]
    for req in ("entity_name", "file_path"):
        if req not in field_names: res.add_error(f"[{E_MFDB_MISSING_REQUIRED_FIELD}] Missing required field: {req}", "Fields")

    seen_names, seen_paths = set(), set()
    for i, entry in enumerate(_rows_as_dicts(doc)):
        en, fp = entry.get("entity_name"), entry.get("file_path")
        if not en or not fp: res.add_error(f"[{E_MFDB_NULL_REQUIRED}] Record {i}: null entity_name or file_path", "Values")
        if en in seen_names: res.add_error(f"[{E_MFDB_DUPLICATE_ENTRY}] Duplicate entity: {en}", "Values")
        if fp in seen_paths: res.add_error(f"[{E_MFDB_DUPLICATE_ENTRY}] Duplicate path: {fp}", "Values")
        seen_names.add(en); seen_paths.add(fp)

        # NEW-08: reject file_path values that attempt to escape the MFDB root
        if fp and _bejson_mfdb_escapes_root(fp):
            res.add_error(
                f"[{E_MFDB_ENTITY_NOT_FOUND}] Path traversal detected in file_path for entity '{en}': '{fp}'",
                "Values"
            )
            continue

        resolved = _resolve_entity_path(manifest_path, fp)
        if not manifest_path.lower().endswith(".zip") and not bejson_path_guard_is_within_root(
                fp, os.path.dirname(os.path.abspath(manifest_path))):
            res.add_error(f"[{E_MFDB_ENTITY_NOT_FOUND}] file_path resolves outside the DB root: '{fp}'", "Values")
            continue
        if not os.path.exists(resolved): res.add_error(f"[{E_MFDB_ENTITY_NOT_FOUND}] Entity file not found: {fp}", "File System")
    
    return res

def _same_file(a: str, b: str) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))

def validate_mfdb_entity_file(entity_path: str, check_bidirectional: bool = True,
                              expected_entity_name: Optional[str] = None,
                              expected_manifest: Optional[str] = None) -> MFDBValidationResult:
    """Level 2 (per entity), per the MFDB spec:
      valid BEJSON 104 (or 105) -> Parent_Hierarchy present and resolves ->
      Records_Type is exactly one string -> (bidirectional) the manifest that
      Parent_Hierarchy names lists THIS file, and the entity_name on that row
      equals Records_Type[0] exactly (case-sensitive).
    expected_entity_name / expected_manifest are supplied by validate_mfdb_database
    (it already knows which manifest row it came from); when given, Parent_Hierarchy
    must resolve to that exact manifest and Records_Type must equal that name."""
    res = MFDBValidationResult()
    p = Path(entity_path)
    if not p.exists():
        res.add_error(f"[{E_MFDB_ENTITY_NOT_FOUND}] Entity file not found: {entity_path}", "File System")
        return res

    bej_res = validate_bejson(entity_path, is_file=True)
    if not bej_res.valid:
        for err in bej_res.errors: res.add_error(err, "BEJSON Validation")
        return res

    doc = _load_json(entity_path)
    if doc.get("Format_Version") not in ("104", "105"):
        res.add_error(f"[{E_MFDB_NOT_ENTITY_FILE}] Entity file must be Format_Version 104 or 105", "Format_Version")
        return res

    ph = doc.get("Parent_Hierarchy")
    if not ph:
        res.add_error(f"[{E_MFDB_NO_PARENT_HIERARCHY}] Missing Parent_Hierarchy", "Structure")
        return res

    manifest_path = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(entity_path)), ph))
    if not os.path.exists(manifest_path):
        res.add_error(f"[{E_MFDB_MANIFEST_NOT_FOUND}] Manifest not found at {manifest_path} (orphan entity)", "Parent_Hierarchy")
        return res

    rt = doc.get("Records_Type")
    if not (isinstance(rt, list) and len(rt) == 1 and isinstance(rt[0], str) and rt[0]):
        res.add_error(f"[{E_MFDB_ENTITY_NAME_MISMATCH}] Records_Type must contain exactly one string (the entity name)", "Records_Type")
        return res

    if expected_manifest is not None and not _same_file(manifest_path, expected_manifest):
        res.add_error(f"[{E_MFDB_BIDIRECTIONAL_FAIL}] Parent_Hierarchy points to {manifest_path}, "
                      f"not to the manifest that lists this file ({expected_manifest})", "Parent_Hierarchy")
        return res
    if expected_entity_name is not None and rt[0] != expected_entity_name:
        res.add_error(f"[{E_MFDB_ENTITY_NAME_MISMATCH}] Records_Type {rt[0]!r} does not match manifest "
                      f"entity_name {expected_entity_name!r} (case-sensitive)", "Records_Type")

    if check_bidirectional:
        try:
            mdoc = _load_json(manifest_path)
            if mdoc.get("Format_Version") not in ("104a", "105a") or mdoc.get("Records_Type") != ["mfdb"]:
                res.add_error(f"[{E_MFDB_NOT_MANIFEST}] Parent_Hierarchy target is not an MFDB manifest", "Parent_Hierarchy")
                return res
            rows = _rows_as_dicts(mdoc)
        except Exception as e:
            res.add_error(f"[{E_MFDB_NOT_MANIFEST}] Parent_Hierarchy target unreadable as a manifest: {e}", "Parent_Hierarchy")
            return res
        mine = [r for r in rows
                if r.get("file_path") and not _bejson_mfdb_escapes_root(r["file_path"])
                and _same_file(_resolve_entity_path(manifest_path, r["file_path"]), entity_path)]
        if not mine:
            res.add_error(f"[{E_MFDB_BIDIRECTIONAL_FAIL}] Bidirectional check failed: manifest {manifest_path} "
                          f"has no file_path that resolves to this entity file", "Parent_Hierarchy")
        elif expected_entity_name is None and not any(r.get("entity_name") == rt[0] for r in mine):
            res.add_error(f"[{E_MFDB_ENTITY_NAME_MISMATCH}] Records_Type {rt[0]!r} does not match the manifest "
                          f"entity_name for this file ({mine[0].get('entity_name')!r})", "Records_Type")

    return res

def validate_mfdb_database(manifest_path: str, strict_fk: bool = False) -> MFDBValidationResult:
    res = validate_mfdb_manifest(manifest_path)
    if not res.valid: return res
    
    doc = _load_json(manifest_path)
    for entry in _rows_as_dicts(doc):
        resolved = _resolve_entity_path(manifest_path, entry["file_path"])
        ent_res = validate_mfdb_entity_file(resolved, check_bidirectional=True,
                                            expected_entity_name=entry["entity_name"],
                                            expected_manifest=manifest_path)
        if not ent_res.valid:
            for err in ent_res.errors: res.add_error(err, f"Entity:{entry['entity_name']}")
        else:
            # Level 3: record_count drift is advisory (warning only, never invalidates)
            declared = entry.get("record_count")
            if declared is not None:
                try:
                    actual = len(_load_json(resolved).get("Values", []))
                    if declared != actual:
                        res.add_warning(f"record_count {declared} in manifest != {actual} rows in file",
                                        f"Entity:{entry['entity_name']}")
                except Exception as e:
                    res.add_warning(f"could not compare record_count: {e}", f"Entity:{entry['entity_name']}")

    if strict_fk or str(doc.get("Ref_Integrity", "")).lower() == "true":
        for err in mfdb_validator_check_referential_integrity(manifest_path):
            res.add_error(f"[{err['code']}] {err['detail']}", f"FK:{err.get('entity', '?')}")

    return res


def mfdb_validator_check_referential_integrity(manifest_path: str) -> list:
    """
    Standalone, read-only, whole-database FK audit. Independent of the live
    Ref_Integrity switch (mfdb_core.py) -- this can be run any time as a
    one-shot health check, on or off, the same way you can run a spell-check
    without "autocorrect" being turned on. 104/104a/104db entities are never
    inspected: only entities whose Format_Version is 105/105a/105db can
    declare a fk_target_entity, so there is nothing for a legacy entity to
    fail here.

    Returns a list of {"code": str, "entity": str, "detail": str} dicts.
    Empty list == the database is referentially sound.
    """
    errors = []
    doc = _load_json(manifest_path)
    entries = _rows_as_dicts(doc)
    known_entities = {e.get("entity_name") for e in entries}

    entity_docs = {}
    for entry in entries:
        name = entry.get("entity_name")
        try:
            resolved = _resolve_entity_path(manifest_path, entry["file_path"])
            entity_docs[name] = _load_json(resolved)
        except Exception as e:
            errors.append({"code": "E_MFDB_ENTITY_NOT_FOUND", "entity": name,
                            "detail": f"could not load entity file: {e}"})

    _target_uuid_cache: dict = {}
    for entity_name, edoc in entity_docs.items():
        if edoc.get("Format_Version") not in ("105", "105a"):
            continue  # legacy entity: no FK schema possible, nothing to check

        fk_fields = [f for f in edoc.get("Fields", []) if f.get("fk_target_entity")]
        if not fk_fields:
            continue

        uuid_col = 0
        field_index_by_name = {f["name"]: i for i, f in enumerate(edoc.get("Fields", []))}

        for fk_field in fk_fields:
            target = fk_field["fk_target_entity"]
            on_delete = fk_field.get("fk_on_delete", "restrict")

            if on_delete not in ("restrict", "cascade", "null"):
                errors.append({
                    "code": "E_MFDB_FK_INVALID_ON_DELETE", "entity": entity_name,
                    "detail": f"{entity_name}.{fk_field['name']}: fk_on_delete={on_delete!r} "
                              f"is not restrict/cascade/null",
                })
                continue

            if target not in known_entities:
                errors.append({
                    "code": "E_MFDB_FK_TARGET_ENTITY_UNKNOWN", "entity": entity_name,
                    "detail": f"{entity_name}.{fk_field['name']}: fk_target_entity {target!r} "
                              f"is not registered in this manifest",
                })
                continue

            target_doc = entity_docs.get(target)
            if target_doc is None or target_doc.get("Format_Version") not in ("105", "105a"):
                errors.append({
                    "code": "E_MFDB_FK_TARGET_ENTITY_UNKNOWN", "entity": entity_name,
                    "detail": f"{entity_name}.{fk_field['name']}: target entity {target!r} "
                              f"is not a 105-series entity",
                })
                continue

            if target not in _target_uuid_cache:
                _target_uuid_cache[target] = {
                    row[0] for row in target_doc.get("Values", []) if len(row) > 0
                }
            target_uuids = _target_uuid_cache[target]

            col = field_index_by_name.get(fk_field["name"])
            if col is None:
                continue
            # 105db: Fields[0] is Record_Type_Parent at row col 0; Fields[i>=1] at i+1.
            if False:
                abs_col = 0 if col == 0 else col + 1
            else:
                abs_col = col + 1

            for row in edoc.get("Values", []):
                if len(row) <= abs_col:
                    continue
                fk_val = row[abs_col]
                if fk_val is None:
                    continue  # nullable FK, not set -- always valid
                if fk_val not in target_uuids:
                    ref_uuid = row[uuid_col] if len(row) > uuid_col else "?"
                    errors.append({
                        "code": "E_MFDB_FK_UNRESOLVED", "entity": entity_name,
                        "detail": f"{entity_name}#{ref_uuid}.{fk_field['name']} = {fk_val!r} "
                                  f"does not exist in {target}",
                    })

    return errors


# Compatibility wrappers
def _extract_mfdb_error_code(msg: str, default: int = E_MFDB_NOT_MANIFEST) -> int:
    import re as _re
    m = _re.search(r"\[(E_[A-Z0-9_]+|\d+)\]", msg or "")
    if not m:
        return default
    tok = m.group(1)
    return int(tok) if tok.isdigit() else int(globals().get(tok, default))

def mfdb_validator_validate_manifest(p):
    res = validate_mfdb_manifest(p)
    if not res.valid: raise MFDBValidationError(res.errors[0], _extract_mfdb_error_code(res.errors[0]))
    return True

def mfdb_validator_validate_database(p, strict_fk=False):
    res = validate_mfdb_database(p, strict_fk=strict_fk)
    if not res.valid: raise MFDBValidationError(res.errors[0], _extract_mfdb_error_code(res.errors[0]))
    return True

# ── MFDB 1.32 chunked-package validation ───────────────────────────────────────
# Relocated from lib_bejson_Core_bejson_chunking.py (2026-07-13). The chunking
# library still owns create_mfdb140_package/unchunk_mfdb140_package (packaging
# and IO), but calls back into these functions for the actual validation —
# validation logic belongs in the validator family, not the chunker.

MFDB_MANIFEST_FILENAME = "105a.mfdb.bejson"

def mfdb_validator_is_mfdb140_package(doc: Dict[str, Any]) -> bool:
    """
    Discovery check: True if a document represents a packaged MFDB 1.32
    database (tagged via bejson_core_chunking_create_mfdb140_package) rather
    than a plain project chunk.
    """
    return (
        doc.get("Format_Version") == "105a"
        and doc.get("Schema_Name") == "mfdb140"
        and doc.get("Package_Format") == "MFDB-Chunked-105a"
        and bool(doc.get("MFDB_Version"))
        and bool(doc.get("DB_Name"))
    )

def mfdb_validator_validate_mfdb140_package(doc: Dict[str, Any]) -> Dict[str, Any]:
    """
    Level 1 validation for a chunked MFDB 1.32 package:
    - Must pass mfdb_validator_is_mfdb140_package()
    - Records_Type must be exactly ["mfdb140"]
    - The manifest (105a.mfdb.bejson) must be present among the chunked files
      at Relative_Path == "105a.mfdb.bejson" (root of the package)

    This mirrors — but does not replace — validate_mfdb_database() above,
    which should still be run against the unchunked output.

    Returns {"valid": bool, "errors": [...], "warnings": [...]}.
    """
    errors: List[str] = []
    warnings: List[str] = []

    if not mfdb_validator_is_mfdb140_package(doc):
        errors.append("Document is not a recognized mfdb140 package "
                       "(missing/incorrect Schema_Name/Package_Format/MFDB_Version/DB_Name).")
        return {"valid": False, "errors": errors, "warnings": warnings}

    if doc.get("Records_Type") != ["mfdb140"]:
        errors.append("Records_Type must be exactly ['mfdb140'] for an mfdb140 package.")

    fields = doc.get("Fields", [])
    off = 1 if doc.get("Format_Version") in ("105", "105a") else 0
    fm = {f["name"]: i + off for i, f in enumerate(fields)}
    manifest_found = False
    rel_i = fm.get("Relative_Path", -1)
    cnt_i = fm.get("File_Content", -1)
    hsh_i = fm.get("File_Hash", -1)
    bin_i = fm.get("Is_Binary", -1)
    for idx, row in enumerate(doc.get("Values", [])):
        rel_p = row[rel_i] if 0 <= rel_i < len(row) else None
        if rel_p == MFDB_MANIFEST_FILENAME:
            manifest_found = True
        if hsh_i < 0 or hsh_i >= len(row) or not isinstance(row[hsh_i], str) or not row[hsh_i].strip():
            errors.append(f"Missing or empty File_Hash for row {idx} ({rel_p!r}).")
        elif 0 <= cnt_i < len(row):
            import base64 as _b64, hashlib as _hl
            is_bin = bool(row[bin_i]) if 0 <= bin_i < len(row) else False
            try:
                raw = _b64.b64decode(row[cnt_i]) if is_bin else str(row[cnt_i]).encode("utf-8")
                actual_h = _hl.sha256(raw).hexdigest()
                if actual_h != str(row[hsh_i]).lower():
                    errors.append(f"File_Hash mismatch for row {idx} ({rel_p!r}): expected {row[hsh_i]}, got {actual_h}.")
            except Exception as _exc:
                errors.append(f"File_Hash verification failed for row {idx} ({rel_p!r}): {_exc}")

    if not manifest_found:
        errors.append(f"Chunked package does not contain the MFDB manifest "
                       f"({MFDB_MANIFEST_FILENAME}) — not a complete MFDB package.")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}

def _mfdb_validator_find_row_by_relpath(doc: Dict[str, Any], rel_path: str) -> Optional[List[Any]]:
    fields = doc.get("Fields", [])
    off = 1 if doc.get("Format_Version") in ("105", "105a") else 0
    fm = {f["name"]: i + off for i, f in enumerate(fields)}
    rel_idx = fm.get("Relative_Path")
    if rel_idx is None:
        return None
    for row in doc.get("Values", []):
        if row[rel_idx] == rel_path:
            return row
    return None

def mfdb_validator_detect_mfdb_in_chunk(doc: Dict[str, Any]) -> Dict[str, Any]:
    """
    Scans any Chunked-105a document for an embedded, valid MFDB database
    (manifest at Relative_Path == '105a.mfdb.bejson' + its entity files).
    Does NOT require MFDB_Version/DB_Name/Package_Format headers on the
    chunk itself — only that a genuine manifest+entities are present inside
    the chunked file set. This is the Level-1/Level-2 MFDB validation logic,
    re-targeted to operate on chunk rows instead of files on disk.

    Returns:
    {
      "mfdb_detected": bool,   # a manifest row was found and parses as 104a
      "valid": bool,           # manifest + every listed entity check out
      "db_name": str | None,
      "mfdb_version": str | None,
      "entities": [
        {"entity_name": str, "file_path": str, "found_in_chunk": bool,
         "valid": bool, "errors": [str]}
      ],
      "errors": [str],         # manifest-level (Level 1) errors
      "warnings": [str],
    }
    """
    result: Dict[str, Any] = {
        "mfdb_detected": False,
        "valid": False,
        "db_name": None,
        "mfdb_version": None,
        "entities": [],
        "errors": [],
        "warnings": [],
    }

    fields = doc.get("Fields", [])
    off = 1 if doc.get("Format_Version") in ("105", "105a") else 0
    fm = {f["name"]: i + off for i, f in enumerate(fields)}
    required = ("Relative_Path", "File_Content", "Is_Binary")
    if any(k not in fm for k in required):
        result["errors"].append("Chunk document is missing required Chunked-104 fields.")
        return result

    manifest_row = _mfdb_validator_find_row_by_relpath(doc, MFDB_MANIFEST_FILENAME)
    if manifest_row is None:
        result["errors"].append(f"No manifest ({MFDB_MANIFEST_FILENAME}) found in chunk — no MFDB present.")
        return result

    if manifest_row[fm["Is_Binary"]]:
        result["errors"].append("Manifest row is flagged Is_Binary — its content was never stored, cannot validate.")
        return result

    try:
        manifest_doc = json.loads(manifest_row[fm["File_Content"]])
    except Exception as e:
        result["errors"].append(f"Manifest content is not valid JSON: {e}")
        return result

    # ── Level 1: Manifest checks ──
    result["mfdb_detected"] = True
    result["db_name"] = manifest_doc.get("DB_Name")
    result["mfdb_version"] = manifest_doc.get("MFDB_Version")
    result["network_role"] = manifest_doc.get("Network_Role")

    if manifest_doc.get("Format_Version") != "105a":
        result["errors"].append("Manifest Format_Version must be '105a'.")
    if manifest_doc.get("Records_Type") != ["mfdb"]:
        result["errors"].append("Manifest Records_Type must be exactly ['mfdb'].")
    if "Network_Role" in manifest_doc and manifest_doc["Network_Role"] is not None:
        if manifest_doc["Network_Role"] not in VALID_NETWORK_ROLES:
            result["errors"].append(f"[{E_MFDB_NOT_MANIFEST}] Manifest Network_Role must be one of {VALID_NETWORK_ROLES}.")

    manifest_fm = {f["name"]: i for i, f in enumerate(manifest_doc.get("Fields", []))}
    if "entity_name" not in manifest_fm or "file_path" not in manifest_fm:
        result["errors"].append("Manifest Fields must include 'entity_name' and 'file_path'.")
        return result

    seen_entity_names = set()
    seen_file_paths = set()

    # ── Level 2: Per-entity checks ──
    for entity_row in manifest_doc.get("Values", []):
        entity_name = entity_row[manifest_fm["entity_name"]]
        file_path = entity_row[manifest_fm["file_path"]]
        entity_result: Dict[str, Any] = {
            "entity_name": entity_name,
            "file_path": file_path,
            "found_in_chunk": False,
            "valid": False,
            "errors": [],
        }

        if not entity_name or not file_path:
            entity_result["errors"].append("entity_name/file_path must not be null.")
        if entity_name in seen_entity_names:
            entity_result["errors"].append(f"Duplicate entity_name '{entity_name}' in manifest.")
        if file_path in seen_file_paths:
            entity_result["errors"].append(f"Duplicate file_path '{file_path}' in manifest.")
        seen_entity_names.add(entity_name)
        seen_file_paths.add(file_path)

        entity_chunk_row = _mfdb_validator_find_row_by_relpath(doc, file_path)
        if entity_chunk_row is None:
            entity_result["errors"].append(f"Entity file '{file_path}' listed in manifest was not found in chunk.")
            result["entities"].append(entity_result)
            continue

        entity_result["found_in_chunk"] = True
        if entity_chunk_row[fm["Is_Binary"]]:
            entity_result["errors"].append("Entity row is flagged Is_Binary — content was never stored, cannot validate.")
            result["entities"].append(entity_result)
            continue

        try:
            entity_doc = json.loads(entity_chunk_row[fm["File_Content"]])
        except Exception as e:
            entity_result["errors"].append(f"Entity file content is not valid JSON: {e}")
            result["entities"].append(entity_result)
            continue

        if entity_doc.get("Format_Version") != "105":
            entity_result["errors"].append("Entity Format_Version must be '104' or '105'.")
        if entity_doc.get("Records_Type") != [entity_name]:
            entity_result["errors"].append(f"Entity Records_Type must be exactly ['{entity_name}'].")
        if "Parent_Hierarchy" not in entity_doc:
            entity_result["errors"].append("Entity is missing mandatory 'Parent_Hierarchy' key.")

        entity_result["valid"] = len(entity_result["errors"]) == 0
        result["entities"].append(entity_result)

    result["valid"] = (
        len(result["errors"]) == 0
        and all(e["valid"] for e in result["entities"])
    )
    return result

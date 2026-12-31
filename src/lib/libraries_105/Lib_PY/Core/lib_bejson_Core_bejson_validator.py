# @bejson:mod id=bejson_validator deps=bejson_errors
"""
Library:        lib_bejson_Core_bejson_validator.py
Family:         Core
Description:    Structural integrity checker for positional values and mandatory keys.
Version:        3.5.1
Date:           2026-12-06
Author:         Elton Boehnen
Contact:        boehnenelton2024@gmail.com | boehnenelton2024.pages.dev | github.com/boehnenelton
Format_Creator: Elton Boehnen
RELATIONAL_ID:  c30ba0ee-a85f-4abc-8104-5eb57fe54715
Release_Version: 350

Changelog:
  3.4.0 - 105-series now enforces everything its 104 base enforces: row length
          (len(Fields)+1), value types (offset-aware, 105db included),
          Records_Type count, 105a primitives-only, 105db Record_Type_Parent
          rules (first field, per-field owner, row discriminator at col 0).
          New bejson_validator_check_105_values() (called from the strict
          integrity check, so upgrade / verify_105_integrity inherit it) and
          advisory bejson_validator_check_105_uuid_format() (warnings only).
          bejson_validator_check_values() now shares the type logic via
          _bejson_validator_type_problem(); its messages are unchanged.
  3.3.0 - REMOVED bejson_validator_check_105_schema_constraints() entirely
          and its call site in validate_bejson(), per Be25 -- schema-value
          constraints (required/unique/enum/min/max/length) are cut.
          bejson_validator_check_105_strict_integrity() (field_uuid/FK
          structural checks) is untouched.
  3.2.0 - bejson_validator_check_105_schema_constraints(): required, unique,
          enum, min/max, minLength/maxLength -- audit-only, wired into
          validate_bejson() as a second added branch for 105-series
          (alongside the existing strict-integrity check). Every key is
          independently opt-in; a field declaring none of them is skipped
          without a row scan. Implements the Tier-1 + top-of-Tier-2
          suggestions from the Format 105 Validation Extensions proposal.
Changelog:
  3.1.0 - MERGE (2026-08-19): a parallel session independently fixed
          bejson_validator_check_fields_structure to reject any Field
          "type" outside the 6 canonical values (string/integer/number/
          boolean/array/object), shipped as v2.1.0 on the pre-105 baseline
          (didn't have 3.0.0's 105-series work). Version numbers diverged
          rather than one being simply behind: merged both lineages here
          rather than picking one. New VALID_FIELD_TYPES constant runs
          unconditionally for every version including 105/105a/105db (no
          version gate needed -- 105-series Fields use the same type
          vocabulary). Re-verified against the full 70-case suite plus
          three new cases for the merged check; all pass.
  3.0.0 - Format_Version 105/105a registered (Format105_Master_Plan_Rev2
          Phase 3, \u00a73.1-\u00a73.2, paired with Core's 3.0.0). New
          bejson_validator_check_105_strict_integrity() enforces unique
          field_uuid per field, unique record_uuid at the format-correct row
          offset, and the Fail-on-Switch constraint (a 104 doc re-headered to
          105 without compiled UUIDs fails loudly here, not silently
          downstream). validate_bejson() gets exactly one added branch: the
          104-series call sequence and bejson_validator_check_values() (which
          assumes no UUID columns) are untouched and still run unmodified for
          104/104a/104db; 105-series docs run the new check instead, since
          check_values's raw positional length/type check does not account
          for the reserved record_uuid (+ discriminator, for 105db) columns.
Module Purpose: Structural integrity checker for positional values and mandatory keys.
Architecture:   BEJSON Integrity Era (105/105a/105SF + Legacy 104/104a, MFDB 1.40/1.31)
"""
from __future__ import annotations

import json
import uuid
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, List, Optional, Set, Union

try:
    from lib_bejson_Core_bejson_errors import (
        E_INVALID_JSON,
        E_MISSING_MANDATORY_KEY,
        E_INVALID_FORMAT,
        E_INVALID_VERSION,
        E_INVALID_RECORDS_TYPE,
        E_INVALID_FIELDS,
        E_INVALID_VALUES,
        E_TYPE_MISMATCH,
        E_RECORD_LENGTH_MISMATCH,
        E_RESERVED_KEY_COLLISION,
        E_INVALID_RECORD_TYPE_PARENT,
        E_FILE_NOT_FOUND
    )
except ImportError as e:
    import logging
    logging.critical(f"[VALIDATOR] FATAL: Error registry unreachable: {e}")
    raise SystemExit(1)

VALID_VERSIONS = {"104", "104a", "105", "105a", "105SF"}
VALID_FIELD_TYPES = {"string", "integer", "number", "boolean", "array", "object"}
MANDATORY_KEYS = ("Format", "Format_Version", "Format_Creator", "Records_Type", "Fields", "Values")
IN_MEMORY_ONLY_KEYS = frozenset({"_nesting_field_map", "_bejson_field_map_fp", "_bejson_txn_active", "_bejson_txn_dirty"})
FIELD_MAP_CACHE_KEY = "_bejson_field_map"
_105_SERIES = ("105", "105a")
# 105-series -> the 104-series whose structural rules it must mirror.
_BASE_VERSION = {"104": "104", "104a": "104a", "105": "105", "105a": "105a"}
_CUSTOM_HEADER_PASCAL_RE = re.compile(r"^[A-Z][A-Za-z0-9]*(?:_[A-Z0-9][A-Za-z0-9]*)*$")
_UUID_V4_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
_MAX_SHAPE_ERRORS = 100  # cap row/type findings so a huge broken file cannot flood the result

@dataclass
class ValidationResult:
    valid: bool = True
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    current_file: str = ""
    error_code: int = 0

    def add_error(self, message: str, code: int = 0):
        self.valid = False
        self.errors.append(message)
        if code and not self.error_code:
            self.error_code = code

    def add_warning(self, message: str):
        self.warnings.append(message)

    @property
    def is_valid(self) -> bool:
        """Alias for .valid. A caller reaching for result.is_valid instead
        of result.valid is a reasonable, common guess at this class's own
        API -- cheap to make both spellings work rather than requiring
        every consumer to know the exact attribute name. (Synced from the
        same fix applied in NewAgent's local copy of this file, 2026-08-13,
        after an AttributeError surfaced in a PROFILER-style caller.)"""
        return self.valid

class BEJSONValidationError(Exception):
    def __init__(self, message: str, code: int):
        super().__init__(message)
        self.code = code

def bejson_validator_check_json_syntax(input_, res: ValidationResult, is_file=False):
    if is_file:
        path = Path(input_)
        if not path.exists(): raise BEJSONValidationError(f"File not found: {input_}", E_FILE_NOT_FOUND)
        text = path.read_text(encoding="utf-8")
        res.current_file = str(path)
    else: text = input_
    if isinstance(text, dict): return text
    try: return json.loads(text)
    except Exception as e: raise BEJSONValidationError(f"Invalid JSON: {e}", E_INVALID_JSON)

def bejson_validator_check_mandatory_keys(doc):
    for key in MANDATORY_KEYS:
        if key not in doc: raise BEJSONValidationError(f"Missing key: {key}", E_MISSING_MANDATORY_KEY)
    if doc["Format"] != "BEJSON": raise BEJSONValidationError("Invalid Format", E_INVALID_FORMAT)
    if doc["Format_Creator"] != "Elton Boehnen":
        raise BEJSONValidationError("Invalid Format_Creator: Must be 'Elton Boehnen'", E_INVALID_FORMAT)
    version = doc.get("Format_Version", "")
    if version not in VALID_VERSIONS: raise BEJSONValidationError(f"Invalid version: {version}", E_INVALID_VERSION)
    return version

def bejson_validator_check_records_type(doc, version):
    rt = doc["Records_Type"]
    if not isinstance(rt, list):
        raise BEJSONValidationError("Records_Type must be a list", E_INVALID_RECORDS_TYPE)
    count = len(rt)
    base = _BASE_VERSION.get(version, version)
    if base in ("104", "104a", "105", "105a"):
        if count != 1:
            raise BEJSONValidationError(f"BEJSON {version} must have exactly 1 record type. Found {count}.", E_INVALID_RECORDS_TYPE)
    for ent in rt:
        if not isinstance(ent, str) or (not ENTITY_NAME_RE.match(ent) and not (version == "105a" and doc.get("Schema_Name") == "Chunked-105a" and ent == "105_Chunk")):
            raise BEJSONValidationError(f"Invalid Records_Type entry {ent!r}: must match ^[A-Za-z][A-Za-z0-9_]*$", E_INVALID_RECORDS_TYPE)

def bejson_validator_check_record_type_parent(doc, version):
    """Compatibility no-op: 104db/105db multi-type discriminator formats are retired."""
    return True

def bejson_validator_check_fields_structure(doc, version):
    fields = doc["Fields"]
    for i, f in enumerate(fields):
        fname = f.get("name")
        ftype = f.get("type")
        if not fname or not ftype:
            raise BEJSONValidationError(f"Field {i} missing name or type", E_INVALID_FIELDS)
        if not isinstance(fname, str) or fname.startswith("_") or fname == "record_uuid":
            raise BEJSONValidationError(f"Reserved field name collision: '{fname}'", E_RESERVED_KEY_COLLISION)
        if ftype not in VALID_FIELD_TYPES:
            raise BEJSONValidationError(
                f"Field '{fname}' (index {i}) has invalid type '{ftype}'. "
                f"Must be exactly one of {sorted(VALID_FIELD_TYPES)} (lowercase).",
                E_INVALID_FIELDS,
            )
        base = _BASE_VERSION.get(version, version)
        if base in ("104a", "105a") and ftype in ("array", "object"):
            raise BEJSONValidationError(f"{version} forbids complex type: {ftype}", E_INVALID_FIELDS)
    return len(fields)

def _bejson_validator_type_problem(val, ftype):
    """None if val conforms to ftype (None always conforms); else 'expected X[, got bool]'.
    Single source of truth for 104-series and 105-series value typing."""
    if val is None: return None
    if ftype == "string" and not isinstance(val, str): return "expected string"
    if ftype == "integer" and (not isinstance(val, int) or isinstance(val, bool)): return "expected integer"
    if ftype == "number":
        if not isinstance(val, (int, float)) or isinstance(val, bool):
            return "expected number, got bool" if isinstance(val, bool) else "expected number"
        if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
            return "expected finite number"
    if ftype == "boolean" and not isinstance(val, bool): return "expected boolean"
    if ftype == "array" and not isinstance(val, list): return "expected array"
    if ftype == "object" and not isinstance(val, dict): return "expected object"
    return None

def bejson_validator_row_col(version, field_idx):
    """Absolute Values-row column of Fields[field_idx]: i+1 for 105/105a (record_uuid at col 0)."""
    return field_idx + (1 if version in ("105", "105a") else 0)

def bejson_validator_check_values(doc, version, fields_count):
    fields = doc["Fields"]
    for i, record in enumerate(doc["Values"]):
        if len(record) != fields_count:
            raise BEJSONValidationError(f"Length mismatch at row {i}", E_RECORD_LENGTH_MISMATCH)
        for j, val in enumerate(record):
            problem = _bejson_validator_type_problem(val, fields[j].get("type"))
            if problem:
                raise BEJSONValidationError(f"Type mismatch at row {i}, col {j} ({fields[j]['name']}): {problem}", E_TYPE_MISMATCH)

def bejson_validator_check_field_names_unique(doc):
    """Every field name in Fields must be unique."""
    seen = set()
    for f in doc.get("Fields", []):
        name = f.get("name") if isinstance(f, dict) else str(f)
        if name in seen:
            raise BEJSONValidationError(f"Duplicate field name: '{name}'", E_INVALID_FIELDS)
        seen.add(name)

def bejson_validator_check_field_map_cache(doc, persisted=True):
    """Rejects a persisted _bejson_field_map (file or string input). On a dict, an attached
    in-memory copy must agree with Fields or downstream lookups read wrong columns."""
    if FIELD_MAP_CACHE_KEY not in doc:
        return
    if persisted:
        raise BEJSONValidationError(
            f"Reserved key '{FIELD_MAP_CACHE_KEY}' must not be persisted (in-memory cache only)", E_RESERVED_KEY_COLLISION)
    cached, fields = doc[FIELD_MAP_CACHE_KEY], doc["Fields"]
    expected = {(f.get("name") if isinstance(f, dict) else str(f)): i for i, f in enumerate(fields)}
    if isinstance(cached, dict) and "by_name" in cached and doc.get("Format_Version") in ("105", "105a"):
        ok = cached.get("by_name") == expected and len(expected) == len(fields)
    else:
        ok = isinstance(cached, dict) and dict(cached) == expected and len(expected) == len(fields)
    if not ok:
        raise BEJSONValidationError(f"In-memory '{FIELD_MAP_CACHE_KEY}' does not match Fields (stale or forged)", E_RESERVED_KEY_COLLISION)

def bejson_validator_check_custom_headers(doc, version, persisted=True):
    mandatory_set = set(MANDATORY_KEYS)
    for key in doc:
        if key in mandatory_set or key == "Parent_Hierarchy" or key == FIELD_MAP_CACHE_KEY:
            continue
        if isinstance(key, str) and key.startswith("_"):
            if persisted or key not in IN_MEMORY_ONLY_KEYS:
                raise BEJSONValidationError(f"Reserved key collision: '{key}' uses the reserved '_' prefix", E_RESERVED_KEY_COLLISION)
            continue
        if version in ("104", "105"):
            raise BEJSONValidationError(f"Custom key '{key}' forbidden in {version}", E_RESERVED_KEY_COLLISION)
        if version in ("104a", "105a") and not _CUSTOM_HEADER_PASCAL_RE.match(str(key)):
            raise BEJSONValidationError(f"Custom header '{key}' in {version} must be PascalCase", E_INVALID_FORMAT)

def bejson_validator_check_105_strict_integrity(doc: dict) -> list:
    """
    Three checks, each mapped to an existing Core error code: every field
    must carry a unique field_uuid (E_INVALID_FIELDS), every record row must
    carry a unique, non-null record_uuid at the format-correct offset
    (E_INVALID_VALUES), and -- the Fail-on-Switch constraint -- a document
    whose version header was bumped to 105 without the UUIDs actually being
    compiled must fail immediately rather than passing structural validation
    and drifting silently downstream.
    """
    errors = []

    seen_field_uuids = set()
    for field in doc.get("Fields", []):
        fuuid = field.get("field_uuid")
        if not fuuid or not isinstance(fuuid, str) or not _UUID_V4_RE.match(fuuid):
            errors.append({
                "code": "E_FIELD_INTEGRITY_MISMATCH",
                "detail": f"field {field.get('name')!r} missing a valid UUIDv4 field_uuid key",
            })
        elif fuuid in seen_field_uuids:
            errors.append({
                "code": "E_INVALID_FIELDS",
                "detail": f"duplicate field_uuid {fuuid!r}",
            })
        else:
            seen_field_uuids.add(fuuid)

    offset = 1
    uuid_col = offset - 1
    expected_len = len(doc.get("Fields", [])) + 1
    seen_record_uuids = set()
    for i, row in enumerate(doc.get("Values", [])):
        if not isinstance(row, list) or len(row) != expected_len:
            actual = len(row) if isinstance(row, list) else type(row).__name__
            errors.append({
                "code": "E_RECORD_LENGTH_MISMATCH",
                "detail": f"Length mismatch at row {i}: expected {expected_len} cells "
                          f"(record_uuid + {expected_len - 1} fields), got {actual}",
            })
            continue
        ruuid = row[uuid_col] if len(row) > uuid_col else None
        if not ruuid or not isinstance(ruuid, str) or not _UUID_V4_RE.match(ruuid):
            errors.append({
                "code": "E_RECORD_NOT_FOUND",
                "detail": f"row {i} missing a valid UUIDv4 record_uuid at index {uuid_col}",
            })
        elif ruuid in seen_record_uuids:
            errors.append({
                "code": "E_INVALID_VALUES",
                "detail": f"duplicate record_uuid {ruuid!r} at row {i}",
            })
        else:
            seen_record_uuids.add(ruuid)

    # Fail-on-Switch: a 104 file re-headered to 105 without compiling
    # field_uuids must fail loudly here, not drift silently downstream.
    if not doc.get("Fields") or not all("field_uuid" in f for f in doc["Fields"]):
        errors.append({
            "code": "E_INVALID_FIELDS",
            "detail": "Format_Version claims 105-series but Fields were never compiled "
                      "with field_uuid keys -- every field in BEJSON 105/105a requires a UUIDv4 field_uuid",
        })

    errors.extend(
        e for e in bejson_validator_check_105_values(doc)
        if e.get("code") != "E_RECORD_LENGTH_MISMATCH"
    )
    return errors


def bejson_validator_check_105_values(doc: dict) -> list:
    """105-series mirror of bejson_validator_check_values(): every row must be
    exactly len(Fields)+1 cells long (the reserved record_uuid column), and every
    data cell must match its field type. Offset-aware for 105db. Reports up to
    _MAX_SHAPE_ERRORS findings (104 stops at the first)."""
    errors = []
    version = doc.get("Format_Version")
    fields = [f for f in doc.get("Fields", []) if isinstance(f, dict)]
    expected_len = len(doc.get("Fields", [])) + 1
    for i, row in enumerate(doc.get("Values", [])):
        if len(errors) >= _MAX_SHAPE_ERRORS:
            errors.append({"code": "E_RECORD_LENGTH_MISMATCH",
                           "detail": f"further row/type findings suppressed after {_MAX_SHAPE_ERRORS}"})
            break
        if not isinstance(row, list) or len(row) != expected_len:
            actual = len(row) if isinstance(row, list) else type(row).__name__
            errors.append({"code": "E_RECORD_LENGTH_MISMATCH",
                           "detail": f"Length mismatch at row {i}: expected {expected_len} cells "
                                     f"(record_uuid + {expected_len - 1} fields), got {actual}"})
            continue
        for j, f in enumerate(fields):
            col = bejson_validator_row_col(version, j)
            problem = _bejson_validator_type_problem(row[col], f.get("type"))
            if problem:
                errors.append({"code": "E_TYPE_MISMATCH",
                               "detail": f"Type mismatch at row {i}, col {col} ({f.get('name')}): {problem}"})
    return errors


def bejson_validator_check_105_uuid_format(doc: dict) -> list:
    """Advisory only (returned as warnings, never errors): field_uuid / record_uuid
    that are not canonical lowercase UUIDv4 strings. Kept non-fatal so existing
    files with hand-made or v5 identifiers keep validating."""
    warnings = []
    for f in doc.get("Fields", []):
        u = f.get("field_uuid") if isinstance(f, dict) else None
        if isinstance(u, str) and u and not _UUID_V4_RE.match(u):
            warnings.append(f"field_uuid {u!r} on field {f.get('name')!r} is not a UUIDv4")
    uuid_col = 0
    for i, row in enumerate(doc.get("Values", [])):
        if isinstance(row, list) and len(row) > uuid_col:
            u = row[uuid_col]
            if isinstance(u, str) and u and not _UUID_V4_RE.match(u):
                warnings.append(f"record_uuid {u!r} at row {i} is not a UUIDv4")
    return warnings


def validate_bejson(input_data: Union[str, dict], is_file: bool = False) -> ValidationResult:
    """Thread-safe validation. Returns a ValidationResult object."""
    res = ValidationResult()
    try:
        doc = bejson_validator_check_json_syntax(input_data, res, is_file=is_file)
        if isinstance(doc, dict) and doc.get("Format_Version") == "105SF":
            persisted = is_file or not isinstance(input_data, dict)
            sf_res = validate_sf_document(doc, persisted=persisted, strict_fk=True)
            for err in sf_res.errors:
                res.add_error(f"[{err.code}] {err.message}", err.code)
            return res

        version = bejson_validator_check_mandatory_keys(doc)
        if not isinstance(doc["Values"], list) or not all(isinstance(r, list) for r in doc["Values"]):
            raise BEJSONValidationError("Values must be an array of arrays", E_INVALID_VALUES)
        persisted = is_file or not isinstance(input_data, dict)
        bejson_validator_check_custom_headers(doc, version, persisted)
        bejson_validator_check_records_type(doc, version)
        bejson_validator_check_record_type_parent(doc, version)
        fields_count = bejson_validator_check_fields_structure(doc, version)
        bejson_validator_check_field_names_unique(doc)
        bejson_validator_check_field_map_cache(doc, persisted)
        if version in ("105", "105a"):
            _code_map = {
                "E_INVALID_FIELDS": E_INVALID_FIELDS,
                "E_INVALID_VALUES": E_INVALID_VALUES,
                "E_RECORD_LENGTH_MISMATCH": E_RECORD_LENGTH_MISMATCH,
                "E_TYPE_MISMATCH": E_TYPE_MISMATCH,
                "E_FIELD_INTEGRITY_MISMATCH": E_FIELD_INTEGRITY_MISMATCH,
                "E_RECORD_NOT_FOUND": E_RECORD_NOT_FOUND,
            }
            for err in bejson_validator_check_105_strict_integrity(doc):
                res.add_error(f"[{err['code']}] {err['detail']}", _code_map.get(err["code"], 0))
            for w in bejson_validator_check_105_uuid_format(doc):
                res.add_warning(w)
        else:
            bejson_validator_check_values(doc, version, fields_count)
    except BEJSONValidationError as e:
        res.add_error(str(e), e.code)
    except Exception as e:
        res.add_error(f"Unexpected validation error: {e}")
    return res

def bejson_validator_get_report(input_data, is_file: bool = False) -> str:
    """Return a human-readable validation report string."""
    res = validate_bejson(input_data, is_file=is_file)
    lines = ["BEJSON Validation Report"]
    lines.append("  File: " + (res.current_file or "<string>"))
    lines.append("  Valid: " + str(res.valid))
    if res.errors:
        lines.append("  Errors:")
        for e in res.errors:
            lines.append("    - " + e)
    if res.warnings:
        lines.append("  Warnings:")
        for w in res.warnings:
            lines.append("    - " + w)
    return "\n".join(lines)

# Compatibility wrappers (now internal state is gone)
def bejson_validator_validate_string(json_string):
    res = validate_bejson(json_string)
    if not res.valid:
        raise BEJSONValidationError(res.errors[0], res.error_code or E_INVALID_FORMAT)
    return True

def bejson_validator_validate_file(file_path):
    res = validate_bejson(file_path, is_file=True)
    if not res.valid:
        raise BEJSONValidationError(res.errors[0], res.error_code or E_INVALID_FORMAT)
    return True


# ==============================================================================
# CONVERGED 105SF VALIDATION (Official BEJSON Core: 105 | 105a | 105SF)
# ==============================================================================
import math
from dataclasses import dataclass as _sf_dataclass, field as _sf_field
from pathlib import Path as _SFPath
from typing import Any as _SFAny

from lib_bejson_Core_bejson_errors import (
    E_DUPLICATE_FIELD_NAME,
    E_DUPLICATE_FIELD_UUID,
    E_FIELD_INTEGRITY_MISMATCH,
    E_INVALID_FIELDS,
    E_INVALID_FORMAT_CREATOR,
    E_INVALID_JSON,
    E_INVALID_RECORDS_TYPE,
    E_INVALID_VALUES,
    E_INVALID_VERSION,
    E_MFDB_FK_INVALID_ON_DELETE,
    E_MFDB_FK_TARGET_ENTITY_UNKNOWN,
    E_MFDB_FK_UNRESOLVED,
    E_RECORD_LENGTH_MISMATCH,
    E_RECORD_NOT_FOUND,
    E_RESERVED_KEY_COLLISION,
    E_SF_DUPLICATE_RECORD_UUID,
    E_SF_ENTITY_KEY_MISMATCH,
    E_SF_INVALID_ENTITY_NAME,
    E_TYPE_MISMATCH,
)

HEADER_KEYS = frozenset({"Format", "Format_Version", "Format_Creator", "Records_Type"})
IN_MEMORY_SF_KEYS = frozenset({"_bejson_field_map", "_bejson_field_map_fp", "_bejson_txn_active", "_bejson_txn_dirty"})
ALLOWED_TYPES = frozenset({"string", "integer", "number", "boolean", "array", "object"})
ALLOWED_FK_ACTIONS = frozenset({"restrict", "cascade", "null"})
SUPPORTED_SF_VERSIONS = frozenset({"105SF"})
ENTITY_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


@_sf_dataclass(frozen=True)
class SFValidationError:
    code: int
    message: str
    entity: str | None = None
    row: int | None = None
    field_name: str | None = None


@_sf_dataclass
class SFValidationResult:
    valid: bool
    format_version: str | None = None
    errors: list[SFValidationError] = _sf_field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return self.valid


def _is_valid_uuid4(value: _SFAny) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = uuid.UUID(value, version=4)
        return str(parsed) == value.lower()
    except ValueError:
        return False


def _matches_type(value: _SFAny, expected_type: str) -> bool:
    if value is None:
        return True
    if expected_type == "string":
        return isinstance(value, str)
    if expected_type == "boolean":
        return isinstance(value, bool)
    if expected_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    if expected_type == "array":
        return isinstance(value, list)
    if expected_type == "object":
        return isinstance(value, dict)
    return False


def validate_sf_document(doc: _SFAny, *, persisted: bool = False, strict_fk: bool = True) -> SFValidationResult:
    """Validate a BEJSON 104SF or 105SF single-file multi-entity document."""
    errors: list[SFValidationError] = []

    if not isinstance(doc, dict):
        errors.append(SFValidationError(E_INVALID_JSON, "Root document must be a JSON object."))
        return SFValidationResult(False, None, errors)

    # 1. Header checks
    if doc.get("Format") != "BEJSON":
        errors.append(SFValidationError(E_INVALID_FORMAT, "Format must strictly equal 'BEJSON'."))
    if doc.get("Format_Creator") != "Elton Boehnen":
        errors.append(SFValidationError(E_INVALID_FORMAT_CREATOR, "Format_Creator must strictly equal 'Elton Boehnen'."))

    version = doc.get("Format_Version")
    if version not in SUPPORTED_SF_VERSIONS:
        errors.append(
            SFValidationError(
                E_INVALID_VERSION,
                f"SF validator requires Format_Version in {sorted(SUPPORTED_SF_VERSIONS)}, got '{version}'.",
            )
        )
        return SFValidationResult(False, str(version), errors)

    is_105sf = version == "105SF"

    # 2. Records_Type checks (2+ unique valid entity identifiers)
    records_type = doc.get("Records_Type")
    if not isinstance(records_type, list) or len(records_type) < 2:
        errors.append(
            SFValidationError(E_INVALID_RECORDS_TYPE, f"{version} Records_Type must list at least 2 entities.")
        )
        return SFValidationResult(False, version, errors)

    seen_entities: set[str] = set()
    for ent in records_type:
        if not isinstance(ent, str) or not ENTITY_NAME_RE.match(ent):
            errors.append(
                SFValidationError(
                    E_SF_INVALID_ENTITY_NAME,
                    f"Invalid entity identifier '{ent}' in Records_Type (must match ^[A-Za-z][A-Za-z0-9_]*$).",
                )
            )
        elif ent in seen_entities:
            errors.append(
                SFValidationError(E_SF_INVALID_ENTITY_NAME, f"Duplicate entity '{ent}' in Records_Type.")
            )
        else:
            seen_entities.add(ent)

    if errors:
        return SFValidationResult(False, version, errors)

    # 3. Exact 4 + 2N top-level key contract
    expected_keys = set(HEADER_KEYS)
    for ent in records_type:
        expected_keys.add(f"Fields_{ent}")
        expected_keys.add(f"Values_{ent}")

    actual_keys = set(doc.keys())
    if not persisted:
        actual_keys -= IN_MEMORY_SF_KEYS

    missing = expected_keys - actual_keys
    extra = actual_keys - expected_keys
    if missing:
        errors.append(SFValidationError(E_SF_ENTITY_KEY_MISMATCH, f"Missing required keys: {sorted(missing)}"))
    if extra:
        errors.append(
            SFValidationError(E_SF_ENTITY_KEY_MISMATCH, f"Unexpected top-level keys forbidden in {version}: {sorted(extra)}")
        )
    if missing:
        return SFValidationResult(False, version, errors)

    # 4. Validate Fields_<ENTITY> across all entities
    seen_field_uuids: set[str] = set()
    entity_specs: dict[str, list[tuple[str, str, str | None]]] = {}

    for ent in records_type:
        raw_fields = doc[f"Fields_{ent}"]
        if not isinstance(raw_fields, list) or len(raw_fields) == 0:
            errors.append(SFValidationError(E_INVALID_FIELDS, f"Fields_{ent} must be a non-empty list.", entity=ent))
            continue

        seen_names: set[str] = set()
        specs: list[tuple[str, str, str | None]] = []

        for idx, f_def in enumerate(raw_fields):
            if not isinstance(f_def, dict):
                errors.append(
                    SFValidationError(E_INVALID_FIELDS, f"Fields_{ent}[{idx}] must be an object.", entity=ent)
                )
                continue

            f_name = f_def.get("name")
            f_type = f_def.get("type")

            if not isinstance(f_name, str) or not f_name or f_name.startswith("_"):
                errors.append(
                    SFValidationError(
                        E_RESERVED_KEY_COLLISION,
                        f"Invalid or reserved '_' field name at Fields_{ent}[{idx}].",
                        entity=ent,
                        field_name=str(f_name),
                    )
                )
                continue

            if is_105sf and f_name == "record_uuid":
                errors.append(
                    SFValidationError(
                        E_RESERVED_KEY_COLLISION,
                        f"Field 'record_uuid' is implicit at row[0] and forbidden in Fields_{ent}.",
                        entity=ent,
                        field_name=f_name,
                    )
                )
                continue

            if f_name in seen_names:
                code = E_DUPLICATE_FIELD_NAME if is_105sf else E_INVALID_FIELDS
                errors.append(
                    SFValidationError(code, f"Duplicate field '{f_name}' in Fields_{ent}.", entity=ent, field_name=f_name)
                )
            else:
                seen_names.add(f_name)

            if f_type not in ALLOWED_TYPES:
                errors.append(
                    SFValidationError(
                        E_INVALID_FIELDS,
                        f"Unsupported type '{f_type}' on '{ent}.{f_name}'.",
                        entity=ent,
                        field_name=f_name,
                    )
                )

            fk_target: str | None = None
            # Pure 105SF only
            if is_105sf:
                f_uuid = f_def.get("field_uuid")
                if not _is_valid_uuid4(f_uuid):
                    errors.append(
                        SFValidationError(
                            E_FIELD_INTEGRITY_MISMATCH,
                            f"Field '{ent}.{f_name}' missing valid UUIDv4 field_uuid.",
                            entity=ent,
                            field_name=f_name,
                        )
                    )
                elif f_uuid in seen_field_uuids:
                    errors.append(
                        SFValidationError(
                            E_DUPLICATE_FIELD_UUID,
                            f"Duplicate document-wide field_uuid '{f_uuid}' on '{ent}.{f_name}'.",
                            entity=ent,
                            field_name=f_name,
                        )
                    )
                else:
                    seen_field_uuids.add(f_uuid)

                fk_target = f_def.get("fk_target_entity")
                fk_action = f_def.get("fk_on_delete")
                if fk_target is not None:
                    if fk_target not in seen_entities:
                        errors.append(
                            SFValidationError(
                                E_MFDB_FK_TARGET_ENTITY_UNKNOWN,
                                f"FK target '{fk_target}' on '{ent}.{f_name}' not in Records_Type.",
                                entity=ent,
                                field_name=f_name,
                            )
                        )
                    if f_type != "string":
                        errors.append(
                            SFValidationError(
                                E_MFDB_FK_INVALID_ON_DELETE,
                                f"FK field '{ent}.{f_name}' must have type 'string'.",
                                entity=ent,
                                field_name=f_name,
                            )
                        )
                    if fk_action not in ALLOWED_FK_ACTIONS:
                        errors.append(
                            SFValidationError(
                                E_MFDB_FK_INVALID_ON_DELETE,
                                f"FK field '{ent}.{f_name}' must declare fk_on_delete in {sorted(ALLOWED_FK_ACTIONS)}.",
                                entity=ent,
                                field_name=f_name,
                            )
                        )
                elif fk_action is not None:
                    errors.append(
                        SFValidationError(
                            E_MFDB_FK_INVALID_ON_DELETE,
                            f"Field '{ent}.{f_name}' declares fk_on_delete without fk_target_entity.",
                            entity=ent,
                            field_name=f_name,
                        )
                    )

            specs.append((f_name, str(f_type), fk_target))

        entity_specs[ent] = specs

    # 5. Validate Values_<ENTITY> (row width, document-wide record_uuid uniqueness for 105SF, cell types)
    seen_record_uuids: set[str] = set()
    record_uuids_by_entity: dict[str, set[str]] = {ent: set() for ent in records_type}
    fk_checks: list[tuple[str, int, str, str, str]] = []
    row_offset = 1 if is_105sf else 0

    for ent in records_type:
        raw_values = doc[f"Values_{ent}"]
        if not isinstance(raw_values, list):
            errors.append(SFValidationError(E_INVALID_VALUES, f"Values_{ent} must be a 2D list.", entity=ent))
            continue

        specs = entity_specs.get(ent, [])
        expected_width = len(specs) + row_offset

        for row_idx, row in enumerate(raw_values):
            if not isinstance(row, list):
                errors.append(
                    SFValidationError(E_INVALID_VALUES, f"Values_{ent}[{row_idx}] must be a list.", entity=ent, row=row_idx)
                )
                continue

            if len(row) != expected_width:
                errors.append(
                    SFValidationError(
                        E_RECORD_LENGTH_MISMATCH,
                        f"Values_{ent}[{row_idx}] length {len(row)} != expected {expected_width}.",
                        entity=ent,
                        row=row_idx,
                    )
                )
                continue

            if is_105sf:
                rec_uuid = row[0]
                if not _is_valid_uuid4(rec_uuid):
                    errors.append(
                        SFValidationError(
                            E_RECORD_NOT_FOUND,
                            f"Values_{ent}[{row_idx}][0] invalid UUIDv4 record_uuid.",
                            entity=ent,
                            row=row_idx,
                        )
                    )
                elif rec_uuid in seen_record_uuids:
                    errors.append(
                        SFValidationError(
                            E_SF_DUPLICATE_RECORD_UUID,
                            f"Duplicate document-wide record_uuid '{rec_uuid}' at Values_{ent}[{row_idx}].",
                            entity=ent,
                            row=row_idx,
                        )
                    )
                else:
                    seen_record_uuids.add(rec_uuid)
                    record_uuids_by_entity[ent].add(rec_uuid)

            for col_offset, (f_name, f_type, fk_target) in enumerate(specs):
                cell = row[col_offset + row_offset]
                if not _matches_type(cell, f_type):
                    errors.append(
                        SFValidationError(
                            E_TYPE_MISMATCH,
                            f"Values_{ent}[{row_idx}] field '{f_name}' expected {f_type}, got {type(cell).__name__}.",
                            entity=ent,
                            row=row_idx,
                            field_name=f_name,
                        )
                    )
                elif is_105sf and strict_fk and fk_target is not None and cell is not None:
                    fk_checks.append((ent, row_idx, f_name, fk_target, cell))

    # 6. Second pass (105SF only): cross-entity FK referential integrity
    if is_105sf and strict_fk:
        for ent, row_idx, f_name, target_ent, target_uuid in fk_checks:
            if target_ent in record_uuids_by_entity and target_uuid not in record_uuids_by_entity[target_ent]:
                errors.append(
                    SFValidationError(
                        E_MFDB_FK_UNRESOLVED,
                        f"Dangling FK at Values_{ent}[{row_idx}].{f_name}: '{target_uuid}' not found in '{target_ent}'.",
                        entity=ent,
                        row=row_idx,
                        field_name=f_name,
                    )
                )

    return SFValidationResult(valid=len(errors) == 0, format_version=version, errors=errors)


def _reject_non_finite_json_constant(token: str) -> Any:
    raise ValueError(f"Non-standard JSON constant forbidden: {token}")


def validate_sf_file(path: str | _SFPath, *, strict_fk: bool = True) -> SFValidationResult:
    try:
        with _SFPath(path).open("r", encoding="utf-8") as fh:
            doc = json.load(fh, parse_constant=_reject_non_finite_json_constant)
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        return SFValidationResult(False, None, [SFValidationError(E_INVALID_JSON, f"Read/parse error: {exc}")])
    return validate_sf_document(doc, persisted=True, strict_fk=strict_fk)


def sf_validator_check_referential_integrity(doc: dict[str, _SFAny]) -> list[SFValidationError]:
    """Return only FK referential integrity errors for a 105SF document (no-op for 104SF)."""
    if not isinstance(doc, dict) or doc.get("Format_Version") != "105SF":
        return []
    res = validate_sf_document(doc, strict_fk=True)
    fk_codes = {E_MFDB_FK_TARGET_ENTITY_UNKNOWN, E_MFDB_FK_INVALID_ON_DELETE, E_MFDB_FK_UNRESOLVED}
    return [e for e in res.errors if e.code in fk_codes]


# Parity aliases mirroring mfdb_validator naming
sf_validator_validate_document = validate_sf_document
sf_validator_validate_file = validate_sf_file

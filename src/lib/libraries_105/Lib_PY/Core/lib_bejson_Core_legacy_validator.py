# @bejson:mod id=legacy_validator deps=bejson_errors,bejson_validator
"""
Library:         lib_bejson_Core_legacy_validator.py
Family:          Core (Legacy)
Module Purpose:  Legacy BEJSON Validator for deprecated 104db multi-entity stores and
                 Nested BEJSON cell validation. Maintained and debugged for legacy
                 projects; do NOT start new projects with 104db (use 105SF or MFDB 1.40).
Architecture:    Isolated Legacy Validation layer separated from Official BEJSON Core
                 (105 | 105a | 105SF). Apps using 104db or Nested BEJSON must explicitly
                 import from lib_bejson_Core_legacy_validator and lib_bejson_Core_legacy_core.
Format_Scope:    104db (DEPRECATED) | Nested BEJSON (Legacy)
Deprecation:     104db is officially DEPRECATED for new projects. Debugged and maintained
                 for existing legacy projects only. Migrate new multi-entity stores to
                 105SF (single-file) or MFDB 1.40 (multi-file).
Version:         1.0.0
Release_Version: 320
Date:            2026-12-10
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   f1a8c3e2-4b91-4d76-9e02-7c5a1b8d3041
"""
from __future__ import annotations

import json
import math
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, List, Optional, Tuple, Union

from lib_bejson_Core_bejson_errors import (
    E_DUPLICATE_FIELD_NAME,
    E_INVALID_FIELDS,
    E_INVALID_FORMAT,
    E_INVALID_FORMAT_CREATOR,
    E_INVALID_JSON,
    E_INVALID_RECORDS_TYPE,
    E_INVALID_RECORD_TYPE_PARENT,
    E_INVALID_VALUES,
    E_INVALID_VERSION,
    E_NESTING_INVALID_CELL,
    E_RECORD_LENGTH_MISMATCH,
    E_TYPE_MISMATCH,
)

LEGACY_104DB_DEPRECATION_NOTICE = (
    "BEJSON 104db is officially DEPRECATED for new projects. It remains debugged and "
    "maintained here for legacy projects only. Use BEJSON 105SF (single-file) or "
    "MFDB 1.40 (multi-file) for all new development."
)

_ALLOWED_104DB_TYPES = frozenset({"string", "integer", "number", "boolean"})
_104DB_MANDATORY_KEYS = frozenset({"Format", "Format_Version", "Format_Creator", "Records_Type", "Fields", "Values"})
_104DB_IN_MEMORY_KEYS = frozenset({"_bejson_field_map", "_bejson_field_map_fp"})


class LegacyValidationError(Exception):
    """Raised when a legacy 104db or Nested BEJSON document fails validation."""

    def __init__(self, message: str, code: int = E_INVALID_FORMAT) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


@dataclass
class LegacyValidationResult:
    """Validation result for legacy 104db and Nested BEJSON checks."""

    valid: bool = True
    format_version: Optional[str] = None
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return self.valid

    def add_error(self, msg: str) -> None:
        self.valid = False
        self.errors.append(msg)

    def add_warning(self, msg: str) -> None:
        self.warnings.append(msg)


def _check_104db_scalar_type(val: Any, expected_type: str) -> Optional[str]:
    """Strict 104db scalar type validation (bool is never accepted as integer/number)."""
    if val is None:
        return None
    if expected_type == "string":
        if not isinstance(val, str):
            return f"expected string, got {type(val).__name__}"
    elif expected_type == "boolean":
        if not isinstance(val, bool):
            return f"expected boolean, got {type(val).__name__}"
    elif expected_type == "integer":
        if isinstance(val, bool) or not isinstance(val, int):
            return f"expected integer, got {type(val).__name__}"
    elif expected_type == "number":
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            return f"expected number, got {type(val).__name__}"
        if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
            return "non-finite float (NaN/Infinity) is prohibited"
    else:
        return f"unsupported 104db field type {expected_type!r}"
    return None


def validate_104db(
    doc: Any,
    *,
    emit_deprecation_warning: bool = True,
    persisted: bool = False,
) -> LegacyValidationResult:
    """Validate a legacy BEJSON 104db document (dict).

    Rules enforced:
      1. Mandatory keys: Format=='BEJSON', Format_Version=='104db',
         Format_Creator non-empty string, Records_Type (list of >= 2 unique non-empty strings),
         Fields (non-empty list), Values (list).
      2. Fields[0] MUST be {'name': 'Record_Type_Parent', 'type': 'string'}.
      3. Every Fields[1:] entry MUST specify name (non-empty string, unique per
         Record_Type_Parent), type in {'string','integer','number','boolean'},
         and Record_Type_Parent in Records_Type.
      4. Every row in Values MUST have len(row) == len(Fields), row[0] in Records_Type,
         null-padding (None) for all columns whose Record_Type_Parent != row[0], and
         strict type conformance for non-null columns owned by row[0].
      5. When persisted=True, in-memory cache keys (_bejson_field_map*) are rejected.
    """
    res = LegacyValidationResult(format_version="104db")
    if emit_deprecation_warning:
        res.add_warning(LEGACY_104DB_DEPRECATION_NOTICE)
        warnings.warn(LEGACY_104DB_DEPRECATION_NOTICE, DeprecationWarning, stacklevel=2)

    if not isinstance(doc, dict):
        res.add_error(f"[{E_INVALID_FORMAT}] 104db document must be a JSON object")
        return res

    if persisted:
        for k in _104DB_IN_MEMORY_KEYS:
            if k in doc:
                res.add_error(f"[{E_INVALID_FORMAT}] Persisted 104db document must not contain in-memory key {k!r}")

    if doc.get("Format") != "BEJSON":
        res.add_error(f"[{E_INVALID_FORMAT}] Format must be 'BEJSON', got {doc.get('Format')!r}")

    if doc.get("Format_Version") != "104db":
        res.add_error(f"[{E_INVALID_VERSION}] Format_Version must be '104db', got {doc.get('Format_Version')!r}")

    creator = doc.get("Format_Creator")
    if not isinstance(creator, str) or not creator.strip():
        res.add_error(f"[{E_INVALID_FORMAT_CREATOR}] Format_Creator must be a non-empty string")

    records_type = doc.get("Records_Type")
    if not isinstance(records_type, list) or len(records_type) < 2:
        res.add_error(f"[{E_INVALID_RECORDS_TYPE}] 104db Records_Type must be a list of at least 2 entity names")
        valid_types: set[str] = set()
    else:
        seen_rt: set[str] = set()
        for rt in records_type:
            if not isinstance(rt, str) or not rt.strip():
                res.add_error(f"[{E_INVALID_RECORDS_TYPE}] Records_Type entries must be non-empty strings, got {rt!r}")
            elif rt in seen_rt:
                res.add_error(f"[{E_INVALID_RECORDS_TYPE}] Duplicate Records_Type entry {rt!r}")
            else:
                seen_rt.add(rt)
        valid_types = seen_rt

    fields = doc.get("Fields")
    if not isinstance(fields, list) or len(fields) < 1:
        res.add_error(f"[{E_INVALID_FIELDS}] 104db Fields must be a non-empty list")
        return res

    # Fields[0] must be Record_Type_Parent discriminator
    f0 = fields[0]
    if (
        not isinstance(f0, dict)
        or f0.get("name") != "Record_Type_Parent"
        or f0.get("type") != "string"
    ):
        res.add_error(
            f"[{E_INVALID_RECORD_TYPE_PARENT}] 104db Fields[0] must be "
            "{'name': 'Record_Type_Parent', 'type': 'string'}"
        )

    # Validate Fields[1:]
    per_parent_names: dict[str, set[str]] = {}
    field_specs: List[Tuple[str, str, Optional[str]]] = [("Record_Type_Parent", "string", None)]

    for col_idx, fdef in enumerate(fields[1:], start=1):
        if not isinstance(fdef, dict):
            res.add_error(f"[{E_INVALID_FIELDS}] Fields[{col_idx}] must be an object")
            field_specs.append(("", "", None))
            continue
        fname = fdef.get("name")
        ftype = fdef.get("type")
        fparent = fdef.get("Record_Type_Parent")

        if not isinstance(fname, str) or not fname.strip():
            res.add_error(f"[{E_INVALID_FIELDS}] Fields[{col_idx}].name must be a non-empty string")
        elif fname == "Record_Type_Parent":
            res.add_error(f"[{E_DUPLICATE_FIELD_NAME}] Fields[{col_idx}] cannot reuse reserved name 'Record_Type_Parent'")

        if ftype not in _ALLOWED_104DB_TYPES:
            res.add_error(
                f"[{E_INVALID_FIELDS}] Fields[{col_idx}] ({fname!r}) has invalid type {ftype!r}; "
                f"allowed: {sorted(_ALLOWED_104DB_TYPES)}"
            )

        if not isinstance(fparent, str) or fparent not in valid_types:
            res.add_error(
                f"[{E_INVALID_RECORD_TYPE_PARENT}] Fields[{col_idx}] ({fname!r}) has invalid "
                f"Record_Type_Parent {fparent!r}; must be in {sorted(valid_types)}"
            )
        else:
            bucket = per_parent_names.setdefault(fparent, set())
            if isinstance(fname, str) and fname in bucket:
                res.add_error(
                    f"[{E_DUPLICATE_FIELD_NAME}] Duplicate field name {fname!r} under Record_Type_Parent {fparent!r}"
                )
            elif isinstance(fname, str):
                bucket.add(fname)

        field_specs.append((fname or "", ftype or "", fparent if isinstance(fparent, str) else None))

    values = doc.get("Values")
    if not isinstance(values, list):
        res.add_error(f"[{E_INVALID_VALUES}] 104db Values must be a list")
        return res

    expected_len = len(fields)
    for row_idx, row in enumerate(values):
        if not isinstance(row, list):
            res.add_error(f"[{E_INVALID_VALUES}] Values[{row_idx}] must be a list")
            continue
        if len(row) != expected_len:
            res.add_error(
                f"[{E_RECORD_LENGTH_MISMATCH}] Values[{row_idx}] length {len(row)} != expected {expected_len}"
            )
            continue

        row_parent = row[0]
        if not isinstance(row_parent, str) or row_parent not in valid_types:
            res.add_error(
                f"[{E_INVALID_RECORD_TYPE_PARENT}] Values[{row_idx}][0] ({row_parent!r}) "
                f"is not a declared Records_Type entry"
            )
            continue

        for col_idx in range(1, expected_len):
            fname, ftype, fparent = field_specs[col_idx]
            val = row[col_idx]
            if fparent != row_parent:
                if val is not None:
                    res.add_error(
                        f"[{E_INVALID_RECORD_TYPE_PARENT}] Null-padding violation at row {row_idx}, "
                        f"col {col_idx} ({fname!r} owned by {fparent!r}, row is {row_parent!r}): expected null, got {val!r}"
                    )
            else:
                if ftype in _ALLOWED_104DB_TYPES:
                    problem = _check_104db_scalar_type(val, ftype)
                    if problem:
                        res.add_error(
                            f"[{E_TYPE_MISMATCH}] Type mismatch at row {row_idx}, col {col_idx} ({fname!r}): {problem}"
                        )

    return res


def validate_104db_string(
    json_str: str,
    *,
    emit_deprecation_warning: bool = True,
) -> LegacyValidationResult:
    """Parse and validate a legacy 104db JSON string."""
    res = LegacyValidationResult(format_version="104db")
    try:
        doc = json.loads(json_str)
    except Exception as exc:
        res.add_error(f"[{E_INVALID_JSON}] Invalid JSON: {exc}")
        return res
    return validate_104db(doc, emit_deprecation_warning=emit_deprecation_warning, persisted=True)


def validate_104db_file(
    file_path: Union[str, Path],
    *,
    emit_deprecation_warning: bool = True,
) -> LegacyValidationResult:
    """Load and validate a legacy 104db file from disk."""
    res = LegacyValidationResult(format_version="104db")
    p = Path(file_path)
    if not p.exists():
        res.add_error(f"[{E_INVALID_JSON}] File not found: {p}")
        return res
    try:
        raw = p.read_text(encoding="utf-8")
    except Exception as exc:
        res.add_error(f"[{E_INVALID_JSON}] Failed to read file: {exc}")
        return res
    return validate_104db_string(raw, emit_deprecation_warning=emit_deprecation_warning)


# ==============================================================================
# LEGACY NESTED BEJSON VALIDATION (moved from lib_bejson_Core_bejson_core_nesting)
# ==============================================================================

_NESTED_VALID_VERSIONS = frozenset({"105", "105a", "105SF"})


def _quick_validate_nested(doc: Any) -> Tuple[bool, List[str]]:
    """Fast structural check on a parsed candidate inner BEJSON document."""
    errs: List[str] = []
    if not isinstance(doc, dict):
        return False, ["Inner value is not a JSON object"]
    if doc.get("Format") != "BEJSON":
        errs.append("Format must be 'BEJSON'")
    fv = doc.get("Format_Version")
    if fv not in _NESTED_VALID_VERSIONS:
        errs.append(f"Format_Version must be one of {sorted(_NESTED_VALID_VERSIONS)}, got {fv!r}")
    if not isinstance(doc.get("Format_Creator"), str) or not doc["Format_Creator"].strip():
        errs.append("Format_Creator must be a non-empty string")
    if fv == "105SF":
        return (len(errs) == 0), errs
    fields = doc.get("Fields")
    if not isinstance(fields, list):
        errs.append("Fields must be a list")
    values = doc.get("Values")
    if not isinstance(values, list):
        errs.append("Values must be a list")
    if isinstance(fields, list) and isinstance(values, list):
        expected_len = len(fields) + 1
        for i, row in enumerate(values):
            if not isinstance(row, list):
                errs.append(f"Values[{i}] is not a list")
            elif len(row) != expected_len:
                errs.append(f"Values[{i}] length {len(row)} != expected {expected_len}")
    return (len(errs) == 0), errs


def _check_records_type_convention(
    inner_doc: dict,
    outer_field_name: str,
    outer_records_type: Any,
) -> Optional[str]:
    """Advisory check on inner Records_Type naming convention."""
    inner_rt = inner_doc.get("Records_Type")
    if inner_rt is None:
        return None
    if not isinstance(inner_rt, list) or not inner_rt:
        return f"Inner Records_Type should be a non-empty list, got {inner_rt!r}"
    return None


def validate_nested_cell(
    raw_cell_value: Any,
    outer_field_name: str = "",
    outer_records_type: Any = None,
) -> LegacyValidationResult:
    """Validate a single serialized string cell expected to contain a nested BEJSON document."""
    res = LegacyValidationResult(format_version="Nested")
    if not isinstance(raw_cell_value, str):
        res.add_error(f"[{E_NESTING_INVALID_CELL}] Nested cell value must be a JSON string")
        return res
    try:
        inner = json.loads(raw_cell_value)
    except Exception as exc:
        res.add_error(f"[{E_NESTING_INVALID_CELL}] Nested cell is not valid JSON: {exc}")
        return res
    ok, errs = _quick_validate_nested(inner)
    for e in errs:
        res.add_error(f"[{E_NESTING_INVALID_CELL}] {e}")
    if ok and isinstance(inner, dict):
        res.format_version = inner.get("Format_Version")
        adv = _check_records_type_convention(inner, outer_field_name, outer_records_type)
        if adv:
            res.add_warning(adv)
    return res

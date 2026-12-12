"""
Library:         lib_bejson_AI_Core_profiles.py
Family:          AI_Core
Module Purpose:  Core AI Profile data layer on BEJSON 105 (v3.0.0).
                 One profile per file, Format 105, Records_Type ["AI_Profile_v3"] (17 core fields).
                 Every read/write goes through the Core bridge and O(1) Core field map; record_uuid
                 is implicit column 0 and never declared. Preserves optional Parser_Language / Parser /
                 Renderer columns for AI_Extensions runtime sandboxing. Enforces a two-tier permissive
                 validator barrier (BEJSON Core Validator + Profile Validator) that ignores extra
                 client/extension fields while rejecting legacy v1/v2 schemas, Mode, and Record_Type_Parent.
                 Includes explicit one-way offline upgrade helpers (ai_profiles_upgrade_to_v3 /
                 ai_profiles_upgrade_file) that never overwrite source files in place.
Version:         3.1.0
Release_Version: 320
Date:            2026-12-07
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   f1dcb26f-07f3-4d63-a766-22d56a14d7f3

Changelog:
  3.0.0 (2026-12-04) -- Clean breaking cutover to 3-library profile architecture (AI_Profile_v3, 17 core fields).
          Removed v1/v2 schemas, v2=True flag, Creativity alias, global affective bypass switches, and
          gemini_profiles_* migration aliases. Added ai_profiles_resolve_core (null -> default fallback),
          permissive forward-compatible validator, and explicit one-way offline ai_profiles_upgrade_to_v3 /
          ai_profiles_upgrade_file upgrader. Preserved optional Parser / Renderer storage and fingerprint APIs.
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from lib_bejson_AI_Core_core_bridge import (
    core_add_record,
    core_define_field,
    core_field_map,
    core_load,
    core_new_document,
    core_rows_as_dicts,
    core_save,
    core_validate,
    core_write_cell,
)
from lib_bejson_AI_Core_errors import (
    AIException,
    ERR_AI_PROFILE_INVALID,
    ERR_AI_PROFILE_MIGRATION_FAILED,
    ERR_AI_PROFILE_NOT_FOUND,
)
from lib_bejson_AI_Core_models import DEFAULT_TEXT_MODEL, Resolve_Model_Identifier

VERSION = "3.1.0"
_LOGGER = logging.getLogger("lib_bejson_AI_Core_profiles")

RECORDS_TYPE_V3 = "AI_Profile_v3"
LEGACY_PARENT_FIELD = "Record_Type_Parent"
FORBIDDEN_FIELDS: Tuple[str, ...] = (LEGACY_PARENT_FIELD, "Mode")
VALID_THINKING_LEVELS = frozenset({"LOW", "MEDIUM", "HIGH"})
DEFAULT_JOB_TYPE = "standard"

# Core Profile v3.1.0 (19 canonical fields).
CORE_PROFILE_FIELDS: Tuple[Tuple[str, str], ...] = (
    ("Name", "string"),
    ("Archetype", "string"),
    ("Persona", "string"),
    ("System_Instruction", "string"),
    ("Active", "boolean"),
    ("Model_Id", "string"),
    ("Temperature", "number"),
    ("Top_P", "number"),
    ("Top_K", "integer"),
    ("Max_Response_Tokens", "integer"),
    ("Stop_Sequences", "array"),
    ("Thinking_Supported", "boolean"),
    ("Thinking_Level", "string"),
    ("Include_Thoughts", "boolean"),
    ("Structured_Thoughts_Enabled", "boolean"),
    ("Forbidden_Topics", "array"),
    ("Contextual_Knowledge", "string"),
    ("Job_Type", "string"),
    ("Job_Instructions", "string"),
)

# Fields added in v3.1.0 that are always stamped on new/upgraded profiles but tolerated if absent on v3.0 files.
OPTIONAL_COMPAT_CORE_FIELDS = frozenset({"Job_Type", "Job_Instructions"})

# Preserved optional embedded parser/renderer storage columns.
OPTIONAL_PARSER_FIELDS: Tuple[Tuple[str, str], ...] = (
    ("Parser_Language", "string"),
    ("Parser", "string"),
    ("Renderer", "string"),
)

CORE_PROFILE_DEFAULTS: Dict[str, Any] = {
    "Active": True,
    "Model_Id": DEFAULT_TEXT_MODEL,
    "Temperature": 1.0,
    "Top_P": 0.95,
    "Top_K": 40,
    "Max_Response_Tokens": 42000,
    "Stop_Sequences": [],
    "Thinking_Supported": True,
    "Thinking_Level": "MEDIUM",
    "Include_Thoughts": False,
    "Structured_Thoughts_Enabled": False,
    "Forbidden_Topics": [],
    "Contextual_Knowledge": "",
    "Job_Type": DEFAULT_JOB_TYPE,
    "Job_Instructions": "",
}

_CORE_NAMES = {core_field_name for core_field_name, _ in CORE_PROFILE_FIELDS}
_OPTIONAL_PARSER_NAMES = {optional_field_name for optional_field_name, _ in OPTIONAL_PARSER_FIELDS}

# Canonical BEJSON types for recognized extension/subagent columns so cold-import validation
# catches corrupted extension types even before sibling modules are imported.
RECOGNIZED_EXTENSION_FIELD_TYPES: Dict[str, str] = {
    "Structured_Output_Enabled": "boolean",
    "Output_Instruction": "string",
    "Output_Example": "string",
    "Persona_Depth_Enabled": "boolean",
    "Backstory_Subtleties_Quirks": "string",
    "Cognitive_Biases_Blindspots": "string",
    "Speech_Cadence_Lexicon": "string",
    "Emotional_Triggers_Escalation": "string",
    "Implicit_Lore_Anchors": "string",
    "Relationship_Stance": "string",
    "Irritations": "array",
    "Pleasures": "array",
    "Stability": "integer",
    "Starting_Temper": "integer",
    "Tools_Enabled": "boolean",
    "Code_Execution_Enabled": "boolean",
    "Function_Declarations": "array",
    "Tool_Loop_Max_Turns": "integer",
    "Safety_Override_Enabled": "boolean",
    "Safety_Settings": "array",
    "Interactions_Extension_Enabled": "boolean",
    "Session_Chaining_Enabled": "boolean",
    "Background_Execution": "boolean",
    "Avatar_Type": "string",
    "Avatar_Source_Url": "string",
    "Avatar_Data": "string",
    "Subagents_Enabled": "boolean",
    "Subagent_Role": "string",
    "Subagent_Description": "string",
    "Workspace_Mode": "string",
    "Model_Override": "string",
    "Tool_Allowlist": "array",
    "Max_Concurrent_Subagents": "integer",
    "Max_Turn_Budget": "integer",
    "Handoff_Schema": "string",
}
_VALIDATOR_HOOKS: List[Callable[[Dict[str, Any]], List[str]]] = []


def ai_profiles_register_validator_hook(hook: Callable[[Dict[str, Any]], List[str]]) -> None:
    """Register an extension/agent validator hook invoked by ai_profiles_problems (load/save barrier)."""
    if hook not in _VALIDATOR_HOOKS:
        _VALIDATOR_HOOKS.append(hook)


def _default_copy(key: str) -> Any:
    val = CORE_PROFILE_DEFAULTS[key]
    return list(val) if isinstance(val, list) else val


def ai_profiles_problems(doc: Dict[str, Any]) -> List[str]:
    """
    Two-tier permissive validator for AI_Profile_v3 (BEJSON 105).
    Returns [] when valid. Extra/unknown fields are tolerated and ignored.
    """
    if not isinstance(doc, dict):
        return ["not a document"]

    problems = [f"core: {p}" for p in core_validate(doc)]

    if doc.get("Format_Version") != "105":
        problems.append(f"Format_Version must be '105', is {doc.get('Format_Version')!r}")

    if doc.get("Records_Type") != [RECORDS_TYPE_V3]:
        problems.append(f"Records_Type must be [{RECORDS_TYPE_V3!r}], is {doc.get('Records_Type')!r}")

    declared: Dict[str, Any] = {}
    for field_entry in doc.get("Fields", []):
        if isinstance(field_entry, dict) and isinstance(field_entry.get("name"), str):
            declared[field_entry["name"]] = field_entry.get("type")

    fmap = core_field_map(doc) if not problems else {}

    for field_name, field_type in CORE_PROFILE_FIELDS:
        if field_name not in declared:
            if field_name not in OPTIONAL_COMPAT_CORE_FIELDS:
                problems.append(f"missing required core field {field_name}")
        elif declared[field_name] != field_type:
            problems.append(f"field {field_name} must be {field_type}, is {declared[field_name]}")
        elif fmap and field_name not in fmap:
            problems.append(f"field {field_name} missing from Core field map")

    for name, ftype in OPTIONAL_PARSER_FIELDS:
        if name in declared and declared[name] != ftype:
            problems.append(f"optional field {name} must be {ftype}, is {declared[name]}")

    for name, ftype in RECOGNIZED_EXTENSION_FIELD_TYPES.items():
        if name in declared and declared[name] != ftype:
            problems.append(f"extension field {name} must be {ftype}, is {declared[name]}")

    if LEGACY_PARENT_FIELD in declared:
        problems.append(f"{LEGACY_PARENT_FIELD} is a 104-only column and must not appear in a 105 profile")
    if "Mode" in declared:
        problems.append("Mode is deprecated and forbidden in profiles")

    rows = doc.get("Values")
    if not isinstance(rows, list) or not rows:
        problems.append("profile has no record")
    elif not problems:
        name_idx = fmap.get("Name")
        level_idx = fmap.get("Thinking_Level")
        temp_idx = fmap.get("Temperature")
        top_p_idx = fmap.get("Top_P")
        top_k_idx = fmap.get("Top_K")
        max_tok_idx = fmap.get("Max_Response_Tokens")
        for r_idx, row in enumerate(rows):
            if not isinstance(row, list):
                problems.append(f"record {r_idx} is not a list")
                continue
            if name_idx is not None and name_idx < len(row):
                raw_name = row[name_idx]
                if not isinstance(raw_name, str) or not raw_name.strip():
                    problems.append(f"record {r_idx}: Name must be a non-empty string")
            if level_idx is not None and level_idx < len(row):
                raw_level = row[level_idx]
                if raw_level is not None and (
                    not isinstance(raw_level, str) or raw_level.strip().upper() not in VALID_THINKING_LEVELS
                ):
                    problems.append(
                        f"record {r_idx}: Thinking_Level must be one of {sorted(VALID_THINKING_LEVELS)}, is {raw_level!r}"
                    )
            if temp_idx is not None and temp_idx < len(row):
                raw_temp = row[temp_idx]
                if raw_temp is not None and (isinstance(raw_temp, bool) or not isinstance(raw_temp, (int, float))):
                    problems.append(f"record {r_idx}: Temperature must be number or null")
                elif isinstance(raw_temp, (int, float)) and not (0.0 <= float(raw_temp) <= 2.0):
                    problems.append(f"record {r_idx}: Temperature must be within 0.0..2.0, is {raw_temp!r}")
            if top_p_idx is not None and top_p_idx < len(row):
                raw_top_p = row[top_p_idx]
                if raw_top_p is not None and (isinstance(raw_top_p, bool) or not isinstance(raw_top_p, (int, float)) or not (0.0 <= float(raw_top_p) <= 1.0)):
                    problems.append(f"record {r_idx}: Top_P must be number within 0.0..1.0, is {raw_top_p!r}")
            if top_k_idx is not None and top_k_idx < len(row):
                raw_top_k = row[top_k_idx]
                if raw_top_k is not None and (isinstance(raw_top_k, bool) or not isinstance(raw_top_k, int) or raw_top_k < 1):
                    problems.append(f"record {r_idx}: Top_K must be integer >= 1, is {raw_top_k!r}")
            if max_tok_idx is not None and max_tok_idx < len(row):
                raw_max_tok = row[max_tok_idx]
                if raw_max_tok is not None and (isinstance(raw_max_tok, bool) or not isinstance(raw_max_tok, int) or raw_max_tok < 1):
                    problems.append(f"record {r_idx}: Max_Response_Tokens must be integer >= 1, is {raw_max_tok!r}")

    for hook in _VALIDATOR_HOOKS:
        for hp in hook(doc):
            if hp not in problems:
                problems.append(hp)

    return problems


def ai_profiles_validate(doc: Dict[str, Any]) -> bool:
    """Boolean wrapper over ai_profiles_problems."""
    problems = ai_profiles_problems(doc)
    for problem in problems:
        _LOGGER.debug("profile validation: %s", problem)
    return not problems


def ai_profiles_create(
    name: str,
    archetype: str,
    persona: str,
    instruction: str,
    **kwargs: Any,
) -> Dict[str, Any]:
    """
    Create a canonical BEJSON 105 AI_Profile_v3 document via BEJSON Core.
    Accepts Core fields (see CORE_PROFILE_DEFAULTS) and optional parser/renderer columns.
    Explicit None values are preserved in the 105 row and resolved to defaults on read via
    ai_profiles_resolve_core. Passes both Core Validator and Profile Validator before returning.
    """
    if not isinstance(name, str) or not name.strip():
        raise AIException(ERR_AI_PROFILE_INVALID, "Name must be a non-empty string")

    unknown = set(kwargs) - _CORE_NAMES - _OPTIONAL_PARSER_NAMES
    if unknown:
        raise AIException(ERR_AI_PROFILE_INVALID, f"unknown profile fields: {sorted(unknown)}")

    values: Dict[str, Any] = {n: _default_copy(n) for n in CORE_PROFILE_DEFAULTS}
    values.update({
        "Name": name.strip(),
        "Archetype": str(archetype),
        "Persona": str(persona),
        "System_Instruction": str(instruction),
    })

    for key, val in kwargs.items():
        if key in _CORE_NAMES:
            if key == "Model_Id" and isinstance(val, str) and val.strip():
                values[key] = Resolve_Model_Identifier(val)
            elif key == "Thinking_Level" and isinstance(val, str) and val.strip():
                values[key] = val.strip().upper()
            else:
                values[key] = val

    fields = list(CORE_PROFILE_FIELDS) + [f for f in OPTIONAL_PARSER_FIELDS if kwargs.get(f[0]) is not None]
    doc = core_new_document("105", RECORDS_TYPE_V3, fields)
    for opt_name in _OPTIONAL_PARSER_NAMES:
        if kwargs.get(opt_name) is not None:
            values[opt_name] = kwargs[opt_name]

    try:
        core_add_record(doc, values)
    except AIException as exc:
        raise AIException(ERR_AI_PROFILE_INVALID, exc.detail) from exc

    problems = ai_profiles_problems(doc)
    if problems:
        raise AIException(ERR_AI_PROFILE_INVALID, "; ".join(problems))
    return doc


def ai_profiles_get_field_map(profile: Dict[str, Any]) -> Dict[str, int]:
    """Return Core's O(1) name -> row index mapping (record_uuid offset already applied)."""
    return core_field_map(profile)


def ai_profiles_row(profile: Dict[str, Any], record_index: int = 0) -> Dict[str, Any]:
    """Return the raw record as a name -> value dict (plus 'record_uuid')."""
    rows = core_rows_as_dicts(profile)
    if record_index < 0 or record_index >= len(rows):
        raise AIException(ERR_AI_PROFILE_NOT_FOUND, f"record {record_index}")
    return dict(rows[record_index])


def ai_profiles_resolve_core(profile: Dict[str, Any], record_index: int = 0) -> Dict[str, Any]:
    """
    Return normalized Core profile fields with every null/omitted cell resolved to its
    canonical CORE_PROFILE_DEFAULTS value and Model_Id resolved via Resolve_Model_Identifier.
    """
    raw = ai_profiles_row(profile, record_index)
    resolved: Dict[str, Any] = {"record_uuid": raw.get("record_uuid")}
    for field_name, _ in CORE_PROFILE_FIELDS:
        val = raw.get(field_name)
        if val is None and field_name in CORE_PROFILE_DEFAULTS:
            val = _default_copy(field_name)
        elif field_name in CORE_PROFILE_DEFAULTS and isinstance(val, list):
            val = list(val)
        resolved[field_name] = val

    model_raw = resolved.get("Model_Id")
    if isinstance(model_raw, str) and model_raw.strip():
        resolved["Model_Id"] = Resolve_Model_Identifier(model_raw)
    else:
        resolved["Model_Id"] = DEFAULT_TEXT_MODEL

    level_raw = resolved.get("Thinking_Level")
    if isinstance(level_raw, str) and level_raw.strip().upper() in VALID_THINKING_LEVELS:
        resolved["Thinking_Level"] = level_raw.strip().upper()
    else:
        resolved["Thinking_Level"] = CORE_PROFILE_DEFAULTS["Thinking_Level"]

    job_type_raw = resolved.get("Job_Type")
    if isinstance(job_type_raw, str) and job_type_raw.strip():
        resolved["Job_Type"] = job_type_raw.strip()
    else:
        resolved["Job_Type"] = DEFAULT_JOB_TYPE

    job_instructions_raw = resolved.get("Job_Instructions")
    if isinstance(job_instructions_raw, str):
        resolved["Job_Instructions"] = job_instructions_raw.strip()
    else:
        resolved["Job_Instructions"] = ""

    return resolved


def ai_profiles_get_value(profile: Dict[str, Any], field_name: str, record_index: int = 0) -> Any:
    """Read a single cell by field name via Core's O(1) field map."""
    fmap = core_field_map(profile)
    rows = profile.get("Values", [])
    idx = fmap.get(field_name)
    if idx is None or record_index < 0 or record_index >= len(rows) or idx >= len(rows[record_index]):
        return None
    return rows[record_index][idx]


def ai_profiles_update_value(
    profile: Dict[str, Any],
    field_name: str,
    new_value: Any,
    record_index: int = 0,
) -> bool:
    """Type-checked update via Core write_cell. Returns False if field/record missing or type invalid."""
    rows = profile.get("Values", [])
    if record_index < 0 or record_index >= len(rows) or field_name not in core_field_map(profile):
        _LOGGER.warning("ai_profiles_update_value: field %r or record %d not found", field_name, record_index)
        return False
    try:
        core_write_cell(profile, rows[record_index][0], field_name, new_value)
    except AIException as exc:
        _LOGGER.warning("ai_profiles_update_value rejected: %s", exc.detail)
        return False
    return True


# -- Preserved Custom Parser & Renderer Storage Layer -------------------------

def _set_optional(profile: Dict[str, Any], field_name: str, value: Optional[str], record_index: int) -> bool:
    clean = value if isinstance(value, str) and value.strip() else None
    if field_name not in core_field_map(profile):
        if clean is None:
            return True
        core_define_field(profile, field_name, "string")
    return ai_profiles_update_value(profile, field_name, clean, record_index)


def _get_optional(profile: Dict[str, Any], field_name: str, record_index: int) -> Optional[str]:
    value = ai_profiles_get_value(profile, field_name, record_index)
    return value if isinstance(value, str) and value.strip() else None


def ai_profiles_get_parser(profile: Dict[str, Any], record_index: int = 0) -> Optional[Dict[str, str]]:
    """Return {'language': ..., 'code': ...} when embedded parser code is stored, else None."""
    code = _get_optional(profile, "Parser", record_index)
    language = _get_optional(profile, "Parser_Language", record_index)
    if code is None or language is None:
        return None
    return {"language": language.strip().lower(), "code": code}


def ai_profiles_set_parser(
    profile: Dict[str, Any],
    language: Optional[str],
    code: Optional[str],
    record_index: int = 0,
    code_validator: Optional[Callable[[Optional[str], str], List[str]]] = None,
) -> bool:
    """Set (or clear when code is blank) Parser + Parser_Language; rejected code leaves profile untouched."""
    if code is None or not str(code).strip():
        ok = _set_optional(profile, "Parser", None, record_index)
        return _set_optional(profile, "Parser_Language", None, record_index) and ok
    if code_validator is not None:
        problems = code_validator(language, code)
        if problems:
            _LOGGER.warning("ai_profiles_set_parser rejected: %s", "; ".join(problems))
            return False
    ok = _set_optional(profile, "Parser_Language", (language or "").strip().lower() or None, record_index)
    return _set_optional(profile, "Parser", code, record_index) and ok


def ai_profiles_get_renderer(profile: Dict[str, Any], record_index: int = 0) -> Optional[str]:
    """Return embedded renderer code string if present, else None."""
    return _get_optional(profile, "Renderer", record_index)


def ai_profiles_set_renderer(
    profile: Dict[str, Any],
    code: Optional[str],
    record_index: int = 0,
    code_validator: Optional[Callable[[str], List[str]]] = None,
) -> bool:
    """Set (or clear when code is blank) Renderer; rejected code leaves profile untouched."""
    if code is None or not str(code).strip():
        return _set_optional(profile, "Renderer", None, record_index)
    if code_validator is not None:
        problems = code_validator(code)
        if problems:
            _LOGGER.warning("ai_profiles_set_renderer rejected: %s", "; ".join(problems))
            return False
    return _set_optional(profile, "Renderer", code, record_index)


def ai_profiles_embedded_fingerprint(profile: Dict[str, Any], record_index: int = 0) -> Optional[str]:
    """SHA-256 over [language, parser, renderer] for approval pinning; None when no embedded code."""
    parser = ai_profiles_get_parser(profile, record_index)
    renderer = ai_profiles_get_renderer(profile, record_index)
    if parser is None and renderer is None:
        return None
    blob = json.dumps(
        [parser["language"] if parser else "", parser["code"] if parser else "", renderer or ""],
        ensure_ascii=False,
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


# -- Persistence & Query ------------------------------------------------------

def ai_profiles_save(profile: Dict[str, Any], path: Path | str) -> None:
    """Pass two-tier validation barrier, then atomically write through Core."""
    problems = ai_profiles_problems(profile)
    if problems:
        raise AIException(ERR_AI_PROFILE_INVALID, "; ".join(problems))
    core_save(path, profile)


def ai_profiles_load(path: Path | str) -> Dict[str, Any]:
    """Load through Core and require a valid AI_Profile_v3 105 document."""
    doc = core_load(path)
    problems = ai_profiles_problems(doc)
    if problems:
        raise AIException(ERR_AI_PROFILE_INVALID, f"{path}: {'; '.join(problems)}")
    return doc


def ai_profiles_query_by_name(profiles_dir: Path | str, profile_name: str) -> Optional[Dict[str, Any]]:
    """First *.bejson in profiles_dir whose Name equals profile_name (case-sensitive); unreadable skipped."""
    for candidate in sorted(Path(profiles_dir).glob("*.bejson")):
        try:
            doc = ai_profiles_load(candidate)
        except AIException as exc:
            _LOGGER.debug("skipping %s: %s", candidate, exc.detail)
            continue
        if ai_profiles_get_value(doc, "Name") == profile_name:
            return doc
    return None


# -- Explicit One-Way Offline Upgrader (Legacy 104/104a/105 v1/v2 -> v3) ------

def _extract_legacy_rows(legacy_doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Read rows from a legacy 104/104a/105 document by field name without mutating caller's dict."""
    copied = copy.deepcopy(legacy_doc)
    fmap = core_field_map(copied)
    out: List[Dict[str, Any]] = []
    for row in copied.get("Values", []):
        if not isinstance(row, list):
            continue
        out.append({name: (row[idx] if idx < len(row) else None) for name, idx in fmap.items()})
    return out


def _build_contextual_knowledge_from_legacy(row: Dict[str, Any]) -> str:
    """Fold legacy Knowledge_Base / Knowledge_Directive into v3 Contextual_Knowledge."""
    if isinstance(row.get("Contextual_Knowledge"), str) and row["Contextual_Knowledge"].strip():
        return row["Contextual_Knowledge"].strip()
    parts: List[str] = []
    kb = row.get("Knowledge_Base")
    if isinstance(kb, list):
        items = [str(x).strip() for x in kb if str(x).strip()]
        if items:
            parts.append(", ".join(items))
    elif isinstance(kb, str) and kb.strip():
        parts.append(kb.strip())
    kd = row.get("Knowledge_Directive")
    if isinstance(kd, str) and kd.strip():
        parts.append(kd.strip())
    return ". ".join(parts)


def ai_profiles_upgrade_to_v3(legacy_doc: Dict[str, Any]) -> Dict[str, Any]:
    """
    Explicit one-way offline conversion from a legacy 104/104a/105 v1/v2 profile into a
    canonical BEJSON 105 AI_Profile_v3 document. Does not mutate legacy_doc.
    Preserves Core fields (mapping Creativity -> Temperature and Knowledge_Base/Directive ->
    Contextual_Knowledge), optional Parser/Renderer columns, and lifts legacy affective /
    avatar fields into opt-in extension columns when present.
    """
    if not isinstance(legacy_doc, dict):
        raise AIException(ERR_AI_PROFILE_MIGRATION_FAILED, "legacy_doc must be a dict")

    fmt_ver = legacy_doc.get("Format_Version")
    if fmt_ver not in ("105", "105a"):
        raise AIException(ERR_AI_PROFILE_MIGRATION_FAILED, f"unsupported Format_Version {fmt_ver!r}")

    rec_types = legacy_doc.get("Records_Type") or []
    if rec_types == [RECORDS_TYPE_V3]:
        raise AIException(ERR_AI_PROFILE_MIGRATION_FAILED, "document is already AI_Profile_v3")

    declared = {f.get("name") for f in legacy_doc.get("Fields", []) if isinstance(f, dict)}
    required_min = {"Name", "Archetype", "Persona", "System_Instruction"}
    missing = required_min - declared
    if missing:
        raise AIException(ERR_AI_PROFILE_MIGRATION_FAILED, f"missing legacy profile fields: {sorted(missing)}")

    legacy_rows = _extract_legacy_rows(legacy_doc)
    if not legacy_rows:
        raise AIException(ERR_AI_PROFILE_MIGRATION_FAILED, "legacy profile has no records")

    # Determine which optional columns to include across all records
    carried_parser = [f for f in OPTIONAL_PARSER_FIELDS if f[0] in declared]

    persona_depth_fields: Tuple[Tuple[str, str], ...] = (
        ("Persona_Depth_Enabled", "boolean"),
        ("Irritations", "array"),
        ("Pleasures", "array"),
        ("Stability", "integer"),
        ("Starting_Temper", "integer"),
    )
    has_affective = any(k in declared for k in ("Irritations", "Pleasures", "Stability", "Starting_Temper"))

    avatar_fields: Tuple[Tuple[str, str], ...] = (
        ("Avatar_Type", "string"),
        ("Avatar_Source_Url", "string"),
        ("Avatar_Data", "string"),
    )
    has_avatar = any(k in declared for k in ("Avatar_Type", "Avatar_Source_Url", "Avatar_Data"))

    all_fields: List[Tuple[str, str]] = list(CORE_PROFILE_FIELDS) + carried_parser
    if has_affective:
        all_fields.extend(persona_depth_fields)
    if has_avatar:
        all_fields.extend(avatar_fields)

    out = core_new_document("105", RECORDS_TYPE_V3, all_fields)

    for row in legacy_rows:
        raw_name = str(row.get("Name") or "").strip()
        if not raw_name:
            raise AIException(ERR_AI_PROFILE_MIGRATION_FAILED, "legacy record has empty Name")

        temp_raw = row.get("Temperature") if "Temperature" in row else row.get("Creativity")
        if temp_raw is not None:
            try:
                temp_val: Optional[float] = max(0.0, min(2.0, float(temp_raw)))
            except (TypeError, ValueError):
                temp_val = CORE_PROFILE_DEFAULTS["Temperature"]
        else:
            temp_val = CORE_PROFILE_DEFAULTS["Temperature"]

        max_tok_raw = row.get("Max_Response_Tokens")
        try:
            max_tok_val = int(max_tok_raw) if max_tok_raw is not None else CORE_PROFILE_DEFAULTS["Max_Response_Tokens"]
        except (TypeError, ValueError):
            max_tok_val = CORE_PROFILE_DEFAULTS["Max_Response_Tokens"]

        model_raw = row.get("Model_Id")
        model_val = (
            Resolve_Model_Identifier(str(model_raw))
            if isinstance(model_raw, str) and model_raw.strip()
            else DEFAULT_TEXT_MODEL
        )

        rec: Dict[str, Any] = {
            "Name": raw_name,
            "Archetype": str(row.get("Archetype") or ""),
            "Persona": str(row.get("Persona") or ""),
            "System_Instruction": str(row.get("System_Instruction") or ""),
            "Active": bool(row.get("Active")) if row.get("Active") is not None else True,
            "Model_Id": model_val,
            "Temperature": temp_val,
            "Top_P": row.get("Top_P") if "Top_P" in row else None,
            "Top_K": row.get("Top_K") if "Top_K" in row else None,
            "Max_Response_Tokens": max_tok_val,
            "Stop_Sequences": list(row.get("Stop_Sequences") or []),
            "Thinking_Supported": (
                bool(row.get("Thinking_Supported"))
                if row.get("Thinking_Supported") is not None
                else CORE_PROFILE_DEFAULTS["Thinking_Supported"]
            ),
            "Thinking_Level": (
                str(row.get("Thinking_Level")).strip().upper()
                if isinstance(row.get("Thinking_Level"), str)
                and str(row.get("Thinking_Level")).strip().upper() in VALID_THINKING_LEVELS
                else CORE_PROFILE_DEFAULTS["Thinking_Level"]
            ),
            "Include_Thoughts": bool(row.get("Include_Thoughts", False)),
            "Structured_Thoughts_Enabled": bool(row.get("Structured_Thoughts_Enabled", False)),
            "Forbidden_Topics": list(row.get("Forbidden_Topics") or []),
            "Contextual_Knowledge": _build_contextual_knowledge_from_legacy(row),
            "Job_Type": (
                str(row.get("Job_Type") or row.get("Job") or "").strip() or DEFAULT_JOB_TYPE
            ),
            "Job_Instructions": str(row.get("Job_Instructions") or "").strip(),
        }

        for pname, _ in carried_parser:
            rec[pname] = row.get(pname)

        if has_affective:
            irritations = list(row.get("Irritations") or []) if isinstance(row.get("Irritations"), list) else []
            pleasures = list(row.get("Pleasures") or []) if isinstance(row.get("Pleasures"), list) else []
            try:
                stability = int(row["Stability"]) if row.get("Stability") is not None else 2
            except (TypeError, ValueError):
                stability = 2
            try:
                start_temper = int(row["Starting_Temper"]) if row.get("Starting_Temper") is not None else 0
            except (TypeError, ValueError):
                start_temper = 0
            depth_enabled = bool(irritations or pleasures or start_temper > 0)
            rec["Persona_Depth_Enabled"] = depth_enabled
            rec["Irritations"] = irritations
            rec["Pleasures"] = pleasures
            rec["Stability"] = max(1, min(4, stability))
            rec["Starting_Temper"] = max(0, min(100, start_temper))

        if has_avatar:
            rec["Avatar_Type"] = str(row.get("Avatar_Type") or "Emoji")
            rec["Avatar_Source_Url"] = str(row.get("Avatar_Source_Url") or "")
            rec["Avatar_Data"] = str(row.get("Avatar_Data") or "🤖")

        try:
            core_add_record(out, rec)
        except AIException as exc:
            raise AIException(ERR_AI_PROFILE_MIGRATION_FAILED, exc.detail) from exc

    problems = ai_profiles_problems(out)
    if problems:
        raise AIException(ERR_AI_PROFILE_MIGRATION_FAILED, "; ".join(problems))
    return out


def ai_profiles_upgrade_file(source_path: Path | str, target_path: Path | str) -> Dict[str, Any]:
    """
    Offline one-way upgrade of a legacy profile file to a new AI_Profile_v3 105 file.
    Never overwrites source_path in place.
    """
    src = Path(source_path).resolve()
    dst = Path(target_path).resolve()
    if src == dst:
        raise AIException(
            ERR_AI_PROFILE_MIGRATION_FAILED,
            "target_path must differ from source_path; legacy source files are never overwritten in place",
        )
    legacy_doc = core_load(src)
    upgraded = ai_profiles_upgrade_to_v3(legacy_doc)
    ai_profiles_save(upgraded, dst)
    return upgraded


# -- Profile_Config Helpers (Selection / Enable Switch) -----------------------

def ai_profiles_get_config_value(config_path: Path | str, key: str) -> Optional[str]:
    """Value for Config_Key in a Profile_Config document (104a or 105a); None when absent/unreadable."""
    try:
        doc = core_load(config_path)
    except AIException as exc:
        _LOGGER.warning("profile config unreadable: %s", exc.detail)
        return None
    for row in core_rows_as_dicts(doc):
        if row.get("Config_Key") == key:
            return row.get("Config_Value")
    return None


def ai_profiles_get_selected(config_path: Path | str) -> str:
    return ai_profiles_get_config_value(config_path, "Selected_Profile") or "default"


def ai_profiles_is_enabled(config_path: Path | str) -> bool:
    return str(ai_profiles_get_config_value(config_path, "Profiles_Enabled") or "false").strip().lower() == "true"

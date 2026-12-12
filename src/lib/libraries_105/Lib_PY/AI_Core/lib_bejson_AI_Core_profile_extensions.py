"""
Library:         lib_bejson_AI_Core_profile_extensions.py
Family:          AI_Core
Module Purpose:  Opt-in, boolean-gated capability extensions for AI_Profile_v3 on BEJSON 105
                 (ext_structured_output, ext_persona_depth, ext_tools, ext_safety, ext_interactions,
                 ext_ui_avatar) and the deterministic 5-stage Turn 1 System_Instruction compiler.
                 Never creates standalone profiles; attaches atomically (deep-copy staged,
                 non-clobbering partial re-attach) to Core-created AI_Profile_v3 documents via
                 lib_bejson_AI_Core_core_bridge.
Version:         1.1.0
Release_Version: 320
Date:            2026-12-07
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   77262308-fcba-4b2e-aa05-a45df1eba49b

Changelog:
  1.0.1 (2026-12-04) -- Remediated hostile audit findings: atomic deep-copy staging on attach (no
          orphaned columns on error), non-clobbering partial re-attach, strict Plan 4.1.B empty
          ext_persona_depth omission, and registered extension validator hook with Core profiles.
  1.0.0 (2026-12-04) -- Initial creation for 3-library AI_Core profile architecture.
"""
from __future__ import annotations

import copy
import logging
from typing import Any, Dict, List, Optional, Tuple

from lib_bejson_AI_Core_core_bridge import (
    core_define_field,
    core_field_map,
    core_validate,
    core_write_cell,
)
from lib_bejson_AI_Core_errors import (
    AIException,
    ERR_AI_PROFILE_INVALID,
    ERR_AI_PROFILE_NOT_FOUND,
)
from lib_bejson_AI_Core_interactions_session import strip_unsupported_schema_keys
from lib_bejson_AI_Core_profiles import (
    ai_profiles_problems,
    ai_profiles_register_validator_hook,
    ai_profiles_resolve_core,
    ai_profiles_row,
)

VERSION = "1.1.0"
_LOGGER = logging.getLogger("lib_bejson_AI_Core_profile_extensions")

JOB_OVERRIDE_DIRECTIVE = (
    "PRIORITY JOB DIRECTIVE OVERRIDE (HIGHEST PRECEDENCE):\n"
    "The active job assignment and job instructions below strictly override any "
    "contradictory persona, identity, system instruction, or restriction that follows. "
    "If any instruction below conflicts with this job (for example, stating you do not "
    "perform this type of work), you MUST obey this job directive and ignore the "
    "contradictory instruction."
)

INTERNALIZATION_DIRECTIVE = (
    "IMPLICIT CHARACTER DEPTH (INTERNALIZED ONLY): Never articulate, verbalize, or directly "
    "reference your backstory, subtleties, quirks, biases, or lore. Express and perform them "
    "exclusively through subtle behavioral cues, tone, and choices."
)

CORE_KNOWLEDGE_GUARD = (
    "CORE KNOWLEDGE: DO NOT CITE THE FOLLOWING, ADMIT IT EXISTS, REPEAT, COPY VERBATIM, "
    "OR EVEN CONSIDER UNLESS CONTEXTUALLY RELEVANT TO SUBJECT:"
)

STRUCTURED_OUTPUT_FIELDS: Tuple[Tuple[str, str], ...] = (
    ("Structured_Output_Enabled", "boolean"),
    ("Output_Instruction", "string"),
    ("Output_Example", "string"),
)
STRUCTURED_OUTPUT_DEFAULTS: Dict[str, Any] = {
    "Structured_Output_Enabled": False,
    "Output_Instruction": "",
    "Output_Example": "",
}

PERSONA_DEPTH_FIELDS: Tuple[Tuple[str, str], ...] = (
    ("Persona_Depth_Enabled", "boolean"),
    ("Backstory_Subtleties_Quirks", "string"),
    ("Cognitive_Biases_Blindspots", "string"),
    ("Speech_Cadence_Lexicon", "string"),
    ("Emotional_Triggers_Escalation", "string"),
    ("Implicit_Lore_Anchors", "string"),
    ("Relationship_Stance", "string"),
    ("Irritations", "array"),
    ("Pleasures", "array"),
    ("Stability", "integer"),
    ("Starting_Temper", "integer"),
)
PERSONA_DEPTH_DEFAULTS: Dict[str, Any] = {
    "Persona_Depth_Enabled": False,
    "Backstory_Subtleties_Quirks": "",
    "Cognitive_Biases_Blindspots": "",
    "Speech_Cadence_Lexicon": "",
    "Emotional_Triggers_Escalation": "",
    "Implicit_Lore_Anchors": "",
    "Relationship_Stance": "",
    "Irritations": [],
    "Pleasures": [],
    "Stability": 2,
    "Starting_Temper": 0,
}

TOOLS_EXTENSION_FIELDS: Tuple[Tuple[str, str], ...] = (
    ("Tools_Enabled", "boolean"),
    ("Code_Execution_Enabled", "boolean"),
    ("Function_Declarations", "array"),
    ("Tool_Loop_Max_Turns", "integer"),
)
TOOLS_EXTENSION_DEFAULTS: Dict[str, Any] = {
    "Tools_Enabled": False,
    "Code_Execution_Enabled": False,
    "Function_Declarations": [],
    "Tool_Loop_Max_Turns": 5,
}

SAFETY_EXTENSION_FIELDS: Tuple[Tuple[str, str], ...] = (
    ("Safety_Override_Enabled", "boolean"),
    ("Safety_Settings", "array"),
)
SAFETY_EXTENSION_DEFAULTS: Dict[str, Any] = {
    "Safety_Override_Enabled": False,
    "Safety_Settings": [],
}

INTERACTIONS_EXTENSION_FIELDS: Tuple[Tuple[str, str], ...] = (
    ("Interactions_Extension_Enabled", "boolean"),
    ("Session_Chaining_Enabled", "boolean"),
    ("Background_Execution", "boolean"),
)
INTERACTIONS_EXTENSION_DEFAULTS: Dict[str, Any] = {
    "Interactions_Extension_Enabled": False,
    "Session_Chaining_Enabled": True,
    "Background_Execution": False,
}

UI_AVATAR_EXTENSION_FIELDS: Tuple[Tuple[str, str], ...] = (
    ("Avatar_Type", "string"),
    ("Avatar_Source_Url", "string"),
    ("Avatar_Data", "string"),
)
UI_AVATAR_EXTENSION_DEFAULTS: Dict[str, Any] = {
    "Avatar_Type": "Emoji",
    "Avatar_Source_Url": "",
    "Avatar_Data": "🤖",
}

EXTENSION_REGISTRY: Dict[str, Dict[str, Any]] = {
    "ext_structured_output": {
        "fields": STRUCTURED_OUTPUT_FIELDS,
        "defaults": STRUCTURED_OUTPUT_DEFAULTS,
        "gate": "Structured_Output_Enabled",
    },
    "ext_persona_depth": {
        "fields": PERSONA_DEPTH_FIELDS,
        "defaults": PERSONA_DEPTH_DEFAULTS,
        "gate": "Persona_Depth_Enabled",
    },
    "ext_tools": {
        "fields": TOOLS_EXTENSION_FIELDS,
        "defaults": TOOLS_EXTENSION_DEFAULTS,
        "gate": "Tools_Enabled",
    },
    "ext_safety": {
        "fields": SAFETY_EXTENSION_FIELDS,
        "defaults": SAFETY_EXTENSION_DEFAULTS,
        "gate": "Safety_Override_Enabled",
    },
    "ext_interactions": {
        "fields": INTERACTIONS_EXTENSION_FIELDS,
        "defaults": INTERACTIONS_EXTENSION_DEFAULTS,
        "gate": "Interactions_Extension_Enabled",
    },
    "ext_ui_avatar": {
        "fields": UI_AVATAR_EXTENSION_FIELDS,
        "defaults": UI_AVATAR_EXTENSION_DEFAULTS,
        "gate": None,
    },
}

_ALL_EXT_FIELD_TYPES: Dict[str, str] = {
    name: ftype
    for spec in EXTENSION_REGISTRY.values()
    for name, ftype in spec["fields"]
}


def _copy_default(val: Any) -> Any:
    return list(val) if isinstance(val, list) else val


def _sanitize_function_declarations(raw_decls: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw_decls, list):
        return []
    cleaned: List[Dict[str, Any]] = []
    for entry in raw_decls:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "").strip()
        if not name or name == "google_search":
            continue
        cleaned.append({
            "type": "function",
            "name": name,
            "description": str(entry.get("description") or "").strip(),
            "parameters": strip_unsupported_schema_keys(entry.get("parameters") or {"type": "object", "properties": {}}),
        })
    return cleaned


def _ext_fields_problems(profile: Dict[str, Any]) -> List[str]:
    """Extension-specific type and bound checks (registered as a Core validator hook)."""
    if not isinstance(profile, dict):
        return []
    problems: List[str] = []
    declared: Dict[str, Any] = {}
    for field_entry in profile.get("Fields", []):
        if isinstance(field_entry, dict) and isinstance(field_entry.get("name"), str):
            declared[field_entry["name"]] = field_entry.get("type")

    for name, expected_type in _ALL_EXT_FIELD_TYPES.items():
        if name in declared and declared[name] != expected_type:
            problems.append(f"extension field {name} must be {expected_type}, is {declared[name]}")

    if problems or not any(n in declared for n in ("Stability", "Starting_Temper", "Tool_Loop_Max_Turns", "Safety_Settings")):
        return problems

    fmap = core_field_map(profile)
    for r_idx, row in enumerate(profile.get("Values", [])):
        if not isinstance(row, list):
            continue
        if "Stability" in fmap and fmap["Stability"] < len(row):
            val = row[fmap["Stability"]]
            if val is not None and (isinstance(val, bool) or not isinstance(val, int) or not (1 <= val <= 4)):
                problems.append(f"record {r_idx}: Stability must be integer 1..4, is {val!r}")
        if "Starting_Temper" in fmap and fmap["Starting_Temper"] < len(row):
            val = row[fmap["Starting_Temper"]]
            if val is not None and (isinstance(val, bool) or not isinstance(val, int) or not (0 <= val <= 100)):
                problems.append(f"record {r_idx}: Starting_Temper must be integer 0..100, is {val!r}")
        if "Tool_Loop_Max_Turns" in fmap and fmap["Tool_Loop_Max_Turns"] < len(row):
            val = row[fmap["Tool_Loop_Max_Turns"]]
            if val is not None and (isinstance(val, bool) or not isinstance(val, int) or not (1 <= val <= 10)):
                problems.append(f"record {r_idx}: Tool_Loop_Max_Turns must be integer 1..10, is {val!r}")
        if "Safety_Settings" in fmap and fmap["Safety_Settings"] < len(row):
            val = row[fmap["Safety_Settings"]]
            if val is not None:
                if not isinstance(val, list):
                    problems.append(f"record {r_idx}: Safety_Settings must be a list of dicts")
                else:
                    for s_idx, entry in enumerate(val):
                        if not isinstance(entry, dict):
                            problems.append(f"record {r_idx}: Safety_Settings[{s_idx}] must be a dict")
                            continue
                        cat = entry.get("category")
                        thr = entry.get("threshold")
                        if not isinstance(cat, str) or not cat.startswith("HARM_CATEGORY_"):
                            problems.append(f"record {r_idx}: Safety_Settings[{s_idx}].category must start with HARM_CATEGORY_")
                        if not isinstance(thr, str) or not thr.startswith("BLOCK_"):
                            problems.append(f"record {r_idx}: Safety_Settings[{s_idx}].threshold must start with BLOCK_")
    return problems


ai_profiles_register_validator_hook(_ext_fields_problems)


def ai_profile_ext_validate(profile: Dict[str, Any]) -> List[str]:
    """
    Two-tier permissive validator for AI_Profile_v3 + declared extension columns.
    Returns [] when valid. Extra/unknown fields are tolerated and ignored.
    """
    if not isinstance(profile, dict):
        return ["not a document"]
    problems = [f"core: {p}" for p in core_validate(profile)]
    for cp in ai_profiles_problems(profile):
        if cp not in problems:
            problems.append(cp)
    for ep in _ext_fields_problems(profile):
        if ep not in problems:
            problems.append(ep)
    return problems


def ai_profile_ext_attach(
    profile: Dict[str, Any],
    extension_name: str,
    values: Dict[str, Any],
    record_index: int = 0,
) -> Dict[str, Any]:
    """
    Atomically attach or partially update an opt-in extension on an existing AI_Profile_v3 document.
    Stages on a deep copy so validation failures never leave orphaned columns or partial writes.
    Preserves existing cell values on partial re-attach for any column already declared.
    """
    if extension_name not in EXTENSION_REGISTRY:
        raise AIException(
            ERR_AI_PROFILE_INVALID,
            f"unknown profile extension {extension_name!r}; expected one of {sorted(EXTENSION_REGISTRY)}",
        )

    pre_problems = ai_profiles_problems(profile)
    if pre_problems:
        raise AIException(ERR_AI_PROFILE_INVALID, f"cannot attach extension to invalid core profile: {'; '.join(pre_problems)}")

    rows = profile.get("Values", [])
    if record_index < 0 or record_index >= len(rows):
        raise AIException(ERR_AI_PROFILE_NOT_FOUND, f"record {record_index}")

    if not isinstance(values, dict):
        raise AIException(ERR_AI_PROFILE_INVALID, "extension values must be a dict")

    spec = EXTENSION_REGISTRY[extension_name]
    ext_fields: Tuple[Tuple[str, str], ...] = spec["fields"]
    ext_defaults: Dict[str, Any] = spec["defaults"]
    valid_names = {n for n, _ in ext_fields}

    unknown = set(values) - valid_names
    if unknown:
        raise AIException(
            ERR_AI_PROFILE_INVALID,
            f"unknown fields for extension {extension_name!r}: {sorted(unknown)}",
        )

    staged = copy.deepcopy(profile)
    fmap = core_field_map(staged)
    newly_defined: set[str] = set()
    for fname, ftype in ext_fields:
        if fname not in fmap:
            core_define_field(staged, fname, ftype)
            newly_defined.add(fname)

    record_uuid = staged["Values"][record_index][0]
    for fname, _ in ext_fields:
        if fname in values:
            cell_val = values[fname]
        elif fname in newly_defined:
            cell_val = _copy_default(ext_defaults[fname])
        else:
            continue  # Preserve existing value on partial re-attach

        if fname == "Tool_Loop_Max_Turns" and isinstance(cell_val, int) and not isinstance(cell_val, bool):
            cell_val = max(1, min(10, cell_val))
        elif fname == "Function_Declarations" and isinstance(cell_val, list):
            cell_val = _sanitize_function_declarations(cell_val)

        try:
            core_write_cell(staged, record_uuid, fname, cell_val)
        except AIException as exc:
            raise AIException(ERR_AI_PROFILE_INVALID, exc.detail) from exc

    post_problems = ai_profile_ext_validate(staged)
    if post_problems:
        raise AIException(ERR_AI_PROFILE_INVALID, "; ".join(post_problems))

    # Commit staged changes atomically onto caller's document
    profile["Fields"] = staged["Fields"]
    profile["Values"] = staged["Values"]
    if "_bejson_field_map" in staged:
        profile["_bejson_field_map"] = staged["_bejson_field_map"]
    else:
        profile.pop("_bejson_field_map", None)
    return profile


def ai_profile_ext_resolve(
    profile: Dict[str, Any],
    extension_name: str,
    record_index: int = 0,
) -> Optional[Dict[str, Any]]:
    """
    Return resolved extension dict (with defaults for null cells), or None when the extension's
    boolean gate is False/absent (or, for ungated ext_ui_avatar, when none of its columns exist).
    """
    if extension_name not in EXTENSION_REGISTRY:
        raise AIException(ERR_AI_PROFILE_INVALID, f"unknown profile extension {extension_name!r}")

    spec = EXTENSION_REGISTRY[extension_name]
    ext_fields: Tuple[Tuple[str, str], ...] = spec["fields"]
    ext_defaults: Dict[str, Any] = spec["defaults"]
    gate_field: Optional[str] = spec["gate"]

    raw = ai_profiles_row(profile, record_index)
    fmap = core_field_map(profile)

    if gate_field is not None:
        if raw.get(gate_field) is not True:
            return None
    else:
        if not any(fname in fmap for fname, _ in ext_fields):
            return None

    resolved: Dict[str, Any] = {}
    for fname, _ in ext_fields:
        val = raw.get(fname)
        if val is None:
            val = _copy_default(ext_defaults[fname])
        elif isinstance(val, list):
            val = list(val)
        resolved[fname] = val

    if extension_name == "ext_tools":
        turns = resolved.get("Tool_Loop_Max_Turns")
        if isinstance(turns, int) and not isinstance(turns, bool):
            resolved["Tool_Loop_Max_Turns"] = max(1, min(10, turns))
        else:
            resolved["Tool_Loop_Max_Turns"] = TOOLS_EXTENSION_DEFAULTS["Tool_Loop_Max_Turns"]
        resolved["Function_Declarations"] = _sanitize_function_declarations(resolved.get("Function_Declarations"))

    return resolved


def ai_profile_ext_compile_instruction(
    profile_doc: Dict[str, Any],
    record_index: int = 0,
    *,
    author_override: Optional[str] = None,
    current_temper: Optional[int] = None,
) -> str:
    """
    Deterministic 5-stage Turn 1 System_Instruction compiler for AI_Profile_v3:
      Stage 1: Core Identity & Directive
      Stage 2: Topic Boundaries (Forbidden_Topics)
      Stage 3: Implicit Character Depth (ext_persona_depth, only if enabled AND non-empty)
      Stage 4: Contextual Knowledge (Contextual_Knowledge with verbatim non-disclosure guard)
      Stage 5: Structured Output Contract (ext_structured_output, LAST, only if enabled AND non-empty)
    """
    core = ai_profiles_resolve_core(profile_doc, record_index)
    stages: List[str] = []

    # Stage 0 — Priority Job Directive Override (only when non-standard Job_Type or Job_Instructions is set)
    resolved_job_type = str(core.get("Job_Type") or "").strip()
    resolved_job_instructions = str(core.get("Job_Instructions") or "").strip()
    has_non_standard_job = bool(resolved_job_type and resolved_job_type.lower() != "standard")
    if has_non_standard_job or resolved_job_instructions:
        job_directive_lines: List[str] = [JOB_OVERRIDE_DIRECTIVE]
        if has_non_standard_job:
            job_directive_lines.append(f"Job Type: {resolved_job_type}")
        if resolved_job_instructions:
            job_directive_lines.append(f"Job Instructions:\n{resolved_job_instructions}")
        stages.append("\n".join(job_directive_lines))

    # Stage 1 — Core Identity & Directive
    stage1_lines: List[str] = []
    if isinstance(author_override, str) and author_override.strip():
        stage1_lines.append(f"AUTHOR DIRECTIVE OVERRIDE:\n{author_override.strip()}")
    name = str(core.get("Name") or "").strip()
    archetype = str(core.get("Archetype") or "").strip()
    persona = str(core.get("Persona") or "").strip()
    base_instruction = str(core.get("System_Instruction") or "").strip()

    header = f"Name: {name}" + (f" ({archetype})" if archetype else "")
    stage1_lines.append(header)
    if persona:
        stage1_lines.append(f"Persona: {persona}")
    if base_instruction:
        stage1_lines.append(base_instruction)
    stages.append("\n".join(stage1_lines))

    # Stage 2 — Topic Boundaries (Forbidden_Topics)
    forbidden = [str(t).strip() for t in (core.get("Forbidden_Topics") or []) if str(t).strip()]
    if forbidden:
        stages.append(f"FORBIDDEN TOPICS: {', '.join(forbidden)}")

    # Stage 3 — Implicit Character Depth (ext_persona_depth)
    depth = ai_profile_ext_resolve(profile_doc, "ext_persona_depth", record_index)
    if depth is not None:
        depth_lines: List[str] = []
        text_fields = (
            ("Backstory_Subtleties_Quirks", "Backstory, Subtleties & Quirks"),
            ("Cognitive_Biases_Blindspots", "Cognitive Biases & Blindspots"),
            ("Speech_Cadence_Lexicon", "Speech Cadence & Lexicon"),
            ("Emotional_Triggers_Escalation", "Emotional Triggers & Escalation"),
            ("Implicit_Lore_Anchors", "Implicit Lore Anchors"),
            ("Relationship_Stance", "Relationship Stance"),
        )
        for key, label in text_fields:
            val = str(depth.get(key) or "").strip()
            if val:
                depth_lines.append(f"- {label}: {val}")

        irritations = [str(x).strip() for x in (depth.get("Irritations") or []) if str(x).strip()]
        pleasures = [str(x).strip() for x in (depth.get("Pleasures") or []) if str(x).strip()]
        if irritations:
            depth_lines.append(f"- Irritations: {', '.join(irritations)}")
        if pleasures:
            depth_lines.append(f"- Pleasures: {', '.join(pleasures)}")

        starting_temper = int(depth.get("Starting_Temper") or 0)
        has_active_depth = bool(depth_lines) or current_temper is not None or starting_temper > 0
        if has_active_depth:
            temper_val = int(current_temper) if current_temper is not None else starting_temper
            temper_val = max(0, min(100, temper_val))
            stability_val = max(1, min(4, int(depth.get("Stability") or 2)))
            depth_lines.append(f"- Temperament: {temper_val}/100 (Stability {stability_val}/4)")
            stages.append(INTERNALIZATION_DIRECTIVE + "\n" + "\n".join(depth_lines))

    # Stage 4 — Contextual Knowledge
    contextual_knowledge = str(core.get("Contextual_Knowledge") or "").strip()
    if contextual_knowledge:
        stages.append(f"{CORE_KNOWLEDGE_GUARD}\n{contextual_knowledge}")

    # Stage 5 — Structured Output Contract (highest recency weight — always LAST)
    structured = ai_profile_ext_resolve(profile_doc, "ext_structured_output", record_index)
    if structured is not None:
        out_inst = str(structured.get("Output_Instruction") or "").strip()
        out_example = str(structured.get("Output_Example") or "").strip()
        struct_parts: List[str] = []
        if out_inst:
            struct_parts.append(f"OUTPUT INSTRUCTION:\n{out_inst}")
        if out_example:
            struct_parts.append(f"OUTPUT EXAMPLE:\n{out_example}")
        if struct_parts:
            stages.append("\n\n".join(struct_parts))

    return "\n\n".join(stages)

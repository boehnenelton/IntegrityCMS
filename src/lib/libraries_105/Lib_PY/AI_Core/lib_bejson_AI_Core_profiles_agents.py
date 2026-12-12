"""
Library:         lib_bejson_AI_Core_profiles_agents.py
Family:          AI_Core
Module Purpose:  Opt-in, boolean-gated subagent delegation contract (ext_subagents) for AI_Profile_v3
                 on BEJSON 105. Atomically attaches subagent orchestration columns (deep-copy staged,
                 non-clobbering partial re-attach) to Core-created profiles via
                 lib_bejson_AI_Core_core_bridge, validates workspace/concurrency/turn bounds
                 permissively, and compiles deterministic subagent dispatch handoff payloads.
Version:         1.0.1
Release_Version: 320
Date:            2026-12-04
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   a87c3e41-2d69-4f8b-b512-9e04c7a3f621

Changelog:
  1.0.1 (2026-12-04) -- Remediated hostile audit findings: atomic deep-copy staging on attach (no
          orphaned columns on error), non-clobbering partial re-attach, and registered subagent
          validator hook with Core profiles.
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
from lib_bejson_AI_Core_models import Resolve_Model_Identifier
from lib_bejson_AI_Core_profile_extensions import ai_profile_ext_compile_instruction
from lib_bejson_AI_Core_profiles import (
    ai_profiles_problems,
    ai_profiles_register_validator_hook,
    ai_profiles_resolve_core,
    ai_profiles_row,
)

VERSION = "1.0.1"
_LOGGER = logging.getLogger("lib_bejson_AI_Core_profiles_agents")

VALID_WORKSPACE_MODES = frozenset({"inherit", "branch", "share"})

SUBAGENT_PROFILE_FIELDS: Tuple[Tuple[str, str], ...] = (
    ("Subagents_Enabled", "boolean"),
    ("Subagent_Role", "string"),
    ("Subagent_Description", "string"),
    ("Workspace_Mode", "string"),
    ("Model_Override", "string"),
    ("Tool_Allowlist", "array"),
    ("Max_Concurrent_Subagents", "integer"),
    ("Max_Turn_Budget", "integer"),
    ("Handoff_Schema", "string"),
)

SUBAGENT_PROFILE_DEFAULTS: Dict[str, Any] = {
    "Subagents_Enabled": False,
    "Subagent_Role": "",
    "Subagent_Description": "",
    "Workspace_Mode": "inherit",
    "Model_Override": "inherit",
    "Tool_Allowlist": [],
    "Max_Concurrent_Subagents": 3,
    "Max_Turn_Budget": 10,
    "Handoff_Schema": "",
}

_SUBAGENT_FIELD_TYPES: Dict[str, str] = dict(SUBAGENT_PROFILE_FIELDS)
_SUBAGENT_NAMES = set(_SUBAGENT_FIELD_TYPES)


def _copy_default(key: str) -> Any:
    val = SUBAGENT_PROFILE_DEFAULTS[key]
    return list(val) if isinstance(val, list) else val


def _agents_fields_problems(profile: Dict[str, Any]) -> List[str]:
    """Subagent-specific type and bound checks (registered as a Core validator hook)."""
    if not isinstance(profile, dict):
        return []
    problems: List[str] = []
    declared: Dict[str, Any] = {}
    for field_entry in profile.get("Fields", []):
        if isinstance(field_entry, dict) and isinstance(field_entry.get("name"), str):
            declared[field_entry["name"]] = field_entry.get("type")

    for name, expected_type in _SUBAGENT_FIELD_TYPES.items():
        if name in declared and declared[name] != expected_type:
            problems.append(f"subagent field {name} must be {expected_type}, is {declared[name]}")

    if problems or not any(n in declared for n in ("Workspace_Mode", "Max_Concurrent_Subagents", "Max_Turn_Budget")):
        return problems

    fmap = core_field_map(profile)
    for r_idx, row in enumerate(profile.get("Values", [])):
        if not isinstance(row, list):
            continue
        if "Workspace_Mode" in fmap and fmap["Workspace_Mode"] < len(row):
            val = row[fmap["Workspace_Mode"]]
            if val is not None and (not isinstance(val, str) or val.strip() not in VALID_WORKSPACE_MODES):
                problems.append(
                    f"record {r_idx}: Workspace_Mode must be one of {sorted(VALID_WORKSPACE_MODES)}, is {val!r}"
                )
        if "Max_Concurrent_Subagents" in fmap and fmap["Max_Concurrent_Subagents"] < len(row):
            val = row[fmap["Max_Concurrent_Subagents"]]
            if val is not None and (isinstance(val, bool) or not isinstance(val, int) or val < 1):
                problems.append(f"record {r_idx}: Max_Concurrent_Subagents must be integer >= 1, is {val!r}")
        if "Max_Turn_Budget" in fmap and fmap["Max_Turn_Budget"] < len(row):
            val = row[fmap["Max_Turn_Budget"]]
            if val is not None and (isinstance(val, bool) or not isinstance(val, int) or not (1 <= val <= 50)):
                problems.append(f"record {r_idx}: Max_Turn_Budget must be integer 1..50, is {val!r}")
    return problems


ai_profiles_register_validator_hook(_agents_fields_problems)


def ai_profile_agents_validate(profile: Dict[str, Any]) -> List[str]:
    """
    Two-tier permissive validator for AI_Profile_v3 + declared subagent columns.
    Returns [] when valid. Extra/unknown fields are tolerated and ignored.
    """
    if not isinstance(profile, dict):
        return ["not a document"]
    problems = [f"core: {p}" for p in core_validate(profile)]
    for cp in ai_profiles_problems(profile):
        if cp not in problems:
            problems.append(cp)
    for ap in _agents_fields_problems(profile):
        if ap not in problems:
            problems.append(ap)
    return problems


def ai_profile_agents_attach(
    profile: Dict[str, Any],
    values: Dict[str, Any],
    record_index: int = 0,
) -> Dict[str, Any]:
    """
    Atomically attach or partially update SUBAGENT_PROFILE_FIELDS on an AI_Profile_v3 document.
    Stages on a deep copy so validation failures never leave orphaned columns or partial writes.
    Preserves existing cell values on partial re-attach for any column already declared.
    """
    pre_problems = ai_profiles_problems(profile)
    if pre_problems:
        raise AIException(
            ERR_AI_PROFILE_INVALID,
            f"cannot attach subagents to invalid core profile: {'; '.join(pre_problems)}",
        )

    rows = profile.get("Values", [])
    if record_index < 0 or record_index >= len(rows):
        raise AIException(ERR_AI_PROFILE_NOT_FOUND, f"record {record_index}")

    if not isinstance(values, dict):
        raise AIException(ERR_AI_PROFILE_INVALID, "subagent values must be a dict")

    unknown = set(values) - _SUBAGENT_NAMES
    if unknown:
        raise AIException(ERR_AI_PROFILE_INVALID, f"unknown subagent fields: {sorted(unknown)}")

    staged = copy.deepcopy(profile)
    fmap = core_field_map(staged)
    newly_defined: set[str] = set()
    for fname, ftype in SUBAGENT_PROFILE_FIELDS:
        if fname not in fmap:
            core_define_field(staged, fname, ftype)
            newly_defined.add(fname)

    record_uuid = staged["Values"][record_index][0]
    for fname, _ in SUBAGENT_PROFILE_FIELDS:
        if fname in values:
            cell_val = values[fname]
        elif fname in newly_defined:
            cell_val = _copy_default(fname)
        else:
            continue  # Preserve existing value on partial re-attach

        if fname == "Model_Override" and isinstance(cell_val, str) and cell_val.strip() and cell_val.strip() != "inherit":
            cell_val = Resolve_Model_Identifier(cell_val)
        try:
            core_write_cell(staged, record_uuid, fname, cell_val)
        except AIException as exc:
            raise AIException(ERR_AI_PROFILE_INVALID, exc.detail) from exc

    post_problems = ai_profile_agents_validate(staged)
    if post_problems:
        raise AIException(ERR_AI_PROFILE_INVALID, "; ".join(post_problems))

    profile["Fields"] = staged["Fields"]
    profile["Values"] = staged["Values"]
    if "_bejson_field_map" in staged:
        profile["_bejson_field_map"] = staged["_bejson_field_map"]
    else:
        profile.pop("_bejson_field_map", None)
    return profile


def ai_profile_agents_is_enabled(profile: Dict[str, Any], record_index: int = 0) -> bool:
    """Return True iff Subagents_Enabled is strictly True on the given record."""
    raw = ai_profiles_row(profile, record_index)
    return raw.get("Subagents_Enabled") is True


def ai_profile_agents_resolve(profile: Dict[str, Any], record_index: int = 0) -> Optional[Dict[str, Any]]:
    """
    Return normalized subagent configuration dict (applying defaults for null cells),
    or None when Subagents_Enabled is not True.
    """
    if not ai_profile_agents_is_enabled(profile, record_index):
        return None

    raw = ai_profiles_row(profile, record_index)
    resolved: Dict[str, Any] = {}
    for fname, _ in SUBAGENT_PROFILE_FIELDS:
        val = raw.get(fname)
        if val is None:
            val = _copy_default(fname)
        elif isinstance(val, list):
            val = list(val)
        resolved[fname] = val

    model_override = str(resolved.get("Model_Override") or "inherit").strip()
    if model_override and model_override != "inherit":
        resolved["Model_Override"] = Resolve_Model_Identifier(model_override)
    else:
        resolved["Model_Override"] = "inherit"

    return resolved


def ai_profile_agents_build_handoff(
    profile: Dict[str, Any],
    task_prompt: str,
    record_index: int = 0,
) -> Dict[str, Any]:
    """
    Build a deterministic subagent dispatch payload combining the compiled Turn 1
    System_Instruction, Tool_Allowlist, Workspace_Mode, Max_Turn_Budget, and Handoff_Schema.
    """
    sub = ai_profile_agents_resolve(profile, record_index)
    if sub is None:
        raise AIException(ERR_AI_PROFILE_INVALID, "Subagents_Enabled is False; cannot build subagent handoff")

    clean_prompt = str(task_prompt or "").strip()
    if not clean_prompt:
        raise AIException(ERR_AI_PROFILE_INVALID, "task_prompt must be a non-empty string")

    core = ai_profiles_resolve_core(profile, record_index)
    compiled_instruction = ai_profile_ext_compile_instruction(profile, record_index)
    effective_model = (
        core["Model_Id"]
        if sub["Model_Override"] == "inherit"
        else sub["Model_Override"]
    )

    return {
        "profile_name": core["Name"],
        "role": sub["Subagent_Role"] or core["Archetype"] or core["Name"],
        "description": sub["Subagent_Description"],
        "system_instruction": compiled_instruction,
        "task_prompt": clean_prompt,
        "workspace_mode": sub["Workspace_Mode"],
        "model": effective_model,
        "tool_allowlist": list(sub["Tool_Allowlist"]),
        "max_concurrent_subagents": int(sub["Max_Concurrent_Subagents"]),
        "max_turn_budget": int(sub["Max_Turn_Budget"]),
        "handoff_schema": sub["Handoff_Schema"],
    }

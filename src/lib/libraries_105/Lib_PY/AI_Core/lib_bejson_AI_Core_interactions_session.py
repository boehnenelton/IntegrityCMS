"""
Library:         lib_bejson_AI_Core_interactions_session.py
Family:          AI_Core
Module Purpose:  Tier 2 Stateful Session Chaining, Attachment Normalizer, and Tool Directory Coordinator for Gemini Interactions API
Architecture:    BEJSON 105 Multi-AI Gateway (Tier 2: Model Features & Gates)
Version:         1.1.1
Release_Version: 320
Date:            2026-12-04
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   7ba628cc-36e5-479f-9d04-7c4f7f5853a6

Changelog:
  1.0.0 (2026-11-26) -- Initial creation. Separates Gemini Interactions session chaining (previous_interaction_id),
                        Turn-1 vs Turn-2+ system_instruction governance, confirmed attachment builders
                        (text/image/document, never inline_data), Tools/ directory discovery, and direct tool
                        system_instruction injection into a dedicated Tier 2 AI_Core module.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

_CURRENT_MODULE_DIR = Path(__file__).resolve().parent
if str(_CURRENT_MODULE_DIR) not in sys.path:
    sys.path.insert(0, str(_CURRENT_MODULE_DIR))

from lib_bejson_AI_Core_core_bridge import core_load_json  # noqa: E402
from lib_bejson_AI_Core_profiles import RECORDS_TYPE_V3  # noqa: E402
from lib_bejson_AI_Core_errors import (  # noqa: E402
    AIException,
    ERR_AI_PROVIDER_ERROR,
)

VERSION = "1.1.1"
_LOGGER_INSTANCE = logging.getLogger("lib_bejson_AI_Core_interactions_session")

_GEMINI_STRIP_SCHEMA_KEYS = frozenset({"additionalProperties", "$schema", "$id", "examples"})


def strip_unsupported_schema_keys(schema_node: Any) -> Any:
    """Recursively strip JSON-Schema keys rejected by Gemini tool declarations."""
    if isinstance(schema_node, dict):
        return {
            key: strip_unsupported_schema_keys(val)
            for key, val in schema_node.items()
            if key not in _GEMINI_STRIP_SCHEMA_KEYS
        }
    if isinstance(schema_node, list):
        return [strip_unsupported_schema_keys(item) for item in schema_node]
    return schema_node


def build_interactions_attachments(raw_attachments: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """
    Convert attachment dictionaries into confirmed /v1beta/interactions input blocks:
      - text/code -> {"type": "text", "text": "..."} (no base64)
      - image/*   -> {"type": "image", "data": "<base64>", "mime_type": "..."}
      - pdf/other -> {"type": "document", "data": "<base64>", "mime_type": "..."}
    Never emits 'inline_data'.
    """
    formatted_blocks: List[Dict[str, Any]] = []
    if not raw_attachments or not isinstance(raw_attachments, list):
        return formatted_blocks

    for attachment_entry in raw_attachments:
        if not isinstance(attachment_entry, dict):
            continue
        block_type = str(attachment_entry.get("type", "")).lower().strip()
        if block_type in ("text", "image", "document"):
            if block_type == "text" and attachment_entry.get("text"):
                formatted_blocks.append({"type": "text", "text": str(attachment_entry["text"])})
            elif block_type in ("image", "document") and attachment_entry.get("data"):
                formatted_blocks.append({
                    "type": block_type,
                    "data": str(attachment_entry["data"]),
                    "mime_type": str(attachment_entry.get("mime_type") or attachment_entry.get("mimeType") or "application/octet-stream"),
                })
            continue

        filename = str(attachment_entry.get("filename") or attachment_entry.get("name") or "file").strip()
        mime_type = str(attachment_entry.get("mime_type") or attachment_entry.get("mimeType") or "").lower().strip()
        text_content = attachment_entry.get("content")
        b64_data = attachment_entry.get("data")

        if isinstance(text_content, str) and text_content:
            formatted_blocks.append({
                "type": "text",
                "text": f"[Attached file: {filename}]\n{text_content}",
            })
        elif isinstance(b64_data, str) and b64_data:
            if mime_type.startswith("image/"):
                formatted_blocks.append({
                    "type": "image",
                    "data": b64_data,
                    "mime_type": mime_type,
                })
            else:
                formatted_blocks.append({
                    "type": "document",
                    "data": b64_data,
                    "mime_type": mime_type or "application/pdf",
                })
    return formatted_blocks


class InteractionsSessionCoordinator:
    """
    Tier 2 Coordinator managing server-side Gemini Interactions session graphs,
    Tools/ folder discovery, direct tool system-instruction injection, and
    Turn-1 vs Turn-2+ payload assembly.
    """

    def __init__(self, tools_directory_path: Optional[Path] = None) -> None:
        self.tools_directory_path: Optional[Path] = Path(tools_directory_path) if tools_directory_path else None
        self._session_interaction_ids: Dict[str, str] = {}
        self._session_turn_counts: Dict[str, int] = {}
        self._session_models: Dict[str, str] = {}
        self._tools_catalog: Dict[str, Dict[str, Any]] = {}
        self._enabled_tool_names: set[str] = set()
        if self.tools_directory_path is not None:
            self.reload_tools()

    def reload_tools(self, tools_directory_path: Optional[Path] = None) -> List[Dict[str, Any]]:
        """Scan Tools/ folder for subdirectories containing tool_def.json and optional system_instruction.md."""
        if tools_directory_path is not None:
            self.tools_directory_path = Path(tools_directory_path)
        self._tools_catalog.clear()

        target_dir = self.tools_directory_path
        if target_dir is None or not target_dir.exists() or not target_dir.is_dir():
            return []

        for entry_dir in sorted(target_dir.iterdir(), key=lambda p: p.name.lower()):
            if not entry_dir.is_dir() or entry_dir.name.startswith("."):
                continue
            def_file = entry_dir / "tool_def.json"
            if not def_file.is_file():
                continue
            loaded_def = core_load_json(def_file)
            if not isinstance(loaded_def, dict):
                _LOGGER_INSTANCE.warning("Skipping invalid tool_def.json in %s", entry_dir.name)
                continue
            tool_name = str(loaded_def.get("name") or entry_dir.name).strip()
            if not tool_name or tool_name == "google_search":
                continue

            raw_params = loaded_def.get("parameters") or {"type": "object", "properties": {}}
            clean_params = strip_unsupported_schema_keys(raw_params)

            sys_inst_text = ""
            si_file = entry_dir / "system_instruction.md"
            if si_file.is_file():
                try:
                    sys_inst_text = si_file.read_text(encoding="utf-8", errors="replace").strip()
                except OSError as exc:
                    _LOGGER_INSTANCE.warning("Could not read system_instruction.md for %s: %s", tool_name, exc)

            self._tools_catalog[tool_name] = {
                "name": tool_name,
                "description": str(loaded_def.get("description", "")).strip(),
                "parameters": clean_params,
                "has_system_instruction": bool(sys_inst_text),
                "system_instruction": sys_inst_text,
                "enabled": tool_name in self._enabled_tool_names,
                "folder": entry_dir.name,
            }
        return self.list_tools()

    def list_tools(self) -> List[Dict[str, Any]]:
        """Return public catalog of discovered tools (without dumping full system_instruction unless requested)."""
        result: List[Dict[str, Any]] = []
        for name in sorted(self._tools_catalog.keys()):
            item = self._tools_catalog[name]
            result.append({
                "name": item["name"],
                "description": item["description"],
                "parameters": item["parameters"],
                "has_system_instruction": item["has_system_instruction"],
                "enabled": name in self._enabled_tool_names,
                "folder": item["folder"],
            })
        return result

    def get_tool(self, tool_name: str) -> Optional[Dict[str, Any]]:
        """Retrieve full tool entry including system_instruction by name."""
        return self._tools_catalog.get(tool_name.strip())

    def set_tool_enabled(self, tool_name: str, enabled: bool) -> bool:
        """Enable or disable a discovered tool for autonomous function-call loops."""
        clean_name = tool_name.strip()
        if clean_name not in self._tools_catalog:
            return False
        if enabled:
            self._enabled_tool_names.add(clean_name)
        else:
            self._enabled_tool_names.discard(clean_name)
        self._tools_catalog[clean_name]["enabled"] = bool(enabled)
        return True

    def build_flat_tool_declarations(self, explicit_tool_names: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        """Build flat Interactions API tool declarations ([{"type": "function", "name": ..., ...}])."""
        selected_names = (
            [n.strip() for n in explicit_tool_names if n and n.strip() in self._tools_catalog]
            if explicit_tool_names is not None
            else sorted(self._enabled_tool_names)
        )
        declarations: List[Dict[str, Any]] = []
        for name in selected_names:
            tool = self._tools_catalog.get(name)
            if not tool:
                continue
            declarations.append({
                "type": "function",
                "name": tool["name"],
                "description": tool["description"],
                "parameters": tool["parameters"],
            })
        return declarations

    def get_session_interaction_id(self, session_id: str = "default") -> Optional[str]:
        """Return the last recorded interaction_id for session_id, if any."""
        return self._session_interaction_ids.get(session_id)

    def record_turn(self, session_id: str, interaction_id: Optional[str], model: Optional[str] = None) -> None:
        """Update session state with the newly returned interaction_id and model."""
        if interaction_id and str(interaction_id).strip():
            self._session_interaction_ids[session_id] = str(interaction_id).strip()
            self._session_turn_counts[session_id] = self._session_turn_counts.get(session_id, 0) + 1
            if model and str(model).strip():
                self._session_models[session_id] = str(model).strip()

    def clear_session(self, session_id: Optional[str] = None) -> None:
        """Clear stored interaction_id for a session (or all sessions if None)."""
        if session_id is None:
            self._session_interaction_ids.clear()
            self._session_turn_counts.clear()
            self._session_models.clear()
        else:
            self._session_interaction_ids.pop(session_id, None)
            self._session_turn_counts.pop(session_id, None)
            self._session_models.pop(session_id, None)

    def prepare_request_payload(
        self,
        base_payload: Dict[str, Any],
        session_id: str = "default",
        active_tool_name: Optional[str] = None,
        attachments: Optional[List[Dict[str, Any]]] = None,
        force_new_turn: bool = False,
    ) -> Dict[str, Any]:
        """
        Enrich an inbound request payload with Interactions API session chaining,
        direct tool system_instruction injection, and normalized attachment inputs.
        """
        prepared = dict(base_payload)
        session_model = self._session_models.get(session_id)
        requested_model = str(base_payload.get("model") or "").strip()
        if session_model and requested_model and session_model != requested_model:
            prev_id = None
        else:
            prev_id = None if force_new_turn else self.get_session_interaction_id(session_id)
        candidate_doc = prepared.get("active_profile_doc") or prepared.get("active_profile")
        is_v3_doc = (
            isinstance(candidate_doc, dict)
            and candidate_doc.get("Format") == "BEJSON"
            and candidate_doc.get("Records_Type") == [RECORDS_TYPE_V3]
        )

        if is_v3_doc:
            from lib_bejson_AI_Core_profile_extensions import (
                ai_profile_ext_compile_instruction,
                ai_profile_ext_resolve,
            )
            from lib_bejson_AI_Core_profiles import ai_profiles_resolve_core

            ext_inter = ai_profile_ext_resolve(candidate_doc, "ext_interactions")
            if ext_inter is not None:
                if ext_inter.get("Session_Chaining_Enabled") is False:
                    prev_id = None
                if ext_inter.get("Background_Execution") is True:
                    prepared["background"] = True

            core_cfg = ai_profiles_resolve_core(candidate_doc)
            prepared.setdefault("temperature", core_cfg["Temperature"])
            prepared.setdefault("top_p", core_cfg["Top_P"])
            prepared.setdefault("top_k", core_cfg["Top_K"])
            prepared.setdefault("max_output_tokens", core_cfg["Max_Response_Tokens"])
            if core_cfg["Stop_Sequences"]:
                prepared.setdefault("stop_sequences", list(core_cfg["Stop_Sequences"]))
            prepared.setdefault("thinking_supported", core_cfg["Thinking_Supported"])
            prepared.setdefault("thinking_level", core_cfg["Thinking_Level"])
            prepared.setdefault("include_thoughts", core_cfg["Include_Thoughts"])
            prepared.setdefault("structured_thoughts_enabled", core_cfg["Structured_Thoughts_Enabled"])
            if prepared.get("include_generation_config") is not False:
                prepared["include_generation_config"] = True

            ext_tools = ai_profile_ext_resolve(candidate_doc, "ext_tools")
            if ext_tools is not None:
                if ext_tools.get("Code_Execution_Enabled") is True:
                    prepared["code_execution"] = True
                if not active_tool_name:
                    existing_tools = list(prepared.get("tools") or [])
                    existing_names = {tool_item.get("name") for tool_item in existing_tools if isinstance(tool_item, dict)}
                    for decl in (ext_tools.get("Function_Declarations") or []):
                        if decl.get("name") not in existing_names:
                            existing_tools.append(decl)
                            existing_names.add(decl.get("name"))
                    for tool_name, tool_meta in self._tools_catalog.items():
                        if tool_name not in existing_names:
                            existing_tools.append({
                                "type": "function",
                                "name": tool_name,
                                "description": tool_meta.get("description", ""),
                                "parameters": tool_meta.get("parameters", {"type": "object", "properties": {}}),
                            })
                            existing_names.add(tool_name)
                    if existing_tools:
                        prepared["tools"] = existing_tools

            ext_safety = ai_profile_ext_resolve(candidate_doc, "ext_safety")
            if ext_safety is not None and ext_safety.get("Safety_Settings"):
                prepared.setdefault("safety_settings", list(ext_safety["Safety_Settings"]))

        if prev_id:
            prepared["previous_interaction_id"] = prev_id
        elif is_v3_doc and not str(prepared.get("system_instruction") or "").strip():
            prepared["system_instruction"] = ai_profile_ext_compile_instruction(
                candidate_doc,
                author_override=prepared.get("author_override"),
                current_temper=prepared.get("current_temper"),
            )

        # Direct tool activation (callToolDirect pattern: injects tool's system_instruction.md)
        if active_tool_name:
            tool_entry = self.get_tool(active_tool_name)
            if tool_entry and tool_entry.get("system_instruction"):
                existing_si = str(prepared.get("system_instruction") or "").strip()
                tool_si = str(tool_entry["system_instruction"]).strip()
                prepared["system_instruction"] = (
                    f"{tool_si}\n\n{existing_si}".strip() if existing_si else tool_si
                )
                # Direct tool injection starts a fresh unchained turn so system_instruction is applied
                prepared.pop("previous_interaction_id", None)

        # Build structured inputs list if attachments are present
        att_blocks = build_interactions_attachments(attachments)
        if att_blocks:
            prompt_text = str(prepared.get("prompt") or "").strip()
            inputs_list = list(att_blocks)
            if prompt_text:
                inputs_list.append({"type": "text", "text": prompt_text})
            prepared["inputs"] = inputs_list

        # Attach enabled flat tool declarations if no direct tool override is active
        if not active_tool_name and "tools" not in prepared:
            flat_tools = self.build_flat_tool_declarations()
            if flat_tools:
                prepared["tools"] = flat_tools

        return prepared

    def register_into_tooling_system(
        self,
        tooling_system: Any,
        tool_executor_factory: Optional[Callable[[Dict[str, Any]], Callable[..., Any]]] = None,
    ) -> int:
        """Register all discovered tools into an InteractionsToolingSystem instance."""
        count = 0
        for name, tool_entry in self._tools_catalog.items():
            declaration = {
                "type": "function",
                "name": tool_entry["name"],
                "description": tool_entry["description"],
                "parameters": tool_entry["parameters"],
            }
            handler = tool_executor_factory(tool_entry) if tool_executor_factory else None
            tooling_system.register_tool(declaration, handler)
            count += 1
        return count

    # Name_Case Method Bindings
    Reload_Tools = reload_tools
    List_Tools = list_tools
    Get_Tool = get_tool
    Set_Tool_Enabled = set_tool_enabled
    Build_Flat_Tool_Declarations = build_flat_tool_declarations
    Get_Session_Interaction_ID = get_session_interaction_id
    Record_Turn = record_turn
    Clear_Session = clear_session
    Prepare_Request_Payload = prepare_request_payload


# Canonical Name_Case Alias
Interactions_Session_Coordinator = InteractionsSessionCoordinator

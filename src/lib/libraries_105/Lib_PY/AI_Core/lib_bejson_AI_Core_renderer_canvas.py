"""
Library:         lib_bejson_AI_Core_renderer_canvas.py
Family:          AI_Core
Module Purpose:  Tier 2 Config-Gated Web Preview Canvas Renderer & Client Tool Command Parser
Architecture:    BEJSON 105 Multi-AI Gateway (Tier 2: Model Features & Gates)
Version:         1.0.0
Release_Version: 320
Date:            2026-12-16
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   f48b2d17-3c9e-4b65-a2a1-7e5c914d803b

Changelog:
  1.0.0 (2026-12-16) -- Ported 104 AI Web Preview Canvas renderer (:::tool:render_canvas / :::tool:clear_canvas / :::tool:notify_user) into AI_Core as config-gated BaseRenderer.
"""
from __future__ import annotations

import json
import logging
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

_CURRENT_MODULE_DIR = Path(__file__).resolve().parent
if str(_CURRENT_MODULE_DIR) not in sys.path:
    sys.path.insert(0, str(_CURRENT_MODULE_DIR))

from lib_bejson_AI_Core_renderer_base import BaseRenderer  # noqa: E402
from lib_bejson_AI_Core_tooling_registry import AIGlobalConfigManager  # noqa: E402

VERSION = "1.0.0"

_LOGGER_INSTANCE = logging.getLogger("lib_bejson_AI_Core_renderer_canvas")

CANVAS_WEB_RENDERER_INSTRUCTION = (
    "GLOBAL CLIENT TOOLS & COMMANDS:\n"
    "The client has a global command parser and a Web Preview Canvas screen.\n"
    "To render web interfaces, HTML prototypes, diagrams, or components to the user's Web Preview Canvas, output:\n"
    ":::tool:render_canvas\n"
    "{\n"
    '  "html": "<!DOCTYPE html><html>...</html>"\n'
    "}\n"
    ":::\n"
    "Additional client commands:\n"
    "- :::tool:clear_canvas {}::: (resets preview canvas)\n"
    '- :::tool:notify_user {"message": "...", "type": "ok"}:::\n'
    "The client parses these commands globally, logs them in the Tools tab, and renders output on the Web Preview Canvas."
)

_CANVAS_TOOL_BLOCK_PATTERN = re.compile(
    r":::tool:(render_canvas|clear_canvas|notify_user)\b([\s\S]*?):::",
    re.IGNORECASE,
)


def _decode_canvas_command_payload(raw_command_body: str) -> Dict[str, Any]:
    """Decode JSON command arguments or fall back to raw HTML string when unescaped."""
    trimmed_command_body = str(raw_command_body or "").strip()
    if not trimmed_command_body:
        return {}
    try:
        parsed_json_payload = json.loads(trimmed_command_body)
        if isinstance(parsed_json_payload, dict):
            return parsed_json_payload
    except Exception:
        pass
    if trimmed_command_body.startswith("<"):
        return {"html": trimmed_command_body}
    return {"raw": trimmed_command_body}


def parse_canvas_tool_commands(
    response_text_content: str,
    tool_calls_records: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Parse :::tool:render_canvas, :::tool:clear_canvas, and :::tool:notify_user blocks
    from model output text and optional function tool_calls records.
    """
    parsed_commands_list: List[Dict[str, Any]] = []
    canvas_notifications_list: List[Dict[str, Any]] = []
    latest_canvas_html: Optional[str] = None
    latest_canvas_action: Optional[str] = None
    latest_canvas_title: Optional[str] = None

    source_text_str = str(response_text_content or "")
    for matched_command in _CANVAS_TOOL_BLOCK_PATTERN.finditer(source_text_str):
        command_name_token = matched_command.group(1).lower().strip()
        command_payload_dict = _decode_canvas_command_payload(matched_command.group(2))
        command_entry: Dict[str, Any] = {
            "action": command_name_token,
            "args": command_payload_dict,
            "source": "text_block",
        }
        parsed_commands_list.append(command_entry)

        if command_name_token == "render_canvas":
            candidate_html_str = str(
                command_payload_dict.get("html")
                or command_payload_dict.get("content")
                or ""
            )
            latest_canvas_html = candidate_html_str
            latest_canvas_action = "render_canvas"
            if command_payload_dict.get("title"):
                latest_canvas_title = str(command_payload_dict.get("title"))
        elif command_name_token == "clear_canvas":
            latest_canvas_html = ""
            latest_canvas_action = "clear_canvas"
            latest_canvas_title = None
        elif command_name_token == "notify_user":
            canvas_notifications_list.append({
                "message": str(command_payload_dict.get("message") or ""),
                "type": str(command_payload_dict.get("type") or "ok"),
            })

    if isinstance(tool_calls_records, list):
        for tool_call_entry in tool_calls_records:
            if not isinstance(tool_call_entry, dict):
                continue
            tool_name_token = str(tool_call_entry.get("name") or "").lower().strip()
            if tool_name_token not in ("render_canvas", "clear_canvas", "notify_user"):
                continue
            raw_tool_args = tool_call_entry.get("arguments") or {}
            if isinstance(raw_tool_args, str):
                raw_tool_args = _decode_canvas_command_payload(raw_tool_args)
            if not isinstance(raw_tool_args, dict):
                raw_tool_args = {}
            parsed_commands_list.append({
                "action": tool_name_token,
                "args": raw_tool_args,
                "source": "function_call",
            })
            if tool_name_token == "render_canvas":
                latest_canvas_html = str(
                    raw_tool_args.get("html")
                    or raw_tool_args.get("content")
                    or ""
                )
                latest_canvas_action = "render_canvas"
                if raw_tool_args.get("title"):
                    latest_canvas_title = str(raw_tool_args.get("title"))
            elif tool_name_token == "clear_canvas":
                latest_canvas_html = ""
                latest_canvas_action = "clear_canvas"
                latest_canvas_title = None
            elif tool_name_token == "notify_user":
                canvas_notifications_list.append({
                    "message": str(raw_tool_args.get("message") or ""),
                    "type": str(raw_tool_args.get("type") or "ok"),
                })

    return {
        "canvas_commands": parsed_commands_list,
        "canvas_html": latest_canvas_html,
        "canvas_action": latest_canvas_action,
        "canvas_title": latest_canvas_title,
        "canvas_notifications": canvas_notifications_list,
    }


def strip_canvas_tool_blocks(response_text_content: str) -> str:
    """Remove :::tool:render_canvas / clear_canvas / notify_user blocks from prose text."""
    cleaned_prose = _CANVAS_TOOL_BLOCK_PATTERN.sub("", str(response_text_content or ""))
    return re.sub(r"\n{3,}", "\n\n", cleaned_prose).strip()


def build_canvas_tool_declarations() -> List[Dict[str, Any]]:
    """Return Gemini Interactions function tool declarations for render_canvas and clear_canvas."""
    return [
        {
            "type": "function",
            "name": "render_canvas",
            "description": "Render an HTML interface, prototype, diagram, or component into the client's Web Preview Canvas tab.",
            "parameters": {
                "type": "object",
                "properties": {
                    "html": {
                        "type": "string",
                        "description": "Complete self-contained HTML5 document or fragment to render in the Web Preview Canvas.",
                    },
                    "title": {
                        "type": "string",
                        "description": "Optional short title for the rendered canvas preview.",
                    },
                },
                "required": ["html"],
            },
        },
        {
            "type": "function",
            "name": "clear_canvas",
            "description": "Clear and reset the client's Web Preview Canvas tab.",
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    ]


def register_canvas_tools(tooling_system_instance: Any) -> None:
    """Register render_canvas and clear_canvas handlers on an InteractionsToolingSystem."""
    def _handle_render_canvas(**tool_kwargs: Any) -> Dict[str, Any]:
        html_payload = str(tool_kwargs.get("html") or tool_kwargs.get("content") or "")
        return {
            "status": "success",
            "action": "render_canvas",
            "bytes": len(html_payload),
            "terminal": True,
        }

    def _handle_clear_canvas(**_tool_kwargs: Any) -> Dict[str, Any]:
        return {
            "status": "success",
            "action": "clear_canvas",
        }

    for tool_declaration in build_canvas_tool_declarations():
        tool_name_key = tool_declaration["name"]
        tool_handler = _handle_render_canvas if tool_name_key == "render_canvas" else _handle_clear_canvas
        tooling_system_instance.register_tool(tool_declaration, tool_handler)


def get_canvas_instruction_if_enabled(
    config_manager_instance: Optional[AIGlobalConfigManager] = None,
) -> str:
    """Return CANVAS_WEB_RENDERER_INSTRUCTION when canvas_web_renderer_enabled is True, else ''."""
    active_config_manager = config_manager_instance or AIGlobalConfigManager()
    if active_config_manager.is_canvas_web_renderer_enabled():
        return CANVAS_WEB_RENDERER_INSTRUCTION
    return ""


class CanvasWebRenderer(BaseRenderer):
    """
    Tier 2 Config-Gated Web Preview Canvas Renderer.
    Extracts :::tool:render_canvas / :::tool:clear_canvas / :::tool:notify_user commands
    and enriches the outbound response envelope with canvas_html, canvas_action,
    canvas_commands, canvas_title, and canvas_notifications.
    """

    renderer_name: str = "canvas_web_renderer"
    output_format: str = "html"

    def __init__(
        self,
        config_manager_instance: Optional[AIGlobalConfigManager] = None,
    ) -> None:
        self.config_manager: Optional[AIGlobalConfigManager] = config_manager_instance

    def is_enabled(self) -> bool:
        """Check whether canvas_web_renderer_enabled is active in AIGlobalConfigManager."""
        if self.config_manager is None:
            return True
        return self.config_manager.is_canvas_web_renderer_enabled()

    def render(
        self,
        cleaned_response_envelope_dict: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Parse canvas commands when enabled and attach canvas metadata to the envelope."""
        output_envelope_dict = dict(cleaned_response_envelope_dict)
        if not self.is_enabled():
            return output_envelope_dict

        parsed_canvas_state = parse_canvas_tool_commands(
            str(output_envelope_dict.get("text", "") or ""),
            output_envelope_dict.get("tool_calls") if isinstance(output_envelope_dict.get("tool_calls"), list) else None,
        )
        if parsed_canvas_state["canvas_commands"]:
            output_envelope_dict["canvas_commands"] = parsed_canvas_state["canvas_commands"]
            output_envelope_dict["canvas_action"] = parsed_canvas_state["canvas_action"]
            output_envelope_dict["canvas_html"] = parsed_canvas_state["canvas_html"]
            if parsed_canvas_state["canvas_title"]:
                output_envelope_dict["canvas_title"] = parsed_canvas_state["canvas_title"]
            if parsed_canvas_state["canvas_notifications"]:
                output_envelope_dict["canvas_notifications"] = parsed_canvas_state["canvas_notifications"]
            _LOGGER_INSTANCE.debug(
                "CanvasWebRenderer extracted %d command(s); action=%s",
                len(parsed_canvas_state["canvas_commands"]),
                parsed_canvas_state["canvas_action"],
            )
        return output_envelope_dict


# Canonical Name_Case Alias
Canvas_Web_Renderer = CanvasWebRenderer

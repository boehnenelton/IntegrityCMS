"""
Library:         lib_bejson_AI_Core_canvas_preview.py
Family:          AI_Core
Module Purpose:  Tier 2 Web Preview Canvas context injector and outbound command/block extractor.
                 When canvas_preview_enabled is True in ai_global_config.105a.bejson (or per-request),
                 injects the Web Preview Canvas usage protocol into the AI system context and parses
                 <canvas_preview title="...">...</canvas_preview>, <canvas_clear />,
                 :::tool:render_canvas / :::tool:clear_canvas directives, and HTML/SVG code blocks.
Architecture:    BEJSON 105 Multi-AI Gateway (Tier 2: Model Features & Gates)
Version:         1.1.0
Release_Version: 320
Date:            2026-12-17
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   7c4e91a2-5b83-4f16-a209-3d8f1c6e4b77
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

VERSION = "1.1.0"
_LOGGER = logging.getLogger("lib_bejson_AI_Core_canvas_preview")

CANVAS_PREVIEW_CONFIG_KEY = "canvas_preview_enabled"
CANVAS_CONTEXT_MARKER = "WEB PREVIEW CANVAS (LIVE PREVIEW)"

_CANVAS_TAG_RE = re.compile(
    r"<canvas_preview(?:\s+[^>]*)?>([\s\S]*?)</canvas_preview>",
    re.IGNORECASE,
)
_CANVAS_ATTR_TITLE_RE = re.compile(
    r"""(?:title|filename)\s*=\s*(?:"([^"]*)"|'([^']*)')""",
    re.IGNORECASE,
)
_CANVAS_CLEAR_TAG_RE = re.compile(
    r"<canvas_clear\s*/\s*>|<canvas_clear\s*>\s*</canvas_clear>",
    re.IGNORECASE,
)
_TOOL_DIRECTIVE_RE = re.compile(
    r":::tool:(render_canvas|clear_canvas)\s*(\{[\s\S]*?\})\s*:::",
    re.IGNORECASE,
)
_FENCED_WEB_BLOCK_RE = re.compile(
    r"```(html|htm|svg)\s*\n([\s\S]*?)```",
    re.IGNORECASE,
)
_INNER_FENCE_RE = re.compile(
    r"^\s*```(?:html|htm|svg)?\s*\n([\s\S]*?)\n?\s*```\s*$",
    re.IGNORECASE,
)


def build_canvas_preview_context(include_fenced_hint: bool = True) -> str:
    """Build the system-context instructions teaching the AI how to wrap HTML files for the Web Preview Canvas."""
    lines = [
        f"{CANVAS_CONTEXT_MARKER}:",
        "The user's client has an interactive, sandboxed Web Preview Canvas tab enabled.",
        "When the user asks for an HTML file, web page, UI prototype, interactive widget, chart, SVG diagram, or live visual preview, "
        "wrap the complete self-contained HTML/CSS/JS/SVG document in <canvas_preview> tags (no JSON escaping required):",
        '<canvas_preview title="Short Preview Title">',
        "<!DOCTYPE html>",
        '<html><head><meta charset="utf-8"><style>/* inline CSS */</style></head><body><!-- content --><script>/* inline JS */</script></body></html>',
        "</canvas_preview>",
        "To clear or reset the canvas, emit <canvas_clear />.",
        "Rules for canvas output:",
        "- Put raw, valid HTML/CSS/JS/SVG directly inside <canvas_preview>...</canvas_preview> without wrapping it in markdown code fences.",
        "- Keep HTML self-contained (inline <style> and <script>; avoid external CDN dependencies when possible).",
        "- Legacy :::tool:render_canvas {\"title\": \"...\", \"html\": \"...\"}::: and :::tool:clear_canvas {}::: directives are also supported.",
    ]
    if include_fenced_hint:
        lines.append(
            "- Standard fenced ```html or ```svg code blocks outside <canvas_preview> can also be sent to the canvas on demand by the user."
        )
    return "\n".join(lines)


def is_canvas_preview_enabled(
    request_payload: Optional[Dict[str, Any]] = None,
    config_manager: Optional[Any] = None,
) -> bool:
    """Resolve whether Canvas Live Preview is enabled via per-request override or global config."""
    if isinstance(request_payload, dict) and CANVAS_PREVIEW_CONFIG_KEY in request_payload:
        override = request_payload.get(CANVAS_PREVIEW_CONFIG_KEY)
        if override is not None:
            return bool(override)
    if config_manager is not None:
        getter = getattr(config_manager, "is_canvas_preview_enabled", None)
        if callable(getter):
            return bool(getter())
        get_setting = getattr(config_manager, "get_setting", None)
        if callable(get_setting):
            return bool(get_setting(CANVAS_PREVIEW_CONFIG_KEY, False))
    return False


def inject_canvas_preview_context(
    request_payload: Dict[str, Any],
    config_manager: Optional[Any] = None,
    force: Optional[bool] = None,
) -> Dict[str, Any]:
    """
    Idempotently inject Web Preview Canvas instructions into request_payload['system_instruction']
    when canvas_preview_enabled is active. Returns a shallow copy of request_payload.
    """
    out = dict(request_payload)
    enabled = bool(force) if force is not None else is_canvas_preview_enabled(out, config_manager)
    out["_canvas_preview_enabled"] = enabled
    if not enabled:
        return out

    existing_sys = str(out.get("system_instruction", "") or "").strip()
    if CANVAS_CONTEXT_MARKER not in existing_sys:
        canvas_block = build_canvas_preview_context()
        out["system_instruction"] = (
            f"{existing_sys}\n\n{canvas_block}".strip() if existing_sys else canvas_block
        )
    return out


def _strip_accidental_fence(content: str) -> str:
    """Unwrap a markdown code fence if the model nested one inside <canvas_preview>."""
    stripped = content.strip()
    fence_match = _INNER_FENCE_RE.match(stripped)
    if fence_match:
        return fence_match.group(1).strip()
    return stripped


def _parse_canvas_args(raw_json: str) -> Dict[str, Any]:
    """Parse JSON arguments from a legacy :::tool:render_canvas::: directive with fallback."""
    try:
        parsed = json.loads(raw_json)
        if isinstance(parsed, dict):
            return parsed
    except (json.JSONDecodeError, TypeError) as exc:
        _LOGGER.debug("Canvas directive JSON parse fallback triggered: %s", exc)

    html_match = re.search(
        r'"(?:html|content)"\s*:\s*"([\s\S]*)"\s*(?:,\s*"title"|\})',
        raw_json,
    )
    title_match = re.search(r'"title"\s*:\s*"([^"]*)"', raw_json)
    out: Dict[str, Any] = {}
    if title_match:
        out["title"] = title_match.group(1)
    if html_match:
        raw_html = html_match.group(1)
        out["html"] = (
            raw_html.replace('\\"', '"')
            .replace("\\n", "\n")
            .replace("\\t", "\t")
            .replace("\\\\", "\\")
        )
    return out


def strip_canvas_directives(text: str) -> str:
    """Remove <canvas_preview>, <canvas_clear>, and :::tool:(render|clear)_canvas::: blocks from prose."""
    cleaned = _CANVAS_TAG_RE.sub("", str(text or ""))
    cleaned = _CANVAS_CLEAR_TAG_RE.sub("", cleaned)
    cleaned = _TOOL_DIRECTIVE_RE.sub("", cleaned)
    return cleaned.strip()


def extract_canvas_preview_payload(text: str, enabled: bool = True) -> Dict[str, Any]:
    """
    Extract <canvas_preview>, <canvas_clear />, :::tool:render_canvas / :::tool:clear_canvas
    commands, and fenced HTML/SVG blocks from an AI response string in document order.
    """
    raw_text = str(text or "")
    if not enabled:
        return {
            "enabled": False,
            "action": "none",
            "html": "",
            "title": "",
            "bytes": 0,
            "commands": [],
            "code_blocks": [],
            "clean_text": raw_text,
        }

    ordered_events: List[Tuple[int, Dict[str, Any]]] = []

    # 1. Primary XML wrapper: <canvas_preview title="...">...</canvas_preview>
    for match in _CANVAS_TAG_RE.finditer(raw_text):
        open_tag = raw_text[match.start():raw_text.find(">", match.start()) + 1]
        title_str = ""
        t_match = _CANVAS_ATTR_TITLE_RE.search(open_tag)
        if t_match:
            title_str = (t_match.group(1) or t_match.group(2) or "").strip()
        html_str = _strip_accidental_fence(match.group(1))
        ordered_events.append((
            match.start(),
            {
                "tool": "render_canvas",
                "syntax": "canvas_preview_tag",
                "title": title_str,
                "html": html_str,
                "bytes": len(html_str.encode("utf-8")),
            },
        ))

    # 2. Primary XML clear tag: <canvas_clear />
    for match in _CANVAS_CLEAR_TAG_RE.finditer(raw_text):
        ordered_events.append((
            match.start(),
            {
                "tool": "clear_canvas",
                "syntax": "canvas_clear_tag",
                "title": "",
                "html": "",
                "bytes": 0,
            },
        ))

    # 3. Legacy CLI_AI directives: :::tool:render_canvas {...}::: / :::tool:clear_canvas {}:::
    for match in _TOOL_DIRECTIVE_RE.finditer(raw_text):
        tool_name = match.group(1).lower().strip()
        args = _parse_canvas_args(match.group(2))
        if tool_name == "render_canvas":
            html_str = str(args.get("html") or args.get("content") or "")
            title_str = str(args.get("title") or "").strip()
            ordered_events.append((
                match.start(),
                {
                    "tool": "render_canvas",
                    "syntax": "tool_directive",
                    "title": title_str,
                    "html": html_str,
                    "bytes": len(html_str.encode("utf-8")),
                },
            ))
        elif tool_name == "clear_canvas":
            ordered_events.append((
                match.start(),
                {
                    "tool": "clear_canvas",
                    "syntax": "tool_directive",
                    "title": "",
                    "html": "",
                    "bytes": 0,
                },
            ))

    ordered_events.sort(key=lambda item: item[0])
    commands: List[Dict[str, Any]] = [ev for _, ev in ordered_events]

    latest_action = "none"
    latest_html = ""
    latest_title = ""
    for cmd in commands:
        if cmd["tool"] == "render_canvas":
            latest_action = "render"
            latest_html = cmd["html"]
            latest_title = cmd["title"]
        elif cmd["tool"] == "clear_canvas":
            latest_action = "clear"
            latest_html = ""
            latest_title = ""

    clean_text = strip_canvas_directives(raw_text)

    # Extract fenced HTML/SVG blocks outside of <canvas_preview> directives
    code_blocks: List[Dict[str, Any]] = []
    for match in _FENCED_WEB_BLOCK_RE.finditer(clean_text):
        lang = match.group(1).lower().strip()
        code = match.group(2).strip()
        if code:
            code_blocks.append({
                "language": lang,
                "html": code,
                "bytes": len(code.encode("utf-8")),
            })

    return {
        "enabled": True,
        "action": latest_action,
        "html": latest_html,
        "title": latest_title,
        "bytes": len(latest_html.encode("utf-8")) if latest_html else 0,
        "commands": commands,
        "code_blocks": code_blocks,
        "clean_text": clean_text,
    }


# Name_Case Aliases
Build_Canvas_Preview_Context = build_canvas_preview_context
Is_Canvas_Preview_Enabled = is_canvas_preview_enabled
Inject_Canvas_Preview_Context = inject_canvas_preview_context
Extract_Canvas_Preview_Payload = extract_canvas_preview_payload
Strip_Canvas_Directives = strip_canvas_directives

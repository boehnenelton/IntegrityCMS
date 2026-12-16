"""
Unit tests for config-gated CanvasWebRenderer (ported from 104 AI Web Preview Canvas).
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

_AI_CORE_DIR = Path(__file__).resolve().parent.parent
if str(_AI_CORE_DIR) not in sys.path:
    sys.path.insert(0, str(_AI_CORE_DIR))

from lib_bejson_AI_Core_client_base import BaseAIClient  # noqa: E402
from lib_bejson_AI_Core_dispatcher import AIDispatcher  # noqa: E402
from lib_bejson_AI_Core_renderer_canvas import (  # noqa: E402
    CANVAS_WEB_RENDERER_INSTRUCTION,
    CanvasWebRenderer,
    get_canvas_instruction_if_enabled,
    parse_canvas_tool_commands,
    strip_canvas_tool_blocks,
)
from lib_bejson_AI_Core_tooling_registry import (  # noqa: E402
    AIGlobalConfigManager,
    ToolingRegistry,
)


class _DummyCanvasProvider(BaseAIClient):
    provider_name = "geminirest"
    default_model = "gemini-3.6-flash"

    def __init__(self, reply_text: str) -> None:
        self.reply_text = reply_text
        self.last_wire_payload = None

    def execute_call(self, provider_payload, api_key, model=None):
        self.last_wire_payload = provider_payload
        return {
            "candidates": [{"content": {"parts": [{"text": self.reply_text}]}}],
            "model": model or self.default_model,
            "provider": self.provider_name,
        }


class TestCanvasWebRenderer(unittest.TestCase):
    def test_parse_render_and_clear_canvas_commands(self) -> None:
        sample_text = (
            "Here is your prototype:\n"
            ":::tool:render_canvas\n"
            '{"title": "Demo Card", "html": "<!DOCTYPE html><html><body><h1>Hello</h1></body></html>"}\n'
            ":::\n"
            ':::tool:notify_user {"message": "Rendered", "type": "ok"}:::'
        )
        parsed = parse_canvas_tool_commands(sample_text)
        self.assertEqual(parsed["canvas_action"], "render_canvas")
        self.assertEqual(parsed["canvas_title"], "Demo Card")
        self.assertIn("<h1>Hello</h1>", parsed["canvas_html"])
        self.assertEqual(len(parsed["canvas_commands"]), 2)
        self.assertEqual(len(parsed["canvas_notifications"]), 1)
        self.assertEqual(strip_canvas_tool_blocks(sample_text), "Here is your prototype:")

        cleared = parse_canvas_tool_commands(":::tool:clear_canvas {}:::")
        self.assertEqual(cleared["canvas_action"], "clear_canvas")
        self.assertEqual(cleared["canvas_html"], "")

    def test_config_gate_controls_instruction_and_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            cfg_path = Path(tmp_dir) / "ai_global_config.105a.bejson"
            cfg_mgr = AIGlobalConfigManager(config_target_file_path=cfg_path)
            self.assertFalse(cfg_mgr.is_canvas_web_renderer_enabled())
            self.assertEqual(get_canvas_instruction_if_enabled(cfg_mgr), "")

            tooling_reg = ToolingRegistry(config_manager_instance=cfg_mgr)
            dummy = _DummyCanvasProvider(
                ':::tool:render_canvas\n{"html": "<div>Hi</div>"}\n:::'
            )
            dispatcher = AIDispatcher(
                tooling_registry=tooling_reg,
                auto_register_defaults=False,
            )
            dispatcher.register_provider(dummy)
            dispatcher.renderer_registry.register_renderer(
                CanvasWebRenderer(config_manager_instance=cfg_mgr)
            )

            # Disabled by default -> no instruction injected, no canvas_html parsed
            res_disabled = dispatcher.dispatch(
                {"prompt": "build card"},
                provider="geminirest",
                explicit_keys=["AIzaFakeTestKey1234567890"],
                tool_loop_enabled=False,
            )
            self.assertNotIn("canvas_html", res_disabled)
            self.assertNotIn("systemInstruction", dummy.last_wire_payload)

            # Enable via config -> instruction injected & canvas_html extracted
            cfg_mgr.set_canvas_web_renderer_enabled(True)
            self.assertEqual(
                get_canvas_instruction_if_enabled(cfg_mgr),
                CANVAS_WEB_RENDERER_INSTRUCTION,
            )
            res_enabled = dispatcher.dispatch(
                {"prompt": "build card"},
                provider="geminirest",
                explicit_keys=["AIzaFakeTestKey1234567890"],
                tool_loop_enabled=False,
            )
            sys_inst_text = (
                dummy.last_wire_payload.get("systemInstruction", {})
                .get("parts", [{}])[0]
                .get("text", "")
            )
            self.assertIn(":::tool:render_canvas", sys_inst_text)
            self.assertEqual(res_enabled.get("canvas_action"), "render_canvas")
            self.assertEqual(res_enabled.get("canvas_html"), "<div>Hi</div>")


if __name__ == "__main__":
    unittest.main()

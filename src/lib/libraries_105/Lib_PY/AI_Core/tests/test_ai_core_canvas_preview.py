"""
Unit tests for Lib_PY/AI_Core Canvas Live Preview (lib_bejson_AI_Core_canvas_preview.py)
and AIDispatcher canvas context injection + outbound command extraction.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict

_AI_CORE_DIR = Path(__file__).resolve().parent.parent
if str(_AI_CORE_DIR) not in sys.path:
    sys.path.insert(0, str(_AI_CORE_DIR))

from lib_bejson_AI_Core_canvas_preview import (
    CANVAS_CONTEXT_MARKER,
    build_canvas_preview_context,
    extract_canvas_preview_payload,
    inject_canvas_preview_context,
    is_canvas_preview_enabled,
)
from lib_bejson_AI_Core_client_base import BaseAIClient
from lib_bejson_AI_Core_dispatcher import AIDispatcher, Get_Canvas_Preview
from lib_bejson_AI_Core_tooling_registry import AIGlobalConfigManager, ToolingRegistry


class _CaptureClient(BaseAIClient):
    provider_name = "capture"
    default_model = "capture-1"

    def __init__(self, reply_text: str) -> None:
        self.reply_text = reply_text
        self.last_payload: Dict[str, Any] = {}

    def execute_call(self, provider_payload: Dict[str, Any], api_key: str, model: str) -> Dict[str, Any]:
        self.last_payload = dict(provider_payload)
        return {
            "text": self.reply_text,
            "model": model,
            "provider": self.provider_name,
        }


class _CaptureTranslator:
    def to_provider_payload(self, provider: str, req: Dict[str, Any]) -> Dict[str, Any]:
        return dict(req)

    def from_provider_response(
        self, provider: str, raw: Dict[str, Any], target_model_name_identifier: str = ""
    ) -> Dict[str, Any]:
        return {
            "text": raw.get("text", ""),
            "model": raw.get("model", target_model_name_identifier),
            "provider": provider,
        }


class TestAICoreCanvasPreview(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.cfg_path = Path(self._tmp.name) / "ai_global_config.105a.bejson"
        self.cfg = AIGlobalConfigManager(config_target_file_path=self.cfg_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_config_default_false_and_persists_toggle(self) -> None:
        self.assertFalse(self.cfg.is_canvas_preview_enabled())
        self.cfg.set_canvas_preview_enabled(True)
        self.assertTrue(self.cfg.is_canvas_preview_enabled())
        reloaded = AIGlobalConfigManager(config_target_file_path=self.cfg_path)
        self.assertTrue(reloaded.is_canvas_preview_enabled())

    def test_inject_canvas_context_only_when_enabled_and_idempotent(self) -> None:
        req = {"prompt": "Build a card", "system_instruction": "Base instruction."}
        disabled_out = inject_canvas_preview_context(req, config_manager=self.cfg)
        self.assertFalse(disabled_out["_canvas_preview_enabled"])
        self.assertNotIn(CANVAS_CONTEXT_MARKER, disabled_out["system_instruction"])

        self.cfg.set_canvas_preview_enabled(True)
        enabled_out = inject_canvas_preview_context(req, config_manager=self.cfg)
        self.assertTrue(enabled_out["_canvas_preview_enabled"])
        self.assertIn(CANVAS_CONTEXT_MARKER, enabled_out["system_instruction"])
        self.assertIn(":::tool:render_canvas", enabled_out["system_instruction"])

        # Idempotent double-injection
        double_out = inject_canvas_preview_context(enabled_out, config_manager=self.cfg)
        self.assertEqual(double_out["system_instruction"].count(CANVAS_CONTEXT_MARKER), 1)

    def test_extract_render_clear_and_fenced_blocks(self) -> None:
        sample = (
            "Here is your live preview:\n"
            ":::tool:render_canvas\n"
            '{"title": "KPI Card", "html": "<!DOCTYPE html><html><body><h1>OK</h1></body></html>"}\n'
            ":::\n"
            "And a snippet:\n"
            "```html\n<div id='x'>Hi</div>\n```"
        )
        res = extract_canvas_preview_payload(sample, enabled=True)
        self.assertTrue(res["enabled"])
        self.assertEqual(res["action"], "render")
        self.assertEqual(res["title"], "KPI Card")
        self.assertIn("<h1>OK</h1>", res["html"])
        self.assertEqual(len(res["commands"]), 1)
        self.assertEqual(len(res["code_blocks"]), 1)
        self.assertEqual(res["code_blocks"][0]["language"], "html")
        self.assertNotIn(":::tool:render_canvas", res["clean_text"])

        cleared = extract_canvas_preview_payload("Resetting: :::tool:clear_canvas {}:::", enabled=True)
        self.assertEqual(cleared["action"], "clear")
        self.assertEqual(cleared["html"], "")

        disabled = extract_canvas_preview_payload(sample, enabled=False)
        self.assertFalse(disabled["enabled"])
        self.assertEqual(disabled["action"], "none")
        self.assertEqual(disabled["commands"], [])

    def test_dispatcher_injects_context_and_extracts_canvas_preview(self) -> None:
        reply = (
            'Preview ready.\n:::tool:render_canvas {"title": "Demo", "html": "<h1>Hello Canvas</h1>"}:::'
        )
        client = _CaptureClient(reply)
        tooling_reg = ToolingRegistry(config_manager_instance=self.cfg)
        disp = AIDispatcher(
            translator=_CaptureTranslator(),
            tooling_registry=tooling_reg,
            auto_register_defaults=False,
        )
        disp.register_provider(client)

        # 1. Disabled by default: no canvas context injected, canvas_preview.enabled is False
        resp_off = disp.dispatch(
            {"prompt": "Show demo", "system_instruction": "Persona."},
            provider="capture",
            explicit_keys=["test-key"],
            tool_loop_enabled=False,
        )
        self.assertNotIn(CANVAS_CONTEXT_MARKER, client.last_payload.get("system_instruction", ""))
        self.assertFalse(Get_Canvas_Preview(resp_off)["enabled"])

        # 2. Enabled in config: context injected and canvas_preview parsed
        self.cfg.set_canvas_preview_enabled(True)
        resp_on = disp.dispatch(
            {"prompt": "Show demo", "system_instruction": "Persona."},
            provider="capture",
            explicit_keys=["test-key"],
            tool_loop_enabled=False,
        )
        self.assertIn(CANVAS_CONTEXT_MARKER, client.last_payload.get("system_instruction", ""))
        cp = Get_Canvas_Preview(resp_on)
        self.assertTrue(cp["enabled"])
        self.assertEqual(cp["action"], "render")
        self.assertEqual(cp["title"], "Demo")
        self.assertEqual(cp["html"], "<h1>Hello Canvas</h1>")

        # 3. Per-request override False suppresses even when global config is True
        resp_override = disp.dispatch(
            {"prompt": "Plain text only", "canvas_preview_enabled": False},
            provider="capture",
            explicit_keys=["test-key"],
            tool_loop_enabled=False,
        )
        self.assertNotIn(CANVAS_CONTEXT_MARKER, client.last_payload.get("system_instruction", ""))
        self.assertFalse(Get_Canvas_Preview(resp_override)["enabled"])


    def test_canvas_preview_xml_wrapper_and_clear_tag(self) -> None:
        raw_html = (
            '<!DOCTYPE html><html><head><style>body{color:#000;}</style></head>'
            '<body><h1 data-label="quote \"ok\"">Live Widget</h1>'
            '<script>const msg = "no json escaping needed";</script></body></html>'
        )
        msg = (
            "I built your page:\n"
            f'<canvas_preview title="Live Dashboard">\n{raw_html}\n</canvas_preview>\n'
            "Let me know if you want changes."
        )
        res = extract_canvas_preview_payload(msg, enabled=True)
        self.assertTrue(res["enabled"])
        self.assertEqual(res["action"], "render")
        self.assertEqual(res["title"], "Live Dashboard")
        self.assertEqual(res["html"], raw_html)
        self.assertEqual(res["commands"][0]["syntax"], "canvas_preview_tag")
        self.assertNotIn("<canvas_preview", res["clean_text"])
        self.assertIn("I built your page:", res["clean_text"])

        # Nested markdown fence inside <canvas_preview> is unwrapped cleanly
        nested = '<canvas_preview filename="card.html">\n```html\n<div>Nested OK</div>\n```\n</canvas_preview>'
        res_nested = extract_canvas_preview_payload(nested, enabled=True)
        self.assertEqual(res_nested["title"], "card.html")
        self.assertEqual(res_nested["html"], "<div>Nested OK</div>")

        # <canvas_clear /> clears the canvas
        res_clear = extract_canvas_preview_payload("Clearing now. <canvas_clear />", enabled=True)
        self.assertEqual(res_clear["action"], "clear")
        self.assertEqual(res_clear["html"], "")

        # Context instructions teach <canvas_preview> wrapper
        ctx = build_canvas_preview_context()
        self.assertIn("<canvas_preview", ctx)
        self.assertIn("</canvas_preview>", ctx)
        self.assertIn("<canvas_clear />", ctx)


if __name__ == "__main__":
    unittest.main()

"""V533 / PKG206 Regression Gate for Debug-Only Root AGENTS.md Editor on /build-config."""
from __future__ import annotations

import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.infra.inf_paths import CMSPaths
from src.web.app import create_app


def _extract_csrf(html_text: str) -> str:
    """Extract the hidden _csrf_token value from an admin HTML page."""
    match = re.search(r'name="_csrf_token"\s+value="([^"]+)"', html_text)
    if not match:
        raise AssertionError("CSRF token not found in HTML response")
    return match.group(1)


class TestV533DebugAgentsEditor(unittest.TestCase):
    """Verify debug-only AGENTS.md button, dialog, read, save, and 403 gating on /build-config."""

    def _make_client(self, tmp_root: str, debug: bool = False):
        """Create an isolated Flask test client with an AGENTS.md file at root."""
        root_path = Path(tmp_root)
        (root_path / "AGENTS.md").write_text("# Root Agents\nInitial rules.\n", encoding="utf-8")
        app = create_app(CMSPaths.from_root(root_path))
        app.debug = debug
        return app, app.test_client()

    def test_hidden_and_forbidden_when_debug_off(self) -> None:
        """Button/dialog must be absent and endpoints must return 403 when debug mode is False."""
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"INTEGRITY_CMS_DEBUG": ""}, clear=False):
                _app, client = self._make_client(tmp, debug=False)
                page = client.get("/build-config")
                self.assertEqual(page.status_code, 200)
                body = page.get_data(as_text=True)
                self.assertNotIn("icms-agents-open-btn", body)
                self.assertNotIn("icms-agents-modal", body)

                csrf = _extract_csrf(body)
                get_resp = client.get("/build-config/debug/agents-md", headers={"Accept": "application/json"})
                self.assertEqual(get_resp.status_code, 403)
                self.assertFalse(get_resp.get_json()["ok"])

                post_resp = client.post(
                    "/build-config/debug/agents-md",
                    data={"_csrf_token": csrf, "content": "unauthorized edit"},
                    headers={"Accept": "application/json"},
                )
                self.assertEqual(post_resp.status_code, 403)
                self.assertIn("Initial rules.", (Path(tmp) / "AGENTS.md").read_text(encoding="utf-8"))

    def test_visible_and_editable_when_flask_debug_true(self) -> None:
        """When app.debug is True, /build-config renders the debug button/dialog and saves AGENTS.md."""
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"INTEGRITY_CMS_DEBUG": ""}, clear=False):
                _app, client = self._make_client(tmp, debug=True)
                page = client.get("/build-config")
                self.assertEqual(page.status_code, 200)
                body = page.get_data(as_text=True)
                self.assertIn("icms-agents-open-btn", body)
                self.assertIn("icms-agents-modal", body)
                self.assertIn("icms-agents-textarea", body)

                get_resp = client.get("/build-config/debug/agents-md", headers={"Accept": "application/json"})
                self.assertEqual(get_resp.status_code, 200)
                payload = get_resp.get_json()
                self.assertTrue(payload["ok"])
                self.assertIn("Initial rules.", payload["content"])

                csrf = _extract_csrf(body)
                updated_md = "# Root Agents\nUpdated via debug dialog.\n"
                post_resp = client.post(
                    "/build-config/debug/agents-md",
                    data={"_csrf_token": csrf, "content": updated_md},
                    headers={"Accept": "application/json"},
                )
                self.assertEqual(post_resp.status_code, 200)
                save_data = post_resp.get_json()
                self.assertTrue(save_data["ok"])
                self.assertEqual((Path(tmp) / "AGENTS.md").read_text(encoding="utf-8"), updated_md)

                # Oversized payload rejected with 400
                big_resp = client.post(
                    "/build-config/debug/agents-md",
                    data={"_csrf_token": csrf, "content": "x" * (513 * 1024)},
                    headers={"Accept": "application/json"},
                )
                self.assertEqual(big_resp.status_code, 400)

    def test_env_debug_toggle_enables_editor(self) -> None:
        """INTEGRITY_CMS_DEBUG=1 also enables the debug AGENTS.md button and editor."""
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"INTEGRITY_CMS_DEBUG": "1"}, clear=False):
                _app, client = self._make_client(tmp, debug=False)
                page = client.get("/build-config")
                self.assertEqual(page.status_code, 200)
                self.assertIn("icms-agents-open-btn", page.get_data(as_text=True))
                get_resp = client.get("/build-config/debug/agents-md", headers={"Accept": "application/json"})
                self.assertEqual(get_resp.status_code, 200)


if __name__ == "__main__":
    unittest.main()

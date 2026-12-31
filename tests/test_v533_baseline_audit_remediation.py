"""Regression tests for V533 baseline end-to-end audit remediation."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cms_cli
from src.infra.inf_paths import CMSPaths
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import (
    STAGE8_EXEMPT_FLUFF_RULES,
    StaticSiteBuilder,
    _classify_fluff_finding,
)
from src.web.app import _sanitize_client_error_message, create_app


class TestV533BaselineAuditRemediation(unittest.TestCase):
    REPO_ROOT = Path(__file__).resolve().parents[1]

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.paths = CMSPaths(self.root, site_key="internal1")
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_v533_gitignore_exists_and_enforces_pol_08_24a(self) -> None:
        gitignore_path = self.REPO_ROOT / ".gitignore"
        self.assertTrue(gitignore_path.is_file())
        lines = set(gitignore_path.read_text(encoding="utf-8").splitlines())
        for required in (
            "dev/",
            "*.log",
            "logs/",
            "AGENTS.md",
            "GEMINI.md",
            "CLAUDE.md",
            "!README.md",
            "!LICENSE",
            "!LICENSE.md",
            "storage/.session_secret",
            "storage/",
            "node_modules/",
            "dist/",
        ):
            self.assertIn(required, lines, f"Missing required .gitignore entry: {required}")

    def test_v533_sanitize_client_error_message_strips_abs_paths_and_secrets(self) -> None:
        sanitized = _sanitize_client_error_message(
            "Failed reading /etc/secret/admin/config.105a.bejson with key=AIzaSyDummySecret1234567890ABCDEF",
            "Fallback error.",
        )
        self.assertNotIn("/etc/secret/admin/config.105a.bejson", sanitized)
        self.assertIn("[path]", sanitized)
        self.assertNotIn("AIzaSyDummySecret", sanitized)
        self.assertEqual(_sanitize_client_error_message("   ", "Fallback error."), "Fallback error.")

    def test_v533_app_value_error_handler_sanitizes_paths(self) -> None:
        app = create_app(self.paths)
        app.testing = True

        @app.route("/_test_v533_valerr")
        def _boom() -> str:
            raise ValueError("Invalid file /private/var/secret/token.txt supplied")

        client = app.test_client()
        resp = client.get("/_test_v533_valerr", headers={"Accept": "application/json"})
        self.assertEqual(resp.status_code, 400)
        payload = resp.get_json()
        self.assertNotIn("/private/var/secret/token.txt", payload["error"])
        self.assertIn("[path]", payload["error"])

    def test_v533_build_log_rotates_instead_of_stalling(self) -> None:
        builder = StaticSiteBuilder(self.paths)
        builder.MAX_BUILD_LOG_BYTES = 128
        self.paths.tmp_dir.mkdir(parents=True, exist_ok=True)
        self.paths.build_log_path.write_text("x" * 200, encoding="utf-8")

        lines: list[str] = []
        builder._log(lines, "Post-rotation build entry")
        rotated = self.paths.build_log_path.with_name("build.log.1")
        self.assertTrue(rotated.is_file())
        new_log_text = self.paths.build_log_path.read_text(encoding="utf-8")
        self.assertIn("[ROTATED]", new_log_text)
        self.assertIn("Post-rotation build entry", new_log_text)
        self.assertFalse(getattr(builder, "_build_log_capped", False))

    def test_v533_stage8_fluff_classification_uses_rule_codes(self) -> None:
        self.assertEqual(
            _classify_fluff_finding("Overly verbose placeholder text detected"),
            "VERBOSE_PLACEHOLDER",
        )
        self.assertIn("VERBOSE_PLACEHOLDER", STAGE8_EXEMPT_FLUFF_RULES)
        self.assertEqual(
            _classify_fluff_finding("Prohibited fluff token 'vanguard'"),
            "BANNED_FLUFF_TOKEN",
        )
        self.assertNotIn("BANNED_FLUFF_TOKEN", STAGE8_EXEMPT_FLUFF_RULES)

    def test_v533_cmd_lint_fails_closed_on_missing_or_empty_target(self) -> None:
        args = SimpleNamespace(builds=True)
        # builds_dir does not exist yet
        rc_missing = cms_cli.cmd_lint(self.paths, args)
        self.assertEqual(rc_missing, 2)

        # builds_dir exists but has 0 HTML files
        self.paths.builds_dir.mkdir(parents=True, exist_ok=True)
        rc_empty = cms_cli.cmd_lint(self.paths, args)
        self.assertEqual(rc_empty, 2)

    def test_v533_publisher_check_links_handles_missing_report_keys(self) -> None:
        app = create_app(self.paths)
        app.testing = True
        client = app.test_client()
        with client.session_transaction() as sess:
            sess["_cms_csrf_token"] = "v533-csrf-tok"
        with patch(
            "src.web.blueprints.bp_publisher.check_build_internal_links",
            return_value={"ok": True, "broken_count": 0},
        ):
            resp = client.post(
                "/publish/check-links",
                data={"_csrf_token": "v533-csrf-tok"},
                follow_redirects=False,
            )
            self.assertEqual(resp.status_code, 302)

    def test_v533_version_parity_is_533(self) -> None:
        proj = json.loads((self.REPO_ROOT / "bejson_project.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(proj["Project_Version"], 533)
        self.assertGreaterEqual(proj["Package_Version"], 206)
        self.assertRegex(proj["Archive_Filename"], r"^IntegrityCMS-V\d+-PKG\d+\.zip$")


if __name__ == "__main__":
    unittest.main()

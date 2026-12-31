"""
V473 / PKG140 Verification Suite: Headless CLI CRUD Parity (M-09 / R-18 / #16).
Verifies direct terminal `cms_cli.py pages` and `cms_cli.py media` CRUD commands
execute end-to-end with zero Flask dependency.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from tests._test_helpers import stage_resources
from pathlib import Path

from PIL import Image


class TestV473CliCrudParity(unittest.TestCase):
    def setUp(self) -> None:
        self.project_root = Path(__file__).resolve().parents[1]
        self.cli_script = self.project_root / "cms_cli.py"
        self.tmpdir = tempfile.TemporaryDirectory()
        self.work_root = Path(self.tmpdir.name)
        stage_resources(self.project_root, self.work_root)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _run_cli(self, *args: str) -> tuple[int, dict]:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        proc = subprocess.run(
            [sys.executable, str(self.cli_script), "--root", str(self.work_root), *args],
            capture_output=True,
            text=True,
            env=env,
        )
        payload = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {"raw": proc.stdout, "err": proc.stderr}
        return proc.returncode, payload

    def test_pages_crud_roundtrip_and_zero_flask_import(self) -> None:
        # Verify cms_cli.py imports zero Flask modules
        probe = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; import cms_cli; assert 'flask' not in sys.modules, 'Flask leaked into headless CLI!'",
            ],
            cwd=str(self.project_root),
            capture_output=True,
            text=True,
        )
        self.assertEqual(probe.returncode, 0, probe.stderr)

        # Create
        rc, created = self._run_cli(
            "pages",
            "create",
            "--title",
            "CLI Created Guide",
            "--type",
            "page",
            "--status",
            "published",
            "--body",
            "# Heading\n\nBody text from CLI.",
        )
        self.assertEqual(rc, 0, created)
        self.assertTrue(created["ok"])
        slug = created["page"]["page_slug"]
        self.assertEqual(slug, "cli-created-guide")

        # List with search filter
        rc, listed = self._run_cli("pages", "list", "--search", "CLI Created")
        self.assertEqual(rc, 0, listed)
        self.assertEqual(listed["count"], 1)

        # Get by slug
        rc, fetched = self._run_cli("pages", "get", slug)
        self.assertEqual(rc, 0, fetched)
        self.assertIn("Body text from CLI.", fetched["body"]["body_markdown"])

        # Update by slug
        rc, updated = self._run_cli("pages", "update", slug, "--status", "draft", "--excerpt", "Updated excerpt.")
        self.assertEqual(rc, 0, updated)
        self.assertEqual(updated["page"]["page_status"], "draft")
        self.assertEqual(updated["page"]["page_excerpt"], "Updated excerpt.")

        # Delete without --confirm must fail with RC 2
        rc, denied = self._run_cli("pages", "delete", slug)
        self.assertEqual(rc, 2, denied)

        # Delete with --confirm succeeds
        rc, deleted = self._run_cli("pages", "delete", slug, "--confirm")
        self.assertEqual(rc, 0, deleted)
        self.assertTrue(deleted["ok"])

        rc, missing = self._run_cli("pages", "get", slug)
        self.assertEqual(rc, 1, missing)

    def test_media_upload_list_audit_and_delete_roundtrip(self) -> None:
        sample_img = self.work_root / "cli_sample.png"
        buf = io.BytesIO()
        Image.new("RGB", (48, 48), color=(30, 120, 200)).save(buf, format="PNG")
        sample_img.write_bytes(buf.getvalue())

        rc, uploaded = self._run_cli("media", "upload", str(sample_img), "--caption", "CLI Upload", "--keep-unused")
        self.assertEqual(rc, 0, uploaded)
        asset_uuid = uploaded["asset"]["record_uuid"]

        rc, listed = self._run_cli("media", "list", "--domain", "content")
        self.assertEqual(rc, 0, listed)
        self.assertTrue(any(item["record_uuid"] == asset_uuid for item in listed["assets"]))

        rc, audited = self._run_cli("media", "audit")
        self.assertEqual(rc, 0, audited)
        self.assertEqual(audited["audit"]["missing_files"], [])

        rc, denied = self._run_cli("media", "delete", asset_uuid)
        self.assertEqual(rc, 2, denied)

        rc, deleted = self._run_cli("media", "delete", asset_uuid, "--confirm")
        self.assertEqual(rc, 0, deleted)
        self.assertTrue(deleted["ok"])


if __name__ == "__main__":
    unittest.main()

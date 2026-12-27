"""Regression tests for V521 / PKG189 merged 5-audit remediation (M-01..M-07)."""
from __future__ import annotations

import ast
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.services.svc_lifecycle import bootstrap_cms
from src.infra.inf_db_105 import DB105Gateway
from src.infra.inf_paths import CMSPaths
from src.services.svc_file_picker import _candidate_root_specs


class TestV521MergedAuditRemediation(unittest.TestCase):
    REPO_ROOT = Path(__file__).resolve().parents[1]

    def test_m01_write_lock_uses_flock_sidecar_and_supports_reentrancy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            paths = CMSPaths(Path(tmp_dir))
            bootstrap_cms(paths)
            gateway = DB105Gateway(paths)
            with gateway.write_lock():
                with gateway.write_lock():
                    self.assertTrue(paths.db_lock_path.with_suffix(".flock").exists())

    def test_m03_editorial_categories_edit_has_single_list_records_call(self) -> None:
        source = (self.REPO_ROOT / "src/web/blueprints/bp_editorial_categories.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        target_func = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "editorial_categories_edit"
        )
        list_calls = [
            node for node in ast.walk(target_func)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "list_records"
        ]
        self.assertEqual(len(list_calls), 1)

    def test_m04_project_manifest_archive_filename_synced(self) -> None:
        manifest = json.loads((self.REPO_ROOT / "bejson_project.json").read_text(encoding="utf-8"))
        expected_name = f"IntegrityCMS-V{manifest['Project_Version']}-PKG{manifest['Package_Version']}.zip"
        self.assertEqual(manifest.get("Archive_Filename"), expected_name)

    def test_m05_android_shared_root_env_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            paths = CMSPaths(Path(tmp_dir))
            custom_root = Path(tmp_dir) / "custom_android"
            with mock.patch.dict(os.environ, {"INTEGRITY_CMS_ANDROID_SHARED_ROOT": str(custom_root)}, clear=False):
                os.environ.pop("INTEGRITY_CMS_PICKER_ROOTS", None)
                specs = dict((spec_id, spec_path) for spec_id, _label, spec_path in _candidate_root_specs(paths))
            self.assertEqual(specs["android_download"], custom_root / "Download")

    def test_m02_m06_m07_policy_docs_reconciled(self) -> None:
        agents_text = (self.REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
        uipref_text = (self.REPO_ROOT / "dev/UIPref.md").read_text(encoding="utf-8")
        self.assertIn("Taxonomy-scoped admin sub-entries", agents_text)
        self.assertIn("single source of truth", agents_text)
        self.assertNotIn("Do not place redundant Categories or Authors buttons in the `/editorial` top action bar; full management pages", uipref_text)


if __name__ == "__main__":
    unittest.main()
